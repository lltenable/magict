# -*- coding: utf-8 -*-
"""Offline bounty hunting planner for MCGame 0.17.2.

Pure standard-library module: reads normalized status dicts and the static sqlite
database read-only. It never imports frida, talks to the game, or sends requests.
The only transport interaction is read_auto_state(), which calls a caller-supplied
transport with the single read-only op "autostate".
"""
from __future__ import annotations

import json
import math
import sqlite3
from pathlib import Path

DEFAULT_DB_PATH = Path("D:/harness工作区/mcgame-data/build/mcgame_data.sqlite")
TEMPLATE_PATH = Path(__file__).resolve().parent / "js" / "moli_q0172_huntstate.js"
CAPTURE_KIND = 3
KILL_KIND = 2
LOOT_KIND = 1


def _finite(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return value if math.isfinite(value) else None
    if isinstance(value, str) and value.strip():
        try:
            number = float(value.strip())
        except ValueError:
            return None
        return number if math.isfinite(number) else None
    return None


def _as_int(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if math.isfinite(value) and value.is_integer() else None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        digits = text[1:] if text[0] in "+-" else text
        if digits.isdigit():
            return int(text)
    return None


def _clean_num(value):
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def _empty_plan(reason=None, ok=False):
    plan = {
        "ok": bool(ok),
        "reasons": [reason] if reason else [],
        "readyQids": [],
        "activeQids": [],
        "targets": [],
        "byMap": [],
        "unresolved": [],
        "captureQids": [],
        "allActiveDone": False,
    }
    return plan


def _open_ro(db_path):
    path = Path(DEFAULT_DB_PATH if db_path is None else db_path).expanduser().resolve()
    uri = path.as_uri() + "?mode=ro"
    return sqlite3.connect(uri, uri=True)


def _kind_text(kind):
    if isinstance(kind, str):
        return "str:%r" % kind
    return "%s:%r" % (type(kind).__name__, kind)


def _kill_remaining_from_rows(quest_kill, creature_id):
    if not isinstance(quest_kill, list):
        return None
    matched = False
    nums = []
    for row in quest_kill:
        if not isinstance(row, dict):
            continue
        if _as_int(row.get("creatureId")) != creature_id:
            continue
        matched = True
        number = _finite(row.get("num"))
        if number is None:
            return None
        nums.append(number)
    if not matched:
        return None
    return sum(n for n in nums if n > 0)


def _name_hint(req):
    creature = req.get("creature")
    if isinstance(creature, dict):
        name = creature.get("name")
        if isinstance(name, str) and name.strip():
            return name
    for key in ("name", "creatureName"):
        name = req.get(key)
        if isinstance(name, str) and name.strip():
            return name
    return None


def _creature_id_from_require(req):
    creature = req.get("creature") if isinstance(req.get("creature"), dict) else {}
    for candidate in (req.get("targetCreatureId"), req.get("itemId"), creature.get("id")):
        if candidate is None:
            continue
        cid = _as_int(candidate)
        if cid is not None and cid > 0:
            return cid
    return None


def _loot_creatures(conn, qid, item_id):
    cids = []
    for where, params in (
        ("qid = ?", (str(qid),)),
        ("itemId = ?", (str(item_id),)),
    ):
        rows = conn.execute(
            "SELECT DISTINCT cid FROM creature_loot WHERE " + where + " ORDER BY CAST(cid AS INTEGER), cid",
            params,
        ).fetchall()
        for (raw,) in rows:
            cid = _as_int(raw)
            if cid is not None and cid > 0 and cid not in cids:
                cids.append(cid)
        if cids:
            return cids
    return cids


def _creature_name(conn, creature_id):
    row = conn.execute("SELECT name FROM creature WHERE id = ?", (str(creature_id),)).fetchone()
    if row and isinstance(row[0], str) and row[0].strip():
        return row[0]
    return None


def _creature_maps(conn, creature_id, reasons):
    rows = conn.execute(
        "SELECT DISTINCT mc.mid AS mid, m.name AS map_name FROM map_creature mc "
        "LEFT JOIN map m ON m.id = mc.mid WHERE mc.cid = ?",
        (str(creature_id),),
    ).fetchall()
    by_id = {}
    for raw_mid, raw_name in rows:
        mid = _as_int(raw_mid)
        if mid is None or mid <= 0:
            continue
        if not isinstance(raw_name, str) or not raw_name.strip():
            reasons.append("missing_map_row:%d" % mid)
            continue
        by_id[mid] = raw_name
    return [{"mapId": mid, "mapName": by_id[mid]} for mid in sorted(by_id)]


def _unique(items):
    seen = set()
    out = []
    for item in items:
        key = type(item).__name__ + ":" + json.dumps(item, sort_keys=True, ensure_ascii=False, default=str)
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


def plan_hunt(status, db_path=None):
    """Build a deterministic hunt plan from normalized BountyRunner status.

    Never throws for malformed status or static data errors; returns ok=False with
    diagnostics instead. Same creature across tasks uses max(remaining), because the
    client counts one kill toward every active task that shares the creature.
    """
    if not isinstance(status, dict) or status.get("ready") is not True:
        reason = "status_not_ready"
        if isinstance(status, dict) and status.get("reason") is not None:
            reason = "status_not_ready:" + str(status.get("reason"))
        return _empty_plan(reason)
    quests = status.get("quests")
    if not isinstance(quests, list):
        return _empty_plan("malformed_quests")
    for index, quest in enumerate(quests):
        if not isinstance(quest, dict):
            return _empty_plan("malformed_quest:%d" % index)

    reasons = []
    ready_qids = []
    active_qids = []
    capture_qids = []
    unresolved = []
    contributions = []

    try:
        conn = _open_ro(db_path)
    except Exception as exc:
        return _empty_plan("db_error:" + str(exc)[:160])
    try:
        ordered = sorted(quests, key=lambda q: (_as_int(q.get("qid")) is None, _as_int(q.get("qid")) or 0, str(q.get("qid"))))
        for quest in ordered:
            qid = _as_int(quest.get("qid"))
            if qid is None or qid <= 0:
                unresolved.append({"qid": quest.get("qid"), "reason": "invalid_qid"})
                continue
            reqs = quest.get("require")
            if not isinstance(reqs, list) or not reqs:
                unresolved.append({"qid": qid, "reason": "empty_or_malformed_require"})
                continue

            capture_seen = False
            bad_kinds = []
            malformed_req = False
            for req in reqs:
                if not isinstance(req, dict):
                    malformed_req = True
                    continue
                kind = req.get("kind")
                if type(kind) is not int:
                    bad_kinds.append("kind=" + _kind_text(kind))
                elif kind == CAPTURE_KIND:
                    capture_seen = True
                elif kind not in (KILL_KIND, LOOT_KIND):
                    bad_kinds.append("kind=" + _kind_text(kind))

            if capture_seen:
                capture_qids.append(qid)
                continue
            if malformed_req or bad_kinds:
                reason = "malformed_require" if malformed_req else "unknown_" + bad_kinds[0]
                unresolved.append({"qid": qid, "reason": reason})
                continue
            if quest.get("captureBlock") is True or quest.get("capture") is True:
                unresolved.append({"qid": qid, "reason": "capture_flag_without_kind3"})
                continue

            state = _as_int(quest.get("state"))
            if state == 104:
                ready_qids.append(qid)
                continue
            if state != 103:
                continue

            task_contribs = []
            task_error = None
            for req in reqs:
                kind = req["kind"]
                if kind == KILL_KIND:
                    cid = _creature_id_from_require(req)
                    if cid is None:
                        task_error = "missing_creature_id"
                        break
                    remaining = _finite(req.get("remaining"))
                    if remaining is None:
                        remaining = _kill_remaining_from_rows(quest.get("questKill"), cid)
                    if remaining is None:
                        remaining = _finite(req.get("num"))
                    if remaining is None:
                        task_error = "missing_remaining:creature=%d" % cid
                        break
                    if req.get("local_done") is True and remaining > 0:
                        clean_remaining = _clean_num(remaining)
                        diag = {"qid": qid, "reason": "local_done_remaining_conflict", "remaining": clean_remaining}
                        unresolved.append(dict(diag))
                        reasons.append(dict(diag))
                    remaining = max(0, remaining)
                    task_contribs.append({
                        "creatureId": cid,
                        "kind": "kill",
                        "remaining": _clean_num(remaining),
                        "qid": qid,
                        "itemId": None,
                        "nameHint": _name_hint(req),
                    })
                else:
                    item_id = _as_int(req.get("itemId"))
                    if item_id is None or item_id <= 0:
                        task_error = "missing_item_id"
                        break
                    raw_num = _finite(req.get("num"))
                    cids = _loot_creatures(conn, qid, item_id)
                    if raw_num is not None and raw_num == 0:
                        diag = {"qid": qid, "reason": "loot_num_zero"}
                        unresolved.append(dict(diag))
                        reasons.append(dict(diag))
                        continue
                    if raw_num is None or raw_num < 0:
                        diag = {"qid": qid, "reason": "loot_num_invalid"}
                        unresolved.append(dict(diag))
                        reasons.append(dict(diag))
                        if not cids:
                            task_error = "loot_source_not_found:item=%d" % item_id
                            break
                        for cid in cids:
                            task_contribs.append({
                                "creatureId": cid,
                                "kind": "loot",
                                "remaining": None,
                                "qid": qid,
                                "itemId": item_id,
                                "nameHint": _name_hint(req),
                            })
                        continue
                    if not cids:
                        task_error = "loot_source_not_found:item=%d" % item_id
                        break
                    for cid in cids:
                        task_contribs.append({
                            "creatureId": cid,
                            "kind": "loot",
                            "remaining": _clean_num(raw_num),
                            "qid": qid,
                            "itemId": item_id,
                            "nameHint": _name_hint(req),
                        })
            if task_error is not None:
                unresolved.append({"qid": qid, "reason": task_error})
                continue
            if not task_contribs:
                continue
            active_qids.append(qid)
            contributions.extend(task_contribs)

        merged = {}
        for contrib in contributions:
            cid = contrib["creatureId"]
            acc = merged.setdefault(cid, {
                "kill": False,
                "loot": False,
                "remainings": [],
                "tasks": set(),
                "itemIds": set(),
                "hints": [],
            })
            if contrib["kind"] == "kill":
                acc["kill"] = True
            else:
                acc["loot"] = True
                acc["itemIds"].add(contrib["itemId"])
            acc["remainings"].append(contrib["remaining"])
            acc["tasks"].add(contrib["qid"])
            if contrib["nameHint"]:
                acc["hints"].append(contrib["nameHint"])

        targets = []
        for cid in sorted(merged):
            acc = merged[cid]
            name = _creature_name(conn, cid)
            if name is None:
                reasons.append("missing_creature_name:%d" % cid)
                name = acc["hints"][0] if acc["hints"] else "creature_%d" % cid
            maps = _creature_maps(conn, cid, reasons)
            if not maps:
                reasons.append("missing_map:%d" % cid)
            has_loot = acc["loot"]
            if acc["kill"] and has_loot:
                kind = "mixed"
            elif has_loot:
                kind = "loot"
            else:
                kind = "kill"
            known_remainings = [value for value in acc["remainings"] if value is not None]
            remaining_out = _clean_num(max(known_remainings)) if known_remainings else None
            targets.append({
                "creatureId": cid,
                "name": name,
                "remaining": remaining_out,
                "tasks": sorted(acc["tasks"]),
                "maps": maps,
                "kind": kind,
                "itemIds": sorted(acc["itemIds"]),
                "remainingKnown": not has_loot,
                "reliable": not has_loot,
            })

        buckets = {}
        for target in targets:
            remaining_value = _finite(target["remaining"])
            if remaining_value is None or remaining_value <= 0 or not target["maps"]:
                continue
            shared = len(target["maps"]) > 1
            for map_entry in target["maps"]:
                mid = map_entry["mapId"]
                bucket = buckets.setdefault(mid, {
                    "mapId": mid,
                    "mapName": map_entry["mapName"],
                    "creatures": [],
                    "qids": set(),
                })
                creature_entry = {
                    "creatureId": target["creatureId"],
                    "name": target["name"],
                    "remaining": target["remaining"],
                    "tasks": list(target["tasks"]),
                }
                if shared:
                    creature_entry["sharedAcrossMaps"] = True
                bucket["creatures"].append(creature_entry)
                bucket["qids"].update(target["tasks"])
        by_map = [
            {
                "mapId": mid,
                "mapName": buckets[mid]["mapName"],
                "creatures": sorted(buckets[mid]["creatures"], key=lambda c: c["creatureId"]),
                "qids": sorted(buckets[mid]["qids"]),
            }
            for mid in sorted(buckets)
        ]

        unresolved.sort(key=lambda u: (u.get("qid") is None, u.get("qid") if isinstance(u.get("qid"), int) else 0, str(u.get("reason"))))
        return {
            "ok": True,
            "reasons": _unique(reasons),
            "readyQids": sorted(set(ready_qids)),
            "activeQids": sorted(set(active_qids)),
            "targets": targets,
            "byMap": by_map,
            "unresolved": unresolved,
            "captureQids": sorted(set(capture_qids)),
            "allActiveDone": not active_qids,
        }
    except sqlite3.Error as exc:
        return _empty_plan("db_error:" + str(exc)[:160])
    finally:
        conn.close()


def npc_delivery_info(npc_id, db_path=None):
    """Read-only static delivery NPC lookup; returns None on missing row/db error."""
    wanted = _as_int(npc_id)
    if wanted is None or wanted <= 0:
        return None
    conn = None
    try:
        conn = _open_ro(db_path)
        row = conn.execute(
            "SELECT name, posMapId, posX, posY FROM npc WHERE id = ?",
            (str(wanted),),
        ).fetchone()
        if not row:
            return None
        name, raw_map, raw_x, raw_y = row
        map_id = _as_int(raw_map)
        x = _finite(raw_x)
        y = _finite(raw_y)
        if map_id is None or map_id <= 0 or x is None or y is None:
            return None
        return {
            "npcId": wanted,
            "name": name if isinstance(name, str) else "",
            "mapId": map_id,
            "x": _clean_num(x),
            "y": _clean_num(y),
        }
    except Exception:
        return None
    finally:
        if conn is not None:
            conn.close()


def read_auto_state(transport, template_path=None):
    """Invoke the read-only autostate template via the provided transport only.

    Prefers transport._invoke_with_template(...); falls back to transport.invoke(...).
    Returns the template's v dict as-is, or {"s":"error","e":...} on any failure.
    On s=="ok", unknown fields stay None (null in JS); they are never coerced to
    False or 0, and false values stay False.

    The caller MUST require v.get("autoKnown") is True AND v.get("auto") is True
    to treat the built-in auto battle as ON. None and False both mean off/unknown
    and are treated as not on; this module never calls startAuto/stopAuto or any
    other start/stop/attack/combat helper. Never calls start/stop/attack APIs and
    never opens a game connection itself.
    """
    path = str(TEMPLATE_PATH if template_path is None else template_path)
    try:
        invoke_template = getattr(transport, "_invoke_with_template", None)
        if callable(invoke_template):
            raw = invoke_template(path, {"op": "autostate"}, poll_timeout=0)
        else:
            invoke = getattr(transport, "invoke", None)
            if not callable(invoke):
                return {"s": "error", "e": "no_transport_invoke"}
            raw = invoke({"op": "autostate"}, poll_timeout=0)
    except Exception as exc:
        return {"s": "error", "e": str(exc)[:200]}
    if not isinstance(raw, dict):
        return {"s": "error", "e": "non_dict_result"}
    return raw


def map_demand(plan):
    """Per-map kill/loot demand derived from plan_hunt(byMap).

    Returns entries sorted by (totalRemaining desc, mapId asc):
      {mapId, mapName, totalRemaining, creatures:[{creatureId,name,remaining,tasks,sharedAcrossMaps}],
       qids, sharedRemainingExcluded}

    Semantics:
      * plan_hunt already merged each creatureId across tasks with max(remaining), so a
        creature shared by several tasks is counted ONCE in its map.
      * A creature whose static maps span several maps (sharedAcrossMaps) is listed in
        each of those maps by plan_hunt with the same remaining. Its remaining is a
        single pool of kills to be done once, not once per map. To rank maps by real
        work still owed we count it only on its first (lowest) mapId, and report the
        excluded amount per map as sharedRemainingExcluded. The raw per-map sum stays
        available as rawTotalRemaining.
    """
    if not isinstance(plan, dict):
        return []
    by_map = plan.get("byMap")
    if not isinstance(by_map, list):
        return []
    rows = []
    for entry in by_map:
        if not isinstance(entry, dict):
            continue
        mid = entry.get("mapId")
        if not _valid_map_id(mid):
            continue
        creatures = []
        raw_total = 0.0
        for c in entry.get("creatures") or []:
            if not isinstance(c, dict):
                continue
            rem = _finite(c.get("remaining"))
            if rem is None or rem <= 0:
                continue
            rem_out = _clean_num(rem)
            row = {
                "creatureId": c.get("creatureId"),
                "name": c.get("name"),
                "remaining": rem_out,
                "tasks": list(c.get("tasks") or []),
            }
            if c.get("sharedAcrossMaps") is True:
                row["sharedAcrossMaps"] = True
            creatures.append(row)
            raw_total += rem
        creatures.sort(key=lambda c: (_as_int(c.get("creatureId")) or 0, str(c.get("name"))))
        rows.append({
            "mapId": mid,
            "mapName": entry.get("mapName"),
            "creatures": creatures,
            "qids": list(entry.get("qids") or []),
            "rawTotalRemaining": _clean_num(raw_total),
        })
    # Attribute each shared-across-maps creature pool to its first mapId only.
    claimed_shared = {}
    for row in sorted(rows, key=lambda r: r["mapId"]):
        for c in row["creatures"]:
            if c.get("sharedAcrossMaps") is True:
                cid = _as_int(c.get("creatureId"))
                if cid is not None and cid not in claimed_shared:
                    claimed_shared[cid] = row["mapId"]
    out = []
    for row in rows:
        total = 0.0
        excluded = 0.0
        counted = []
        for c in row["creatures"]:
            rem = _finite(c.get("remaining")) or 0
            cid = _as_int(c.get("creatureId"))
            if c.get("sharedAcrossMaps") is True and cid is not None and claimed_shared.get(cid) != row["mapId"]:
                excluded += rem
                continue
            total += rem
            counted.append(c)
        row["creatures"] = counted
        row["totalRemaining"] = _clean_num(total)
        row["sharedRemainingExcluded"] = _clean_num(excluded)
        out.append(row)
    out.sort(key=lambda r: (-r["totalRemaining"], r["mapId"]))
    for i, row in enumerate(out):
        row["rank"] = i + 1
    return out


def order_hunt_maps(plan, cur_map=None):
    """Dynamic teleport/hunt order: map total demand descending, ties by mapId ascending.

    cur_map is recorded as rank context only; callers that want to stay on the current
    map first use pick_next_map(plan, cur_map). Pure function, never raises.
    """
    demand = map_demand(plan)
    ordered = []
    for row in demand:
        item = {"mapId": row["mapId"], "mapName": row["mapName"], "totalRemaining": row["totalRemaining"],
                "rawTotalRemaining": row["rawTotalRemaining"], "qids": list(row["qids"]),
                "creatures": [dict(c) for c in row["creatures"]], "rank": row["rank"]}
        if row["sharedRemainingExcluded"]:
            item["sharedRemainingExcluded"] = row["sharedRemainingExcluded"]
        if cur_map is not None and row["mapId"] == cur_map:
            item["isCurrent"] = True
        ordered.append(item)
    return ordered


def pick_next_map(plan, cur_map):
    """Return the next hunt map id, or None to stay on the current map.

    Order is dynamic: byMap demand sum descending, ties broken by ascending mapId
    (see map_demand/order_hunt_maps). If the current map still has remaining>0
    targets it is in byMap, so keep fighting there (None); otherwise go to the
    highest-demand map. Pure function; accepts a plan dict or an ordered list.
    """
    if isinstance(plan, dict):
        demand = map_demand(plan)
    elif isinstance(plan, list):
        demand = [r for r in plan if isinstance(r, dict) and _valid_map_id(r.get("mapId"))]
    else:
        return None
    if not demand:
        return None
    ids = [r["mapId"] for r in demand]
    if cur_map in ids:
        return None
    return ids[0]


def _valid_map_id(mid):
    return isinstance(mid, int) and not isinstance(mid, bool) and mid > 0


def hunt_summary_for_log(plan):
    """Compact JSON-friendly summary for host logs (no side effects)."""
    if not isinstance(plan, dict):
        return {"ok": False, "reasons": ["invalid_plan"]}
    demand = map_demand(plan)
    return {
        "ok": plan.get("ok") is True,
        "readyQids": list(plan.get("readyQids") or []),
        "activeQids": list(plan.get("activeQids") or []),
        "captureQids": list(plan.get("captureQids") or []),
        "allActiveDone": plan.get("allActiveDone") is True,
        "mapTotals": [
            {"mapId": r["mapId"], "mapName": r["mapName"], "totalRemaining": r["totalRemaining"],
             "rawTotalRemaining": r["rawTotalRemaining"], "rank": r["rank"]}
            for r in demand
        ],
        "byMap": [
            {
                "mapId": entry.get("mapId"),
                "mapName": entry.get("mapName"),
                "qids": list(entry.get("qids") or []),
                "creatures": [
                    {"creatureId": c.get("creatureId"), "remaining": c.get("remaining")}
                    for c in entry.get("creatures") or []
                ],
            }
            for entry in plan.get("byMap") or []
        ],
        "reasons": list(plan.get("reasons") or []),
        "unresolved": list(plan.get("unresolved") or []),
    }
