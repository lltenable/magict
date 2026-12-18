# -*- coding: utf-8 -*-
"""Offline tests for the 0.17.2 blue-flag refresh, the 'flag' ledger bucket and dynamic hunt order.

All loop/ledger tests use tempfile directories; no real runs directory, no Frida, no game.
The template tests run the real ASCII JS in Node's vm with a stubbed ScreenManager/game.
"""
import contextlib
import copy
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))
import test_loop_0172 as T  # noqa: E402
from test_loop_0172 import World, LoopTestBase, mk_quest, kill_req, status_of, KIT  # noqa: E402

import bounty_host as bh  # noqa: E402
import bounty_hunt_0172 as hunt  # noqa: E402
import bounty_loop_0172 as loop  # noqa: E402
import bounty_board_0172 as board_mod  # noqa: E402
import bounty_0172 as a172  # noqa: E402

FLAGS_JS = KIT / "js" / "moli_q0172_flags.js"


def empty_reply():
    return {"s": "resolved", "f": True, "items": [], "n": 0, "t": 1, "info": None, "skipped": []}


# ---------------------------- template: static ----------------------------

class FlagsTemplateStaticTests(unittest.TestCase):
    def setUp(self):
        self.raw = FLAGS_JS.read_bytes()
        self.src = self.raw.decode("ascii")

    def test_ascii_and_size_budget(self):
        self.assertLess(len(self.raw), 6144)
        self.assertTrue(all(b < 128 for b in self.raw))
        self.assertTrue(self.src.startswith("(function(){"))
        self.assertTrue(self.src.rstrip().endswith("})()"))
        self.assertIn("return JSON.stringify({ok:true,nonce:O.nonce})", self.src)

    def test_worst_case_cmd_substitution_budget(self):
        cmds = [
            {"op": "cbflag", "k": 3, "id": "r_" + "R" * 60, "nonce": "n" + "N" * 32},
            {"op": "cbflagcount", "k": 5, "nonce": "n" + "N" * 32},
            {"op": "cbflagcount", "k": 3},
        ]
        for cmd in cmds:
            code = self.src.replace("__MOLI_CMD__", json.dumps(cmd, separators=(",", ":")))
            self.assertLess(len(code.encode("utf-8")), 6144, cmd)

    def test_only_official_initCBByItem_ask_and_readonly_count(self):
        self.assertEqual(self.src.count("g.ask("), 1)
        self.assertIn('g.ask("initCBByItem",[k])', self.src)
        self.assertIn('C.op==="cbflagcount"', self.src)
        self.assertIn('C.op==="cbflag"', self.src)
        self.assertIn("g.itemNum(T,it)", self.src)
        self.assertIn("__moliCB", self.src)
        self.assertIn("ScreenManager.prototype", self.src)
        for bad in ("net.call", "net.notify", "useItemGold", "stopAuto", "startAuto", "takeCBQuest",
                    'g.ask("initCB"', "quests.finish", "useTransport", "cancelQuest", "setInterval",
                    "eval(", "Function(", "require(", "XMLHttpRequest", "fetch("):
            self.assertNotIn(bad, self.src, bad)
        # the only file write is the shared result channel used by every template
        self.assertEqual(self.src.count("writeStringToFile"), 1)
        self.assertIn('F="moli-bounty-result.json"', self.src)


# ---------------------------- template: real JS in Node vm ----------------------------

FLAGS_HARNESS = r"""
const fs=require('fs'),vm=require('vm');
const tpl=fs.readFileSync(process.argv[2],'utf8');
let count=1880, itemNumThrows=false;
const asks=[],resolvers=[];
class SM{constructor(){this.current={name:'world',game:null}} get active(){return this.current}}
const g={player:{id:1},
  itemNum:function(t,it){if(itemNumThrows)throw new Error('boom');if(t!==29)return null;return it===1332?count:null;},
  ask:function(name,args){asks.push([name,args]);
    if(name!=='initCBByItem')return Promise.resolve(null);
    count=count-1;
    return new Promise((res,rej)=>{resolvers.push({res,rej});});
  }
};
const sm=new SM();sm.current.game=g;
const written={last:null};
const ctx={Promise,Date,JSON,String,Number,Object,Array,Math,isFinite,Error,
  System:{get:()=>({ScreenManager:SM})},
  jsb:{fileUtils:{getWritablePath:()=>'',writeStringToFile:(t)=>{written.last=t;return true}}}};
const sandbox=vm.createContext(ctx);
function run(cmd){return JSON.parse(vm.runInContext(tpl.replace('__MOLI_CMD__',JSON.stringify(cmd)),sandbox));}
function V(){return JSON.parse(written.last).v}
function cacheKeys(){try{return Object.keys(ctx.__moliCB.calls)}catch(e){return null}}
(async()=>{
  const out={};
  out.warm=run({op:'cbflagcount',k:3,nonce:'n0'});out.warmV=V();
  sm.active;
  out.cnt=run({op:'cbflagcount',k:3,nonce:'n1'});out.cntV=V();
  out.asksAfterCount=asks.length;
  out.badK=run({op:'cbflagcount',k:9,nonce:'n2'});out.badKV=V();
  count=0;
  out.noflag=run({op:'cbflag',k:3,id:'r_zero',nonce:'n3'});out.noflagV=V();
  out.asksAfterNoflag=asks.length;
  out.cacheAfterNoflag=cacheKeys();
  out.noflagAgain=run({op:'cbflag',k:3,id:'r_zero',nonce:'n4'});out.noflagAgainV=V();
  out.asksAfterNoflagAgain=asks.length;
  itemNumThrows=true;
  out.unknown=run({op:'cbflagcount',k:3,nonce:'n5'});out.unknownV=V();
  itemNumThrows=false;
  count=1880;
  out.flag1=run({op:'cbflag',k:3,id:'r_one',nonce:'n6'});out.flag1V=V();
  out.asksAfterFirst=asks.length;
  out.askCall=asks[0]||null;
  out.cacheAfterPending=cacheKeys();
  out.flag1Again=run({op:'cbflag',k:3,id:'r_one',nonce:'n7'});out.flag1AgainV=V();
  out.asksAfterCached=asks.length;
  out.resolverCount=resolvers.length;
  resolvers[0].res({f:true,n:1,t:2,data:{'9':{qid:1500,state:102,require:[{kind:2}]},'10':{qid:1501,state:103,require:[{kind:2},{kind:3}]}}});
  await new Promise(r=>setTimeout(r,0));
  out.resolved=run({op:'cbflag',k:3,id:'r_one',nonce:'n8'});out.resolvedV=V();
  out.asksAfterResolved=asks.length;
  out.cntAfter=run({op:'cbflagcount',k:3,nonce:'n9'});out.cntAfterV=V();
  out.badId=run({op:'cbflag',k:3,id:'x bad',nonce:'n10'});out.badIdV=V();
  out.badOp=run({op:'transport',nonce:'n11'});out.badOpV=V();
  out.asksFinal=asks.length;
  out.countFinal=count;
  process.stdout.write(JSON.stringify(out));
})().catch(e=>{process.stderr.write(String(e&&e.stack||e));process.exit(1)});
"""


