# -*- coding: utf-8 -*-
"""Offline tests for the pure hunt planner and read-only autostate template.

No Frida, no game connection, no writes to real runs. Static DB is opened read-only;
temp fixture DBs only live under a temporary directory created per test.
"""
import json
import shutil
import sqlite3
import subprocess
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

DB_PATH = Path("D:/harness工作区/mcgame-data/build/mcgame_data.sqlite")


def kill_req(cid, num, remaining=None, local_done=False, **extra):
    req = {
        "kind": 2,
        "type": 12,
        "itemId": cid,
        "num": num,
        "creature": {"id": cid, "name": "c%d" % cid},
        "targetCreatureId": cid,
    }
    if remaining is not None:
        req["remaining"] = remaining
    if local_done:
        req["local_done"] = True
    req.update(extra)
    return req


def loot_req(item_id, num):
    return {"kind": 1, "type": 29, "itemId": item_id, "num": num, "local_done": None, "remaining": None}


def quest(qid, state, reqs, quest_kill=None, **extra):
    q = {"qid": qid, "state": state, "name": "q%d" % qid, "require": reqs,
         "questKill": quest_kill if quest_kill is not None else [], "kindKnown": True}
    q.update(extra)
    return q


def status(*quests, ready=True):
    return {"ready": ready, "quests": list(quests)}


def target(plan, cid):
    for t in plan["targets"]:
        if t["creatureId"] == cid:
            return t
    raise AssertionError("target %s missing: %r" % (cid, plan))


def by_map(plan, mid):
    for b in plan["byMap"]:
        if b["mapId"] == mid:
            return b
    raise AssertionError("map %s missing: %r" % (mid, plan["byMap"]))


