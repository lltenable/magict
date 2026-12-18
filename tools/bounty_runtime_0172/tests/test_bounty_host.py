# -*- coding: utf-8 -*-
"""Offline tests for bounty_host.py. No Frida attach, no game process, no CUA."""
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parents[1]
KIT = TESTS.parent if (TESTS.parent / "bounty_host.py").is_file() else TESTS.parents[1] / "mcgame-kit"
sys.path.insert(0, str(KIT))
import bounty_host as bh  # noqa: E402


def compact_quest(qid, state, reqs=None, kills=None, npc=277, grade="2", name="bounty"):
    # Shape emitted by V8 moli_bounty_runtime.js.
    return [str(qid), state, name, grade, npc, None, reqs or [], None if kills is None else kills]


def raw_ready(quests, hp=500, **scene):
    sc = {"m": 16, "ib": False, "fg": False, "wk": True, "pz": False, "sw": False, "x": 1600, "y": 500}
    sc.update(scene)
    return {"s": "ready", "p": [33540, "trrrgts", 1, 80, 1, hp, 50, 10, 16, 1600, 500],
            "qn": 40, "q": quests, "sc": sc}


# Explicit live integer requirement rows (old fixtures passed [] which the host
# now conservatively blocks as unknown requirements).
KILL_REQ = [[1, 2, 285, 15, None, None, 285, "x"]]
COLLECT_REQ = [[1, 1, 1021, 20, "meat", None, None, None]]
MIXED_CAPTURE_REQ = [[1, 2, 285, 15, None, None, 285, "x"], [2, 3, 286, 1, None, None, 286, "y"]]


def official_finish_reply(qid=1431, flag=True, qn=-1, ret=True, has=False, log=True, info=None, c="2"):
    """Shape produced by js/moli_quest_finish.js after official settle."""
    if flag:
        p = {"c": c, "flag": True, "qid": qid, "qn": qn}
    else:
        p = {"flag": False}
        if info is not None:
            p["info"] = info
    return {"s": "resolved", "ret": ret, "has": has, "log": log, "qn": qn, "p": p}


class ScriptedGameTransport:
    """Offline stand-in for FridaTransport covering observe/npc(read)/questfinish only."""
    def __init__(self, status_fn, finish_fn, npc=(3181, 555), npc_id=277, map_id=9, npc_busy=False):
        self.status_fn = status_fn
        self.finish_fn = finish_fn
        self.npc = npc
        self.npc_id = npc_id
        self.map_id = map_id
        self.npc_busy = npc_busy
        self.calls = []

    def invoke(self, cmd, poll_timeout=10.0, allow_pending=False):
        self.calls.append(dict(cmd))
        op = cmd.get("op")
        if op == "observe":
            return self.status_fn()
        if op == "npc":
            if cmd.get("read") is not True:
                raise AssertionError("unexpected npc clicker call: " + str(cmd))
            if cmd.get("id") != self.npc_id or self.npc is None:
                return {"s": "refused", "r": "n"}
            return {"s": "npc", "id": self.npc_id, "x": self.npc[0], "y": self.npc[1],
                    "busy": self.npc_busy, "m": self.map_id}
        if op == "questfinish":
            return self.finish_fn(cmd)
        raise AssertionError("unexpected " + str(cmd))

    def writes(self, op="questfinish"):
        return [c for c in self.calls if c.get("op") == op]


class Tmp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="bounty-test-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class StatusTests(unittest.TestCase):
    def test_104_ready_and_103_insufficient(self):
        raw = raw_ready([
            compact_quest(1431, 104, [[1, 2, 285, 1, None, None, 285, "x"]], [["285", "-63"]]),
            compact_quest(1438, "104", [[2, 2, 285, 15, None, None, 285, "x"], [3, 2, 290, 15, None, None, 290, "y"]], [["285", "-63"], ["290", "-9"]]),
            compact_quest(1429, 103, [[4, 2, 285, 20, None, None, 285, "x"]], [["285", "6"]]),
        ])
        st = bh.normalize_status(raw)
        self.assertTrue(st["ready"])
        self.assertEqual(st["summary"]["readyQids"], [1431, 1438])
        self.assertEqual(st["summary"]["inProgressQids"], [1429])
        q1429 = bh.find_bounty(st, 1429)
        self.assertEqual(q1429["state"], 103)
        self.assertEqual(q1429["require"][0]["remaining"], 6)
        self.assertFalse(q1429["require"][0]["local_done"])
        self.assertEqual(q1429["decision"], "in_progress")
        self.assertEqual(bh.find_bounty(st, 1431)["decision"], "ready_to_finish")

    def test_negative_or_zero_is_not_finishable_until_104(self):
        raw = raw_ready([
            compact_quest(1431, 103, [[1, 2, 285, 1, None, None, 285, "x"]], [["285", "-63"]]),
            compact_quest(1438, 103, [[2, 2, 288, 1, None, None, 288, "x"]], [["288", "0"]]),
            compact_quest(1439, 104, [[3, 2, 294, 1, None, None, 294, "x"]], [["294", "0"]]),
        ])
        st = bh.normalize_status(raw)
        q1 = bh.find_bounty(st, 1431)
        self.assertEqual(q1["require"][0]["remaining"], 0)
        self.assertTrue(q1["require"][0]["local_done"])
        self.assertEqual(q1["decision"], "await_server_state")
        self.assertNotIn(1431, st["summary"]["readyQids"])
        self.assertEqual(st["summary"]["awaitServerQids"], [1431, 1438])
        self.assertEqual(st["summary"]["readyQids"], [1439])
        self.assertEqual(bh.find_bounty(st, 1438)["decision"], "await_server_state")

    def test_dual_target_285_290_both_required(self):
        raw = raw_ready([compact_quest(1437, 103,
            [[1, 2, 285, 15, None, None, 285, "x"], [2, 2, 290, 15, None, None, 290, "y"]],
            [["285", "-63"], ["290", "5"]])])
        q = bh.find_bounty(bh.normalize_status(raw), 1437)
        self.assertTrue(q["require"][0]["local_done"])
        self.assertFalse(q["require"][1]["local_done"])
        self.assertEqual(q["decision"], "in_progress")
        raw2 = raw_ready([compact_quest(1437, 103,
            [[1, 2, 285, 15, None, None, 285, "x"], [2, 2, 290, 15, None, None, 290, "y"]],
            [["285", "-63"], ["290", "-9"]])])
        q2 = bh.find_bounty(bh.normalize_status(raw2), 1437)
        self.assertTrue(all(r["local_done"] for r in q2["require"]))
        self.assertEqual(q2["decision"], "await_server_state")

    def test_collect_unknown_kind_missing_kill_never_done(self):
        raw = raw_ready([
            compact_quest(1415, 103, [[1, 1, 1021, 20, "meat", None, None, None]], None),
            compact_quest(1499, 103, [[2, 99, 123, 1, None, None, None, None]], None),
            compact_quest(1500, 103, [[3, 2, 285, 1, None, None, 285, "x"]], None),
            compact_quest(1501, 103, [[4, 2, 285, 1, None, None, None, None]], [["285", "0"]]),
            compact_quest(1502, 103, [[5, 2, 285, 1, None, None, 285, "x"]], [["285", "x"]]),
        ])
        st = bh.normalize_status(raw)
        self.assertEqual(bh.find_bounty(st, 1415)["require"][0]["progress"], "server_managed_collect")
        self.assertEqual(bh.find_bounty(st, 1415)["decision"], "in_progress")
        self.assertEqual(bh.find_bounty(st, 1499)["require"][0]["progress"], "unknown_kind")
        self.assertEqual(bh.find_bounty(st, 1499)["require"][0]["kind"], 99)
        self.assertEqual(bh.find_bounty(st, 1500)["require"][0]["progress"], "unknown_missing_quest_kill")
        self.assertIsNone(bh.find_bounty(st, 1500)["questKill"])
        self.assertNotEqual(bh.find_bounty(st, 1500)["decision"], "await_server_state")
        self.assertNotEqual(bh.find_bounty(st, 1501)["require"][0]["local_done"], True)
        self.assertNotEqual(bh.find_bounty(st, 1502)["require"][0]["local_done"], True)
        self.assertEqual(st["summary"]["readyQids"], [])

    def test_non_type9_not_counted_and_world_unknown(self):
        st = bh.normalize_status(raw_ready([]))
        self.assertEqual(st["summary"]["totalBounties"], 0)
        for s in ("no_mc", "no_active", "not_world", "no_game", "no_quests"):
            st2 = bh.normalize_status({"s": s, "r": s})
            self.assertFalse(st2["ready"])
            self.assertEqual(st2["state"], s)
        self.assertFalse(bh.normalize_status(None)["ready"])
        self.assertFalse(bh.normalize_status({"s": "ready", "p": [], "q": None})["ready"])