@unittest.skipUnless(shutil.which("node"), "node not available")
class FlagsTemplateRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="flags-tpl-"))
        js = cls.tmp / "harness.js"
        js.write_text(FLAGS_HARNESS, encoding="utf-8")
        proc = subprocess.run(["node", str(js), str(FLAGS_JS)], capture_output=True, text=True, timeout=30)
        if proc.returncode != 0:
            raise AssertionError("node harness failed: " + proc.stderr)
        cls.out = json.loads(proc.stdout)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_count_is_readonly_and_reports_tristate(self):
        o = self.out
        self.assertEqual(o["warmV"], {"s": "unknown", "r": "no_active"})
        self.assertEqual(o["cntV"], {"s": "ok", "known": True, "flagCount": 1880, "itemId": 1332, "k": 3})
        self.assertEqual(o["asksAfterCount"], 0)
        self.assertEqual(o["badKV"], {"s": "refused", "r": "k"})
        self.assertEqual(o["unknownV"], {"s": "ok", "known": False, "flagCount": None, "itemId": 1332,
                                        "k": 3, "r": "count_unknown"})
        self.assertEqual(o["cntAfterV"]["flagCount"], 1879)
        self.assertEqual(o["asksFinal"], 1)

    def test_zero_flag_refused_locally_without_ask_or_cache_entry(self):
        o = self.out
        v = o["noflagV"]
        self.assertEqual((v["s"], v["r"], v["flagCount"], v["itemId"], v["k"]), ("refused", "no_flag", 0, 1332, 3))
        self.assertEqual(o["asksAfterNoflag"], 0)
        self.assertEqual(o["cacheAfterNoflag"], [])
        self.assertEqual(o["noflagAgainV"], v)
        self.assertEqual(o["asksAfterNoflagAgain"], 0)

    def test_present_flag_calls_only_initCBByItem_and_caches_by_action_id(self):
        o = self.out
        self.assertEqual(o["flag1V"]["s"], "pending")
        self.assertEqual(o["asksAfterFirst"], 1)
        self.assertEqual(o["askCall"], ["initCBByItem", [3]])
        self.assertEqual(o["resolverCount"], 1)
        self.assertIn("r_one", o["cacheAfterPending"])
        self.assertEqual(o["flag1AgainV"], o["flag1V"])
        self.assertEqual(o["asksAfterCached"], 1)
        r = o["resolvedV"]
        self.assertEqual((r["s"], r["f"], r["n"], r["t"]), ("resolved", True, 1, 2))
        self.assertEqual((r["itemId"], r["k"], r["flagBefore"], r["flagAfter"], r["consumed"]), (1332, 3, 1880, 1879, 1))
        self.assertEqual([(i["key"], i["qid"], i["state"], i["kinds"], i["kindsUnknown"]) for i in r["items"]],
                         [("9", 1500, 102, [2], False), ("10", 1501, 103, [2, 3], False)])
        self.assertEqual(o["asksAfterResolved"], 1)
        self.assertEqual(o["countFinal"], 1879)
        self.assertEqual(o["badIdV"], {"s": "refused", "r": "id"})
        self.assertEqual(o["badOpV"], {"s": "refused", "r": "op"})


# ---------------------------- Board.flag_count ----------------------------

class _StubTransport:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def invoke(self, cmd, poll_timeout=0, allow_pending=False):
        self.calls.append(dict(cmd))
        r = self.replies.pop(0) if self.replies else {"s": "unknown", "r": "no_active"}
        if isinstance(r, Exception):
            raise r
        return r


class BoardFlagCountTests(unittest.TestCase):
    def test_ok_numeric_count_and_payload_shape(self):
        tr = _StubTransport([{"s": "ok", "known": True, "flagCount": 1880, "itemId": 1332, "k": 3}])
        out = board_mod.Board0172.from_transport(tr).flag_count(3)
        self.assertTrue(out["ok"])
        self.assertTrue(out["known"])
        self.assertEqual((out["count"], out["itemId"], out["k"]), (1880, 1332, 3))
        self.assertEqual(tr.calls, [{"op": "cbflagcount", "k": 3}])

    def test_zero_is_ok_known_zero_not_unknown(self):
        tr = _StubTransport([{"s": "ok", "known": True, "flagCount": 0, "itemId": 1332, "k": 3}])
        out = board_mod.Board0172.from_transport(tr).flag_count(3)
        self.assertTrue(out["ok"])
        self.assertEqual(out["count"], 0)

    def test_unknown_or_malformed_count_is_not_ok(self):
        for reply in ({"s": "ok", "known": False, "flagCount": None, "itemId": 1332, "k": 3, "r": "count_unknown"},
                      {"s": "ok", "known": True, "flagCount": "many", "itemId": 1332, "k": 3},
                      {"s": "ok", "known": True, "flagCount": True, "itemId": 1332, "k": 3},
                      {"s": "ok", "known": True, "flagCount": -1, "itemId": 1332, "k": 3}):
            out = board_mod.Board0172.from_transport(_StubTransport([reply])).flag_count(3)
            self.assertFalse(out["ok"], reply)
            self.assertFalse(out["known"], reply)
            self.assertIsNone(out["count"], reply)
            self.assertTrue(out["reason"], reply)

    def test_unknown_context_then_ok_retries_same_readonly_probe(self):
        tr = _StubTransport([{"s": "unknown", "r": "no_active"},
                             {"s": "ok", "known": True, "flagCount": 7, "itemId": 1332, "k": 3}])
        out = board_mod.Board0172.from_transport(tr).flag_count(3, poll_timeout=2.0)
        self.assertTrue(out["ok"])
        self.assertEqual(out["count"], 7)
        self.assertEqual(len(tr.calls), 2)
        self.assertTrue(all(c == {"op": "cbflagcount", "k": 3} for c in tr.calls))

    def test_refused_bad_k_and_exception_never_claimable(self):
        tr = _StubTransport([])
        b = board_mod.Board0172.from_transport(tr)
        self.assertEqual(b.flag_count(9)["reason"], "bad_k")
        self.assertEqual(b.flag_count(True)["reason"], "bad_k")
        self.assertEqual(b.flag_count(3, poll_timeout=float("nan"))["reason"], "bad_poll_timeout")
        self.assertEqual(tr.calls, [])
        out = board_mod.Board0172.from_transport(_StubTransport([RuntimeError("worker gone")])).flag_count(3)
        self.assertFalse(out["ok"])
        self.assertTrue(out["reason"].startswith("transport_error:worker gone"))
        out2 = board_mod.Board0172.from_transport(_StubTransport([{"s": "refused", "r": "k"}])).flag_count(3)
        self.assertFalse(out2["ok"])
        self.assertEqual(out2["reason"], "k")


# ---------------------------- loop: refresh flows ----------------------------