class PlannerTests(unittest.TestCase):
    def test_not_ready_and_bad_structure(self):
        for bad in (None, [], {}, {"ready": False, "reason": "scene", "quests": []}, {"ready": "true", "quests": []}):
            plan = hunt.plan_hunt(bad)
            self.assertFalse(plan["ok"], bad)
            self.assertTrue(plan["reasons"], bad)
            self.assertEqual(plan["targets"], [])
            self.assertEqual(plan["byMap"], [])
            self.assertEqual(plan["readyQids"], [])
            self.assertFalse(plan["allActiveDone"])
        for bad in ({"ready": True}, {"ready": True, "quests": {}}, {"ready": True, "quests": [None]}, {"ready": True, "quests": ["x"]}):
            plan = hunt.plan_hunt(bad)
            self.assertFalse(plan["ok"], bad)
            self.assertTrue(plan["reasons"], bad)

    def test_same_creature_across_tasks_uses_max_not_sum(self):
        a = quest(9001, 103, [kill_req(311, 20, remaining=20)], [{"creatureId": "311", "num": "20"}])
        b = quest(9002, 103, [kill_req(311, 15, remaining=15)], [{"creatureId": "311", "num": "15"}])
        plan = hunt.plan_hunt(status(a, b))
        self.assertTrue(plan["ok"], plan)
        self.assertEqual(plan["activeQids"], [9001, 9002])
        t = target(plan, 311)
        self.assertEqual(t["remaining"], 20)
        self.assertEqual(t["tasks"], [9001, 9002])
        self.assertEqual(t["kind"], "kill")
        self.assertEqual(t["maps"], [{"mapId": 28, "mapName": "云麓山脉"}])
        self.assertTrue(t["remainingKnown"])
        self.assertTrue(t["reliable"])
        self.assertEqual(t["itemIds"], [])
        self.assertEqual(len(plan["targets"]), 1)
        bmap = by_map(plan, 28)
        self.assertEqual(bmap["qids"], [9001, 9002])
        self.assertEqual(len(bmap["creatures"]), 1)
        self.assertEqual(bmap["creatures"][0]["remaining"], 20)
        self.assertEqual(bmap["creatures"][0]["tasks"], [9001, 9002])
        self.assertFalse(bmap["creatures"][0].get("sharedAcrossMaps"))

    def test_different_remaining_updates_max_and_zero_filters_bymap(self):
        a = quest(9001, 103, [kill_req(311, 20, remaining=0, local_done=True)], [{"creatureId": "311", "num": "0"}])
        b = quest(9002, 103, [kill_req(311, 15, remaining=7)], [{"creatureId": "311", "num": "7"}])
        plan = hunt.plan_hunt(status(a, b))
        t = target(plan, 311)
        self.assertEqual(t["remaining"], 7)
        self.assertEqual(t["tasks"], [9001, 9002])
        self.assertEqual(by_map(plan, 28)["creatures"][0]["remaining"], 7)

    def test_same_task_multiple_creatures_split_targets(self):
        reqs = [kill_req(307, 15, remaining=15), kill_req(311, 15, remaining=15)]
        kills = [{"creatureId": "307", "num": "15"}, {"creatureId": "311", "num": "15"}]
        plan = hunt.plan_hunt(status(quest(1485, 103, reqs, kills)))
        self.assertTrue(plan["ok"], plan)
        self.assertEqual([t["creatureId"] for t in plan["targets"]], [307, 311])
        self.assertEqual(target(plan, 307)["remaining"], 15)
        self.assertEqual(target(plan, 311)["remaining"], 15)
        self.assertEqual(target(plan, 307)["tasks"], [1485])
        self.assertEqual(target(plan, 311)["tasks"], [1485])
        self.assertEqual(len(plan["byMap"]), 1)
        b = by_map(plan, 28)
        self.assertEqual(b["mapName"], "云麓山脉")
        self.assertEqual([c["creatureId"] for c in b["creatures"]], [307, 311])
        self.assertEqual(b["qids"], [1485])

    def test_1482_two_creatures_same_map(self):
        reqs = [kill_req(311, 15, remaining=15), kill_req(313, 1, remaining=1)]
        plan = hunt.plan_hunt(status(quest(1482, 103, reqs)))
        self.assertEqual([t["creatureId"] for t in plan["targets"]], [311, 313])
        self.assertEqual(target(plan, 313)["name"], "矮人工头")
        self.assertEqual(by_map(plan, 28)["qids"], [1482])

    def test_collection_maps_to_drop_creatures_with_unreliable_remaining(self):
        plan = hunt.plan_hunt(status(quest(1415, 103, [loot_req(1021, 20)])))
        self.assertTrue(plan["ok"], plan)
        self.assertEqual([t["creatureId"] for t in plan["targets"]], [293])
        t = target(plan, 293)
        self.assertEqual(t["kind"], "loot")
        self.assertEqual(t["itemIds"], [1021])
        self.assertFalse(t["remainingKnown"])
        self.assertFalse(t["reliable"])
        self.assertEqual(t["remaining"], 20)
        self.assertEqual(t["maps"], [{"mapId": 35, "mapName": "冰石雪原"}])
        self.assertIn(1415, plan["activeQids"])
        self.assertEqual(by_map(plan, 35)["qids"], [1415])
        self.assertEqual(by_map(plan, 35)["creatures"][0]["creatureId"], 293)

    def test_1022_maps_to_293_and_1433_to_292(self):
        p1 = hunt.plan_hunt(status(quest(1416, 103, [loot_req(1022, 20)])))
        self.assertEqual([(t["creatureId"], t["itemIds"], t["kind"]) for t in p1["targets"]], [(293, [1022], "loot")])
        p2 = hunt.plan_hunt(status(quest(1433, 103, [loot_req(1023, 20)])))
        self.assertEqual([(t["creatureId"], t["itemIds"], t["kind"]) for t in p2["targets"]], [(292, [1023], "loot")])
        self.assertEqual(target(p2, 292)["name"], "蓝怒雪兽")
        self.assertEqual(target(p2, 292)["maps"], [{"mapId": 35, "mapName": "冰石雪原"}])
        self.assertFalse(target(p2, 292)["remainingKnown"])

    def test_capture_tasks_excluded_from_all_hunting_outputs(self):
        cases = {
            1421: [{"kind": 3, "itemId": 286, "num": 1, "creature": {"id": 286, "name": "蝴蝶"}}],
            1443: [{"kind": 3, "itemId": x, "num": 1} for x in (285, 286, 297, 287)],
            1480: [{"kind": 3, "itemId": 308, "num": 1, "creature": {"id": 308, "name": "麻布老虎"}}],
            1481: [{"kind": 3, "itemId": 310, "num": 1, "creature": {"id": 310, "name": "蚀志鬼草"}}],
            1483: [{"kind": 3, "itemId": 311, "num": 1}, {"kind": 3, "itemId": 307, "num": 1}],
        }
        for state in (103, 104):
            for qid, reqs in cases.items():
                plan = hunt.plan_hunt(status(quest(qid, state, reqs)))
                self.assertTrue(plan["ok"], (qid, plan))
                self.assertEqual(plan["captureQids"], [qid], qid)
                self.assertEqual(plan["targets"], [], qid)
                self.assertEqual(plan["byMap"], [], qid)
                self.assertEqual(plan["readyQids"], [], qid)
                self.assertEqual(plan["activeQids"], [], qid)
                self.assertTrue(plan["allActiveDone"], (qid, state))

    def test_mixed_kill_and_capture_task_excluded_whole(self):
        reqs = [kill_req(311, 15, remaining=15), {"kind": 3, "itemId": 313, "num": 1}]
        plan = hunt.plan_hunt(status(quest(9500, 103, reqs)))
        self.assertTrue(plan["ok"], plan)
        self.assertEqual(plan["captureQids"], [9500])
        self.assertEqual(plan["targets"], [])
        self.assertEqual(plan["byMap"], [])
        self.assertEqual(plan["activeQids"], [])
        self.assertEqual(plan["readyQids"], [])
        self.assertTrue(plan["allActiveDone"])

    def test_mixed_kill_and_capture_state104_not_ready(self):
        reqs = [kill_req(311, 15, remaining=0, local_done=True), {"kind": 3, "itemId": 313, "num": 1}]
        plan = hunt.plan_hunt(status(quest(9501, 104, reqs)))
        self.assertEqual(plan["captureQids"], [9501])
        self.assertEqual(plan["readyQids"], [])
        self.assertEqual(plan["targets"], [])
        self.assertFalse(any(9501 in b["qids"] for b in plan["byMap"]))

    def test_unknown_empty_string_kinds_never_planned(self):
        bad_reqs = [
            [{"kind": None, "itemId": 311, "num": 15}],
            [{"kind": "", "itemId": 311, "num": 15}],
            [{"kind": "2", "itemId": 311, "num": 15}],
            [{"kind": "kill", "itemId": 311, "num": 15}],
            [{"kind": 0, "itemId": 311, "num": 15}],
            [{"kind": 4, "itemId": 311, "num": 15}],
            [{"kind": 9.0, "itemId": 311, "num": 15}],
            [{"kind": True, "itemId": 311, "num": 15}],
            [{"kind": 2, "targetCreatureId": 311, "itemId": 311, "num": 15}, {"kind": "3", "itemId": 311, "num": 1}],
            [{"kind": 2, "targetCreatureId": 311, "itemId": 311, "num": 15}, {"kind": None}],
            [],
            "not-a-list",
        ]
        for reqs in bad_reqs:
            plan = hunt.plan_hunt(status(quest(9600, 103, reqs)))
            self.assertTrue(plan["ok"], (reqs, plan))
            self.assertEqual(plan["targets"], [], reqs)
            self.assertEqual(plan["byMap"], [], reqs)
            self.assertEqual(plan["activeQids"], [], reqs)
            self.assertEqual(plan["unresolved"][0]["qid"], 9600, reqs)
            self.assertEqual(plan["captureQids"], [])
            self.assertTrue(plan["allActiveDone"])

    def test_unknown_kind_flags_in_state104_not_ready(self):
        plan = hunt.plan_hunt(status(quest(9601, 104, [{"kind": "2", "itemId": 311, "num": 15}])))
        self.assertEqual(plan["readyQids"], [])
        self.assertEqual(plan["targets"], [])
        self.assertEqual(plan["unresolved"][0]["qid"], 9601)

    def test_stale_capture_flag_blocks_even_with_kind2(self):
        plan = hunt.plan_hunt(status(quest(9602, 103, [kill_req(311, 1, remaining=1)], captureBlock=True)))
        self.assertEqual(plan["targets"], [])
        self.assertEqual(plan["activeQids"], [])
        self.assertEqual(plan["unresolved"][0]["qid"], 9602)

    def test_ready_state104_only_feeds_readyQids(self):
        plan = hunt.plan_hunt(status(quest(1429, 104, [kill_req(293, 20, remaining=0, local_done=True)])))
        self.assertTrue(plan["ok"], plan)
        self.assertEqual(plan["readyQids"], [1429])
        self.assertEqual(plan["activeQids"], [])
        self.assertEqual(plan["targets"], [])
        self.assertEqual(plan["byMap"], [])
        self.assertTrue(plan["allActiveDone"])

    def test_state103_done_locally_stays_active_until_server_104(self):
        q = quest(1429, 103, [kill_req(293, 20, remaining=0, local_done=True)])
        plan = hunt.plan_hunt(status(q))
        self.assertTrue(plan["ok"], plan)
        self.assertEqual(plan["activeQids"], [1429])
        self.assertEqual(plan["readyQids"], [])
        self.assertEqual([(t["creatureId"], t["remaining"]) for t in plan["targets"]], [(293, 0)])
        self.assertEqual(plan["byMap"], [])
        self.assertFalse(plan["allActiveDone"])
        plan104 = hunt.plan_hunt(status(dict(q, state=104)))
        self.assertEqual(plan104["readyQids"], [1429])
        self.assertEqual(plan104["byMap"], [])
        self.assertTrue(plan104["allActiveDone"])

    def test_empty_active_list_means_all_active_done(self):
        plan = hunt.plan_hunt(status())
        self.assertTrue(plan["ok"])
        self.assertTrue(plan["allActiveDone"])
        self.assertEqual(plan["targets"], [])

    def test_remaining_fallback_to_questkill_and_num(self):
        q = quest(9700, 103, [kill_req(293, 20)], [])
        self.assertEqual(target(hunt.plan_hunt(status(q)), 293)["remaining"], 20)
        q = quest(9700, 103, [kill_req(293, 20)], [{"creatureId": "293", "num": "6"}])
        self.assertEqual(target(hunt.plan_hunt(status(q)), 293)["remaining"], 6)
        q = quest(9700, 103, [kill_req(293, 20, remaining=None)], [{"creatureId": "293", "num": 5}, {"creatureId": "293", "num": 7}])
        self.assertEqual(target(hunt.plan_hunt(status(q)), 293)["remaining"], 12)
        q = quest(9700, 103, [kill_req(293, 20, remaining=None)], [{"creatureId": "293", "num": "bad"}])
        self.assertEqual(target(hunt.plan_hunt(status(q)), 293)["remaining"], 20)
        q = quest(9700, 103, [kill_req(293, 20, remaining=float("nan"))], [{"creatureId": "293", "num": "9"}])
        self.assertEqual(target(hunt.plan_hunt(status(q)), 293)["remaining"], 9)

    def test_missing_creature_id_goes_unresolved(self):
        q = quest(9701, 103, [{"kind": 2, "itemId": None, "num": 5, "remaining": 5}])
        plan = hunt.plan_hunt(status(q))
        self.assertEqual(plan["targets"], [])
        self.assertEqual(plan["unresolved"], [{"qid": 9701, "reason": "missing_creature_id"}])
        self.assertNotIn(9701, plan["activeQids"])
        self.assertEqual(plan["captureQids"], [])

    def test_loot_missing_item_or_source_unresolved(self):
        for reqs, token in (
            ([{"kind": 1, "itemId": None, "num": 2}], "missing_item_id"),
            ([{"kind": 1, "itemId": 999999, "num": 2}], "loot_source_not_found"),
        ):
            plan = hunt.plan_hunt(status(quest(9702, 103, reqs)))
            self.assertEqual(plan["targets"], [], reqs)
            self.assertNotIn(9702, plan["activeQids"])
            self.assertIn(token, plan["unresolved"][0]["reason"], plan)

    def test_local_done_true_with_positive_remaining_is_conflict_not_done(self):
        reqs = [kill_req(311, 15, remaining=5, local_done=True)]
        plan = hunt.plan_hunt(status(quest(9703, 103, reqs)))
        self.assertTrue(plan["ok"], plan)
        t = target(plan, 311)
        self.assertEqual(t["remaining"], 5)
        self.assertEqual(t["tasks"], [9703])
        self.assertEqual(plan["byMap"][0]["mapId"], 28)
        self.assertEqual(plan["byMap"][0]["creatures"][0]["remaining"], 5)
        self.assertIn(9703, plan["activeQids"])
        self.assertEqual(plan["unresolved"], [{"qid": 9703, "reason": "local_done_remaining_conflict", "remaining": 5}])
        self.assertIn({"qid": 9703, "reason": "local_done_remaining_conflict", "remaining": 5}, plan["reasons"])
        self.assertEqual(plan["reasons"], [{"qid": 9703, "reason": "local_done_remaining_conflict", "remaining": 5}])

    def test_local_done_true_with_zero_or_negative_remaining_is_done(self):
        for value in (0, -1):
            reqs = [kill_req(311, 15, remaining=value, local_done=True)]
            plan = hunt.plan_hunt(status(quest(9704, 103, reqs)))
            self.assertTrue(plan["ok"], plan)
            t = target(plan, 311)
            self.assertEqual(t["remaining"], 0, value)
            self.assertEqual(plan["byMap"], [], value)
            self.assertNotIn("local_done_remaining_conflict", str(plan["unresolved"]), value)
            self.assertIn(9704, plan["activeQids"], value)
            self.assertFalse(plan["allActiveDone"], value)

    def test_local_done_conflict_merged_with_another_task_uses_max(self):
        a = quest(9705, 103, [kill_req(311, 15, remaining=5, local_done=True)])
        b = quest(9706, 103, [kill_req(311, 15, remaining=12, local_done=False)])
        plan = hunt.plan_hunt(status(a, b))
        t = target(plan, 311)
        self.assertEqual(t["remaining"], 12)
        self.assertEqual(t["tasks"], [9705, 9706])
        self.assertEqual(by_map(plan, 28)["creatures"][0]["remaining"], 12)
        self.assertIn({"qid": 9705, "reason": "local_done_remaining_conflict", "remaining": 5}, plan["unresolved"])

    def test_loot_invalid_num_keeps_target_with_unknown_remaining_and_diagnostic(self):
        for bad in (None, "abc", float("nan"), float("inf"), -3):
            plan = hunt.plan_hunt(status(quest(9707, 103, [loot_req(1021, bad)])))
            self.assertTrue(plan["ok"], (bad, plan))
            self.assertEqual([(t["creatureId"], t["kind"]) for t in plan["targets"]], [(293, "loot")], bad)
            t = target(plan, 293)
            self.assertIsNone(t["remaining"], bad)
            self.assertFalse(t["remainingKnown"], bad)
            self.assertFalse(t["reliable"], bad)
            self.assertEqual(t["itemIds"], [1021], bad)
            self.assertEqual(plan["byMap"], [], bad)
            self.assertIn(9707, plan["activeQids"], bad)
            self.assertIn({"qid": 9707, "reason": "loot_num_invalid"}, plan["unresolved"], bad)
            self.assertIn({"qid": 9707, "reason": "loot_num_invalid"}, plan["reasons"], bad)
            self.assertEqual(plan["reasons"], [{"qid": 9707, "reason": "loot_num_invalid"}], bad)

    def test_loot_zero_num_not_planned_and_diagnosed(self):
        plan = hunt.plan_hunt(status(quest(9708, 103, [loot_req(1021, 0)])))
        self.assertTrue(plan["ok"], plan)
        self.assertEqual(plan["targets"], [])
        self.assertEqual(plan["byMap"], [])
        self.assertNotIn(9708, plan["activeQids"])
        self.assertIn({"qid": 9708, "reason": "loot_num_zero"}, plan["unresolved"])
        self.assertEqual(plan["reasons"], [{"qid": 9708, "reason": "loot_num_zero"}])
        self.assertTrue(plan["allActiveDone"])

    def test_loot_invalid_without_any_source_is_unresolved_not_crash(self):
        plan = hunt.plan_hunt(status(quest(9709, 103, [loot_req(999999, -1)])))
        self.assertTrue(plan["ok"], plan)
        self.assertEqual(plan["targets"], [])
        self.assertEqual(plan["byMap"], [])
        self.assertNotIn(9709, plan["activeQids"])
        got = [u["reason"] for u in plan["unresolved"] if u["qid"] == 9709]
        self.assertIn("loot_num_invalid", got)
        self.assertIn("loot_source_not_found:item=999999", got)