class FakeTransport:
    def __init__(self, responder):
        self.responder = responder
        self.calls = []

    def invoke(self, cmd, poll_timeout=10.0, allow_pending=False):
        self.calls.append(dict(cmd))
        return self.responder(cmd, len(self.calls))

    def writes(self, op="questfinish"):
        return [c for c in self.calls if c.get("op") == op]


class RunnerTests(Tmp):
    def runner(self, statuses, rpc):
        seq = list(statuses)
        def responder(cmd, n):
            if cmd["op"] == "observe":
                return seq[min(n - 1, len(seq) - 1)]
            return rpc(cmd, n)
        tr = FakeTransport(responder)
        return bh.BountyRunner(tr, runs_dir=self.tmp, sleep=lambda s: None), tr

    def test_finish_only_104_and_keeps_n(self):
        s104 = bh.normalize_status(raw_ready([compact_quest(1431, 104, KILL_REQ, None, npc=465)]))
        s_after = bh.normalize_status(raw_ready([]))
        r, tr = self.runner([s104, s_after], lambda c, n: official_finish_reply(1431, qn=-3))
        out = r.finish(1431, wait=0)
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["outcome"], "success")
        # Official entry is op=questfinish via moli_quest_finish.js; no raw rpc finishQuest is ever sent.
        self.assertEqual(len(tr.writes()), 1)
        w = tr.writes()[0]
        self.assertEqual(w["qid"], 1431)
        self.assertEqual(w["n"], 465)
        self.assertTrue(w["id"].startswith("f_"))
        self.assertEqual(out["args"], [{"i": 1431, "s": -1, "n": 465}])
        self.assertEqual(out["response"]["flag"], True)
        self.assertEqual(out["officialResult"], {"return": True, "questStillPresent": False,
                                                 "questLogHasQid": True, "bookQn": -3})
        self.assertFalse(any(c["op"] == "rpc" for c in tr.calls))

    def test_finish_103_refused_even_if_zero_or_negative(self):
        s103 = bh.normalize_status(raw_ready([compact_quest(1431, 103, KILL_REQ, [["285", "-63"]])]))
        r, tr = self.runner([s103], lambda c, n: (_ for _ in ()).throw(AssertionError("must not send questfinish")))
        out = r.finish(1431, wait=0)
        self.assertFalse(out["ok"])
        self.assertEqual(out["outcome"], "refused_unknown_or_unsupported_requirements")
        # All kind=2 local copies <=0 => only awaiting server state 104; never deliverable at 103.
        self.assertEqual(out["decision"], "await_server_state")
        self.assertEqual(tr.writes(), [])
        self.assertEqual([c["op"] for c in tr.calls], ["observe"])
        self.assertFalse((self.tmp / "bounty_attempts.json").exists())

    def test_finish_unknown_qid_or_state_refuses(self):
        s = bh.normalize_status(raw_ready([compact_quest(1431, 101, KILL_REQ, None)]))
        r, tr = self.runner([s], lambda c, n: (_ for _ in ()).throw(AssertionError("no questfinish")))
        self.assertEqual(r.finish(1431)["outcome"], "refused_unknown_or_unsupported_requirements")
        self.assertEqual(r.finish(1431)["decision"], "level_locked")
        self.assertEqual(r.finish(9999)["outcome"], "not_found")
        self.assertEqual(tr.writes(), [])
        bad = bh.normalize_status(raw_ready([compact_quest(1431, 104, KILL_REQ, None, npc=None)]))
        r2, tr2 = self.runner([bad], lambda c, n: (_ for _ in ()).throw(AssertionError("no questfinish")))
        self.assertEqual(r2.finish(1431)["outcome"], "refused_bad_finishNpc")
        self.assertEqual(tr2.writes(), [])

    def test_finish_flag_false_or_timeout_never_resend(self):
        s104 = bh.normalize_status(raw_ready([compact_quest(1431, 104, KILL_REQ, None, npc=465)]))
        r, tr = self.runner([s104], lambda c, n: official_finish_reply(1431, flag=False, info="too_far", has=True, log=False))
        out = r.finish(1431, wait=0)
        self.assertFalse(out["ok"])
        self.assertEqual(out["outcome"], "flag_false")
        self.assertEqual(out["reason"], "too_far")
        self.assertEqual(out["reasonClass"], "distance")  # "too_far" is an explicit distance pattern
        self.assertEqual(r.finish(1431, wait=0)["outcome"], "duplicate_suppressed")
        self.assertEqual(len(tr.writes()), 1)

        d2 = Path(tempfile.mkdtemp(prefix="bounty-test-to-"))
        try:
            s104b = bh.normalize_status(raw_ready([compact_quest(1432, 104, KILL_REQ, None, npc=465)]))
            tr2 = FakeTransport(lambda c, n: (_ for _ in ()).throw(bh.RpcTimeout("rpc_pending_timeout")) if c["op"] == "questfinish" else s104b)
            r2 = bh.BountyRunner(tr2, runs_dir=d2, sleep=lambda x: None)
            self.assertEqual(r2.finish(1432, wait=0)["outcome"], "timeout")
            self.assertEqual(r2.finish(1432)["outcome"], "duplicate_suppressed")
            self.assertEqual(len([c for c in tr2.calls if c["op"] == "questfinish"]), 1)
        finally:
            shutil.rmtree(d2, ignore_errors=True)

    def test_finish_true_but_not_removed_is_unconfirmed_no_resend(self):
        s104 = bh.normalize_status(raw_ready([compact_quest(1431, 104, KILL_REQ, None, npc=465)]))
        r, tr = self.runner([s104, s104, s104], lambda c, n: official_finish_reply(1431, ret=True, has=True, log=False))
        out = r.finish(1431, wait=0)
        self.assertFalse(out["ok"])
        self.assertEqual(out["outcome"], "accepted_unconfirmed")
        self.assertEqual(r.finish(1431, wait=0)["outcome"], "duplicate_suppressed")
        self.assertEqual(len(tr.writes()), 1)

    def test_finish_true_and_removed_but_log_missing_is_unconfirmed_no_resend(self):
        # New template requires official local completion (has:false AND log:true), not just raw flag:true.
        s104 = bh.normalize_status(raw_ready([compact_quest(1431, 104, KILL_REQ, None, npc=465)]))
        r, tr = self.runner([s104, s104], lambda c, n: official_finish_reply(1431, ret=True, has=False, log=False))
        out = r.finish(1431, wait=0)
        self.assertFalse(out["ok"])
        self.assertEqual(out["outcome"], "accepted_unconfirmed")
        self.assertEqual(len(tr.writes()), 1)

    def test_finish_true_removed_and_logged_but_fresh_book_still_has_qid_is_unconfirmed(self):
        s104 = bh.normalize_status(raw_ready([compact_quest(1431, 104, KILL_REQ, None, npc=465)]))
        r, tr = self.runner([s104, s104, s104], lambda c, n: official_finish_reply(1431))
        out = r.finish(1431, wait=0)
        self.assertFalse(out["ok"])
        self.assertEqual(out["outcome"], "accepted_unconfirmed")
        self.assertTrue(out["officialResult"]["questLogHasQid"])
        self.assertEqual(r.finish(1431, wait=0)["outcome"], "duplicate_suppressed")
        self.assertEqual(len(tr.writes()), 1)

    def test_finish_unknown_or_empty_or_string_kind_never_sends(self):
        cases = (
            ("empty_require", compact_quest(1431, 104, [], None, npc=465)),
            ("missing_require", [str(1431), 104, "bounty", "2", 465, None, None, None]),
            ("string_kind", compact_quest(1431, 104, [[1, "2", 285, 15, None, None, 285, "x"]], None, npc=465)),
            ("bool_kind", compact_quest(1431, 104, [[1, True, 285, 15, None, None, 285, "x"]], None, npc=465)),
            ("unknown_kind", compact_quest(1431, 104, [[1, 99, 285, 15, None, None, 285, "x"]], None, npc=465)),
            ("mixed_capture", compact_quest(1431, 104, MIXED_CAPTURE_REQ, [["285", "-9"], ["286", "0"]], npc=465)),
        )
        for name, row in cases:
            with self.subTest(name=name):
                r, tr = self.runner([bh.normalize_status(raw_ready([row]))], lambda c, n: (_ for _ in ()).throw(AssertionError("no write")))
                out = r.finish(1431, wait=0)
                self.assertFalse(out["ok"], out)
                self.assertEqual(tr.writes(), [])
                if name == "mixed_capture":
                    self.assertEqual(out["outcome"], "capture_manual_only")
                else:
                    self.assertEqual(out["outcome"], "refused_unknown_or_unsupported_requirements")

    def test_finish_local_refused_before_rpc_is_not_sent(self):
        # Official q.finish returned false via awardsFit before any network call: no raw p, no sentArgs.
        s104 = bh.normalize_status(raw_ready([compact_quest(1431, 104, KILL_REQ, None, npc=465)]))
        r, tr = self.runner([s104, s104], lambda c, n: {"s": "resolved", "ret": False, "has": True, "log": False, "qn": 40, "p": None})
        out = r.finish(1431, wait=0)
        self.assertFalse(out["ok"])
        self.assertEqual(out["outcome"], "official_local_refused_before_rpc")
        self.assertNotIn("response", out)
        att = json.loads((self.tmp / "bounty_attempts.json").read_text(encoding="utf-8"))["finish"]["1431"]
        self.assertEqual(att["status"], "not_sent_local_refused")
        self.assertFalse(att["serverReceived"])
        self.assertEqual(r.finish(1431, wait=0)["outcome"], "duplicate_suppressed")
        self.assertEqual(len(tr.writes()), 1)

    def test_finish_no_raw_reply_even_if_ret_true_is_transport_error_no_resend(self):
        # Old 1414-style failure: official promise resolves true but raw reply capture failed => never success.
        s104 = bh.normalize_status(raw_ready([compact_quest(1431, 104, KILL_REQ, None, npc=465)]))
        r, tr = self.runner([s104], lambda c, n: {"s": "resolved", "ret": True, "has": False, "log": True, "qn": -1, "p": None})
        out = r.finish(1431, wait=0)
        self.assertFalse(out["ok"])
        self.assertEqual(out["outcome"], "transport_error")
        att = json.loads((self.tmp / "bounty_attempts.json").read_text(encoding="utf-8"))["finish"]["1431"]
        self.assertEqual(att["status"], "transport_error")
        self.assertEqual(len(tr.writes()), 1)

    def test_finish_template_pending_is_timeout_no_resend(self):
        s104 = bh.normalize_status(raw_ready([compact_quest(1431, 104, KILL_REQ, None, npc=465)]))
        r, tr = self.runner([s104], lambda c, n: {"s": "pending", "at": 1})
        out = r.finish(1431, wait=0)
        self.assertEqual(out["outcome"], "timeout")
        self.assertEqual(r.finish(1431, wait=0)["outcome"], "duplicate_suppressed")
        self.assertEqual(len(tr.writes()), 1)

    def test_take_only_102_safe_unowned_once(self):
        raw = raw_ready([compact_quest(1431, 103, [], None)])
        raw["qn"] = 20
        s = bh.normalize_status(raw)
        items = [
            {"key": "abc", "qid": 1501, "state": 102, "c": 2, "kinds": [2]},
            {"key": "01", "qid": 1502, "state": 102, "c": 2, "kinds": [2]},
            {"key": "2", "qid": 1431, "state": 102, "c": 2, "kinds": [2]},
            {"key": "3", "qid": 1503, "state": 101, "c": 2, "kinds": [2]},
            {"key": "4", "qid": 1504, "state": 102, "c": 2, "kinds": [2]},
        ]
        chosen, reasons = bh.choose_take(items, s)
        self.assertEqual(chosen["key"], "4")
        self.assertEqual(chosen["qid"], 1504)
        skipped = {r["key"]: r["skip"] for r in reasons}
        self.assertEqual(skipped["abc"], "unsafe_key")
        self.assertEqual(skipped["01"], "unsafe_key")
        self.assertEqual(skipped["2"], "already_taken")
        self.assertEqual(skipped["3"], "not_state_102")

        after = bh.normalize_status(raw_ready([compact_quest(1431, 103, [], None), compact_quest(1504, 103, [], None)]))
        state = {"k": 0}
        def responder(cmd, n):
            if cmd["op"] == "rpc":
                return {"s": "resolved", "p": {"f": True, "i": cmd["key"]}, "at": 1}
            state["k"] += 1
            return s if state["k"] == 1 else after
        r = bh.BountyRunner(FakeTransport(responder), runs_dir=self.tmp, sleep=lambda x: None)
        ic = {"ok": True, "items": [{"key": "4", "qid": 1504, "state": 102, "c": 2, "kinds": [2]}]}
        out = r.take(wait=0, initcb=ic)
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["outcome"], "success")
        self.assertEqual(out["key"], "4")
        self.assertEqual(out["response"]["f"], True)
        self.assertIsNotNone(bh.find_bounty(out["after"], 1504))
        calls = [c for c in r.transport.calls if c["op"] == "rpc"]
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["method"], "takeCBQuest")
        self.assertEqual(calls[0]["key"], "4")
        tr2 = FakeTransport(lambda cmd, n: s if cmd["op"] == "observe" else (_ for _ in ()).throw(AssertionError("must suppress rpc")))
        r2 = bh.BountyRunner(tr2, runs_dir=self.tmp, sleep=lambda x: None)
        out2 = r2.take(wait=0, initcb=ic)
        self.assertEqual(out2["outcome"], "duplicate_suppressed")
        self.assertEqual(len([c for c in tr2.calls if c["op"] == "rpc"]), 0)

    def test_take_flag_false_or_timeout_no_resend(self):
        s = bh.normalize_status(raw_ready([]))
        ic = {"ok": True, "items": [{"key": "7", "qid": 1507, "state": 102, "c": 2, "kinds": [2]}]}
        r, tr = self.runner([s], lambda c, n: {"s": "resolved", "p": {"f": False, "info": "no"}})
        out = r.take(wait=0, initcb=ic)
        self.assertFalse(out["ok"])
        self.assertEqual(out["outcome"], "flag_false")
        self.assertEqual(r.take(wait=0, initcb=ic)["outcome"], "duplicate_suppressed")
        self.assertEqual(len([c for c in tr.calls if c.get("method") == "takeCBQuest"]), 1)

        d2 = Path(tempfile.mkdtemp(prefix="bounty-test-take-to-"))
        try:
            tr2 = FakeTransport(lambda c, n: (_ for _ in ()).throw(bh.RpcTimeout("rpc_pending_timeout")) if c["op"] == "rpc" else s)
            r2 = bh.BountyRunner(tr2, runs_dir=d2, sleep=lambda x: None)
            ic2 = {"ok": True, "items": [{"key": "8", "qid": 1508, "state": 102, "c": 2, "kinds": [2]}]}
            self.assertEqual(r2.take(wait=0, initcb=ic2)["outcome"], "timeout")
            self.assertEqual(r2.take(wait=0, initcb=ic2)["outcome"], "duplicate_suppressed")
            self.assertEqual(len([c for c in tr2.calls if c["op"] == "rpc"]), 1)
        finally:
            shutil.rmtree(d2, ignore_errors=True)

    def test_initcb_false_or_no_candidate(self):
        bad = bh.initcb_payload({"s": "resolved", "p": {"f": False, "info": "server_down"}})
        self.assertFalse(bad["ok"])
        self.assertEqual(bad["reason"], "flag_false")
        self.assertEqual(bad["info"], "server_down")
        self.assertFalse(bh.initcb_payload({"s": "rejected", "e": "offline"})["ok"])
        self.assertFalse(bh.initcb_payload({"s": "pending"})["ok"])
        good = bh.initcb_payload({"s": "resolved", "p": {"f": True, "n": 1, "d": {"2": [2, 1437, 102]}}})
        self.assertTrue(good["ok"])
        self.assertEqual(good["items"], [{"key": "2", "c": 2, "qid": 1437, "state": 102}])