class FlagRefreshLoopTests(LoopTestBase):
    def _wild_q(self):
        return mk_quest(1417, 103, [2], [kill_req(297, 15, 15), kill_req(292, 15, 15)], finishNpc=446)

    def test_no_flag_precheck_does_not_refresh_claim_or_touch_ledger(self):
        w = World(map_id=16, quests=[])
        w.flag_count = 0
        w.board_handler = lambda ww, cmd: empty_reply()
        r, tr, ft = self.make(w)
        before = copy.deepcopy(r.attempts.data)
        report = self.run_loop(r, ft, max_cycles=3)
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["outcome"], "idle_nothing_to_do")
        self.assertEqual(w.flag_calls, [])
        self.assertEqual([c.get("k") for c in w.flag_checks], [3])
        ops = tr.ops()
        self.assertEqual(ops.count("cbflagcount"), 1)
        self.assertEqual(ops.count("cbflag"), 0)
        self.assertEqual(r.attempts.data, before)
        self.assertNotIn("flag", r.attempts.data)
        self.assertEqual(report["usageLog"], [])
        self.assertEqual(report["refreshes"], [])
        rt = [t for t in report["ticks"] if t.get("refresh")]
        self.assertEqual(len(rt), 1)
        self.assertEqual(rt[0]["refresh"]["outcome"], "no_flag")
        self.assertEqual(rt[0]["refresh"]["flagCount"], 0)
        self.assertIs(rt[0]["refresh"]["claimed"], False)
        self.assertIs(rt[0]["refresh"]["serverReceived"], False)
        self.assertEqual(rt[0]["action"], "take_refresh_no_flag_go_hunt")
        self.assertEqual(rt[0]["take"]["op"], "cbflagcount")

    def test_unknown_or_failed_precheck_does_not_refresh_or_claim(self):
        for label, count_handler in (
            ("unknown", lambda ww, cmd: {"s": "ok", "known": False, "flagCount": None, "itemId": 1332, "k": 3, "r": "count_unknown"}),
            ("raises", lambda ww, cmd: (_ for _ in ()).throw(RuntimeError("worker gone"))),
        ):
            w = World(map_id=16, quests=[])
            w.flag_count = 5
            w.flag_count_handler = count_handler
            w.board_handler = lambda ww, cmd: empty_reply()
            r, tr, ft = self.make(w, sub=label)
            before = copy.deepcopy(r.attempts.data)
            report = self.run_loop(r, ft, max_cycles=2, log_path=self.tmp / label / "loop.json")
            self.assertEqual(w.flag_calls, [], label)
            self.assertEqual(tr.ops().count("cbflag"), 0, label)
            self.assertEqual(tr.ops().count("cbflagcount"), 1, label)
            self.assertEqual(r.attempts.data, before, label)
            self.assertEqual(report["usageLog"], [], label)
            self.assertEqual(report["refreshes"], [], label)
            rt = [t for t in report["ticks"] if t.get("refresh")]
            self.assertEqual(len(rt), 1, label)
            self.assertEqual(rt[0]["refresh"]["outcome"], "precheck_failed", label)
            self.assertIs(rt[0]["refresh"]["claimed"], False, label)
            self.assertEqual(rt[0]["action"], "take_refresh_precheck_failed_go_hunt", label)
            if label == "unknown":
                self.assertEqual(rt[0]["refresh"]["reason"], "count_unknown")
            else:
                self.assertIn("transport_error", rt[0]["refresh"]["reason"])
            self.assertTrue(report["ok"], report)

    def test_no_safe_candidate_with_flag_refreshes_once_and_takes_new_candidate(self):
        w = World(map_id=16, quests=[])
        w.flag_count = 3

        def board(ww, cmd):
            if cmd.get("op") == "cbrefresh":
                return {"s": "resolved", "f": True, "n": 1, "t": 2, "info": None, "skipped": [],
                        "items": [{"key": "9", "qid": 1500, "state": 102, "kinds": [2], "kindsUnknown": False,
                                   "name": "新悬赏"}]}
            return empty_reply()

        def take(ww, cmd):
            ww.quests.append(mk_quest(int(cmd["qid"]), 103, [2], [kill_req(297, 5, 5)], finishNpc=277))
            return {"s": "resolved", "f": True, "i": "9", "info": None, "ret": True}

        w.board_handler = board
        w.take_handler = take
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=2, max_refresh_per_run=1)
        self.assertEqual(report["outcome"], "max_cycles")
        self.assertEqual(w.flag_count, 2)
        self.assertEqual(len(w.flag_calls), 1)
        sent = w.flag_calls[0]
        self.assertEqual((sent.get("op"), sent.get("k")), ("cbflag", 3))
        self.assertTrue(str(sent.get("id")).startswith("r_"))
        self.assertEqual(w.flag_claim_at_send, [True])
        self.assertEqual(w.claim_at_send, [True])
        self.assertEqual(w.flag_checks[0]["op"], "cbflagcount")
        ops = tr.ops()
        self.assertEqual(ops.count("cbflagcount"), 1)
        self.assertEqual(ops.count("cbflag"), 1)
        self.assertEqual(ops.count("cbtake"), 1)
        self.assertLess(ops.index("cbflagcount"), ops.index("cbflag"))
        self.assertLess(ops.index("cbflag"), ops.index("cbtake"))
        aid = sent["id"]
        self.assertEqual(len(report["usageLog"]), 1)
        u = report["usageLog"][0]
        self.assertEqual(u["actionId"], aid)
        self.assertEqual((u["before"], u["after"], u["consumed"]), (3, 2, 1))
        self.assertEqual((u["beforeCount"], u["afterCount"]), (3, 2))
        self.assertEqual((u["itemId"], u["k"], u["name"]), (1332, 3, "东玄令旗(蓝)"))
        self.assertEqual(u["outcome"], "success")
        self.assertEqual(u["reason"], "no_safe_candidates")
        self.assertEqual((u["s"], u["f"]), ("resolved", True))
        self.assertEqual(u["reply"]["s"], "resolved")
        self.assertEqual(u["reply"]["flagBefore"], 3)
        self.assertEqual(u["reply"]["flagAfter"], 2)
        self.assertEqual(u["reply"]["consumed"], 1)
        self.assertEqual([c["qid"] for c in u["candidates"]], [1500])
        self.assertEqual(len(report["refreshes"]), 1)
        re_ = report["refreshes"][0]
        self.assertEqual(re_["actionId"], aid)
        self.assertEqual((re_["beforeCount"], re_["afterCount"], re_["consumed"]), (3, 2, 1))
        self.assertEqual([(c["key"], c["qid"], c["kinds"]) for c in re_["candidates"]], [("9", 1500, [2])])
        # ledger: flag bucket final success, take bucket success
        stored = r.attempts.data["flag"][aid]
        self.assertEqual(stored["status"], "success")
        self.assertEqual((stored["beforeCount"], stored["afterCount"], stored["consumed"]), (3, 2, 1))
        self.assertEqual((stored["k"], stored["itemId"]), (3, 1332))
        self.assertEqual(r.attempts.data["take"]["9"]["status"], "success")
        self.assertEqual(r.attempts.data["take"]["9"]["qid"], 1500)
        self.assertEqual(len(report["taken"]), 1)
        t = report["taken"][0]
        self.assertEqual((t["key"], t["qid"], t["state"], t["confirmed"]), ("9", 1500, 103, True))
        self.assertTrue(t["actionId"].startswith("t_"))
        actions = [x["action"] for x in report["ticks"]]
        self.assertIn("take_refresh_ok", actions)
        self.assertIn("take_success", actions)
        self.assertLess(actions.index("take_refresh_ok"), actions.index("take_success"))
        self.assertIn("auto_enabled_fight_in_place", actions)
        # second refresh never sent: budget 1 reached, limit recorded
        lim = [x for x in report["ticks"] if (x.get("refresh") or {}).get("outcome") == "limit"]
        self.assertEqual(len(lim), 1)
        self.assertEqual(lim[0]["refresh"]["count"], 1)

    def test_board_flag_false_with_flag_refreshes_and_takes(self):
        w = World(map_id=16, quests=[])
        w.flag_count = 1

        def board(ww, cmd):
            if cmd.get("op") == "cbrefresh":
                return {"s": "resolved", "f": True, "n": 1, "t": 2, "info": None, "skipped": [],
                        "items": [{"key": "5", "qid": 1441, "state": 102, "kinds": [2], "kindsUnknown": False}]}
            return {"s": "resolved", "f": False, "info": "no_candidates", "items": [], "n": 0, "t": 1}

        def take(ww, cmd):
            ww.quests.append(mk_quest(int(cmd["qid"]), 103, [2], [kill_req(297, 5, 5)], finishNpc=277))
            return {"s": "resolved", "f": True, "i": "5", "info": None, "ret": True}

        w.board_handler = board
        w.take_handler = take
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=1, max_refresh_per_run=1)
        self.assertEqual([(t["key"], t["qid"]) for t in report["taken"]], [("5", 1441)])
        self.assertEqual(len(w.flag_calls), 1)
        self.assertEqual(w.flag_claim_at_send, [True])
        self.assertEqual(w.flag_count, 0)
        self.assertEqual(report["usageLog"][0]["reason"], "board_f_false")
        self.assertEqual(report["usageLog"][0]["outcome"], "success")
        self.assertEqual((report["usageLog"][0]["before"], report["usageLog"][0]["after"]), (1, 0))
        self.assertEqual(r.attempts.data["flag"][report["usageLog"][0]["actionId"]]["status"], "success")
        self.assertEqual(r.attempts.data["take"]["5"]["status"], "success")

    def test_refresh_server_flag_false_records_usage_and_goes_hunt_without_retry(self):
        w = World(map_id=31, quests=[self._wild_q()])
        w.flag_count = 5
        w.board_handler = lambda ww, cmd: empty_reply()

        def flag(ww, cmd):
            ww.flag_calls.append(dict(cmd))
            return {"s": "resolved", "f": False, "info": "refresh cooldown", "n": 0, "t": 0, "items": [],
                    "skipped": [], "itemId": 1332, "k": 3, "flagBefore": 5, "flagAfter": 4, "consumed": 1}

        w.flag_handler = flag
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=3)
        self.assertFalse(report["ok"])
        self.assertEqual(report["outcome"], "max_cycles")
        self.assertTrue(report["lastError"].startswith("refresh_flag_false:"))
        self.assertEqual(len(w.flag_calls), 1)
        self.assertEqual(w.flag_claim_at_send, [True])
        ops = tr.ops()
        self.assertEqual(ops.count("cbflagcount"), 1)
        self.assertEqual(ops.count("cbflag"), 1)
        self.assertIn("transport", ops)
        self.assertIn("autostart", ops)
        self.assertEqual(w.autostart_calls, 1)
        self.assertEqual(w.map_id, 16)
        self.assertEqual(len(report["usageLog"]), 1)
        u = report["usageLog"][0]
        aid = u["actionId"]
        self.assertEqual(aid, w.flag_calls[0]["id"])
        self.assertTrue(aid.startswith("r_"))
        self.assertEqual(u["outcome"], "f_false")
        self.assertEqual((u["before"], u["after"], u["consumed"]), (5, 4, 1))
        self.assertEqual((u["beforeCount"], u["afterCount"]), (5, 4))
        self.assertEqual((u["s"], u["f"]), ("resolved", False))
        self.assertEqual(u["info"], "refresh cooldown")
        self.assertIs(u["serverReceived"], True)
        self.assertEqual(u["reasonClass"], "server_f_false")
        self.assertEqual(u["reason"], "no_safe_candidates")
        self.assertEqual(report["refreshes"][0]["outcome"], "f_false")
        stored = r.attempts.data["flag"][aid]
        self.assertEqual(stored["status"], "f_false")
        self.assertIs(stored["serverReceived"], True)
        self.assertIs(stored["flagConfirmed"], True)
        self.assertEqual(stored["consumed"], 1)
        self.assertEqual(stored["info"], "refresh cooldown")
        actions = [t["action"] for t in report["ticks"]]
        self.assertEqual(actions.count("take_refresh_flag_false_go_hunt"), 1)
        self.assertIn("auto_enabled_fight_in_place", actions)
        self.assertNotIn("take_refresh_ok", actions)

    def test_refresh_timeout_stops_run_without_resend(self):
        w = World(map_id=31, quests=[self._wild_q()])
        w.flag_count = 4
        w.board_handler = lambda ww, cmd: empty_reply()

        def flag(ww, cmd):
            ww.flag_calls.append(dict(cmd))
            return {"s": "pending", "at": 123, "itemId": 1332, "k": 3, "flagBefore": 4, "flagAfter": None,
                    "consumed": None}

        w.flag_handler = flag
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=5)
        self.assertFalse(report["ok"])
        # A refresh timeout is recorded, closes refreshing for this run and falls
        # through to hunting; it never stops the loop and never resends.
        self.assertEqual(report["outcome"], "max_cycles")
        self.assertTrue(report["lastError"].startswith("refresh_timeout:"))
        self.assertEqual(len(w.flag_calls), 1)
        self.assertEqual(w.flag_claim_at_send, [True])
        self.assertEqual(tr.ops().count("cbflag"), 1)
        self.assertEqual(tr.ops().count("cbflagcount"), 1)
        self.assertEqual(tr.ops()[:4], ["observe", "cbinit", "cbflagcount", "cbflag"])
        self.assertEqual(len(report["usageLog"]), 1)
        u = report["usageLog"][0]
        aid = u["actionId"]
        self.assertEqual(aid, w.flag_calls[0]["id"])
        self.assertEqual(u["outcome"], "timeout")
        self.assertEqual((u["before"], u["after"], u["consumed"]), (4, None, None))
        self.assertIs(u["serverReceived"], False)
        self.assertEqual(report["refreshes"][0]["outcome"], "timeout")
        stored = r.attempts.data["flag"][aid]
        self.assertEqual(stored["status"], "timeout")
        self.assertIs(stored["serverReceived"], False)
        self.assertIs(stored["flagConfirmed"], False)
        self.assertIsNone(stored["consumed"])
        self.assertIn("take_refresh_timeout_go_hunt_no_resend", [t["action"] for t in report["ticks"]])
        self.assertEqual(report["taken"], [])
        self.assertEqual(report["delivered"], [])

    def test_refresh_transport_exception_stops_run_without_resend(self):
        w = World(map_id=31, quests=[self._wild_q()])
        w.flag_count = 4
        w.board_handler = lambda ww, cmd: empty_reply()

        def flag(ww, cmd):
            ww.flag_calls.append(dict(cmd))
            raise RuntimeError("worker gone")

        w.flag_handler = flag
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=5)
        self.assertFalse(report["ok"])
        # Transport exception on the refresh send: recorded, refresh closed, hunt on;
        # the same action id is never resent.
        self.assertEqual(report["outcome"], "max_cycles")
        self.assertIn("worker gone", report["lastError"])
        self.assertEqual(len(w.flag_calls), 1)
        self.assertEqual(w.flag_claim_at_send, [True])
        self.assertEqual(tr.ops().count("cbflag"), 1)
        self.assertEqual(tr.ops().count("cbflagcount"), 1)
        u = report["usageLog"][0]
        self.assertEqual(u["outcome"], "transport_error")
        self.assertIs(u["serverReceived"], False)
        stored = r.attempts.data["flag"][u["actionId"]]
        self.assertEqual(stored["status"], "transport_error")
        self.assertIn("worker gone", stored["reason"])
        self.assertIn("take_refresh_transport_error_go_hunt_no_resend", [t["action"] for t in report["ticks"]])

    def test_safe_candidate_present_takes_without_refresh(self):
        w = World(map_id=16, quests=[])
        w.flag_count = 10
        w.board_handler = lambda ww, cmd: {"s": "resolved", "f": True, "n": 1, "t": 1, "info": None, "skipped": [],
                                           "items": [{"key": "2", "qid": 1425, "state": 102, "kinds": [2],
                                                      "kindsUnknown": False}]}

        def take(ww, cmd):
            ww.quests.append(mk_quest(int(cmd["qid"]), 103, [2], [kill_req(297, 1, 1)], finishNpc=277))
            return {"s": "resolved", "f": True, "i": "2", "info": None, "ret": True}

        w.take_handler = take
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=1, max_takes_per_run=1)
        self.assertEqual([(t["key"], t["qid"]) for t in report["taken"]], [("2", 1425)])
        self.assertEqual(report["outcome"], "max_cycles")
        self.assertEqual(w.flag_calls, [])
        self.assertEqual(w.flag_checks, [])
        ops = tr.ops()
        self.assertEqual(ops.count("cbflag"), 0)
        self.assertEqual(ops.count("cbflagcount"), 0)
        self.assertEqual(ops[:3], ["observe", "cbinit", "cbtake"])
        self.assertEqual(report["usageLog"], [])
        self.assertEqual(report["refreshes"], [])
        self.assertNotIn("flag", r.attempts.data)
        self.assertEqual(w.flag_count, 10)
        self.assertEqual(r.attempts.data["take"]["2"]["status"], "success")

    def test_max_refresh_per_run_bounds_flag_use(self):
        w = World(map_id=16, quests=[])
        w.flag_count = 10
        n = {"ref": 0}

        def board(ww, cmd):
            if cmd.get("op") == "cbrefresh":
                n["ref"] += 1
                k = n["ref"]
                return {"s": "resolved", "f": True, "n": 1, "t": 1, "info": None, "skipped": [],
                        "items": [{"key": str(10 + k), "qid": 1600 + k, "state": 102, "kinds": [2],
                                   "kindsUnknown": False}]}
            return empty_reply()

        def take(ww, cmd):
            ww.quests.append(mk_quest(int(cmd["qid"]), 103, [2], [kill_req(297, 1, 1)], finishNpc=277))
            return {"s": "resolved", "f": True, "i": str(cmd.get("key")), "info": None, "ret": True}

        w.board_handler = board
        w.take_handler = take
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=2, max_refresh_per_run=2)
        self.assertEqual(report["outcome"], "max_cycles")
        self.assertEqual([(t["key"], t["qid"]) for t in report["taken"]], [("11", 1601), ("12", 1602)])
        self.assertEqual(len(w.flag_calls), 2)
        self.assertEqual(w.flag_claim_at_send, [True, True])
        self.assertEqual(len(w.flag_checks), 2)
        self.assertEqual(w.flag_count, 8)
        ops = tr.ops()
        self.assertEqual(ops.count("cbflag"), 2)
        self.assertEqual(ops.count("cbtake"), 2)
        self.assertEqual([(u["before"], u["after"], u["consumed"]) for u in report["usageLog"]],
                         [(10, 9, 1), (9, 8, 1)])
        self.assertEqual(len(report["refreshes"]), 2)
        for u in report["usageLog"]:
            self.assertEqual(u["outcome"], "success")
            stored = r.attempts.data["flag"][u["actionId"]]
            self.assertEqual(stored["status"], "success")
            self.assertEqual(stored["consumed"], 1)
        self.assertEqual(len(r.attempts.data["flag"]), 2)
        self.assertEqual(sorted(r.attempts.data["take"].keys()), ["11", "12"])
        actions = [t["action"] for t in report["ticks"]]
        self.assertEqual(actions.count("take_refresh_ok"), 2)
        self.assertEqual(actions.count("take_success"), 2)
        lim = [t for t in report["ticks"]
               if t.get("action") == "take_no_safe_candidates_go_hunt" and (t.get("refresh") or {}).get("outcome") == "limit"]
        self.assertEqual(len(lim), 1)
        self.assertEqual(lim[0]["refresh"]["count"], 2)

    def test_no_refresh_switch_and_zero_budget_never_probe_or_refresh(self):
        for label, kw, first_outcome in (("disabled", {"allow_refresh": False}, "closed"),
                                         ("zero", {"max_refresh_per_run": 0}, "limit")):
            w = World(map_id=16, quests=[])
            w.flag_count = 5
            w.board_handler = lambda ww, cmd: empty_reply()
            r, tr, ft = self.make(w, sub=label)
            before = copy.deepcopy(r.attempts.data)
            report = self.run_loop(r, ft, max_cycles=2, log_path=self.tmp / label / "loop.json", **kw)
            self.assertEqual(w.flag_checks, [], label)
            self.assertEqual(w.flag_calls, [], label)
            ops = tr.ops()
            self.assertNotIn("cbflag", ops, label)
            self.assertNotIn("cbflagcount", ops, label)
            self.assertEqual(report["usageLog"], [], label)
            self.assertEqual(report["refreshes"], [], label)
            self.assertEqual(r.attempts.data, before, label)
            self.assertEqual(report["outcome"], "idle_nothing_to_do", label)
            rt = [t for t in report["ticks"] if t.get("refresh")]
            self.assertTrue(rt, label)
            self.assertEqual(rt[0]["refresh"]["outcome"], first_outcome, label)
            self.assertNotEqual(rt[0]["take"]["op"], "cbflagcount", label)

    def test_refresh_yielding_no_safe_candidate_closes_refresh_for_run(self):
        w = World(map_id=31, quests=[self._wild_q()])
        w.flag_count = 5

        def board(ww, cmd):
            if cmd.get("op") == "cbrefresh":
                return {"s": "resolved", "f": True, "n": 1, "t": 2, "info": None, "skipped": [],
                        "items": [{"key": "8", "qid": 1443, "state": 102, "kinds": [3, 3, 3], "kindsUnknown": False}]}
            return empty_reply()

        w.board_handler = board
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=3)
        self.assertEqual(report["outcome"], "max_cycles")
        self.assertEqual(report["taken"], [])
        self.assertEqual(len(w.flag_calls), 1)
        self.assertEqual(w.flag_count, 4)
        self.assertEqual(tr.ops().count("cbflag"), 1)
        self.assertEqual(len(report["usageLog"]), 1)
        self.assertEqual(report["usageLog"][0]["outcome"], "success")
        self.assertEqual((report["usageLog"][0]["before"], report["usageLog"][0]["after"], report["usageLog"][0]["consumed"]),
                         (5, 4, 1))
        self.assertEqual(report["usageLog"][0]["candidates"][0]["kinds"], [3, 3, 3])
        actions = [t["action"] for t in report["ticks"]]
        # the refresh itself succeeded (flag consumed, usage recorded); the refreshed board
        # simply had no safe candidate, so refreshing closes for the run and hunting starts
        self.assertEqual(actions[0], "take_refresh_ok")
        self.assertEqual(actions[1], "take_refresh_no_safe_candidates_go_hunt")
        self.assertEqual(actions.count("take_refresh_ok"), 1)
        self.assertNotIn("take_success", actions)
        self.assertIn("teleport_to_hunt_map", actions)
        self.assertIn("auto_enabled_fight_in_place", actions)
        self.assertEqual(w.autostart_calls, 1)

    def test_no_flag_run_does_not_affect_later_run_with_flag(self):
        w = World(map_id=16, quests=[])
        w.flag_count = 0

        def board(ww, cmd):
            if cmd.get("op") == "cbrefresh":
                return {"s": "resolved", "f": True, "n": 1, "t": 2, "info": None, "skipped": [],
                        "items": [{"key": "9", "qid": 1500, "state": 102, "kinds": [2], "kindsUnknown": False}]}
            return empty_reply()

        def take(ww, cmd):
            ww.quests.append(mk_quest(int(cmd["qid"]), 103, [2], [kill_req(297, 5, 5)], finishNpc=277))
            return {"s": "resolved", "f": True, "i": "9", "info": None, "ret": True}

        w.board_handler = board
        w.take_handler = take
        r, tr, ft = self.make(w)
        rep1 = self.run_loop(r, ft, max_cycles=1, log_path=self.tmp / "run1.json")
        self.assertTrue(rep1["ok"])
        self.assertEqual(rep1["outcome"], "idle_nothing_to_do")
        self.assertEqual(rep1["usageLog"], [])
        self.assertEqual(r.attempts.data, {"take": {}, "finish": {}})
        self.assertEqual(w.flag_calls, [])
        w.flag_count = 1
        rep2 = self.run_loop(r, ft, max_cycles=2, max_refresh_per_run=1, log_path=self.tmp / "run2.json")
        self.assertEqual(rep2["outcome"], "max_cycles")
        self.assertEqual(len(rep2["usageLog"]), 1)
        self.assertEqual((rep2["usageLog"][0]["before"], rep2["usageLog"][0]["after"]), (1, 0))
        self.assertEqual([(t["key"], t["qid"]) for t in rep2["taken"]], [("9", 1500)])
        self.assertEqual(w.flag_count, 0)
        self.assertEqual(len(w.flag_calls), 1)
        self.assertEqual(len(w.flag_checks), 2)
        self.assertEqual(len(r.attempts.data["flag"]), 1)
        aid = rep2["usageLog"][0]["actionId"]
        self.assertEqual(r.attempts.data["flag"][aid]["status"], "success")
        self.assertEqual(r.attempts.data["take"]["9"]["status"], "success")
        self.assertNotEqual(rep1["log"], rep2["log"])


