# -*- coding: utf-8 -*-
"""Offline tests for the 0.17.2 free-teleport adapter (no Frida, no game)."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parents[1]
KIT = TESTS.parent if (TESTS.parent / "bounty_host.py").is_file() else ROOT / "mcgame-kit"
sys.path.insert(0, str(KIT))
import bounty_0172 as a172  # noqa: E402


class ParseLinkTests(unittest.TestCase):
    def test_basic_link(self):
        p = a172.parse_ma_link("[@MA|9|东玄城]")
        self.assertEqual(p["mapId"], 9)
        self.assertEqual(p["mapName"], "东玄城")

    def test_extended_link_with_trailing_fields(self):
        p = a172.parse_ma_link("[@MA|31|仙朵拉城|0|0|0]")
        self.assertEqual(p["mapId"], 31)

    def test_rejects_garbage(self):
        for bad in ("", "hello", "[@MA|abc|x]", "[@MA|-1|x]", "[@N|1|x]", None):
            self.assertIsNone(a172.parse_ma_link(bad), bad)

    def test_live_example_maps(self):
        self.assertEqual(a172.parse_ma_link("[@MA|31|仙朵拉城]")["mapId"], 31)


class TransportTemplateSafetyTests(unittest.TestCase):
    def setUp(self):
        self.raw = (KIT / "js" / "moli_q0172_transport.js").read_bytes()
        self.src = self.raw.decode("utf-8")

    def test_size_ascii_budget(self):
        self.assertLess(len(self.raw), 6144)
        self.assertTrue(all(b < 128 for b in self.raw))

    def test_only_free_official_branch(self):
        self.assertIn("useTransport(tm,false)", self.src)
        self.assertIn("no_free_timed_pass", self.src)
        # The paid gold path must never be called by our template.
        self.assertNotIn("useItemGold(", self.src.replace("g.useItemGold", ""))
        self.assertNotIn("useItemGold", self.src)

    def test_refuses_guild_map_and_instance_and_busy(self):
        for marker in ("guild_map", "instance", "leads_team", "busy", "same_map", "map_changed"):
            self.assertIn(marker, self.src, marker)

    def test_placeholder_substitution_budget(self):
        cmd = {"op": "transport", "toMap": 9, "expectMapId": 31, "id": "a" + "b" * 10, "nonce": "n" + "c" * 12}
        code = self.src.replace("__MOLI_CMD__", json.dumps(cmd, separators=(",", ":")))
        self.assertLess(len(code.encode("utf-8")), 6144)


class FakeTr:
    """Answers observe only, records transport payload."""

    def __init__(self, maps):
        self.maps = list(maps)
        self.calls = []
        self.i = 0

    def invoke(self, cmd, poll_timeout=0, allow_pending=False):
        self.calls.append(dict(cmd))
        if cmd.get("op") == "observe":
            i = min(self.i, len(self.maps) - 1)
            self.i += 1
            mid = self.maps[i]
            st = {"ready": True, "state": "ready", "player": {"name": "x", "posMapId": mid, "posX": 1, "posY": 2, "currentHp": "100"},
                  "scene": {"mapId": mid, "inBattle": False, "fighting": False, "walkable": True, "paused": False, "taskSweep": False},
                  "quests": [], "summary": {}}
            # return already-normalized-looking dict so BountyRunner.observe passes it through
            return st
        if cmd.get("op") == "transport":
            return {"s": "sent", "method": "useTransport", "mapId": cmd.get("toMap"), "by": False, "freePass": True}
        raise AssertionError("unexpected " + str(cmd))


class TeleportFlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="tp0172-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def runner(self, maps):
        tr = FakeTr(maps)
        r = a172.bh.BountyRunner.__new__(a172.bh.BountyRunner)
        r.transport = tr
        r.runs_dir = self.tmp
        r.npc_db_path = None
        # Bypass full BountyRunner init state; status() only needs transport.
        return r, tr

    def test_already_on_map_no_send(self):
        r, tr = self.runner([31, 31])
        out = a172.Teleport0172(r).teleport(31, wait_s=0.2, poll_interval=0.05)
        self.assertTrue(out["ok"])
        self.assertEqual(out["outcome"], "already_on_map")
        self.assertFalse(any(c.get("op") == "transport" for c in tr.calls))

    def test_sent_then_arrival_confirmed(self):
        r, tr = self.runner([31, 9, 9, 9])
        out = a172.Teleport0172(r).teleport(9, expect_map=31, wait_s=1.0, poll_interval=0.05)
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["outcome"], "arrived")
        self.assertEqual(out["mapId"], 9)
        tps = [c for c in tr.calls if c.get("op") == "transport"]
        self.assertEqual(len(tps), 1)
        self.assertEqual(tps[0]["toMap"], 9)
        self.assertFalse(tps[0]["by"] if "by" in tps[0] else False)

    def test_refused_send_reports_refusal(self):
        class R(FakeTr):
            def invoke(self, cmd, poll_timeout=0, allow_pending=False):
                self.calls.append(dict(cmd))
                if cmd.get("op") == "observe":
                    return {"ready": True, "state": "ready", "player": {"name": "x", "posMapId": 31, "posX": 1, "posY": 2, "currentHp": "100"},
                            "scene": {"mapId": 31, "inBattle": False, "fighting": False, "walkable": True, "paused": False, "taskSweep": False},
                            "quests": [], "summary": {}}
                if cmd.get("op") == "transport":
                    return {"s": "refused", "r": "no_free_timed_pass"}
                raise AssertionError(cmd)
        tr = R([])
        r = a172.bh.BountyRunner.__new__(a172.bh.BountyRunner)
        r.transport = tr; r.runs_dir = self.tmp; r.npc_db_path = None
        out = a172.Teleport0172(r).teleport(9, wait_s=0.3, poll_interval=0.05)
        self.assertFalse(out["ok"])
        self.assertIn("no_free_timed_pass", out["outcome"])

    def test_unconfirmed_after_timeout_is_not_success(self):
        r, tr = self.runner([31, 31, 31])
        out = a172.Teleport0172(r).teleport(9, wait_s=0.15, poll_interval=0.05)
        self.assertFalse(out["ok"])
        self.assertEqual(out["outcome"], "teleport_unconfirmed")

    def test_unexpected_current_map_no_send(self):
        r, tr = self.runner([31])
        out = a172.Teleport0172(r).teleport(9, expect_map=10, wait_s=0.2, poll_interval=0.05)
        self.assertEqual(out["outcome"], "unexpected_current_map")
        self.assertFalse(any(c.get("op") == "transport" for c in tr.calls))


if __name__ == "__main__":
    unittest.main(verbosity=2)