class GateTests(Tmp):
    def runner(self, statuses, rpc):
        seq = list(statuses)
        tr = FakeTransport(lambda cmd, n: seq[min(n - 1, len(seq) - 1)])
        return bh.BountyRunner(tr, runs_dir=self.tmp, sleep=lambda x: None), tr

    def gate_status(self, **kw):
        return bh.normalize_status(raw_ready([], **kw))

    def test_move_gates_all_conditions(self):
        self.assertIsNone(bh.can_move(self.gate_status()))
        self.assertEqual(bh.can_move(self.gate_status(ib=True)), "in_battle_or_unknown")
        self.assertEqual(bh.can_move(self.gate_status(fg=True)), "fighting_or_unknown")
        self.assertEqual(bh.can_move(self.gate_status(wk=False)), "not_walkable")
        self.assertEqual(bh.can_move(self.gate_status(pz=True)), "paused_or_unknown")
        self.assertEqual(bh.can_move(self.gate_status(sw=True)), "task_sweep_or_unknown")
        self.assertTrue(bh.can_move(self.gate_status(ib=None)).startswith("status_not_ready"))
        self.assertEqual(bh.can_move(self.gate_status(hp=0)), "player_hp_unknown_or_dead")
        self.assertTrue(bh.can_move(self.gate_status(hp=None)).startswith("status_not_ready"))
        self.assertEqual(bh.can_move({"ready": False, "reason": "not_world"}), "status_not_ready:not_world")

    def test_walk_refuses_in_battle_without_invoke(self):
        s = self.gate_status(ib=True, pz=True)
        r, tr = self.runner([s], lambda c, n: (_ for _ in ()).throw(AssertionError("must not move")))
        out = r.walk(1700, 500)
        self.assertFalse(out["ok"])
        self.assertEqual(out["outcome"], "refused")
        self.assertEqual(out["reason"], "in_battle_or_unknown")
        self.assertEqual(len(tr.calls), 1)
        self.assertEqual(r.npc(826)["reason"], "in_battle_or_unknown")

    def test_walk_sent_reports_not_arrival(self):
        s = self.gate_status()
        def responder(cmd, n):
            if cmd["op"] == "observe":
                return s
            return {"s": "sent", "method": "routeTo", "x": 1700, "y": 500, "mapId": 16, "before": [1700, 500]}
        r = bh.BountyRunner(FakeTransport(responder), runs_dir=self.tmp, sleep=lambda x: None)
        out = r.walk(1700, 500)
        self.assertTrue(out["ok"])
        self.assertEqual(out["outcome"], "route_sent")
        self.assertEqual(out["expectMapId"], 16)
        self.assertIn("not_arrival", out["reason"])