# ---------------------------- CLI wiring ----------------------------

class CliWiringTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="flagcli-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_parser_defaults_and_flags(self):
        ap = loop.build_parser()
        d = ap.parse_args(["--pid", "123"])
        self.assertIs(d.no_refresh, False)
        self.assertEqual(d.max_refresh_per_run, 20)
        self.assertEqual(d.flag_color, 3)
        self.assertIsNone(d.flag_template_id)
        a = ap.parse_args(["--pid", "123", "--no-refresh", "--max-refresh-per-run", "7",
                           "--flag-color", "5", "--flag-template-id", "1335"])
        self.assertIs(a.no_refresh, True)
        self.assertEqual(a.max_refresh_per_run, 7)
        self.assertEqual(a.flag_color, 5)
        self.assertEqual(a.flag_template_id, 1335)

    def test_main_forwards_refresh_options_to_run_loop(self):
        class DummyTransport:
            def __init__(self):
                self.stopped = False

            def _stop_persistent(self):
                self.stopped = True

        orig_mr = a172.make_runner
        orig_rl = loop.run_loop

        def run_main(argv):
            captured = {}
            dummy = DummyTransport()
            fake_runner = object()

            def fake_mr(pid, runs_dir, *a, **k):
                captured["pid"] = pid
                captured["runs_dir"] = runs_dir
                return fake_runner, dummy

            def fake_rl(runner, **kw):
                captured["runner"] = runner
                captured["kw"] = kw
                return {"ok": True, "outcome": "ok", "cycles": 0, "ticks": []}

            a172.make_runner = fake_mr
            loop.run_loop = fake_rl
            try:
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = loop.main(argv)
            finally:
                a172.make_runner = orig_mr
                loop.run_loop = orig_rl
            captured["rc"] = rc
            captured["dummy"] = dummy
            captured["stdout"] = buf.getvalue()
            return captured

        log = self.tmp / "loop_cli.json"
        c = run_main(["--pid", "4242", "--runs-dir", str(self.tmp), "--max-seconds", "240", "--max-cycles", "150",
                      "--poll-interval", "1.0", "--no-refresh", "--max-refresh-per-run", "7", "--flag-color", "5",
                      "--flag-template-id", "1335", "--log", str(log)])
        self.assertEqual(c["rc"], 0)
        self.assertEqual(c["pid"], 4242)
        self.assertEqual(str(c["runs_dir"]), str(self.tmp))
        self.assertIsNotNone(c["runner"])
        self.assertTrue(c["dummy"].stopped)
        kw = c["kw"]
        self.assertIs(kw["allow_refresh"], False)
        self.assertEqual(kw["max_refresh_per_run"], 7)
        self.assertEqual(kw["flag_color"], 5)
        self.assertEqual(kw["flag_template_id"], 1335)
        self.assertEqual(kw["max_seconds"], 240.0)
        self.assertEqual(kw["max_cycles"], 150)
        self.assertEqual(kw["poll_interval"], 1.0)
        self.assertEqual(str(kw["log_path"]), str(log))
        self.assertEqual(str(kw["runs_dir"]), str(self.tmp))
        self.assertIs(kw["allow_take"], True)
        self.assertIs(kw["allow_hunt"], True)
        self.assertIs(kw["allow_deliver"], True)
        self.assertIs(kw["allow_refresh"], False)
        self.assertEqual(json.loads(c["stdout"])["ok"], True)

        c2 = run_main(["--pid", "4243", "--runs-dir", str(self.tmp), "--log", str(self.tmp / "loop_cli2.json")])
        kw2 = c2["kw"]
        self.assertIs(kw2["allow_refresh"], True)
        self.assertEqual(kw2["max_refresh_per_run"], 20)
        self.assertEqual(kw2["flag_color"], 3)
        self.assertIsNone(kw2["flag_template_id"])
        self.assertTrue(c2["dummy"].stopped)