def raw_ready_with_1417(rem297, rem292, state=103):
    reqs = [
        [1641, 2, 12, 297, 15, None, None, 297, "苍蝇老虎"],
        [1642, 2, 12, 292, 15, None, None, 292, "蓝怒雪兽"],
    ]
    kills = [["297", str(rem297)], ["292", str(rem292)]]
    return {
        "s": "ready",
        "p": [33540, "tester", 5, 3, "0", 79352, 704, 0, 30, 3000, 1800],
        "sc": {"m": 30, "ib": False, "fg": False, "wk": True, "pz": False, "sw": False},
        "qn": 0,
        "q": [[1417, state, "雪兽和老虎", "2", 446, "仙朵拉守卫队长", reqs, kills]],
    }


class DoubleMapTests(unittest.TestCase):
    def test_1417_two_maps_both_bymap_entries_remain_active(self):
        reqs = [kill_req(297, 15, remaining=15), kill_req(292, 15, remaining=15)]
        kills = [{"creatureId": "297", "num": "15"}, {"creatureId": "292", "num": "15"}]
        plan = hunt.plan_hunt(status(quest(1417, 103, reqs, kills)))
        self.assertTrue(plan["ok"], plan)
        self.assertEqual(plan["activeQids"], [1417])
        self.assertEqual(plan["readyQids"], [])
        self.assertEqual(len(plan["targets"]), 2)
        t297, t292 = target(plan, 297), target(plan, 292)
        self.assertEqual((t297["name"], t297["remaining"], t297["tasks"]), ("苍蝇老虎", 15, [1417]))
        self.assertEqual((t292["name"], t292["remaining"], t292["tasks"]), ("蓝怒雪兽", 15, [1417]))
        self.assertEqual(t297["maps"], [{"mapId": 16, "mapName": "玉蜂林"}])
        self.assertEqual(t292["maps"], [{"mapId": 35, "mapName": "冰石雪原"}])
        self.assertEqual([b["mapId"] for b in plan["byMap"]], [16, 35])
        b16, b35 = by_map(plan, 16), by_map(plan, 35)
        self.assertEqual(b16["mapName"], "玉蜂林")
        self.assertEqual(b35["mapName"], "冰石雪原")
        self.assertEqual([(c["creatureId"], c["remaining"], c["tasks"]) for c in b16["creatures"]], [(297, 15, [1417])])
        self.assertEqual([(c["creatureId"], c["remaining"], c["tasks"]) for c in b35["creatures"]], [(292, 15, [1417])])
        self.assertEqual(b16["qids"], [1417])
        self.assertEqual(b35["qids"], [1417])

    def test_1417_only_one_map_left_does_not_complete_task(self):
        reqs = [kill_req(297, 15, remaining=0, local_done=True), kill_req(292, 15, remaining=15)]
        kills = [{"creatureId": "297", "num": "0"}, {"creatureId": "292", "num": "15"}]
        plan = hunt.plan_hunt(status(quest(1417, 103, reqs, kills)))
        self.assertEqual(plan["activeQids"], [1417])
        self.assertEqual(plan["readyQids"], [])
        self.assertEqual([(t["creatureId"], t["remaining"]) for t in plan["targets"]], [(292, 15), (297, 0)])
        self.assertEqual([b["mapId"] for b in plan["byMap"]], [35])
        self.assertEqual([(c["creatureId"], c["tasks"]) for c in by_map(plan, 35)["creatures"]], [(292, [1417])])
        self.assertEqual(by_map(plan, 35)["qids"], [1417])
        self.assertFalse(plan["allActiveDone"])

    def test_1417_only_both_done_and_state104_goes_ready(self):
        done_reqs = [kill_req(297, 15, remaining=0, local_done=True), kill_req(292, 15, remaining=0, local_done=True)]
        plan103 = hunt.plan_hunt(status(quest(1417, 103, done_reqs)))
        self.assertEqual(plan103["readyQids"], [])
        self.assertEqual(plan103["byMap"], [])
        self.assertEqual(plan103["activeQids"], [1417])
        self.assertFalse(plan103["allActiveDone"])
        plan104 = hunt.plan_hunt(status(quest(1417, 104, done_reqs)))
        self.assertEqual(plan104["readyQids"], [1417])
        self.assertEqual(plan104["activeQids"], [])
        self.assertEqual(plan104["byMap"], [])
        self.assertEqual(plan104["targets"], [])
        self.assertTrue(plan104["allActiveDone"])

    def test_1417_raw_normalized_public_surface_still_two_map_targets(self):
        normalized = bh.normalize_status(raw_ready_with_1417(15, 15))
        self.assertTrue(normalized["ready"], normalized)
        self.assertEqual(normalized["quests"][0]["state"], 103)
        self.assertEqual(normalized["quests"][0]["require"][0]["targetCreatureId"], 297)
        self.assertEqual(normalized["quests"][0]["require"][1]["targetCreatureId"], 292)
        self.assertEqual(normalized["quests"][0]["kinds"], [2])
        self.assertEqual(normalized["quests"][0]["kindKnown"], True)
        self.assertEqual([r["remaining"] for r in normalized["quests"][0]["require"]], [15, 15])
        plan = hunt.plan_hunt(normalized)
        self.assertTrue(plan["ok"], plan)
        self.assertEqual(plan["activeQids"], [1417])
        self.assertEqual([(b["mapId"], b["mapName"], b["qids"]) for b in plan["byMap"]],
                         [(16, "玉蜂林", [1417]), (35, "冰石雪原", [1417])])
        normalized_partial = bh.normalize_status(raw_ready_with_1417(0, 15))
        self.assertEqual(normalized_partial["quests"][0]["require"][0]["local_done"], True)
        self.assertEqual([b["mapId"] for b in hunt.plan_hunt(normalized_partial)["byMap"]], [35])
        normalized_done = bh.normalize_status(raw_ready_with_1417(0, 0, state=104))
        self.assertEqual(normalized_done["quests"][0]["decision"], "ready_to_finish")
        plan_done = hunt.plan_hunt(normalized_done)
        self.assertEqual(plan_done["readyQids"], [1417])
        self.assertEqual(plan_done["activeQids"], [])
        self.assertEqual(plan_done["byMap"], [])

    def test_same_family_all_twelve_two_map_tasks(self):
        pairs = {1417: (297, 292), 1418: (285, 290), 1419: (287, 289), 1420: (286, 293),
                 1430: (285, 290), 1434: (297, 293), 1435: (287, 289), 1436: (286, 293),
                 1437: (285, 290), 1440: (297, 292), 1441: (287, 289), 1442: (286, 293)}
        for qid, (a, b) in pairs.items():
            plan = hunt.plan_hunt(status(quest(qid, 103, [kill_req(a, 15, remaining=15), kill_req(b, 15, remaining=15)])))
            self.assertEqual([m["mapId"] for m in plan["byMap"]], [16, 35], qid)
            self.assertEqual(by_map(plan, 16)["qids"], [qid], qid)
            self.assertEqual(by_map(plan, 35)["qids"], [qid], qid)
            self.assertEqual(target(plan, a)["maps"][0]["mapId"], 16, qid)
            self.assertEqual(target(plan, b)["maps"][0]["mapId"], 35, qid)

    def test_shared_task_lists_union_per_map_with_overlap(self):
        q1 = quest(1417, 103, [kill_req(297, 15, remaining=15), kill_req(292, 15, remaining=15)])
        q2 = quest(9002, 103, [kill_req(297, 10, remaining=10)])
        q3 = quest(9003, 103, [kill_req(292, 25, remaining=25)])
        plan = hunt.plan_hunt(status(q1, q2, q3))
        self.assertEqual(target(plan, 297)["remaining"], 15)
        self.assertEqual(target(plan, 297)["tasks"], [1417, 9002])
        self.assertEqual(target(plan, 292)["remaining"], 25)
        self.assertEqual(target(plan, 292)["tasks"], [1417, 9003])
        self.assertEqual(by_map(plan, 16)["qids"], [1417, 9002])
        self.assertEqual(by_map(plan, 35)["qids"], [1417, 9003])
        self.assertEqual(len(plan["targets"]), 2)