class RunTests(Tmp):
    def runner(self, seq, rpc):
        tr = FakeTransport(lambda cmd, n: seq[min(n - 1, len(seq) - 1)] if cmd["op"] == "observe" else rpc(cmd, n))
        return bh.BountyRunner(tr, runs_dir=self.tmp, sleep=lambda s: None), tr

    def test_run_waits_103_then_finishes_on_104(self):
        s103 = bh.normalize_status(raw_ready([compact_quest(1431, 103, KILL_REQ, [["285", "-63"]])]))
        s104 = bh.normalize_status(raw_ready([compact_quest(1431, 104, KILL_REQ, [["285", "-63"]])]))
        empty = bh.normalize_status(raw_ready([]))
        # tick0 observe=s103; tick1 observe=s104; finish re-observes(s104), sends official
        # questfinish, then re-observes(empty) confirming removal.
        seq = [s103, s104, s104, empty, empty]
        def rpc(cmd, n):
            if cmd.get("op") == "questfinish":
                return official_finish_reply(1431)
            raise AssertionError("unexpected rpc " + str(cmd))
        r, tr = self.runner(seq, rpc)
        out = r.run(max_ticks=2, interval=0, wait=0)
        finishes = [c for c in tr.calls if c.get("op") == "questfinish"]
        self.assertEqual(len(finishes), 1)
        self.assertEqual(finishes[0]["n"], 277)
        self.assertEqual(out["ticks"][1]["action"]["finish"], "success")
        self.assertTrue((self.tmp / "run_state.json").exists())

    def test_run_unknown_stops(self):
        seq = [bh.normalize_status({"s": "not_world", "r": "not_world"})]
        r, tr = self.runner(seq, lambda c, n: (_ for _ in ()).throw(AssertionError("no rpc on unknown")))
        out = r.run(max_ticks=5)
        self.assertFalse(out["ok"])
        self.assertTrue(out["outcome"].startswith("unknown_status"))
        self.assertEqual(len(tr.calls), 1)
        self.assertEqual([c for c in tr.calls if c.get("op") == "rpc"], [])

    def test_run_dead_player_stops_before_action(self):
        s = bh.normalize_status(raw_ready([compact_quest(1431, 104, [], None)], hp=0))
        r, tr = self.runner([s], lambda c, n: (_ for _ in ()).throw(AssertionError("no rpc")))
        out = r.run(max_ticks=3)
        self.assertFalse(out["ok"])
        self.assertIn("player", out["outcome"])
        self.assertEqual([c for c in tr.calls if c.get("op") == "rpc"], [])

    def test_hunt_map_mismatch_safe_stop(self):
        s103 = bh.normalize_status(raw_ready([compact_quest(1429, 103, [[1, 2, 285, 20, None, None, 285, "x"]], [["285", "6"]])], m=35))
        r, tr = self.runner([s103], lambda c, n: (_ for _ in ()).throw(AssertionError("no rpc")))
        route = {"mapId": 16, "waypoints": [{"x": 1700, "y": 500}], "qids": [1429]}
        out = r.run(max_ticks=2, hunt=True, route=route, interval=0, hunt_interval=0)
        self.assertFalse(out["ok"])
        self.assertIn("hunt_map_changed", out["outcome"])
        self.assertFalse(any(c["op"] == "move" for c in tr.calls))