# ---------------------------- flag ledger bucket ----------------------------

class FlagLedgerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="flagledger-"))
        self.old = {
            "take": {"6": {"qid": 1421, "action_id": "t_14eab198e6", "at": "2026-12-18T10:00:00+08:00",
                           "status": "flag_false", "serverReceived": True, "flagConfirmed": True,
                           "response": {"s": "resolved", "f": False, "i": None, "info": "ineligible"}}},
            "finish": {"1429": {"action_id": "f_old_flag_false", "n": 446, "at": "2026-12-17T10:00:00+08:00",
                                "status": "flag_false"}},
        }

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _seed(self, name="bounty_attempts.json"):
        p = self.tmp / name
        p.write_text(json.dumps(self.old, ensure_ascii=False), encoding="utf-8")
        return p

    def test_old_ledger_loads_and_flag_bucket_persists_without_touching_take_finish(self):
        p = self._seed()
        led = a172.Ledger0172(p, log_dir=self.tmp)
        self.assertNotIn("_load_error", led.data)
        self.assertEqual(led.data["take"], self.old["take"])
        self.assertEqual(led.data["finish"], self.old["finish"])
        self.assertEqual(led.data["flag"], {})
        self.assertTrue(led.has("take", "6"))
        self.assertFalse(led.has("flag", "r_test1"))
        led.claim("flag", "r_test1", {"kind": "flag_refresh", "itemId": 1332, "k": 3,
                                      "action_id": "r_test1", "qid": None})
        on_disk = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(set(on_disk.keys()), {"take", "finish", "flag"})
        self.assertEqual(on_disk["take"], self.old["take"])
        self.assertEqual(on_disk["finish"], self.old["finish"])
        self.assertIn("r_test1", on_disk["flag"])
        led.record_result("flag", "r_test1", {"status": "success", "outcome": "success",
                                              "beforeCount": 1880, "afterCount": 1879, "consumed": 1})
        led2 = a172.Ledger0172(p, log_dir=self.tmp)
        self.assertEqual(led2.data["take"], self.old["take"])
        self.assertEqual(led2.data["finish"], self.old["finish"])
        self.assertEqual(led2.data["flag"]["r_test1"]["status"], "success")
        self.assertEqual(led2.data["flag"]["r_test1"]["consumed"], 1)
        self.assertEqual(led2.data["flag"]["r_test1"]["k"], 3)
        # flag records never masquerade as take/finish history
        keys, qids = loop._take_history(led2.data)
        self.assertEqual(keys, {"6"})
        self.assertEqual(qids, {"1421"})
        self.assertTrue(loop.attempt_recorded(led2, "flag", "r_test1"))
        self.assertFalse(loop.attempt_recorded(led2, "take", "r_test1"))
        self.assertFalse(loop.attempt_recorded(led2, "finish", "r_test1"))
        chosen, skipped = loop.select_take_candidate(
            {"ok": True, "f": True, "items": [{"key": "7", "qid": 1500, "state": 102, "kinds": [2], "kindsUnknown": False}]},
            {"ready": True, "quests": []}, led2)
        self.assertEqual((chosen["key"], chosen["qid"]), ("7", 1500))
        self.assertEqual(skipped, [])
        self.assertEqual(led2.data["take"], self.old["take"])
        self.assertEqual(led2.data["finish"], self.old["finish"])

    def test_plain_attempt_store_gets_flag_bucket_without_losing_take_finish(self):
        p = self._seed("plain_attempts.json")
        st = bh.AttemptStore(p, log_dir=self.tmp)
        self.assertNotIn("flag", st.data)
        self.assertTrue(loop._ensure_flag_bucket(st))
        st.claim("flag", "r_p1", {"kind": "flag_refresh", "itemId": 1332, "k": 3, "action_id": "r_p1", "qid": None})
        j = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(j["take"], self.old["take"])
        self.assertEqual(j["finish"], self.old["finish"])
        self.assertIn("r_p1", j["flag"])
        self.assertFalse(loop._ensure_flag_bucket(None))
        self.assertFalse(loop._ensure_flag_bucket(object()))

    def test_ledger_loads_file_with_existing_flag_bucket(self):
        p = self.tmp / "with_flag.json"
        data = copy.deepcopy(self.old)
        data["flag"] = {"r_prev": {"status": "f_false", "k": 3, "consumed": 1}}
        p.write_text(json.dumps(data), encoding="utf-8")
        led = a172.Ledger0172(p, log_dir=self.tmp)
        self.assertEqual(led.data["flag"], {"r_prev": {"status": "f_false", "k": 3, "consumed": 1}})
        self.assertEqual(led.data["take"], self.old["take"])
        self.assertEqual(led.data["finish"], self.old["finish"])