class StaticDbTests(unittest.TestCase):
    def test_real_1485_two_targets_same_map(self):
        q = quest(1485, 103, [kill_req(307, 15, remaining=15), kill_req(311, 15, remaining=15)])
        plan = hunt.plan_hunt(status(q))
        self.assertTrue(plan["ok"], plan)
        self.assertEqual([(t["creatureId"], t["name"], t["remaining"], t["tasks"]) for t in plan["targets"]],
                         [(307, "巨峰神子", 15, [1485]), (311, "伐木矮人", 15, [1485])])
        self.assertEqual(plan["byMap"], [{"mapId": 28, "mapName": "云麓山脉", "creatures": [
            {"creatureId": 307, "name": "巨峰神子", "remaining": 15, "tasks": [1485]},
            {"creatureId": 311, "name": "伐木矮人", "remaining": 15, "tasks": [1485]},
        ], "qids": [1485]}])

    def test_real_static_maps_and_loot(self):
        p = hunt.plan_hunt(status(quest(1415, 103, [loot_req(1021, 20)])))
        t = target(p, 293)
        self.assertEqual(t["name"], "獠牙之主")
        self.assertEqual(t["maps"], [{"mapId": 35, "mapName": "冰石雪原"}])
        self.assertEqual(t["kind"], "loot")
        self.assertFalse(t["remainingKnown"])
        for qid, item, cid in ((1416, 1022, 293), (1433, 1023, 292)):
            t = target(hunt.plan_hunt(status(quest(qid, 103, [loot_req(item, 20)]))), cid)
            self.assertEqual(t["maps"], [{"mapId": 35, "mapName": "冰石雪原"}], qid)

    def test_real_multi_map_creature_listed_in_each_map_with_flag(self):
        plan = hunt.plan_hunt(status(quest(9800, 103, [kill_req(316, 5, remaining=5)])))
        t = target(plan, 316)
        self.assertEqual(t["maps"], [{"mapId": 500, "mapName": "大漠宝库一层"}, {"mapId": 501, "mapName": "大漠宝库二层"}])
        self.assertEqual([b["mapId"] for b in plan["byMap"]], [500, 501])
        for mid, name in ((500, "大漠宝库一层"), (501, "大漠宝库二层")):
            b = by_map(plan, mid)
            self.assertEqual(b["mapName"], name)
            self.assertEqual(b["qids"], [9800])
            self.assertEqual(len(b["creatures"]), 1)
            self.assertTrue(b["creatures"][0]["sharedAcrossMaps"])
            self.assertEqual(b["creatures"][0]["tasks"], [9800])

    def test_real_missing_static_creature_still_target_but_not_bymap(self):
        plan = hunt.plan_hunt(status(quest(9801, 103, [kill_req(999999, 3, remaining=3)])))
        self.assertTrue(plan["ok"], plan)
        t = target(plan, 999999)
        self.assertEqual((t["remaining"], t["tasks"], t["maps"]), (3, [9801], []))
        self.assertEqual(plan["byMap"], [])
        self.assertIn("missing_map:999999", plan["reasons"])
        self.assertIn("missing_creature_name:999999", plan["reasons"])
        self.assertNotIn(9801, plan["readyQids"])
        self.assertIn(9801, plan["activeQids"])

    def test_npc_delivery_info(self):
        self.assertEqual(hunt.npc_delivery_info(295), {"npcId": 295, "name": "精灵治安官", "mapId": 10, "x": 903, "y": 837})
        self.assertEqual(hunt.npc_delivery_info(446), {"npcId": 446, "name": "仙朵拉守卫队长", "mapId": 31, "x": 3535, "y": 1801})
        self.assertEqual(hunt.npc_delivery_info("295")["mapId"], 10)
        self.assertIsNone(hunt.npc_delivery_info(999999))
        self.assertIsNone(hunt.npc_delivery_info(None))
        self.assertIsNone(hunt.npc_delivery_info("bad"))

    def test_missing_db_does_not_throw(self):
        plan = hunt.plan_hunt({"ready": True, "quests": []}, db_path="Z:/definitely/missing/db.sqlite")
        self.assertFalse(plan["ok"])
        self.assertIn("db_error", plan["reasons"][0])
        self.assertIsNone(hunt.npc_delivery_info(295, db_path="Z:/definitely/missing/db.sqlite"))

    def test_hunt_summary_for_log(self):
        plan = hunt.plan_hunt(status(quest(1485, 103, [kill_req(307, 15, remaining=15), kill_req(311, 15, remaining=15)])))
        summary = hunt.hunt_summary_for_log(plan)
        self.assertTrue(summary["ok"])
        self.assertEqual(summary["activeQids"], [1485])
        self.assertEqual(summary["byMap"][0]["mapId"], 28)
        self.assertEqual(summary["byMap"][0]["qids"], [1485])
        self.assertEqual(hunt.hunt_summary_for_log(None)["ok"], False)


class TempDbTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="hunt0172-")
        self.path = Path(self.tmp.name) / "fixture.sqlite"

    def tearDown(self):
        self.tmp.cleanup()

    def make_db(self, loot_rows=()):
        conn = sqlite3.connect(self.path)
        conn.executescript("""
            CREATE TABLE creature(id TEXT, name TEXT);
            CREATE TABLE map_creature(id TEXT, mid TEXT, cid TEXT);
            CREATE TABLE map(id TEXT, name TEXT);
            CREATE TABLE creature_loot(id TEXT, cid TEXT, type TEXT, itemId TEXT, rate TEXT, quality TEXT, qid TEXT);
            CREATE TABLE npc(id TEXT, name TEXT, posMapId TEXT, posX TEXT, posY TEXT);
        """)
        conn.executemany("INSERT INTO creature VALUES (?,?)", [("1", "测试怪"), ("2", "缺图怪")])
        conn.executemany("INSERT INTO map_creature VALUES (?,?,?)", [("1", "70", "1"), ("2", "71", "2")])
        conn.execute("INSERT INTO map VALUES ('70','测试地图')")
        conn.executemany("INSERT INTO creature_loot VALUES (?,?,?,?,?,?,?)", list(loot_rows))
        conn.commit()
        conn.close()

    def test_qid_preferred_even_if_item_has_multiple_sources(self):
        self.make_db([
            ("1", "1", "29", "500", "100", "0", "1234"),
            ("2", "2", "29", "500", "100", "0", "9999"),
        ])
        plan = hunt.plan_hunt(status(quest(1234, 103, [loot_req(500, 4)])), db_path=self.path)
        self.assertEqual([t["creatureId"] for t in plan["targets"]], [1])
        self.assertEqual(by_map(plan, 70)["qids"], [1234])

    def test_item_fallback_when_qid_has_no_rows(self):
        self.make_db([
            ("1", "1", "29", "500", "100", "0", "1234"),
            ("2", "2", "29", "500", "100", "0", "9999"),
        ])
        plan = hunt.plan_hunt(status(quest(7777, 103, [loot_req(500, 4)])), db_path=self.path)
        self.assertEqual([(t["creatureId"], t["kind"]) for t in plan["targets"]], [(1, "loot"), (2, "loot")])
        self.assertEqual([t["itemIds"] for t in plan["targets"]], [[500], [500]])
        for t in plan["targets"]:
            self.assertFalse(t["remainingKnown"])
            self.assertEqual(t["tasks"], [7777])

    def test_qid_priority_does_not_add_other_item_sources(self):
        self.make_db([
            ("1", "1", "29", "501", "100", "0", "1234"),
            ("2", "2", "29", "500", "100", "0", "-1"),
            ("3", "1", "29", "500", "100", "0", "-1"),
        ])
        plan = hunt.plan_hunt(status(quest(1234, 103, [loot_req(500, 4)])), db_path=self.path)
        # Any row with qid=1234 wins; itemId rows are not merged into it.
        self.assertEqual([t["creatureId"] for t in plan["targets"]], [1])

    def test_mixed_kill_and_loot_same_creature_marks_mixed(self):
        self.make_db([("1", "1", "29", "500", "100", "0", "1234")])
        reqs = [kill_req(1, 3, remaining=3), loot_req(500, 7)]
        plan = hunt.plan_hunt(status(quest(1234, 103, reqs)), db_path=self.path)
        self.assertEqual(len(plan["targets"]), 1)
        t = plan["targets"][0]
        self.assertEqual(t["kind"], "mixed")
        self.assertEqual(t["remaining"], 7)  # max of kill 3 and loot reference num 7
        self.assertEqual(t["itemIds"], [500])
        self.assertFalse(t["remainingKnown"])
        self.assertEqual(t["maps"], [{"mapId": 70, "mapName": "测试地图"}])

    def test_missing_map_row_is_diagnostic_not_crash(self):
        self.make_db([])
        plan = hunt.plan_hunt(status(quest(1234, 103, [kill_req(2, 5, remaining=5)])), db_path=self.path)
        self.assertTrue(plan["ok"], plan)
        t = target(plan, 2)
        self.assertEqual(t["maps"], [])
        self.assertEqual(plan["byMap"], [])
        self.assertIn("missing_map_row:71", plan["reasons"])
        self.assertIn(1234, plan["activeQids"])

    def test_npc_param_override_uses_temp_db(self):
        self.make_db([])
        conn = sqlite3.connect(self.path)
        conn.execute("INSERT INTO npc VALUES ('900','测试NPC','70','12.5','34')")
        conn.commit()
        conn.close()
        self.assertEqual(hunt.npc_delivery_info(900, db_path=self.path), {"npcId": 900, "name": "测试NPC", "mapId": 70, "x": 12.5, "y": 34})


class TemplateTests(unittest.TestCase):
    def setUp(self):
        self.path = KIT / "js" / "moli_q0172_huntstate.js"
        self.raw = self.path.read_bytes()
        self.src = self.raw.decode("ascii")

    def test_ascii_and_size_budget_with_cmd(self):
        self.assertTrue(all(b < 128 for b in self.raw))
        self.assertLess(len(self.raw), 6144)
        cmd = {"op": "autostate", "nonce": "n" + "0" * 12, "id": "a" + "1" * 10}
        code = self.src.replace("__MOLI_CMD__", json.dumps(cmd, separators=(",", ":")))
        self.assertLess(len(code.encode("utf-8")), 6144)

    def test_declares_only_autostate_and_readonly_markers(self):
        self.assertIn("autostate", self.src)
        self.assertIn('C.op!=="autostate"', self.src)
        self.assertIn("ScreenManager", self.src)
        self.assertIn("__moli0172", self.src)
        for field in ("autoKnown", "autoShown", "autoPlayed", "inBattle", "fighting", "mapId", "templateId", "taskSweep", "hp", "posX", "posY"):
            self.assertIn(field, self.src, field)

    def test_captures_active_instance_from_lifecycle_methods_and_no_active_getter_reason(self):
        self.assertNotIn("startAuto", self.src)
        self.assertNotIn("stopAuto", self.src)
        for name in ("place", "show", "popup", "overlay", "closePopups"):
            self.assertIn('"%s"' % name, self.src, name)
        self.assertIn("no_active_getter", self.src)
        self.assertIn("f.apply(this,arguments)", self.src)
        self.assertIn("__probeSM", self.src)
        self.assertIn("function I(v)", self.src)
        self.assertIn("function K(v)", self.src)
        self.assertIn("hp:po&&K(p.currentHp)?+p.currentHp:null", self.src)
        self.assertIn("posX:po&&K(p.posX)?+p.posX:null", self.src)
        self.assertIn("posY:po&&K(p.posY)?+p.posY:null", self.src)
        self.assertIn("mapId:I(a.mapId)", self.src)
        self.assertIn("templateId:I(a.templateId)", self.src)
        self.assertIn("Math.floor(v)===v", self.src)
        self.assertIn("autoKnown:ao", self.src)
        self.assertIn("auto:ao?q.auto:null", self.src)
        self.assertIn("autoShown:qo&&typeof q.shown===\"boolean\"?q.shown:null", self.src)
        self.assertIn("autoPlayed:qo&&typeof q.played===\"number\"&&isFinite(q.played)?q.played:null", self.src)
        self.assertIn("inBattle:typeof a.inBattle===\"boolean\"?a.inBattle:null", self.src)
        self.assertIn("fighting:bo&&typeof a.battle.fighting===\"boolean\"?a.battle.fighting:null", self.src)
        self.assertIn("taskSweep:typeof g.player.taskSweep===\"boolean\"?g.player.taskSweep:null", self.src)

    def test_no_write_or_combat_calls(self):
        forbidden = (
            "startAuto", "stopAuto", "g.ask", "net.call", "net.notify", "Core.ask", "Core.send",
            ".useTransport", ".useItemGold", ".useItem", "round.pressUnit", "battle.start",
            ".moveTo", ".walkTo", ".click(", ".clicker.click", ".pressAuto", ".useTransportGroup",
            "jsb.fileUtils.writeStringToFile" ,
        )
        for word in forbidden:
            # writeStringToFile is only allowed for the transport result envelope W(); check it is not given game state.
            if word == "jsb.fileUtils.writeStringToFile":
                self.assertEqual(self.src.count(word), 1)
                self.assertIn('JSON.stringify(O)', self.src)
                continue
            self.assertNotIn(word, self.src, word)
        self.assertEqual(self.src.count("og.call(this)"), 1)
        without_getter_forward = self.src.replace("og.call(this)", "")
        self.assertNotRegex(without_getter_forward, r"\.send\s*\(|\.notify\s*\(|\.call\s*\(|\.ask\s*\(")

    def test_no_forbidden_direct_mutation_tokens(self):
        for word in ("startAuto(", "stopAuto(", "beginAuto", "sendPacket", "useItemByTemplate"):
            self.assertNotIn(word, self.src)