class TransportTests(Tmp):
    def make_transport(self, template="var CMD=__MOLI_CMD__;"):
        out_dir = self.tmp / "out"
        out_dir.mkdir(exist_ok=True)
        tpl = self.tmp / "tpl.js"
        tpl.write_text(template, encoding="utf-8")
        driver = self.tmp / "driver.py"
        driver.write_text("", encoding="utf-8")
        tr = bh.FridaTransport(123, runs_dir=self.tmp / "runs", template=tpl, driver=driver,
                               out_dir=out_dir, python=sys.executable)
        return tr, out_dir / bh.OUT_FRAGMENT

    def test_stale_result_ignored(self):
        tr, stale = self.make_transport()
        stale.write_text(json.dumps({"ok": True, "nonce": "old", "v": {"s": "refused"}}), encoding="utf-8")
        real_run = bh.subprocess.run
        bh.subprocess.run = lambda *a, **k: subprocess.CompletedProcess(a[0], 0, stdout="OK result", stderr="")
        try:
            with self.assertRaises(bh.TransportError) as cm:
                tr.invoke({"op": "observe"}, poll_timeout=0)
            self.assertEqual(str(cm.exception), "no_fresh_result_file")
        finally:
            bh.subprocess.run = real_run

    def test_fresh_result_wrong_nonce_rejected(self):
        tr, out = self.make_transport()
        real_run = bh.subprocess.run
        def fake_run(*a, **k):
            out.write_text(json.dumps({"ok": True, "nonce": "someoneelse", "v": {"s": "refused"}}), encoding="utf-8")
            return subprocess.CompletedProcess(a[0], 0, stdout="", stderr="")
        bh.subprocess.run = fake_run
        try:
            with self.assertRaises(bh.TransportError):
                tr.invoke({"op": "observe"})
        finally:
            bh.subprocess.run = real_run

    def test_fresh_matching_result_and_payload_ascii_guard(self):
        tr, out = self.make_transport()
        real_run = bh.subprocess.run
        def fake_run(cmd, **k):
            code = Path(tr.payload_path).read_text(encoding="utf-8")
            self.assertTrue(all(ord(ch) < 128 for ch in code))
            self.assertLess(len(code.encode()), 6144)
            # Test template is "var CMD=__MOLI_CMD__;"; recover the JSON command actually written.
            inner = code[code.index("var CMD=") + len("var CMD="):]
            inner = inner[:inner.index(";")]
            cmd_obj = json.loads(inner)
            out.write_text(json.dumps({"ok": True, "nonce": cmd_obj["nonce"], "v": {"s": "ready"}}), encoding="utf-8")
            return subprocess.CompletedProcess(cmd, 0, stdout="OK result", stderr="")
        bh.subprocess.run = fake_run
        try:
            self.assertEqual(tr.invoke({"op": "observe"}, poll_timeout=0)["s"], "ready")
        finally:
            bh.subprocess.run = real_run

    def test_timeout_and_nonzero_exit_raise(self):
        tr, _ = self.make_transport()
        real_run = bh.subprocess.run
        def timeout_run(*a, **k):
            raise subprocess.TimeoutExpired(a[0], 55)
        bh.subprocess.run = timeout_run
        try:
            with self.assertRaises(bh.TransportError) as cm:
                tr.invoke({"op": "observe"})
            self.assertIn("injector_timeout", str(cm.exception))
        finally:
            bh.subprocess.run = real_run
        bh.subprocess.run = lambda *a, **k: subprocess.CompletedProcess(a[0], 4, stdout="no fresh result", stderr="")
        try:
            with self.assertRaises(bh.TransportError) as cm:
                tr.invoke({"op": "observe"})
            self.assertIn("injector_exit_4", str(cm.exception))
        finally:
            bh.subprocess.run = real_run


@unittest.skipUnless(shutil.which("node"), "node not available for offline JS fixture")
class PayloadFixtureTests(unittest.TestCase):
    def test_compiled_js_size_ascii_and_observe(self):
        code = (KIT / "js" / "moli_bounty_runtime.js").read_bytes()
        self.assertLess(len(code), 6144)
        self.assertTrue(all(b < 128 for b in code))
        out = subprocess.check_output(["node", str(TESTS / "node_runtime_fixture.cjs")], text=True, encoding="utf-8")
        line = out.splitlines()[0]
        raw = json.loads(line[line.index("{"):])
        st = bh.normalize_status(raw["v"] if "v" in raw else raw)
        self.assertTrue(st["ready"])
        self.assertEqual(st["summary"]["readyQids"], [1431])
        self.assertEqual(bh.find_bounty(st, 1429)["require"][0]["remaining"], 6)
        self.assertEqual(bh.find_bounty(st, 1429)["decision"], "in_progress")
        self.assertEqual(bh.find_bounty(st, 1415)["decision"], "in_progress")


if __name__ == "__main__":
    unittest.main(verbosity=2)


