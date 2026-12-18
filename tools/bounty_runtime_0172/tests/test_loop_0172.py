# -*- coding: utf-8 -*-
"""Offline tests for the 0.17.2 bounty loop orchestrator.

All tests use tempfile directories; no real runs directory is touched, no Frida,
no game connection. A scripted fake transport answers the official templates'
compact reply shapes; real BountyRunner/AttemptStore code runs against it.
"""
import copy
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parents[1]
KIT = TESTS.parent if (TESTS.parent / "bounty_host.py").is_file() else ROOT / "mcgame-kit"
if str(KIT) not in sys.path:
    sys.path.insert(0, str(KIT))

import bounty_host as bh  # noqa: E402
import bounty_hunt_0172 as hunt  # noqa: E402
import bounty_loop_0172 as loop  # noqa: E402


# ---------------------------- fixtures ----------------------------

def kill_req(cid, num, remaining=None):
    req = {"kind": 2, "type": 12, "itemId": cid, "num": num,
           "creature": {"id": cid, "name": "c%d" % cid}, "targetCreatureId": cid}
    if remaining is not None:
        req["remaining"] = remaining
    return req


def loot_req(item_id, num):
    return {"kind": 1, "type": 29, "itemId": item_id, "num": num, "local_done": None, "remaining": None}


def mk_quest(qid, state, kinds, reqs=None, finishNpc=446, name=None, questKill=None, **extra):
    if kinds is None:
        kinds_list, kinds_ok = [], False
    elif isinstance(kinds, list):
        kinds_ok = bool(kinds) and all(type(k) is int for k in kinds)
        kinds_list = sorted(set(kinds)) if kinds_ok else []
    else:
        kinds_ok, kinds_list = False, []
    capture = bool(kinds_ok and any(k == 3 for k in kinds_list))
    q = {
        "qid": qid, "state": state, "name": name or ("q%d" % qid), "finishNpc": finishNpc,
        "require": list(reqs or []), "questKill": list(questKill or []),
        "kindKnown": kinds_ok, "kinds": kinds_list,
        "captureBlock": capture, "capture": capture,
        "eligible_for_take": bool(kinds_ok and all(k in (1, 2) for k in kinds_list)),
        "eligible_for_finish": bool(kinds_ok and all(k in (1, 2) for k in kinds_list)),
    }
    q.update(extra)
    return q


def status_of(*quests):
    return {"ready": True, "quests": list(quests)}


class FakeTime:
    def __init__(self):
        self.t = 0.0
        self.sleeps = []

    def clock(self):
        return self.t

    def sleep(self, dt):
        self.t += float(dt)
        self.sleeps.append(float(dt))


class FakeAttempts:
    def __init__(self, data=None):
        self.data = data or {"take": {}, "finish": {}}

    def has(self, kind, key):
        return str(key) in self.data.get(kind, {})


DEFAULT_NPCS = {
    9: {277: {"x": 3181, "y": 555}},
    10: {295: {"x": 903, "y": 837}},
    31: {446: {"x": 3535, "y": 1801}},
}


class World:
    def __init__(self, map_id=31, pos=(3000, 1800), quests=None):
        self.map_id = map_id
        self.pos = list(pos)
        self.hp = "79352"
        self.in_battle = False
        self.fighting = False
        self.paused = False
        self.task_sweep = False
        self.quests = list(quests or [])
        self.auto = {"s": "ok", "auto": False, "autoKnown": True, "autoShown": False, "autoPlayed": 0}
        self.npcs = copy.deepcopy(DEFAULT_NPCS)
        self.not_ready = None
        self.n_obs = 0
        self.observe_hook = None
        self.attempts = None
        self.calls = []
        self.claim_at_send = []
        self.board_handler = self._default_board
        self.take_handler = self._default_take
        self.transport_handler = self._default_transport
        self.board_reads = 0
        self.autostart_handler = None
        self.autostart_calls = 0
        # blue-flag refresh (op=cbflag): default = no flags in bag (template refuses no_flag)
        self.flag_count = 0
        self.flag_item = 1332
        self.flag_handler = None
        self.flag_count_handler = None
        self.flag_calls = []
        self.flag_checks = []
        self.flag_claim_at_send = []

    def _default_cbflag(self, w, cmd):
        w.flag_calls.append(dict(cmd))
        before = w.flag_count
        if before < 1:
            return {"s": "refused", "r": "no_flag", "flagCount": before, "itemId": w.flag_item, "k": cmd.get("k")}
        # consume exactly one flag; return fresh candidates through board_handler with refresh phase
        after = before - 1
        w.flag_count = after
        w.board_reads += 1
        reply = w.board_handler(w, {"op": "cbrefresh", "k": cmd.get("k"), "id": cmd.get("id")})
        out = dict(reply)
        out.update({"itemId": w.flag_item, "k": cmd.get("k"), "flagBefore": before, "flagAfter": after, "consumed": 1})
        return out

    def _default_autostart(self, w, cmd):
        # Mirrors official g.auto.startAuto(): no args, sets shown=true, auto=true, played=0; returns undefined.
        a = w.auto if isinstance(w.auto, dict) else {}
        if a.get("s") == "ok" and a.get("autoKnown") is True and a.get("auto") is False:
            a["auto"] = True
            if "autoShown" in a or True:
                a["autoShown"] = True
                a["autoPlayed"] = 0
            return {"s": "called", "before": False, "after": True, "auto": True, "autoKnown": True,
                    "autoShown": True, "autoPlayed": 0, "inBattle": w.in_battle, "mapId": w.map_id}
        if a.get("s") == "ok" and a.get("autoKnown") is True and a.get("auto") is True:
            return {"s": "already_on", "auto": True, "autoKnown": True}
        return {"s": "unknown", "r": "auto_state_unknown"}

    def _default_board(self, w, cmd):
        return {"s": "resolved", "f": False, "info": "no_candidates", "items": [], "n": 0, "t": 1}

    def _default_take(self, w, cmd):
        return {"s": "resolved", "f": False, "i": None, "info": "not_configured", "ret": False}

    def _default_transport(self, w, cmd):
        w.map_id = int(cmd.get("toMap"))
        return {"s": "sent", "method": "useTransport", "mapId": w.map_id, "by": False, "freePass": True}

    def status(self):
        return {
            "ready": True, "state": "ready",
            "player": {"id": "33540", "name": "trrrgts", "currentHp": self.hp,
                       "posMapId": self.map_id, "posX": self.pos[0], "posY": self.pos[1]},
            "scene": {"mapId": self.map_id, "inBattle": self.in_battle, "fighting": self.fighting,
                      "walkable": True, "paused": self.paused, "taskSweep": self.task_sweep},
            "quests": copy.deepcopy(self.quests), "summary": {},
        }


class FakeTransport:
    def __init__(self, world):
        self.world = world
        self.calls = []

    def invoke(self, cmd, poll_timeout=0, allow_pending=False):
        w = self.world
        self.calls.append(dict(cmd))
        w.calls.append(dict(cmd))
        op = cmd.get("op")
        if op == "observe":
            w.n_obs += 1
            if w.observe_hook:
                w.observe_hook(w)
            if w.not_ready:
                return {"ready": False, "state": "unknown", "reason": w.not_ready, "quests": []}
            return w.status()
        if op == "autostate":
            return dict(w.auto)
        if op == "autostart":
            w.autostart_calls += 1
            if w.autostart_handler is not None:
                return w.autostart_handler(w, cmd)
            return w._default_autostart(w, cmd)
        if op == "cbinit":
            w.board_reads += 1
            return w.board_handler(w, cmd)
        if op == "cbflagcount":
            # read-only itemNum(29, flag) pre-check: never consumes, never recorded in flag_calls
            w.flag_checks.append(dict(cmd))
            if w.flag_count_handler is not None:
                return w.flag_count_handler(w, cmd)
            if w.flag_count is None:
                return {"s": "ok", "known": False, "flagCount": None, "itemId": w.flag_item,
                        "k": cmd.get("k"), "r": "count_unknown"}
            return {"s": "ok", "known": True, "flagCount": w.flag_count, "itemId": w.flag_item, "k": cmd.get("k")}
        if op == "cbflag":
            aid = str(cmd.get("id"))
            w.flag_claim_at_send.append(bool(w.attempts is not None and w.attempts.has("flag", aid)))
            if w.flag_handler is not None:
                return w.flag_handler(w, cmd)
            return w._default_cbflag(w, cmd)
        if op == "cbtake":
            key = str(cmd.get("key"))
            w.claim_at_send.append(bool(w.attempts is not None and w.attempts.has("take", key)))
            return w.take_handler(w, cmd)
        if op == "transport":
            return w.transport_handler(w, cmd)
        if op == "npc":
            nid = cmd.get("id")
            ent = (w.npcs.get(w.map_id) or {}).get(nid)
            if ent is None:
                return {"s": "unknown", "r": "npc_not_found"}
            return {"s": "npc", "id": nid, "x": ent["x"], "y": ent["y"], "busy": False, "m": w.map_id}
        if op == "move":
            w.pos = [cmd.get("x"), cmd.get("y")]
            return {"s": "sent", "op": "move"}
        if op == "questfinish":
            qid = cmd.get("qid")
            w.quests = [q for q in w.quests if q.get("qid") != qid]
            return {"s": "resolved", "ret": True, "has": False, "log": True, "qn": -1,
                    "p": {"flag": True, "qid": qid, "qn": -1, "c": "2"},
                    "sentArgs": [{"i": qid, "s": -1, "n": cmd.get("n")}]}
        raise AssertionError("unexpected op: %r" % (cmd,))

    def ops(self):
        return [c.get("op") for c in self.calls]


# ---------------------------- pure function tests ----------------------------