class FakeTemplateTransport:
    def __init__(self, reply):
        self.reply = reply
        self.template_calls = []
        self.invoke_calls = []

    def _invoke_with_template(self, path, cmd, poll_timeout=None, allow_pending=False):
        self.template_calls.append((str(path), dict(cmd), poll_timeout))
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply

    def invoke(self, cmd, poll_timeout=None, allow_pending=False):
        self.invoke_calls.append(dict(cmd))
        return self.reply


class FakeInvokeOnly:
    def __init__(self, reply):
        self.reply = reply
        self.calls = []

    def invoke(self, cmd, poll_timeout=None, allow_pending=False):
        self.calls.append((dict(cmd), poll_timeout))
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


class ReadAutoStateTests(unittest.TestCase):
    def test_prefers_template_invoke_and_returns_observed_state(self):
        reply = {"s": "ok", "auto": True, "autoShown": False, "autoPlayed": 3, "autoKnown": True,
                 "inBattle": True, "fighting": True, "mapId": 35, "templateId": 35,
                 "taskSweep": False, "hp": "83014", "posX": 100, "posY": 200}
        tr = FakeTemplateTransport(reply)
        out = hunt.read_auto_state(tr)
        self.assertEqual(out, reply)
        self.assertEqual(len(tr.template_calls), 1)
        path, cmd, timeout = tr.template_calls[0]
        self.assertEqual(path, str(hunt.TEMPLATE_PATH))
        self.assertEqual(cmd, {"op": "autostate"})
        self.assertEqual(timeout, 0)
        self.assertEqual(tr.invoke_calls, [])

    def test_falls_back_to_invoke_when_only_invoke_exists(self):
        reply = {"s": "ok", "auto": False, "autoKnown": True}
        tr = FakeInvokeOnly(reply)
        self.assertEqual(hunt.read_auto_state(tr), reply)
        self.assertEqual(len(tr.calls), 1)
        cmd, timeout = tr.calls[0]
        self.assertEqual(cmd, {"op": "autostate"})
        self.assertEqual(timeout, 0)

    def test_non_ready_values_are_passed_through_not_success(self):
        for reply in ({"s": "unknown", "r": "no_mc"}, {"s": "unknown", "r": "not_world"}, {"s": "unknown", "r": "op"},
                      {"s": "unknown", "r": "no_active_getter"}):
            self.assertEqual(hunt.read_auto_state(FakeTemplateTransport(reply)), reply)

    def test_ok_result_keeps_none_and_false_distinct(self):
        tr = FakeTemplateTransport({"s": "ok", "autoKnown": False, "auto": None, "autoShown": None,
                                    "autoPlayed": None, "inBattle": None, "fighting": None,
                                    "taskSweep": None, "mapId": None, "templateId": None,
                                    "hp": None, "posX": None, "posY": None})
        out = hunt.read_auto_state(tr)
        for key in ("auto", "autoShown", "autoPlayed", "inBattle", "fighting", "taskSweep", "mapId", "templateId", "hp", "posX", "posY"):
            self.assertIsNone(out[key], key)
        self.assertIs(out["autoKnown"], False)
        self.assertNotIn("startAuto", str(out))
        doc = hunt.read_auto_state.__doc__ or ""
        self.assertIn("autoKnown", doc)
        self.assertIn("MUST require", doc)
        self.assertIn("null", doc.lower())
        self.assertIn("startAuto", doc)
        self.assertIn("stopAuto", doc)
        self.assertIn("None and False", doc)

    def test_via_invoke_only_preserves_none_values(self):
        out = hunt.read_auto_state(FakeInvokeOnly({"s": "ok", "auto": None, "autoKnown": False, "fighting": None}))
        self.assertIsNone(out["auto"])
        self.assertIsNone(out["fighting"])
        self.assertIs(out["autoKnown"], False)

    def test_exception_becomes_error_dict(self):
        out = hunt.read_auto_state(FakeTemplateTransport(RuntimeError("transport down")))
        self.assertEqual(out["s"], "error")
        self.assertIn("transport down", out["e"])
        out2 = hunt.read_auto_state(FakeInvokeOnly(ValueError("boom")))
        self.assertEqual(out2["s"], "error")
        self.assertIn("boom", out2["e"])

    def test_bad_transport_or_non_dict_result_is_error_not_throw(self):
        self.assertEqual(hunt.read_auto_state(object())["s"], "error")
        self.assertEqual(hunt.read_auto_state(FakeInvokeOnly(None))["s"], "error")
        self.assertEqual(hunt.read_auto_state(FakeTemplateTransport("oops"))["s"], "error")

    def test_custom_template_path_is_forwarded(self):
        tr = FakeTemplateTransport({"s": "ok"})
        hunt.read_auto_state(tr, template_path="X:/custom/tpl.js")
        self.assertEqual(tr.template_calls[0][0], "X:/custom/tpl.js")