class PendingSemanticsTests(Tmp):
    """FridaTransport allow_pending and late .then resolution without resend."""

    def make_rpc_transport(self, response_late=False):
        tpl = self.tmp / "tpl.js"; tpl.write_text("var CMD=__MOLI_CMD__;", encoding="utf-8")
        driver = self.tmp / "driver.py"; driver.write_text("", encoding="utf-8")
        out_dir = self.tmp / "out"; out_dir.mkdir(exist_ok=True)
        tr = bh.FridaTransport(1, runs_dir=self.tmp / "runs", template=tpl, driver=driver, out_dir=out_dir, python=sys.executable)
        # Fake game RPC result store; host's first invoke sees pending, later same-id invoke sees resolved.
        store = {"id": None}
        real_run = bh.subprocess.run
        def fake_run(cmd, **k):
            code = Path(tr.payload_path).read_text(encoding="utf-8")
            inner = code[code.index("var CMD=") + len("var CMD="):]
            inner = inner[:inner.index(";")]
            req = json.loads(inner)
            op = req.get("op")
            if op == "observe":
                if req.get("allow_pending"):
                    pass
                payload = {"s": "pending" if store["id"] else "refused", "at": 1} if False else None
                if store["id"] is None:
                    payload = raw_ready([compact_quest(1431, 104, [], None, npc=465)])
                else:
                    payload = {"s": "resolved", "p": {"f": True, "i": "4"} if store.get("take") else {"flag": True, "c": 0, "qid": 1431, "qn": 40}, "at": 2}
            elif op == "rpc":
                store["id"] = req.get("id")
                payload = {"s": "pending", "at": 1} if not store.get("resolved") and not response_late else {"s": "resolved", "p": {"flag": True, "c": 0, "qid": 1431, "qn": 40}, "at": 2}
                if store.get("resolved") or response_late:
                    store["resolved"] = True
            else:
                payload = {"s": "refused", "r": "op"}
            tr.out_path.write_text(json.dumps({"ok": True, "nonce": req["nonce"], "t": 1, "v": payload}), encoding="utf-8")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        bh.subprocess.run = fake_run
        return tr, store, real_run

    def test_transport_allow_pending_true_does_not_raise(self):
        tr, store, real_run = self.make_rpc_transport(response_late=False)
        try:
            v = tr.invoke({"op": "rpc", "id": "f_1", "method": "finishQuest", "qid": 1431, "n": 465}, poll_timeout=0, allow_pending=True)
            self.assertEqual(v["s"], "pending")
        finally:
            bh.subprocess.run = real_run

    def test_finish_pending_then_resolved_via_same_id_no_resend(self):
        # Same-id result polling semantics now live in FridaTransport._invoke_persistent
        # (official template caches __mFin3.calls[action_id]); a pending template reply is a host timeout.
        # Here: first same-id evaluation returns pending, re-evaluating the SAME id returns resolved;
        # the host must send exactly one questfinish command and must not generate a second action id.
        tpl = self.tmp / "tpl.js"; tpl.write_text("var CMD=__MOLI_CMD__;", encoding="utf-8")
        runs = self.tmp / "runs"; runs.mkdir(exist_ok=True)
        out_path = self.tmp / "out.json"
        tr = bh.FridaTransport(1, runs_dir=runs, template=tpl, out_dir=self.tmp, python=sys.executable, persistent=True, rpc_timeout=0.2)
        seen_codes, eval_ids = [], []

        def _cmd_from_code(code):
            i = code.find('{"op":')
            if i < 0:
                i = code.find('{&quot;op&quot;:')
            return json.JSONDecoder().raw_decode(code[i:])[0]

        class FakeWorker:
            pid = 1
            alive = True
            def __init__(self): self.n = 0
            def eval_code(self, code, nonce, timeout=30.0):
                seen_codes.append(code); eval_ids.append(_cmd_from_code(code).get("id"))
                self.n += 1
                if self.n == 1:
                    v = {"s": "pending", "at": 1}
                else:
                    v = official_finish_reply(1431)
                write = json.dumps({"ok": True, "nonce": nonce, "t": self.n, "v": v}, ensure_ascii=False)
                out_path.write_text(write, encoding="utf-8")
                return {"ok": True, "nonce": nonce, "v": v}
            def close(self): pass

        fw = FakeWorker()
        tr._worker = fw
        real_invoke = tr._invoke_persistent
        observed = []
        def wrapped(cmd, poll_timeout=10.0, allow_pending=False):
            observed.append(dict(cmd))
            return real_invoke(cmd, poll_timeout=poll_timeout, allow_pending=allow_pending)
        # Avoid real psutil/worker checks: drive the same polling loop with fake eval only.
        def invoke(cmd, poll_timeout=10.0, allow_pending=False):
            nonce = "ntest"
            full = dict(cmd, nonce=nonce)
            full.setdefault("id", "a" + "0" * 10)
            code = Path(tr.official_finish_template if cmd.get("op") == "questfinish" else tr.template).read_text(encoding="utf-8").replace("__MOLI_CMD__", json.dumps(full, ensure_ascii=True, separators=(",", ":")))
            v = tr._worker.eval_code(code, nonce).get("v")
            if isinstance(v, dict) and v.get("s") == "pending" and not allow_pending and cmd.get("op") not in ("observe", "read"):
                deadline = time.monotonic() + max(0.0, float(poll_timeout))
                while v.get("s") == "pending" and time.monotonic() < deadline:
                    time.sleep(0.01)
                    v = tr._worker.eval_code(code, nonce).get("v")
                if v.get("s") == "pending":
                    raise bh.RpcTimeout("rpc_pending_timeout")
            return v
        tr.invoke = invoke

        class PT:
            def __init__(self): self.finishes, self.observes = [], []
            def invoke(self, cmd, poll_timeout=10.0, allow_pending=False):
                if cmd["op"] == "observe":
                    self.observes.append(1)
                    return s104 if len(self.finishes) == 0 else empty
                if cmd["op"] == "questfinish":
                    self.finishes.append(dict(cmd))
                    return tr.invoke(cmd, poll_timeout=poll_timeout, allow_pending=allow_pending)
                raise AssertionError("unexpected " + str(cmd))
        s104 = bh.normalize_status(raw_ready([compact_quest(1431, 104, KILL_REQ, None, npc=465)]))
        empty = bh.normalize_status(raw_ready([]))
        pt = PT()
        r = bh.BountyRunner(pt, runs_dir=self.tmp / "runs2", sleep=lambda s: None)
        out = r.finish(1431, wait=2)
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["outcome"], "success")
        self.assertEqual(out["n"], 465)
        self.assertEqual(len(pt.finishes), 1)
        # Two same-id template evaluations (pending, then resolved), one unique action id, one command.
        self.assertEqual(len(eval_ids), 2)
        self.assertEqual(len(set(eval_ids)), 1)
        self.assertTrue(eval_ids[0].startswith("f_"))

    def test_persistent_transport_pending_timeout_same_id_no_resend(self):
        tpl = self.tmp / "tpl.js"; tpl.write_text("var CMD=__MOLI_CMD__;", encoding="utf-8")
        runs = self.tmp / "runs"; runs.mkdir(exist_ok=True)
        out_path = self.tmp / "out.json"
        tr = bh.FridaTransport(1, runs_dir=runs, template=tpl, out_dir=self.tmp, python=sys.executable, persistent=True, rpc_timeout=0.2)
        evals = []
        class FakeWorker:
            pid = 1
            def __init__(self): self.n = 0
            def eval_code(self, code, nonce, timeout=30.0):
                i = code.find('{"op":')
                req = json.JSONDecoder().raw_decode(code[i:])[0]
                evals.append(req)
                self.n += 1
                return {"ok": True, "nonce": nonce, "v": {"s": "pending", "at": self.n}}
            def close(self): pass
        tr._worker = FakeWorker()
        real_psutil = __import__("psutil")
        class FakeProc:
            def exe(self): return r"C:\game\MCGame.exe"
            def status(self): return "running"
        with mock.patch.object(real_psutil, "Process", return_value=FakeProc()):
            with self.assertRaises(bh.RpcTimeout):
                tr.invoke({"op": "questfinish", "qid": 1431, "n": 277, "id": "f_sameid0001"}, poll_timeout=0.05)
        self.assertGreaterEqual(len(evals), 2)
        self.assertEqual({e["id"] for e in evals}, {"f_sameid0001"})
        self.assertTrue(all(e["qid"] == 1431 and e["n"] == 277 for e in evals))
        self.assertEqual(tr._worker.n, len(evals))
        self.assertEqual(tr._worker_cmds, 0)  # timed-out call does not count as a successful command

    def test_take_pending_timeout_no_resend(self):
        s = bh.normalize_status(raw_ready([]))
        ic = {"ok": True, "items": [{"key": "4", "qid": 1504, "state": 102, "c": 2, "kinds": [2]}]}
        calls = []
        class PT:
            def invoke(self, cmd, poll_timeout=10.0, allow_pending=False):
                calls.append(dict(cmd))
                if cmd["op"] == "observe":
                    return s
                return {"s": "pending", "at": 1}
        r = bh.BountyRunner(PT(), runs_dir=self.tmp, sleep=lambda s: None)
        out = r.take(wait=0, initcb=ic)
        self.assertEqual(out["outcome"], "timeout")
        self.assertEqual(len([c for c in calls if c["op"] == "rpc"]), 1)
        # second call: same key suppressed, regardless pending outcome
        out2 = r.take(wait=0, initcb=ic)
        self.assertEqual(out2["outcome"], "duplicate_suppressed")
        self.assertEqual(len([c for c in calls if c["op"] == "rpc"]), 1)


