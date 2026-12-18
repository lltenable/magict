#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""moli 自动悬赏运行器（Frida+V8 宿主，仅官方客户端 JS 接口）。

只读/分步默认：status、take、finish、walk、npc、run。
不修改游戏文件，不登录，不发裸协议包，不取消任务，不花金币/道具。
离线测试见 bounty-eb59/tests/test_bounty_host.py。
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import os
import random
import re
import secrets
import shutil
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEMPLATE = HERE / "js" / "moli_bounty_runtime.js"
OFFICIAL_FINISH_TEMPLATE = HERE / "js" / "moli_quest_finish.js"
DRIVER = HERE / "frida_auto_inject.py"
HARVEST_WORKSPACE = Path("D:/harness工作区")
WORKSPACE = HERE.parent
# In the main repo copy, real runs/history and the static game DB live in the external
# harvest workspace; never duplicate or rewrite real attempts here.
_EXTERNAL = HARVEST_WORKSPACE if (HARVEST_WORKSPACE / "bounty-eb59").is_dir() else None
DEFAULT_RUNS = (_EXTERNAL / "bounty-eb59" / "runs") if _EXTERNAL else (WORKSPACE / "bounty-eb59" / "runs")
OUT_FRAGMENT = "moli-bounty-result.json"
PAYLOAD_LIMIT = 6144  # 6 KiB 上限（实测长载荷 compile scriptVal=0）
SCHEMA = "moli-bounty-host/1"
SAFE_INT_MAX = 9007199254740991


class HostError(Exception):
    pass


class TransportError(HostError):
    pass


class RpcTimeout(HostError):
    pass