NODE_HARNESS = r"""

const fs=require('fs'), vm=require('vm');
const template=fs.readFileSync(process.argv[1],'utf8');
const LIFECYCLE=['place','show','popup','overlay','closePopups'];
const context=vm.createContext({templateText:template, LIFECYCLE:LIFECYCLE, out:{}, report:{}, trace:[], written:[]});
vm.runInContext(String.raw`
globalThis.jsb={fileUtils:{getWritablePath:function(){return 'mem://';},writeStringToFile:function(text,path){written.push({text:text,path:path});}}};
function makeEnv(world, opts){
  opts=opts||{};
  trace.length=0; written.length=0;
  delete globalThis.__moli0172; delete globalThis.__probeSM; delete globalThis.System;
  class ScreenManager{
    constructor(){this.current=world;}
    get active(){trace.push({kind:'active',self:this,args:[]});return this.current;}
  }
  var originalGetter=Object.getOwnPropertyDescriptor(ScreenManager.prototype,'active').get;
  var originalMethods={};
  if(opts.noLifecycle!==true){
    for(var i=0;i<LIFECYCLE.length;i++){
      (function(name){
        originalMethods[name]=function(){
          var args=Array.prototype.slice.call(arguments);
          trace.push({kind:name,self:this,args:args});
          return {tag:name,self:this,args:args};
        };
        ScreenManager.prototype[name]=originalMethods[name];
      })(LIFECYCLE[i]);
    }
  }
  var inst=new ScreenManager();
  if(opts.noSystem!==true){
    globalThis.System={get:function(name){return opts.missingModule?null:{ScreenManager:ScreenManager};}};
  }
  if(opts.probeSM===true) globalThis.__probeSM={inst:inst};
  function run(cmd){
    var code=templateText.replace('__MOLI_CMD__',JSON.stringify(cmd||{op:'autostate',nonce:'n1'}));
    var ret=eval(code);
    if(opts.noWarmup!==true && opts.noSystem!==true){ try{ inst.active; }catch(e){} }
    var last=written[written.length-1];
    if(!last)throw new Error('template did not write envelope');
    var envelope=JSON.parse(last.text);
    var retry=null;
    if(opts.warmupAfter!==false && opts.noWarmup!==true && opts.noSystem!==true && envelope.v && envelope.v.s==='unknown' && envelope.v.r==='no_active_getter'){
      var code2=templateText.replace('__MOLI_CMD__',JSON.stringify(cmd||{op:'autostate',nonce:'n1'}));
      var ret2=eval(code2);
      var last2=written[written.length-1];
      var envelope2=JSON.parse(last2.text);
      retry={ret:ret2,envelope:envelope2,v:envelope2.v};
    }
    var effective = retry || {ret:ret,envelope:envelope,v:envelope.v};
    return {ret:effective.ret,envelope:effective.envelope,v:effective.v,firstEnvelope:envelope,firstV:envelope.v,retry:retry};
  }
  return {proto:ScreenManager.prototype,inst:inst,trace:trace,written:written,originalGetter:originalGetter,originalMethods:originalMethods,run:run};
}
function makeWorld(over){
  over=over||{};
  if(over.minimal===true){return {name:'world',game:{player:{}}};}
  var has=function(k){return Object.prototype.hasOwnProperty.call(over,k);};
  var data=over.dataPresent===false?undefined:(has('data')?over.data:{currentHp:'83014',posX:'3000',posY:'1800'});
  var g={player:{taskSweep:has('taskSweep')?over.taskSweep:false,data:data}};
  if(over.autoPresent===true)g.auto=over.auto;
  var a={name:has('name')?over.name:'world',game:g};
  a.inBattle=has('inBattle')?over.inBattle:false;
  a.mapId=has('mapId')?over.mapId:31;
  a.templateId=has('templateId')?over.templateId:31;
  if(over.noBattle!==true)a.battle=has('battle')?over.battle:{fighting:false};
  return a;
}
function observe(over,opts){
  var env=makeEnv(makeWorld(over||{}),opts||{});
  var r=env.run({op:'autostate',nonce:'n1'});
  return {v:r.v,envelope:r.envelope,ret:r.ret};
}
out.autoMissing=observe({});
out.autoNull=observe({autoPresent:true,auto:null});
out.autoFalse=observe({autoPresent:true,auto:{auto:false,shown:false,played:0}});
out.autoTrue=observe({autoPresent:true,auto:{auto:true,shown:true,played:12}});
out.autoTruePanelOff=observe({autoPresent:true,auto:{auto:true,shown:false,played:0}});
out.autoStringTrue=observe({autoPresent:true,auto:{auto:'true',shown:'true',played:'7'}});
out.autoMixedInvalid=observe({autoPresent:true,auto:{auto:true,shown:1,played:'4'}});
out.full=observe({autoPresent:true,auto:{auto:true,shown:false,played:3},inBattle:true,battle:{fighting:true},mapId:35,templateId:35,taskSweep:false,data:{currentHp:'83014',posX:'3000',posY:'1800'}});
out.unknownTypes=observe({taskSweep:'true',inBattle:'true',battle:{fighting:'true'},mapId:'31',templateId:31.5,data:{currentHp:'abc',posX:'',posY:'Infinity'}});
out.unknownTypes2=observe({autoPresent:true,auto:{auto:1,shown:0,played:NaN},taskSweep:1,inBattle:0,battle:{fighting:0},mapId:true,templateId:'35',data:{currentHp:true,posX:'   ',posY:'NaN'}});
out.absentContainers={v:makeEnv(makeWorld({autoPresent:true,auto:{auto:false,shown:false,played:0},noBattle:true,dataPresent:false,taskSweep:undefined})).run({op:'autostate',nonce:'n1'}).v};
out.minimal=observe({minimal:true});
out.nullBattle=observe({battle:null,data:{currentHp:null,posX:null,posY:null}});
var invEnv=makeEnv(makeWorld({autoPresent:true,auto:{auto:true,shown:true,played:1},mapId:NaN,templateId:Infinity,data:{currentHp:NaN,posX:Infinity,posY:-Infinity}}));
var invRun=invEnv.run({op:'autostate',nonce:'n1'});
out.invalidNumbers={v:invRun.v,explicitNull:{mapId:invRun.v.mapId===null,templateId:invRun.v.templateId===null,hp:invRun.v.hp===null,posX:invRun.v.posX===null,posY:invRun.v.posY===null}};
out.floatIds=makeEnv(makeWorld({mapId:31.5,templateId:-0.5})).run({op:'autostate',nonce:'n1'}).v;
var env=makeEnv(makeWorld({autoPresent:true,auto:{auto:false,shown:false,played:0}}),{noWarmup:true});
var first=env.run({op:'autostate',nonce:'n1'});
var wrappedGet=Object.getOwnPropertyDescriptor(env.proto,'active').get;
var wrappedShow=env.proto.show;
var returns=[];
for(var i=0;i<LIFECYCLE.length;i++){
  var name=LIFECYCLE[i], before=env.trace.length;
  var ret=env.inst[name](7,'x',{k:1});
  var last=env.trace[env.trace.length-1];
  returns.push({name:name,tag:ret.tag,sameSelf:ret.self===env.inst,arg0:ret.args[0],arg1:ret.args[1],arg2:ret.args[2].k,
    countInc:env.trace.length-before,traceKind:last.kind,traceSelf:last.self===env.inst,
    traceArgs:last.args[0]===7&&last.args[1]==='x'&&last.args[2].k===1});
}
var second=env.run({op:'autostate',nonce:'n1'});
var got=env.inst.active;
var lastTrace=env.trace[env.trace.length-1];
var third=env.run({op:'autostate',nonce:'n1'});
var wrappedGet2=Object.getOwnPropertyDescriptor(env.proto,'active').get;
out.lifecycle={first:first.v,returns:returns,second:second.v,third:third.v,
  getterWrapped:wrappedGet!==env.originalGetter&&wrappedGet.__moli0172===true,
  showWrapped:wrappedShow!==env.originalMethods.show&&wrappedShow.__moli0172===true,
  sameShowRef:env.proto.show===wrappedShow,sameGetRef:wrappedGet2===wrappedGet,
  getterReturn:got===env.inst.current,getterTraceKind:lastTrace.kind,getterTraceSelf:lastTrace.self===env.inst};
var getterEnv=makeEnv(makeWorld({}),{noLifecycle:true,noWarmup:true});
var gFirst=getterEnv.run({op:'autostate',nonce:'n1'});
var gGot=getterEnv.inst.active;
var gSecond=getterEnv.run({op:'autostate',nonce:'n1'});
out.getterOnly={first:gFirst.v,returned:gGot===getterEnv.inst.current,second:gSecond.v};
out.noSystem={v:observe({}, {noSystem:true}).v};
out.probeOnly={v:observe({}, {noSystem:true,probeSM:true}).v};
out.probeWithSystem={v:observe({}, {probeSM:true}).v};
out.missingModule={v:observe({}, {missingModule:true}).v};
out.missingModuleProbe={v:observe({}, {missingModule:true,probeSM:true}).v};
var wrongEnv=makeEnv(makeWorld({}));
out.wrongOp={v:wrongEnv.run({op:'startAuto',nonce:'n1'}).v};
out.echoCheck={hasStartWord:Object.keys(out).some(function(k){return JSON.stringify(out[k]).indexOf('startAuto')>=0;})};`, context, {timeout:5000});
process.stdout.write(JSON.stringify(context.out));
"""


class TemplateRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        node = shutil.which("node")
        if not node:
            raise unittest.SkipTest("node not available for offline VM template tests")
        proc = subprocess.run(
            [node, "-e", NODE_HARNESS, str(KIT / "js" / "moli_q0172_huntstate.js")],
            capture_output=True, text=True, encoding="utf-8", timeout=20,
        )
        if proc.returncode != 0:
            raise AssertionError("node harness failed: " + proc.stderr[-1200:])
        cls.results = json.loads(proc.stdout)

    def test_auto_tristate_and_unknown_types_are_null(self):
        r = self.results
        v = r["autoMissing"]["v"]
        self.assertEqual(v["s"], "ok")
        self.assertIs(v["autoKnown"], False)
        self.assertIsNone(v["auto"])
        self.assertIsNone(v["autoShown"])
        self.assertIsNone(v["autoPlayed"])
        self.assertIsNone(r["autoNull"]["v"]["auto"])
        self.assertIs(r["autoNull"]["v"]["autoKnown"], False)
        v = r["autoFalse"]["v"]
        self.assertIs(v["autoKnown"], True)
        self.assertIs(v["auto"], False)
        self.assertIs(v["autoShown"], False)
        self.assertEqual(v["autoPlayed"], 0)
        self.assertNotIsInstance(v["autoPlayed"], bool)
        v = r["autoTrue"]["v"]
        self.assertIs(v["autoKnown"], True)
        self.assertIs(v["auto"], True)
        self.assertIs(v["autoShown"], True)
        self.assertEqual(v["autoPlayed"], 12)
        self.assertNotIsInstance(v["autoPlayed"], bool)
        v = r["autoTruePanelOff"]["v"]
        self.assertIs(v["autoKnown"], True)
        self.assertIs(v["auto"], True)
        self.assertIs(v["autoShown"], False)
        self.assertEqual(v["autoPlayed"], 0)
        for key in ("autoStringTrue", "unknownTypes2"):
            v = r[key]["v"]
            self.assertEqual(v["s"], "ok", key)
            self.assertIs(v["autoKnown"], False, key)
            self.assertIsNone(v["auto"], key)
            self.assertIsNone(v["autoShown"], key)
            self.assertIsNone(v["autoPlayed"], key)
        v = r["autoMixedInvalid"]["v"]
        self.assertIs(v["autoKnown"], True)
        self.assertIs(v["auto"], True)
        self.assertIsNone(v["autoShown"])
        self.assertIsNone(v["autoPlayed"])

    def test_valid_fields_typed_and_numeric_strings_converted(self):
        v = self.results["full"]["v"]
        self.assertEqual(v, {
            "s": "ok", "auto": True, "autoShown": False, "autoPlayed": 3, "autoKnown": True,
            "inBattle": True, "fighting": True, "mapId": 35, "templateId": 35,
            "taskSweep": False, "hp": 83014, "posX": 3000, "posY": 1800,
        })
        self.assertIs(type(v["hp"]), int)
        self.assertIs(type(v["posX"]), int)
        self.assertIs(type(v["posY"]), int)
        self.assertIs(type(v["taskSweep"]), bool)

    def test_absent_or_wrong_typed_fields_become_null(self):
        r = self.results
        for key in ("unknownTypes", "unknownTypes2", "minimal"):
            v = r[key]["v"]
            self.assertEqual(v["s"], "ok", key)
            self.assertIs(v["autoKnown"], False, key)
            for field in ("auto", "autoShown", "autoPlayed", "inBattle", "fighting", "mapId", "templateId", "taskSweep", "hp", "posX", "posY"):
                self.assertIsNone(v[field], "%s.%s=%r" % (key, field, v[field]))
        v = r["minimal"]["v"]
        self.assertEqual(set(v.keys()), {"s", "auto", "autoShown", "autoPlayed", "autoKnown", "inBattle", "fighting", "mapId", "templateId", "taskSweep", "hp", "posX", "posY"})
        v = r["absentContainers"]["v"]
        self.assertEqual(v["s"], "ok")
        self.assertIs(v["autoKnown"], True)
        self.assertIs(v["auto"], False)
        self.assertIs(v["inBattle"], False)
        self.assertEqual(v["mapId"], 31)
        self.assertEqual(v["templateId"], 31)
        self.assertIs(v["autoShown"], False)
        self.assertEqual(v["autoPlayed"], 0)
        for field in ("fighting", "taskSweep", "hp", "posX", "posY"):
            self.assertIsNone(v[field], field)
        v = r["nullBattle"]["v"]
        self.assertEqual(v["s"], "ok")
        self.assertIsNone(v["fighting"])
        for field in ("auto", "autoShown", "autoPlayed", "hp", "posX", "posY"):
            self.assertIsNone(v[field], field)
        self.assertIsNone(v["fighting"])
        v = r["floatIds"]
        self.assertEqual(v["s"], "ok")
        self.assertIsNone(v["mapId"])
        self.assertIsNone(v["templateId"])
        self.assertIs(v["inBattle"], False)
        self.assertIs(v["fighting"], False)
        self.assertIs(v["autoKnown"], False)
        self.assertIs(v["taskSweep"], False)

    def test_invalid_numbers_become_explicit_null(self):
        r = self.results["invalidNumbers"]
        self.assertTrue(all(r["explicitNull"].values()), r["explicitNull"])
        for field in ("mapId", "templateId", "hp", "posX", "posY"):
            self.assertIsNone(r["v"][field], field)
        self.assertIs(r["v"]["autoKnown"], True)
        self.assertIs(r["v"]["auto"], True)

    def test_lifecycle_methods_capture_and_forward_without_double_wrap(self):
        r = self.results["lifecycle"]
        self.assertEqual(r["first"]["s"], "unknown")
        self.assertEqual(r["first"]["r"], "no_active_getter")
        self.assertTrue(r["getterWrapped"])
        self.assertTrue(r["showWrapped"])
        self.assertTrue(r["sameShowRef"])
        self.assertTrue(r["sameGetRef"])
        self.assertTrue(r["getterReturn"])
        self.assertEqual(r["getterTraceKind"], "active")
        self.assertTrue(r["getterTraceSelf"])
        names = ["place", "show", "popup", "overlay", "closePopups"]
        self.assertEqual([x["name"] for x in r["returns"]], names)
        for item in r["returns"]:
            self.assertEqual(item["tag"], item["name"])
            self.assertTrue(item["sameSelf"], item["name"])
            self.assertEqual((item["arg0"], item["arg1"], item["arg2"]), (7, "x", 1), item["name"])
            self.assertEqual(item["countInc"], 1, item["name"])
            self.assertEqual(item["traceKind"], item["name"])
            self.assertTrue(item["traceSelf"], item["name"])
            self.assertTrue(item["traceArgs"], item["name"])
        for key in ("second", "third"):
            self.assertEqual(r[key]["s"], "ok", key)
            self.assertIs(r[key]["autoKnown"], True, key)
            self.assertIs(r[key]["auto"], False, key)
            self.assertEqual(r[key]["mapId"], 31, key)

    def test_getter_capture_and_probe_fallback_and_unknown_reasons(self):
        r = self.results
        self.assertEqual(r["getterOnly"]["first"]["s"], "unknown")
        self.assertEqual(r["getterOnly"]["first"]["r"], "no_active_getter")
        self.assertTrue(r["getterOnly"]["returned"])
        self.assertEqual(r["getterOnly"]["second"]["s"], "ok")
        self.assertEqual(r["getterOnly"]["second"]["mapId"], 31)
        for key in ("probeOnly", "probeWithSystem", "missingModuleProbe"):
            self.assertEqual(r[key]["v"]["s"], "ok", key)
            self.assertIs(r[key]["v"]["autoKnown"], False, key)
            self.assertIsNone(r[key]["v"]["auto"], key)
            self.assertIs(r[key]["v"]["inBattle"], False, key)
        for key in ("noSystem", "missingModule"):
            self.assertEqual(r[key]["v"]["s"], "unknown", key)
            self.assertEqual(r[key]["v"]["r"], "no_mc", key)
        self.assertEqual(r["wrongOp"]["v"], {"s": "unknown", "r": "op"})
        self.assertFalse(r["echoCheck"]["hasStartWord"])

    def test_unknown_template_result_is_passed_through_python_unchanged(self):
        reply = self.results["noSystem"]["v"]
        self.assertEqual(hunt.read_auto_state(FakeTemplateTransport(reply)), {"s": "unknown", "r": "no_mc"})
        reply = {"s": "unknown", "r": "no_active_getter"}
        self.assertEqual(hunt.read_auto_state(FakeInvokeOnly(reply)), reply)
        reply = self.results["autoMissing"]["v"]
        self.assertEqual(hunt.read_auto_state(FakeTemplateTransport(reply)), reply)
        self.assertIsNone(reply["auto"])


if __name__ == "__main__":
    unittest.main()