class SelectTakeCandidateTests(unittest.TestCase):
    def cand(self, key, qid, state=102, kinds=(2,), **extra):
        it = {"key": key, "qid": qid, "state": state, "kinds": list(kinds) if kinds is not None else None,
              "kindsUnknown": False, "name": "n%d" % qid}
        it.update(extra)
        return it

    def reply(self, items, f=True):
        return {"ok": bool(f), "f": f, "items": list(items)}

    def test_picks_first_safe_kill_and_skips_capture_mixed_unknown(self):
        items = [
            self.cand("8", 1443, kinds=(3, 3, 3, 3)),
            self.cand("9", 1444, kinds=(2, 3)),
            self.cand("10", 1445, kinds=("2",)),
            self.cand("11", 1446, kinds=(5,)),
            self.cand("12", 1447, kinds=()),
            self.cand("13", 1448, kinds=(2,), kindsUnknown=True),
            self.cand("14", 1449, state=103, kinds=(2,)),
            self.cand("5", 1441, kinds=(2, 2)),
            self.cand("1", 1439, kinds=(2,)),
        ]
        chosen, skipped = loop.select_take_candidate(self.reply(items), status_of(), {"take": {}, "finish": {}})
        self.assertEqual(chosen["key"], "5")
        self.assertEqual(chosen["qid"], 1441)
        by_key = {s.get("key"): s.get("skip") for s in skipped if s.get("key")}
        self.assertEqual(by_key.get("8"), "kind_not_allowed")
        self.assertEqual(by_key.get("9"), "kind_not_allowed")
        self.assertEqual(by_key.get("10"), "kinds_not_int")
        self.assertEqual(by_key.get("11"), "kind_not_allowed")
        self.assertEqual(by_key.get("12"), "kinds_empty")
        self.assertEqual(by_key.get("13"), "kinds_unknown")
        self.assertEqual(by_key.get("14"), "not_state_102")
        self.assertNotIn("1", by_key)

    def test_1443_pure_capture_never_selected(self):
        items = [self.cand("8", 1443, kinds=(3, 3, 3, 3))]
        chosen, skipped = loop.select_take_candidate(self.reply(items), status_of(), {"take": {}, "finish": {}})
        self.assertIsNone(chosen)
        self.assertEqual(skipped[0]["skip"], "kind_not_allowed")

    def test_mixed_unknown_empty_and_string_kinds_never_selected(self):
        items = [
            self.cand("1", 1501, kinds=(2, 3)),
            self.cand("2", 1502, kinds=()),
            self.cand("3", 1503, kinds=("2",)),
            self.cand("4", 1504, kinds=(2, None)),
            self.cand("5", 1505, kinds=(True,)),
            self.cand("6", 1506, kinds=(2, 9)),
            self.cand("7", 1507, state=104, kinds=(2,)),
            self.cand("8", 1508, state=102, kinds=(3,)),
            self.cand("9", 1509, kinds=(1, 2)),
        ]
        chosen, skipped = loop.select_take_candidate(self.reply(items), status_of(), {"take": {}, "finish": {}})
        self.assertEqual(chosen["key"], "9")
        self.assertEqual(len(skipped), 8)

    def test_already_held_qid_skipped(self):
        items = [self.cand("1", 1439, kinds=(2,)), self.cand("3", 1426, kinds=(2,))]
        chosen, skipped = loop.select_take_candidate(self.reply(items), status_of(mk_quest(1439, 103, [2])), {})
        self.assertEqual(chosen["key"], "3")
        self.assertIn({"key": "1", "qid": 1439, "skip": "already_held"}, skipped)

    def test_prior_take_key_skipped(self):
        attempts = {"take": {"1": {"qid": 1439, "action_id": "t_abc", "at": "x"}}, "finish": {}}
        items = [self.cand("1", 1439, kinds=(2,)), self.cand("2", 1425, kinds=(2,))]
        chosen, skipped = loop.select_take_candidate(self.reply(items), status_of(), attempts)
        self.assertEqual(chosen["key"], "2")
        self.assertIn({"key": "1", "qid": 1439, "skip": "prior_take_attempt"}, skipped)

    def test_prior_qid_from_history_skipped_even_master_style(self):
        attempts = {"take": {"6": {"qid": 1421, "action_id": "t_14eab198e6"}}, "finish": {}}
        items = [self.cand("7", 1421, kinds=(2,)), self.cand("8", 1443, kinds=(3, 3, 3, 3))]
        chosen, skipped = loop.select_take_candidate(self.reply(items), status_of(), attempts)
        self.assertIsNone(chosen)
        self.assertIn({"key": "7", "qid": 1421, "skip": "prior_qid_attempt"}, skipped)

    def test_empty_or_false_reply_returns_none(self):
        for reply in ({}, {"ok": False, "f": False, "items": []}, {"ok": True, "f": True, "items": []}, None):
            chosen, skipped = loop.select_take_candidate(reply, status_of(), {})
            self.assertIsNone(chosen, reply)

    def test_attempts_object_with_has_supported(self):
        attempts = FakeAttempts({"take": {"1": {"qid": 1439}}, "finish": {}})
        items = [self.cand("1", 1439, kinds=(2,)), self.cand("2", 1425, kinds=(2,))]
        chosen, skipped = loop.select_take_candidate(self.reply(items), status_of(), attempts)
        self.assertEqual(chosen["key"], "2")


class PickNextMapTests(unittest.TestCase):
    def test_empty_plan(self):
        self.assertIsNone(loop.pick_next_map({"byMap": []}, 31))
        self.assertIsNone(loop.pick_next_map(None, 31))
        self.assertIsNone(loop.pick_next_map({"byMap": "bad"}, 31))

    def _by_map(self, pairs):
        return {"byMap": [{"mapId": m, "mapName": "m%d" % m, "qids": [1],
                           "creatures": [{"creatureId": 900 + m, "name": "c", "remaining": rem, "tasks": [1]}]}
                          for m, rem in pairs]}

    def test_not_in_plan_returns_first(self):
        plan = self._by_map([(16, 10), (35, 3)])
        self.assertEqual(loop.pick_next_map(plan, 31), 16)

    def test_in_plan_stays(self):
        # New rule: stay unless the current map is a thin remainder vs a richer map
        # (cur < max(5, 0.25 * best_other)).
        plan = self._by_map([(16, 10), (35, 10)])
        self.assertIsNone(loop.pick_next_map(plan, 16))
        self.assertIsNone(loop.pick_next_map(plan, 35))

    def test_finished_map_switches_to_next(self):
        plan = self._by_map([(35, 10)])
        self.assertEqual(loop.pick_next_map(plan, 16), 35)

    def test_thin_remainder_leaves_for_richer_map(self):
        plan = self._by_map([(16, 40), (35, 4)])
        self.assertEqual(loop.pick_next_map(plan, 35), 16)

    def test_1417_two_maps_real_planner(self):
        q = mk_quest(1417, 103, [2], [kill_req(297, 15, 15), kill_req(292, 15, 15)], finishNpc=446)
        plan = hunt.plan_hunt(status_of(q))
        self.assertTrue(plan["ok"], plan)
        self.assertEqual([b["mapId"] for b in plan["byMap"]], [16, 35])
        self.assertEqual(loop.pick_next_map(plan, 31), 16)
        self.assertIsNone(loop.pick_next_map(plan, 16))
        q["require"][0]["remaining"] = 0
        plan2 = hunt.plan_hunt(status_of(q))
        self.assertEqual([b["mapId"] for b in plan2["byMap"]], [35])
        self.assertEqual(loop.pick_next_map(plan2, 16), 35)
        self.assertIsNone(loop.pick_next_map(plan2, 35))
        q["require"][1]["remaining"] = 0
        plan3 = hunt.plan_hunt(status_of(q))
        self.assertEqual(plan3["byMap"], [])
        self.assertIsNone(loop.pick_next_map(plan3, 35))

    def test_summarize_plan_compact(self):
        q = mk_quest(1417, 103, [2], [kill_req(297, 15, 15), kill_req(292, 15, 15)])
        plan = hunt.plan_hunt(status_of(q))
        s = loop.summarize_plan(plan)
        self.assertTrue(s["ok"])
        self.assertEqual(s["activeQids"], [1417])
        self.assertEqual([b["mapId"] for b in s["byMap"]], [16, 35])
        self.assertEqual(s["byMap"][0]["creatures"][0][0], 297)
        self.assertEqual(s["byMap"][0]["creatures"][0][2], 15)
        self.assertIn(1417, s["byMap"][0]["creatures"][0][3])
        self.assertFalse(loop.summarize_plan(None)["ok"])


class ClassifyReadyTests(unittest.TestCase):
    def test_state104_non_capture_without_history_is_deliverable(self):
        st = status_of(mk_quest(1431, 104, [2], [kill_req(288, 1, 0)], finishNpc=277))
        d, b = loop.classify_ready(st, FakeAttempts())
        self.assertEqual(d, [1431])
        self.assertEqual(b, [])

    def test_1429_with_history_is_blocked_not_deliverable(self):
        st = status_of(mk_quest(1429, 104, [2], [kill_req(293, 20, 0)], finishNpc=446))
        attempts = FakeAttempts({"finish": {"1429": {"action_id": "f_old", "status": "flag_false"}}, "take": {}})
        d, b = loop.classify_ready(st, attempts)
        self.assertEqual(d, [])
        self.assertEqual(b, [{"qid": 1429, "reason": "blocked_prior_attempt"}])

    def test_any_historical_status_blocks(self):
        st = status_of(mk_quest(1500, 104, [2], [kill_req(288, 1, 0)]))
        for status in ("success", "flag_false", "timeout", "transport_error", "accepted_unconfirmed", None):
            attempts = FakeAttempts({"finish": {"1500": {"action_id": "f_old", "status": status}}, "take": {}})
            d, b = loop.classify_ready(st, attempts)
            self.assertEqual(d, [])
            self.assertEqual(len(b), 1)

    def test_capture_and_unknown_kinds_never_ready(self):
        st = status_of(
            mk_quest(1443, 104, [3, 3, 3, 3]),
            mk_quest(1444, 104, [2, 3]),
            mk_quest(1445, 104, ["2"]),
            mk_quest(1446, 104, []),
            mk_quest(1447, 104, [2, 9]),
            mk_quest(1448, 104, None),
            mk_quest(1449, 104, [2], captureBlock=True),
            mk_quest(1450, 103, [2]),
        )
        d, b = loop.classify_ready(st, FakeAttempts())
        self.assertEqual(d, [])
        self.assertEqual(b, [])

    def test_sorted_ascending_and_kind1_collect_ok(self):
        st = status_of(
            mk_quest(1502, 104, [2], [kill_req(288, 1, 0)]),
            mk_quest(1501, 104, [1], [loot_req(1021, 20)]),
            mk_quest(1429, 104, [2], [kill_req(293, 20, 0)]),
        )
        attempts = FakeAttempts({"finish": {"1429": {"action_id": "f_old"}}, "take": {}})
        d, b = loop.classify_ready(st, attempts)
        self.assertEqual(d, [1501, 1502])
        self.assertEqual(b, [{"qid": 1429, "reason": "blocked_prior_attempt"}])

    def test_non_ready_or_malformed_status(self):
        self.assertEqual(loop.classify_ready(None, FakeAttempts()), ([], []))
        self.assertEqual(loop.classify_ready({"ready": False, "quests": []}, FakeAttempts()), ([], []))
        self.assertEqual(loop.classify_ready({"ready": True, "quests": "bad"}, FakeAttempts()), ([], []))


# ---------------------------- loop state machine tests ----------------------------

class LoopTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="loop0172-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def make(self, world, attempts_seed=None, sub=None):
        ft = FakeTime()
        tr = FakeTransport(world)
        base = self.tmp / sub if sub else self.tmp
        base.mkdir(parents=True, exist_ok=True)
        r = bh.BountyRunner(tr, runs_dir=base, sleep=lambda _dt: None,
                            attempts_path=base / "bounty_attempts.json")
        if attempts_seed:
            for kind, mapping in attempts_seed.items():
                for key, info in mapping.items():
                    r.attempts.claim(kind, key, dict(info))
        world.attempts = r.attempts
        return r, tr, ft

    def run_loop(self, r, ft, **kw):
        params = dict(runs_dir=self.tmp, max_cycles=8, max_seconds=30.0, poll_interval=1.0,
                      teleport_wait=0.4, deliver_max_wait=3.0, take_wait=0.05,
                      log_path=self.tmp / "loop_report.json", sleep=ft.sleep, clock=ft.clock)
        params.update(kw)
        return loop.run_loop(r, **params)


class RunLoopTests(LoopTestBase):
    def test_a_deliverable_teleports_to_npc_map_then_delivers(self):
        w = World(map_id=31, quests=[mk_quest(1431, 104, [2], [kill_req(288, 1, 0)], finishNpc=277)])
        r, tr, ft = self.make(w)
        w.board_handler = lambda ww, cmd: {"s": "resolved", "f": False, "info": "no_candidates", "items": [], "n": 0, "t": 1}
        # Explicit batch_min=0 keeps the immediate-delivery semantics of this case.
        report = self.run_loop(r, ft, deliver_batch_min=0)
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["outcome"], "idle_nothing_to_do")
        self.assertEqual([d["qid"] for d in report["delivered"]], [1431])
        d = report["delivered"][0]
        self.assertTrue(str(d["actionId"]).startswith("f_"))
        self.assertEqual(d["response"]["flag"], True)
        self.assertEqual(d["response"]["qid"], 1431)
        self.assertEqual(d["teleported"]["to"], 9)
        self.assertEqual(d["teleported"]["outcome"], "arrived")
        ops = tr.ops()
        self.assertEqual(ops.count("transport"), 1)
        self.assertEqual(ops.count("move"), 1)
        self.assertEqual(ops.count("questfinish"), 1)
        self.assertLess(ops.index("transport"), ops.index("move"))
        self.assertLess(ops.index("move"), ops.index("questfinish"))
        tcall = [c for c in tr.calls if c.get("op") == "transport"][0]
        self.assertEqual(tcall.get("toMap"), 9)
        self.assertEqual(tcall.get("expectMapId"), 31)
        fcall = [c for c in tr.calls if c.get("op") == "questfinish"][0]
        self.assertEqual(fcall.get("qid"), 1431)
        self.assertEqual(fcall.get("n"), 277)
        # real AttemptStore recorded the finish via normal claim/record_result
        stored = r.attempts.data["finish"]["1431"]
        self.assertEqual(stored["status"], "success")
        self.assertEqual(stored["action_id"], d["actionId"])
        # report persisted as JSON
        lp = Path(report["log"])
        self.assertTrue(lp.is_file())
        on_disk = json.loads(lp.read_text(encoding="utf-8"))
        self.assertEqual(on_disk["outcome"], report["outcome"])
        self.assertTrue(on_disk["ticks"])
        self.assertIn("teleport", on_disk["ticks"][0])
        self.assertIn("deliver", on_disk["ticks"][0])
        # tick schema
        tick = on_disk["ticks"][0]
        for k in ("t", "phase", "mapId", "inBattle", "fighting", "auto", "autoKnown", "ready", "active", "byMap", "take", "teleport", "deliver", "action"):
            self.assertIn(k, tick)

    def test_b_blocked_1429_never_delivers_or_retries(self):
        w = World(map_id=31, quests=[mk_quest(1429, 104, [2], [kill_req(293, 20, 0)], finishNpc=446)])
        r, tr, ft = self.make(w, attempts_seed={"finish": {"1429": {"action_id": "f_old_flag_false", "n": 446}}})
        before = copy.deepcopy(r.attempts.data)
        report = self.run_loop(r, ft)
        self.assertEqual(report["delivered"], [])
        self.assertEqual([b["qid"] for b in report["blocked"]], [1429])
        self.assertEqual(report["blocked"][0]["reason"], "blocked_prior_attempt")
        for op in ("transport", "move", "questfinish"):
            self.assertNotIn(op, tr.ops())
        self.assertEqual(r.attempts.data, before)
        self.assertNotIn("retry", json.dumps(report["blocked"]).lower())

    def test_c_auto_off_in_town_teleports_to_wild_then_auto_enabled(self):
        q = mk_quest(1417, 103, [2], [kill_req(297, 15, 15), kill_req(292, 15, 15)])
        w = World(map_id=31, quests=[q])
        w.auto = {"s": "ok", "auto": False, "autoKnown": True, "autoShown": False, "autoPlayed": 0,
                  "inBattle": False, "fighting": False, "mapId": 31}
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=4)
        # town: board read, no candidate; teleport to wild 16; there auto is off -> official autostart -> confirmed on -> fight_in_place
        ops = tr.ops()
        self.assertEqual(set(ops), {"observe", "cbinit", "autostate", "transport", "autostart", "cbflagcount"})
        self.assertLess(ops.index("cbinit"), ops.index("transport"))
        self.assertLess(ops.index("transport"), ops.index("autostate"))
        self.assertLess(ops.index("autostate"), ops.index("autostart"))
        self.assertEqual(ops.count("autostart"), 1)
        self.assertEqual(w.map_id, 16)
        self.assertEqual(w.auto.get("auto"), True)
        self.assertEqual(w.auto.get("autoShown"), True)
        self.assertEqual(w.auto.get("autoPlayed"), 0)
        actions = [t["action"] for t in report["ticks"]]
        # no flags in the fake bag: read-only pre-check refuses to refresh, no claim, goes hunting
        self.assertEqual(actions[0], "take_refresh_no_flag_go_hunt")
        self.assertIn("take_no_safe_candidates_go_hunt", actions)
        self.assertIn("teleport_to_hunt_map", actions)
        self.assertIn("auto_enabled_fight_in_place", actions)
        self.assertLess(actions.index("teleport_to_hunt_map"), actions.index("auto_enabled_fight_in_place"))
        tps = [t for t in report["ticks"] if t.get("teleport")]
        self.assertEqual(tps[0]["teleport"]["to"], 16)
        self.assertTrue(tps[0]["teleport"]["ok"])
        self.assertEqual(report["autoLast"].get("auto"), True)
        self.assertIs(report["autoLast"].get("autoKnown"), True)
        self.assertEqual(report["outcome"], "max_cycles")
        self.assertFalse(any(c.get("op") in ("move", "questfinish", "cbtake") for c in tr.calls))
        # enable happened exactly once even across later cycles (auto already on)
        self.assertEqual(w.autostart_calls, 1)

    def test_c2_auto_unknown_on_wild_map_is_not_auto_enabled(self):
        q = mk_quest(1417, 103, [2], [kill_req(297, 15, 15), kill_req(292, 15, 15)])
        w = World(map_id=16, quests=[q])
        w.auto = {"s": "ok", "auto": True, "autoKnown": False, "autoShown": None, "autoPlayed": None}
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=5)
        self.assertEqual(report["outcome"], "max_cycles")
        self.assertFalse(report["ok"])
        self.assertFalse(any(c.get("op") in ("transport", "move", "questfinish", "cbtake") for c in tr.calls))
        self.assertEqual(set(tr.ops()), {"observe", "cbinit", "autostate", "cbflagcount"})
        self.assertIn("auto_state_unknown_wait", [t["action"] for t in report["ticks"]])
        self.assertEqual(report["autoLast"].get("auto"), True)
        self.assertIs(report["autoLast"].get("autoKnown"), False)

    def test_c3_wait_auto_seconds_on_wild_map_only_waits_when_enable_not_possible(self):
        q = mk_quest(1417, 103, [2], [kill_req(297, 15, 15), kill_req(292, 15, 15)])
        w = World(map_id=16, quests=[q])
        # unknown autoKnown with wait_auto_seconds: never auto-enable (unknown is conservative), waits then stops
        w.auto = {"s": "ok", "auto": False, "autoKnown": None, "autoShown": None, "autoPlayed": None}
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=20, max_seconds=30.0, wait_auto_seconds=3.0, poll_interval=1.0)
        # Unknown auto state is never enabled; it keeps waiting, so the run ends on the
        # time budget rather than on an auto_battle_not_enabled stop.
        self.assertEqual(report["outcome"], "max_seconds")
        self.assertFalse(report["ok"])
        self.assertEqual(set(tr.ops()), {"observe", "cbinit", "autostate", "cbflagcount"})
        self.assertFalse(any(c.get("op") in ("cbtake", "transport", "move", "questfinish") for c in tr.calls))
        autos = [c for c in tr.calls if c.get("op") == "autostate"]
        self.assertGreaterEqual(len(autos), 4)
        self.assertIn("auto_state_unknown_wait", [t["action"] for t in report["ticks"]])
        self.assertEqual(report["autoLast"].get("auto"), False)

    def test_c4_wait_auto_seconds_on_wild_unknown_picks_up_when_user_enables_it(self):
        # On wild map with unknown autoKnown the script never auto-enables; explicit wait_auto_seconds only waits and picks up when user enables.
        q = mk_quest(1417, 103, [2], [kill_req(297, 15, 15), kill_req(292, 15, 15)])
        w = World(map_id=16, quests=[q])
        w.auto = {"s": "ok", "auto": False, "autoKnown": None, "autoShown": False, "autoPlayed": 0}
        enabled_calls = {"n": 0}

        def hook(ww):
            if ww.n_obs >= 3:
                ww.auto = {"s": "ok", "auto": True, "autoKnown": True, "autoShown": False, "autoPlayed": 2}
        w.observe_hook = hook

        def fake_enable(runner):
            enabled_calls["n"] += 1
            return {"ok": True, "outcome": "should_not_be_called_when_unknown"}
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=4, wait_auto_seconds=10.0, poll_interval=1.0, enable_auto=fake_enable)
        self.assertEqual(report["outcome"], "max_cycles")
        self.assertEqual(enabled_calls["n"], 0)
        actions = [t.get("action") for t in report["ticks"]]
        self.assertIn("auto_state_unknown_wait", actions)
        self.assertNotIn("auto_enable_failed", actions)
        self.assertEqual(report["autoLast"].get("auto"), True)
        self.assertFalse(any(c.get("op") == "transport" for c in tr.calls))

    def test_d_auto_on_other_map_teleports_once_to_byMap(self):
        q = mk_quest(1417, 103, [2], [kill_req(297, 15, 15), kill_req(292, 15, 15)])
        w = World(map_id=31, quests=[q])
        w.auto = {"s": "ok", "auto": True, "autoKnown": True, "autoShown": False, "autoPlayed": 3}
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=4)
        self.assertEqual(report["outcome"], "max_cycles")
        self.assertFalse(report["ok"])
        tps = [c for c in tr.calls if c.get("op") == "transport"]
        self.assertEqual(len(tps), 1)
        self.assertEqual(tps[0].get("toMap"), 16)
        self.assertEqual(tps[0].get("expectMapId"), 31)
        self.assertEqual(w.map_id, 16)
        tp_ticks = [t for t in report["ticks"] if t.get("teleport")]
        self.assertEqual(len(tp_ticks), 1)
        self.assertTrue(tp_ticks[0]["teleport"]["ok"])
        self.assertEqual(tp_ticks[0]["teleport"]["outcome"], "arrived")
        self.assertEqual(tp_ticks[0]["teleport"]["to"], 16)
        self.assertEqual(tp_ticks[0]["teleport"]["frm"], 31)
        self.assertIn("elapsed", tp_ticks[0]["teleport"])
        for op in ("move", "questfinish", "cbtake"):
            self.assertNotIn(op, tr.ops())
        ops = tr.ops()
        self.assertIn("cbinit", ops)
        self.assertEqual(ops.count("transport"), 1)
        self.assertLess(ops.index("cbinit"), ops.index("transport"))

    def test_e_already_on_target_map_only_reads_and_waits(self):
        q = mk_quest(1417, 103, [2], [kill_req(297, 15, 15), kill_req(292, 15, 15)])
        w = World(map_id=16, quests=[q])
        w.auto = {"s": "ok", "auto": True, "autoKnown": True, "autoShown": False, "autoPlayed": 5}
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=3)
        self.assertEqual(report["outcome"], "max_cycles")
        self.assertEqual(set(tr.ops()), {"observe", "cbinit", "autostate", "cbflagcount"})
        self.assertFalse(any(c.get("op") in ("transport", "move", "questfinish", "cbtake") for c in tr.calls))
        hunt_ticks = [t for t in report["ticks"] if t["phase"] == "hunt"]
        self.assertEqual([t["action"] for t in hunt_ticks], ["fight_in_place"] * 3)
        self.assertEqual([t["phase"] for t in report["ticks"]], ["take", "hunt"] * 3)
        tick = hunt_ticks[0]
        self.assertEqual(tick["mapId"], 16)
        self.assertEqual(tick["byMap"][0]["mapId"], 16)
        self.assertEqual(tick["byMap"][0]["creatures"][0][0], 297)
        self.assertEqual(tick["byMap"][0]["creatures"][0][2], 15)
        self.assertEqual(tick["active"], [[1417, 103]])
        self.assertEqual(tick["auto"], True)
        self.assertIs(tick["autoKnown"], True)

    def test_f_map_finished_switches_to_next_map(self):
        q = mk_quest(1417, 103, [2], [kill_req(297, 15, 15), kill_req(292, 15, 15)])
        w = World(map_id=31, quests=[q])
        w.auto = {"s": "ok", "auto": True, "autoKnown": True}
        seen16 = {"n": 0}

        def hook(ww):
            if ww.map_id == 16:
                seen16["n"] += 1
                if seen16["n"] >= 2:
                    ww.quests[0]["require"][0]["remaining"] = 0
        w.observe_hook = hook
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=7)
        tps = [c for c in tr.calls if c.get("op") == "transport"]
        self.assertEqual([c.get("toMap") for c in tps], [16, 35])
        self.assertEqual([c.get("expectMapId") for c in tps], [31, 16])
        self.assertEqual(w.map_id, 35)
        tp_ticks = [t for t in report["ticks"] if t.get("teleport")]
        self.assertEqual([t["teleport"]["to"] for t in tp_ticks], [16, 35])
        self.assertTrue(all(t["teleport"]["ok"] for t in tp_ticks))
        actions = [t["action"] for t in report["ticks"]]
        self.assertIn("teleport_to_hunt_map", actions)
        self.assertIn("fight_in_place", actions)
        self.assertEqual(report["outcome"], "max_cycles")
        self.assertFalse(any(c.get("op") in ("move", "questfinish", "cbtake") for c in tr.calls))

    def test_f2_waiting_server_state_when_all_remaining_zero_but_state_103(self):
        q = mk_quest(1417, 103, [2], [kill_req(297, 15, 0), kill_req(292, 15, 0)])
        w = World(map_id=16, quests=[q])
        w.auto = {"s": "ok", "auto": True, "autoKnown": True}
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=3)
        self.assertEqual(report["outcome"], "waiting_server_state")
        self.assertFalse(report["ok"])
        self.assertEqual(set(tr.ops()), {"observe", "cbinit", "autostate", "cbflagcount"})
        hunt_ticks = [t for t in report["ticks"] if t["phase"] == "hunt"]
        self.assertEqual([t["action"] for t in hunt_ticks], ["waiting_server_state"] * 3)
        self.assertEqual(hunt_ticks[0]["byMap"], [])
        self.assertEqual(hunt_ticks[0]["active"], [[1417, 103]])

    def test_teleport_failure_stops_hunt(self):
        q = mk_quest(1417, 103, [2], [kill_req(297, 15, 15), kill_req(292, 15, 15)])
        w = World(map_id=31, quests=[q])
        w.auto = {"s": "ok", "auto": True, "autoKnown": True}
        w.transport_handler = lambda ww, cmd: {"s": "refused", "r": "no_free_timed_pass"}
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=5)
        self.assertFalse(report["ok"])
        # A failed hunt teleport is retried on later cycles (bounded by max_cycles);
        # it never falls through to move/finish.
        self.assertEqual(report["outcome"], "max_cycles")
        self.assertEqual(w.map_id, 31)
        tps = [c for c in tr.calls if c.get("op") == "transport"]
        self.assertTrue(tps)
        self.assertLessEqual(len(tps), 5)
        tp_ticks = [t for t in report["ticks"] if t.get("teleport")]
        self.assertEqual(len(tp_ticks), len(tps))
        self.assertTrue(all(not t["teleport"]["ok"] for t in tp_ticks))
        self.assertTrue(all("no_free_timed_pass" in str(t["teleport"].get("outcome")) for t in tp_ticks))
        for op in ("move", "questfinish", "cbtake"):
            self.assertNotIn(op, tr.ops())
        self.assertLess(tr.ops().index("cbinit"), tr.ops().index("transport"))

    def test_g_take_success_claim_before_send_then_continue_board_then_hunt(self):
        w = World(map_id=31, quests=[])
        items = [
            {"key": "1", "qid": 1439, "state": 102, "kinds": [2], "kindsUnknown": False, "name": "还是愤怒之王"},
            {"key": "8", "qid": 1443, "state": 102, "kinds": [3, 3, 3, 3], "kindsUnknown": False, "name": "宠物店需求"},
            {"key": "3", "qid": 1426, "state": 102, "kinds": [2], "kindsUnknown": False, "name": "冒险雪鼠"},
        ]

        def board(ww, cmd):
            if ww.board_reads == 1:
                return {"s": "resolved", "f": True, "items": items, "n": 1, "t": None, "info": None, "skipped": []}
            return {"s": "resolved", "f": False, "info": "no_more", "items": [], "n": 0, "t": 1}
        w.board_handler = board

        def take(ww, cmd):
            # claim must already exist in the real AttemptStore before the send
            ww.claim_at_send[-1] = ww.attempts.has("take", str(cmd.get("key")))
            ww.quests.append(mk_quest(int(cmd["qid"]), 103, [2], [kill_req(288, 1, 1)], finishNpc=277))
            return {"s": "resolved", "f": True, "i": str(cmd.get("key")), "info": None, "ret": True}
        w.take_handler = take
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=8)
        # take succeeded, then hunt teleported to wild map 16 where auto off was officially enabled -> fight_in_place loop
        self.assertEqual(report["outcome"], "max_cycles")
        self.assertEqual(w.map_id, 16)
        self.assertEqual(len(report["taken"]), 1)
        self.assertEqual(w.auto.get("auto"), True)
        self.assertEqual(w.autostart_calls, 1)
        self.assertIn("auto_enabled_fight_in_place", [x["action"] for x in report["ticks"]])
        t = report["taken"][0]
        self.assertEqual(t["key"], "1")
        self.assertEqual(t["qid"], 1439)
        self.assertRegex(t["actionId"], r"^t_[0-9a-f]{10}$")
        self.assertTrue(t["confirmed"])
        self.assertEqual(t["state"], 103)
        self.assertEqual(t["i"], "1")
        takes = [c for c in tr.calls if c.get("op") == "cbtake"]
        self.assertEqual(len(takes), 1)
        self.assertEqual(takes[0].get("key"), "1")
        self.assertEqual(takes[0].get("qid"), 1439)
        self.assertEqual(takes[0].get("id"), t["actionId"])
        # the send happened only after the claim was persisted; no second take was sent
        self.assertEqual(w.claim_at_send, [True])
        self.assertGreaterEqual(w.board_reads, 2)
        stored = r.attempts.data["take"]["1"]
        self.assertEqual(stored["status"], "success")
        self.assertEqual(stored["action_id"], t["actionId"])
        self.assertEqual(stored["qid"], 1439)
        self.assertTrue(stored.get("confirmedAt"))
        self.assertEqual(stored["confirmedState"], 103)
        self.assertEqual(stored["response"]["f"], True)
        skipped = {s.get("key"): s.get("skip") for s in report["skipped"] if s.get("key")}
        self.assertEqual(skipped.get("8"), "kind_not_allowed")
        self.assertNotIn("3", [k for k in skipped if skipped[k] in ("prior_take_attempt",)])
        take_tick = [x for x in report["ticks"] if x["phase"] == "take" and x["take"] and x["take"].get("op") == "cbtake"]
        self.assertEqual(len(take_tick), 1)
        self.assertEqual(take_tick[0]["take"]["outcome"], "success")

    def test_g2_take_success_then_next_read_only_capture_goes_to_hunt(self):
        w = World(map_id=31, quests=[])
        reads = {"n": 0}
        cap_only = [{"key": "8", "qid": 1443, "state": 102, "kinds": [3, 3, 3, 3], "kindsUnknown": False}]

        def board(ww, cmd):
            reads["n"] += 1
            if reads["n"] == 1:
                return {"s": "resolved", "f": True, "items": [{"key": "1", "qid": 1439, "state": 102, "kinds": [2], "kindsUnknown": False}],
                        "n": 1, "t": None, "info": None, "skipped": []}
            return {"s": "resolved", "f": True, "items": cap_only, "n": 1, "t": None, "info": None, "skipped": []}
        w.board_handler = board
        w.take_handler = lambda ww, cmd: (ww.quests.append(mk_quest(1439, 103, [2], [kill_req(288, 1, 1)], finishNpc=277))
                                          or {"s": "resolved", "f": True, "i": "1", "info": None, "ret": True})
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=8)
        self.assertEqual(report["outcome"], "max_cycles")
        self.assertEqual(w.map_id, 16)
        self.assertEqual(w.auto.get("auto"), True)
        self.assertEqual(w.autostart_calls, 1)
        self.assertEqual(len([c for c in tr.calls if c.get("op") == "cbtake"]), 1)
        self.assertEqual(len(report["taken"]), 1)
        self.assertGreaterEqual(w.board_reads, 2)
        skips = {(s.get("key"), s.get("skip")) for s in report["skipped"]}
        self.assertIn(("8", "kind_not_allowed"), skips)

    def test_h_take_flag_false_recorded_once_then_no_work_ends(self):
        w = World(map_id=31, quests=[])
        w.board_handler = lambda ww, cmd: {"s": "resolved", "f": True,
                                           "items": [{"key": "1", "qid": 1439, "state": 102, "kinds": [2], "kindsUnknown": False}],
                                           "n": 1, "t": None, "info": None, "skipped": []}
        w.take_handler = lambda ww, cmd: {"s": "resolved", "f": False, "i": None, "info": "已接满或不可接", "ret": False}
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=6)
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["outcome"], "idle_nothing_to_do")
        takes = [c for c in tr.calls if c.get("op") == "cbtake"]
        self.assertEqual(len(takes), 1)
        self.assertEqual(w.board_reads, 1)
        self.assertEqual(len(report["takeRefused"]), 1)
        ref = report["takeRefused"][0]
        self.assertEqual(ref["key"], "1")
        self.assertEqual(ref["qid"], 1439)
        self.assertEqual(ref["info"], "已接满或不可接")
        self.assertEqual(ref["classification"], "take_refused_max_or_ineligible")
        stored = r.attempts.data["take"]["1"]
        self.assertEqual(stored["status"], "flag_false")
        self.assertEqual(stored["info"], "已接满或不可接")
        self.assertEqual(stored["action_id"], ref["actionId"])
        self.assertEqual(report["taken"], [])

    def test_h2_take_flag_false_with_active_quests_goes_hunting(self):
        w = World(map_id=16, quests=[])
        w.auto = {"s": "ok", "auto": True, "autoKnown": True}
        reads = {"n": 0}

        def board(ww, cmd):
            reads["n"] += 1
            if reads["n"] == 1:
                return {"s": "resolved", "f": True,
                        "items": [{"key": "1", "qid": 1439, "state": 102, "kinds": [2], "kindsUnknown": False}],
                        "n": 1, "t": None, "info": None, "skipped": []}
            return {"s": "resolved", "f": True,
                    "items": [{"key": "2", "qid": 1425, "state": 102, "kinds": [2], "kindsUnknown": False}],
                    "n": 1, "t": None, "info": None, "skipped": []}
        w.board_handler = board

        def take(ww, cmd):
            if str(cmd.get("key")) == "1":
                qid = int(cmd["qid"])
                ww.quests.append(mk_quest(qid, 103, [2], [kill_req(297, 15, 15), kill_req(292, 15, 15)]))
                return {"s": "resolved", "f": True, "i": "1", "info": None, "ret": True}
            return {"s": "resolved", "f": False, "i": None, "info": "full", "ret": False}
        w.take_handler = take
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=4)
        self.assertEqual(report["outcome"], "max_cycles")
        self.assertEqual([c.get("key") for c in tr.calls if c.get("op") == "cbtake"], ["1", "2"])
        self.assertEqual(r.attempts.data["take"]["1"]["status"], "success")
        self.assertEqual(r.attempts.data["take"]["2"]["status"], "flag_false")
        actions = [t["action"] for t in report["ticks"]]
        self.assertIn("take_refused_go_hunt", actions)
        self.assertIn("fight_in_place", actions)
        self.assertNotIn("transport", tr.ops())
        self.assertEqual(report["takeRefused"][0]["key"], "2")

    def test_i_take_accepted_unconfirmed_stops_after_single_send(self):
        w = World(map_id=31, quests=[])
        w.board_handler = lambda ww, cmd: {"s": "resolved", "f": True,
                                           "items": [{"key": "1", "qid": 1439, "state": 102, "kinds": [2], "kindsUnknown": False}],
                                           "n": 1, "t": None, "info": None, "skipped": []}
        writes = {"n": 0}
        w.take_handler = lambda ww, cmd: (writes.__setitem__("n", writes["n"] + 1)
                                          or {"s": "resolved", "f": True, "i": "1", "info": None, "ret": True})
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=5, take_wait=0.05)
        # Unconfirmed take is recorded and the loop moves on (no resend); with no
        # remaining work it settles on idle_nothing_to_do (ok=True).
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["outcome"], "idle_nothing_to_do")
        self.assertEqual(writes["n"], 1)
        # A later cycle re-reads the board, but the same key is never re-sent.
        self.assertGreaterEqual(w.board_reads, 1)
        self.assertEqual(report["taken"], [])
        self.assertEqual(len(report["takeUnconfirmed"]), 1)
        self.assertEqual(report["takeUnconfirmed"][0]["key"], "1")
        stored = r.attempts.data["take"]["1"]
        self.assertEqual(stored["status"], "accepted_unconfirmed")
        self.assertEqual(stored["qid"], 1439)
        self.assertTrue(stored["action_id"].startswith("t_"))
        self.assertIsNone(stored.get("confirmedAt"))
        self.assertEqual(len([c for c in tr.calls if c.get("op") == "cbtake"]), 1)

    def test_i2_take_pending_timeout_stops_after_single_send(self):
        w = World(map_id=31, quests=[])
        w.board_handler = lambda ww, cmd: {"s": "resolved", "f": True,
                                           "items": [{"key": "1", "qid": 1439, "state": 102, "kinds": [2], "kindsUnknown": False}],
                                           "n": 1, "t": None, "info": None, "skipped": []}
        w.take_handler = lambda ww, cmd: {"s": "pending"}
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=5)
        self.assertEqual(report["outcome"], "idle_nothing_to_do")
        self.assertTrue(report["ok"])
        self.assertEqual(len([c for c in tr.calls if c.get("op") == "cbtake"]), 1)
        self.assertEqual(len(report["takeErrors"]), 1)
        self.assertEqual(report["takeErrors"][0]["status"], "timeout")
        stored = r.attempts.data["take"]["1"]
        self.assertEqual(stored["status"], "timeout")
        self.assertFalse(stored["serverReceived"])
        self.assertEqual(r.attempts.data["take"]["1"]["action_id"], report["takeErrors"][0]["actionId"])

    def test_i3_take_rejected_or_exception_stops_and_records(self):
        for i, reply in enumerate(({"s": "rejected", "e": "reject:boom"}, {"s": "refused", "r": "id"})):
            w = World(map_id=31, quests=[])
            w.board_handler = lambda ww, cmd: {"s": "resolved", "f": True,
                                               "items": [{"key": "1", "qid": 1439, "state": 102, "kinds": [2], "kindsUnknown": False}],
                                               "n": 1, "t": None, "info": None, "skipped": []}
            w.take_handler = lambda ww, cmd, _r=reply: dict(_r)
            sub = "i3_%d" % i
            r, tr, ft = self.make(w, sub=sub)
            report = self.run_loop(r, ft, max_cycles=5, log_path=self.tmp / sub / "loop_report.json")
            self.assertTrue(report["ok"], report)
            self.assertEqual(report["outcome"], "idle_nothing_to_do")
            self.assertEqual(len([c for c in tr.calls if c.get("op") == "cbtake"]), 1)
            stored = r.attempts.data["take"]["1"]
            self.assertIn(stored["status"], ("rejected", "refused"))
            self.assertEqual(len(report["takeErrors"]), 1)

    def test_i4_take_transport_exception_stops_and_records(self):
        w = World(map_id=31, quests=[])
        w.board_handler = lambda ww, cmd: {"s": "resolved", "f": True,
                                           "items": [{"key": "1", "qid": 1439, "state": 102, "kinds": [2], "kindsUnknown": False}],
                                           "n": 1, "t": None, "info": None, "skipped": []}

        def boom(ww, cmd):
            raise bh.TransportError("worker_died")
        w.take_handler = boom
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=5)
        self.assertEqual(report["outcome"], "idle_nothing_to_do")
        self.assertTrue(report["ok"])
        stored = r.attempts.data["take"]["1"]
        self.assertEqual(stored["status"], "transport_error")
        self.assertEqual(len([c for c in tr.calls if c.get("op") == "cbtake"]), 1)

    def test_j_historical_take_key_and_qid_not_resent(self):
        w = World(map_id=31, quests=[])
        w.board_handler = lambda ww, cmd: {"s": "resolved", "f": True,
                                           "items": [{"key": "6", "qid": 1421, "state": 102, "kinds": [2], "kindsUnknown": False},
                                                     {"key": "7", "qid": 1421, "state": 102, "kinds": [2], "kindsUnknown": False},
                                                     {"key": "8", "qid": 1443, "state": 102, "kinds": [3, 3, 3, 3], "kindsUnknown": False}],
                                           "n": 1, "t": None, "info": None, "skipped": []}
        w.take_handler = lambda ww, cmd: (_ for _ in ()).throw(AssertionError("must not send take for historical key/qid"))
        r, tr, ft = self.make(w, attempts_seed={"take": {"6": {"qid": 1421, "action_id": "t_14eab198e6"}}})
        before = copy.deepcopy(r.attempts.data)
        report = self.run_loop(r, ft, max_cycles=5)
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["outcome"], "idle_nothing_to_do")
        self.assertEqual([c for c in tr.calls if c.get("op") == "cbtake"], [])
        self.assertEqual(r.attempts.data, before)
        self.assertEqual(r.attempts.data["take"]["6"]["action_id"], "t_14eab198e6")
        skips = {(s.get("key"), s.get("skip")) for s in report["skipped"]}
        self.assertIn(("6", "prior_take_attempt"), skips)
        self.assertIn(("7", "prior_qid_attempt"), skips)
        self.assertIn(("8", "kind_not_allowed"), skips)

    def test_k_battle_fighting_paused_only_wait_then_proceed(self):
        w = World(map_id=31, quests=[])

        def hook(ww):
            ww.in_battle = ww.n_obs == 1
            ww.fighting = ww.n_obs == 2
            ww.paused = ww.n_obs == 3
        w.observe_hook = hook
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=8, poll_interval=1.0)
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["outcome"], "idle_nothing_to_do")
        actions = [t["action"] for t in report["ticks"]]
        self.assertEqual(actions[:3], ["wait_battle_or_paused"] * 3)
        for i, key in enumerate(("inBattle", "fighting", "paused")):
            self.assertIs(report["ticks"][i][key], True)
        self.assertEqual(len([d for d in ft.sleeps if d == 1.0]), 3)
        ops = tr.ops()
        first_cb = ops.index("cbinit")
        self.assertEqual(set(ops[:first_cb]), {"observe"})
        for op in ("transport", "move", "questfinish", "autostate"):
            self.assertNotIn(op, ops)

    def test_k2_battle_stays_waiting_until_max_cycles(self):
        w = World(map_id=31, quests=[mk_quest(1431, 104, [2], [kill_req(288, 1, 0)], finishNpc=277)])
        w.in_battle = True
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=3)
        self.assertFalse(report["ok"])
        self.assertEqual(report["outcome"], "max_cycles")
        self.assertEqual(set(tr.ops()), {"observe"})
        self.assertEqual([t["action"] for t in report["ticks"]], ["wait_battle_or_paused"] * 3)

    def test_l_max_seconds_stops(self):
        w = World(map_id=31, quests=[])
        w.fighting = True
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=100, max_seconds=2.5, poll_interval=1.0)
        self.assertFalse(report["ok"])
        self.assertEqual(report["outcome"], "max_seconds")
        self.assertEqual(report["cycles"], 3)
        self.assertEqual(set(tr.ops()), {"observe"})

    def test_l2_max_cycles_stops(self):
        w = World(map_id=31, quests=[])
        w.fighting = True
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=2, max_seconds=100.0)
        self.assertEqual(report["outcome"], "max_cycles")
        self.assertEqual(report["cycles"], 2)

    def test_m_unknown_status_stops(self):
        w = World(map_id=31, quests=[])
        w.not_ready = "scene"
        r, tr, ft = self.make(w)
        # Zero grace keeps the "persistent unknown stops" semantics: by default the
        # loop retries a transient not-ready observation for unknown_grace_seconds.
        report = self.run_loop(r, ft, max_cycles=3, unknown_grace_seconds=0)
        self.assertFalse(report["ok"])
        self.assertEqual(report["outcome"], "unknown_status_persistent")
        self.assertEqual(tr.ops(), ["observe"])
        self.assertIn("scene", report["lastError"])

    def test_m2_unknown_status_within_grace_recovers(self):
        w = World(map_id=31, quests=[])
        w.not_ready = "scene"

        def hook(ww):
            if ww.n_obs >= 2:
                ww.not_ready = None
        w.observe_hook = hook
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=2, unknown_grace_seconds=10.0)
        self.assertTrue(report["ok"], report)
        self.assertTrue(report.get("unknownWait", {}).get("recovered"))
        self.assertGreaterEqual(len([c for c in tr.calls if c.get("op") == "observe"]), 2)

    def test_n_task_sweep_and_hp_zero_stop(self):
        w = World(map_id=31, quests=[])
        w.task_sweep = True
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=3)
        self.assertEqual(report["outcome"], "task_sweep_or_unknown_stop")
        self.assertEqual(tr.ops(), ["observe"])

        w2 = World(map_id=31, quests=[])
        w2.hp = "0"
        r2, tr2, ft2 = self.make(w2)
        report2 = self.run_loop(r2, ft2, max_cycles=3)
        self.assertEqual(report2["outcome"], "player_hp_unknown_or_dead")
        self.assertEqual(tr2.ops(), ["observe"])

        w3 = World(map_id=31, quests=[])
        w3.hp = None
        r3, tr3, ft3 = self.make(w3)
        report3 = self.run_loop(r3, ft3, max_cycles=3)
        self.assertEqual(report3["outcome"], "player_hp_unknown_or_dead")

    def test_o_deliver_runtime_npc_missing_stops_without_finish(self):
        w = World(map_id=9, quests=[mk_quest(1431, 104, [2], [kill_req(288, 1, 0)], finishNpc=277)])
        w.npcs = {}
        w.board_handler = lambda ww, cmd: {"s": "resolved", "f": False, "info": "none", "items": [], "n": 0, "t": 1}
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=4)
        # Unreadable finish NPC: the finish is never sent; the failure is recorded and
        # the loop moves on. The safety property is "no finish without a confirmed NPC".
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["outcome"], "idle_nothing_to_do")
        self.assertEqual(report["delivered"], [])
        self.assertFalse(any(c.get("op") in ("move", "questfinish", "transport") for c in tr.calls))
        self.assertFalse(r.attempts.has("finish", 1431))
        self.assertTrue(report.get("lastDeliver"))
        self.assertFalse(report["lastDeliver"].get("ok"))
        self.assertTrue(any(e.get("qid") == 1431 for e in (report.get("deliverErrors") or [])))

    def test_p_board_error_stops(self):
        w = World(map_id=31, quests=[])
        w.board_handler = lambda ww, cmd: {"s": "rejected", "e": "boom"}
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=4)
        self.assertFalse(report["ok"])
        # A board error is recoverable: it is recorded, no take is sent, and the loop
        # keeps cycling instead of stopping.
        self.assertEqual(report["outcome"], "max_cycles")
        self.assertEqual(len([c for c in tr.calls if c.get("op") == "cbtake"]), 0)
        self.assertTrue(report.get("boardErrors"))

    def test_q_log_path_never_overwrites(self):
        w = World(map_id=31, quests=[])
        r, tr, ft = self.make(w)
        target = self.tmp / "same_name.json"
        rep1 = self.run_loop(r, ft, log_path=target, max_cycles=2)
        self.assertEqual(rep1["log"], str(target))
        first = target.read_text(encoding="utf-8")
        rep2 = self.run_loop(r, ft, log_path=target, max_cycles=2)
        self.assertNotEqual(rep2["log"], rep1["log"])
        self.assertEqual(target.read_text(encoding="utf-8"), first)
        self.assertTrue(Path(rep2["log"]).is_file())

    def test_r_deliverable_with_history_plus_other_still_delivers_other(self):
        # 1429 blocked; 1500 fresh and already on NPC map -> delivers 1500 only
        w = World(map_id=9, quests=[
            mk_quest(1429, 104, [2], [kill_req(293, 20, 0)], finishNpc=446),
            mk_quest(1500, 104, [2], [kill_req(288, 1, 0)], finishNpc=277),
        ])
        w.board_handler = lambda ww, cmd: {"s": "resolved", "f": False, "info": "none", "items": [], "n": 0, "t": 1}
        r, tr, ft = self.make(w, attempts_seed={"finish": {"1429": {"action_id": "f_old", "status": "flag_false"}}})
        report = self.run_loop(r, ft, max_cycles=5)
        self.assertTrue(report["ok"], report)
        self.assertEqual([d["qid"] for d in report["delivered"]], [1500])
        self.assertEqual([b["qid"] for b in report["blocked"]], [1429])
        self.assertEqual([c.get("qid") for c in tr.calls if c.get("op") == "questfinish"], [1500])
        self.assertNotIn("transport", tr.ops())
        self.assertEqual(r.attempts.data["finish"]["1429"]["action_id"], "f_old")
        self.assertEqual(r.attempts.data["finish"]["1500"]["status"], "success")