# ---------------------------- dynamic hunt ordering ----------------------------

class DynamicOrderTests(unittest.TestCase):
    def test_map_demand_orders_by_total_desc_then_map_id_asc(self):
        plan = {"byMap": [
            {"mapId": 35, "mapName": "m35", "qids": [1417],
             "creatures": [{"creatureId": 292, "name": "c292", "remaining": 10, "tasks": [1417]}]},
            {"mapId": 16, "mapName": "m16", "qids": [1417],
             "creatures": [{"creatureId": 297, "name": "c297", "remaining": 10, "tasks": [1417]}]},
            {"mapId": 9, "mapName": "m9", "qids": [9001],
             "creatures": [{"creatureId": 277, "name": "c277", "remaining": 4, "tasks": [9001]}]},
        ]}
        demand = hunt.map_demand(plan)
        self.assertEqual([r["mapId"] for r in demand], [16, 35, 9])
        self.assertEqual([r["totalRemaining"] for r in demand], [10, 10, 4])
        self.assertEqual([r["rank"] for r in demand], [1, 2, 3])
        self.assertEqual(loop.pick_next_map(plan, 31), 16)
        self.assertIsNone(loop.pick_next_map(plan, 35))
        # New thin-remainder rule: map 9 has only 4 left vs 10 on map 16, so leave.
        self.assertEqual(loop.pick_next_map(plan, 9), 16)
        self.assertEqual(loop.hunt_choice(plan, 9)["basis"], "leave_low_remaining_map")
        choice = loop.hunt_choice(plan, 31)
        self.assertEqual(choice["target"], 16)
        self.assertEqual(choice["order"], [16, 35, 9])
        self.assertEqual(choice["basis"], "max_total_remaining")
        choice2 = loop.hunt_choice(plan, 35)
        self.assertIsNone(choice2["target"])
        self.assertEqual(choice2["basis"], "stay_current_map_in_byMap")
        summary = loop.summarize_plan(plan)
        self.assertEqual(summary["huntOrder"], [16, 35, 9])
        self.assertEqual([m["mapId"] for m in summary["mapTotals"]], [16, 35, 9])
        self.assertEqual(summary["mapTotals"][0]["totalRemaining"], 10)

    def test_real_planner_totals_tie_break_and_switch_after_clear(self):
        qs = [mk_quest(1485, 103, [2], [kill_req(307, 15, 15), kill_req(311, 15, 15)], finishNpc=446),
              mk_quest(1417, 103, [2], [kill_req(297, 15, 15), kill_req(292, 15, 15)], finishNpc=446)]
        plan = hunt.plan_hunt(status_of(*qs))
        self.assertTrue(plan["ok"], plan)
        demand = hunt.map_demand(plan)
        self.assertEqual([(r["mapId"], r["totalRemaining"]) for r in demand], [(28, 30), (16, 15), (35, 15)])
        self.assertEqual(loop.pick_next_map(plan, 31), 28)
        self.assertEqual(loop.pick_next_map(plan, 9), 28)
        self.assertIsNone(loop.pick_next_map(plan, 16))
        summary = loop.summarize_plan(plan)
        self.assertEqual(summary["huntOrder"], [28, 16, 35])
        self.assertEqual([(m["mapId"], m["totalRemaining"]) for m in summary["mapTotals"]],
                         [(28, 30), (16, 15), (35, 15)])
        qs[0]["require"][0]["remaining"] = 0
        qs[0]["require"][1]["remaining"] = 0
        plan2 = hunt.plan_hunt(status_of(*qs))
        self.assertEqual([r["mapId"] for r in hunt.map_demand(plan2)], [16, 35])
        self.assertEqual(loop.pick_next_map(plan2, 28), 16)
        self.assertIsNone(loop.pick_next_map(plan2, 35))
        qs[1]["require"][0]["remaining"] = 0
        plan3 = hunt.plan_hunt(status_of(*qs))
        self.assertEqual([r["mapId"] for r in hunt.map_demand(plan3)], [35])
        self.assertEqual(loop.pick_next_map(plan3, 16), 35)
        qs[1]["require"][1]["remaining"] = 0
        plan4 = hunt.plan_hunt(status_of(*qs))
        self.assertEqual(hunt.map_demand(plan4), [])
        self.assertIsNone(loop.pick_next_map(plan4, 35))
        self.assertEqual(loop.summarize_plan(plan4)["huntOrder"], [])

    def test_same_creature_uses_max_and_shared_pool_counted_once(self):
        qs = [mk_quest(1485, 103, [2], [kill_req(311, 30, 25)]),
              mk_quest(9001, 103, [2], [kill_req(311, 20, 15)])]
        plan = hunt.plan_hunt(status_of(*qs))
        demand = hunt.map_demand(plan)
        self.assertEqual(len(demand), 1)
        row = demand[0]
        self.assertEqual((row["mapId"], row["totalRemaining"], row["rawTotalRemaining"]), (28, 25, 25))
        self.assertEqual(len(row["creatures"]), 1)
        self.assertEqual((row["creatures"][0]["creatureId"], row["creatures"][0]["remaining"]), (311, 25))
        self.assertEqual(row["creatures"][0]["tasks"], [1485, 9001])
        self.assertEqual(row["qids"], [1485, 9001])
        plan2 = hunt.plan_hunt(status_of(mk_quest(9800, 103, [2], [kill_req(316, 5, 5)])))
        demand2 = hunt.map_demand(plan2)
        self.assertEqual([(r["mapId"], r["totalRemaining"], r["rawTotalRemaining"]) for r in demand2],
                         [(500, 5, 5), (501, 0, 5)])
        self.assertEqual(demand2[0]["sharedRemainingExcluded"], 0)
        self.assertEqual(demand2[1]["sharedRemainingExcluded"], 5)
        self.assertEqual([c["creatureId"] for c in demand2[0]["creatures"]], [316])
        self.assertEqual(demand2[1]["creatures"], [])
        self.assertEqual(loop.pick_next_map(plan2, 31), 500)


