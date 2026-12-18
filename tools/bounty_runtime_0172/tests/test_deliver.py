# -*- coding: utf-8 -*-
"""Offline deliver/retry tests with fake transport; never touches Frida or online game."""
import json, math, shutil, sys, tempfile, unittest
from pathlib import Path
TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parents[1]
sys.path.insert(0, str(TESTS.parent if (TESTS.parent / "bounty_host.py").is_file() else ROOT / "mcgame-kit"))
sys.path.insert(0, str(TESTS))
import bounty_host as bh
from test_bounty_host import raw_ready, compact_quest, KILL_REQ, COLLECT_REQ, MIXED_CAPTURE_REQ, ScriptedGameTransport, official_finish_reply


def q1431(state=104, npc=277):
    kills = [["293", "0"]] if state == 104 else [["293", "5"]]
    return compact_quest(1431, state, [[1, 2, 293, 20, None, None, 293, None]], kills, npc=npc, name="獠牙之主")


def mkstatus(pos=(2293, 1490), state=104, npc=277, mid=9, hp="83014", **scene):
    raw = raw_ready([q1431(state, npc)], hp=hp, **scene)
    raw["p"][8], raw["p"][9], raw["p"][10] = mid, pos[0], pos[1]
    raw["sc"]["m"] = mid
    return bh.normalize_status(raw)


class Clock:
    def __init__(self): self.t = 0.0
    def now(self): return self.t
    def adv(self, n): self.t += max(0.0, n)


class Tr:
    """Offline stand-in for FridaTransport on 0.17.2-era host commands.

    Host finish goes through op=questfinish (official js/moli_quest_finish.js) whose
    reply shape is {s,ret,has,log,qn,p}; legacy op=rpc finishQuest is never sent.
    """
    def __init__(self, sfn, npc=(3181, 555), npc_id=277, map_id=9, on_move=None, on_finish=None):
        self.sfn, self.npc, self.npc_id, self.map_id = sfn, list(npc), npc_id, map_id
        self.calls, self.aids = [], []
        self.on_move = on_move or (lambda: None)
        self.on_finish = on_finish or (lambda cmd: official_finish_reply(1431, qn=-1))
    def invoke(self, cmd, poll_timeout=0, allow_pending=False):
        self.calls.append(dict(cmd)); op = cmd.get("op")
        if op == "observe": return self.sfn()
        if op == "npc":
            if cmd.get("read") is True:
                if cmd.get("id") != self.npc_id or self.npc is None: return {"s": "refused", "r": "n"}
                return {"s": "npc", "id": self.npc_id, "x": self.npc[0], "y": self.npc[1], "busy": False, "m": self.map_id}
            return {"s": "called", "id": cmd.get("id"), "ret": "sent"}
        if op == "move":
            self.on_move(); return {"s": "sent", "method": "closeTo"}
        if op == "questfinish":
            self.aids.append(cmd.get("id")); return self.on_finish(cmd)
        raise AssertionError("unexpected " + str(cmd))

    def writes(self):
        return [c for c in self.calls if c.get("op") == "questfinish"]


class DeliverTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="bounty-deliver-")); self.clock = Clock()
    def tearDown(self): shutil.rmtree(self.tmp, ignore_errors=True)
    def runner(self, tr):
        return bh.BountyRunner(tr, runs_dir=self.tmp, sleep=self.clock.adv, clock=self.clock.now, rpc_timeout=2)

    def test_far_move_then_near_finish_single_official_call(self):
        cur = {"pos": [2293, 1490], "removed": False}
        def sfn(): return bh.normalize_status(raw_ready([])) if cur["removed"] else mkstatus(pos=cur["pos"])
        def moved(): cur["pos"] = [3144, 582]
        def fin(cmd):
            cur["removed"] = True
            return official_finish_reply(1431, qn=-1)
        tr = Tr(sfn, on_move=moved, on_finish=fin)
        out = self.runner(tr).deliver(1431, max_wait=20, poll_interval=0.1, npc_distance=150, arrive_wait=0.2)
        self.assertTrue(out["ok"], out); self.assertEqual(out["outcome"], "success")
        self.assertEqual(len(tr.aids), 1)
        mi = next(i for i, c in enumerate(tr.calls) if c["op"] == "move")
        fi = next(i for i, c in enumerate(tr.calls) if c["op"] == "questfinish")
        self.assertLess(mi, fi)
        self.assertTrue(tr.aids[0].startswith("f_"))
        self.assertEqual(out["response"]["flag"], True)
        self.assertFalse(any(c["op"] == "rpc" for c in tr.calls))

    def test_far_never_arrives_moves_only_no_finish(self):
        cur = {"pos": [2293, 1490]}
        def moved(): cur["pos"] = [3000, 1300]
        tr = Tr(lambda: mkstatus(pos=cur["pos"]), on_move=moved)
        out = self.runner(tr).deliver(1431, max_wait=20, poll_interval=0.1, npc_distance=150, arrive_wait=0.2, attempts=2)
        self.assertFalse(out["ok"]); self.assertEqual(out["outcome"], "approach_attempts_exhausted")
        self.assertEqual(tr.aids, []); self.assertTrue(any(c["op"] == "move" for c in tr.calls))

    def test_battle_wait_no_move_or_finish_during_battle(self):
        cur = {"pos": [2293, 1490], "o": 0, "removed": False}
        def moved(): cur["pos"] = [3144, 582]
        def sfn():
            cur["o"] += 1
            if cur["removed"]: return bh.normalize_status(raw_ready([]))
            if cur["o"] <= 3: return mkstatus(pos=cur["pos"], ib=True, pz=True)
            return mkstatus(pos=cur["pos"])
        def fin(cmd):
            cur["removed"] = True
            return official_finish_reply(1431, qn=-1)
        tr = Tr(sfn, on_move=moved, on_finish=fin)
        out = self.runner(tr).deliver(1431, max_wait=20, poll_interval=0.1, npc_distance=150, arrive_wait=0.2)
        self.assertTrue(out["ok"], out)
        self.assertTrue(any(t.get("note") == "battle_or_paused_wait" for t in out["ticks"]))
        # no move/questfinish while in first 3 battle observations
        move_idx = tr.calls.index(next(c for c in tr.calls if c["op"] == "move"))
        self.assertGreaterEqual(move_idx, 3)
        self.assertTrue(all(c["op"] in ("observe", "move", "npc", "questfinish") for c in tr.calls))

    def test_distance_rejected_then_new_approach_then_success_single_each(self):
        cur = {"pos": [2293, 1490], "moves": 0, "removed": False}
        def sfn(): return bh.normalize_status(raw_ready([])) if cur["removed"] else mkstatus(pos=cur["pos"])
        def moved():
            cur["moves"] += 1
            cur["pos"] = [3144, 582] if cur["moves"] == 1 else [3170, 560]
        def fin(cmd):
            if len(tr.aids) == 1:
                return official_finish_reply(1431, flag=False, info="Cách NPC quá xa.", has=True, log=False)
            cur["removed"] = True
            return official_finish_reply(1431, qn=-1)
        tr = Tr(sfn, on_move=moved, on_finish=fin)
        out = self.runner(tr).deliver(1431, max_wait=30, poll_interval=0.1, npc_distance=150, retry_rejected_distance=True, attempts=3, arrive_wait=0.2)
        self.assertTrue(out["ok"], out); self.assertEqual(out["outcome"], "success")
        self.assertEqual(len(tr.aids), 2); self.assertNotEqual(tr.aids[0], tr.aids[1])
        fi = [i for i, c in enumerate(tr.calls) if c["op"] == "questfinish"]
        mi = [i for i, c in enumerate(tr.calls) if c["op"] == "move"]
        self.assertLess(mi[0], fi[0]); self.assertLess(fi[0], fi[1]); self.assertTrue(any(fi[0] < i < fi[1] for i in mi))
        e = json.loads((self.tmp / "bounty_attempts.json").read_text(encoding="utf-8"))["finish"]["1431"]
        self.assertEqual(e["status"], "success"); self.assertTrue(e["serverReceived"]); self.assertTrue(e["flagConfirmed"])
        self.assertGreaterEqual(len(e["history"]), 1); all_ids = {h["action_id"] for h in e["history"]} | {e["action_id"]}; self.assertEqual(len(all_ids), 2)
        self.assertEqual(e["action_id"], tr.aids[1])

    def test_permanent_and_unknown_rejections_no_retry_move_or_write(self):
        for info, cls in (("Không đủ túi", "permanent"), ("some other reason", "unknown"), ("", "unknown")):
            tmp = Path(tempfile.mkdtemp(prefix="bounty-rej-"))
            try:
                cur = {"pos": [3144, 582]}
                def fin(cmd, info=info): return official_finish_reply(1431, flag=False, info=info, has=True, log=False)
                tr = Tr(lambda: mkstatus(pos=cur["pos"]), on_finish=fin)
                r = bh.BountyRunner(tr, runs_dir=tmp, sleep=lambda s: None)
                out = r.deliver(1431, max_wait=10, poll_interval=0.05, npc_distance=150, retry_rejected_distance=True, attempts=3, arrive_wait=0.1)
                self.assertFalse(out["ok"], (info, out)); self.assertEqual(len(tr.aids), 1, info)
                self.assertEqual([c for c in tr.calls if c["op"] == "move"], [], info)
                e = json.loads((tmp / "bounty_attempts.json").read_text(encoding="utf-8"))["finish"]["1431"]
                self.assertEqual(e["status"], "flag_false"); self.assertEqual(e["reasonClass"], cls, info)
            finally:
                shutil.rmtree(tmp, ignore_errors=True)

    def test_timeout_never_auto_resent_and_json_kept(self):
        tr = Tr(lambda: mkstatus(pos=(3144, 582)), on_finish=lambda cmd: {"s": "pending"})
        r = self.runner(tr)
        out = r.deliver(1431, max_wait=10, poll_interval=0.05, npc_distance=150, retry_rejected_distance=True, attempts=3, arrive_wait=0.1)
        self.assertFalse(out["ok"], out); self.assertEqual(len(set(tr.aids)), 1)
        e = json.loads((self.tmp / "bounty_attempts.json").read_text(encoding="utf-8"))["finish"]["1431"]
        self.assertEqual(e["status"], "timeout")
        r2 = self.runner(tr)
        out2 = r2.finish(1431, wait=0, allow_retry=True, near_npc_id=277, max_distance=150)
        self.assertEqual(out2["outcome"], "duplicate_suppressed"); self.assertEqual(len(set(tr.aids)), 1)

    def test_capture_never_moves_or_finishes(self):
        raw2 = raw_ready([compact_quest(1421, 104, [[1, 3, 286, 1, None, None, 286, None]], [["286", "0"]], npc=523, name="漂亮的蝴蝶")], qn=3)
        st = bh.normalize_status(raw2)
        self.assertTrue(bh.find_bounty(st, 1421)["captureBlock"])
        tr = Tr(lambda: st, npc=(523, 548), npc_id=523, map_id=31)
        out = self.runner(tr).deliver(1421, max_wait=5, npc_distance=150, retry_rejected_distance=True, attempts=3)
        self.assertFalse(out["ok"]); self.assertEqual(out["outcome"], "capture_manual_only")
        self.assertEqual([c for c in tr.calls if c["op"] in ("move", "questfinish")], [])

    def test_crossmap_and_missing_runtime_npc_no_move_no_write(self):
        rawx = raw_ready([compact_quest(1415, 104, COLLECT_REQ, None, npc=465, name="野猪肉")], qn=3)
        st = bh.normalize_status(rawx)
        tr = Tr(lambda: st, npc=(1, 1), npc_id=999, map_id=9)
        out = self.runner(tr).deliver(1415, max_wait=5, npc_distance=150)
        self.assertFalse(out["ok"]); self.assertEqual(out["outcome"], "cross_map_required_no_auto_transfer")
        self.assertEqual([c for c in tr.calls if c["op"] in ("move", "questfinish")], [])
        raw = raw_ready([compact_quest(1431, 104, [[1, 2, 288, 1, None, None, 288, None]], [["288", "0"]], npc=277, name="又是光舞幻蝶")])
        raw["sc"]["m"] = 9
        raw["p"][8] = 9
        s9 = bh.normalize_status(raw)
        tr2 = Tr(lambda: s9, npc=(1, 1), npc_id=999, map_id=9)
        out2 = self.runner(tr2).deliver(1431, max_wait=5, npc_distance=150)
        self.assertFalse(out2["ok"]); self.assertIn(out2["outcome"], ("runtime_npc_missing_or_unknown", "npc_map_mismatch_stop"))
        self.assertEqual([c for c in tr2.calls if c["op"] in ("move", "questfinish")], [])

    def test_unknown_status_and_non104_and_unknown_npc_no_action(self):
        tr = Tr(lambda: {"ready": False, "state": "unknown", "reason": "invalid_player_hp"})
        out = self.runner(tr).deliver(1431, max_wait=5, npc_distance=150)
        self.assertFalse(out["ok"]); self.assertEqual(out["outcome"], "unknown_status_stop")
        self.assertEqual([c for c in tr.calls if c["op"] != "observe"], [])
        tr2 = Tr(lambda: mkstatus(pos=(3144, 582), state=103))
        out2 = self.runner(tr2).deliver(1431, max_wait=5, npc_distance=150)
        self.assertFalse(out2["ok"]); self.assertEqual(out2["outcome"], "refused_not_ready")
        self.assertEqual([c for c in tr2.calls if c["op"] in ("move", "questfinish")], [])
        tr3 = Tr(lambda: mkstatus(pos=(3144, 582)))
        out3 = self.runner(tr3).deliver(999999, max_wait=5, npc_distance=150)
        self.assertEqual(out3["outcome"], "quest_not_found_stop")
        self.assertEqual(tr3.aids, [])

    def test_legacy_unknown_claim_blocks_even_near(self):
        tr = Tr(lambda: mkstatus(pos=(3144, 582)))
        r = self.runner(tr)
        r.attempts.claim("finish", 1431, {"action_id": "f_legacyunknown", "n": 277})
        out = r.finish(1431, wait=0, allow_retry=True, near_npc_id=277, max_distance=150)
        self.assertEqual(out["outcome"], "duplicate_suppressed"); self.assertEqual(tr.aids, [])

    def test_legacy_explicit_flag_false_migrates_preserves_history_and_retries(self):
        tmp2 = Path(tempfile.mkdtemp(prefix="bounty-legacy-"))
        try:
            (tmp2 / "bounty_attempts.json").write_text(json.dumps({"take": {}, "finish": {"1431": {"action_id": "f_evidence", "n": 277, "at": "old"}}}), encoding="utf-8")
            log = {"phase": "finish", "action_id": "f_evidence", "qid": 1431, "n": 277, "outcome": "flag_false",
                   "rpc": {"s": "resolved", "p": {"flag": False, "info": "Cách NPC quá xa."}},
                   "response": {"flag": False, "info": "Cách NPC quá xa."},
                   "before": {"player": {"posX": "2293", "posY": "1490"}, "scene": {"mapId": 9}}}
            (tmp2 / "finish_old.json").write_text(json.dumps(log, ensure_ascii=False), encoding="utf-8")
            view = bh.AttemptStore(tmp2 / "bounty_attempts.json").attempt_view("finish", 1431)
            self.assertEqual(view["status"], "flag_false"); self.assertTrue(view["serverReceived"]); self.assertTrue(view["flagConfirmed"])
            self.assertEqual(view["reasonClass"], "distance"); self.assertEqual(view["history"][0]["action_id"], "f_evidence")
            st = {"removed": False}
            def sfn(): return bh.normalize_status(raw_ready([])) if st["removed"] else mkstatus(pos=(3144, 582))
            def fin(cmd):
                st["removed"] = True
                return official_finish_reply(1431, qn=-1)
            tr = Tr(sfn, on_finish=fin)
            newer = bh.BountyRunner(tr, runs_dir=tmp2, sleep=lambda s: None)
            out = newer.finish(1431, wait=0, near_npc_id=277, max_distance=150, allow_retry=True)
            self.assertTrue(out["ok"], out); self.assertEqual(out["outcome"], "success")
            e = json.loads((tmp2 / "bounty_attempts.json").read_text(encoding="utf-8"))["finish"]["1431"]
            self.assertEqual(e["status"], "success"); self.assertGreaterEqual(len(e["history"]), 1)
            self.assertEqual(e["history"][0]["action_id"], "f_evidence"); self.assertNotEqual(e["action_id"], "f_evidence")
            self.assertEqual(e["retryOf"], "f_evidence")
        finally:
            shutil.rmtree(tmp2, ignore_errors=True)

    def test_same_position_distance_rejection_blocks_until_moved(self):
        cur = {"pos": [3144, 582], "removed": False}
        def sfn(): return bh.normalize_status(raw_ready([])) if cur["removed"] else mkstatus(pos=cur["pos"])
        def fin(cmd):
            cur["removed"] = True
            return official_finish_reply(1431, qn=-1)
        tr = Tr(sfn, on_finish=fin)
        r = self.runner(tr)
        r.attempts.claim("finish", 1431, {"action_id": "f_old", "n": 277})
        r.attempts.record_result("finish", 1431, {"status": "flag_false", "serverReceived": True, "flagConfirmed": True,
            "response": {"flag": False, "info": "too far"}, "reason": "too far", "reasonClass": "distance",
            "rejectedContext": {"mapId": 9, "posX": 3144, "posY": 582, "n": 277}})
        out = r.finish(1431, wait=0, allow_retry=True, near_npc_id=277, max_distance=150)
        self.assertEqual(out["outcome"], "retry_refused"); self.assertIn("position_unchanged", out["reason"])
        self.assertEqual(tr.aids, [])
        # moved to a new near position -> allowed exactly one new attempt (host re-reads fresh status/NPC)
        cur["pos"] = [3170, 560]
        out2 = r.finish(1431, wait=0, allow_retry=True, near_npc_id=277, max_distance=150)
        self.assertTrue(out2["ok"], out2)
        self.assertEqual(out2["outcome"], "success")
        self.assertEqual(len(tr.aids), 1)

    def test_retry_requires_allow_flag_and_matching_npc_threshold(self):
        cur = {"pos": [3144, 582]}
        tr = Tr(lambda: mkstatus(pos=cur["pos"]))
        r = self.runner(tr)
        r.attempts.claim("finish", 1431, {"action_id": "f_old", "n": 277})
        r.attempts.record_result("finish", 1431, {"status": "flag_false", "serverReceived": True, "flagConfirmed": True,
            "response": {"flag": False, "info": "too far"}, "reason": "too far", "reasonClass": "distance",
            "rejectedContext": {"mapId": 9, "posX": 3144, "posY": 582, "n": 277}})
        # without allow_retry: suppressed
        self.assertEqual(r.finish(1431, wait=0)["outcome"], "duplicate_suppressed")
        # wrong near npc id -> refused
        self.assertEqual(r.finish(1431, wait=0, allow_retry=True, near_npc_id=999, max_distance=150)["outcome"], "retry_refused")
        # near_npc_id omitted: uses finishNpc=277, but position unchanged -> refused
        self.assertEqual(r.finish(1431, wait=0, allow_retry=True)["outcome"], "retry_refused")
        self.assertEqual(tr.aids, [])
        # moved but far beyond threshold -> refused; host ignores any caller-supplied proof
        cur["pos"] = [3181 + 400, 555]
        out_far = r.finish(1431, wait=0, allow_retry=True, near_npc_id=277, max_distance=150)
        self.assertEqual(out_far["outcome"], "retry_refused")
        self.assertEqual(out_far["reason"], "too_far")
        self.assertEqual(tr.aids, [])

    def test_retry_budget_caps_at_two_distinct_actions_total(self):
        cur = {"pos": [3144, 582]}
        tr = Tr(lambda: mkstatus(pos=cur["pos"]))
        r = self.runner(tr)
        r.attempts.claim("finish", 1431, {"action_id": "f_first", "n": 277})
        r.attempts.record_result("finish", 1431, {"status": "flag_false", "serverReceived": True, "flagConfirmed": True,
            "response": {"flag": False, "info": "too far"}, "reason": "too far", "reasonClass": "distance",
            "rejectedContext": {"mapId": 9, "posX": 3144, "posY": 582, "n": 277}})
        # Simulate one already-consumed retry: history has a second distinct action id -> budget exhausted.
        r.attempts.record_result("finish", 1431, {"history": [{"action_id": "f_first", "status": "flag_false"}], "action_id": "f_second"})
        r.attempts.data["finish"]["1431"]["history"] = [{"action_id": "f_first", "status": "flag_false"}]
        cur["pos"] = [3170, 560]
        out = r.finish(1431, wait=0, allow_retry=True, near_npc_id=277, max_distance=150)
        self.assertEqual(out["outcome"], "retry_refused")
        self.assertEqual(out["reason"], "retry_budget_exhausted_max_two_actions_total")
        self.assertEqual(tr.aids, [])

    def test_manual_timeout_retry_allowed_once_for_recorded_timeout(self):
        cur = {"pos": [3144, 582], "removed": False}
        def sfn(): return bh.normalize_status(raw_ready([])) if cur["removed"] else mkstatus(pos=cur["pos"])
        def fin(cmd):
            cur["removed"] = True
            return official_finish_reply(1431, qn=-1)
        tr = Tr(sfn, on_finish=fin)
        r = self.runner(tr)
        r.attempts.claim("finish", 1431, {"action_id": "f_timeoutold", "n": 277})
        r.attempts.record_result("finish", 1431, {"status": "timeout", "serverReceived": False, "flagConfirmed": False, "outcome": "timeout", "action_id": "f_timeoutold"})
        # Without the explicit manual switch: suppressed.
        self.assertEqual(r.finish(1431, wait=0, allow_retry=True, near_npc_id=277, max_distance=150)["outcome"], "duplicate_suppressed")
        self.assertEqual(tr.aids, [])
        # With manual_retry_timeout: exactly one new action id; history keeps old timeout.
        out = r.finish(1431, wait=0, allow_retry=True, near_npc_id=277, max_distance=150, manual_retry_timeout=True)
        self.assertTrue(out["ok"], out)
        self.assertEqual(len(tr.aids), 1)
        self.assertTrue(out.get("manualRetryTimeout"))
        e = json.loads((self.tmp / "bounty_attempts.json").read_text(encoding="utf-8"))["finish"]["1431"]
        self.assertEqual(e["status"], "success")
        self.assertEqual(e["retryOf"], "f_timeoutold")
        self.assertEqual(e["attemptCount"], 2)
        # A fresh timeout state that already has two distinct action ids must still be refused.
        tmp2 = Path(tempfile.mkdtemp(prefix="bounty-manual-budget-"))
        try:
            r2 = bh.BountyRunner(Tr(lambda: mkstatus(pos=(3144, 582))), runs_dir=tmp2, sleep=lambda s: None)
            r2.attempts.claim("finish", 1431, {"action_id": "f_first", "n": 277})
            r2.attempts.record_result("finish", 1431, {"status": "timeout", "action_id": "f_first"})
            r2.attempts.data["finish"]["1431"]["history"] = [{"action_id": "f_first", "status": "timeout"}]
            r2.attempts.data["finish"]["1431"]["action_id"] = "f_second"
            out2 = r2.finish(1431, wait=0, allow_retry=True, near_npc_id=277, max_distance=150, manual_retry_timeout=True)
            self.assertEqual(out2["outcome"], "retry_refused")
            self.assertEqual(out2["reason"], "retry_budget_exhausted_max_two_actions_total")
        finally:
            shutil.rmtree(tmp2, ignore_errors=True)

    def test_manual_timeout_retry_is_not_permitted_for_non_timeout_prior(self):
        tr = Tr(lambda: mkstatus(pos=(3144, 582)))
        r = self.runner(tr)
        r.attempts.claim("finish", 1431, {"action_id": "f_old", "n": 277})
        r.attempts.record_result("finish", 1431, {"status": "flag_false", "serverReceived": True, "flagConfirmed": True,
            "response": {"flag": False, "info": "Không đủ túi"}, "reason": "Không đủ túi", "reasonClass": "permanent"})
        out = r.finish(1431, wait=0, allow_retry=True, near_npc_id=277, max_distance=150, manual_retry_timeout=True)
        self.assertEqual(out["outcome"], "retry_refused")
        self.assertIn("only_for_recorded_timeout", out["reason"])
        self.assertEqual(tr.aids, [])

if __name__ == "__main__":
    unittest.main(verbosity=2)