def now_iso():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def atomic_write(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp-" + secrets.token_hex(3))
    text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False, indent=2)
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def append_log(runs_dir: Path, phase: str, payload: dict):
    """用户可读的结构化日志；不记录邮箱、token、原始网络日志。"""
    rec = {"schema": SCHEMA, "phase": phase, "at": now_iso()}
    rec.update(payload)
    runs_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    path = runs_dir / ("%s_%s.json" % (phase, stamp))
    atomic_write(path, rec)
    try:
        with (runs_dir / "events.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + "\n")
    except OSError:
        pass
    return path


def to_number(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return v if math.isfinite(v) else None
    if isinstance(v, str) and v.strip() != "":
        try:
            x = float(v.strip())
            return x if math.isfinite(x) else None
        except ValueError:
            return None
    return None


def norm_id(v):
    n = to_number(v)
    if n is not None and float(n).is_integer() and abs(n) <= SAFE_INT_MAX:
        return int(n)
    if isinstance(v, str):
        return v
    return None


# ---------- 只读状态归一化与决策（纯函数，离线测试覆盖） ----------

REQ_KEYS = ["id", "kind", "itemId", "num", "name", "itemName", "creature.id", "creature.name"]


def normalize_requirement(req):
    if not isinstance(req, dict):
        return {"kind": None, "progress": "unknown_request", "local_done": None, "remaining": None, "raw": req}
    kind = req.get("kind")
    out = {"kind": kind, "raw": req, "local_done": None, "remaining": None}
    for k in ("id", "type", "itemId", "num", "q", "name", "itemName"):
        if k in req:
            out[k if k != "itemName" else "itemName"] = req[k]
    creature = req.get("creature") if isinstance(req.get("creature"), dict) else {}
    if creature:
        out["creature"] = {"id": creature.get("id"), "name": creature.get("name")}
    return out


def analyze_requirement(req, quest_kill):
    """kind=2 仅做本地进度副本判断，不是服务端可交付凭证。

    缺失 questKill / 无法匹配 / 非数字 num / 未知 kind 一律不判定为完成。
    kind=1（收集）由 state104/服务端为准，绝不以本地背包算完成。
    """
    r = normalize_requirement(req)
    if not isinstance(req, dict):
        return r
    kind = req.get("kind")
    if kind != 2:
        if kind == 1:
            r["progress"] = "server_managed_collect"
            r["note"] = "collection_not_asserted"
        else:
            r["progress"] = "unknown_kind"
            r["note"] = "keep_original_kind"
        return r
    target = None
    cr = req.get("creature")
    if isinstance(cr, dict) and cr.get("id") is not None:
        target = cr.get("id")
    r["targetCreatureId"] = target
    if target is None:
        r.update({"progress": "unknown_target", "note": "missing_creature_id"})
        return r
    if quest_kill is None:
        r.update({"progress": "unknown_missing_quest_kill", "note": "missing_quest_kill"})
        return r
    if not isinstance(quest_kill, list):
        r.update({"progress": "unknown_quest_kill", "note": "malformed_quest_kill"})
        return r
    rows = []
    for row in quest_kill:
        if not isinstance(row, dict):
            continue
        cid = row.get("creatureId")
        if cid is not None and str(cid) == str(target):
            rows.append(row)
    if not rows:
        r.update({"progress": "unknown_no_progress_row", "note": "no_matching_creatureId"})
        return r
    nums = []
    for row in rows:
        n = to_number(row.get("num"))
        if n is None:
            r.update({"progress": "unknown_progress", "note": "non_numeric_num"})
            return r
        nums.append(n)
    r["matchedNums"] = nums
    # 同目标多行时：只有所有副本都 <=0 才本地认为够；剩余按正数之和展示。
    remaining = sum(n for n in nums if n > 0)
    done = all(n <= 0 for n in nums)
    r["remaining"] = remaining
    r["local_done"] = done
    r["progress"] = "targets_done" if done else "incomplete"
    return r


def normalize_quest(q, catalog_path=None):
    if isinstance(q, dict):
        # 便于纯逻辑测试直接喂命名对象
        raw = q
        qid, state, name, grade, finish_npc, fname, reqs, kills = (
            q.get("qid"), q.get("state"), q.get("name"), q.get("grade", q.get("c")),
            q.get("finishNpc"), q.get("fName"), q.get("require"), q.get("questKill"))
    elif isinstance(q, list) and len(q) >= 8:
        qid, state, name, grade, finish_npc, fname = q[0], q[1], q[2], q[3], q[4], q[5]
        reqs, kills = q[6], q[7]
        raw = {"qid": qid, "state": state, "name": name, "c": grade, "finishNpc": finish_npc, "fName": fname}
    else:
        return {"qid": None, "state": None, "decision": "malformed", "name": None}
    out = {"qid": norm_id(qid), "name": name, "state": norm_id(state), "grade": norm_id(grade),
           "c": grade, "finishNpc": norm_id(finish_npc)}
    if raw is not None:
        out["type"] = 9  # V8 observe only emits type===9 bounties
    if fname is not None:
        out["fName"] = fname
    raw_state = to_number(state)
    reqs = reqs if isinstance(reqs, list) else []
    # V8 紧凑格式: require=[id,kind,itemId,num,name,itemName,creature.id,creature.name]
    # questKill=[creatureId,num]；命名 dict/list 两种测试输入都接受。
    norm_kills = None
    if kills is not None and isinstance(kills, list):
        norm_kills = [{"creatureId": x[0], "num": x[1]} if isinstance(x, list) and len(x) >= 2 else (dict(x) if isinstance(x, dict) else x) for x in kills]
    norm_reqs = []
    for req in reqs:
        if isinstance(req, list) and len(req) >= 9:
            req = {"id": req[0], "kind": req[1], "type": req[2], "itemId": req[3], "num": req[4],
                   "name": req[5], "itemName": req[6], "creature": {"id": req[7], "name": req[8]}}
        elif isinstance(req, list) and len(req) >= 8:
            # Legacy offline fixtures (before type was added in payload slot 2).
            req = {"id": req[0], "kind": req[1], "itemId": req[2], "num": req[3],
                   "name": req[4], "itemName": req[5], "creature": {"id": req[6], "name": req[7]}}
        norm_reqs.append(analyze_requirement(req, norm_kills))
    out["require"] = norm_reqs
    out["questKill"] = kills if kills is None else norm_kills
    state_int = int(raw_state) if raw_state is not None and float(raw_state).is_integer() else None
    out["state"] = state_int if state_int is not None else (norm_id(state) if state is not None else None)
    # Delivery safety comes only from explicit live numeric integer kinds. Empty/missing,
    # string kind, booleans/floats and unknown numeric kinds are never auto-deliverable.
    kinds = []
    kinds_ok = bool(norm_reqs)
    for r in norm_reqs:
        k = r.get("kind") if isinstance(r, dict) else None
        if type(k) is not int:
            kinds_ok = False
            break
        kinds.append(k)
    out["kindKnown"] = bool(kinds_ok and kinds)
    out["kinds"] = sorted(set(kinds)) if out["kindKnown"] else []
    out["kindSource"] = "live" if out["kindKnown"] else "unknown"
    delivery_kinds_ok = bool(out["kindKnown"] and all(k in (1, 2) for k in kinds))
    is_capture = bool(out["kindKnown"] and any(k == 3 for k in kinds))
    out["captureBlock"] = is_capture
    out["capture"] = is_capture
    if is_capture:
        out["eligible_for_take"] = False
        out["manualOnly"] = True
    else:
        out["eligible_for_take"] = delivery_kinds_ok
    out["eligible_for_finish"] = bool(delivery_kinds_ok and not is_capture)
    if is_capture:
        # Do not offer any automatic finish for capture tasks even if a stale/malformed state says 104.
        out["decision"] = "capture_manual_only"
    elif state_int == 104 and delivery_kinds_ok:
        out["decision"] = "ready_to_finish"  # 唯一可尝试交付的状态
    elif state_int == 104:
        out["decision"] = "blocked_unknown_requirements"
    elif state_int == 103:
        if not reqs:
            out["decision"] = "in_progress"
        elif all(isinstance(r, dict) and r.get("kind") == 2 and r.get("local_done") is True for r in norm_reqs):
            # 包括 num 为负/0；只表示进度副本已够，必须等最新 state 变 104。
            out["decision"] = "await_server_state"
        else:
            out["decision"] = "in_progress"
    elif state_int == 102:
        out["decision"] = "available_not_taken"
    elif state_int == 101:
        out["decision"] = "level_locked"
    elif state_int is None:
        out["decision"] = "unknown_state"
    else:
        out["decision"] = "not_actionable"
    return out


PLAYER_KEYS = ["id", "name", "classId", "pmLevel", "exp", "currentHp", "currentMp", "currentSp", "posMapId", "posX", "posY"]


def _finite_num(v):
    """Strict numeric: exclude bool/NaN/Inf; accept number or non-empty numeric string."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return v if math.isfinite(v) else None
    if isinstance(v, str) and v.strip():
        try:
            x = float(v.strip())
            return x if math.isfinite(x) else None
        except ValueError:
            return None
    return None


def _nonneg_int(v):
    x = _finite_num(v)
    if x is None or x < 0 or not float(x).is_integer():
        return None
    return int(x)


def _signed_int(v):
    x = _finite_num(v)
    if x is None or not float(x).is_integer():
        return None
    return int(x)


def _strict_bool(v):
    return v if isinstance(v, bool) else None


def _valid_bounty_row(q):
    if not (isinstance(q, list) and len(q) >= 8):
        return False
    qid = norm_id(q[0])
    if qid is None or (isinstance(qid, str) and not qid.strip()):
        return False
    if _finite_num(q[1]) is None:
        return False
    if not isinstance(q[6], (list, type(None))) or not isinstance(q[7], (list, type(None))):
        return False
    return True


def validate_observation(raw, catalog_path=None):
    """Strictly validate V8 observe context; return (ok, normalized_or_error).

    player must be exactly the 11-field compact list with recognizable id/hp/map;
    scene must be a dict with all required typed fields; qn must be a finite integer (may be negative after official finish).
    Missing/malformed context never becomes ready.
    """
    if not isinstance(raw, dict):
        return False, {"ready": False, "state": "unknown", "reason": "malformed_transport", "quests": []}
    if raw.get("s") != "ready":
        return False, {"ready": False, "state": raw.get("s") or "unknown",
                       "reason": raw.get("r") or raw.get("e") or "not_ready", "quests": [], "raw": raw}
    player = raw.get("p")
    if not isinstance(player, list) or len(player) != len(PLAYER_KEYS):
        return False, {"ready": False, "state": "unknown", "reason": "malformed_player_list_length", "quests": []}
    pid = _nonneg_int(player[0])
    if pid is None or pid <= 0:
        return False, {"ready": False, "state": "unknown", "reason": "invalid_player_id", "quests": []}
    if not isinstance(player[1], str) or not player[1].strip():
        return False, {"ready": False, "state": "unknown", "reason": "invalid_player_name", "quests": []}
    hp = _finite_num(player[5])
    if hp is None:
        return False, {"ready": False, "state": "unknown", "reason": "invalid_player_hp", "quests": []}
    pos_map = _nonneg_int(player[8])
    if pos_map is None or pos_map <= 0:
        return False, {"ready": False, "state": "unknown", "reason": "invalid_player_pos_map", "quests": []}
    for idx in (2, 3, 4, 6, 7, 9, 10):
        if _finite_num(player[idx]) is None:
            return False, {"ready": False, "state": "unknown", "reason": "invalid_player_field_%s" % PLAYER_KEYS[idx], "quests": []}
    p = {PLAYER_KEYS[i]: player[i] for i in range(len(PLAYER_KEYS))}
    sc_raw = raw.get("sc")
    if not isinstance(sc_raw, dict):
        return False, {"ready": False, "state": "unknown", "reason": "missing_or_invalid_scene", "quests": [], "player": p}
    required_scene_keys = ("m", "ib", "fg", "wk", "pz", "sw")
    missing = [k for k in required_scene_keys if k not in sc_raw]
    if missing:
        return False, {"ready": False, "state": "unknown", "reason": "missing_scene_fields:" + ",".join(missing), "quests": [], "player": p}
    map_id = _nonneg_int(sc_raw.get("m"))
    if map_id is None:
        return False, {"ready": False, "state": "unknown", "reason": "invalid_scene_mapId", "quests": [], "player": p}
    ib = _strict_bool(sc_raw.get("ib"))
    fg = _strict_bool(sc_raw.get("fg"))
    wk = _strict_bool(sc_raw.get("wk"))
    pz = _strict_bool(sc_raw.get("pz"))
    sw = _strict_bool(sc_raw.get("sw"))
    if ib is None or fg is None or wk is None or pz is None or sw is None:
        return False, {"ready": False, "state": "unknown", "reason": "invalid_scene_bool_field", "quests": [], "player": p}
    qn = _signed_int(raw.get("qn"))  # server may return negative slot count after finish; integer only, never a safety flag
    if qn is None:
        return False, {"ready": False, "state": "unknown", "reason": "invalid_quest_count_qn", "quests": [], "player": p}
    qraw = raw.get("q")
    if not isinstance(qraw, list):
        return False, {"ready": False, "state": "unknown", "reason": "malformed_quests", "quests": [], "player": p}
    for qi, q in enumerate(qraw):
        if not _valid_bounty_row(q):
            return False, {"ready": False, "state": "unknown", "reason": "malformed_bounty_row_%d" % qi, "quests": [], "player": p}
    quests = [normalize_quest(q, catalog_path=catalog_path) for q in qraw]
    scene = {"mapId": map_id, "inBattle": ib, "fighting": fg, "walkable": wk, "paused": pz, "taskSweep": sw,
             "walkerX": _finite_num(sc_raw.get("x")), "walkerY": _finite_num(sc_raw.get("y"))}
    return True, {"ready": True, "state": "ready", "player": p, "qn": qn, "scene": scene,
                  "quests": quests, "bounties": quests,
                  "summary": {
                      "totalBounties": len(quests),
                      "readyQids": [q["qid"] for q in quests if q.get("decision") == "ready_to_finish"],
                      "awaitServerQids": [q["qid"] for q in quests if q.get("decision") == "await_server_state"],
                      "inProgressQids": [q["qid"] for q in quests if q.get("decision") == "in_progress"],
                      "unknownQids": [q["qid"] for q in quests if str(q.get("decision", "")).startswith("unknown") or q.get("decision") == "malformed"],
                      "captureQids": [q["qid"] for q in quests if q.get("captureBlock") is True],
                  }}


def normalize_status(raw, catalog_path=None):
    """Convert V8 observe result to stable JSON; strict ready checks."""
    _, result = validate_observation(raw, catalog_path=catalog_path)
    return result


def find_bounty(status, qid):
    target = norm_id(qid)
    for q in status.get("quests", []):
        if str(q.get("qid")) == str(target):
            return q
    return None


def delivery_eligible(q):
    """Strict: only explicit live numeric integer kinds subset {1,2}, known and non-capture."""
    if not isinstance(q, dict):
        return False
    kinds = q.get("kinds")
    return (q.get("state") == 104 and q.get("kindKnown") is True
            and isinstance(kinds, list) and bool(kinds)
            and all(type(k) is int and k in (1, 2) for k in kinds)
            and not q.get("captureBlock") and not q.get("capture"))


def can_move(status):
    """移动/交互前的宿主门控，与 V8 内门控双重检查。返回 None 或拒绝原因。"""
    if not status or not status.get("ready"):
        return "status_not_ready:" + str((status or {}).get("reason", "unknown"))
    sc = status.get("scene") or {}
    if sc.get("taskSweep") is not False:
        return "task_sweep_or_unknown"
    if sc.get("inBattle") is not False:
        return "in_battle_or_unknown"
    if sc.get("fighting") is not False:
        return "fighting_or_unknown"
    if sc.get("walkable") is not True:
        return "not_walkable"
    if sc.get("paused") is not False:
        return "paused_or_unknown"
    hp = to_number((status.get("player") or {}).get("currentHp"))
    if hp is None or hp <= 0:
        return "player_hp_unknown_or_dead"
    return None


def safe_key(key):
    return isinstance(key, str) and re.match(r"^(0|[1-9][0-9]*)$", key) is not None and int(key) <= SAFE_INT_MAX


def initcb_payload(v):
    """解析 rpc initCB 的紧凑响应 {s:'resolved', p:{f,n,d:{key:[c,qid,state]}}}。"""
    if not isinstance(v, dict):
        return {"ok": False, "reason": "malformed_response"}
    if v.get("s") == "rejected":
        return {"ok": False, "reason": "rejected", "error": v.get("e"), "response": v.get("p")}
    if v.get("s") != "resolved":
        return {"ok": False, "reason": v.get("s") or "not_resolved"}
    p = v.get("p") or {}
    if p.get("f") is not True:
        info = p.get("info")
        return {"ok": False, "reason": "flag_false", "info": info, "response": p}
    d = p.get("d") if isinstance(p.get("d"), dict) else {}
    items = []
    for k, val in d.items():
        if isinstance(val, list) and len(val) >= 3:
            rec = {"key": str(k), "c": val[0], "qid": norm_id(val[1]), "state": norm_id(val[2])}
            if len(val) >= 4 and isinstance(val[3], list):
                rec["kinds"] = list(val[3])
            items.append(rec)
        elif isinstance(val, dict):
            rec = {"key": str(k), "c": val.get("c"), "qid": norm_id(val.get("qid")), "state": norm_id(val.get("state"))}
            if isinstance(val.get("kinds"), list):
                rec["kinds"] = list(val.get("kinds"))
            items.append(rec)
    return {"ok": True, "items": items, "n": p.get("n"), "response": p}


DEFAULT_QUEST_CATALOG_JSON = ((_EXTERNAL / "bounty-eb59" / "runtime-src" / "QuestCatalog.json") if _EXTERNAL else (WORKSPACE / "bounty-eb59" / "runtime-src" / "QuestCatalog.json"))
USER_CATALOG_JSON = Path("D:/Git/11/magict/Data/QuestCatalog.json")
DEFAULT_QUEST_DB = ((_EXTERNAL / "mcgame-data" / "build" / "mcgame_data.sqlite") if _EXTERNAL else (WORKSPACE / "mcgame-data" / "build" / "mcgame_data.sqlite"))


def _quest_requirements_from_local_catalog(qid, catalog_path=None):
    """Load static user-supplied quest requirements only (never logs/tokens).

    Returns list of requirement dicts with kind, or None when no trustworthy static source has qid.
    """
    candidates = []
    if catalog_path is not None:
        candidates.append(("catalog", Path(catalog_path)))
    candidates += [("catalog", DEFAULT_QUEST_CATALOG_JSON), ("catalog", USER_CATALOG_JSON), ("sqlite", DEFAULT_QUEST_DB)]
    qid_s = str(norm_id(qid))
    for kind, path in candidates:
        try:
            if not path.exists():
                continue
            if kind == "catalog":
                data = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(data, list):
                    continue
                for entry in data:
                    if not isinstance(entry, dict) or str(entry.get("id")) != qid_s:
                        continue
                    objs = entry.get("objectives")
                    if not isinstance(objs, list) or not objs:
                        return None
                    reqs = []
                    for obj in objs:
                        if not isinstance(obj, dict):
                            return None
                        k = obj.get("kind")
                        if isinstance(k, bool) or not isinstance(k, (int, float)) or not math.isfinite(k) or int(k) != k:
                            return None
                        reqs.append({"kind": int(k), "source": str(path.name)})
                    return reqs
            else:
                import sqlite3
                uri = "file:" + str(path).replace("\\", "/") + "?mode=ro"
                con = sqlite3.connect(uri, uri=True)
                try:
                    rows = con.execute("SELECT kind FROM quest_require WHERE qid = ?", (qid_s,)).fetchall()
                finally:
                    con.close()
                if not rows:
                    continue
                reqs = []
                for (k,) in rows:
                    if isinstance(k, bool):
                        return None
                    try:
                        if isinstance(k, str):
                            kk = float(k.strip()) if k.strip() else None
                        else:
                            kk = float(k)
                    except (TypeError, ValueError):
                        return None
                    if kk is None or not math.isfinite(kk) or int(kk) != kk:
                        return None
                    reqs.append({"kind": int(kk), "source": str(path.name)})
                return reqs
        except Exception:
            continue
    return None


def resolve_quest_kinds(qid, live_requirements=None, catalog_path=None, initcb_kinds=None):
    """Return (kinds_or_None, source); live reqs are checked, otherwise static catalog or initCB compact kinds."""
    if isinstance(live_requirements, list) and live_requirements:
        kinds = []
        for r in live_requirements:
            if not isinstance(r, dict):
                return None, "live_invalid"
            k = r.get("kind")
            if isinstance(k, bool) or k is None:
                return None, "live_missing_kind"
            if isinstance(k, str):
                try:
                    k = int(k.strip()) if k.strip() else None
                except ValueError:
                    return None, "live_bad_kind"
            if isinstance(k, float) and math.isfinite(k) and int(k) == k:
                k = int(k)
            if not isinstance(k, int) or isinstance(k, bool):
                return None, "live_bad_kind"
            kinds.append(k)
        return kinds, "live"
    cat = _quest_requirements_from_local_catalog(qid, catalog_path=catalog_path)
    if cat:
        return [r["kind"] for r in cat], "catalog:" + str(cat[0].get("source"))
    if isinstance(initcb_kinds, list) and initcb_kinds:
        valid = []
        for x in initcb_kinds:
            if isinstance(x, bool) or x is None:
                return None, "initcb_bad_kind"
            if isinstance(x, (int, float)) and math.isfinite(x) and int(x) == x:
                valid.append(int(x))
            elif isinstance(x, str) and x.strip():
                try:
                    xx = float(x.strip())
                    if not math.isfinite(xx) or int(xx) != xx:
                        return None, "initcb_bad_kind"
                    valid.append(int(xx))
                except ValueError:
                    return None, "initcb_bad_kind"
            else:
                return None, "initcb_bad_kind"
        if valid:
            return valid, "initcb.require"
    return None, "unknown"


def capture_decision(qid, live_requirements=None, catalog_path=None, initcb_kinds=None):
    """Classify one quest for take policy. Any kind==3 blocks; unknown requirements block conservatively."""
    kinds, source = resolve_quest_kinds(qid, live_requirements, catalog_path, initcb_kinds)
    if kinds is None:
        return {"kindKnown": False, "eligible_for_take": False, "captureBlock": None,
                "reason": "requirements_unknown_or_invalid", "source": source}
    has_capture = any(int(x) == 3 for x in kinds)
    allowed = all(int(x) in (1, 2, 3) for x in kinds)
    if has_capture:
        return {"kindKnown": True, "kinds": sorted(set(int(x) for x in kinds)), "eligible_for_take": False,
                "captureBlock": True, "reason": "capture_kind3_forbidden", "source": source,
                "manualOnly": True, "autoCancel": False}
    if not allowed:
        return {"kindKnown": True, "kinds": sorted(set(int(x) for x in kinds)), "eligible_for_take": False,
                "captureBlock": False, "reason": "unknown_requirement_kind", "source": source}
    return {"kindKnown": True, "kinds": sorted(set(int(x) for x in kinds)), "eligible_for_take": True,
            "captureBlock": False, "reason": "no_capture_kind3", "source": source}


def choose_take(items, status, qid=None, catalog_path=None):
    """Select one initCB state=102 safe-key candidate not already held, with no capture kind3.

    Requirements are resolved from current quest details, initCB require kinds, or static catalog.
    Name/description is never used to classify. Unknown requirements conservatively refuse candidate.
    """
    taken = {str(q.get("qid")) for q in status.get("quests", []) if q.get("qid") is not None}
    reasons = []
    chosen = None
    for it in items:
        key = str(it.get("key"))
        if qid is not None and str(it.get("qid")) != str(norm_id(qid)):
            continue
        if not safe_key(key):
            reasons.append({"key": key, "qid": it.get("qid"), "skip": "unsafe_key"})
            continue
        if norm_id(it.get("state")) != 102:
            reasons.append({"key": key, "qid": it.get("qid"), "skip": "not_state_102", "state": it.get("state")})
            continue
        if str(it.get("qid")) in taken:
            reasons.append({"key": key, "qid": it.get("qid"), "skip": "already_taken"})
            continue
        live = it.get("require")
        if isinstance(live, list) and live and all(isinstance(x, dict) for x in live):
            live_reqs = live
        else:
            live_reqs = None
        dec = capture_decision(it.get("qid"), live_requirements=live_reqs, catalog_path=catalog_path,
                               initcb_kinds=it.get("kinds") if it.get("kinds") is not None else it.get("requireKinds"))
        if not dec.get("eligible_for_take"):
            reasons.append({"key": key, "qid": it.get("qid"), "skip": dec.get("reason"),
                            "captureBlock": dec.get("captureBlock"), "kinds": dec.get("kinds"), "source": dec.get("source")})
            continue
        if chosen is None:
            chosen = dict(it)
            chosen["eligibility"] = dec
    return chosen, reasons


# ---------- 宿主 ----------

DISTANCE_REJECTION_PATTERNS = (
    "cách npc quá xa", "cach npc qua xa", "npc quá xa", "npc qua xa",
    "quá xa", "qua xa", "too far", "too_far", "out of range", "distance too",
    "khoảng cách", "khoang cach",
)
PERMANENT_REJECTION_PATTERNS = (
    "not enough", "not_enough", "insufficient", "không đủ", "khong du", "bag full",
    "túi đầy", "tui day", "inventory full", "capacity", "already claimed", "expired",
    "hết hạn", "không hợp lệ", "invalid", "đã nhận", "already received", "no award",
)


def classify_finish_rejection(info):
    """Classify explicit server flag:false info. Only distance is ever retryable."""
    if not isinstance(info, str):
        return "unknown"
    s = info.strip().casefold()
    if not s:
        return "unknown"
    if any(p in s for p in PERMANENT_REJECTION_PATTERNS):
        return "permanent"
    if any(p in s for p in DISTANCE_REJECTION_PATTERNS):
        return "distance"
    return "unknown"


def _without_history(entry):
    return {k: copy.deepcopy(v) for k, v in entry.items() if k != "history"}


class AttemptStore:
    """持久化已发送动作与明确回执；历史只归档不删除。

    旧格式（仅 action_id/n/at，无状态）默认阻断。只读结构化 finish_*.json 日志中
    与 action_id 精确匹配的明确 resolved flag:false 回执可升级为 flag_false；
    不读原始 ws-probe。任何 timeout/rejected/accepted_unconfirmed/无结论均不自动重试。
    """

    def __init__(self, path: Path, log_dir=None):
        self.path = Path(path)
        self.log_dir = Path(log_dir) if log_dir is not None else self.path.parent
        self.data = {"take": {}, "finish": {}}
        try:
            if self.path.exists():
                j = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(j, dict):
                    self.data = {"take": dict(j.get("take") or {}), "finish": dict(j.get("finish") or {})}
        except Exception:
            # 损坏时保守：保留文件原样，不自动清空，避免重复发送。
            self.data = {"take": {}, "finish": {}, "_load_error": True}

    def _legacy_evidence(self, key, raw_entry):
        """Find explicit server flag:false evidence for a legacy claim from host logs."""
        action_id = raw_entry.get("action_id")
        if not isinstance(action_id, str) or not action_id:
            return None
        try:
            logs = sorted(self.log_dir.glob("finish_*.json"), reverse=True)
        except OSError:
            return None
        for lp in logs:
            try:
                j = json.loads(lp.read_text(encoding="utf-8"))
            except Exception:
                continue
            if not isinstance(j, dict):
                continue
            if j.get("phase") not in (None, "finish"):
                continue
            if j.get("action_id") != action_id or str(norm_id(j.get("qid"))) != str(key):
                continue
            rpc_s = (j.get("rpc") or {}).get("s") if isinstance(j.get("rpc"), dict) else None
            resp = j.get("response")
            if rpc_s != "resolved" or not isinstance(resp, dict) or resp.get("flag") is not False:
                continue
            ctx = {}
            before = j.get("before")
            if isinstance(before, dict):
                p = before.get("player") or {}
                sc = before.get("scene") or {}
                m = norm_id(sc.get("mapId"))
                x, y = to_number(p.get("posX")), to_number(p.get("posY"))
                if isinstance(m, int) and x is not None and y is not None:
                    ctx = {"mapId": m, "posX": x, "posY": y, "source": "legacy_log_before"}
            return {"status": "flag_false", "serverReceived": True, "flagConfirmed": True,
                    "response": copy.deepcopy(resp), "reason": resp.get("info") or "server_false",
                    "reasonClass": classify_finish_rejection(resp.get("info")), "context": ctx,
                    "evidenceLog": str(lp.name)}
        return None

    def attempt_view(self, kind, key):
        """Return an enriched copy; migration is persisted only on next claim/result write."""
        raw = self.data[kind].get(str(key))
        if not isinstance(raw, dict):
            return None
        e = copy.deepcopy(raw)
        if "history" not in e or not isinstance(e.get("history"), list):
            e["history"] = [_without_history(e)]
        if e.get("status") is None:
            if kind == "finish":
                ev = self._legacy_evidence(str(key), raw)
                if ev:
                    ctx = ev.pop("context", {})
                    e.update(ev)
                    if ctx:
                        e["rejectedContext"] = ctx
                    e["history"].append(dict({"action_id": e.get("action_id"), "n": e.get("n"), "at": e.get("at"),
                                              "status": "flag_false", "flagConfirmed": True, "serverReceived": True,
                                              "migratedEvidence": ev.get("evidenceLog"), "rejectedContext": ctx}))
                else:
                    e["status"] = "legacy_claim_unresolved"
            else:
                e["status"] = "pending_unconfirmed"
        e["version"] = 2
        e["serverReceived"] = bool(e.get("serverReceived"))
        e["flagConfirmed"] = bool(e.get("flagConfirmed"))
        return e

    def has(self, kind, key):
        return str(key) in self.data[kind]

    def claim(self, kind, key, info):
        self.data[kind][str(key)] = dict(info, at=now_iso())
        atomic_write(self.path, self.data)

    def claim_retry(self, kind, key, info):
        """Archive the previous complete attempt, then create a new action id record."""
        old = self.attempt_view(kind, key)
        if old is None:
            raise HostError("claim_retry_without_prior_attempt")
        old_key = str(key)
        if kind == "finish":
            # Persistent per-quest budget: first send + at most one retry = 2 distinct action ids.
            prior_ids = set()
            if old.get("action_id"):
                prior_ids.add(old.get("action_id"))
            for h in (old.get("history") or []):
                if isinstance(h, dict) and h.get("action_id"):
                    prior_ids.add(h.get("action_id"))
            if len(prior_ids) >= 2:
                raise HostError("retry_budget_exhausted")
            hist = []
            seen_ids = set()
            for h in (old.get("history") or []):
                if not isinstance(h, dict):
                    continue
                # Once a result has been recorded, history[0] is only a pre-result stub
                # with same action_id as the final record; keep the richer final record only.
                if h.get("action_id") == old.get("action_id") and "status" not in h:
                    continue
                aid = h.get("action_id")
                if aid is not None and aid in seen_ids:
                    continue
                if aid is not None:
                    seen_ids.add(aid)
                hist.append(copy.deepcopy(h))
            prev_final = _without_history(old)
            if prev_final.get("action_id") not in seen_ids:
                hist.append(prev_final)
            new = dict(info, at=now_iso(), version=2, status="pending_unconfirmed",
                       serverReceived=False, flagConfirmed=False, response=None,
                       history=hist, retryOf=old.get("action_id"))
            self.data[kind][old_key] = new
            atomic_write(self.path, self.data)
            return new
        raise HostError("retry_only_supported_for_finish")

    def record_result(self, kind, key, fields):
        """Attach server/timeout outcome to latest attempt atomically, preserving history."""
        k = str(key)
        raw = self.data[kind].get(k)
        if not isinstance(raw, dict):
            return None
        if "history" not in raw or not isinstance(raw.get("history"), list):
            raw["history"] = [_without_history(raw)]
        raw.update(copy.deepcopy(fields))
        if kind == "finish":
            ids = set()
            if raw.get("action_id"):
                ids.add(raw.get("action_id"))
            for h in (raw.get("history") or []):
                if isinstance(h, dict) and h.get("action_id"):
                    ids.add(h.get("action_id"))
            raw["attemptCount"] = len(ids)
        raw["version"] = 2
        raw["updatedAt"] = now_iso()
        self.data[kind][k] = raw
        atomic_write(self.path, self.data)
        return raw


def finish_retry_decision(prev, q, n, proof):
    """Pure guard for generating a second finish action id.

    Only an explicit resolved server flag:false distance rejection qualifies, and the
    latest status must be non-capture 104 for same qid/finishNpc with verified proximity.
    """
    if not isinstance(prev, dict):
        return False, "no_prior_attempt"
    if prev.get("status") != "flag_false" or prev.get("flagConfirmed") is not True or prev.get("serverReceived") is not True:
        return False, "prior_not_explicit_server_flag_false"
    p = prev.get("response")
    if not isinstance(p, dict) or p.get("flag") is not False:
        return False, "prior_response_not_flag_false"
    rc = prev.get("reasonClass") or classify_finish_rejection(prev.get("reason") or p.get("info"))
    if rc != "distance":
        return False, "prior_rejection_is_not_distance"
    if not isinstance(q, dict) or not delivery_eligible(q):
        return False, "current_not_noncapture_state104"
    prev_n = to_number(prev.get("n"))
    if prev_n is None or to_number(n) is None or prev_n != to_number(n):
        return False, "finish_npc_changed_since_rejection"
    if not isinstance(proof, dict) or proof.get("ok") is not True or proof.get("npcId") != to_number(n):
        return False, "distance_retry_requires_verified_proximity"
    ctx = prev.get("rejectedContext") or {}
    if not isinstance(ctx, dict):
        return False, "missing_rejection_position_context"
    ctx_map = ctx.get("mapId")
    ctx_pos = (to_number(ctx.get("posX")), to_number(ctx.get("posY")))
    proof_pos = proof.get("playerPos") or [None, None]
    if ctx_map is None or ctx_pos[0] is None or ctx_pos[1] is None:
        return False, "missing_rejection_position_context"
    if ctx_map != proof.get("playerMapId"):
        return False, "map_changed_since_distance_rejection_no_auto_transfer"
    try:
        moved = math.hypot(float(proof_pos[0]) - ctx_pos[0], float(proof_pos[1]) - ctx_pos[1])
    except (TypeError, ValueError):
        return False, "rejection_position_proof_invalid"
    if moved < 0.5:
        return False, "position_unchanged_since_distance_rejection"
    return True, "explicit_distance_rejection_and_new_proximity_verified"


def _read_static_npc(npc_id, db_path=None):
    """Read-only lookup of world spawn coordinates for a finish NPC.

    Uses live same-map npcs first in callers; this is fallback for map identity only.
    Returns {id,name,mapId,x,y,source} or None. Never opens game process/logs for secrets.
    """
    nid = _finite_num(npc_id)
    if nid is None or not float(nid).is_integer() or nid <= 0:
        return None
    path = Path(db_path) if db_path is not None else DEFAULT_QUEST_DB
    try:
        import sqlite3
        uri = "file:" + str(path).replace("\\", "/") + "?mode=ro"
        con = sqlite3.connect(uri, uri=True)
        try:
            row = con.execute("SELECT id,name,posMapId,posX,posY FROM npc WHERE id = ?", (str(int(nid)),)).fetchone()
        finally:
            con.close()
    except Exception:
        return None
    if not row:
        return None
    mid = _finite_num(row[2]); x = _finite_num(row[3]); y = _finite_num(row[4])
    if mid is None or not float(mid).is_integer() or mid < 0 or x is None or y is None:
        return None
    return {"id": int(nid), "name": row[1], "mapId": int(mid), "x": x, "y": y, "source": str(path.name)}


def player_xy(status):
    """Current character position from fresh status player data; None if unreadable."""
    p = (status or {}).get("player") if isinstance(status, dict) else None
    if not isinstance(p, dict):
        return None
    x, y = _finite_num(p.get("posX")), _finite_num(p.get("posY"))
    if x is None or y is None:
        return None
    return [x, y]


def npc_proximity_proof(status, q, runtime_npc, threshold=150.0):
    """Verify non-capture 104, same map, realtime NPC coords and actual character distance.

    runtime_npc is read from the game's active.npcs.byId; static DB is never accepted as proof
    of live position. Returns dict ok + reasons/distance; never assumes route dispatched==arrived.
    """
    out = {"ok": False, "npcId": None, "playerMapId": None, "playerPos": None,
           "npcPos": None, "distance": None, "threshold": threshold}
    if not isinstance(status, dict) or not status.get("ready"):
        out["reason"] = "status_not_ready"; return out
    if not isinstance(q, dict) or q.get("state") != 104 or q.get("captureBlock") or q.get("capture"):
        out["reason"] = "not_noncapture_state104"; return out
    n = norm_id(q.get("finishNpc"))
    out["npcId"] = n
    if not isinstance(n, int):
        out["reason"] = "finishNpc_invalid"; return out
    sc = status.get("scene") or {}
    out["playerMapId"] = sc.get("mapId")
    out["playerPos"] = player_xy(status)
    if out["playerPos"] is None or not isinstance(out["playerMapId"], int):
        out["reason"] = "player_position_or_map_unknown"; return out
    if not isinstance(runtime_npc, dict) or runtime_npc.get("id") != n:
        out["reason"] = "runtime_npc_missing"; return out
    nx, ny = _finite_num(runtime_npc.get("x")), _finite_num(runtime_npc.get("y"))
    if nx is None or ny is None:
        out["reason"] = "runtime_npc_coords_unknown"; return out
    out["npcPos"] = [nx, ny]
    try:
        out["distance"] = math.hypot(out["playerPos"][0] - nx, out["playerPos"][1] - ny)
    except Exception:
        out["reason"] = "distance_uncomputable"; return out
    if out["distance"] > threshold:
        out["reason"] = "too_far"; return out
    out["ok"] = True; out["reason"] = "near_enough"
    return out


def read_npc_runtime(transport, npc_id):
    """Read-only active.npcs.byId lookup via V8; no clicker/move side effects."""
    try:
        v = transport.invoke({"op": "npc", "id": int(npc_id), "read": True}, poll_timeout=0)
    except (HostError, ValueError, TypeError) as e:
        return {"ok": False, "reason": "npc_read_transport_error:" + str(e)}
    if not isinstance(v, dict):
        return {"ok": False, "reason": "npc_read_malformed"}
    if v.get("s") != "npc":
        return {"ok": False, "reason": v.get("r") or v.get("s") or "npc_not_found", "raw": v}
    x, y = _finite_num(v.get("x")), _finite_num(v.get("y"))
    if x is None or y is None:
        return {"ok": False, "reason": "npc_coords_unknown", "raw": v}
    return {"ok": True, "id": norm_id(v.get("id")), "x": x, "y": y,
            "busy": v.get("busy") is True, "mapId": norm_id(v.get("m"))}


def _rpc_outcome(v):
    """Normalize compact V8 RPC record into dict with s/p/e.

    v5 V8 returns a reference object {s, p?, e?, at}; old fixtures return {s:'resolved', p:...}.
    Accept both without changing payload semantics. Any unknown state is not success.
    """
    if not isinstance(v, dict):
        return {"s": "unknown", "e": "malformed_rpc"}
    s = v.get("s")
    if s == "resolved":
        return {"s": "resolved", "p": v.get("p") or {}, "at": v.get("at")}
    if s == "rejected":
        return {"s": "rejected", "e": v.get("e"), "at": v.get("at")}
    if s == "pending":
        return {"s": "pending", "at": v.get("at")}
    if s == "refused":
        return {"s": "refused", "r": v.get("r")}
    if s == "unknown":
        return {"s": "unknown", "r": v.get("r") or v.get("e")}
    if s == "error":
        return {"s": "error", "e": v.get("e")}
    return {"s": s or "unknown", "e": v.get("e"), "r": v.get("r")}


class _PersistentWorker:
    """JSONL client around frida_host_worker.py. One game attach per host process."""
    def __init__(self, python, worker_path, pid):
        import queue
        import threading
        self.pid = int(pid)
        self._queue = queue.Queue()
        self._dead_reason = None
        env = dict(os.environ)
        env.setdefault("PYTHONIOENCODING", "utf-8")
        self._proc = subprocess.Popen(
            [str(python), "-B", "-u", str(worker_path), "--pid", str(self.pid), "--out-fragment", OUT_FRAGMENT],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace", bufsize=1, env=env)
        def pump():
            try:
                for line in self._proc.stdout:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        self._queue.put(json.loads(line))
                    except Exception:
                        self._queue.put({"ok": False, "error": "worker_non_json:" + line[:160]})
            except Exception as e:
                self._dead_reason = str(e)[:160]
            finally:
                self._queue.put({"__eof__": True, "returncode": self._proc.poll()})
        self._reader = threading.Thread(target=pump, name="frida-host-worker-reader", daemon=True)
        self._reader.start()
        self._stderr_thread = threading.Thread(target=self._drain_stderr, daemon=True)
        self._stderr_thread.start()
        hello = self._next(timeout=25.0)
        if not isinstance(hello, dict) or hello.get("ok") is not True or hello.get("ready") is not True:
            err = str((hello or {}).get("error") or "timeout")
            self.close(force=True)
            raise HostError("worker_handshake_failed:" + err)

    def _drain_stderr(self):
        try:
            for _ in self._proc.stderr:
                pass
        except Exception:
            pass

    def _next(self, timeout=25.0):
        import queue
        try:
            msg = self._queue.get(timeout=timeout)
        except queue.Empty:
            raise TransportError("persistent_worker_timeout")
        if msg.get("__eof__"):
            self._dead_reason = "worker_exit_%s" % msg.get("returncode")
            raise TransportError("persistent_worker_exited:" + str(msg.get("returncode")))
        return msg

    def _rpc(self, obj, timeout=25.0):
        if self._dead_reason:
            raise TransportError(self._dead_reason)
        if self._proc.poll() is not None:
            raise TransportError("persistent_worker_not_running")
        try:
            self._proc.stdin.write(json.dumps(obj, ensure_ascii=True, separators=(",", ":")) + "\n")
            self._proc.stdin.flush()
        except Exception as e:
            raise TransportError("persistent_worker_write:" + str(e)[:120])
        return self._next(timeout=timeout)

    def eval_code(self, code, nonce, timeout=30.0):
        r = self._rpc({"cmd": "eval", "code": code, "nonce": nonce}, timeout=timeout)
        if not r.get("ok"):
            err = str(r.get("error") or "worker_eval_failed")
            if "eval_timeout" in err or "worker_timeout" in err:
                raise RpcTimeout(err[:180])
            raise TransportError("persistent_" + err[:180])
        if r.get("nonce") != nonce:
            raise TransportError("persistent_nonce_mismatch")
        return r

    def read_result(self, nonce):
        r = self._rpc({"cmd": "read", "nonce": nonce}, timeout=10.0)
        return r.get("v") if r.get("ok") else None

    def close(self, force=False):
        proc = getattr(self, "_proc", None)
        if proc is None:
            return
        try:
            if proc.poll() is None and not force:
                proc.stdin.write('{"cmd":"quit"}\n')
                proc.stdin.flush()
                proc.wait(timeout=2.0)
        except Exception:
            pass
        try:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=2.0)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass


class FridaTransport:
    def __init__(self, pid, runs_dir=DEFAULT_RUNS, template=TEMPLATE, driver=DRIVER,
                 out_dir=None, python=None, result_timeout=10.0, rpc_timeout=10.0, persistent=None):
        self.pid = int(pid)
        # Opt-in persistent FRIDA worker: one attach + one script per host process.
        # Direct construction defaults to legacy subprocess mode so existing offline driver tests stay valid.
        if persistent is None:
            persistent = (os.environ.get("MOLI_PERSISTENT") == "1")
        self.persistent = bool(persistent)
        self._worker = None
        self._worker_cmds = 0
        self.runs_dir = Path(runs_dir)
        self.template = str(template)
        self.driver = str(driver)
        self.python = python or sys.executable
        local = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/AppData/Local")
        self.out_dir = Path(out_dir) if out_dir else Path(local) / "MCGame"
        self.out_path = self.out_dir / OUT_FRAGMENT
        self.payload_path = self.runs_dir / (".payload-%s.js" % self.pid)
        self.result_timeout = result_timeout
        self.rpc_timeout = rpc_timeout
        self.official_finish_template = str(HERE / "js" / "moli_q0172_finish.js")

    def _read_result(self, nonce):
        try:
            st = self.out_path.stat()
            j = json.loads(self.out_path.read_text(encoding="utf-8"))
        except Exception:
            return None, None
        if not isinstance(j, dict) or j.get("ok") is not True or j.get("nonce") != nonce:
            return None, None
        v = j.get("v")
        if not isinstance(v, dict):
            return None, None
        return v, (st.st_mtime_ns, st.st_size)

    def invoke(self, cmd, poll_timeout=10.0, allow_pending=False):
        if self.persistent:
            return self._invoke_persistent(cmd, poll_timeout=poll_timeout, allow_pending=allow_pending)
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        nonce = "n" + secrets.token_hex(6)
        full_cmd = dict(cmd, nonce=nonce)
        full_cmd.setdefault("id", "a" + uuid.uuid4().hex[:10])
        template_path = self.official_finish_template if cmd.get("op") == "questfinish" else self.template
        if not Path(template_path).exists():
            raise TransportError("template_missing:" + str(template_path))
        code = Path(template_path).read_text(encoding="utf-8").replace("__MOLI_CMD__", json.dumps(full_cmd, ensure_ascii=True, separators=(",", ":")))
        if len(code.encode("utf-8")) >= PAYLOAD_LIMIT:
            raise TransportError("payload_too_large:%d" % len(code.encode("utf-8")))
        if not all(ord(ch) < 128 for ch in code):
            raise TransportError("payload_not_ascii")
        atomic_write(self.payload_path, code)
        before = None
        try:
            st = self.out_path.stat()
            before = (st.st_mtime_ns, st.st_size)
        except OSError:
            pass
        try:
            proc = subprocess.run(
                [self.python, self.driver, "--pid", str(self.pid), "--code-file=" + str(self.payload_path),
                 "--out-fragment=" + OUT_FRAGMENT],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=55)
        except subprocess.TimeoutExpired:
            raise TransportError("injector_timeout_55s")
        if proc.returncode != 0:
            tail = (proc.stdout or "")[-220:] + " " + (proc.stderr or "")[-120:]
            raise TransportError("injector_exit_%s:%s" % (proc.returncode, " ".join(tail.split())))
        v, stamp = self._read_result(nonce)
        if v is None or stamp == before:
            raise TransportError("no_fresh_result_file")
        deadline = time.monotonic() + max(0.0, poll_timeout)
        while v.get("s") == "pending" and not allow_pending and time.monotonic() < deadline:
            time.sleep(0.15)
            v2, stamp2 = self._read_result(nonce)
            if v2 is not None and stamp2 != stamp:
                v, stamp = v2, stamp2
        if v.get("s") == "pending" and not allow_pending:
            raise RpcTimeout("rpc_pending_timeout")
        return v

    def _invoke_persistent(self, cmd, poll_timeout=10.0, allow_pending=False):
        """Execute one existing JS template over one live attached Frida worker.

        JS is unchanged. A pending RPC is re-read by evaluating the same action id:
        the V8 cache returns its result without sending a second network request.
        If the worker/game dies, raise and stop; never auto-resend a write.
        """
        pid = int(self.pid)
        if sys.platform != "win32":
            raise TransportError("persistent_requires_windows")
        try:
            import psutil
            p = psutil.Process(pid)
            exe = (p.exe() or "")
            if not exe.lower().endswith("mcgame.exe") or p.status() == psutil.STATUS_ZOMBIE:
                raise TransportError("persistent_target_not_live_mcgame")
        except TransportError:
            raise
        except Exception as e:
            raise TransportError("persistent_target_unavailable:" + str(e)[:120])
        nonce = "n" + secrets.token_hex(6)
        full_cmd = dict(cmd, nonce=nonce)
        full_cmd.setdefault("id", "a" + uuid.uuid4().hex[:10])
        template_path = self.official_finish_template if cmd.get("op") == "questfinish" else self.template
        code = Path(template_path).read_text(encoding="utf-8").replace("__MOLI_CMD__", json.dumps(full_cmd, ensure_ascii=True, separators=(",", ":")))
        if len(code.encode("utf-8")) >= PAYLOAD_LIMIT:
            raise TransportError("payload_too_large:%d" % len(code.encode("utf-8")))
        if not all(ord(ch) < 128 for ch in code):
            raise TransportError("payload_not_ascii")
        if self._worker is None or self._worker.pid != pid:
            self._start_persistent(pid)
        try:
            v = self._worker.eval_code(code, nonce).get("v")
        except HostError:
            self._stop_persistent()
            raise
        if not isinstance(v, dict):
            raise TransportError("persistent_no_result_object")
        if v.get("s") == "pending" and not allow_pending and cmd.get("op") not in ("observe", "read"):
            deadline = time.monotonic() + max(0.0, float(poll_timeout))
            while v.get("s") == "pending" and time.monotonic() < deadline:
                time.sleep(0.12)
                try:
                    v = self._worker.eval_code(code, nonce).get("v")
                except RpcTimeout:
                    continue
                except HostError:
                    self._stop_persistent()
                    raise
                if not isinstance(v, dict):
                    raise TransportError("persistent_no_result_object")
            if v.get("s") == "pending":
                raise RpcTimeout("rpc_pending_timeout")
        self._worker_cmds += 1
        return v

    def _start_persistent(self, pid):
        """Start (or restart after a dead worker) the dedicated attached-client process."""
        interp = self.python
        worker = HERE / "frida_host_worker.py"
        if not Path(interp).is_file():
            raise TransportError("persistent_python_missing:" + str(interp))
        if not worker.is_file():
            raise TransportError("persistent_worker_file_missing")
        # This helper is a direct child of this host; it attaches to the existing game once.
        try:
            self._worker = _PersistentWorker(interp, str(worker), pid)
        except Exception as e:
            self._worker = None
            raise TransportError("persistent_start_failed:" + str(e)[:200])

    def _stop_persistent(self):
        w = self._worker
        self._worker = None
        if w is not None:
            try:
                w.close()
            except Exception:
                pass


class BountyRunner:
    def __init__(self, transport, runs_dir=DEFAULT_RUNS, sleep=time.sleep, attempts_path=None, rpc_timeout=10.0, catalog_path=None, clock=None,
                 submit_gap_min=2.0, submit_gap_max=3.0, rng=None):
        self.transport = transport
        self.rpc_timeout = rpc_timeout
        self.catalog_path = catalog_path
        self._clock = clock or time.monotonic
        self.runs_dir = Path(runs_dir)
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        self.sleep = sleep
        self.attempts = AttemptStore(Path(attempts_path) if attempts_path else self.runs_dir / "bounty_attempts.json", log_dir=self.runs_dir)
        self.npc_db_path = None
        # Random gap between successive finishQuest submissions, measured send-to-send
        # within this runner process (also used by deliver/run). No delay before the first
        # submission; read-only calls/movement never sleep here.
        if isinstance(submit_gap_min, bool) or not isinstance(submit_gap_min, (int, float)) or not math.isfinite(submit_gap_min) or submit_gap_min < 0:
            raise ValueError("invalid_submit_gap_min")
        if isinstance(submit_gap_max, bool) or not isinstance(submit_gap_max, (int, float)) or not math.isfinite(submit_gap_max) or submit_gap_max < 0:
            raise ValueError("invalid_submit_gap_max")
        if submit_gap_min > submit_gap_max:
            raise ValueError("submit_gap_min_exceeds_max")
        self.submit_gap_min = float(submit_gap_min)
        self.submit_gap_max = float(submit_gap_max)
        self._submit_rng = rng or random.Random()
        self._last_finish_submit_at = None

    def _pace_finish_submission(self):
        """Wait until a random 2–3s (configurable) send-to-send slot is reached.

        Returns a small diagnostic record included in the finish result. Only limits
        the next REAL official finish call; if prior processing already exceeded the
        sampled gap, no extra wait is added. Failure/timeout does not clear the last
        submission time, so a later permitted attempt is paced too.
        """
        if self._last_finish_submit_at is None or self.submit_gap_max <= 0:
            return {"enabled": self.submit_gap_max > 0, "firstFinishInRunner": self._last_finish_submit_at is None,
                    "targetGapMs": 0.0, "waitedMs": 0.0}
        target = self._submit_rng.uniform(self.submit_gap_min, self.submit_gap_max)
        elapsed = max(0.0, self._clock() - self._last_finish_submit_at)
        delay = max(0.0, target - elapsed)
        if delay > 0:
            self.sleep(delay)
        return {"enabled": True, "firstFinishInRunner": False,
                "targetGapMs": round(target * 1000.0, 1),
                "elapsedSincePreviousMs": round(elapsed * 1000.0, 1),
                "waitedMs": round(delay * 1000.0, 1),
                "gapMsAfterSend": round((elapsed + delay) * 1000.0, 1)}

    def observe(self):
        try:
            v = self.transport.invoke({"op": "observe"}, poll_timeout=0, allow_pending=True)
        except TypeError:
            v = self.transport.invoke({"op": "observe"}, poll_timeout=0)
        st = v if isinstance(v, dict) and "ready" in v else normalize_status(v, catalog_path=self.catalog_path)
        st["observedAt"] = now_iso()
        return st

    def rpc(self, method, allow_pending=False, **fields):
        cmd = {"op": "rpc", "method": method}
        cmd.update(fields)
        # pending 是宿主侧超时：立即抛给调用方，不在这里重发。
        try:
            return self.transport.invoke(cmd, poll_timeout=self.rpc_timeout, allow_pending=allow_pending)
        except TypeError:
            # 离线 FakeTransport 兼容旧 invoke 签名。
            return self.transport.invoke(cmd, poll_timeout=self.rpc_timeout)

    def read_initcb(self):
        v = _rpc_outcome(self.rpc("initCB"))
        return initcb_payload(v)

    def status(self, initcb=False):
        st = self.observe()
        out = {"ok": bool(st.get("ready")), "phase": "status", "status": st}
        if initcb:
            if not st.get("ready"):
                out["initcb"] = {"ok": False, "reason": "status_not_ready"}
            else:
                try:
                    ic = self.read_initcb()
                    out["initcb"] = ic
                    if ic.get("ok"):
                        chosen, reasons = choose_take(ic["items"], st, catalog_path=self.catalog_path)
                        out["takeCandidates"] = [chosen] if chosen else []
                        out["takeCandidateSkips"] = reasons
                except HostError as e:
                    out["initcb"] = {"ok": False, "reason": str(e)}
        return out

    def take(self, qid=None, wait=3.5, initcb=None):
        res = {"ok": False, "phase": "take", "outcome": "unknown"}
        before = self.observe()
        res["before"] = before
        if not before.get("ready"):
            res["outcome"] = "unknown_status"
            res["reason"] = before.get("reason")
            return res
        try:
            ic = initcb if initcb is not None else self.read_initcb()
        except HostError as e:
            res.update({"outcome": "initcb_error", "reason": str(e)})
            return res
        res["initcb"] = ic
        if not ic.get("ok"):
            res["outcome"] = "initcb_failed"
            res["reason"] = ic.get("reason")
            return res
        chosen, reasons = choose_take(ic.get("items", []), before, qid=qid, catalog_path=self.catalog_path)
        res["skips"] = reasons
        if not chosen:
            res["outcome"] = "no_candidate"
            return res
        key, target_qid = str(chosen["key"]), chosen.get("qid")
        res["chosen"] = chosen
        if self.attempts.has("take", key):
            res["outcome"] = "duplicate_suppressed"
            res["reason"] = "same_key_already_attempted_never_resend"
            res["prior"] = self.attempts.data["take"].get(key)
            return res
        action_id = "t_" + uuid.uuid4().hex[:10]
        self.attempts.claim("take", key, {"qid": target_qid, "action_id": action_id})
        try:
            v = self.rpc("takeCBQuest", key=key, id=action_id, allow_pending=True)
        except RpcTimeout as e:
            res.update({"outcome": "timeout", "reason": str(e), "key": key, "qid": target_qid, "action_id": action_id})
            return res
        except HostError as e:
            res.update({"outcome": "transport_error", "reason": str(e), "key": key, "qid": target_qid, "action_id": action_id})
            return res
        raw_rpc = v
        v = _rpc_outcome(v)
        res.update({"key": key, "qid": target_qid, "action_id": action_id, "rpc": v, "rpcRaw": raw_rpc})
        if v.get("s") == "pending":
            # 动作已在 V8 发出但 .then 未回：只按同 action id 轮询结果，绝不重发。
            deadline = self._clock() + max(0.0, wait)
            while v.get("s") == "pending" and self._clock() < deadline:
                self.sleep(0.2)
                try:
                    v = _rpc_outcome(self.rpc("takeCBQuest", key=key, id=action_id, allow_pending=True))
                except HostError as e:
                    res.update({"outcome": "timeout", "reason": str(e)})
                    return res
            res["rpc"] = v
            if v.get("s") == "pending":
                res.update({"outcome": "timeout", "reason": "rpc_pending_timeout"})
                return res
        if v.get("s") == "rejected":
            res.update({"outcome": "rpc_rejected", "reason": v.get("e")})
            return res
        if v.get("s") != "resolved":
            res.update({"outcome": "not_resolved", "reason": v.get("s")})
            return res
        p = v.get("p") or {}
        res["response"] = p
        if p.get("f") is not True:
            res.update({"outcome": "flag_false", "reason": p.get("info") or "server_false"})
            return res
        after = None
        deadline = self._clock() + max(0.0, wait)
        while True:
            after = self.observe()
            if after.get("ready") and find_bounty(after, target_qid) is not None:
                break
            if self._clock() >= deadline:
                break
            self.sleep(0.25)
        res["after"] = after
        if after.get("ready") and find_bounty(after, target_qid) is not None:
            res["outcome"] = "success"
            res["ok"] = True
            res["reason"] = "response_true_and_qid_present_in_book"
        else:
            res["outcome"] = "accepted_unconfirmed"
            res["reason"] = "response_true_but_qid_not_yet_in_book_no_resend"
        return res

    def finish(self, qid, wait=3.5, before=None, near_npc_id=None, max_distance=None, allow_retry=False, _retry_proof=None,
               manual_retry_timeout=False):
        """Deliver ONLY through official QuestNet.finish(entry,-1,finishNpc).

        Always takes a fresh observation; a caller cannot inject before/proof.
        Every attempt is persisted before invoking; ambiguous outcomes never retry.
        Success requires raw flag:true AND official onFinishQuest removing the qid
        locally, confirmed by a fresh observe.

        manual_retry_timeout is an explicit operator override for a prior timeout
        caused by this host losing the reply. It still requires fresh non-capture
        kind 1/2 state 104, alive/move gate, matching integer finishNpc, live runtime
        NPC in the same map within max_distance, and the one-retry total cap.
        Automatic retry after timeout remains disabled.
        """
        res = {"ok": False, "phase": "finish", "outcome": "unknown"}
        before = self.observe()
        res["before"] = before
        if not before.get("ready"):
            res.update({"outcome": "unknown_status", "reason": before.get("reason")})
            return res
        q = find_bounty(before, qid)
        if q is None:
            res.update({"outcome": "not_found", "reason": "qid_not_in_current_bounty_book", "qid": norm_id(qid)})
            return res
        res["questBefore"] = q
        if q.get("captureBlock") is True or q.get("capture") is True or any(k == 3 for k in (q.get("kinds") or [])):
            res.update({"outcome": "capture_manual_only", "reason": "capture_kind3_never_auto_finish",
                        "captureBlock": True, "decision": q.get("decision"), "state": q.get("state")})
            return res
        if not delivery_eligible(q):
            res.update({"outcome": "refused_unknown_or_unsupported_requirements",
                        "reason": "only_explicit_live_integer_kinds_1_or_2_deliverable",
                        "decision": q.get("decision"), "kindKnown": q.get("kindKnown"), "kinds": q.get("kinds")})
            return res
        gate = can_move(before)
        if gate:
            res.update({"outcome": "gate_blocked_wait_or_refuse", "reason": gate, "gate": gate})
            return res
        n = to_number(q.get("finishNpc"))
        if n is None or not math.isfinite(n) or n <= 0 or float(n) != int(n) or n > SAFE_INT_MAX:
            res.update({"outcome": "refused_bad_finishNpc", "reason": "finishNpc_missing_or_non_numeric"})
            return res
        n = int(n)
        qid_i = norm_id(q.get("qid"))
        if not isinstance(qid_i, int) or qid_i <= 0 or qid_i > SAFE_INT_MAX:
            res.update({"outcome": "refused_bad_qid"})
            return res
        prior_view = self.attempts.attempt_view("finish", qid_i) if self.attempts.has("finish", qid_i) else None
        proof = None
        manual_timeout_retry = False
        if prior_view is not None:
            res["priorAttempt"] = prior_view
            rc_prev = prior_view.get("reasonClass") or classify_finish_rejection(prior_view.get("reason"))
            manual_timeout_retry = bool(manual_retry_timeout)
            if manual_timeout_retry and prior_view.get("status") != "timeout":
                res.update({"outcome": "retry_refused", "reason": "manual_timeout_retry_only_for_recorded_timeout"})
                return res
            if not allow_retry or (rc_prev != "distance" and not manual_timeout_retry):
                res.update({"outcome": "duplicate_suppressed", "reason": "prior_attempt_blocks_automatic_retry",
                            "reasonClass": rc_prev})
                return res
            seen_ids = {h.get("action_id") for h in (prior_view.get("history") or []) if isinstance(h, dict) and h.get("action_id")}
            if prior_view.get("action_id"):
                seen_ids.add(prior_view.get("action_id"))
            if len(seen_ids) >= 2:
                res.update({"outcome": "retry_refused", "reason": "retry_budget_exhausted_max_two_actions_total",
                            "priorActionIds": sorted(str(x) for x in seen_ids)})
                return res
            if near_npc_id is None:
                near_npc_id = n
            if to_number(near_npc_id) != n:
                res.update({"outcome": "retry_refused", "reason": "near_npc_id_mismatch_finishNpc"})
                return res
            if max_distance is None:
                max_distance = 150.0
            if isinstance(max_distance, bool) or not isinstance(max_distance, (int, float)) or not math.isfinite(max_distance) or max_distance <= 0:
                res.update({"outcome": "retry_refused", "reason": "invalid_max_distance"})
                return res
            rt_npc = self.read_npc(n)
            if not rt_npc.get("ok"):
                res.update({"outcome": "retry_refused", "reason": "fresh_runtime_npc_missing", "detail": rt_npc.get("reason")})
                return res
            if rt_npc.get("mapId") != (before.get("scene") or {}).get("mapId"):
                res.update({"outcome": "retry_refused", "reason": "fresh_runtime_npc_map_mismatch"})
                return res
            proof = npc_proximity_proof(before, q, rt_npc, threshold=float(max_distance))
            if not proof.get("ok"):
                res.update({"outcome": "retry_refused", "reason": proof.get("reason") or "fresh_verified_proximity_required", "proof": proof})
                return res
            ok_retry, why_retry = finish_retry_decision(prior_view, q, n, proof)
            if manual_timeout_retry:
                # The ordinary proximity/non-capture104/same-NPC gate above still had to pass.
                ok_retry, why_retry = True, "manual_retry_of_recorded_host_timeout_with_fresh_proof"
            if not ok_retry:
                res.update({"outcome": "retry_refused", "reason": why_retry, "retryEligible": False})
                return res
            res["retryProof"] = proof
            if manual_timeout_retry:
                res["manualRetryTimeout"] = True
                res["manualRetryReason"] = "operator_explicit_retry_after_host_lost_reply_timeout"
            action_id = "f_" + uuid.uuid4().hex[:10]
            self.attempts.claim_retry("finish", qid_i, {"action_id": action_id, "n": n})
        else:
            action_id = "f_" + uuid.uuid4().hex[:10]
            self.attempts.claim("finish", qid_i, {"action_id": action_id, "n": n})
        pacing = self._pace_finish_submission()
        self._last_finish_submit_at = self._clock()
        res["pacing"] = pacing
        try:
            v = self.transport.invoke({"op": "questfinish", "qid": qid_i, "n": n, "id": action_id},
                                      poll_timeout=max(float(self.rpc_timeout), float(wait), 15.0), allow_pending=False)
        except RpcTimeout as e:
            res.update({"outcome": "timeout", "reason": str(e), "qid": qid_i, "n": n, "action_id": action_id})
            self.attempts.record_result("finish", qid_i, {"status": "timeout", "serverReceived": False, "flagConfirmed": False, "outcome": "timeout", "action_id": action_id})
            return res
        except HostError as e:
            res.update({"outcome": "transport_error", "reason": str(e), "qid": qid_i, "n": n, "action_id": action_id})
            self.attempts.record_result("finish", qid_i, {"status": "transport_error", "serverReceived": False, "flagConfirmed": False, "outcome": "transport_error", "action_id": action_id})
            return res
        res.update({"qid": qid_i, "n": n, "action_id": action_id, "officialRaw": v})
        if not isinstance(v, dict) or v.get("s") in (None, "pending"):
            res.update({"outcome": "timeout", "reason": "official_finish_pending_no_resend"})
            self.attempts.record_result("finish", qid_i, {"status": "timeout", "serverReceived": False, "flagConfirmed": False, "outcome": "timeout", "action_id": action_id})
            return res
        if v.get("s") == "rejected":
            reason = v.get("e") or "official_rejected"
            res.update({"outcome": "official_rejected", "reason": reason})
            self.attempts.record_result("finish", qid_i, {"status": "rejected", "serverReceived": False, "flagConfirmed": False, "outcome": "official_rejected", "reason": reason, "response": None, "action_id": action_id})
            return res
        if v.get("s") != "resolved":
            res.update({"outcome": "not_resolved", "reason": v.get("s")})
            self.attempts.record_result("finish", qid_i, {"status": "not_resolved", "serverReceived": False, "flagConfirmed": False, "outcome": "not_resolved", "action_id": action_id})
            return res
        ores = {"return": v.get("ret"), "questStillPresent": v.get("has"), "questLogHasQid": v.get("log"), "bookQn": v.get("qn")}
        res["officialResult"] = ores
        p = v.get("p")
        raw_err = v.get("re")
        if not isinstance(p, dict):
            if v.get("sentArgs") is None and v.get("ret") is False:
                res.update({"outcome": "official_local_refused_before_rpc", "reason": "awardsFit_or_value_guard_false_no_server_action"})
                self.attempts.record_result("finish", qid_i, {"status": "not_sent_local_refused", "serverReceived": False, "flagConfirmed": False, "outcome": res["outcome"], "action_id": action_id})
            else:
                res.update({"outcome": "transport_error", "reason": str(raw_err or "no_raw_finishQuest_response"), "officialResult": ores})
                self.attempts.record_result("finish", qid_i, {"status": "transport_error", "serverReceived": False, "flagConfirmed": False, "outcome": "transport_error_no_raw_reply", "reason": str(raw_err or "no_raw_response"), "action_id": action_id})
            return res
        res["response"] = p
        res["args"] = v.get("sentArgs") or [{"i": qid_i, "s": -1, "n": n}]
        if p.get("flag") is not True:
            info_s = p.get("info") or "server_false"
            rc_now = classify_finish_rejection(p.get("info"))
            res.update({"outcome": "flag_false", "reason": info_s, "reasonClass": rc_now})
            curxy = player_xy(before)
            self.attempts.record_result("finish", qid_i, {
                "status": "flag_false", "serverReceived": True, "flagConfirmed": True,
                "outcome": "flag_false", "response": copy.deepcopy(p), "reason": info_s, "reasonClass": rc_now,
                "rejectedContext": {"mapId": (before.get("scene") or {}).get("mapId"),
                                    "posX": curxy[0] if curxy else None, "posY": curxy[1] if curxy else None,
                                    "npcPos": (proof or {}).get("npcPos"), "n": n}, "action_id": action_id})
            return res
        if v.get("has") is not False or v.get("log") is not True:
            res.update({"outcome": "accepted_unconfirmed", "reason": "raw_flag_true_but_official_local_completion_not_confirmed_no_resend"})
            self.attempts.record_result("finish", qid_i, {"status": "accepted_unconfirmed", "serverReceived": True, "flagConfirmed": True, "outcome": "accepted_unconfirmed", "response": copy.deepcopy(p), "officialResult": ores, "action_id": action_id})
            return res
        after = None
        deadline = self._clock() + max(0.0, wait)
        while True:
            after = self.observe()
            if after.get("ready") and find_bounty(after, qid_i) is None:
                break
            if self._clock() >= deadline:
                break
            self.sleep(0.25)
        res["after"] = after
        if after.get("ready") and find_bounty(after, qid_i) is None:
            res.update({"ok": True, "outcome": "success", "reason": "official_finished_flag_true_qid_removed_and_logged"})
            self.attempts.record_result("finish", qid_i, {"status": "success", "serverReceived": True, "flagConfirmed": True, "outcome": "success", "response": copy.deepcopy(p), "officialResult": ores, "action_id": action_id})
        else:
            res.update({"outcome": "accepted_unconfirmed", "reason": "official_local_removed_but_fresh_book_not_ready_or_still_present_no_resend"})
            self.attempts.record_result("finish", qid_i, {"status": "accepted_unconfirmed", "serverReceived": True, "flagConfirmed": True, "outcome": "accepted_unconfirmed", "response": copy.deepcopy(p), "officialResult": ores, "action_id": action_id})
        return res

    def walk(self, x, y, close=False):
        res = {"ok": False, "phase": "walk", "outcome": "unknown"}
        st = self.observe()
        res["before"] = st
        why = can_move(st)
        if why:
            res.update({"outcome": "refused", "reason": why})
            return res
        map_id = st.get("scene", {}).get("mapId")
        if not isinstance(map_id, int):
            res.update({"outcome": "refused", "reason": "unknown_mapId"})
            return res
        try:
            v = self.transport.invoke({"op": "move", "x": x, "y": y, "close": bool(close), "expectMapId": map_id}, poll_timeout=0)
        except HostError as e:
            res.update({"outcome": "transport_error", "reason": str(e)})
            return res
        res["raw"] = v
        if v.get("s") == "sent":
            res.update({"ok": True, "outcome": "route_sent", "reason": "sent_not_arrival_and_not_encounter_guarantee",
                        "x": x, "y": y, "close": bool(close), "expectMapId": map_id})
        else:
            res.update({"outcome": v.get("s") or "error", "reason": v.get("r") or v.get("e")})
        res["after"] = self.observe()
        return res

    def npc(self, npc_id):
        res = {"ok": False, "phase": "npc", "outcome": "unknown"}
        st = self.observe()
        res["before"] = st
        why = can_move(st)
        if why:
            res.update({"outcome": "refused", "reason": why})
            return res
        try:
            v = self.transport.invoke({"op": "npc", "id": npc_id}, poll_timeout=0)
        except HostError as e:
            res.update({"outcome": "transport_error", "reason": str(e)})
            return res
        res["raw"] = v
        if v.get("s") == "called":
            res.update({"ok": True, "outcome": "clicker_called", "npcId": npc_id, "returned": v.get("ret"),
                        "note": "manual_clicker_only_not_turn_in_guarantee"})
        else:
            res.update({"outcome": v.get("s") or "error", "reason": v.get("r") or v.get("e")})
        res["after"] = self.observe()
        return res

    def read_npc(self, npc_id):
        """Read-only runtime NPC lookup; no movement, no clicker call."""
        try:
            v = self.transport.invoke({"op": "npc", "id": int(npc_id), "read": True}, poll_timeout=0)
        except (HostError, ValueError, TypeError) as e:
            return {"ok": False, "reason": "npc_read_transport_error:" + str(e)}
        if not isinstance(v, dict):
            return {"ok": False, "reason": "npc_read_malformed"}
        if v.get("s") != "npc":
            return {"ok": False, "reason": v.get("r") or v.get("s") or "npc_not_found", "raw": v}
        x, y = _finite_num(v.get("x")), _finite_num(v.get("y"))
        if x is None or y is None:
            return {"ok": False, "reason": "npc_coords_unknown", "raw": v}
        return {"ok": True, "id": norm_id(v.get("id")), "x": x, "y": y,
                "busy": v.get("busy") is True, "mapId": norm_id(v.get("m"))}

    def _proximity(self, status, q, threshold, runtime_npc=None):
        if runtime_npc is None:
            n = norm_id((q or {}).get("finishNpc"))
            if not isinstance(n, int):
                return {"ok": False, "reason": "finishNpc_invalid"}
            runtime_npc = self.read_npc(n)
        if not runtime_npc.get("ok"):
            return {"ok": False, "npcId": norm_id((q or {}).get("finishNpc")),
                    "reason": runtime_npc.get("reason") or "runtime_npc_missing"}
        proof = npc_proximity_proof(status, q, runtime_npc, threshold=threshold)
        proof["npcBusy"] = bool(runtime_npc.get("busy"))
        return proof

    def deliver(self, qid, max_wait=120.0, poll_interval=1.0, npc_distance=150.0,
                retry_rejected_distance=False, attempts=8, arrive_wait=1.2):
        """Bounded same-map approach + finish only after verified proximity.

        - Only non-capture state104; finishNpc defines NPC.
        - Runtime NPC coords are read from active.npcs.byId; movement uses official
          active.move.closeTo(x,y) (no clicker dialog/side effects).
        - No cross-map travel/payment/cancel or auto stop/start. Wait during battle/pause.
        - After reaching threshold, re-read latest status + NPC, then call finish once.
        - Only explicit server flag:false distance rejection may retry, once per new
          verified approach cycle; timeout/rejected/unknown/permanent never retry.
        """
        clock = self._clock
        t0 = clock()
        out = {"ok": False, "phase": "deliver", "outcome": "unknown", "qid": norm_id(qid), "ticks": []}
        if not (isinstance(max_wait, (int, float)) and math.isfinite(max_wait) and max_wait >= 0):
            out["outcome"] = "bad_max_wait"; return out
        if not (isinstance(npc_distance, (int, float)) and math.isfinite(npc_distance) and npc_distance > 0):
            out["outcome"] = "bad_npc_distance"; return out
        if not (isinstance(poll_interval, (int, float)) and math.isfinite(poll_interval) and poll_interval >= 0):
            out["outcome"] = "bad_poll_interval"; return out
        max_attempts = max(1, int(attempts)) if retry_rejected_distance else 1
        attempts_made = 0
        last_approach_ts = 0.0
        approach_count = 0
        need_new_approach_after_rejection = False
        pending_retry = False
        prior_view_for_deliver = self.attempts.attempt_view("finish", norm_id(qid)) if self.attempts.has("finish", norm_id(qid)) else None
        if prior_view_for_deliver is not None:
            # If history is already distance-rejected, a new verified approach is required
            # even when current position happens to be close; legacy/unknown blocks without retry mode.
            rc_prior_deliver = prior_view_for_deliver.get("reasonClass") or classify_finish_rejection(prior_view_for_deliver.get("reason"))
            if rc_prior_deliver == "distance" and retry_rejected_distance:
                need_new_approach_after_rejection = True
                pending_retry = True
            elif rc_prior_deliver == "distance" and not retry_rejected_distance:
                out.update({"ok": False, "outcome": "prior_distance_rejection_requires_explicit_retry",
                            "priorAttempt": prior_view_for_deliver})
                return out

        def deadline_left():
            return max_wait - (clock() - t0)

        def tick(note, st=None, **extra):
            e = {"at": now_iso(), "elapsed": round(clock() - t0, 2), "note": note}
            if isinstance(st, dict) and st.get("ready"):
                e["mapId"] = (st.get("scene") or {}).get("mapId")
                e["pos"] = player_xy(st)
                e["hp"] = (st.get("player") or {}).get("currentHp")
            e.update(extra)
            out["ticks"].append(e)

        while True:
            if deadline_left() <= 0:
                out.update({"outcome": "timeout_waiting_for_near_or_finish", "ok": False,
                            "attemptsMade": attempts_made})
                tick("max_wait_exhausted")
                return out
            st = self.observe()
            if not st.get("ready"):
                out.update({"outcome": "unknown_status_stop", "reason": st.get("reason"), "after": st,
                            "attemptsMade": attempts_made})
                tick("unknown_status_stop", st, reason=st.get("reason"))
                return out
            q = find_bounty(st, qid)
            if q is None:
                out.update({"outcome": "quest_not_found_stop", "after": st, "attemptsMade": attempts_made})
                tick("quest_not_found_stop", st)
                return out
            if q.get("captureBlock") is True or q.get("capture") is True:
                out.update({"outcome": "capture_manual_only", "reason": "capture_kind3_never_auto_finish",
                            "attemptsMade": attempts_made})
                tick("capture_manual_only", st)
                return out
            if q.get("state") != 104:
                out.update({"outcome": "refused_not_ready", "reason": "latest_state_not_104",
                            "state": q.get("state"), "outcomeReason": q.get("decision"), "after": st,
                            "attemptsMade": attempts_made})
                tick("not_state_104_stop", st, state=q.get("state"))
                return out
            sc = st.get("scene") or {}
            hp = to_number((st.get("player") or {}).get("currentHp"))
            if hp is None or hp <= 0:
                out.update({"outcome": "player_hp_unknown_or_dead", "attemptsMade": attempts_made, "after": st})
                tick("player_hp_unknown_or_dead", st)
                return out
            # Never finish or move while battle/paused; wait without touching auto.
            if sc.get("inBattle") is True or sc.get("fighting") is True or sc.get("paused") is True:
                tick("battle_or_paused_wait", st)
                self.sleep(max(0.0, poll_interval))
                continue
            if sc.get("taskSweep") is not False:
                out.update({"outcome": "task_sweep_or_unknown_stop", "attemptsMade": attempts_made, "after": st})
                tick("task_sweep_or_unknown_stop", st)
                return out
            # Determine static/live NPC and map.
            npc_id = norm_id(q.get("finishNpc"))
            static = _read_static_npc(npc_id, self.npc_db_path)
            rt_npc = read_npc_runtime(self.transport, npc_id) if isinstance(npc_id, int) else {"ok": False, "reason": "finishNpc_invalid"}
            current_map = sc.get("mapId")
            if not isinstance(current_map, int) or not isinstance(npc_id, int):
                out.update({"outcome": "npc_or_map_unknown_stop", "attemptsMade": attempts_made, "after": st})
                tick("npc_or_map_unknown_stop", st)
                return out
            if static is not None and current_map != static["mapId"]:
                out.update({"outcome": "cross_map_required_no_auto_transfer", "npcId": npc_id,
                            "currentMapId": current_map, "npcMapId": static["mapId"],
                            "npcPos": [rt_npc["x"], rt_npc["y"]] if rt_npc.get("ok") else None,
                            "attemptsMade": attempts_made})
                tick("cross_map_required_no_auto_transfer", st)
                return out
            if not rt_npc.get("ok"):
                out.update({"outcome": "runtime_npc_missing_or_unknown", "reason": rt_npc.get("reason"),
                            "npcId": npc_id, "currentMapId": current_map, "staticNpc": static,
                            "attemptsMade": attempts_made})
                tick("runtime_npc_missing_or_unknown", st, reason=rt_npc.get("reason"))
                return out
            if rt_npc.get("mapId") != current_map:
                out.update({"outcome": "npc_map_mismatch_stop", "npcId": npc_id, "currentMapId": current_map,
                            "npcRuntimeMapId": rt_npc.get("mapId"), "attemptsMade": attempts_made})
                tick("npc_map_mismatch_stop", st)
                return out
            proof = npc_proximity_proof(st, q, rt_npc, threshold=npc_distance)
            proof["npcBusy"] = bool(rt_npc.get("busy"))
            if proof.get("ok") and not need_new_approach_after_rejection:
                if proof.get("npcBusy"):
                    out.update({"outcome": "npc_busy_waiting", "attemptsMade": attempts_made})
                    tick("npc_busy_waiting", st, distance=proof.get("distance"))
                    if deadline_left() <= 0:
                        continue
                    self.sleep(max(0.0, poll_interval))
                    continue
                # Re-read fresh status and NPC immediately before sending finish.
                fresh = self.observe()
                fq = find_bounty(fresh, qid) if fresh.get("ready") else None
                frt = self.read_npc(npc_id)
                fproof = self._proximity(fresh, fq, npc_distance, frt) if fq is not None and frt.get("ok") else {"ok": False}
                if not fproof.get("ok"):
                    out["lastRefused"] = fproof
                    tick("fresh_proof_not_met_wait", fresh, reason=fproof.get("reason"))
                    self.sleep(max(0.0, poll_interval))
                    continue
                gate_now = can_move(fresh)
                if gate_now:
                    out.update({"outcome": "finish_gate_blocked_stop", "reason": gate_now, "attemptsMade": attempts_made})
                    tick("finish_gate_blocked_stop", fresh, reason=gate_now)
                    return out
                if isinstance(fproof.get("npcBusy"), bool) and fproof.get("npcBusy"):
                    tick("fresh_npc_busy_wait", fresh)
                    self.sleep(max(0.0, poll_interval))
                    continue
                attempts_made += 1
                # First attempt always has allow_retry=False; only a second attempt after
                # an explicit distance rejection + fresh approach may pass allow_retry=True.
                allow_retry = bool(pending_retry and retry_rejected_distance and attempts_made < max_attempts)
                fr = self.finish(qid, wait=min(3.5, max(0.0, deadline_left())), before=fresh,
                                 near_npc_id=npc_id if allow_retry else None,
                                 max_distance=npc_distance if allow_retry else None,
                                 allow_retry=allow_retry, _retry_proof=fproof)
                pending_retry = False
                out["last"] = fr
                out["attemptsMade"] = attempts_made
                tick("finish_attempt", fresh, outcome=fr.get("outcome"), reason=fr.get("reason"),
                     response=fr.get("response"), actionId=fr.get("action_id"), distance=fproof.get("distance"))
                if fr.get("ok"):
                    out.update({"ok": True, "outcome": "success", "finishOutcome": fr.get("outcome"),
                                "response": fr.get("response"), "actionId": fr.get("action_id"),
                                "distance": fproof.get("distance"), "after": fr.get("after")})
                    return out
                fo = fr.get("outcome")
                if fo == "flag_false" and fr.get("reasonClass") == "distance" and retry_rejected_distance and attempts_made < max_attempts:
                    out["outcome"] = "distance_rejected_retry_requires_new_approach"
                    tick("distance_rejected_need_approach", fresh, reasonClass="distance")
                    # Next attempt requires a new official closeTo after the rejection and fresh proof.
                    last_approach_ts = 0.0
                    need_new_approach_after_rejection = True
                    pending_retry = True
                    continue
                if fo == "flag_false" and fr.get("reasonClass") == "distance":
                    out.update({"ok": False, "outcome": "flag_false_distance_stop", "finishOutcome": fo,
                                "reason": fr.get("reason"), "response": fr.get("response"),
                                "attemptsMade": attempts_made})
                    return out
                out.update({"ok": False, "outcome": "finish_stopped:" + str(fo), "finishOutcome": fo,
                            "reason": fr.get("reason"), "response": fr.get("response"),
                            "attemptsMade": attempts_made})
                return out

            # Not near yet (or a fresh approach is required after distance rejection): request official closeTo.
            why_move = can_move(st)
            if why_move:
                out.update({"outcome": "move_gate_blocked_stop", "reason": why_move, "attemptsMade": attempts_made,
                            "distance": proof.get("distance")})
                tick("move_gate_blocked_stop", st, reason=why_move)
                return out
            # Avoid spamming move every poll if route already sent; allow bounded approach attempts.
            now = clock()
            if last_approach_ts and (now - last_approach_ts) < max(0.5, arrive_wait):
                tick("waiting_for_arrival", st, distance=proof.get("distance"))
                self.sleep(max(0.0, poll_interval))
                continue
            if approach_count >= max(1, int(attempts) * 2):
                out.update({"outcome": "approach_attempts_exhausted", "attemptsMade": attempts_made,
                            "distance": proof.get("distance"), "lastProof": proof})
                tick("approach_attempts_exhausted", st)
                return out
            approach_count += 1
            # move one time via official active.move.closeTo(x,y), gated in JS too.
            payload = {"op": "move", "x": float(rt_npc["x"]), "y": float(rt_npc["y"]), "close": True, "expectMapId": current_map}
            try:
                mv = self.transport.invoke(payload, poll_timeout=0)
            except (HostError, TypeError) as e:
                out.update({"outcome": "approach_transport_error_stop", "reason": str(e), "attemptsMade": attempts_made})
                tick("approach_transport_error_stop", st, reason=str(e))
                return out
            tick("approach_closeTo", st, npcId=npc_id, npcPos=[rt_npc["x"], rt_npc["y"]],
                 distance=proof.get("distance"), move=mv)
            if not isinstance(mv, dict) or mv.get("s") != "sent":
                out.update({"outcome": "approach_refused_or_error_stop", "reason": (mv or {}).get("r") or (mv or {}).get("s") or "move_bad_response",
                            "raw": mv, "attemptsMade": attempts_made})
                return out
            last_approach_ts = clock()
            need_new_approach_after_rejection = False
            if arrive_wait > 0:
                self.sleep(max(0.0, poll_interval))

    def run(self, max_ticks=20, interval=1.0, wait=3.5, hunt=False, route=None, hunt_interval=1.5):
        """保守有界状态机：可交付→finish；缺悬赏→take；103→等待 state104。

        不会自动取消/花钱/传送/重启，也不调用 auto.stop/start。--hunt 只在显式提供
        与当前地图相同的 route 且目标 creatureId 与进行中悬赏相关时走官方 routeTo。
        """
        report = {"ok": True, "phase": "run", "outcome": "max_ticks_reached", "ticks": [], "hunt": bool(hunt)}
        log = {"schema": SCHEMA, "phase": "run", "startedAt": now_iso(), "ticks": []}
        route_cfg = None
        if hunt:
            if not isinstance(route, dict):
                report.update({"ok": False, "outcome": "hunt_route_required"})
                return report
            wps = route.get("waypoints") if isinstance(route.get("waypoints"), list) else route.get("points")
            if not isinstance(wps, list) or not wps or not isinstance(route.get("mapId"), int):
                report.update({"ok": False, "outcome": "hunt_route_invalid"})
                return report
            route_cfg = route
        stop_reason = None
        for tick in range(int(max_ticks)):
            st = self.observe()
            entry = {"tick": tick, "at": now_iso(), "state": st.get("state"),
                     "mapId": (st.get("scene") or {}).get("mapId"),
                     "ready": st.get("summary", {}).get("readyQids") if st.get("ready") else []}
            report["ticks"].append(entry)
            log["ticks"].append(entry)
            if not st.get("ready"):
                stop_reason = "unknown_status:" + str(st.get("reason"))
                break
            if to_number((st.get("player") or {}).get("currentHp")) is None or to_number(st["player"].get("currentHp")) <= 0:
                stop_reason = "player_hp_unknown_or_dead"
                break
            ready = [q for q in st.get("quests", []) if q.get("decision") == "ready_to_finish" and not q.get("captureBlock")]
            if ready:
                fr = self.finish(ready[0]["qid"], wait=wait, before=st)
                entry["action"] = {"finish": fr.get("outcome"), "qid": ready[0]["qid"], "n": fr.get("n"),
                                   "response": fr.get("response"), "reason": fr.get("reason")}
                if fr.get("ok"):
                    continue
                stop_reason = "finish_stopped:" + str(fr.get("outcome"))
                report["last"] = fr
                break
            active103 = [q for q in st.get("quests", []) if q.get("state") == 103 and not q.get("captureBlock")]
            if active103:
                # 有进行中目标：等待 onUpdateQuestKill/服务端 state104；绝不 finish 103。
                if hunt and route_cfg is not None:
                    extra = self._hunt_tick(st, active103, route_cfg, interval=hunt_interval)
                    entry["action"] = extra
                    if extra.get("stop"):
                        stop_reason = extra.get("stop_reason") or "hunt_stopped"
                        break
                    if extra.get("moved"):
                        continue
                self.sleep(max(0.0, interval))
                continue
            # 没有 ready 也没有 103：可尝试接一个 initCB state102 候选。
            try:
                ic = self.read_initcb()
            except HostError as e:
                stop_reason = "initcb_error:" + str(e)
                break
            if not ic.get("ok"):
                stop_reason = "initcb_failed:" + str(ic.get("reason"))
                break
            chosen, _ = choose_take(ic.get("items", []), st, catalog_path=self.catalog_path)
            if chosen is None:
                entry["action"] = "no_ready_no_active_no_candidate_need_manual_or_transfer"
                stop_reason = "no_actionable_bounty"
                break
            tr = self.take(wait=wait, initcb=ic)  # 内部一次尝试并持久化去重
            entry["action"] = {"take": tr.get("outcome"), "qid": tr.get("chosen", {}).get("qid") if tr.get("chosen") else None,
                               "key": tr.get("key"), "response": tr.get("response"), "reason": tr.get("reason")}
            if tr.get("outcome") != "success":
                stop_reason = "take_stopped:" + str(tr.get("outcome"))
                report["last"] = tr
                break
            continue
        if stop_reason:
            report["outcome"] = stop_reason
            report["ok"] = False if stop_reason.startswith(("unknown_status", "player_hp", "finish_stopped", "take_stopped", "initcb_", "hunt_")) else True
        report["finishedAt"] = now_iso()
        log["outcome"] = report["outcome"]
        log["finishedAt"] = report["finishedAt"]
        atomic_write(self.runs_dir / "run_state.json", log)
        return report

    def _hunt_tick(self, st, active103, route_cfg, interval=1.5):
        out = {"action": "hunt_eval"}
        sc = st.get("scene") or {}
        if sc.get("mapId") != route_cfg.get("mapId"):
            out.update({"stop": True, "stop_reason": "hunt_map_changed_no_auto_transfer", "mapId": sc.get("mapId")})
            return out
        qids = {str(x) for x in (route_cfg.get("qids") or [])}
        cids = {str(x) for x in (route_cfg.get("creatureIds") or [])}
        correlated = False
        for q in active103:
            if qids and str(q.get("qid")) in qids:
                correlated = True
            for r in q.get("require", []):
                if r.get("kind") == 2 and r.get("local_done") is False:
                    if cids and str(r.get("targetCreatureId")) in cids:
                        correlated = True
        if not correlated:
            out.update({"skipped": "no_correlated_kill_objective_in_this_route"})
            return out
        # 战斗中只等待，不移动不发 stop；门控不过（除战斗外）则安全停。
        if sc.get("inBattle") is True or sc.get("fighting") is True or sc.get("paused") is True:
            out.update({"waited": "battle_or_paused"})
            return out
        why = can_move(st)
        if why:
            out.update({"stop": True, "stop_reason": "hunt_gate:" + why})
            return out
        pts = route_cfg.get("waypoints") if isinstance(route_cfg.get("waypoints"), list) else route_cfg.get("points")
        self._hunt_index = getattr(self, "_hunt_index", -1) + 1
        wp = pts[self._hunt_index % len(pts)]
        if not isinstance(wp, dict) or to_number(wp.get("x")) is None or to_number(wp.get("y")) is None:
            out.update({"stop": True, "stop_reason": "hunt_bad_waypoint"})
            return out
        x, y = wp.get("x"), wp.get("y")
        try:
            v = self.transport.invoke({"op": "move", "x": x, "y": y, "close": bool(wp.get("close", False)), "expectMapId": route_cfg.get("mapId")}, poll_timeout=0)
        except HostError as e:
            out.update({"stop": True, "stop_reason": "hunt_transport_error:" + str(e)})
            return out
        if v.get("s") != "sent":
            out.update({"stop": True, "stop_reason": "hunt_move_refused:" + str(v.get("r") or v.get("e")), "raw": v})
            return out
        self.sleep(max(0.0, interval))
        out.update({"moved": True, "x": x, "y": y, "close": bool(wp.get("close", False)), "arrival_guaranteed": False})
        return out


# ---------- CLI ----------

def build_parser():
    ap = argparse.ArgumentParser(description="moli 自动悬赏运行器（Frida+V8 只读/分步宿主）")
    ap.add_argument("--pid", type=int, default=0, help="运行中的 MCGame.exe PID；不自动启动/重启游戏")
    ap.add_argument("--runs-dir", default=str(DEFAULT_RUNS), help="结构化 JSON 日志目录")
    ap.add_argument("--rpc-timeout", type=float, default=10.0, help="等待 .then 回写结果的秒数")
    ap.add_argument("--legacy-inject", action="store_true", help="诊断用：每步重新attach的旧注入路径；默认单次持久附着")
    ap.add_argument("--submit-gap-min", type=float, default=2.0, help="连续交付提交之间的随机间隔下限（秒，默认2）")
    ap.add_argument("--submit-gap-max", type=float, default=3.0, help="连续交付提交之间的随机间隔上限（秒，默认3）")
    ap.add_argument("--catalog", default=None, help="可选 QuestCatalog.json 静态任务资料路径（只读，用于捕捉 kind3 过滤）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("status", help="只读状态；--initcb 额外只读 callBoard")
    p.add_argument("--initcb", action="store_true")
    p = sub.add_parser("take", help="接取一个 initCB state102 悬赏，一次尝试不补发")
    p.add_argument("--qid", type=int, default=None)
    p.add_argument("--wait", type=float, default=3.5, help="成功后等待任务簿出现 qid 的秒数")
    p = sub.add_parser("finish", help="仅交付最新 state104 悬赏；默认一次，仅明确distance拒绝且接近验证后允许受控重试")
    p.add_argument("--qid", type=int, required=True)
    p.add_argument("--wait", type=float, default=3.5, help="成功后等待任务簿移除 qid 的秒数")
    p.add_argument("--near-npc-id", type=int, default=None, help="受控重试前校验的NPC id（必须等于finishNpc）")
    p.add_argument("--max-distance", type=float, default=150.0, help="距离阈值（像素），默认150")
    p.add_argument("--allow-retry-distance", action="store_true", help="仅在历史明确distance拒绝且本次新鲜距离/状态104验证通过时允许一次新action id")
    p.add_argument("--allow-retry-timeout", action="store_true", help="人工确认对历史timeout失败做唯一一次重试；仍须实时门控、接近NPC、非捕捉104，且总计最多两次action id")
    p = sub.add_parser("deliver", help="同图官方closeTo接近NPC，确认距离后受控交付（不自动跨图）")
    p.add_argument("--qid", type=int, required=True)
    p.add_argument("--max-wait", type=float, default=120.0, help="总等待/移动/交付循环秒数上限")
    p.add_argument("--poll-interval", type=float, default=1.0)
    p.add_argument("--npc-distance", type=float, default=150.0, help="距NPC的最大允许距离（像素）")
    p.add_argument("--retry-distance", action="store_true", help="允许在明确distance拒绝且新一轮真实接近后重试")
    p.add_argument("--attempts", type=int, default=8, help="最大接近/交付尝试次数（有界）")
    p.add_argument("--arrive-wait", type=float, default=1.2, help="每次closeTo后等待到达的时间")
    p.add_argument("--npc-db", default=None, help="可选NPC坐标SQLite只读路径，默认mcgame-data/build/mcgame_data.sqlite")
    p = sub.add_parser("walk", help="显式一次 pathmove（routeTo/closeTo），非到达保证")
    p.add_argument("--x", type=float, required=True)
    p.add_argument("--y", type=float, required=True)
    p.add_argument("--close", action="store_true")
    p = sub.add_parser("npc", help="显式调用官方 clicker.click，非交付保证；--read-only 只读实时 npc 坐标")
    p.add_argument("--id", type=int, required=True)
    p.add_argument("--read-only", action="store_true")
    p = sub.add_parser("run", help="保守有界状态机（也接受别名 auto）")
    p.add_argument("--max-ticks", type=int, default=20)
    p.add_argument("--interval", type=float, default=1.0)
    p.add_argument("--wait", type=float, default=3.5)
    p.add_argument("--hunt", action="store_true", help="显式启用同图路线巡逻（需 --route JSON）")
    p.add_argument("--route", default=None)
    p.add_argument("--hunt-interval", type=float, default=1.5)
    return ap


def main(argv=None):
    a = build_parser().parse_args(argv)
    if not a.pid or a.pid <= 0:
        print(json.dumps({"ok": False, "phase": a.cmd, "reason": "pid_required_positive_no_auto_discovery"}, ensure_ascii=False))
        return 2
    runs = Path(a.runs_dir)
    if a.rpc_timeout is None or not math.isfinite(a.rpc_timeout) or a.rpc_timeout < 0:
        print(json.dumps({"ok": False, "phase": a.cmd, "reason": "invalid_rpc_timeout"}, ensure_ascii=False))
        return 2
    persistent_mode = not bool(getattr(a, "legacy_inject", False))
    transport = FridaTransport(a.pid, runs_dir=runs, result_timeout=a.rpc_timeout, rpc_timeout=a.rpc_timeout, persistent=persistent_mode)
    if a.submit_gap_min is None or not math.isfinite(a.submit_gap_min) or a.submit_gap_min < 0 or a.submit_gap_max is None or not math.isfinite(a.submit_gap_max) or a.submit_gap_max < a.submit_gap_min or a.submit_gap_max > 60:
        print(json.dumps({"ok": False, "phase": a.cmd, "reason": "invalid_submit_gap_range_must_be_0_to_60_and_min_le_max"}, ensure_ascii=False))
        return 2
    runner = BountyRunner(transport, runs_dir=runs, rpc_timeout=a.rpc_timeout, catalog_path=a.catalog,
                          submit_gap_min=a.submit_gap_min, submit_gap_max=a.submit_gap_max)
    runner.npc_db_path = a.npc_db if hasattr(a, "npc_db") else getattr(a, "npc_db", None)
    try:
        if a.cmd == "status":
            out = runner.status(initcb=a.initcb)
        elif a.cmd == "take":
            out = runner.take(qid=a.qid, wait=a.wait)
        elif a.cmd == "finish":
            near = getattr(a, "near_npc_id", None)
            threshold = getattr(a, "max_distance", 150.0)
            allow_retry = bool(getattr(a, "allow_retry_distance", False))
            manual_timeout = bool(getattr(a, "allow_retry_timeout", False))
            proof = None
            out = None
            if allow_retry or manual_timeout:
                # Controlled retries need a fresh proximity proof plus the one-retry budget.
                st0 = runner.observe()
                q0 = find_bounty(st0, a.qid) if st0.get("ready") else None
                prev0 = runner.attempts.attempt_view("finish", a.qid) if runner.attempts.has("finish", a.qid) else None
                rc0 = None
                manual_candidate = False
                if prev0 is not None and st0.get("ready") and q0 is not None and not q0.get("captureBlock"):
                    rc0 = prev0.get("reasonClass") or classify_finish_rejection(prev0.get("reason"))
                    manual_candidate = bool(manual_timeout and prev0.get("status") == "timeout")
                    if rc0 == "distance" or manual_candidate:
                        nid = near if near is not None else norm_id(q0.get("finishNpc"))
                        if nid is not None and int(nid) == to_number(q0.get("finishNpc")):
                            rt = runner.read_npc(int(nid))
                            proof = runner._proximity(st0, q0, threshold, rt)
                        else:
                            proof = {"ok": False, "reason": "near_npc_id_mismatch_finishNpc"}
                if proof is not None and proof.get("ok"):
                    out = runner.finish(a.qid, wait=a.wait, before=st0, near_npc_id=int(near) if near is not None else None,
                                        max_distance=threshold, allow_retry=True, _retry_proof=proof,
                                        manual_retry_timeout=manual_candidate)
                elif prev0 is not None and (rc0 == "distance" or manual_candidate):
                    out = {"ok": False, "phase": "finish", "outcome": "retry_refused",
                           "reason": (proof or {}).get("reason") or "fresh_proximity_proof_required",
                           "proof": proof, "priorAttempt": prev0}
                else:
                    out = runner.finish(a.qid, wait=a.wait, allow_retry=False, near_npc_id=near, max_distance=threshold)
            else:
                out = runner.finish(a.qid, wait=a.wait, allow_retry=False, near_npc_id=near, max_distance=threshold)
        elif a.cmd == "walk":
            out = runner.walk(a.x, a.y, close=a.close)
        elif a.cmd == "npc":
            out = runner.read_npc(a.id) if getattr(a, "read_only", False) else runner.npc(a.id)
        elif a.cmd == "deliver":
            out = runner.deliver(a.qid, max_wait=a.max_wait, poll_interval=a.poll_interval,
                                 npc_distance=a.npc_distance, retry_rejected_distance=bool(a.retry_distance),
                                 attempts=a.attempts, arrive_wait=a.arrive_wait)
        else:
            route = None
            if a.route:
                try:
                    route = json.loads(Path(a.route).read_text(encoding="utf-8"))
                except Exception as e:
                    out = {"ok": False, "phase": "run", "outcome": "route_read_error", "reason": str(e)}
                    path = append_log(runs, "run", out)
                    print(json.dumps(out, ensure_ascii=False, indent=2))
                    return 1
            out = runner.run(max_ticks=a.max_ticks, interval=a.interval, wait=a.wait, hunt=a.hunt, route=route, hunt_interval=a.hunt_interval)
        out["at"] = now_iso()
        path = append_log(runs, a.cmd, out)
        out["logFile"] = str(path)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0 if out.get("ok") else 1
    except HostError as e:
        out = {"ok": False, "phase": a.cmd, "outcome": "host_error", "reason": str(e), "at": now_iso()}
        path = append_log(runs, a.cmd, out)
        out["logFile"] = str(path)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 1


if __name__ == "__main__":
    sys.exit(main())