class DynamicOrderLoopTests(LoopTestBase):
    def test_loop_teleports_by_dynamic_total_order_and_switches_when_cleared(self):
        q1485 = mk_quest(1485, 103, [2], [kill_req(307, 15, 15), kill_req(311, 15, 15)], finishNpc=446)
        q1417 = mk_quest(1417, 103, [2], [kill_req(297, 15, 15), kill_req(292, 15, 15)], finishNpc=446)
        w = World(map_id=31, quests=[q1485, q1417])
        w.auto = {"s": "ok", "auto": True, "autoKnown": True, "autoShown": True, "autoPlayed": 0}
        seen = {}

        def hook(ww):
            m = ww.map_id
            seen[m] = seen.get(m, 0) + 1
            if m == 28 and seen[m] >= 3:
                for q in ww.quests:
                    if q["qid"] == 1485:
                        for r in q["require"]:
                            r["remaining"] = 0
            if m == 16 and seen[m] >= 3:
                for q in ww.quests:
                    if q["qid"] == 1417:
                        for r in q["require"]:
                            if r["targetCreatureId"] == 297:
                                r["remaining"] = 0

        w.observe_hook = hook
        r, tr, ft = self.make(w)
        report = self.run_loop(r, ft, max_cycles=14, max_seconds=60.0)
        self.assertEqual(report["outcome"], "max_cycles")
        tps = [c for c in tr.calls if c.get("op") == "transport"]
        self.assertEqual([c.get("toMap") for c in tps], [28, 16, 35])
        self.assertEqual([c.get("expectMapId") for c in tps], [31, 28, 16])
        self.assertEqual(w.map_id, 35)
        self.assertEqual(report["huntOrder"], [35])
        self.assertEqual([(m["mapId"], m["totalRemaining"]) for m in report["mapTotals"]], [(35, 15)])
        self.assertEqual(w.autostart_calls, 0)
        hunt_ticks = [t for t in report["ticks"] if t["phase"] == "hunt" and t.get("huntChoice")]
        first = hunt_ticks[0]["huntChoice"]
        self.assertEqual((first["curMap"], first["target"], first["basis"]), (31, 28, "max_total_remaining"))
        self.assertEqual(first["order"], [28, 16, 35])
        self.assertEqual([(x["mapId"], x["totalRemaining"]) for x in first["totals"]],
                         [(28, 30), (16, 15), (35, 15)])
        tp_ticks = [t for t in hunt_ticks if t.get("teleport")]
        self.assertEqual([t["teleport"]["to"] for t in tp_ticks], [28, 16, 35])
        self.assertTrue(all(t["teleport"]["ok"] and t["teleport"]["outcome"] == "arrived" for t in tp_ticks))
        self.assertEqual(tp_ticks[1]["huntChoice"]["order"], [16, 35])
        self.assertEqual(tp_ticks[1]["huntChoice"]["target"], 16)
        self.assertEqual([(x["mapId"], x["totalRemaining"]) for x in tp_ticks[1]["huntChoice"]["totals"]],
                         [(16, 15), (35, 15)])
        self.assertEqual(tp_ticks[2]["huntChoice"]["order"], [35])
        self.assertEqual(tp_ticks[2]["huntChoice"]["target"], 35)
        stay16 = [t for t in report["ticks"] if t["phase"] == "hunt" and t.get("mapId") == 16
                  and t.get("action") == "fight_in_place"]
        self.assertTrue(stay16)
        self.assertIn(16, [b["mapId"] for b in stay16[0]["byMap"]])
        self.assertEqual(stay16[0]["byMap"][0]["mapId"], 16)
        self.assertEqual(stay16[0]["huntChoice"]["target"], None)
        self.assertEqual(stay16[0]["huntChoice"]["basis"], "stay_current_map_in_byMap")
        self.assertEqual(stay16[0]["huntChoice"]["order"], [16, 35])
        stay35 = [t for t in report["ticks"] if t["phase"] == "hunt" and t.get("mapId") == 35
                  and t.get("action") == "fight_in_place"]
        self.assertTrue(stay35)
        self.assertEqual(stay35[0]["huntChoice"]["order"], [35])
        self.assertEqual(stay35[0]["auto"], True)
        self.assertEqual(stay35[0]["autoKnown"], True)
        self.assertEqual(report["ticks"][-1]["mapId"], 35)