# ---------------------------- new order: take before hunt even with active 103 ----------------------------

class TakeBeforeHuntTests(LoopTestBase):
    """User rule: take every safe board candidate until server refuses, regardless of active 103 tasks."""

    def test_s_take_precedes_hunt_with_active103(self):
        w = World(map_id=31, quests=[mk_quest(1482, 103, [2], [kill_req(311, 15, 15), kill_req(313, 1, 1)], finishNpc=295)])
        items = [{"key": "2", "qid": 1425, "state": 102, "kinds": [2], "kindsUnknown": False, "name": "苍蝇老虎"}]
        reads = {"n": 0}

        def board(ww, cmd):
            reads["n"] += 1
            if reads["n"] == 1:
                return {"s": "resolved", "f": True, "items": items, "n": 1, "t": None, "info": None, "skipped": []}
            return {"s": "resolved", "f": True, "items": [], "n": 0, "t": 2, "info": None, "skipped": []}
        w.board_handler = board

        def take(ww, cmd):
            qid = int(cmd["qid"])
            ww.claim_at_send[-1] = ww.attempts.has("take", str(cmd.get("key")))
            ww.quests.append(mk_quest(qid, 103, [2], [kill_req(297, 20, 20)], finishNpc=277))
            return {"s": "resolved", "f": True, "i": "2", "info": None, "ret": True}
        w.take_handler = take
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=6)
        # take -> (more reads, no more safe) -> hunt -> teleport 31->16 -> auto off -> official enable -> confirmed on
        self.assertEqual(report["outcome"], "max_cycles")
        self.assertEqual(w.map_id, 16)
        self.assertEqual(w.auto.get("auto"), True)
        self.assertEqual(w.autostart_calls, 1)
        ops = tr.ops()
        self.assertIn("cbtake", ops)
        self.assertEqual(ops.count("cbtake"), 1)
        self.assertGreaterEqual(ops.count("cbinit"), 2)
        first_take = ops.index("cbtake")
        for later in ("transport", "autostate", "move", "questfinish"):
            if later in ops:
                self.assertGreater(ops.index(later), first_take, later)
        self.assertEqual(ops.count("transport"), 1)
        self.assertLess(ops.index("cbtake"), ops.index("transport"))
        takes = [c for c in tr.calls if c.get("op") == "cbtake"]
        self.assertEqual((takes[0].get("key"), takes[0].get("qid")), ("2", 1425))
        self.assertTrue(takes[0].get("id").startswith("t_"))
        self.assertEqual(w.claim_at_send, [True])
        self.assertEqual(len(report["taken"]), 1)
        t = report["taken"][0]
        self.assertEqual((t["key"], t["qid"], t["state"], t["i"], t["confirmed"]), ("2", 1425, 103, "2", True))
        self.assertEqual(r.attempts.data["take"]["2"]["status"], "success")
        actions = [x["action"] for x in report["ticks"]]
        self.assertEqual(actions.count("take_success"), 1)
        self.assertIn("take_no_safe_candidates_go_hunt", actions)
        self.assertIn("teleport_to_hunt_map", actions)
        self.assertIn("auto_enabled_fight_in_place", actions)
        self.assertLess(actions.index("take_success"), actions.index("teleport_to_hunt_map"))
        self.assertLess(actions.index("teleport_to_hunt_map"), actions.index("auto_enabled_fight_in_place"))
        phases = [x["phase"] for x in report["ticks"]]
        self.assertEqual(phases[:2], ["take", "take"])
        self.assertEqual(phases[2], "hunt")

    def test_t_take_flag_false_with_active103_goes_hunt_not_stop(self):
        w = World(map_id=31, quests=[mk_quest(1482, 103, [2], [kill_req(311, 15, 15), kill_req(313, 1, 1)], finishNpc=295)])
        w.board_handler = lambda ww, cmd: {"s": "resolved", "f": True,
                                           "items": [{"key": "1", "qid": 1439, "state": 102, "kinds": [2], "kindsUnknown": False}],
                                           "n": 1, "t": None, "info": None, "skipped": []}
        w.take_handler = lambda ww, cmd: {"s": "resolved", "f": False, "i": None, "info": "max_quest_or_ineligible", "ret": False}
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=6)
        self.assertEqual(report["outcome"], "max_cycles")
        self.assertEqual(w.map_id, 28)  # 1482 targets (311,313) live on map28 云麓山脉
        self.assertEqual(w.auto.get("auto"), True)
        self.assertEqual(w.autostart_calls, 1)
        ops = tr.ops()
        self.assertEqual(ops.count("cbtake"), 1)
        self.assertGreaterEqual(ops.count("cbinit"), 1)  # f:false ends the take phase -> hunt in same cycle; next cycle "1" is skipped as tried
        self.assertLess(ops.index("cbtake"), ops.index("transport"))
        self.assertLess(ops.index("transport"), ops.index("autostate"))
        self.assertTrue(r.attempts.has("take", "1"))
        self.assertEqual(r.attempts.data["take"]["1"]["status"], "flag_false")
        self.assertEqual(len(report["takeRefused"]), 1)
        actions = [x["action"] for x in report["ticks"]]
        self.assertIn("take_refused_go_hunt", actions)
        self.assertIn("auto_enabled_fight_in_place", actions)
        self.assertLess(actions.index("take_refused_go_hunt"), actions.index("auto_enabled_fight_in_place"))

    def test_u_take_unconfirmed_stops_without_resend_or_hunt(self):
        w = World(map_id=31, quests=[mk_quest(1482, 103, [2], [kill_req(311, 15, 15), kill_req(313, 1, 1)], finishNpc=295)])
        w.auto = {"s": "ok", "auto": True, "autoKnown": True}
        w.board_handler = lambda ww, cmd: {"s": "resolved", "f": True,
                                           "items": [{"key": "1", "qid": 1439, "state": 102, "kinds": [2], "kindsUnknown": False}],
                                           "n": 1, "t": None, "info": None, "skipped": []}
        w.take_handler = lambda ww, cmd: {"s": "resolved", "f": True, "i": "1", "info": None, "ret": True}
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=6, take_wait=0.05)
        # Unconfirmed take: the same key is never re-sent and the unconfirmed qid is
        # never finished; the pre-existing active task keeps hunting, so the bounded
        # run ends on max_cycles rather than stopping on the take result.
        self.assertFalse(report["ok"])
        self.assertEqual(report["outcome"], "max_cycles")
        ops = tr.ops()
        self.assertEqual(ops.count("cbtake"), 1)
        self.assertIn("transport", ops)
        self.assertNotIn("questfinish", ops)
        self.assertEqual(r.attempts.data["take"]["1"]["status"], "accepted_unconfirmed")
        self.assertEqual(report["taken"], [])
        self.assertEqual(len(report["takeUnconfirmed"]), 1)

    def test_v_held_and_tried_candidates_skipped_then_hunt(self):
        w = World(map_id=31, quests=[
            mk_quest(1482, 103, [2], [kill_req(311, 15, 15), kill_req(313, 1, 1)], finishNpc=295),
            mk_quest(1439, 103, [2], [kill_req(294, 1, 1)], finishNpc=446),
        ])
        w.board_handler = lambda ww, cmd: {"s": "resolved", "f": True,
                                           "items": [{"key": "1", "qid": 1439, "state": 102, "kinds": [2], "kindsUnknown": False},
                                                     {"key": "7", "qid": 1421, "state": 102, "kinds": [2], "kindsUnknown": False},
                                                     {"key": "8", "qid": 1443, "state": 102, "kinds": [3, 3, 3, 3], "kindsUnknown": False}],
                                           "n": 1, "t": None, "info": None, "skipped": []}
        w.take_handler = lambda ww, cmd: (_ for _ in ()).throw(AssertionError("must not send take for held/tried/capture candidates"))
        r, tr, ft = self.make(w, attempts_seed={"take": {"6": {"qid": 1421, "action_id": "t_14eab198e6"}}})
        report = self.run_loop(r, ft, max_cycles=6)
        self.assertEqual(report["outcome"], "max_cycles")
        self.assertEqual(w.map_id, 28)  # 1482 targets live on map28
        self.assertEqual(w.auto.get("auto"), True)
        self.assertEqual([c for c in tr.calls if c.get("op") == "cbtake"], [])
        self.assertFalse(r.attempts.has("take", "1"))
        skips = {(x.get("key"), x.get("skip")) for x in report["skipped"]}
        self.assertIn(("1", "already_held"), skips)
        self.assertIn(("7", "prior_qid_attempt"), skips)
        self.assertIn(("8", "kind_not_allowed"), skips)
        self.assertIn("autostate", tr.ops())
        self.assertIn("transport", tr.ops())

    def test_w_refused_key_not_retried_within_same_run(self):
        w = World(map_id=31, quests=[mk_quest(1482, 103, [2], [kill_req(311, 15, 15), kill_req(313, 1, 1)], finishNpc=295)])
        w.board_handler = lambda ww, cmd: {"s": "resolved", "f": True,
                                           "items": [{"key": "1", "qid": 1439, "state": 102, "kinds": [2], "kindsUnknown": False}],
                                           "n": 1, "t": None, "info": None, "skipped": []}
        w.take_handler = lambda ww, cmd: {"s": "resolved", "f": False, "i": None, "info": "rate_limited_or_full", "ret": False}
        w.auto = {"s": "ok", "auto": True, "autoKnown": True}
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=6)
        self.assertEqual(report["outcome"], "max_cycles")
        takes = [c for c in tr.calls if c.get("op") == "cbtake"]
        self.assertEqual(len(takes), 1)
        self.assertEqual(len(report["takeRefused"]), 1)
        self.assertEqual(r.attempts.data["take"]["1"]["status"], "flag_false")

    def test_x_multiple_takes_until_limit_then_hunt(self):
        w = World(map_id=16, quests=[])
        w.auto = {"s": "ok", "auto": True, "autoKnown": True}
        pool = [("1", 1439), ("2", 1425), ("3", 1426), ("5", 1441)]

        def board(ww, cmd):
            held = {q["qid"] for q in ww.quests}
            items = [{"key": k, "qid": q, "state": 102, "kinds": [2], "kindsUnknown": False} for k, q in pool if q not in held]
            return {"s": "resolved", "f": True, "items": items, "n": 1, "t": None, "info": None, "skipped": []}

        def take(ww, cmd):
            qid = int(cmd["qid"])
            ww.quests.append(mk_quest(qid, 103, [2], [kill_req(288, 1, 1)], finishNpc=277))
            return {"s": "resolved", "f": True, "i": str(cmd["key"]), "info": None, "ret": True}
        w.board_handler = board
        w.take_handler = take
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=8, max_takes_per_run=2)
        self.assertEqual([t["key"] for t in report["taken"]], ["1", "2"])
        self.assertEqual([t["qid"] for t in report["taken"]], [1439, 1425])
        self.assertEqual(len([c for c in tr.calls if c.get("op") == "cbtake"]), 2)
        self.assertEqual(report["outcome"], "max_cycles")
        actions = [x["action"] for x in report["ticks"]]
        self.assertIn("max_takes_per_run_go_hunt", actions)
        self.assertIn("fight_in_place", actions)