class SafetyTests(unittest.TestCase):
    def test_host_imports_no_cua_or_input_modules(self):
        src = (KIT / "bounty_host.py").read_text(encoding="utf-8")
        for bad in ("import pyautogui", "from pyautogui", "win32api", "win32gui", "pynput", "from cua", "import cua"):
            self.assertNotIn(bad, src)
        self.assertNotIn("computer-use", src)

    def test_payload_ascii_and_worst_case_budget(self):
        tpl = bh.TEMPLATE.read_text(encoding="utf-8")
        self.assertTrue(all(ord(c) < 128 for c in tpl))
        self.assertLess(len(tpl.encode()), 6000)
        for cmd in ({"op": "rpc", "method": "finishQuest", "qid": 1431, "n": 277.5, "id": "f_0123456789", "nonce": "n" + "a" * 12},
                    {"op": "rpc", "method": "takeCBQuest", "key": "2", "id": "t_0123456789", "nonce": "n" + "a" * 12},
                    {"op": "move", "x": 1700, "y": 500, "close": False, "expectMapId": 16, "id": "a" + "b" * 10, "nonce": "n" + "c" * 12}):
            code = tpl.replace("__MOLI_CMD__", json.dumps(cmd, separators=(",", ":")))
            self.assertLess(len(code.encode()), bh.PAYLOAD_LIMIT)


class IndependentValidationTests(unittest.TestCase):
    """Independent QA boundary: malformed/missing context must never become ready."""

    def test_empty_player_list_not_ready(self):
        raw = raw_ready([compact_quest(1431, 104, [], None, npc=465)])
        raw["p"] = []
        st = bh.normalize_status(raw)
        self.assertFalse(st["ready"])
        self.assertEqual(st["state"], "unknown")
        self.assertIn("player", st["reason"])

    def test_missing_scene_not_ready(self):
        raw = raw_ready([compact_quest(1431, 104, [], None, npc=465)])
        raw.pop("sc", None)
        st = bh.normalize_status(raw)
        self.assertFalse(st["ready"])
        self.assertEqual(st["state"], "unknown")
        self.assertIn("scene", st["reason"])

    def test_null_scene_and_missing_scene_keys_not_ready(self):
        raw = raw_ready([])
        raw["sc"] = None
        self.assertFalse(bh.normalize_status(raw)["ready"])
        for k in ("m", "ib", "fg", "wk", "pz", "sw"):
            raw = raw_ready([])
            raw["sc"].pop(k)
            st = bh.normalize_status(raw)
            self.assertFalse(st["ready"], k)
            self.assertEqual(st["state"], "unknown")
            self.assertIn("missing_scene_fields", st["reason"])

    def test_scene_bool_types_and_map_types(self):
        for field in ("ib", "fg", "wk", "pz", "sw"):
            for bad in (None, 0, 1, "false", "true", [], {}):
                raw = raw_ready([])
                raw["sc"][field] = bad
                st = bh.normalize_status(raw)
                self.assertFalse(st["ready"], (field, bad))
                self.assertEqual(st["state"], "unknown")
        for bad in (None, -1, 1.5, "abc", True, [], {}):
            raw = raw_ready([])
            raw["sc"]["m"] = bad
            st = bh.normalize_status(raw)
            self.assertFalse(st["ready"], bad)
            self.assertEqual(st["state"], "unknown")
        for good in (0, 16, "35"):
            raw = raw_ready([])
            raw["sc"]["m"] = good
            self.assertTrue(bh.normalize_status(raw)["ready"], good)

    def test_player_length_types_hp_map_qn(self):
        base = raw_ready([])
        self.assertTrue(bh.normalize_status(base)["ready"])
        for length in (0, 1, 5, 10, 12):
            raw = raw_ready([])
            raw["p"] = raw["p"][:length] if length <= 11 else raw["p"] + [1]
            self.assertFalse(bh.normalize_status(raw)["ready"], length)
        for idx, bad in ((0, None), (0, 0), (0, -5), (0, "abc"), (0, True),
                         (1, None), (1, ""), (1, 123), (5, None), (5, "abc"),
                         (6, "nan"), (8, None), (8, -1), (8, 1.5), (10, "NaN")):
            raw = raw_ready([])
            raw["p"][idx] = bad
            st = bh.normalize_status(raw)
            self.assertFalse(st["ready"], (idx, bad))
            self.assertEqual(st["state"], "unknown")
        for bad_qn in (None, 1.5, "abc", True, [], {}, float("nan"), float("inf")):
            raw = raw_ready([])
            raw["qn"] = bad_qn
            self.assertFalse(bh.normalize_status(raw)["ready"], bad_qn)
        for good_signed_qn in (-2, -1, 0, 3, "-1", "0"):
            raw = raw_ready([])
            raw["qn"] = good_signed_qn
            st = bh.normalize_status(raw)
            self.assertTrue(st["ready"], (good_signed_qn, st))
            self.assertEqual(st["qn"], int(good_signed_qn))
        raw = raw_ready([])
        raw["p"] = [33540, "trrrgts", "5", "80", "1", 83014.4, 704, 0, 35, 2000, 250]
        raw["sc"] = {"m": 35, "ib": False, "fg": False, "wk": True, "pz": False, "sw": False}
        raw["qn"] = 3
        st = bh.normalize_status(raw)
        self.assertTrue(st["ready"], st)
        self.assertEqual(st["scene"]["mapId"], 35)
        self.assertEqual(st["player"]["id"], 33540)

    def test_malformed_quest_list_and_rows_not_ready(self):
        raw = raw_ready([])
        raw["q"] = None
        self.assertFalse(bh.normalize_status(raw)["ready"])
        raw = raw_ready([])
        raw["q"] = [["1431", 104]]  # short compact row
        st = bh.normalize_status(raw)
        self.assertFalse(st["ready"])
        self.assertIn("bounty_row", st["reason"])
        raw = raw_ready([])
        raw["q"] = [["", 104, "x", 2, 277, None, [], None]]
        self.assertFalse(bh.normalize_status(raw)["ready"])

    def test_ready_summary_excludes_malformed_or_non_ready_qids(self):
        raw = raw_ready([
            compact_quest(1431, 104, KILL_REQ, [["285", "0"]], npc=465),
            compact_quest(1438, 104, COLLECT_REQ, None, npc=465),
            compact_quest(1429, 103, KILL_REQ, [["285", "5"]], npc=465),
        ])
        st = bh.normalize_status(raw)
        self.assertTrue(st["ready"])
        self.assertEqual(st["summary"]["readyQids"], [1431, 1438])
        self.assertEqual(st["summary"]["inProgressQids"], [1429])
        # Unknown/empty/mixed capture rows never enter readyQids.
        raw2 = raw_ready([
            compact_quest(1431, 104, [], None, npc=465),
            compact_quest(1438, 104, MIXED_CAPTURE_REQ, [["285", "0"], ["286", "0"]], npc=465),
        ])
        st2 = bh.normalize_status(raw2)
        self.assertTrue(st2["ready"])  # context is valid; rows are blocked, not malformed context
        self.assertEqual(st2["summary"]["readyQids"], [])
        self.assertEqual(st2["summary"]["captureQids"], [1438])


