# -*- coding: utf-8 -*-
"""0.17.2 悬赏整圈编排器：交付优先 -> 公告板先接取到接不下 -> 内置自动战斗按图狩猎。

约束（与既有 0.17.2 宿主/模板一致）：
  * 只用官方客户端 JS 接口（observe / autostate 只读 / cbinit / cbtake /
    transport 免费分支 / move.closeTo / questfinish），不发裸协议包。
  * 每轮交付(104)之后先接取：不论是否已有进行中任务，安全候选(非捕捉)接到服务端拒绝/无安全候选为止。
  * 内置自动战斗是用户允许开启的官方功能：只有到达野外目标图(plan_hunt.byMap 中)且只读确认
    autoKnown===true && auto===false 时，才经官方开启入口打开并只读复核 auto===true；
    城镇/交付图不自动开，也不擅自关闭；开启失败报告 auto_enable_failed 并停止。
  * 捕捉 kind3（单独或混合）及未知/空/字符串 kind 永不接取、交付或追踪。
  * 免费传送只经既有 Teleport0172 模板；不动背包/金币/任务取消/游戏进程。
  * 真实尝试记录只经 AttemptStore.claim / record_result 追加；先 claim 后发送，
    任何 take/finish 只发一次，超时/未确认绝不重发。
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import bounty_host as bh  # noqa: E402
import bounty_0172 as a172  # noqa: E402
from bounty_board_0172 import (Board0172, safe_kill_candidates, CALLBOARD_FLAGS,  # noqa: E402
                               DEFAULT_FLAG_COLOR, DEFAULT_FLAG_TEMPLATE, flag_item_for)
from bounty_hunt_0172 import (plan_hunt, read_auto_state, npc_delivery_info,  # noqa: E402
                              map_demand, order_hunt_maps)

AUTO_FIELDS = ("s", "auto", "autoKnown", "autoShown", "autoPlayed", "inBattle", "fighting",
               "mapId", "templateId", "taskSweep", "hp", "posX", "posY", "r", "e")
TAKE_STATUSES = ("success", "accepted_unconfirmed", "flag_false", "timeout", "transport_error", "refused", "rejected")
FLAG_NAMES = {0: "东玄令旗(彩)", 1: "东玄令旗(白)", 2: "东玄令旗(绿)", 3: "东玄令旗(蓝)", 4: "东玄令旗(紫)", 5: "东玄令旗(橙)"}


# ---------------------------- 纯函数辅助 ----------------------------

def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _qid_key(qid):
    if _is_int(qid):
        return (0, qid, "")
    try:
        if isinstance(qid, float) and qid.is_integer():
            return (0, int(qid), "")
    except (OverflowError, ValueError):
        pass
    return (1, 0, str(qid))


def _ensure_flag_bucket(attempts):
    """Make the optional 'flag' ledger bucket usable on plain AttemptStore instances.

    bounty_host.AttemptStore initialises self.data with only take/finish and its claim()
    does self.data[kind][key]=...; adding the bucket dict here keeps old ledgers readable
    and lets Ledger0172 (and plain AttemptStore in tests) persist flag records without
    touching bounty_host.py. Existing take/finish buckets are never modified.
    """
    if attempts is None:
        return False
    data = getattr(attempts, "data", None)
    if isinstance(data, dict):
        if not isinstance(data.get("flag"), dict):
            data["flag"] = {}
        return True
    return False


def _attempt_data(attempts):
    if attempts is None:
        return {}
    data = getattr(attempts, "data", None)
    if isinstance(data, dict):
        return data
    if isinstance(attempts, dict):
        return attempts
    return {}


def attempt_recorded(attempts, kind, key):
    """True when key currently has a live (non-archived) record in bucket kind."""
    if attempts is None:
        return False
    has = getattr(attempts, "has", None)
    if callable(has):
        try:
            if has(kind, key):
                return True
        except Exception:
            pass
    data = _attempt_data(attempts)
    bucket = data.get(kind)
    if not isinstance(bucket, dict):
        return False
    return str(key) in {str(k) for k in bucket.keys()}


def _parse_ts(v):
    if not isinstance(v, str) or not v.strip():
        return None
    s = v.strip()
    if s.endswith("Z") or s.endswith("z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except Exception:
        return None
    try:
        if dt.tzinfo is None:
            dt = dt.astimezone()
        return dt.timestamp()
    except Exception:
        return None


def _take_ts(rec):
    if not isinstance(rec, dict):
        return None
    vals = []
    for f in ("at", "updatedAt", "confirmedAt"):
        if rec.get(f) not in (None, ""):
            ts = _parse_ts(rec.get(f))
            if ts is not None:
                vals.append(ts)
    return max(vals) if vals else None


def _finish_ts(rec):
    if not isinstance(rec, dict):
        return None
    if rec.get("updatedAt") not in (None, ""):
        ts = _parse_ts(rec.get("updatedAt"))
        if ts is not None:
            return ts
    if rec.get("at") not in (None, ""):
        return _parse_ts(rec.get("at"))
    return None


def _qid_match(key, rec, qid):
    qs = str(qid)
    if str(key) == qs:
        return True
    nk = bh.norm_id(key)
    if nk is not None and str(nk) == qs:
        return True
    if isinstance(rec, dict) and rec.get("qid") is not None:
        nq = bh.norm_id(rec.get("qid"))
        if nq is not None and str(nq) == qs:
            return True
    return False


def _finish_record_for_qid(data, qid):
    if not isinstance(data, dict):
        return None
    bucket = data.get("finish")
    if not isinstance(bucket, dict):
        return None
    for k, v in bucket.items():
        if isinstance(v, dict) and _qid_match(k, v, qid):
            return v
    return None


def _finish_records_for_qid(data, qid):
    """All finish records for qid: live finish bucket + archive.finish lists."""
    out = []
    if not isinstance(data, dict):
        return out
    bucket = data.get("finish")
    if isinstance(bucket, dict):
        for k, v in bucket.items():
            if isinstance(v, dict) and _qid_match(k, v, qid):
                out.append(("current", v))
    arch = data.get("archive")
    if isinstance(arch, dict):
        af = arch.get("finish")
        if isinstance(af, dict):
            for k, v in af.items():
                if not _qid_match(k, None, qid):
                    continue
                recs = v if isinstance(v, list) else ([v] if isinstance(v, dict) else [])
                for rec in recs:
                    if isinstance(rec, dict):
                        out.append(("archive", rec))
    return out


def _take_records_for_qid(data, qid):
    out = []
    if not isinstance(data, dict):
        return out
    take = data.get("take")
    if isinstance(take, dict):
        for k, v in take.items():
            if isinstance(v, dict) and _qid_match(k, v, qid):
                out.append((str(k), v))
    arch = data.get("archive")
    if isinstance(arch, dict):
        at = arch.get("take")
        if isinstance(at, dict):
            for k, v in at.items():
                recs = v if isinstance(v, list) else ([v] if isinstance(v, dict) else [])
                for rec in recs:
                    if isinstance(rec, dict) and _qid_match(k, rec, qid):
                        out.append((str(k), rec))
    return out


def _latest_take_success_ts(data, qid):
    best = None
    for _k, rec in _take_records_for_qid(data, qid):
        if rec.get("status") != "success":
            continue
        ts = _take_ts(rec)
        if ts is not None and (best is None or ts > best):
            best = ts
    return best


def _distance_retryable_record(rec):
    """True only for a confirmed current-cycle server flag:false distance rejection
    with fewer than 2 distinct finish action ids already used."""
    if not isinstance(rec, dict):
        return False
    if rec.get("status") != "flag_false":
        return False
    if rec.get("serverReceived") is not True or rec.get("flagConfirmed") is not True:
        return False
    resp = rec.get("response")
    if not isinstance(resp, dict) or resp.get("flag") is not False:
        return False
    rc = rec.get("reasonClass") or bh.classify_finish_rejection(rec.get("reason") or resp.get("info"))
    if rc != "distance":
        return False
    ids = set()
    if rec.get("action_id"):
        ids.add(rec.get("action_id"))
    for h in (rec.get("history") or []):
        if isinstance(h, dict) and h.get("action_id"):
            ids.add(h.get("action_id"))
    if len(ids) >= 2:
        return False
    return True


def finish_cycle_info(attempts, qid):
    """Cycle-aware finish status for qid.

    A live finish record blocks only its own cycle. If the latest successful take
    for qid is strictly later than the finish record's time, the task was retaken
    in a new cycle: it is deliverable again and the old finish record must be
    archived before calling runner.deliver.
    """
    data = _attempt_data(attempts)
    rec = _finish_record_for_qid(data, qid)
    if rec is None:
        return {"hasFinish": False, "newCycle": False, "needsReset": False,
                "blocked": False, "distanceRetryable": False, "finishAt": None, "latestTakeSuccessAt": None,
                "archivedActionId": None, "archivedStatus": None}
    fts = _finish_ts(rec)
    tts = _latest_take_success_ts(data, qid)
    new_cycle = fts is not None and tts is not None and tts > fts
    retryable = (not new_cycle) and _distance_retryable_record(rec)
    return {"hasFinish": True, "newCycle": new_cycle, "needsReset": new_cycle,
            "blocked": (not new_cycle) and not retryable, "distanceRetryable": retryable,
            "finishAt": fts, "latestTakeSuccessAt": tts,
            "archivedActionId": rec.get("action_id"), "archivedStatus": rec.get("status")}


def needs_cycle_reset(attempts, qid):
    return finish_cycle_info(attempts, qid).get("needsReset") is True


def take_qid_state(attempts_data, qid):
    """Whether taking qid again is allowed under cycle semantics.

    - no historical take for qid -> allowed (first time).
    - any take record with status != success (missing/None/timeout/unconfirmed/
      flag_false/refused/rejected/transport_error) -> conservatively blocked.
    - all take records success: allowed only if a finish record (live or archived)
      with status success exists strictly after the latest successful take;
      otherwise the latest cycle is unfinished -> conservatively blocked.
    """
    data = _attempt_data(attempts_data)
    recs = _take_records_for_qid(data, qid)
    if not recs:
        return {"hasTake": False, "blocked": False, "completed": False, "reason": None}
    for k, rec in recs:
        st = rec.get("status")
        if st != "success":
            return {"hasTake": True, "blocked": True, "completed": False,
                    "reason": "prior_take_not_success", "key": k, "status": st}
    latest = None
    latest_key = None
    for k, rec in recs:
        ts = _take_ts(rec)
        if ts is None:
            return {"hasTake": True, "blocked": True, "completed": False,
                    "reason": "take_time_unparseable", "key": k}
        if latest is None or ts > latest:
            latest = ts
            latest_key = k
    for where, frec in _finish_records_for_qid(data, qid):
        if frec.get("status") != "success":
            continue
        fts = _finish_ts(frec)
        if fts is not None and fts > latest:
            return {"hasTake": True, "blocked": False, "completed": True,
                    "reason": "prior_cycle_completed_after_take", "key": latest_key,
                    "finishWhere": where}
    return {"hasTake": True, "blocked": True, "completed": False,
            "reason": "no_completed_finish_after_latest_take", "key": latest_key}


def _take_history(attempts_data):
    keys = set()
    qids = set()
    data = attempts_data if isinstance(attempts_data, dict) else _attempt_data(attempts_data)
    take = data.get("take") if isinstance(data, dict) else None
    if not isinstance(take, dict):
        return keys, qids
    for k, v in take.items():
        keys.add(str(k))
        recs = []
        if isinstance(v, dict):
            recs.append(v)
            hist = v.get("history")
            if isinstance(hist, list):
                recs.extend(h for h in hist if isinstance(h, dict))
        for rec in recs:
            qid = rec.get("qid")
            if qid is not None:
                nid = bh.norm_id(qid)
                if nid is not None:
                    qids.add(str(nid))
    return keys, qids


def _compact_safe_skip(ent, fallback_index=None):
    if not isinstance(ent, dict):
        return {"index": fallback_index, "skip": "malformed"}
    out = {"index": ent.get("index", fallback_index)}
    if "key" in ent:
        out["key"] = ent.get("key")
    if "qid" in ent:
        out["qid"] = ent.get("qid")
    if "state" in ent:
        out["state"] = ent.get("state")
    if "kinds" in ent:
        out["kinds"] = ent.get("kinds")
    out["skip"] = ent.get("reason") or ent.get("skip") or "skipped"
    return out


def classify_ready(status, attempts):
    """Return (deliverable_qids_sorted, blocked_entries).

    Deliverable: state 104, kindKnown, non-empty kinds all real ints in {1,2},
    no capture block, and either no live finish record or a new retake cycle
    (latest successful take strictly later than the finish record). A finish
    record with no later successful take stays blocked_prior_attempt.
    """
    deliverable = []
    blocked = []
    if not isinstance(status, dict):
        return deliverable, blocked
    quests = status.get("quests")
    if not isinstance(quests, list):
        return deliverable, blocked
    for q in sorted((x for x in quests if isinstance(x, dict)), key=lambda x: _qid_key(x.get("qid"))):
        if not bh.delivery_eligible(q):
            continue
        qid = bh.norm_id(q.get("qid"))
        if qid is None:
            continue
        info = finish_cycle_info(attempts, qid)
        if info.get("hasFinish") and not info.get("newCycle"):
            if info.get("distanceRetryable") is True:
                deliverable.append(qid)
            else:
                blocked.append({"qid": qid, "reason": "blocked_prior_attempt"})
        else:
            deliverable.append(qid)
    return deliverable, blocked


def select_take_candidate(reply, status, attempts_data):
    """Pick the first take-eligible candidate from a board reply, or None.

    Only candidates surviving safe_kill_candidates are eligible. Skipped:
    already held qids; keys that already have a take attempt; qids whose take
    history is unresolved/unconfirmed or whose latest successful take has no
    later completed finish record. A qid whose previous cycle finished (live or
    archived finish success after the take) may be retaken when the board offers
    it again. Finish history alone no longer blocks a fresh board candidate.
    """
    skipped = []
    safe, raw_skipped = safe_kill_candidates(reply)
    for i, ent in enumerate(raw_skipped):
        skipped.append(_compact_safe_skip(ent, i))
    held = set()
    if isinstance(status, dict) and isinstance(status.get("quests"), list):
        for q in status.get("quests"):
            if isinstance(q, dict) and q.get("qid") is not None:
                nid = bh.norm_id(q.get("qid"))
                if nid is not None:
                    held.add(str(nid))
    data = _attempt_data(attempts_data)
    take_bucket = data.get("take") if isinstance(data, dict) and isinstance(data.get("take"), dict) else {}
    chosen = None
    for it in safe:
        key = str(it.get("key"))
        qid = bh.norm_id(it.get("qid"))
        if chosen is not None:
            break
        if str(qid) in held:
            skipped.append({"key": key, "qid": qid, "skip": "already_held"})
            continue
        prior_rec = take_bucket.get(key)
        if isinstance(prior_rec, dict):
            prior_q = bh.norm_id(prior_rec.get("qid"))
            if prior_q is None or str(prior_q) == str(qid):
                skipped.append({"key": key, "qid": qid, "skip": "prior_take_attempt"})
                continue
            # same numeric key, different qid -> new board offer; allowed
        elif key in take_bucket:
            skipped.append({"key": key, "qid": qid, "skip": "prior_take_attempt"})
            continue
        tstate = take_qid_state(data, qid)
        if tstate.get("blocked"):
            skipped.append({"key": key, "qid": qid, "skip": "prior_qid_attempt"})
            continue
        chosen = dict(it)
    return chosen, skipped


def pick_next_map(plan, cur_map):
    """Return the next hunt map id, or None to stay on the current map.

    Dynamic order (user rule): each map's demand is the sum of remaining over its
    creatures in plan_hunt.byMap (same creatureId already merged as max across tasks;
    a sharedAcrossMaps creature pool is attributed only to its first map, see
    bounty_hunt_0172.map_demand). Highest totalRemaining goes first; ties break by
    ascending mapId. If the current map still has remaining>0 targets (it is listed
    in byMap) keep fighting there; once it is cleared plan_hunt drops it from byMap
    and the next pick follows the freshly computed order.
    """
    if isinstance(plan, dict):
        demand = order_hunt_maps(plan, cur_map)
    elif isinstance(plan, list):
        demand = [r for r in plan if isinstance(r, dict) and _is_int(r.get("mapId"))]
    else:
        return None
    if not demand:
        return None
    rows = []
    for r in demand:
        if not isinstance(r, dict) or not _is_int(r.get("mapId")):
            continue
        rem = r.get("totalRemaining")
        remv = float(rem) if isinstance(rem, (int, float)) and not isinstance(rem, bool) else 0.0
        rows.append((r["mapId"], remv))
    if not rows:
        return None
    cur_rem = next((v for m, v in rows if m == cur_map), None)
    if cur_rem is not None and cur_rem > 0:
        best_other = max([v for m, v in rows if m != cur_map] or [0.0])
        # Stay only while the current map is not a thin remainder vs a much richer map.
        if best_other <= 0 or cur_rem >= max(5.0, 0.25 * best_other):
            return None
    best = max(rows, key=lambda mv: (mv[1], -mv[0]))
    if best[1] <= 0:
        return None
    return best[0]


def hunt_choice(plan, cur_map):
    """Structured basis for the teleport decision (recorded in ticks/report)."""
    demand = map_demand(plan) if isinstance(plan, dict) else []
    ids = [r["mapId"] for r in demand]
    target = pick_next_map(plan, cur_map)
    cur_row = next((r for r in demand if r.get("mapId") == cur_map), None)
    cur_rem = cur_row.get("totalRemaining") if isinstance(cur_row, dict) else None
    best_other = max([r.get("totalRemaining") for r in demand if r.get("mapId") != cur_map] or [0])
    if not demand:
        basis = "no_target_map"
    elif target is None:
        basis = "stay_current_map_in_byMap"
    elif cur_row is None:
        basis = "max_total_remaining"
    else:
        basis = "leave_low_remaining_map"
    return {
        "curMap": cur_map,
        "target": target,
        "basis": basis,
        "curRemaining": cur_rem,
        "bestOtherRemaining": best_other,
        "order": ids,
        "totals": [{"mapId": r["mapId"], "mapName": r["mapName"], "totalRemaining": r["totalRemaining"],
                    "rank": r["rank"]} for r in demand],
    }


def summarize_plan(plan):
    """Compact JSON-friendly plan summary (no side effects)."""
    if not isinstance(plan, dict):
        return {"ok": False, "reasons": ["invalid_plan"], "activeQids": [], "readyQids": [],
                "captureQids": [], "byMap": [], "unresolved": [], "mapTotals": [], "huntOrder": []}
    by_map = []
    for entry in plan.get("byMap") or []:
        if not isinstance(entry, dict):
            continue
        creatures = []
        for c in entry.get("creatures") or []:
            if not isinstance(c, dict):
                continue
            creatures.append([c.get("creatureId"), c.get("name"), c.get("remaining"), list(c.get("tasks") or [])])
        by_map.append({"mapId": entry.get("mapId"), "mapName": entry.get("mapName"),
                       "qids": list(entry.get("qids") or []), "creatures": creatures})
    unresolved = []
    for u in plan.get("unresolved") or []:
        if isinstance(u, dict):
            unresolved.append({"qid": u.get("qid"), "reason": u.get("reason")})
        else:
            unresolved.append({"qid": None, "reason": str(u)})
    demand = order_hunt_maps(plan)
    return {
        "ok": plan.get("ok") is True,
        "activeQids": list(plan.get("activeQids") or []),
        "readyQids": list(plan.get("readyQids") or []),
        "captureQids": list(plan.get("captureQids") or []),
        "byMap": by_map,
        "unresolved": unresolved,
        "reasons": list(plan.get("reasons") or []),
        "mapTotals": [
            {"mapId": r["mapId"], "mapName": r["mapName"], "totalRemaining": r["totalRemaining"],
             "rawTotalRemaining": r["rawTotalRemaining"], "rank": r["rank"], "qids": list(r["qids"])}
            for r in demand
        ],
        "huntOrder": [r["mapId"] for r in demand],
    }


# ---------------------------- 运行辅助 ----------------------------

def _unique_path(path: Path) -> Path:
    path = Path(path)
    if not path.exists():
        return path
    stem, suffix = path.stem, path.suffix
    for i in range(1, 10000):
        cand = path.with_name("%s-%d%s" % (stem, i, suffix))
        if not cand.exists():
            return cand
    raise bh.HostError("cannot_allocate_unique_log_path")


def _trunc(v, n=200):
    if v is None:
        return None
    if isinstance(v, bool) or isinstance(v, (int, float)):
        return v
    s = str(v)
    return s if len(s) <= n else s[:n]


def _auto_slim(raw):
    if not isinstance(raw, dict):
        return {"s": "error", "e": "non_dict_autostate"}
    out = {}
    for k in AUTO_FIELDS:
        if k in raw:
            v = raw[k]
            out[k] = _trunc(v, 160) if isinstance(v, str) else v
    return out


def _find_qid(status, qid):
    if not isinstance(status, dict):
        return None
    want = str(bh.norm_id(qid))
    for q in status.get("quests") or []:
        if isinstance(q, dict) and str(bh.norm_id(q.get("qid"))) == want:
            return q
    return None


def _state_ge(state, floor):
    return _is_int(state) and state >= floor


def _attempt_brief(attempts, kind, key):
    out = {}
    view_fn = getattr(attempts, "attempt_view", None)
    if callable(view_fn):
        try:
            view = view_fn(kind, key)
        except Exception:
            view = None
        if isinstance(view, dict):
            if view.get("status") is not None:
                out["priorStatus"] = view.get("status")
            if view.get("action_id") is not None:
                out["priorActionId"] = view.get("action_id")
            if view.get("at") is not None:
                out["priorAt"] = view.get("at")
    return out


def _teleport_summary(tp, target, frm):
    tp = tp if isinstance(tp, dict) else {}
    send = tp.get("send") if isinstance(tp.get("send"), dict) else {}
    return {
        "ok": tp.get("ok") is True,
        "outcome": tp.get("outcome"),
        "to": target,
        "frm": frm,
        "mapId": tp.get("mapId"),
        "elapsed": tp.get("elapsed"),
        "reason": _trunc(tp.get("reason") or send.get("r"), 160),
    }


def _deliver_summary(res, qid):
    res = res if isinstance(res, dict) else {}
    last = res.get("last") if isinstance(res.get("last"), dict) else {}
    resp = res.get("response") if isinstance(res.get("response"), dict) else None
    return {
        "qid": qid,
        "ok": res.get("ok") is True,
        "outcome": res.get("outcome"),
        "response": resp,
        "actionId": res.get("actionId") or last.get("action_id"),
        "distance": res.get("distance"),
        "attemptsMade": res.get("attemptsMade"),
        "reason": _trunc(res.get("reason"), 200),
        "finishOutcome": res.get("finishOutcome"),
    }


def _add_unique(lst, seen, entry, sig=None):
    if sig is None:
        sig = json.dumps(entry, sort_keys=True, ensure_ascii=False, default=str)
    if sig in seen:
        return False
    seen.add(sig)
    lst.append(entry)
    return True


def _compact_summary(report):
    return json.dumps({
        "ok": report.get("ok"),
        "outcome": report.get("outcome"),
        "cycles": report.get("cycles"),
        "mapId": report.get("mapId"),
        "autoLast": {k: report.get("autoLast", {}).get(k) for k in ("s", "auto", "autoKnown", "autoPlayed")} if isinstance(report.get("autoLast"), dict) else None,
        "delivered": [{"qid": d.get("qid"), "actionId": d.get("actionId"), "response": d.get("response")} for d in report.get("delivered", [])],
        "taken": [{"key": t.get("key"), "qid": t.get("qid"), "actionId": t.get("actionId"), "state": t.get("state")} for t in report.get("taken", [])],
        "blocked": report.get("blocked", []),
        "takeRefused": report.get("takeRefused", []),
        "takeErrors": report.get("takeErrors", []),
        "takeUnconfirmed": report.get("takeUnconfirmed", []),
        "usageLog": report.get("usageLog", []),
        "refreshes": report.get("refreshes", []),
        "mapTotals": report.get("mapTotals", []),
        "huntOrder": report.get("huntOrder", []),
        "lastDeliver": report.get("lastDeliver"),
        "lastError": report.get("lastError"),
        "log": report.get("log"),
    }, ensure_ascii=False)


# ---------------------------- 内置自动战斗开启适配器 ----------------------------
# 官方开启入口由 rev-auto-0172 核实后提供的工厂/模板接入；编排器只在野外目标图调用。
# 工厂签名：factory(runner) -> dict {ok, called, outcome, auto/known?...} 或可调用对象；异常一律视为失败。

def auto_enable_factory():
    """Return the official enable-auto hook exposed by bounty_0172, or None."""
    fn = getattr(a172, "enable_auto", None)
    if callable(fn):
        return fn
    return None


def call_enable_auto(factory, runner):
    """Invoke the official builtin auto-battle enable entry once; never raises.

    Returns {"called": bool, "attempted": bool, "ok": bool, "outcome": str, "reason"?: str, "result"?: dict}.
    called is True only when the official entry actually answered with a result dict;
    an exception or a missing hook is reported as a failure with called False.
    """
    out = {"called": False, "attempted": False, "ok": False, "outcome": "not_configured"}
    if factory is None:
        out["outcome"] = "auto_enable_entry_not_configured"
        out["reason"] = "no_official_enable_entry_available"
        return out
    out["attempted"] = True
    try:
        res = factory(runner) if callable(factory) else None
    except Exception as exc:
        out.update({"called": False, "ok": False, "outcome": "auto_enable_exception",
                    "reason": "%s:%s" % (type(exc).__name__, str(exc)[:160])})
        return out
    if not isinstance(res, dict):
        out.update({"called": False, "ok": False, "outcome": "auto_enable_bad_result", "reason": "non_dict"})
        return out
    raw = res.get("raw") if isinstance(res.get("raw"), dict) else res
    ok = res.get("ok") is True
    out["called"] = res.get("called", True) is not False
    out["ok"] = ok
    slim = {}
    for k in ("ok", "s", "r", "e", "reason", "outcome", "called", "method", "ret"):
        if res.get(k) is not None:
            slim[k] = _trunc(res[k], 160) if isinstance(res[k], str) else res[k]
    for k in ("auto", "autoKnown", "autoShown", "autoPlayed"):
        if k in raw:
            slim[k] = raw[k]
    outcome = res.get("outcome") or res.get("reason") or raw.get("r") or raw.get("e") or ("ok" if ok else "failed")
    reason = res.get("reason") or raw.get("r") or raw.get("e")
    out["outcome"] = _trunc(outcome, 160)
    if reason is not None:
        out["reason"] = _trunc(reason, 160)
    out["result"] = slim
    return out


# ---------------------------- 主循环 ----------------------------

def run_loop(runner, *, runs_dir=None, max_cycles=0, max_seconds=0, poll_interval=1.0,
             arrive_wait=1.2, npc_distance=50.0, submit_gap_min=2.0, submit_gap_max=3.0,
             finish_wait=3.5, take_wait=4.0, wait_auto_seconds=0.0, log_path=None,
             sleep=None, clock=None, allow_take=True, allow_hunt=True, allow_deliver=True,
             max_takes_per_run=30, teleport_wait=8.0, deliver_max_wait=40.0, db_path=None,
             enable_auto=None, auto_enable_retries=3, auto_enable_gap=0.4,
             allow_refresh=True, max_refresh_per_run=20, flag_color=DEFAULT_FLAG_COLOR,
             flag_template_id=None, refresh_poll_timeout=10.0, state_path=None, stop_path=None,
             deliver_batch_min=6, deliver_batch_wait_seconds=0.0, unknown_grace_seconds=180.0):
    """Continuous orchestration loop (0/None max_cycles/max_seconds = unlimited).

    Stops only on runs/loop.stop, true idle (no deliverable ready, no active 103,
    no safe board candidate), or hard status gates. Per-item recoverable failures
    are logged and skipped/cooldown-retried without terminating the loop. Every
    tick incrementally updates runs/loop_live_state.json for live monitoring.

    Per cycle: fresh observe -> hard gates -> (1) deliver ready state-104 tasks first ->
    (2) take from the call board regardless of active 103 tasks, repeating until the
    board has no safe candidate or the server explicitly refuses (f:false) ->
    (3) hunt: order maps by total remaining demand (desc, ties by mapId asc); stay on
    the current map while it still has remaining>0 targets, otherwise free-teleport to
    the highest-demand map, then read the built-in auto battle state; only on a wild
    target map, if safely known off (autoKnown is true and auto is false), call the
    official enable entry and confirm auto is true; we never stop or disable the
    user's built-in auto battle.

    Blue-flag refresh (user-authorized 2026-12-18): when the board yields no safe
    takeable candidate (or all candidates are unsafe/held/already tried) and
    allow_refresh is on with a remaining per-run budget, the loop calls the official
    g.ask('initCBByItem',[flag_color]) once per refresh via Board0172.refresh(); the
    action is claimed in the attempts ledger as kind='flag' BEFORE sending, never
    retried on timeout/error, and a structured usage record is appended to
    report['usageLog'] (itemId/name/k/before/after/consumed/actionId/reply/reason/at).
    A server f:false (or no-flag refusal) ends refreshing for the run and goes hunting.

    Every take/finish is single-shot and claimed in AttemptStore before sending.
    """
    sleep_fn = sleep or time.sleep
    clock_fn = clock or time.monotonic
    t0 = clock_fn()
    effective_flag_color = flag_color if (isinstance(flag_color, int) and not isinstance(flag_color, bool) and flag_color in CALLBOARD_FLAGS) else DEFAULT_FLAG_COLOR
    effective_flag_item = flag_item_for(effective_flag_color)
    if isinstance(flag_template_id, int) and not isinstance(flag_template_id, bool) and flag_template_id > 0 and flag_template_id in CALLBOARD_FLAGS.values():
        # Caller may pass an explicit template id; it only pins the recorded itemId,
        # the color index k sent to initCBByItem still comes from flag_color/effective_flag_color.
        effective_flag_item = flag_template_id

    if runs_dir is None:
        runs_dir = getattr(runner, "runs_dir", None) or bh.DEFAULT_RUNS
    runs_dir = Path(runs_dir)
    if max_cycles is None:
        max_cycles = 0
    if max_seconds is None:
        max_seconds = 0
    try:
        batch_min_eff = max(0, int(deliver_batch_min or 0))
    except Exception:
        batch_min_eff = 6
    try:
        wait_cap = float(deliver_batch_wait_seconds or 0.0)
    except Exception:
        wait_cap = 0.0
    if wait_cap < 0:
        wait_cap = 0.0
    try:
        unknown_grace_eff = float(unknown_grace_seconds)
    except Exception:
        unknown_grace_eff = 180.0
    if unknown_grace_eff < 0:
        unknown_grace_eff = 0.0
    state_path = Path(state_path) if state_path is not None else runs_dir / "loop_live_state.json"
    stop_path = Path(stop_path) if stop_path is not None else runs_dir / "loop.stop"
    pid = getattr(getattr(runner, "transport", None), "pid", None)

    report = {
        "ok": False,
        "outcome": "not_started",
        "startedAt": bh.now_iso(),
        "finishedAt": None,
        "pid": pid,
        "mapId": None,
        "player": None,
        "ticks": [],
        "delivered": [],
        "cycleReset": [],
        "takeCycleReset": [],
        "taken": [],
        "skipped": [],
        "blocked": [],
        "autoLast": {},
        "lastError": None,
        "cycles": 0,
        "usageLog": [],
        "refreshes": [],
        "refreshErrors": [],
        "deliverErrors": [],
        "batches": [],
        "mapTotals": [],
        "huntOrder": [],
        "config": {
            "max_cycles": max_cycles, "max_seconds": max_seconds, "poll_interval": poll_interval,
            "arrive_wait": arrive_wait, "npc_distance": npc_distance,
            "submit_gap_min": submit_gap_min, "submit_gap_max": submit_gap_max,
            "finish_wait": finish_wait, "take_wait": take_wait, "wait_auto_seconds": wait_auto_seconds,
            "allow_take": allow_take, "allow_hunt": allow_hunt, "allow_deliver": allow_deliver,
            "max_takes_per_run": max_takes_per_run, "teleport_wait": teleport_wait,
            "deliver_max_wait": deliver_max_wait,
            "allow_refresh": bool(allow_refresh), "max_refresh_per_run": max_refresh_per_run,
            "flag_color": effective_flag_color, "flag_template_id": effective_flag_item,
            "state_path": str(state_path), "stop_path": str(stop_path),
            "deliver_batch_min": deliver_batch_min, "deliver_batch_wait_seconds": deliver_batch_wait_seconds,
            "deliver_batch_min_effective": batch_min_eff, "unknown_grace_seconds": unknown_grace_eff,
        },
    }

    if log_path is None:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        log_path = runs_dir / ("loop_%s.json" % stamp)
    else:
        log_path = Path(log_path)

    auto_last = {}
    blocked_seen = set()
    skipped_seen = set()
    run_unresolved = set()
    run_deliver_cooldown = {}
    force_deliver_batch = False
    deliver_batch_first_seen = None
    pending_deliver = {"count": 0, "qids": [], "since": None, "reason": None}
    outcome = None
    ok = False
    cycles = 0
    took_this_run = 0
    auto_deadline = None
    auto_enable_attempts = 0
    auto_enable_calls = 0
    waiting_state = False
    # --- blue-flag refresh state (per run) ---
    refresh_count = 0
    refresh_closed = not bool(allow_refresh)
    refresh_close_reason = None if allow_refresh else "refresh_disabled"

    def _flag_name(item_id, k):
        if item_id == DEFAULT_FLAG_TEMPLATE and k == DEFAULT_FLAG_COLOR:
            return FLAG_NAMES.get(k, "东玄令旗")
        return FLAG_NAMES.get(k, "flag_%s" % item_id)

    def _safe_read_npc(nid):
        if not _is_int(nid):
            return {"ok": False, "reason": "finishNpc_invalid"}
        try:
            return runner.read_npc(nid)
        except Exception as exc:
            return {"ok": False, "reason": "read_npc_exception:%s:%s" % (type(exc).__name__, str(exc)[:120])}

    def _safe_observe(fallback=None):
        try:
            return runner.observe()
        except Exception as exc:
            return fallback if fallback is not None else {"ready": False, "reason": "observe_exception:%s:%s" % (type(exc).__name__, str(exc)[:120])}

    def snapshot(phase, st, plan_sum=None):
        sc = (st.get("scene") if isinstance(st, dict) else None) or {}
        quests = st.get("quests") if isinstance(st, dict) else None
        active_pairs = []
        if isinstance(quests, list):
            for q in quests:
                if isinstance(q, dict) and q.get("state") == 103:
                    active_pairs.append([q.get("qid"), q.get("state")])
        ready_list = []
        if isinstance(st, dict) and st.get("ready"):
            try:
                ready_list = classify_ready(st, getattr(runner, "attempts", None))[0]
            except Exception:
                ready_list = []
        return {
            "t": round(clock_fn() - t0, 3),
            "phase": phase,
            "mapId": sc.get("mapId"),
            "inBattle": sc.get("inBattle"),
            "fighting": sc.get("fighting"),
            "paused": sc.get("paused"),
            "auto": auto_last.get("auto") if isinstance(auto_last, dict) else None,
            "autoKnown": auto_last.get("autoKnown") if isinstance(auto_last, dict) else None,
            "autoPlayed": auto_last.get("autoPlayed") if isinstance(auto_last, dict) else None,
            "ready": ready_list,
            "active": active_pairs,
            "byMap": list((plan_sum or {}).get("byMap") or []),
            "mapTotals": list((plan_sum or {}).get("mapTotals") or []),
            "huntOrder": list((plan_sum or {}).get("huntOrder") or []),
            "take": None,
            "teleport": None,
            "deliver": None,
            "cycleReset": None,
            "takeCycleReset": None,
            "refresh": None,
            "action": None,
        }

    def _write_state(tick=None, final=False):
        try:
            t = tick if isinstance(tick, dict) else {}
            mt = report.get("mapTotals") or (t.get("mapTotals") if isinstance(t.get("mapTotals"), list) else [])
            map_pairs = [[r.get("mapId"), r.get("totalRemaining")] for r in mt if isinstance(r, dict)]
            active_list = t.get("active") if isinstance(t.get("active"), list) else []
            delivered = [{"qid": d.get("qid"), "actionId": d.get("actionId"),
                          "npcId": d.get("npcId"), "npcMapId": d.get("npcMapId"),
                          "qn": (d.get("response") or {}).get("qn") if isinstance(d.get("response"), dict) else None,
                          "distance": (round(d["distance"], 2) if isinstance(d.get("distance"), (int, float)) and not isinstance(d.get("distance"), bool) else d.get("distance"))}
                         for d in report["delivered"]]
            taken = [{"key": x.get("key"), "qid": x.get("qid"), "actionId": x.get("actionId")} for x in report["taken"]]
            usage = [{"itemId": u.get("itemId"), "before": u.get("beforeCount", u.get("before")),
                      "after": u.get("afterCount", u.get("after")), "consumed": u.get("consumed"),
                      "actionId": u.get("actionId"), "status": u.get("outcome")} for u in report["usageLog"] if isinstance(u, dict)]
            last_take = None
            for tk in reversed(report["ticks"]):
                tt = tk.get("take") if isinstance(tk, dict) else None
                if isinstance(tt, dict) and (tt.get("outcome") is not None or tt.get("key") is not None):
                    last_take = {"key": tt.get("key"), "qid": tt.get("qid"), "outcome": tt.get("outcome")}
                    break
            ld = report.get("lastDeliver") if isinstance(report.get("lastDeliver"), dict) else None
            state = {
                "updatedAt": bh.now_iso(), "pid": pid, "cycles": cycles,
                "phase": t.get("phase"), "mapId": t.get("mapId", report.get("mapId")),
                "inBattle": t.get("inBattle"), "fighting": t.get("fighting"),
                "auto": t.get("auto"), "autoKnown": t.get("autoKnown"), "autoPlayed": t.get("autoPlayed"),
                "ready": t.get("ready") if isinstance(t.get("ready"), list) else [],
                "activeCount": len(active_list), "active": active_list,
                "mapTotals": map_pairs, "huntOrder": report.get("huntOrder") or [],
                "lastAction": t.get("action"),
                "lastDeliver": ({"qid": ld.get("qid"), "outcome": ld.get("outcome")} if ld else None),
                "lastTake": last_take,
                "deliveredCount": len(delivered), "takenCount": len(taken),
                "delivered": delivered, "taken": taken, "usageLog": usage,
                "deliverBatchMin": batch_min_eff, "deliverBatchWaitSeconds": wait_cap,
                "pendingDeliver": pending_deliver.get("count", 0),
                "pendingDeliverQids": list(pending_deliver.get("qids") or []),
                "pendingDeliverSince": pending_deliver.get("since"),
                "pendingDeliverReason": pending_deliver.get("reason"),
                "lastDeliverBatch": report.get("lastDeliverBatch"),
                "batches": list(report.get("batches") or [])[-12:],
                "unknownCount": int(report.get("unknownCount") or 0),
                "unknownWait": report.get("unknownWait"),
                "lastError": report.get("lastError"),
                "outcome": (report.get("outcome") if final else None),
            }
            bh.atomic_write(Path(state_path), state)
        except Exception:
            pass

    def append_tick(tick):
        report["ticks"].append(tick)
        _write_state(tick)

    try:
        if isinstance(max_cycles, bool) or not isinstance(max_cycles, (int, float)) or max_cycles < 0:
            outcome, ok = "bad_max_cycles", False
        elif isinstance(max_seconds, bool) or not isinstance(max_seconds, (int, float)) or max_seconds < 0:
            outcome, ok = "bad_max_seconds", False

        _write_state({})
        while outcome is None:
            if stop_path.exists():
                outcome, ok = "stopped_by_user", True
                report["ticks"].append({"t": round(clock_fn() - t0, 3), "phase": "stop", "action": "stopped_by_user_stop_file"})
                break
            if max_cycles and max_cycles > 0 and cycles >= max_cycles:
                outcome, ok = ("waiting_server_state" if waiting_state else "max_cycles"), False
                break
            if max_seconds and max_seconds > 0 and clock_fn() - t0 >= max_seconds:
                outcome, ok = ("waiting_server_state" if waiting_state else "max_seconds"), False
                break
            cycles += 1
            report["cycles"] = cycles
            waiting_state = False

            # ---- fresh observation with transient not-ready grace ----
            st = None
            unknown_started = None
            unknown_n = 0
            unknown_stop = False
            while True:
                if stop_path.exists():
                    outcome, ok = "stopped_by_user", True
                    report["ticks"].append({"t": round(clock_fn() - t0, 3), "phase": "stop", "action": "stopped_by_user_stop_file"})
                    unknown_stop = True
                    break
                if max_seconds and max_seconds > 0 and clock_fn() - t0 >= max_seconds:
                    outcome, ok = ("waiting_server_state" if waiting_state else "max_seconds"), False
                    unknown_stop = True
                    break
                st = _safe_observe()
                if isinstance(st, dict) and st.get("ready"):
                    break
                reason = (st or {}).get("reason") if isinstance(st, dict) else "non_dict_observe"
                if unknown_started is None:
                    unknown_started = clock_fn()
                unknown_n += 1
                report["unknownCount"] = int(report.get("unknownCount") or 0) + 1
                report["lastError"] = "status_not_ready:%s" % (reason,)
                elapsed = clock_fn() - unknown_started
                tick_u = {"t": round(clock_fn() - t0, 3), "phase": "unknown_wait", "action": "unknown_wait_retry",
                          "reason": _trunc(reason, 160), "attempt": unknown_n, "elapsed": round(elapsed, 2),
                          "graceSeconds": unknown_grace_eff,
                          "mapId": (st or {}).get("scene", {}).get("mapId") if isinstance(st, dict) and isinstance(st.get("scene"), dict) else None}
                try:
                    import psutil as _psu
                    alive_pids = [p.pid for p in _psu.process_iter(["pid", "name"]) if p.info.get("name") == "MCGame.exe"]
                    tick_u["mcgamePids"] = alive_pids
                    tick_u["pidAlive"] = pid in alive_pids
                    if pid not in alive_pids and alive_pids:
                        tick_u["hint"] = "runner_pid_gone_other_mcgame_running_restart_required"
                except Exception:
                    pass
                if elapsed >= unknown_grace_eff:
                    tick_u["action"] = "unknown_status_persistent_stop"
                    append_tick(tick_u)
                    report["unknownWait"] = {"attempts": unknown_n, "seconds": round(elapsed, 2), "reason": _trunc(reason, 160), "recovered": False}
                    outcome, ok = "unknown_status_persistent", False
                    unknown_stop = True
                    break
                append_tick(tick_u)
                sleep_fn(max(0.05, float(poll_interval)))
            if unknown_stop:
                break
            if unknown_n:
                report["unknownWait"] = {"attempts": unknown_n, "seconds": round(clock_fn() - unknown_started, 2), "recovered": True, "at": bh.now_iso()}
                report["lastError"] = None
            sc = st.get("scene") if isinstance(st.get("scene"), dict) else {}
            player = st.get("player") if isinstance(st.get("player"), dict) else {}
            report["mapId"] = sc.get("mapId")
            report["player"] = {k: player.get(k) for k in ("name", "currentHp", "posMapId", "posX", "posY") if k in player}

            hp = bh.to_number(player.get("currentHp"))
            if hp is None or hp <= 0:
                tick = snapshot("gate", st)
                tick["action"] = "player_hp_unknown_or_dead"
                append_tick(tick)
                outcome, ok = "player_hp_unknown_or_dead", False
                break
            if sc.get("taskSweep") is not False:
                tick = snapshot("gate", st)
                tick["action"] = "task_sweep_or_unknown_stop"
                append_tick(tick)
                outcome, ok = "task_sweep_or_unknown_stop", False
                break
            if not all(isinstance(sc.get(k), bool) for k in ("inBattle", "fighting", "paused")):
                tick = snapshot("gate", st)
                tick["action"] = "scene_state_unknown_stop"
                append_tick(tick)
                outcome, ok = "scene_state_unknown", False
                break
            if sc.get("inBattle") is True or sc.get("fighting") is True or sc.get("paused") is True:
                tick = snapshot("wait_battle", st)
                tick["action"] = "wait_battle_or_paused"
                append_tick(tick)
                sleep_fn(max(0.0, float(poll_interval)))
                continue

            attempts = getattr(runner, "attempts", None)

            # ---- 1) delivery first ----
            ready_qids, blocked_qids = classify_ready(st, attempts)
            for b in blocked_qids:
                entry = {"qid": b["qid"], "reason": b.get("reason") or "blocked_prior_attempt"}
                entry.update(_attempt_brief(attempts, "finish", b["qid"]))
                _add_unique(report["blocked"], blocked_seen, entry, sig="finish:%s" % b["qid"])
            now_deliv = clock_fn()
            for _q in list(run_deliver_cooldown.keys()):
                if now_deliv >= run_deliver_cooldown.get(_q, 0):
                    run_deliver_cooldown.pop(_q, None)
            deliverable = [q for q in ready_qids if q not in run_unresolved and q not in run_deliver_cooldown]
            if allow_deliver:
                if deliverable:
                    pending_deliver.update({"count": len(deliverable), "qids": list(deliverable),
                                            "since": pending_deliver.get("since") or bh.now_iso(), "reason": "ready"})
                else:
                    pending_deliver.update({"count": 0, "qids": [], "since": None, "reason": None})
                    deliver_batch_first_seen = None
                    force_deliver_batch = False
            if deliverable and allow_deliver:
                plan_b = plan_hunt(st, db_path=db_path)
                active_b = list(plan_b.get("activeQids") or []) if isinstance(plan_b, dict) else []
                huntable_b = bool((plan_b or {}).get("byMap")) if isinstance(plan_b, dict) else False
                can_advance = huntable_b
                if len(deliverable) < batch_min_eff and not force_deliver_batch:
                    if deliver_batch_first_seen is None:
                        deliver_batch_first_seen = clock_fn()
                    timed_out = wait_cap > 0 and (clock_fn() - deliver_batch_first_seen) >= wait_cap
                    if not timed_out:
                        if can_advance:
                            tick = snapshot("deliver_wait", st)
                            tick["deliverBatch"] = {"ready": deliverable, "count": len(deliverable), "batchMin": batch_min_eff,
                                                    "active": len(active_b), "huntableMaps": len((plan_b or {}).get("byMap") or []),
                                                    "deferred": True, "reason": "accumulate_with_active"}
                            tick["action"] = "deliver_batch_deferred_accumulate"
                            append_tick(tick)
                            pending_deliver.update({"count": len(deliverable), "qids": list(deliverable),
                                                    "since": pending_deliver.get("since") or bh.now_iso(),
                                                    "reason": "accumulate_with_active"})
                            deliverable = []
                        elif allow_take:
                            tick = snapshot("deliver_wait", st)
                            tick["deliverBatch"] = {"ready": deliverable, "count": len(deliverable), "batchMin": batch_min_eff,
                                                    "active": len(active_b), "huntableMaps": 0, "deferred": True, "reason": "await_board_or_force"}
                            tick["action"] = "deliver_batch_deferred_await_board"
                            append_tick(tick)
                            pending_deliver.update({"count": len(deliverable), "qids": list(deliverable),
                                                    "since": pending_deliver.get("since") or bh.now_iso(),
                                                    "reason": "await_board_or_force"})
                            deliverable = []
                        else:
                            force_deliver_batch = True
                            pending_deliver["reason"] = "force_no_take"
                    else:
                        force_deliver_batch = True
                        pending_deliver["reason"] = "wait_cap_elapsed"
                if deliverable:
                    deliver_batch_first_seen = None
                    force_deliver_batch = False
                    pending_deliver.update({"count": len(deliverable), "qids": list(deliverable),
                                            "since": pending_deliver.get("since") or bh.now_iso(), "reason": "delivering"})
                    infos = []
                    for qid0 in deliverable:
                        q0 = _find_qid(st, qid0) or {}
                        npc0 = q0.get("finishNpc")
                        if not _is_int(npc0):
                            nid_num = bh.norm_id(npc0)
                            npc0 = nid_num if _is_int(nid_num) else npc0
                        static0 = None
                        if _is_int(npc0):
                            try:
                                static0 = npc_delivery_info(npc0, db_path=db_path)
                            except Exception:
                                static0 = None
                        tm0 = static0.get("mapId") if isinstance(static0, dict) else None
                        if not _is_int(tm0):
                            rt_probe0 = _safe_read_npc(npc0)
                            if isinstance(rt_probe0, dict) and rt_probe0.get("ok") is True and _is_int(rt_probe0.get("mapId")):
                                tm0 = rt_probe0["mapId"]
                        if not _is_int(tm0) or tm0 <= 0:
                            run_unresolved.add(qid0)
                            entry = {"qid": qid0, "reason": "unresolved_npc_map", "npcId": npc0}
                            _add_unique(report["blocked"], blocked_seen, entry, sig="unresolved:%s" % qid0)
                            continue
                        infos.append({"qid": qid0, "npc_id": npc0, "target_map": tm0})
                    map_groups = {}
                    for inf in infos:
                        map_groups.setdefault(inf["target_map"], []).append(inf)
                    cur0 = sc.get("mapId")
                    ordered_maps = sorted(map_groups.keys(), key=lambda m: (0 if m == cur0 else 1, -len(map_groups[m]), m))
                    batch_plan = []
                    for m in ordered_maps:
                        ng = {}
                        for inf in map_groups[m]:
                            ng.setdefault(inf["npc_id"], []).append(inf)
                        for npid in sorted(ng.keys(), key=lambda v: (not _is_int(v), v if _is_int(v) else 0, str(v))):
                            lst = sorted(ng[npid], key=lambda x: (x.get("qid") is None, x.get("qid") if isinstance(x.get("qid"), int) else 0))
                            for inf in lst:
                                inf["batchMap"] = m
                                inf["batchNpc"] = npid
                                batch_plan.append(inf)
                    report["lastDeliverBatch"] = {"count": len(batch_plan), "maps": ordered_maps,
                                                  "qids": [x["qid"] for x in batch_plan], "at": bh.now_iso()}
                    current_map = cur0
                    batch_started_at = bh.now_iso()
                    batch_delivered_before = len(report["delivered"])
                    batch_errors_before = len(report.get("deliverErrors") or [])
                    batch_teleports = []
                    failed_maps = set()
                    for inf in batch_plan:
                        qid = inf["qid"]
                        npc_id = inf["npc_id"]
                        target_map = inf["target_map"]
                        q = _find_qid(st, qid) or {}
                        tick = snapshot("deliver", st)
                        tick["deliverBatch"] = {"count": len(batch_plan), "qid": qid, "targetMap": target_map, "npcId": npc_id}
                        cur_map = current_map
                        tpsum = None
                        if target_map in failed_maps:
                            run_unresolved.add(qid)
                            report.setdefault("deliverErrors", []).append({"qid": qid, "outcome": "teleport_failed_map_skipped", "target": target_map, "at": bh.now_iso()})
                            _add_unique(report["blocked"], blocked_seen, {"qid": qid, "reason": "deliver_failed:teleport_failed_map_skipped", "at": bh.now_iso()}, sig="deliver_failed:%s:teleport_failed_map_skipped" % qid)
                            tick["action"] = "deliver_teleport_map_skipped_continue"
                            append_tick(tick)
                            continue
                        if cur_map != target_map:
                            tp_poll = min(float(poll_interval), 0.5) if poll_interval and poll_interval > 0 else 0.05
                            tp = a172.Teleport0172(runner).teleport(int(target_map), expect_map=cur_map,
                                                                      wait_s=teleport_wait, poll_interval=tp_poll)
                            tpsum = _teleport_summary(tp, int(target_map), cur_map)
                            tick["teleport"] = tpsum
                            if not tpsum["ok"]:
                                report["lastError"] = "teleport_failed:%s" % (tpsum.get("outcome") or "")
                                report.setdefault("deliverErrors", []).append({"qid": qid, "outcome": "teleport_failed", "target": target_map, "reason": tpsum.get("outcome"), "at": bh.now_iso()})
                                run_unresolved.add(qid)
                                failed_maps.add(target_map)
                                _add_unique(report["blocked"], blocked_seen, {"qid": qid, "reason": "deliver_failed:teleport_failed", "at": bh.now_iso()}, sig="deliver_failed:%s:teleport_failed" % qid)
                                tick["action"] = "deliver_teleport_failed_continue"
                                append_tick(tick)
                                continue
                            current_map = target_map
                            batch_teleports.append(int(target_map))
                            tick["mapId"] = target_map
                        npc_wait_s = float(teleport_wait) if (isinstance(tpsum, dict) and tpsum.get("ok")) else 1.5
                        npc_t0 = clock_fn()
                        npc_deadline = npc_t0 + max(0.0, npc_wait_s)
                        npc_chk = {"ok": False, "reason": "finishNpc_invalid"} if not _is_int(npc_id) else {}
                        while True:
                            npc_chk = _safe_read_npc(npc_id)
                            if isinstance(npc_chk, dict) and npc_chk.get("ok") is True:
                                break
                            if clock_fn() >= npc_deadline:
                                break
                            sleep_fn(0.3)
                        tick["npcCheck"] = {"ok": bool(npc_chk.get("ok")) if isinstance(npc_chk, dict) else False,
                                            "id": npc_chk.get("id") if isinstance(npc_chk, dict) else None,
                                            "mapId": npc_chk.get("mapId") if isinstance(npc_chk, dict) else None,
                                            "waitedMs": round((clock_fn() - npc_t0) * 1000.0, 1),
                                            "reason": _trunc(npc_chk.get("reason"), 160) if isinstance(npc_chk, dict) else "bad_read_npc"}
                        pre_t0 = clock_fn()
                        pre_last = None
                        pre_near_stable = False
                        pre_deadline = pre_t0 + max(0.0, float(teleport_wait))
                        while True:
                            stp = _safe_observe(fallback={"ready": False, "reason": "observe_unavailable"}) if callable(getattr(runner, "observe", None)) else None
                            if isinstance(stp, dict) and stp.get("ready"):
                                scp = stp.get("scene") or {}
                                pp = stp.get("player") or {}
                                px, py = bh.to_number(pp.get("posX")), bh.to_number(pp.get("posY"))
                                npc_now = _safe_read_npc(npc_id)
                                if (scp.get("mapId") == target_map and px is not None and py is not None
                                        and isinstance(npc_now, dict) and npc_now.get("ok") is True
                                        and npc_now.get("mapId") == target_map):
                                    nx, ny = bh.to_number(npc_now.get("x")), bh.to_number(npc_now.get("y"))
                                    if nx is not None and ny is not None:
                                        dist_now = math.hypot(px - nx, py - ny)
                                        same_pos = (isinstance(pre_last, dict) and pre_last.get("pos") is not None
                                                    and abs(px - pre_last["pos"][0]) < 0.5 and abs(py - pre_last["pos"][1]) < 0.5)
                                        pre_last = {"mapId": scp.get("mapId"), "pos": [px, py], "npc": [nx, ny],
                                                    "distance": round(dist_now, 2), "samePos": same_pos}
                                        if dist_now <= float(npc_distance):
                                            if same_pos:
                                                pre_near_stable = True
                                                break
                                        else:
                                            break
                            if clock_fn() >= pre_deadline:
                                break
                            sleep_fn(0.4)
                        tick["preDeliver"] = {"ok": pre_near_stable, "waitedMs": round((clock_fn() - pre_t0) * 1000.0, 1),
                                              "last": pre_last}
                        cycle_reset = None
                        if needs_cycle_reset(attempts, qid):
                            archive_fn = getattr(attempts, "archive_finish_cycle", None)
                            arch = None
                            arch_err = None
                            if callable(archive_fn):
                                try:
                                    arch = archive_fn(qid)
                                except Exception as exc:
                                    arch_err = "%s:%s" % (type(exc).__name__, str(exc)[:160])
                            else:
                                arch_err = "archive_finish_cycle_unavailable"
                            if not isinstance(arch, dict) or attempt_recorded(attempts, "finish", qid):
                                tick["cycleReset"] = {"qid": qid, "ok": False, "reason": arch_err or "archive_failed_or_finish_still_present"}
                                tick["action"] = "deliver_cycle_archive_failed_continue"
                                append_tick(tick)
                                report["lastError"] = "cycle_archive_failed:" + str(arch_err or "archive_failed")
                                report.setdefault("deliverErrors", []).append({"qid": qid, "outcome": "cycle_archive_failed", "reason": arch_err or "archive_failed", "at": bh.now_iso()})
                                run_unresolved.add(qid)
                                _add_unique(report["blocked"], blocked_seen, {"qid": qid, "reason": "deliver_failed:cycle_archive_failed", "at": bh.now_iso()}, sig="deliver_failed:%s:cycle_archive_failed" % qid)
                                continue
                            cycle_reset = {"qid": qid, "ok": True,
                                           "archivedActionId": arch.get("archivedActionId"),
                                           "archivedStatus": arch.get("archivedStatus"),
                                           "archivedAt": arch.get("archivedAt"),
                                           "archiveReason": arch.get("archiveReason"),
                                           "archivedCount": arch.get("archivedCount")}
                            tick["cycleReset"] = cycle_reset
                            report["cycleReset"].append(cycle_reset)
                        allow_distance_retry = False
                        try:
                            cinfo = finish_cycle_info(attempts, qid)
                            if (not needs_cycle_reset(attempts, qid)) and cinfo.get("hasFinish") and cinfo.get("distanceRetryable") is True:
                                allow_distance_retry = True
                        except Exception:
                            allow_distance_retry = False
                        tick["distanceRetry"] = allow_distance_retry
                        try:
                            res = runner.deliver(qid, max_wait=deliver_max_wait, poll_interval=poll_interval,
                                                 npc_distance=npc_distance,
                                                 retry_rejected_distance=allow_distance_retry,
                                                 attempts=(2 if allow_distance_retry else 12), arrive_wait=arrive_wait)
                        except Exception as exc:
                            res = {"ok": False, "outcome": "deliver_exception",
                                   "reason": "%s:%s" % (type(exc).__name__, str(exc)[:160])}
                        dsum = _deliver_summary(res, qid)
                        tick["deliver"] = dsum
                        report["lastDeliver"] = dsum
                        if dsum["ok"]:
                            entry = {"qid": qid, "actionId": dsum.get("actionId"), "response": dsum.get("response"),
                                     "distance": dsum.get("distance"), "npcId": npc_id, "npcMapId": target_map,
                                     "teleported": tpsum, "cycleReset": cycle_reset, "at": bh.now_iso()}
                            report["delivered"].append(entry)
                            tick["action"] = "delivered"
                            append_tick(tick)
                            current_map = target_map
                            continue
                        derr_out = dsum.get("outcome") or "deliver_failed"
                        report["lastError"] = "deliver:" + str(derr_out)
                        report.setdefault("deliverErrors", []).append({"qid": qid, "outcome": derr_out, "reason": dsum.get("reason"), "actionId": dsum.get("actionId"), "at": bh.now_iso()})
                        run_unresolved.add(qid)
                        _add_unique(report["blocked"], blocked_seen, {"qid": qid, "reason": "deliver_failed:" + str(derr_out), "outcome": derr_out, "actionId": dsum.get("actionId"), "at": bh.now_iso()}, sig="deliver_failed:%s:%s" % (qid, derr_out))
                        tick["action"] = "deliver_failed_continue"
                        append_tick(tick)
                        continue
                    batch_summary = {
                        "at": batch_started_at, "planned": len(batch_plan), "maps": ordered_maps,
                        "qids": [x["qid"] for x in batch_plan],
                        "order": [[x.get("batchMap"), x.get("batchNpc"), x.get("qid")] for x in batch_plan],
                        "deliveredQids": [d.get("qid") for d in report["delivered"][batch_delivered_before:]],
                        "deliveredCount": len(report["delivered"]) - batch_delivered_before,
                        "failedCount": len(report.get("deliverErrors") or []) - batch_errors_before,
                        "teleports": batch_teleports,
                    }
                    report["batches"].append(batch_summary)
                    report["lastDeliverBatch"] = dict(report.get("lastDeliverBatch") or {}, deliveredCount=batch_summary["deliveredCount"],
                                                      failedCount=batch_summary["failedCount"], finishedAt=bh.now_iso())
                    pending_deliver.update({"count": 0, "qids": [], "since": None, "reason": None})
                    continue

            # plan snapshot for tick records (recomputed below after any take)
            plan0 = plan_hunt(st, db_path=db_path)
            plan_sum = summarize_plan(plan0)

            # ---- 2) take phase: every cycle, regardless of active 103 tasks ----
            take_outcome = None
            stop_outer = False

            def _try_flag_refresh(board, why, st_now, plan_sum_now):
                """One official blue-flag refresh via g.ask('initCBByItem',[k]); returns dict.

                Returns {"attempted": bool, "ok": bool, "stop": bool, "reply": dict|None,
                "reason": str|None}. stop=True means the loop must stop refreshing for this
                run (timeout/error/f:false/no_flag/limit/disabled) and go hunt.
                """
                nonlocal refresh_count, refresh_closed, refresh_close_reason
                nonlocal outcome, ok, stop_outer
                tick = snapshot("take", st_now, plan_sum_now)
                tick["take"] = {"op": "none", "k": effective_flag_color}
                if refresh_closed:
                    tick["refresh"] = {"outcome": "closed", "reason": refresh_close_reason}
                    tick["take"]["outcome"] = "refresh_closed"
                    tick["action"] = "take_no_safe_candidates_go_hunt"
                    append_tick(tick)
                    return {"attempted": False, "ok": False, "stop": True, "reply": None, "reason": refresh_close_reason}
                if refresh_count >= int(max_refresh_per_run):
                    refresh_closed, refresh_close_reason = True, "max_refresh_per_run"
                    tick["refresh"] = {"outcome": "limit", "reason": "max_refresh_per_run", "count": refresh_count}
                    tick["take"]["outcome"] = "refresh_limit"
                    tick["action"] = "take_no_safe_candidates_go_hunt"
                    append_tick(tick)
                    return {"attempted": False, "ok": False, "stop": True, "reply": None, "reason": "max_refresh_per_run"}
                # Read-only pre-check BEFORE claiming: itemNum(29, flag) via op=cbflagcount.
                # Zero flags / unknown count => nothing is sent, nothing is claimed, the
                # attempts ledger is not touched; refreshing stops for this run.
                tick["take"]["op"] = "cbflagcount"
                try:
                    fc = board.flag_count(effective_flag_color, poll_timeout=refresh_poll_timeout)
                except Exception as exc:
                    fc = {"ok": False, "known": False, "count": None,
                          "reason": "transport_error:%s:%s" % (type(exc).__name__, str(exc)[:120])}
                fc_count = fc.get("count") if isinstance(fc, dict) else None
                fc_ok = (isinstance(fc, dict) and fc.get("ok") is True and fc.get("known") is True
                         and isinstance(fc_count, (int, float)) and not isinstance(fc_count, bool)
                         and fc_count == fc_count and fc_count >= 0)
                if not fc_ok:
                    reason_c = str((fc or {}).get("reason") or "flag_count_unknown") if isinstance(fc, dict) else "bad_flag_count_result"
                    refresh_closed, refresh_close_reason = True, "flag_count_unknown"
                    tick["refresh"] = {"outcome": "precheck_failed", "reason": _trunc(reason_c, 120),
                                       "itemId": effective_flag_item, "k": effective_flag_color,
                                       "serverReceived": False, "claimed": False}
                    tick["take"].update({"outcome": "refresh_precheck_failed", "reason": _trunc(reason_c, 120)})
                    tick["action"] = "take_refresh_precheck_failed_go_hunt"
                    append_tick(tick)
                    return {"attempted": False, "ok": False, "stop": True, "reply": None, "reason": "flag_count_unknown"}
                if fc_count < 1:
                    refresh_closed, refresh_close_reason = True, "no_flag"
                    tick["refresh"] = {"outcome": "no_flag", "itemId": fc.get("itemId", effective_flag_item),
                                       "k": effective_flag_color, "flagCount": fc_count,
                                       "serverReceived": False, "claimed": False}
                    tick["take"].update({"outcome": "refresh_no_flag", "flagCount": fc_count, "claimed": False})
                    tick["action"] = "take_refresh_no_flag_go_hunt"
                    append_tick(tick)
                    return {"attempted": False, "ok": False, "stop": True, "reply": None, "reason": "no_flag"}
                tick["take"]["flagCount"] = fc_count
                attempts = getattr(runner, "attempts", None)
                action_id = "r_" + uuid.uuid4().hex[:10]
                at_before = bh.now_iso()
                if attempts is None or not hasattr(attempts, "claim") or not hasattr(attempts, "record_result"):
                    outcome, ok, stop_outer = "attempts_store_unavailable", False, True
                    tick["action"] = "attempts_store_unavailable"
                    append_tick(tick)
                    return {"attempted": False, "ok": False, "stop": True, "reply": None, "reason": "attempts_store_unavailable"}
                # claim BEFORE sending: same action id is never re-sent, timeouts included.
                if not _ensure_flag_bucket(attempts):
                    outcome, ok, stop_outer = "attempts_store_unavailable", False, True
                    tick["action"] = "attempts_store_unavailable"
                    append_tick(tick)
                    return {"attempted": False, "ok": False, "stop": True, "reply": None, "reason": "attempts_store_unavailable"}
                attempts.claim("flag", action_id, {"kind": "flag_refresh", "itemId": effective_flag_item,
                                                    "itemName": _flag_name(effective_flag_item, effective_flag_color),
                                                    "k": effective_flag_color, "qid": None, "action_id": action_id,
                                                    "reason": why, "at": at_before})
                tick["take"]["op"] = "cbflag"
                refresh_count += 1
                try:
                    res = board.refresh(effective_flag_color, action_id, poll_timeout=refresh_poll_timeout)
                except Exception as exc:
                    res = {"ok": False, "f": None, "s": None, "reason": "transport_error:%s:%s" % (type(exc).__name__, str(exc)[:120]),
                           "id": action_id}
                if not isinstance(res, dict):
                    res = {"ok": False, "f": None, "s": None, "reason": "bad_refresh_result", "id": action_id}
                at_after = bh.now_iso()
                s_val = res.get("s")
                before_c = res.get("flagBefore")
                after_c = res.get("flagAfter")
                consumed = res.get("consumed")
                if consumed is None and isinstance(before_c, (int, float)) and isinstance(after_c, (int, float)) \
                        and not isinstance(before_c, bool) and not isinstance(after_c, bool):
                    consumed = before_c - after_c
                info = res.get("info")
                reason_txt = res.get("reason")
                raw = res.get("raw") if isinstance(res.get("raw"), dict) else {}
                reply_small = {"s": s_val, "f": res.get("f"), "n": res.get("n"), "t": res.get("t"),
                               "info": info, "flagBefore": before_c, "flagAfter": after_c, "consumed": consumed}
                if raw.get("r") is not None:
                    reply_small["r"] = _trunc(raw.get("r"), 120)
                new_items = []
                for it in res.get("items") or []:
                    if isinstance(it, dict):
                        new_items.append({"key": it.get("key"), "qid": it.get("qid"), "state": it.get("state"),
                                          "kinds": it.get("kinds"), "kindsUnknown": it.get("kindsUnknown"), "name": it.get("name")})
                usage = {"at": at_after, "kind": "flag_refresh", "itemId": res.get("itemId", effective_flag_item),
                         "name": _flag_name(res.get("itemId", effective_flag_item), effective_flag_color),
                         "k": effective_flag_color, "beforeCount": before_c, "afterCount": after_c,
                         "before": before_c, "after": after_c,
                         "consumed": consumed, "actionId": action_id, "reason": why,
                         "outcome": "success" if (res.get("ok") is True and s_val == "resolved") else ("refused" if s_val == "refused" else (s_val or "error")),
                         "reply": reply_small, "info": _trunc(info, 200), "candidates": new_items,
                         "s": s_val, "f": res.get("f")}
                report["usageLog"].append(usage)
                refresh_entry = {"actionId": action_id, "k": effective_flag_color, "itemId": usage["itemId"],
                                 "at": at_after, "outcome": usage["outcome"], "s": s_val, "f": res.get("f"),
                                 "info": _trunc(info, 200), "reason": _trunc(reason_txt, 200),
                                 "beforeCount": before_c, "afterCount": after_c,
                                 "before": before_c, "after": after_c, "consumed": consumed,
                                 "candidates": [{"key": c.get("key"), "qid": c.get("qid"), "state": c.get("state"),
                                                 "kinds": c.get("kinds"), "name": c.get("name")} for c in new_items],
                                 "n": res.get("n"), "t": res.get("t"), "why": why}
                report["refreshes"].append(refresh_entry)
                tick["refresh"] = dict(refresh_entry, usage=usage)

                if res.get("ok") is True and s_val == "resolved":
                    usage["outcome"] = "success"
                    # ledger: keep the record final; result is the reply summary.
                    try:
                        attempts.record_result("flag", action_id, {
                            "status": "success", "outcome": "success", "action_id": action_id,
                            "k": effective_flag_color, "itemId": usage["itemId"], "itemName": usage["name"],
                            "beforeCount": before_c, "afterCount": after_c, "consumed": consumed,
                            "response": reply_small, "info": _trunc(info, 200),
                            "candidateCount": len(new_items), "at": at_before, "updatedAt": at_after})
                    except Exception:
                        pass
                    tick["take"].update({"outcome": "refreshed", "actionId": action_id, "candidates": len(new_items),
                                         "n": res.get("n"), "t": res.get("t"), "flagBefore": before_c,
                                         "flagAfter": after_c, "consumed": consumed})
                    tick["action"] = "take_refresh_ok"
                    append_tick(tick)
                    return {"attempted": True, "ok": True, "stop": False, "reply": res, "reason": None}

                if s_val == "refused":
                    # template-side refusal (no_flag / item_unknown / bad k): nothing was sent.
                    refresh_closed, refresh_close_reason = True, ("no_flag" if reason_txt == "no_flag" else "refused_%s" % (reason_txt or ""))
                    usage["serverReceived"] = False
                    try:
                        attempts.record_result("flag", action_id, {
                            "status": "refused", "outcome": "refused", "serverReceived": False, "flagConfirmed": False,
                            "action_id": action_id, "k": effective_flag_color, "itemId": usage["itemId"],
                            "beforeCount": before_c, "afterCount": after_c, "consumed": 0,
                            "response": reply_small, "reason": _trunc(reason_txt, 200), "at": at_before, "updatedAt": at_after})
                    except Exception:
                        pass
                    tick["take"].update({"outcome": "refresh_refused", "actionId": action_id, "reason": _trunc(reason_txt, 120),
                                         "flagCount": before_c})
                    tick["action"] = "take_refresh_refused_go_hunt"
                    append_tick(tick)
                    return {"attempted": False, "ok": False, "stop": True, "reply": res, "reason": refresh_close_reason}

                if s_val == "resolved" and res.get("f") is False:
                    refresh_closed, refresh_close_reason = True, "f_false"
                    usage["outcome"] = "f_false"
                    refresh_entry["outcome"] = "f_false"
                    usage["serverReceived"] = True
                    usage["reasonClass"] = "server_f_false"
                    try:
                        attempts.record_result("flag", action_id, {
                            "status": "f_false", "outcome": "f_false", "serverReceived": True, "flagConfirmed": True,
                            "action_id": action_id, "k": effective_flag_color, "itemId": usage["itemId"],
                            "beforeCount": before_c, "afterCount": after_c, "consumed": consumed,
                            "response": reply_small, "info": _trunc(info, 200),
                            "reason": _trunc(reason_txt or info, 200), "at": at_before, "updatedAt": at_after})
                    except Exception:
                        pass
                    tick["take"].update({"outcome": "refresh_flag_false", "actionId": action_id, "f": False,
                                         "info": _trunc(info, 200), "reason": _trunc(reason_txt, 120)})
                    tick["action"] = "take_refresh_flag_false_go_hunt"
                    append_tick(tick)
                    report["lastError"] = "refresh_flag_false:%s" % (_trunc(reason_txt or info, 160) or "")
                    return {"attempted": True, "ok": False, "stop": True, "reply": res, "reason": "f_false"}

                low = str(reason_txt or "").lower()
                raw_r_low = str(raw.get("r") or "").lower()
                empty_zero = (s_val == "error" and consumed == 0
                              and isinstance(before_c, (int, float)) and isinstance(after_c, (int, float))
                              and not isinstance(before_c, bool) and not isinstance(after_c, bool)
                              and before_c == after_c)
                benign_empty = (empty_zero
                                and any(tok in (low + " " + raw_r_low) for tok in ("empty_reply", "no_candidates", "empty"))
                                and not any(tok in (low + " " + raw_r_low) for tok in ("timeout", "pending", "transport", "exception")))
                if benign_empty:
                    usage["serverReceived"] = False
                    usage["outcome"] = "empty_reply"
                    usage["reasonClass"] = "server_empty_reply_no_consumption"
                    refresh_entry["outcome"] = "empty_reply"
                    refresh_closed, refresh_close_reason = True, "empty_reply_no_result"
                    try:
                        attempts.record_result("flag", action_id, {
                            "status": "empty_reply", "outcome": "empty_reply", "serverReceived": False, "flagConfirmed": False,
                            "action_id": action_id, "k": effective_flag_color, "itemId": usage["itemId"],
                            "beforeCount": before_c, "afterCount": after_c, "consumed": 0,
                            "response": reply_small, "reason": _trunc(reason_txt or raw.get("r") or "empty_reply", 200),
                            "info": _trunc(info, 200), "at": at_before, "updatedAt": at_after})
                    except Exception:
                        pass
                    report.setdefault("refreshErrors", []).append({
                        "actionId": action_id, "at": at_after, "s": s_val,
                        "reason": _trunc(reason_txt or raw.get("r") or "empty_reply", 200),
                        "beforeCount": before_c, "afterCount": after_c, "consumed": 0,
                        "serverReceived": False, "handled": "non_fatal_empty_reply_go_hunt"})
                    tick["take"].update({"outcome": "refresh_empty_reply", "actionId": action_id, "s": s_val,
                                         "reason": _trunc(reason_txt or raw.get("r") or "empty_reply", 200),
                                         "consumed": 0, "flagBefore": before_c, "flagAfter": after_c})
                    tick["action"] = "take_refresh_empty_reply_go_hunt"
                    append_tick(tick)
                    return {"attempted": True, "ok": False, "stop": False, "reply": res, "reason": "empty_reply"}
                if s_val == "pending" or "timeout" in low or "pending" in low:
                    status = "timeout"
                elif s_val == "rejected":
                    status = "rejected"
                elif s_val == "error":
                    status = "error"
                else:
                    status = "transport_error"
                usage["serverReceived"] = False
                usage["outcome"] = status
                refresh_entry["outcome"] = status
                refresh_closed, refresh_close_reason = True, status
                try:
                    attempts.record_result("flag", action_id, {
                        "status": status, "outcome": status, "serverReceived": False, "flagConfirmed": False,
                        "action_id": action_id, "k": effective_flag_color, "itemId": usage["itemId"],
                        "beforeCount": before_c, "afterCount": after_c, "consumed": consumed,
                        "response": reply_small, "reason": _trunc(reason_txt, 200),
                        "info": _trunc(info, 200), "at": at_before, "updatedAt": at_after})
                except Exception:
                    pass
                tick["take"].update({"outcome": "refresh_" + status, "actionId": action_id, "s": s_val,
                                     "reason": _trunc(reason_txt, 200)})
                tick["action"] = "take_refresh_%s_go_hunt_no_resend" % status
                append_tick(tick)
                report["lastError"] = "refresh_%s:%s" % (status, _trunc(reason_txt, 160) or "")
                report.setdefault("refreshErrors", []).append({"actionId": action_id, "at": at_after, "s": s_val, "status": status,
                                                               "reason": _trunc(reason_txt or info, 200), "consumed": consumed,
                                                               "serverReceived": False, "handled": "recoverable_close_refresh_go_hunt"})
                return {"attempted": True, "ok": False, "stop": False, "reply": res, "reason": status}

            if allow_take:
                board = Board0172(runner)
                prefetched = None
                from_refresh = False
                while True:
                    if took_this_run >= max_takes_per_run:
                        take_outcome = "max_takes_per_run"
                        tick = snapshot("take", st, plan_sum)
                        tick["take"] = {"op": "limit", "outcome": "max_takes_per_run", "taken": took_this_run}
                        tick["action"] = "max_takes_per_run_go_hunt"
                        append_tick(tick)
                        break
                    if stop_path.exists():
                        outcome, ok, stop_outer = "stopped_by_user", True, True
                        break
                    if max_seconds and max_seconds > 0 and clock_fn() - t0 >= max_seconds:
                        outcome, ok, stop_outer = "max_seconds", False, True
                        report["lastError"] = "max_seconds_during_take_phase"
                        break
                    if prefetched is not None:
                        reply = prefetched
                        prefetched = None
                    else:
                        reply = board.read_candidates()
                        from_refresh = False
                    if not isinstance(reply, dict):
                        reply = {"ok": False, "f": None, "items": [], "reason": "bad_read_candidates_result"}
                    chosen, skips = select_take_candidate(reply, st, _attempt_data(attempts))
                    for ent in skips:
                        _add_unique(report["skipped"], skipped_seen, ent)
                    safe_list, _ = safe_kill_candidates(reply)
                    tick = snapshot("take", st, plan_sum)
                    take_info = {"op": "cbflag_prefetch" if from_refresh else "initcb"}
                    tick["take"] = take_info

                    def _no_candidates_after_refresh():
                        """Refresh reply yielded no takeable candidate: stop refreshing this run, go hunt."""
                        nonlocal refresh_closed, refresh_close_reason
                        refresh_closed, refresh_close_reason = True, "refreshed_no_safe_candidates"
                        take_info["outcome"] = "no_safe_candidates"
                        tick["action"] = "take_refresh_no_safe_candidates_go_hunt"
                        append_tick(tick)
                        return "no_safe_candidates"

                    if not (reply.get("ok") is True and reply.get("f") is True):
                        if reply.get("f") is False:
                            take_info.update({"outcome": "no_safe_candidates", "f": False,
                                              "reason": _trunc(reply.get("reason"), 120),
                                              "info": _trunc(reply.get("info"), 200)})
                            if from_refresh:
                                take_outcome = _no_candidates_after_refresh()
                                break
                            rf = _try_flag_refresh(board, "board_f_false", st, plan_sum)
                            if stop_outer:
                                break
                            if rf.get("ok"):
                                prefetched = rf.get("reply")
                                from_refresh = True
                                continue
                            take_outcome = "no_safe_candidates"
                            break
                        err = {"op": "initcb", "outcome": "board_error", "s": reply.get("s"),
                               "reason": _trunc(reply.get("reason"), 200), "info": _trunc(reply.get("info"), 200)}
                        take_info.update({"outcome": "board_error", "s": reply.get("s"),
                                          "reason": _trunc(reply.get("reason"), 200)})
                        report.setdefault("boardErrors", []).append(dict(err, at=bh.now_iso()))
                        tick["action"] = "board_error_continue"
                        append_tick(tick)
                        report["lastError"] = "board_error:%s" % (err.get("reason") or "")
                        take_outcome = "board_error_recoverable"
                        break

                    take_info.update({"ok": True, "f": True, "n": len(reply.get("items") or []),
                                      "safe": len(safe_list), "skippedCount": len(skips)})
                    if chosen is None:
                        take_info["outcome"] = "no_safe_candidates"
                        if from_refresh:
                            take_outcome = _no_candidates_after_refresh()
                            break
                        rf = _try_flag_refresh(board, "no_safe_candidates", st, plan_sum)
                        if stop_outer:
                            break
                        if rf.get("ok"):
                            prefetched = rf.get("reply")
                            from_refresh = True
                            continue
                        take_outcome = "no_safe_candidates"
                        break

                    key = str(chosen.get("key"))
                    qid = bh.norm_id(chosen.get("qid"))
                    tdata_now = _attempt_data(attempts)
                    take_bucket_now = tdata_now.get("take") if isinstance(tdata_now, dict) and isinstance(tdata_now.get("take"), dict) else {}
                    prior_take_rec = take_bucket_now.get(key)
                    prior_take_q = bh.norm_id(prior_take_rec.get("qid")) if isinstance(prior_take_rec, dict) else None
                    same_key_same_qid = (key in take_bucket_now) and (
                        not isinstance(prior_take_rec, dict) or prior_take_q is None or str(prior_take_q) == str(qid))
                    same_key_new_qid = (key in take_bucket_now) and isinstance(prior_take_rec, dict) and prior_take_q is not None and str(prior_take_q) != str(qid)
                    tstate_now = take_qid_state(tdata_now, qid)
                    if same_key_same_qid or tstate_now.get("blocked"):
                        ent = {"key": key, "qid": qid,
                               "skip": "prior_take_attempt" if same_key_same_qid else "prior_qid_attempt"}
                        _add_unique(report["skipped"], skipped_seen, ent)
                        take_info.update({"outcome": "prior_attempt_suppressed", "key": key, "qid": qid})
                        tick["action"] = "take_prior_attempt_suppressed_go_hunt"
                        append_tick(tick)
                        take_outcome = "no_safe_candidates"
                        break

                    action_id = "t_" + uuid.uuid4().hex[:10]
                    if attempts is None or not hasattr(attempts, "claim") or not hasattr(attempts, "record_result"):
                        outcome, ok, stop_outer = "attempts_store_unavailable", False, True
                        tick["action"] = "attempts_store_unavailable"
                        append_tick(tick)
                        break
                    if same_key_new_qid:
                        arch_fn = getattr(attempts, "archive_take_offer", None)
                        arch = None
                        arch_err = None
                        if callable(arch_fn):
                            try:
                                arch = arch_fn(key)
                            except Exception as exc:
                                arch_err = "%s:%s" % (type(exc).__name__, str(exc)[:160])
                        else:
                            arch_err = "archive_take_offer_unavailable"
                        if not isinstance(arch, dict) or attempt_recorded(attempts, "take", key):
                            tick["takeCycleReset"] = {"key": key, "qid": qid, "ok": False,
                                                      "reason": arch_err or "take_archive_failed_or_key_still_present"}
                            tick["action"] = "take_key_archive_failed_continue"
                            append_tick(tick)
                            report["lastError"] = "take_key_archive_failed:" + str(arch_err or "archive_failed")
                            report.setdefault("takeErrors", []).append({"key": key, "qid": qid, "status": "take_key_archive_failed", "reason": arch_err or "archive_failed", "at": bh.now_iso()})
                            take_outcome = "recoverable_take_key_archive_failed"
                            break
                        take_reset = {"key": key, "newQid": qid, "ok": True,
                                      "archivedQid": arch.get("qid"),
                                      "archivedActionId": arch.get("archivedActionId"),
                                      "archivedStatus": arch.get("archivedStatus"),
                                      "archivedAt": arch.get("archivedAt"),
                                      "archiveReason": arch.get("archiveReason"),
                                      "archivedCount": arch.get("archivedCount")}
                        tick["takeCycleReset"] = take_reset
                        take_info["takeCycleReset"] = take_reset
                        report["takeCycleReset"].append(take_reset)
                    # 先记账再发送：任何后续异常都不会导致同一 key 被重发。
                    attempts.claim("take", key, {"qid": qid, "action_id": action_id})
                    take_info.update({"op": "cbtake", "key": key, "qid": qid, "actionId": action_id})
                    try:
                        res = board.take(key, qid, action_id)
                    except Exception as exc:
                        res = {"ok": False, "f": None, "s": None, "reason": "transport_error:%s:%s" % (type(exc).__name__, str(exc)[:120])}
                    if not isinstance(res, dict):
                        res = {"ok": False, "f": None, "s": None, "reason": "bad_take_result"}
                    resp_small = {"s": res.get("s"), "f": res.get("f"), "i": _trunc(res.get("i"), 96),
                                  "info": _trunc(res.get("info"), 200)}

                    if res.get("ok") is True and res.get("f") is True:
                        base_fields = {"serverReceived": True, "flagConfirmed": True, "action_id": action_id,
                                       "qid": qid, "response": resp_small, "info": resp_small.get("info")}
                        attempts.record_result("take", key, dict(base_fields, status="accepted_unconfirmed", outcome="accepted_unconfirmed"))
                        deadline = clock_fn() + max(0.0, float(take_wait))
                        confirmed = None
                        st2 = st
                        step = max(0.05, min(0.25, float(poll_interval))) if poll_interval and poll_interval > 0 else 0.05
                        while True:
                            try:
                                st2 = runner.observe()
                            except Exception:
                                st2 = st
                            q2 = _find_qid(st2, qid) if isinstance(st2, dict) and st2.get("ready") else None
                            if q2 is not None and _state_ge(q2.get("state"), 103):
                                confirmed = q2
                                break
                            if clock_fn() >= deadline:
                                break
                            sleep_fn(step)
                        if confirmed is not None:
                            confirmed_at = bh.now_iso()
                            attempts.record_result("take", key, dict(base_fields, status="success", outcome="success",
                                                                     confirmedAt=confirmed_at, confirmedState=confirmed.get("state")))
                            took_this_run += 1
                            entry = {"key": key, "qid": qid, "actionId": action_id, "i": resp_small.get("i"),
                                     "info": resp_small.get("info"), "s": resp_small.get("s"), "f": resp_small.get("f"),
                                     "state": confirmed.get("state"), "confirmed": True, "confirmedAt": confirmed_at}
                            report["taken"].append(entry)
                            take_info.update({"outcome": "success", "i": resp_small.get("i"), "info": resp_small.get("info"),
                                              "confirmedState": confirmed.get("state")})
                            tick["action"] = "take_success"
                            append_tick(tick)
                            st = st2
                            report["mapId"] = ((st.get("scene") or {}).get("mapId"))
                            plan_sum = summarize_plan(plan_hunt(st, db_path=db_path))
                            continue
                        fields = dict(base_fields, status="accepted_unconfirmed", outcome="accepted_unconfirmed",
                                      reason="flag_true_but_qid_not_present_in_book_within_take_wait_no_resend",
                                      confirmedAt=None)
                        attempts.record_result("take", key, fields)
                        unconfirmed = {"key": key, "qid": qid, "actionId": action_id, "i": resp_small.get("i"),
                                       "info": resp_small.get("info"), "reason": fields["reason"], "at": bh.now_iso()}
                        report.setdefault("takeUnconfirmed", []).append(unconfirmed)
                        take_info.update({"outcome": "accepted_unconfirmed", "i": resp_small.get("i"),
                                          "info": resp_small.get("info"), "reason": fields["reason"]})
                        tick["action"] = "take_accepted_unconfirmed_go_hunt_no_resend"
                        append_tick(tick)
                        report["lastError"] = "take_accepted_unconfirmed:" + str(qid)
                        take_outcome = "recoverable_take_accepted_unconfirmed"
                        break

                    if res.get("s") == "resolved" and res.get("f") is False:
                        reason = res.get("reason") or resp_small.get("info") or "f_false"
                        fields = {"status": "flag_false", "serverReceived": True, "flagConfirmed": True,
                                  "outcome": "flag_false", "action_id": action_id, "qid": qid,
                                  "response": resp_small, "info": resp_small.get("info"), "reason": _trunc(reason, 200)}
                        attempts.record_result("take", key, fields)
                        refused = {"key": key, "qid": qid, "actionId": action_id, "f": False, "i": resp_small.get("i"),
                                   "info": resp_small.get("info"), "reason": _trunc(reason, 200),
                                   "classification": "take_refused_max_or_ineligible", "at": bh.now_iso()}
                        report.setdefault("takeRefused", []).append(refused)
                        take_info.update({"outcome": "flag_false", "f": False, "i": resp_small.get("i"),
                                          "info": resp_small.get("info"), "reason": _trunc(reason, 200)})
                        tick["action"] = "take_refused_go_hunt"
                        append_tick(tick)
                        take_outcome = "flag_false"
                        break

                    s_val = res.get("s")
                    reason_s = str(res.get("reason") or "")
                    low = reason_s.lower()
                    if s_val == "pending" or "timeout" in low or "pending" in low:
                        status = "timeout"
                    elif s_val == "refused":
                        status = "refused"
                    elif s_val == "rejected":
                        status = "rejected"
                    else:
                        status = "transport_error"
                    fields = {"status": status, "serverReceived": False, "flagConfirmed": False,
                              "outcome": status, "action_id": action_id, "qid": qid,
                              "reason": _trunc(reason_s, 200), "response": resp_small}
                    attempts.record_result("take", key, fields)
                    fail_entry = {"key": key, "qid": qid, "actionId": action_id, "status": status, "s": s_val,
                                  "reason": _trunc(reason_s, 200), "info": resp_small.get("info"), "at": bh.now_iso()}
                    report.setdefault("takeErrors", []).append(fail_entry)
                    take_info.update({"outcome": status, "s": s_val, "reason": _trunc(reason_s, 200),
                                      "info": resp_small.get("info")})
                    tick["action"] = "take_%s_go_hunt_no_resend" % status
                    append_tick(tick)
                    report["lastError"] = "take_%s:%s" % (status, _trunc(reason_s, 160) or "")
                    take_outcome = "recoverable_take_" + status
                    break

            if stop_outer:
                break

            # ---- 3) hunt phase ----
            plan = plan_hunt(st, db_path=db_path)
            if not isinstance(plan, dict) or plan.get("ok") is not True:
                report["lastError"] = "plan_failed:" + ",".join(str(r) for r in (plan or {}).get("reasons", [])[:3]) if isinstance(plan, dict) else "plan_not_dict"
                tick = snapshot("hunt", st, summarize_plan(plan))
                tick["action"] = "plan_failed_wait"
                append_tick(tick)
                sleep_fn(max(0.0, float(poll_interval)))
                continue
            plan_sum = summarize_plan(plan)
            report["mapTotals"] = list(plan_sum.get("mapTotals") or [])
            report["huntOrder"] = list(plan_sum.get("huntOrder") or [])
            active_qids = list(plan.get("activeQids") or [])

            if not active_qids:
                ready_now, _ = classify_ready(st, attempts)
                now_idle = clock_fn()
                ready_pending = [q for q in ready_now if q not in run_unresolved and not (q in run_deliver_cooldown and now_idle < run_deliver_cooldown[q])]
                if ready_pending and allow_deliver:
                    force_deliver_batch = True
                    pending_deliver.update({"count": len(ready_pending), "qids": list(ready_pending),
                                            "since": pending_deliver.get("since") or bh.now_iso(),
                                            "reason": "no_active_tasks_force"})
                    tick = snapshot("hunt", st, plan_sum)
                    tick["action"] = "deliver_batch_force_small_after_board_empty"
                    append_tick(tick)
                    continue
                idle_take = take_outcome in ("no_safe_candidates", "flag_false", "max_takes_per_run") or not allow_take
                if idle_take and not ready_pending:
                    outcome, ok = "idle_nothing_to_do", True
                    if take_outcome == "flag_false":
                        report["lastError"] = "take_refused_and_no_active_task"
                    tick = snapshot("hunt", st, plan_sum)
                    tick["action"] = "stop:idle_nothing_to_do"
                    append_tick(tick)
                    break
                tick = snapshot("hunt", st, plan_sum)
                tick["action"] = "waiting_recoverable_" + str(take_outcome or "no_take")
                append_tick(tick)
                sleep_fn(max(0.0, float(poll_interval)))
                continue

            if not allow_hunt:
                tick = snapshot("hunt", st, plan_sum)
                tick["action"] = "hunt_disabled"
                append_tick(tick)
                outcome, ok = "hunt_disabled", False
                report["lastError"] = "hunt_disabled_with_active_tasks"
                break

            by = plan.get("byMap") or []
            cur_map = sc.get("mapId")

            def _read_auto():
                raw_a = None
                for _attempt in range(5):
                    raw_a = read_auto_state(runner.transport)
                    if isinstance(raw_a, dict) and raw_a.get("s") == "ok" and raw_a.get("autoKnown") is True:
                        break
                    sleep_fn(0.5)
                slim = _auto_slim(raw_a)
                report["autoLast"] = slim
                return slim

            def _auto_on(a):
                return a.get("autoKnown") is True and a.get("auto") is True

            wild_ids = [e.get("mapId") for e in by if isinstance(e, dict)]
            in_wild_target = bool(by) and cur_map in wild_ids
            tick = snapshot("hunt", st, plan_sum)
            if not by and allow_deliver:
                ready_h, _ = classify_ready(st, attempts)
                now_h = clock_fn()
                ready_pending_h = [q for q in ready_h if q not in run_unresolved and not (q in run_deliver_cooldown and now_h < run_deliver_cooldown[q])]
                if ready_pending_h:
                    force_deliver_batch = True
                    pending_deliver.update({"count": len(ready_pending_h), "qids": list(ready_pending_h),
                                            "since": pending_deliver.get("since") or bh.now_iso(),
                                            "reason": "no_huntable_targets_force"})
                    tick["action"] = "deliver_batch_force_small_no_hunt_targets"
                    append_tick(tick)
                    continue
            if not by:
                # No target map list (e.g. all local remaining <=0 but server state still 103): read-only wait.
                auto_last = _read_auto()
                tick["auto"] = auto_last.get("auto")
                tick["autoKnown"] = auto_last.get("autoKnown")
                wait_ok = auto_last.get("autoKnown") is True and auto_last.get("auto") is True
                if wait_ok:
                    waiting_state = True
                    tick["action"] = "waiting_server_state"
                else:
                    tick["action"] = "auto_state_unknown_wait"
                append_tick(tick)
                sleep_fn(max(0.0, float(poll_interval)))
                continue

            # --- not yet on the wild target map: teleport first (town auto state is not our business) ---
            choice = hunt_choice(plan, cur_map)
            target = choice.get("target")
            tick["huntChoice"] = choice
            if target is not None:
                tp_poll = min(float(poll_interval), 0.5) if poll_interval and poll_interval > 0 else 0.05
                tp = a172.Teleport0172(runner).teleport(int(target), expect_map=cur_map,
                                                          wait_s=teleport_wait, poll_interval=tp_poll)
                tpsum = _teleport_summary(tp, int(target), cur_map)
                tpsum["basis"] = choice.get("basis")
                tpsum["order"] = choice.get("order")
                tick["teleport"] = tpsum
                if not tpsum["ok"]:
                    tick["action"] = "teleport_failed_wait"
                    append_tick(tick)
                    report["lastError"] = "teleport_failed:%s" % (tpsum.get("outcome") or "")
                    report.setdefault("deliverErrors", []).append({"qid": None, "outcome": "teleport_failed", "target": target, "reason": tpsum.get("outcome"), "at": bh.now_iso()})
                    sleep_fn(max(1.0, float(poll_interval)))
                    continue
                tick["action"] = "teleport_to_hunt_map"
                append_tick(tick)
                continue
            tick["huntBasis"] = choice.get("basis")

            # --- on the wild target map: read built-in auto state; enable when safely known off ---
            auto_last = _read_auto()
            tick["auto"] = auto_last.get("auto")
            tick["autoKnown"] = auto_last.get("autoKnown")
            tick["autoShown"] = auto_last.get("autoShown")
            tick["autoPlayed"] = auto_last.get("autoPlayed")
            auto_enabled_this_turn = False
            if auto_last.get("autoKnown") is True and auto_last.get("auto") is False:
                if auto_enable_attempts < int(auto_enable_retries):
                    auto_enable_attempts += 1
                    factory = enable_auto if enable_auto is not None else auto_enable_factory()
                    call_res = call_enable_auto(factory, runner)
                    tick["autoCall"] = call_res
                    if call_res.get("called") is not True or call_res.get("ok") is not True:
                        if auto_enable_attempts >= int(auto_enable_retries):
                            tick["action"] = "auto_enable_failed"
                            append_tick(tick)
                            outcome, ok = "auto_enable_failed", False
                            report["lastError"] = "auto_enable_failed:%s" % _trunc(call_res.get("reason") or call_res.get("outcome") or "failed", 200)
                            break
                        tick["action"] = "auto_enable_retry_wait"
                        append_tick(tick)
                        sleep_fn(max(0.0, float(poll_interval)))
                        continue
                    auto_enabled_this_turn = True
                    if auto_enable_gap and auto_enable_gap > 0:
                        sleep_fn(float(auto_enable_gap))
                    auto_last = _read_auto()
                    tick["autoAfterEnable"] = {"auto": auto_last.get("auto"), "autoKnown": auto_last.get("autoKnown")}
                    if not _auto_on(auto_last):
                        # Official enable was called but the fresh read still is not auto===true; bounded retry, never a storm.
                        if auto_enable_attempts >= int(auto_enable_retries):
                            tick["action"] = "auto_enable_failed"
                            append_tick(tick)
                            outcome, ok = "auto_enable_failed", False
                            report["lastError"] = "auto_enable_failed:still_off_after_official_enable_calls=%d" % auto_enable_attempts
                            break
                        tick["action"] = "auto_enable_verify_retry"
                        append_tick(tick)
                        sleep_fn(max(0.0, float(poll_interval)))
                        continue
            if not _auto_on(auto_last):
                if auto_last.get("autoKnown") is True and auto_last.get("auto") is False:
                    # Confirmed off on a wild target map with enable retries exhausted.
                    tick["action"] = "auto_enable_failed"
                    append_tick(tick)
                    outcome, ok = "auto_enable_failed", False
                    report["lastError"] = "auto_enable_failed:still_off_after_official_enable_calls=%d" % auto_enable_attempts
                    break
                # Unknown/error/timeout or autoKnown false/null: wait and re-read; never stop on unknown.
                tick["action"] = "auto_state_unknown_wait"
                append_tick(tick)
                sleep_fn(max(0.0, float(poll_interval)))
                continue
            auto_deadline = None
            tick["action"] = "auto_enabled_fight_in_place" if auto_enabled_this_turn else "fight_in_place"
            append_tick(tick)
            sleep_fn(max(0.0, float(poll_interval)))
            continue
    except Exception as exc:
        report["lastError"] = "%s:%s" % (type(exc).__name__, str(exc)[:300])
        outcome, ok = "exception", False
    finally:
        report["ok"] = bool(ok)
        report["outcome"] = outcome if outcome is not None else "internal_error"
        report["finishedAt"] = bh.now_iso()
        report["cycles"] = cycles
        report["autoLast"] = auto_last if isinstance(auto_last, dict) else {}
        _write_state(report["ticks"][-1] if report["ticks"] else {}, final=True)
        try:
            final_path = _unique_path(log_path)
            report["log"] = str(final_path)
            bh.atomic_write(final_path, report)
        except Exception as exc:
            report["logError"] = "%s:%s" % (type(exc).__name__, str(exc)[:200])
    return report


# ---------------------------- CLI ----------------------------

def build_parser():
    ap = argparse.ArgumentParser(description="MCGame 0.17.2 悬赏整圈编排器（交付优先 / 内置自动战斗按图狩猎 / 公告板接取）")
    ap.add_argument("--pid", type=int, required=True, help="当前 MCGame.exe PID")
    ap.add_argument("--runs-dir", default=str(a172.REAL_RUNS), help="真实 runs 目录（AttemptStore 账本所在）")
    ap.add_argument("--max-cycles", type=int, default=0, help="0=无限（默认）；>0 仅用于有界调试")
    ap.add_argument("--max-seconds", type=float, default=0.0, help="0=无限（默认）；>0 仅用于有界调试")
    ap.add_argument("--state", default=None, help="实时状态 JSON 路径（默认 runs/loop_live_state.json）")
    ap.add_argument("--stop-file", default=None, help="优雅退出标记文件（默认 runs/loop.stop）")
    ap.add_argument("--deliver-batch-min", type=int, default=6, help="集中交付阈值（默认6；0=立即逐条交付）")
    ap.add_argument("--deliver-batch-wait-seconds", type=float, default=0.0, help="小批量等待上限秒（0=不限，直到无 active 或达标）")
    ap.add_argument("--unknown-grace-seconds", type=float, default=180.0, help="observe 瞬时 not-ready 宽限重试秒数（默认180；超过才停为 unknown_status_persistent）")
    ap.add_argument("--poll-interval", type=float, default=1.0)
    ap.add_argument("--npc-distance", type=float, default=50.0)
    ap.add_argument("--arrive-wait", type=float, default=1.2)
    ap.add_argument("--take-wait", type=float, default=4.0)
    ap.add_argument("--teleport-wait", type=float, default=8.0)
    ap.add_argument("--max-wait", type=float, default=40.0, help="单次 deliver 的 max_wait 秒数")
    ap.add_argument("--max-takes-per-run", type=int, default=30)
    ap.add_argument("--wait-auto-seconds", type=float, default=0.0)
    ap.add_argument("--log", default=None, help="结构化报告 JSON 路径（默认 runs/loop_<ts>.json，绝不覆盖旧文件）")
    ap.add_argument("--no-hunt", action="store_true", help="不执行狩猎/传送，仅交付与接取")
    ap.add_argument("--no-take", action="store_true", help="不读公告板/不接取")
    ap.add_argument("--no-deliver", action="store_true", help="不交付")
    ap.add_argument("--no-refresh", action="store_true", help="禁用蓝色东玄令旗自动刷新（默认开启）")
    ap.add_argument("--max-refresh-per-run", type=int, default=20, help="单次运行最多用旗刷新次数（默认 20，每次真实消耗 1 面旗）")
    ap.add_argument("--flag-color", type=int, default=DEFAULT_FLAG_COLOR, help="令旗颜色序号 k 0..5，默认 3=蓝（东玄令旗(蓝) 1332）")
    ap.add_argument("--flag-template-id", type=int, default=None, help="可选：显式指定记录的令旗模板 ID（默认随颜色 1332）")
    return ap


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        runner, transport = a172.make_runner(args.pid, args.runs_dir)
    except Exception as exc:
        print(json.dumps({"ok": False, "outcome": "make_runner_failed", "lastError": "%s:%s" % (type(exc).__name__, str(exc)[:300])}, ensure_ascii=False))
        return 2
    try:
        report = run_loop(
            runner, runs_dir=Path(args.runs_dir), max_cycles=args.max_cycles, max_seconds=args.max_seconds,
            poll_interval=args.poll_interval, arrive_wait=args.arrive_wait, npc_distance=args.npc_distance,
            take_wait=args.take_wait, wait_auto_seconds=args.wait_auto_seconds,
            log_path=Path(args.log) if args.log else None,
            allow_take=not args.no_take, allow_hunt=not args.no_hunt, allow_deliver=not args.no_deliver,
            max_takes_per_run=args.max_takes_per_run, teleport_wait=args.teleport_wait,
            deliver_max_wait=args.max_wait,
            allow_refresh=not args.no_refresh, max_refresh_per_run=args.max_refresh_per_run,
            flag_color=args.flag_color, flag_template_id=args.flag_template_id,
            state_path=Path(args.state) if args.state else None,
            stop_path=Path(args.stop_file) if args.stop_file else None,
            deliver_batch_min=args.deliver_batch_min,
            deliver_batch_wait_seconds=args.deliver_batch_wait_seconds,
            unknown_grace_seconds=args.unknown_grace_seconds,
        )
    finally:
        try:
            transport._stop_persistent()
        except Exception:
            pass
    print(_compact_summary(report))
    return 0 if report.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