# ---------------------------- auto enable in wild target map ----------------------------

class AutoEnableTests(LoopTestBase):
    """In wild target maps (byMap) the script enables the built-in auto battle when it is safely known off."""

    def _wild_world(self, map_id=16, auto=None):
        q = mk_quest(1417, 103, [2], [kill_req(297, 15, 15), kill_req(292, 15, 15)])
        w = World(map_id=map_id, quests=[q])
        if auto is None:
            auto = {"s": "ok", "auto": False, "autoKnown": True, "autoShown": False, "autoPlayed": 0}
        w.auto = dict(auto)
        return w

    def _flipping_enable(self, w, result=None, set_auto=True):
        calls = {"n": 0}

        def enable(runner):
            calls["n"] += 1
            if set_auto:
                w.auto = {"s": "ok", "auto": True, "autoKnown": True, "autoShown": True, "autoPlayed": 1}
            return result if result is not None else {"ok": True, "method": "official_builtin_toggle", "auto": True, "autoKnown": True}
        return enable, calls

    def test_z1_wild_map_auto_known_false_enables_once_then_confirms(self):
        w = self._wild_world(map_id=16)
        enable, calls = self._flipping_enable(w)
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=2, enable_auto=enable)
        self.assertEqual(calls["n"], 1)
        self.assertEqual(report["autoLast"].get("auto"), True)
        self.assertIs(report["autoLast"].get("autoKnown"), True)
        hunt = [t for t in report["ticks"] if t["phase"] == "hunt"]
        self.assertEqual(hunt[0]["action"], "auto_enabled_fight_in_place")
        self.assertEqual(hunt[0]["autoCall"].get("called"), True)
        self.assertTrue(hunt[0]["autoCall"].get("ok"))
        self.assertEqual(hunt[0]["autoAfterEnable"], {"auto": True, "autoKnown": True})
        self.assertEqual(report["outcome"], "max_cycles")
        # read-only observe/autostate + cbinit only, no teleport/move/finish/take
        self.assertEqual(set(tr.ops()), {"observe", "cbinit", "autostate", "cbflagcount"})
        self.assertEqual([c.get("op") for c in tr.calls].count("autostate"), 3)  # initial read + post-enable confirm + next cycle read
        self.assertFalse(any(c.get("op") in ("transport", "move", "questfinish", "cbtake") for c in tr.calls))

    def test_z2_town_auto_off_never_enables(self):
        # In town the script must NOT enable; it teleports to the wild map first, and only there enables.
        w = World(map_id=31, quests=[mk_quest(1417, 103, [2], [kill_req(297, 15, 15), kill_req(292, 15, 15)])])
        w.auto = {"s": "ok", "auto": False, "autoKnown": True}
        enable, calls = self._flipping_enable(w)
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=2, enable_auto=enable)
        self.assertEqual(calls["n"], 1)
        self.assertEqual(w.map_id, 16)
        ops = tr.ops()
        self.assertEqual(ops.count("transport"), 1)
        self.assertLess(ops.index("transport"), ops.index("autostate"))
        hunt = [t for t in report["ticks"] if t["phase"] == "hunt"]
        self.assertEqual(hunt[0]["action"], "teleport_to_hunt_map")
        self.assertNotIn("autoCall", hunt[0])
        self.assertEqual(hunt[1]["action"], "auto_enabled_fight_in_place")
        self.assertTrue(hunt[1]["autoCall"].get("called"))
        self.assertEqual(report["autoLast"].get("auto"), True)
        self.assertEqual(report["outcome"], "max_cycles")
        self.assertFalse(any(c.get("op") in ("move", "questfinish", "cbtake") for c in tr.calls))

    def test_z3_auto_unknown_or_null_never_enables(self):
        for i, auto in enumerate((
            {"s": "ok", "auto": False, "autoKnown": False},
            {"s": "ok", "auto": None, "autoKnown": True},
            {"s": "ok", "auto": None, "autoKnown": None},
            {"s": "ok"},
            {"s": "unknown", "r": "no_active"},
            {"s": "error", "e": "boom"},
        )):
            w = self._wild_world(map_id=16, auto=auto)
            enable, calls = self._flipping_enable(w)
            r, tr, ft = self.make(w, sub="z3_%d" % i)
            report = self.run_loop(r, ft, max_cycles=2, enable_auto=enable, log_path=self.tmp / ("z3_%d" % i) / "loop.json")
            self.assertEqual(calls["n"], 0, auto)
            # Unknown auto state only waits; the bounded run ends on max_cycles.
            self.assertEqual(report["outcome"], "max_cycles", auto)
            self.assertFalse(report["ok"], auto)
            self.assertFalse(any(c.get("op") in ("transport", "move", "questfinish", "cbtake") for c in tr.calls), auto)

    def test_z4_enable_called_but_still_off_stops_after_bounded_retries(self):
        w = self._wild_world(map_id=16)
        enable, calls = self._flipping_enable(w, set_auto=False)
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=20, enable_auto=enable, auto_enable_retries=3, auto_enable_gap=0.1, poll_interval=1.0)
        self.assertFalse(report["ok"])
        self.assertEqual(report["outcome"], "auto_enable_failed")
        self.assertEqual(calls["n"], 3)
        hunt = [t for t in report["ticks"] if t["phase"] == "hunt"]
        self.assertEqual([t["action"] for t in hunt], ["auto_enable_verify_retry", "auto_enable_verify_retry", "auto_enable_failed"])
        self.assertEqual(report["autoLast"].get("auto"), False)
        self.assertIn("still_off_after_official_enable_calls=3", report["lastError"])
        self.assertEqual(report["outcome"], "auto_enable_failed")

    def test_z5_enable_exception_recorded_and_stops_without_retry_storm(self):
        w = self._wild_world(map_id=16)
        calls = {"n": 0}

        def bad_enable(runner):
            calls["n"] += 1
            raise RuntimeError("official_toggle_boom")
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=5, enable_auto=bad_enable)
        self.assertFalse(report["ok"])
        self.assertEqual(report["outcome"], "auto_enable_failed")
        # Bounded retries (auto_enable_retries=3 default), never a storm.
        self.assertEqual(calls["n"], 3)
        hunt = [t for t in report["ticks"] if t["phase"] == "hunt"]
        self.assertEqual(hunt[-1]["action"], "auto_enable_failed")
        self.assertEqual(hunt[-1]["autoCall"].get("called"), False)
        self.assertEqual(hunt[-1]["autoCall"].get("outcome"), "auto_enable_exception")
        self.assertIn("RuntimeError", hunt[-1]["autoCall"].get("reason"))
        self.assertEqual(set(tr.ops()), {"observe", "cbinit", "autostate", "cbflagcount"})

    def test_z6_enable_refused_reports_failure(self):
        w = self._wild_world(map_id=16)
        calls = {"n": 0}

        def refused(runner):
            calls["n"] += 1
            return {"ok": False, "outcome": "refused", "reason": "not_in_battle_or_wild"}
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=5, enable_auto=refused)
        self.assertEqual(report["outcome"], "auto_enable_failed")
        self.assertFalse(report["ok"])
        self.assertEqual(calls["n"], 3)
        self.assertIn("not_in_battle_or_wild", report["lastError"])

    def test_z7_default_factory_uses_official_entry_and_confirms_auto_true(self):
        # No enable hook injected: the loop resolves the official entry via a172.enable_auto; the scripted fake
        # transport mirrors g.auto.startAuto() (auto->true, shown->true, played->0).
        w = self._wild_world(map_id=16)
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=3)
        self.assertEqual(report["outcome"], "max_cycles")
        self.assertFalse(report["ok"])
        self.assertEqual(w.autostart_calls, 1)
        self.assertEqual(w.auto.get("auto"), True)
        self.assertEqual(w.auto.get("autoShown"), True)
        self.assertEqual(w.auto.get("autoPlayed"), 0)
        hunt = [t for t in report["ticks"] if t["phase"] == "hunt"]
        self.assertEqual(hunt[0]["action"], "auto_enabled_fight_in_place")
        self.assertEqual(hunt[0]["autoCall"].get("outcome"), "auto_enabled")
        self.assertTrue(hunt[0]["autoCall"].get("ok"))
        self.assertEqual(hunt[0]["autoCall"].get("result", {}).get("outcome"), "auto_enabled")
        self.assertEqual(tr.ops().count("autostart"), 1)
        self.assertFalse(any(c.get("op") in ("transport", "move", "questfinish", "cbtake") for c in tr.calls))

    def test_z7b_factory_none_reports_not_configured(self):
        # Explicit None factory still reports not_configured (adapter failure path is intact).
        res = loop.call_enable_auto(None, None)
        self.assertFalse(res["called"])
        self.assertFalse(res["ok"])
        self.assertEqual(res["outcome"], "auto_enable_entry_not_configured")

    def test_z8_auto_already_on_in_wild_map_does_not_call_enable(self):
        w = self._wild_world(map_id=16, auto={"s": "ok", "auto": True, "autoKnown": True, "autoShown": True, "autoPlayed": 4})
        enable, calls = self._flipping_enable(w)
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=2, enable_auto=enable)
        self.assertEqual(calls["n"], 0)
        self.assertEqual(report["outcome"], "max_cycles")
        hunt = [t for t in report["ticks"] if t["phase"] == "hunt"]
        self.assertEqual(hunt[0]["action"], "fight_in_place")
        self.assertEqual(report["autoLast"].get("auto"), True)
        self.assertFalse(any(c.get("op") == "transport" for c in tr.calls))

    def test_z9_teleport_to_wild_then_enable_on_arrival(self):
        q = mk_quest(1417, 103, [2], [kill_req(297, 15, 15), kill_req(292, 15, 15)])
        w = World(map_id=31, quests=[q])
        w.auto = {"s": "ok", "auto": False, "autoKnown": True, "autoShown": False, "autoPlayed": 0}
        calls = {"n": 0}

        def enable(runner):
            calls["n"] += 1
            self.assertEqual(w.map_id, 16)  # must only be called after arrival on the wild map
            w.auto = {"s": "ok", "auto": True, "autoKnown": True, "autoShown": True, "autoPlayed": 1}
            return {"ok": True, "auto": True, "autoKnown": True}
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=3, enable_auto=enable)
        self.assertEqual(calls["n"], 1)
        ops = tr.ops()
        self.assertEqual(ops.count("transport"), 1)
        # first autostate happened in town (before transport); the enabling call is after arrival
        self.assertLess(ops.index("transport"), len(ops) - 1 - ops[::-1].index("autostate"))
        # on the arrival cycle: transport happened before the enable was called
        tps = [t for t in report["ticks"] if t.get("teleport")]
        self.assertEqual(len(tps), 1)
        self.assertEqual(tps[0]["action"], "teleport_to_hunt_map")
        self.assertNotIn("autoCall", tps[0])
        hunt_after = [t for t in report["ticks"] if t["phase"] == "hunt" and t.get("autoCall")]
        self.assertEqual(len(hunt_after), 1)
        self.assertEqual(hunt_after[0]["action"], "auto_enabled_fight_in_place")
        self.assertEqual(w.map_id, 16)
        self.assertFalse(any(c.get("op") in ("move", "questfinish", "cbtake") for c in tr.calls))

    def test_z10_town_with_auto_already_on_is_not_stopped(self):
        w = World(map_id=31, quests=[mk_quest(1417, 103, [2], [kill_req(297, 15, 15), kill_req(292, 15, 15)])])
        w.auto = {"s": "ok", "auto": True, "autoKnown": True}
        enable, calls = self._flipping_enable(w, set_auto=False)
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=2, enable_auto=enable)
        self.assertEqual(calls["n"], 0)
        self.assertEqual(w.auto.get("auto"), True)
        self.assertEqual(report["outcome"], "max_cycles")
        self.assertEqual([c.get("toMap") for c in tr.calls if c.get("op") == "transport"], [16])
        self.assertEqual(report["autoLast"].get("auto"), True)

    def test_z11_source_no_forbidden_combat_or_paid_inputs(self):
        src = (KIT / "bounty_loop_0172.py").read_text(encoding="utf-8")
        for bad in ("stopAuto", "useItemGold", "round.pressUnit", "pressUnit", "battleCmd",
                    "battleUpdateCmd", "clicker.click", "clickNpc", "hitNpc", "cancelQuest",
                    "pyautogui", "win32api", "pynput"):
            self.assertNotIn(bad, src, bad)