class CaptureFilterTests(unittest.TestCase):
    CATALOG = Path("D:/harness工作区/mcgame-data/build/mcgame_data.sqlite")

    def test_static_kind_facts(self):
        for qid, expect in ((1421, False), (1443, False), (1480, False), (1429, True), (1437, True), (1415, True), (1433, True), (1431, True)):
            dec = bh.capture_decision(qid)
            self.assertEqual(dec["eligible_for_take"], expect, (qid, dec))
            self.assertEqual(dec["captureBlock"], qid in (1421, 1443, 1480), (qid, dec))
        self.assertTrue(bh.capture_decision(1421)["captureBlock"])
        self.assertFalse(bh.capture_decision(1437)["captureBlock"])
        self.assertEqual(bh.capture_decision(1437)["kinds"], [2])
        self.assertEqual(bh.capture_decision(1415)["kinds"], [1])

    def test_kind_rules_direct(self):
        self.assertTrue(bh.capture_decision(9001, live_requirements=[{"kind": 1}])["eligible_for_take"])
        self.assertTrue(bh.capture_decision(9002, live_requirements=[{"kind": 2}])["eligible_for_take"])
        d3 = bh.capture_decision(9003, live_requirements=[{"kind": 3}])
        self.assertFalse(d3["eligible_for_take"]); self.assertTrue(d3["captureBlock"])
        mixed = bh.capture_decision(9004, live_requirements=[{"kind": 2}, {"kind": 3}, {"kind": 1}])
        self.assertFalse(mixed["eligible_for_take"]); self.assertTrue(mixed["captureBlock"])
        unknown = bh.capture_decision(990005, live_requirements=[{"kind": 99}])
        self.assertFalse(unknown["eligible_for_take"]); self.assertFalse(unknown["captureBlock"])
        missing = bh.capture_decision(990006, live_requirements=None)
        self.assertFalse(missing["eligible_for_take"]); self.assertIsNone(missing["captureBlock"])
        invalid = bh.capture_decision(990007, live_requirements=[])
        self.assertFalse(invalid["eligible_for_take"])
        self.assertFalse(bh.capture_decision(1421, initcb_kinds=[3])["eligible_for_take"])

    def test_choose_take_rejects_capture_and_keeps_kinds(self):
        st = bh.normalize_status(raw_ready([], qn=3))
        items = [
            {"key": "6", "qid": 1421, "state": 102, "c": 2},
            {"key": "7", "qid": 1480, "state": 102, "c": 2},
            {"key": "10", "qid": 1443, "state": 102, "c": 2},
            {"key": "11", "qid": 1437, "state": 102, "c": 2},
        ]
        chosen, reasons = bh.choose_take(items, st)
        self.assertIsNotNone(chosen)
        self.assertEqual(chosen["key"], "11")
        self.assertEqual(chosen["qid"], 1437)
        self.assertEqual(chosen["eligibility"]["kinds"], [2])
        skipped = {r["key"]: r for r in reasons}
        self.assertEqual(set(skipped), {"6", "7", "10"})
        for k in ("6", "7", "10"):
            self.assertEqual(skipped[k]["skip"], "capture_kind3_forbidden")
            self.assertTrue(skipped[k]["captureBlock"])

    def test_choose_take_accepts_collect_and_kill_and_refuses_mixed_unknown(self):
        st = bh.normalize_status(raw_ready([], qn=3))
        items = [
            {"key": "1", "qid": 1415, "state": 102, "c": 2},
            {"key": "2", "qid": 1437, "state": 102, "c": 2},
        ]
        chosen, reasons = bh.choose_take(items, st)
        self.assertEqual(chosen["qid"], 1415)
        self.assertTrue(chosen["eligibility"]["eligible_for_take"])
        chosen2, reasons2 = bh.choose_take([{"key": "2", "qid": 1437, "state": 102, "c": 2}], st)
        self.assertEqual(chosen2["key"], "2")
        chosen3, reasons3 = bh.choose_take([{"key": "3", "qid": 9004, "state": 102, "c": 2, "require": [{"kind": 2}, {"kind": 3}]}], st)
        self.assertIsNone(chosen3)
        self.assertEqual(reasons3[0]["skip"], "capture_kind3_forbidden")
        chosen4, reasons4 = bh.choose_take([{"key": "4", "qid": 99999999, "state": 102, "c": 2}], st)
        self.assertIsNone(chosen4)
        self.assertEqual(reasons4[0]["skip"], "requirements_unknown_or_invalid")

    def test_names_never_used_for_classification(self):
        st = bh.normalize_status(raw_ready([], qn=3))
        items = [{"key": "1", "qid": 88801, "state": 102, "c": 2, "name": "pet capture butterfly",
                  "require": [{"kind": 2}]}]
        chosen, _ = bh.choose_take(items, st)
        self.assertEqual(chosen["qid"], 88801)
        items2 = [{"key": "2", "qid": 88802, "state": 102, "c": 2, "name": "normal kill",
                   "require": [{"kind": 3}]}]
        chosen2, reasons2 = bh.choose_take(items2, st)
        self.assertIsNone(chosen2)
        self.assertEqual(reasons2[0]["skip"], "capture_kind3_forbidden")

    def test_status_capture_1421_not_ready_or_auto_finish(self):
        raw = raw_ready([compact_quest(1421, 104, [[1, 3, 286, 1, None, None, 286, None]], [["286", "0"]], npc=523, name="beautiful butterfly")], qn=3)
        st = bh.normalize_status(raw)
        q = bh.find_bounty(st, 1421)
        self.assertTrue(q["captureBlock"])
        self.assertEqual(q["decision"], "capture_manual_only")
        self.assertNotIn(1421, st["summary"]["readyQids"])
        self.assertIn(1421, st["summary"]["captureQids"])
        class ObserveOnly:
            def __init__(self, status): self.status, self.calls = status, []
            def invoke(self, cmd, poll_timeout=10.0, allow_pending=False):
                self.calls.append(dict(cmd))
                if cmd.get("op") != "observe":
                    raise AssertionError("capture must not invoke anything but read-only observe")
                return self.status
        nr = ObserveOnly(st)
        r = bh.BountyRunner(nr, runs_dir=Path(tempfile.mkdtemp(prefix="bounty-cap-")), sleep=lambda x: None)
        # finish always takes its own fresh observation; caller-supplied before= is ignored.
        out = r.finish(1421, wait=0, before=st)
        self.assertFalse(out["ok"])
        self.assertEqual(out["outcome"], "capture_manual_only")
        self.assertEqual([c["op"] for c in nr.calls], ["observe"])
        shutil.rmtree(r.runs_dir, ignore_errors=True)


class RpcTimeoutConfigTests(unittest.TestCase):
    def test_parser_and_runner_propagate_rpc_timeout(self):
        a = bh.build_parser().parse_args(["--pid", "22596", "--rpc-timeout", "7.5", "status"])
        self.assertEqual(a.rpc_timeout, 7.5)
        tmp = Path(tempfile.mkdtemp(prefix="bounty-rt-"))
        try:
            tpl = tmp / "tpl.js"; tpl.write_text("var CMD=__MOLI_CMD__;", encoding="utf-8")
            tr = bh.FridaTransport(1, runs_dir=tmp, template=tpl, out_dir=tmp, python=sys.executable, rpc_timeout=7.5)
            self.assertEqual(tr.rpc_timeout, 7.5)
            calls = []
            class T:
                def invoke(self, cmd, poll_timeout=10.0, allow_pending=False):
                    calls.append((cmd, poll_timeout, allow_pending))
                    if cmd["op"] == "rpc":
                        if not allow_pending:
                            raise bh.RpcTimeout("rpc_pending_timeout")
                        return {"s": "pending", "at": 1}
                    return raw_ready([])
            r = bh.BountyRunner(T(), runs_dir=tmp, rpc_timeout=4.25, sleep=lambda x: None)
            with self.assertRaises(bh.RpcTimeout):
                r.rpc("initCB")
            self.assertEqual(calls[-1][1], 4.25)
            self.assertEqual(calls[-1][0]["method"], "initCB")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