# ---------------------------- take filter: prior finish history ----------------------------

class PriorFinishTakeFilterTests(unittest.TestCase):
    def cand(self, key, qid):
        return {"key": key, "qid": qid, "state": 102, "kinds": [2], "kindsUnknown": False, "name": "n%d" % qid}

    def reply(self, items):
        return {"ok": True, "f": True, "items": list(items)}

    def test_finish_history_alone_does_not_block_take(self):
        # Round semantics: finish history no longer blocks a fresh board candidate;
        # only an open (unfinished) take cycle does.
        for status in ("success", "flag_false", "timeout", "accepted_unconfirmed", "rejected", None):
            attempts = {"take": {},
                        "finish": {"1419": {"action_id": "f_old", "status": status},
                                   "1431": {"action_id": "f_old2"}}}
            items = [self.cand("4", 1419), self.cand("7", 1431), self.cand("9", 1500)]
            chosen, skipped = loop.select_take_candidate(self.reply(items), status_of(), attempts)
            self.assertEqual((chosen["key"], chosen["qid"]), ("4", 1419), status)
            self.assertEqual(skipped, [], status)

    def test_open_prior_take_blocks_retake_by_qid_field_and_numeric_key(self):
        attempts = {"take": {"1425": {"qid": 1425, "status": "success", "at": "2026-12-19T00:00:00+08:00"},
                             "1426": {"qid": "1426", "status": "success", "at": "2026-12-19T00:00:00+08:00"}},
                    "finish": {}}
        items = [self.cand("1", 1425), self.cand("2", 1426), self.cand("3", 1441)]
        chosen, skipped = loop.select_take_candidate(self.reply(items), status_of(), attempts)
        self.assertEqual((chosen["key"], chosen["qid"]), ("3", 1441))
        self.assertEqual([(s.get("key"), s.get("skip")) for s in skipped],
                         [("1", "prior_qid_attempt"), ("2", "prior_qid_attempt")])

    def test_completed_prior_cycle_allows_retake(self):
        attempts = {"take": {"4": {"qid": 1419, "status": "success", "at": "2026-12-19T00:00:00+08:00"},
                             "5": {"qid": 1425, "status": "success", "at": "2026-12-19T00:00:00+08:00"}},
                    "finish": {"1419": {"action_id": "f_old", "status": "success",
                                        "updatedAt": "2026-12-19T00:10:00+08:00"}}}
        # Different board keys: 1419's cycle completed after its take, 1425's did not.
        items = [self.cand("9", 1425), self.cand("8", 1419)]
        chosen, skipped = loop.select_take_candidate(self.reply(items), status_of(), attempts)
        self.assertEqual((chosen["key"], chosen["qid"]), ("8", 1419))
        self.assertEqual([(s.get("key"), s.get("skip")) for s in skipped],
                         [("9", "prior_qid_attempt")])

    def test_prior_take_reasons_keep_precedence_over_prior_finish(self):
        attempts = {"take": {"4": {"qid": 1419, "action_id": "t_old"}},
                    "finish": {"1419": {"action_id": "f_old"}}}
        items = [self.cand("4", 1419), self.cand("9", 1500)]
        chosen, skipped = loop.select_take_candidate(self.reply(items), status_of(), attempts)
        self.assertEqual(chosen["key"], "9")
        self.assertEqual(skipped[0]["skip"], "prior_take_attempt")

    def test_empty_finish_bucket_or_missing_keeps_old_behavior(self):
        for attempts in ({"take": {}, "finish": {}}, {"take": {}}, {}):
            chosen, skipped = loop.select_take_candidate(self.reply([self.cand("9", 1500)]), status_of(), attempts)
            self.assertEqual(chosen["key"], "9")
            self.assertEqual(skipped, [])


class PriorFinishTakeLoopTests(LoopTestBase):
    def test_refresh_retakes_qid_whose_prior_cycle_completed(self):
        # Round semantics: a qid whose previous cycle finished may be retaken when the
        # board offers it again; the old finish record is archived at delivery time.
        w = World(map_id=16, quests=[])
        w.flag_count = 1

        def board(ww, cmd):
            if cmd.get("op") == "cbrefresh":
                return {"s": "resolved", "f": True, "n": 2, "t": 2, "info": None, "skipped": [],
                        "items": [{"key": "4", "qid": 1419, "state": 102, "kinds": [2], "kindsUnknown": False},
                                  {"key": "7", "qid": 1500, "state": 102, "kinds": [2], "kindsUnknown": False}]}
            return empty_reply()

        def take(ww, cmd):
            ww.quests.append(mk_quest(int(cmd["qid"]), 103, [2], [kill_req(297, 1, 1)], finishNpc=277))
            return {"s": "resolved", "f": True, "i": str(cmd.get("key")), "info": None, "ret": True}

        w.board_handler = board
        w.take_handler = take
        r, tr, ft = self.make(w, attempts_seed={"finish": {"1419": {
            "action_id": "f_old", "n": 446, "status": "success",
            "updatedAt": "2026-12-19T00:00:00+08:00"}}})
        report = self.run_loop(r, ft, max_cycles=1, max_refresh_per_run=1, max_takes_per_run=1)
        self.assertEqual([(t["key"], t["qid"]) for t in report["taken"]], [("4", 1419)])
        self.assertEqual(report["outcome"], "max_cycles")
        self.assertEqual(len(w.flag_calls), 1)
        takes = [c for c in tr.calls if c.get("op") == "cbtake"]
        self.assertEqual([(c.get("key"), c.get("qid")) for c in takes], [("4", 1419)])
        self.assertFalse(any(s.get("qid") == 1419 for s in report["skipped"]))
        self.assertEqual(list(r.attempts.data["take"].keys()), ["4"])
        self.assertEqual(r.attempts.data["take"]["4"]["qid"], 1419)
        self.assertEqual(r.attempts.data["take"]["4"]["status"], "success")
        self.assertEqual(r.attempts.data["finish"]["1419"]["action_id"], "f_old")
        self.assertEqual(report["usageLog"][0]["outcome"], "success")

    def test_refresh_skips_qid_with_unfinished_prior_take_and_still_hunts(self):
        # Safety: a prior successful take with no later completed finish is an open
        # cycle. That qid is never retaken; the loop keeps hunting existing tasks.
        w = World(map_id=31, quests=[mk_quest(1417, 103, [2], [kill_req(297, 15, 15), kill_req(292, 15, 15)],
                                               finishNpc=446)])
        w.flag_count = 3

        def board(ww, cmd):
            if cmd.get("op") == "cbrefresh":
                return {"s": "resolved", "f": True, "n": 1, "t": 2, "info": None, "skipped": [],
                        "items": [{"key": "9", "qid": 1419, "state": 102, "kinds": [2], "kindsUnknown": False}]}
            return empty_reply()

        w.board_handler = board
        w.take_handler = lambda ww, cmd: (_ for _ in ()).throw(AssertionError("must not retake open cycle"))
        r, tr, ft = self.make(w, attempts_seed={
            "take": {"4": {"qid": 1419, "status": "success", "at": "2026-12-19T00:00:00+08:00"}}})
        report = self.run_loop(r, ft, max_cycles=2)
        self.assertEqual(report["outcome"], "max_cycles")
        self.assertEqual(report["taken"], [])
        self.assertEqual([c for c in tr.calls if c.get("op") == "cbtake"], [])
        self.assertEqual(len(w.flag_calls), 1)
        self.assertEqual(w.flag_count, 2)
        actions = [t["action"] for t in report["ticks"]]
        self.assertIn("take_refresh_no_safe_candidates_go_hunt", actions)
        self.assertIn("teleport_to_hunt_map", actions)
        self.assertIn("auto_enabled_fight_in_place", actions)
        self.assertEqual(list(r.attempts.data["take"].keys()), ["4"])
        self.assertEqual(r.attempts.data["finish"], {})
        self.assertTrue(any(s.get("qid") == 1419 and s.get("skip") == "prior_qid_attempt" for s in report["skipped"]))
        self.assertEqual(report["usageLog"][0]["outcome"], "success")
        self.assertEqual(len(report["usageLog"]), 1)

if __name__ == "__main__":
    unittest.main()
