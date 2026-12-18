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
from bounty_board_0172 import Board0172, safe_kill_candidates  # noqa: E402
from bounty_hunt_0172 import plan_hunt, read_auto_state, npc_delivery_info  # noqa: E402

AUTO_FIELDS = ("s", "auto", "autoKnown", "autoShown", "autoPlayed", "inBattle", "fighting",
               "mapId", "templateId", "taskSweep", "hp", "posX", "posY", "r", "e")
TAKE_STATUSES = ("success", "accepted_unconfirmed", "flag_false", "timeout", "transport_error", "refused", "rejected")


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
    """True when key already has any historical attempt record (any status)."""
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
    no capture block, and no historical finish attempt of any status.
    Historical finish attempts are reported as blocked_prior_attempt and are
    never offered for delivery again.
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
        if attempt_recorded(attempts, "finish", qid):
            blocked.append({"qid": qid, "reason": "blocked_prior_attempt"})
        else:
            deliverable.append(qid)
    return deliverable, blocked


def select_take_candidate(reply, status, attempts_data):
    """Pick the first take-eligible candidate from a board reply, or None.

    Only candidates surviving safe_kill_candidates (ok/f true, state 102, kinds a
    non-empty list of real ints all in {1,2}, kindsUnknown not set) are eligible.
    Candidates whose qid is already held, whose key already has a take attempt, or
    whose qid appears in any historical take record are skipped with a reason.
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
    prior_keys, prior_qids = _take_history(attempts_data)
    chosen = None
    for it in safe:
        key = str(it.get("key"))
        qid = bh.norm_id(it.get("qid"))
        if chosen is not None:
            break
        if str(qid) in held:
            skipped.append({"key": key, "qid": qid, "skip": "already_held"})
            continue
        if key in prior_keys:
            skipped.append({"key": key, "qid": qid, "skip": "prior_take_attempt"})
            continue
        if str(qid) in prior_qids:
            skipped.append({"key": key, "qid": qid, "skip": "prior_qid_attempt"})
            continue
        chosen = dict(it)
    return chosen, skipped


def pick_next_map(plan, cur_map):
    """Return the next hunt map id, or None to stay on the current map.

    byMap entries are already ordered by ascending mapId by plan_hunt. If the
    current map is listed, keep fighting there; otherwise go to the first listed.
    """
    if not isinstance(plan, dict):
        return None
    by_map = plan.get("byMap")
    if not isinstance(by_map, list) or not by_map:
        return None
    ids = []
    for entry in by_map:
        if isinstance(entry, dict) and _is_int(entry.get("mapId")):
            ids.append(entry["mapId"])
    if not ids:
        return None
    if cur_map in ids:
        return None
    return ids[0]


def summarize_plan(plan):
    """Compact JSON-friendly plan summary (no side effects)."""
    if not isinstance(plan, dict):
        return {"ok": False, "reasons": ["invalid_plan"], "activeQids": [], "readyQids": [],
                "captureQids": [], "byMap": [], "unresolved": []}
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
    return {
        "ok": plan.get("ok") is True,
        "activeQids": list(plan.get("activeQids") or []),
        "readyQids": list(plan.get("readyQids") or []),
        "captureQids": list(plan.get("captureQids") or []),
        "byMap": by_map,
        "unresolved": unresolved,
        "reasons": list(plan.get("reasons") or []),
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

def run_loop(runner, *, runs_dir=None, max_cycles=120, max_seconds=600.0, poll_interval=1.0,
             arrive_wait=1.2, npc_distance=150.0, submit_gap_min=2.0, submit_gap_max=3.0,
             finish_wait=3.5, take_wait=4.0, wait_auto_seconds=0.0, log_path=None,
             sleep=None, clock=None, allow_take=True, allow_hunt=True, allow_deliver=True,
             max_takes_per_run=30, teleport_wait=8.0, deliver_max_wait=40.0, db_path=None,
             enable_auto=None, auto_enable_retries=3, auto_enable_gap=0.4):
    """Bounded orchestration loop. Returns the structured report (also written as JSON).

    Per cycle: fresh observe -> hard gates -> (1) deliver ready state-104 tasks first ->
    (2) take from the call board regardless of active 103 tasks, repeating until the
    board has no safe candidate or the server explicitly refuses (f:false) ->
    (3) hunt via byMap: teleport to the next wild target map, then read the built-in
    auto battle state; only on a wild target map, if safely known off (autoKnown is
    true and auto is false), call the official enable entry and confirm auto is true;
    we never stop or disable the user's built-in auto battle.
    Every take/finish is single-shot and claimed in AttemptStore before sending.
    """
    sleep_fn = sleep or time.sleep
    clock_fn = clock or time.monotonic
    t0 = clock_fn()

    if runs_dir is None:
        runs_dir = getattr(runner, "runs_dir", None) or bh.DEFAULT_RUNS
    runs_dir = Path(runs_dir)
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
        "taken": [],
        "skipped": [],
        "blocked": [],
        "autoLast": {},
        "lastError": None,
        "cycles": 0,
        "config": {
            "max_cycles": max_cycles, "max_seconds": max_seconds, "poll_interval": poll_interval,
            "arrive_wait": arrive_wait, "npc_distance": npc_distance,
            "submit_gap_min": submit_gap_min, "submit_gap_max": submit_gap_max,
            "finish_wait": finish_wait, "take_wait": take_wait, "wait_auto_seconds": wait_auto_seconds,
            "allow_take": allow_take, "allow_hunt": allow_hunt, "allow_deliver": allow_deliver,
            "max_takes_per_run": max_takes_per_run, "teleport_wait": teleport_wait,
            "deliver_max_wait": deliver_max_wait,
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
    outcome = None
    ok = False
    cycles = 0
    took_this_run = 0
    auto_deadline = None
    auto_enable_attempts = 0
    auto_enable_calls = 0
    waiting_state = False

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
            "ready": ready_list,
            "active": active_pairs,
            "byMap": list((plan_sum or {}).get("byMap") or []),
            "take": None,
            "teleport": None,
            "deliver": None,
            "action": None,
        }

    def append_tick(tick):
        report["ticks"].append(tick)

    try:
        if isinstance(max_cycles, bool) or not isinstance(max_cycles, (int, float)) or max_cycles < 0:
            outcome, ok = "bad_max_cycles", False
        elif isinstance(max_seconds, bool) or not isinstance(max_seconds, (int, float)) or max_seconds < 0:
            outcome, ok = "bad_max_seconds", False

        while outcome is None:
            if cycles >= max_cycles:
                outcome, ok = ("waiting_server_state" if waiting_state else "max_cycles"), False
                break
            if clock_fn() - t0 >= max_seconds:
                outcome, ok = ("waiting_server_state" if waiting_state else "max_seconds"), False
                break
            cycles += 1
            report["cycles"] = cycles
            waiting_state = False

            # ---- fresh observation & hard gates ----
            st = runner.observe()
            if not isinstance(st, dict) or not st.get("ready"):
                reason = (st or {}).get("reason") if isinstance(st, dict) else "non_dict_observe"
                report["lastError"] = "status_not_ready:%s" % (reason,)
                report["ticks"].append({"t": round(clock_fn() - t0, 3), "phase": "observe", "action": "unknown_status_stop",
                                        "reason": _trunc(reason, 160), "mapId": (st or {}).get("scene", {}).get("mapId") if isinstance(st, dict) and isinstance(st.get("scene"), dict) else None})
                outcome, ok = "unknown_status", False
                break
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
            deliverable = [q for q in ready_qids if q not in run_unresolved]
            if deliverable and allow_deliver:
                qid = deliverable[0]
                q = _find_qid(st, qid) or {}
                npc_id = q.get("finishNpc")
                if not _is_int(npc_id):
                    nid_num = bh.norm_id(npc_id)
                    npc_id = nid_num if _is_int(nid_num) else npc_id
                static = None
                if _is_int(npc_id):
                    try:
                        static = npc_delivery_info(npc_id, db_path=db_path)
                    except Exception:
                        static = None
                target_map = static.get("mapId") if isinstance(static, dict) else None
                if not _is_int(target_map):
                    rt_probe = runner.read_npc(npc_id) if _is_int(npc_id) else {"ok": False, "reason": "finishNpc_invalid"}
                    if isinstance(rt_probe, dict) and rt_probe.get("ok") is True and _is_int(rt_probe.get("mapId")):
                        target_map = rt_probe["mapId"]
                tick = snapshot("deliver", st)
                if not _is_int(target_map) or target_map <= 0:
                    tick["deliver"] = {"qid": qid, "outcome": "unresolved_npc_map", "npcId": npc_id}
                    tick["action"] = "deliver_unresolved_skip"
                    append_tick(tick)
                    run_unresolved.add(qid)
                    entry = {"qid": qid, "reason": "unresolved_npc_map", "npcId": npc_id}
                    _add_unique(report["blocked"], blocked_seen, entry, sig="unresolved:%s" % qid)
                    continue
                cur_map = sc.get("mapId")
                tpsum = None
                if cur_map != target_map:
                    tp_poll = min(float(poll_interval), 0.5) if poll_interval and poll_interval > 0 else 0.05
                    tp = a172.Teleport0172(runner).teleport(int(target_map), expect_map=cur_map,
                                                              wait_s=teleport_wait, poll_interval=tp_poll)
                    tpsum = _teleport_summary(tp, int(target_map), cur_map)
                    tick["teleport"] = tpsum
                    if not tpsum["ok"]:
                        tick["action"] = "teleport_failed"
                        append_tick(tick)
                        report["lastError"] = "teleport_failed:%s" % (tpsum.get("outcome") or "")
                        outcome, ok = "teleport_failed", False
                        break
                npc_chk = runner.read_npc(npc_id) if _is_int(npc_id) else {"ok": False, "reason": "finishNpc_invalid"}
                tick["npcCheck"] = {"ok": bool(npc_chk.get("ok")) if isinstance(npc_chk, dict) else False,
                                    "id": npc_chk.get("id") if isinstance(npc_chk, dict) else None,
                                    "mapId": npc_chk.get("mapId") if isinstance(npc_chk, dict) else None,
                                    "reason": _trunc(npc_chk.get("reason"), 160) if isinstance(npc_chk, dict) else "bad_read_npc"}
                try:
                    res = runner.deliver(qid, max_wait=deliver_max_wait, poll_interval=poll_interval,
                                         npc_distance=npc_distance, retry_rejected_distance=False,
                                         attempts=1, arrive_wait=arrive_wait)
                except Exception as exc:
                    res = {"ok": False, "outcome": "deliver_exception",
                           "reason": "%s:%s" % (type(exc).__name__, str(exc)[:160])}
                dsum = _deliver_summary(res, qid)
                tick["deliver"] = dsum
                if dsum["ok"]:
                    entry = {"qid": qid, "actionId": dsum.get("actionId"), "response": dsum.get("response"),
                             "distance": dsum.get("distance"), "npcId": npc_id, "npcMapId": target_map,
                             "teleported": tpsum, "at": bh.now_iso()}
                    report["delivered"].append(entry)
                    tick["action"] = "delivered"
                    append_tick(tick)
                    continue
                report["lastDeliver"] = dsum
                tick["action"] = "deliver_stopped"
                append_tick(tick)
                outcome, ok = (dsum.get("outcome") or "deliver_failed"), False
                report["lastError"] = "deliver:" + str(outcome)
                break

            # plan snapshot for tick records (recomputed below after any take)
            plan0 = plan_hunt(st, db_path=db_path)
            plan_sum = summarize_plan(plan0)

            # ---- 2) take phase: every cycle, regardless of active 103 tasks ----
            take_outcome = None
            stop_outer = False
            if allow_take:
                board = Board0172(runner)
                while True:
                    if took_this_run >= max_takes_per_run:
                        take_outcome = "max_takes_per_run"
                        tick = snapshot("take", st, plan_sum)
                        tick["take"] = {"op": "limit", "outcome": "max_takes_per_run", "taken": took_this_run}
                        tick["action"] = "max_takes_per_run_go_hunt"
                        append_tick(tick)
                        break
                    if clock_fn() - t0 >= max_seconds:
                        outcome, ok, stop_outer = "max_seconds", False, True
                        report["lastError"] = "max_seconds_during_take_phase"
                        break
                    reply = board.read_candidates()
                    if not isinstance(reply, dict):
                        reply = {"ok": False, "f": None, "items": [], "reason": "bad_read_candidates_result"}
                    chosen, skips = select_take_candidate(reply, st, _attempt_data(attempts))
                    for ent in skips:
                        _add_unique(report["skipped"], skipped_seen, ent)
                    safe_list, _ = safe_kill_candidates(reply)
                    tick = snapshot("take", st, plan_sum)
                    take_info = {"op": "initcb"}
                    tick["take"] = take_info

                    if not (reply.get("ok") is True and reply.get("f") is True):
                        if reply.get("f") is False:
                            take_info.update({"outcome": "no_safe_candidates", "f": False,
                                              "reason": _trunc(reply.get("reason"), 120),
                                              "info": _trunc(reply.get("info"), 200)})
                            tick["action"] = "take_no_candidates_go_hunt"
                            append_tick(tick)
                            take_outcome = "no_safe_candidates"
                            break
                        err = {"op": "initcb", "outcome": "board_error", "s": reply.get("s"),
                               "reason": _trunc(reply.get("reason"), 200), "info": _trunc(reply.get("info"), 200)}
                        take_info.update({"outcome": "board_error", "s": reply.get("s"),
                                          "reason": _trunc(reply.get("reason"), 200)})
                        report.setdefault("boardErrors", []).append(dict(err, at=bh.now_iso()))
                        tick["action"] = "board_error_stop"
                        append_tick(tick)
                        outcome, ok, stop_outer = "board_error", False, True
                        report["lastError"] = "board_error:%s" % (err.get("reason") or "")
                        break

                    take_info.update({"ok": True, "f": True, "n": len(reply.get("items") or []),
                                      "safe": len(safe_list), "skippedCount": len(skips)})
                    if chosen is None:
                        take_info["outcome"] = "no_safe_candidates"
                        tick["action"] = "take_no_safe_candidates_go_hunt"
                        append_tick(tick)
                        take_outcome = "no_safe_candidates"
                        break

                    key = str(chosen.get("key"))
                    qid = bh.norm_id(chosen.get("qid"))
                    _, hist_qids = _take_history(_attempt_data(attempts))
                    if attempt_recorded(attempts, "take", key) or str(qid) in hist_qids:
                        ent = {"key": key, "qid": qid, "skip": "prior_take_attempt"}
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
                            st2 = runner.observe()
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
                        tick["action"] = "take_accepted_unconfirmed_stop_no_resend"
                        append_tick(tick)
                        report["lastError"] = "take_accepted_unconfirmed:" + str(qid)
                        outcome, ok, stop_outer = "take_accepted_unconfirmed", False, True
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
                    tick["action"] = "take_%s_stop_no_resend" % status
                    append_tick(tick)
                    report["lastError"] = "take_%s:%s" % (status, _trunc(reason_s, 160) or "")
                    outcome, ok, stop_outer = ("take_" + status), False, True
                    break

            if stop_outer:
                break

            # ---- 3) hunt phase ----
            plan = plan_hunt(st, db_path=db_path)
            if not isinstance(plan, dict) or plan.get("ok") is not True:
                report["lastError"] = "plan_failed:" + ",".join(str(r) for r in (plan or {}).get("reasons", [])[:3]) if isinstance(plan, dict) else "plan_not_dict"
                tick = snapshot("hunt", st, summarize_plan(plan))
                tick["action"] = "plan_failed"
                append_tick(tick)
                outcome, ok = "plan_failed", False
                break
            plan_sum = summarize_plan(plan)
            active_qids = list(plan.get("activeQids") or [])

            if not active_qids:
                ready_now, _ = classify_ready(st, attempts)
                ready_now = [q for q in ready_now if q not in run_unresolved]
                if ready_now:
                    outcome, ok = "deliver_unresolved_pending", False
                    report["lastError"] = "deliverable_but_not_delivered:" + ",".join(str(x) for x in ready_now[:5])
                elif take_outcome == "flag_false":
                    outcome, ok = "cannot_take_more_nothing_to_do", False
                    report["lastError"] = "take_refused_and_no_active_task"
                elif take_outcome == "no_safe_candidates":
                    outcome, ok = "no_more_candidates", True
                elif take_outcome == "max_takes_per_run":
                    outcome, ok = "max_takes_per_run", True
                elif not allow_take:
                    outcome, ok = "nothing_to_do", False
                    report["lastError"] = "no_active_task_and_take_disabled"
                else:
                    outcome, ok = "nothing_to_do", False
                tick = snapshot("hunt", st, plan_sum)
                tick["action"] = "stop:" + str(outcome)
                append_tick(tick)
                break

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
                raw_a = read_auto_state(runner.transport)
                slim = _auto_slim(raw_a)
                report["autoLast"] = slim
                return slim

            def _auto_on(a):
                return a.get("autoKnown") is True and a.get("auto") is True

            wild_ids = [e.get("mapId") for e in by if isinstance(e, dict)]
            in_wild_target = bool(by) and cur_map in wild_ids
            tick = snapshot("hunt", st, plan_sum)
            if not by:
                # No target map list (e.g. all local remaining <=0 but server state still 103): read-only wait.
                auto_last = _read_auto()
                tick["auto"] = auto_last.get("auto")
                tick["autoKnown"] = auto_last.get("autoKnown")
                wait_ok = auto_last.get("autoKnown") is True and auto_last.get("auto") is True
                if wait_ok:
                    waiting_state = True
                    tick["action"] = "waiting_server_state"
                    append_tick(tick)
                    sleep_fn(max(0.0, float(poll_interval)))
                    continue
                if wait_auto_seconds and wait_auto_seconds > 0 and not in_wild_target:
                    if auto_deadline is None:
                        auto_deadline = clock_fn() + float(wait_auto_seconds)
                    tick["action"] = "auto_battle_not_enabled_waiting"
                    append_tick(tick)
                    if clock_fn() >= auto_deadline:
                        outcome, ok = "auto_battle_not_enabled", False
                        report["lastError"] = "auto_battle_not_enabled:builtin_auto_not_on"
                        break
                    sleep_fn(max(0.0, float(poll_interval)))
                    continue
                tick["action"] = "auto_battle_not_enabled_stop"
                append_tick(tick)
                outcome, ok = "auto_battle_not_enabled", False
                report["lastError"] = "auto_battle_not_enabled:builtin_auto_not_on"
                break

            # --- not yet on the wild target map: teleport first (town auto state is not our business) ---
            target = pick_next_map(plan, cur_map)
            if target is not None:
                tp_poll = min(float(poll_interval), 0.5) if poll_interval and poll_interval > 0 else 0.05
                tp = a172.Teleport0172(runner).teleport(int(target), expect_map=cur_map,
                                                          wait_s=teleport_wait, poll_interval=tp_poll)
                tpsum = _teleport_summary(tp, int(target), cur_map)
                tick["teleport"] = tpsum
                if not tpsum["ok"]:
                    tick["action"] = "teleport_failed"
                    append_tick(tick)
                    report["lastError"] = "teleport_failed:%s" % (tpsum.get("outcome") or "")
                    outcome, ok = "teleport_failed", False
                    break
                tick["action"] = "teleport_to_hunt_map"
                append_tick(tick)
                continue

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
                        tick["action"] = "auto_enable_failed"
                        append_tick(tick)
                        outcome, ok = "auto_enable_failed", False
                        report["lastError"] = "auto_enable_failed:%s" % _trunc(call_res.get("reason") or call_res.get("outcome") or "failed", 200)
                        break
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
                if wait_auto_seconds and wait_auto_seconds > 0:
                    if auto_deadline is None:
                        auto_deadline = clock_fn() + float(wait_auto_seconds)
                    tick["action"] = "auto_battle_not_enabled_waiting"
                    append_tick(tick)
                    if clock_fn() >= auto_deadline:
                        outcome, ok = "auto_battle_not_enabled", False
                        report["lastError"] = "auto_battle_not_enabled:builtin_auto_not_on"
                        break
                    sleep_fn(max(0.0, float(poll_interval)))
                    continue
                tick["action"] = "auto_battle_not_enabled_stop"
                append_tick(tick)
                outcome, ok = "auto_battle_not_enabled", False
                report["lastError"] = "auto_battle_not_enabled:builtin_auto_not_on"
                break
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
    ap.add_argument("--max-cycles", type=int, default=120)
    ap.add_argument("--max-seconds", type=float, default=600.0)
    ap.add_argument("--poll-interval", type=float, default=1.0)
    ap.add_argument("--npc-distance", type=float, default=150.0)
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