# ---------------------------- static/template checks ----------------------------

class StaticSafetyTests(unittest.TestCase):
    def setUp(self):
        self.path = KIT / "bounty_loop_0172.py"
        self.src = self.path.read_text(encoding="utf-8")

    def test_forbidden_combat_or_simulated_input_tokens_absent(self):
        for bad in ("stopAuto", "useItemGold", "round.pressUnit", "pressUnit", "battleCmd",
                    "battleUpdateCmd", "clicker.click", "clickNpc", "hitNpc", "cancelQuest",
                    "pyautogui", "win32api", "pynput", "ctypes", "windll"):
            self.assertNotIn(bad, self.src, bad)
        # startAuto / official enable may appear only inside the official enable adapter, never a bare raw call
        self.assertNotIn("g.auto.startAuto", self.src)

    def test_no_simulation_imports(self):
        imports = re.findall(r"^\s*(?:import|from)\s+([A-Za-z0-9_\.]+)", self.src, re.M)
        low = {i.lower() for i in imports}
        for bad in ("pyautogui", "win32api", "win32con", "pynput", "ctypes", "frida"):
            self.assertNotIn(bad, low)

    def test_imports_only_existing_modules(self):
        for name in ("bounty_host", "bounty_0172", "bounty_board_0172", "bounty_hunt_0172"):
            self.assertIn(name, self.src)

    def test_cli_flags_present(self):
        for flag in ("--pid", "--runs-dir", "--max-cycles", "--max-seconds", "--poll-interval", "--npc-distance",
                     "--wait-auto-seconds", "--log", "--no-hunt", "--no-take", "--no-deliver"):
            self.assertIn(flag, self.src, flag)

    def test_compile_ok(self):
        import py_compile
        py_compile.compile(str(self.path), doraise=True)


if __name__ == "__main__":
    unittest.main()
