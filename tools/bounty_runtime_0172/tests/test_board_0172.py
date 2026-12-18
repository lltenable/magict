# -*- coding: utf-8 -*-
"""Offline tests for the 0.17.2 CallBoard read-only/take adapter (no Frida, no game)."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parents[1]
KIT = TESTS.parent if (TESTS.parent / "bounty_host.py").is_file() else ROOT / "mcgame-kit"
sys.path.insert(0, str(KIT))
import bounty_0172 as a172  # noqa: E402
import bounty_board_0172 as bb  # noqa: E402

TPL = KIT / "js" / "moli_q0172_board.js"


class BoardTemplateSafetyTests(unittest.TestCase):
    def setUp(self):
        self.raw = TPL.read_bytes()
        self.src = self.raw.decode("utf-8")

    def test_size_ascii_budget(self):
        self.assertLess(len(self.raw), 6144)
        self.assertTrue(all(b < 128 for b in self.raw))
        self.assertTrue(self.src.startswith("(function(){"))
        self.assertTrue(self.src.rstrip().endswith("})()"))

    def test_uses_only_official_ask_and_cache(self):
        for marker in ('g.ask("initCB",[])', 'g.ask("takeCBQuest",[String(key)])', "__moliCB", '{s:"pending",at:Date.now()}',
                       'rc.s="resolved"', 'rc.s="rejected"', 'rc.s="error"'):

            self.assertIn(marker, self.src, marker)
        self.assertIn("ScreenManager.prototype", self.src)
        self.assertIn("return JSON.stringify({ok:true,nonce:O.nonce})", self.src)

    def test_forbidden_operations_absent(self):
        for bad in ("useItemGold", "startAuto", "stopAuto", "net.call=", "net.notify", "takeQuest",
                    "initCBByItem", "transport", "useTransport", "finishQuest", "cancel", "setInterval"):
            self.assertNotIn(bad, self.src, bad)
        self.assertEqual(self.src.count("g.ask("), 2)

    def test_worst_case_placeholder_substitution_budget(self):
        cmd = {"op": "cbtake", "key": "9" * 32, "qid": 9007199254740991,
               "id": "t_" + "T" * 60, "nonce": "n" + "N" * 32}
        code = self.src.replace("__MOLI_CMD__", json.dumps(cmd, separators=(",", ":")))
        self.assertLess(len(code.encode("utf-8")), 6144)
        cmd2 = {"op": "cbinit", "id": "cb_" + "I" * 60, "nonce": "n" + "N" * 32}
        code2 = self.src.replace("__MOLI_CMD__", json.dumps(cmd2, separators=(",", ":")))
        self.assertLess(len(code2.encode("utf-8")), 6144)


class FakeTransport:
    """Records every invoke; answers cbinit/cbtake like the JS template would."""

    def __init__(self, candidates=None, take_reply=None):
        self.calls = []
        self.candidates = candidates if candidates is not None else [
            {"key": "6", "qid": 1421, "state": 102, "kinds": [2], "name": "漂亮的蝴蝶"},
            {"key": "12", "qid": 1433, "state": 103, "kinds": None, "name": "冰凝结晶"},
        ]
        self.take_reply = take_reply if take_reply is not None else {"f": True, "i": "6", "info": "ok"}

    def invoke(self, cmd, poll_timeout=10.0, allow_pending=False):
        self.calls.append({"cmd": dict(cmd), "poll_timeout": poll_timeout, "allow_pending": allow_pending})
        op = cmd.get("op")
        if op == "cbinit":
            return {"s": "resolved", "f": True, "n": 3, "t": 0, "items": self.candidates}
        if op == "cbtake":
            r = self.take_reply
            if r.get("s") == "rejected":
                return {"s": "rejected", "e": r.get("e", "boom")}
            return {"s": "resolved", "f": r.get("f") is True, "i": r.get("i"),
                    "info": r.get("info"), "ret": r.get("ret")}
        raise AssertionError("unexpected op " + str(op))


class FakeRunner:
    def __init__(self, tr):
        self.transport = tr


def make_bad_transport(behaviour):
    class Bad:
        def __init__(self):
            self.calls = []

        def invoke(self, cmd, poll_timeout=10.0, allow_pending=False):
            self.calls.append(dict(cmd))
            return behaviour(cmd)
    return Bad()


class ReadCandidatesTests(unittest.TestCase):
    def test_resolved_candidates_parsed(self):
        tr = FakeTransport()
        out = bb.Board0172(FakeRunner(tr)).read_candidates(poll_timeout=0.01)
        self.assertTrue(out["ok"])
        self.assertTrue(out["f"])
        self.assertEqual(out["n"], 3)
        self.assertEqual(out["t"], 0)
        self.assertEqual([i["key"] for i in out["items"]], ["6", "12"])
        self.assertEqual([i["qid"] for i in out["items"]], [1421, 1433])
        self.assertEqual([i["state"] for i in out["items"]], [102, 103])
        self.assertEqual(out["items"][0]["kinds"], [2])
        self.assertIsNone(out["items"][1]["kinds"])
        self.assertEqual(out["items"][0]["name"], "漂亮的蝴蝶")
        self.assertEqual(len(tr.calls), 1)
        cmd = tr.calls[0]["cmd"]
        self.assertEqual(cmd["op"], "cbinit")
        self.assertTrue(cmd["id"].startswith("cb_"))
        self.assertLessEqual(len(cmd["id"]), 14)
        self.assertNotIn("nonce", cmd)

    def test_from_transport_and_direct_transport(self):
        for board in (bb.Board0172.from_transport(FakeTransport()), bb.Board0172(FakeTransport())):
            self.assertTrue(board.read_candidates(poll_timeout=0.01)["ok"])

    def test_false_or_note_reply_is_not_candidates(self):
        tr = make_bad_transport(lambda c: {"s": "resolved", "f": False, "t": 2, "n": 0, "items": []})
        out = bb.Board0172(FakeRunner(tr)).read_candidates(poll_timeout=0.01)
        self.assertFalse(out["ok"])
        self.assertFalse(out["f"])
        self.assertEqual(out["items"], [])
        self.assertEqual(out["t"], 2)
        self.assertEqual(out["reason"], "f_false")
        safe, skipped = bb.safe_kill_candidates({"ok": False, "f": False, "items": [{"key": "1", "qid": 1439, "state": 102, "kinds": [2]}]})
        self.assertEqual(safe, [])
        self.assertEqual([s["reason"] for s in skipped], ["not_ok"])

    def test_pending_timeout_is_not_ok(self):
        tr = make_bad_transport(lambda c: {"s": "pending", "at": 1})
        out = bb.Board0172(FakeRunner(tr)).read_candidates(poll_timeout=0.01)
        self.assertFalse(out["ok"])
        self.assertEqual(out["items"], [])
        self.assertEqual(out["reason"], "pending_timeout")
        self.assertEqual(len(tr.calls), 1)

    def test_refused_unknown_error_are_not_ok(self):
        for v, expect in (({"s": "refused", "r": "op"}, "op"),
                          ({"s": "unknown", "r": "no_ask"}, "no_ask"),
                          ({"s": "error", "r": "ask_not_promise"}, "ask_not_promise"),
                          ({"s": "rejected", "e": "net"}, "net"),
                          ({"s": "resolved", "f": True, "items": [{"key": 1, "qid": "bad"}]}, None)):
            tr = make_bad_transport(lambda c, v=v: v)
            out = bb.Board0172(FakeRunner(tr)).read_candidates(poll_timeout=0.01)
            if expect is None:
                self.assertTrue(out["ok"])
                self.assertEqual(out["items"], [])
            else:
                self.assertFalse(out["ok"])
                self.assertIn(expect, out["reason"])
                self.assertEqual(len(tr.calls), 1)

    def test_unknown_context_polls_without_resend_then_resolves(self):
        seq = [{"s": "unknown", "r": "no_active"}, {"s": "unknown", "r": "no_active"},
               {"s": "resolved", "f": True, "n": 1, "items": [{"key": "9", "qid": 1478, "state": 102, "kinds": [2], "name": "x"}]}]
        tr = make_bad_transport(lambda c: seq.pop(0) if len(seq) > 1 else seq[0])
        out = bb.Board0172(FakeRunner(tr)).read_candidates(poll_timeout=2.0)
        self.assertTrue(out["ok"])
        self.assertEqual(out["items"][0]["key"], "9")
        self.assertEqual(len(tr.calls), 3)
        self.assertEqual(len({c["id"] for c in tr.calls}), 1)

    def test_transport_exception_and_garbage_do_not_raise(self):
        class Boom:
            def invoke(self, cmd, poll_timeout=10.0, allow_pending=False):
                raise a172.bh.RpcTimeout("rpc_pending_timeout")
        out = bb.Board0172(Boom()).read_candidates(poll_timeout=0.01)
        self.assertFalse(out["ok"])
        self.assertIn("rpc_pending_timeout", out["reason"])

        class Garbage:
            def invoke(self, cmd, poll_timeout=10.0, allow_pending=False):
                return "not-a-dict"
        out2 = bb.Board0172(Garbage()).read_candidates(poll_timeout=0.01)
        self.assertFalse(out2["ok"])
        self.assertEqual(out2["reason"], "bad_result")


class TakeTests(unittest.TestCase):
    def test_take_ok_sends_exact_payload_once(self):
        tr = FakeTransport()
        out = bb.Board0172(FakeRunner(tr)).take("6", 1421, "t_abc123", poll_timeout=3.0)
        self.assertTrue(out["ok"])
        self.assertTrue(out["f"])
        self.assertEqual(out["i"], "6")
        self.assertEqual(out["info"], "ok")
        self.assertEqual(out["s"], "resolved")
        self.assertEqual(len(tr.calls), 1)
        c = tr.calls[0]
        self.assertEqual(c["cmd"], {"op": "cbtake", "key": "6", "qid": 1421, "id": "t_abc123"})
        self.assertEqual(c["poll_timeout"], 3.0)

    def test_take_false_is_not_ok_and_keeps_info(self):
        tr = FakeTransport(take_reply={"f": False, "i": "6", "info": "已接满"})
        out = bb.Board0172(FakeRunner(tr)).take("6", 1421, "t_abc123")
        self.assertFalse(out["ok"])
        self.assertFalse(out["f"])
        self.assertEqual(out["info"], "已接满")
        self.assertEqual(len(tr.calls), 1)

    def test_take_pending_refused_rejected_transport_error(self):
        cases = [({"s": "pending", "at": 1}, "pending_timeout"),
                 ({"s": "refused", "r": "id"}, "id"),
                 ({"s": "rejected", "e": "reject:timeout"}, "reject:timeout"),
                 ({"s": "resolved", "f": True, "i": "6", "ret": False}, None)]
        for v, expect in cases:
            tr = make_bad_transport(lambda c, v=v: v)
            out = bb.Board0172(FakeRunner(tr)).take("6", 1421, "t_abc123", poll_timeout=0.01)
            self.assertEqual(len(tr.calls), 1)
            if expect is None:
                self.assertTrue(out["ok"])
            else:
                self.assertFalse(out["ok"])
                self.assertFalse(out["f"])
                self.assertIn(expect, out["reason"])

        class Boom:
            def invoke(self, cmd, poll_timeout=10.0, allow_pending=False):
                raise RuntimeError("worker dead")
        out = bb.Board0172(Boom()).take("6", 1421, "t_abc123")
        self.assertFalse(out["ok"])
        self.assertIn("worker dead", out["reason"])

    def test_take_validation_refuses_without_sending(self):
        tr = FakeTransport()
        b = bb.Board0172(FakeRunner(tr))
        bads = [("", 1421, "t_a"), ("abc", 1421, "t_a"), ("-1", 1421, "t_a"), ("6", 0, "t_a"),
                ("6", -5, "t_a"), ("6", "1421", "t_a"), ("6", 1.5, "t_a"), ("6", True, "t_a"),
                ("6", 1421, "a123"), ("6", 1421, "t_"), ("6", 1421, "t_" + "x" * 61),
                ("6", 1421, "t_a b"), ("6", 1421, None)]
        for key, qid, aid in bads:
            out = b.take(key, qid, aid)
            self.assertFalse(out["ok"], (key, qid, aid))
            self.assertTrue(out["reason"].startswith("bad_"), (key, qid, aid, out["reason"]))
        self.assertEqual(tr.calls, [])
        ok = b.take("6", 1421, "t_" + "x" * 60)
        self.assertTrue(ok["ok"])
        self.assertEqual(tr.calls[0]["cmd"]["key"], "6")


class RoutingTests(unittest.TestCase):
    def test_frida0172_routes_board_ops_without_other_changes(self):
        class Probe(a172.Frida0172):
            def __init__(self):
                self.seen = []

            def _invoke_with_template(self, template_path, cmd, poll_timeout=10.0, allow_pending=False):
                self.seen.append((Path(template_path).name, dict(cmd), poll_timeout, allow_pending))
                return {"s": "stub"}

        p = Probe()
        p.invoke({"op": "cbinit", "id": "cb_1"}, poll_timeout=1.0)
        p.invoke({"op": "cbtake", "key": "6", "qid": 1, "id": "t_a"}, poll_timeout=2.0, allow_pending=True)
        p.invoke({"op": "transport", "toMap": 9})
        self.assertEqual([s[0] for s in p.seen], ["moli_q0172_board.js", "moli_q0172_board.js", "moli_q0172_transport.js"])
        self.assertEqual(p.seen[1][2:], (2.0, True))
        self.assertEqual(p.seen[0][1]["op"], "cbinit")
        self.assertTrue(a172.BOARD.is_file())


@unittest.skipUnless(shutil.which("node"), "node not available")
class TemplateRuntimeTests(unittest.TestCase):
    """Runs the real ASCII template in a Node vm with a stubbed game/ScreenManager."""

    HARNESS = r"""
const fs=require('fs'),vm=require('vm');
const tpl=fs.readFileSync(process.argv[2],'utf8');
class SM{constructor(){this.current={name:'world',game:null}} get active(){return this.current}}
const asks=[];const g={player:{id:1},ask:function(name,args){
  asks.push([name,args]);
  if(name==='initCB')return Promise.resolve({f:true,n:3,t:0,data:{'6':{qid:1421,state:102,require:[{kind:2},{kind:3}]},'7':null,'8':{qid:1422,state:103,require:[{kind:'2'},{kind:2}]}}});
  if(name==='takeCBQuest')return args[0]==='9'?Promise.reject(new Error('net down')):Promise.resolve({f:true,i:args[0],info:'ok'});
  return Promise.resolve(null);
}};
const sm=new SM();sm.current.game=g;
const written={last:null};
const ctx={Promise,Date,JSON,String,Number,Object,Array,Math,isFinite,Error,
  System:{get:()=>({ScreenManager:SM})},
  jsb:{fileUtils:{getWritablePath:()=>'',writeStringToFile:(t)=>{written.last=t;return true}}}};
const sandbox=vm.createContext(ctx);
function run(cmd){return JSON.parse(vm.runInContext(tpl.replace('__MOLI_CMD__',JSON.stringify(cmd)),sandbox));}
function V(){return JSON.parse(written.last).v}
(async()=>{
  const out={};
  out.warm=run({op:'cbinit',id:'cb_warm',nonce:'n0'});
  sm.active;
  run({op:'cbinit',id:'cb_1',nonce:'n1'});
  out.first=V();
  await null;
  run({op:'cbinit',id:'cb_1',nonce:'n2'});
  out.second=V();
  run({op:'cbtake',key:'6',qid:1421,id:'t_a',nonce:'n3'});
  out.takeFirst=V();
  await null;
  run({op:'cbtake',key:'6',qid:1421,id:'t_a',nonce:'n4'});
  out.takeSecond=V();
  run({op:'cbtake',key:'9',qid:1422,id:'t_rej',nonce:'n5'});
  await null;
  run({op:'cbtake',key:'9',qid:1422,id:'t_rej',nonce:'n6'});
  out.takeRejected=V();
  out.bad=run({op:'cbtake',key:'6',qid:1421,id:'bad',nonce:'n7'});
  out.badKey=V();
  run({op:'cbtake',key:'abc',qid:1421,id:'t_badkey',nonce:'n8'});
  out.badKey2=V();
  out.op=run({op:'transport',nonce:'n9'});
  out.opV=V();
  run({op:'cbinit',id:'cb_1',nonce:'n10'});
  out.third=V();
  out.asks=asks;
  process.stdout.write(JSON.stringify(out));
})().catch(e=>{process.stderr.write(String(e&&e.stack||e));process.exit(1)});
"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="board-tpl-"))
        self.js = self.tmp / "harness.js"
        self.js.write_text(self.HARNESS, encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_cache_semantics_through_real_template(self):
        proc = subprocess.run(["node", str(self.js), str(TPL)], capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)
        self.assertEqual(out["warm"]["ok"], True)
        self.assertEqual(out["first"]["s"], "pending")
        self.assertEqual(out["second"]["s"], "resolved")
        self.assertTrue(out["second"]["f"])
        self.assertEqual(out["second"]["n"], 3)
        items = out["second"]["items"]
        self.assertEqual([i["key"] for i in items], ["6", "8"])
        self.assertEqual([i["qid"] for i in items], [1421, 1422])
        self.assertEqual(items[0]["kinds"], [2, 3])
        self.assertFalse(items[0]["kindsUnknown"])
        self.assertIsNone(items[1]["kinds"])
        self.assertTrue(items[1]["kindsUnknown"])
        self.assertEqual(out["takeFirst"]["s"], "pending")
        self.assertEqual(out["takeSecond"]["s"], "resolved")
        self.assertTrue(out["takeSecond"]["f"])
        self.assertEqual(out["takeSecond"]["i"], "6")
        self.assertEqual(out["takeRejected"]["s"], "rejected")
        self.assertIn("net down", out["takeRejected"]["e"])
        self.assertEqual(out["bad"], {"ok": True, "nonce": "n7"})
        self.assertEqual(out["badKey"]["s"], "refused")
        self.assertEqual(out["badKey"]["r"], "id")
        self.assertEqual(out["badKey2"]["s"], "refused")
        self.assertEqual(out["badKey2"]["r"], "key")
        self.assertEqual(out["opV"], {"s": "refused", "r": "op"})
        self.assertEqual(out["third"], out["second"])
        # exactly one initCB + one take per distinct id, even after repeated reads and a rejection
        self.assertEqual(out["asks"], [["initCB", []], ["takeCBQuest", ["6"]], ["takeCBQuest", ["9"]]])

    def test_kinds_conservative_and_cache_bound(self):
        """F4: JS kinds null on any non-integer kind; F5: cache bounded, pending kept, same id reread."""
        js = self.tmp / "kinds.js"
        js.write_text(KINDS_HARNESS, encoding="utf-8")
        proc = subprocess.run(["node", str(js), str(TPL)], capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)
        k = out["kinds"]
        self.assertEqual(k["1"]["kinds"], [2])
        self.assertEqual(k["2"]["kinds"], [2, 2])
        self.assertEqual(k["5"]["kinds"], [3])
        for key in ("3", "4", "6", "7", "8", "9", "10"):
            it = k.get(key)
            if it is None:
                continue
            self.assertIsNone(it["kinds"], (key, it))
            self.assertTrue(it["kindsUnknown"], (key, it))
        # key missing entirely means JS skipped that malformed row (e.g. qid invalid)
        self.assertNotIn("12", k)
        self.assertNotIn("14", k)
        self.assertIn("qid", [s["r"] for s in out["jsSkipped"]])
        self.assertIn("row", [s["r"] for s in out["jsSkipped"]])
        # eviction: 70 new takes with bound 64
        ev = out["eviction"]
        self.assertEqual(ev["size"], 64)
        self.assertEqual(len(ev["keys"]), 64)
        self.assertEqual(ev["first"], "t_6")
        self.assertEqual(ev["last"], "t_69")
        self.assertEqual(ev["pending"], 64)
        self.assertFalse(ev["rereadResent"])
        # after resolving one oldest pending and adding a new id, resolved entry is evicted
        # before any pending entry; the recent pending t_69 is still cached
        self.assertTrue(ev["resolvedEvicted"], ev)
        self.assertTrue(ev["recentPendingKept"])
        self.assertEqual(ev["sizeAfter"], 64)
        self.assertEqual(ev["toldAfterResolve"]["s"], "resolved")


KINDS_HARNESS = r"""
const fs=require('fs'),vm=require('vm');
const tpl=fs.readFileSync(process.argv[2],'utf8');
class SM{constructor(){this.current={name:'world',game:null}} get active(){return this.current}}
let asks=[],resolvers=[];
const data={
 '1':{qid:1439,state:102,require:[{kind:2}]},
 '2':{qid:1441,state:102,require:[{kind:2},{kind:2}]},
 '3':{qid:1421,state:102,require:[{kind:2},{kind:'3'}]},
 '4':{qid:1422,state:102,require:[{kind:'3'}]},
 '5':{qid:1423,state:102,require:[{kind:3}]},
 '6':{qid:1424,state:102},
 '7':{qid:1425,state:102,require:[]},
 '8':{qid:1426,state:102,require:[{kind:2},{kind:NaN}]},
 '9':{qid:1427,state:102,require:[{kind:2},{kind:2.5}]},
 '10':{qid:1428,state:102,require:[null]},
 '12':'bad-row',
 '14':{qid:'bad',state:102}
};
const g={player:{id:1},ask:function(name,args){
  asks.push([name,args]);
  if(name==='initCB')return Promise.resolve({f:true,n:2,t:0,data:data});
  if(name==='takeCBQuest')return new Promise((res)=>{resolvers.push(res)});
  return Promise.resolve(null);
}};
const sm=new SM();sm.current.game=g;
const written={last:null};
const ctx={Promise,Date,JSON,String,Number,Object,Array,Math,isFinite,Error,
  System:{get:()=>({ScreenManager:SM})},
  jsb:{fileUtils:{getWritablePath:()=>'',writeStringToFile:(t)=>{written.last=t;return true}}}};
const sandbox=vm.createContext(ctx);
function run(cmd){return JSON.parse(vm.runInContext(tpl.replace('__MOLI_CMD__',JSON.stringify(cmd)),sandbox));}
function V(){return JSON.parse(written.last).v}
(async()=>{
  const out={};
  run({op:'cbinit',id:'warm',nonce:'n0'});
  sm.active;
  run({op:'cbinit',id:'cb_k',nonce:'n1'});
  await null;
  run({op:'cbinit',id:'cb_k',nonce:'n2'});
  const v=V();
  out.kinds={};for(const it of v.items)out.kinds[it.key]=it;
  out.jsSkipped=v.skipped;
  for(let i=0;i<70;i++)run({op:'cbtake',key:'6',qid:1421,id:'t_'+i,nonce:'m'+i});
  const cs=ctx.__moliCB.calls;
  const keys=Object.keys(cs);
  const before=asks.length;
  run({op:'cbtake',key:'6',qid:1421,id:'t_69',nonce:'m'+70});
  out.eviction={size:keys.length,keys:keys.slice(),first:keys[0],last:keys[keys.length-1],
    pending:keys.filter(k=>cs[k].s==='pending').length,rereadResent:asks.length>before};
  // resolve oldest still-cached pending t_6 (resolvers[0..5] were evicted); then add one
  // more new id -> t_6 (now resolved) evicted, pending t_69 kept
  resolvers[6]({f:true,i:'6',info:'ok'});
  await new Promise(r=>setImmediate(r));
  out.eviction.toldAfterResolve=Object.assign({},cs['t_6']);
  run({op:'cbtake',key:'6',qid:1421,id:'t_new',nonce:'m'+71});
  const keys2=Object.keys(ctx.__moliCB.calls);
  out.eviction.sizeAfter=keys2.length;
  out.eviction.resolvedEvicted=!(('t_6') in ctx.__moliCB.calls);
  out.eviction.recentPendingKept=('t_69' in ctx.__moliCB.calls);
  process.stdout.write(JSON.stringify(out));
})().catch(e=>{process.stderr.write(String(e&&e.stack||e));process.exit(1)});
"""


class ReadCandidatesF1Tests(unittest.TestCase):
    """F1: malformed rows skipped; bad poll_timeout refuses without invoking."""

    def test_state_inf_nan_bool_overflow_do_not_raise(self):
        items = [{"key": "1", "qid": 1439, "state": float("inf"), "kinds": [2]},
                 {"key": "2", "qid": 1425, "state": float("-inf"), "kinds": [2]},
                 {"key": "3", "qid": 1426, "state": float("nan"), "kinds": [2]},
                 {"key": "4", "qid": 1441, "state": True, "kinds": [2]},
                 {"key": "5", "qid": 1442, "state": "102", "kinds": [2]},
                 {"key": "6", "qid": 1443, "state": 102, "kinds": [2]}]
        tr = make_bad_transport(lambda c: {"s": "resolved", "f": True, "n": 1, "items": items})
        out = bb.Board0172(FakeRunner(tr)).read_candidates(poll_timeout=0.01)
        self.assertTrue(out["ok"])
        self.assertEqual([i["key"] for i in out["items"]], ["6"])
        self.assertEqual(len(out["skipped"]), 5)
        self.assertEqual(len(out["reasons"]), 5)
        self.assertTrue(all(s["reason"] == "bad_state" for s in out["skipped"]))
        self.assertEqual([s["index"] for s in out["skipped"]], [0, 1, 2, 3, 4])
        safe, skipped = bb.safe_kill_candidates(out)
        self.assertEqual([i["key"] for i in safe], ["6"])

    def test_malformed_item_types_and_overflow_numbers(self):
        items = ["str", 5, None, {"key": 1, "qid": 1425, "state": 102},
                 {"key": "1", "qid": float("inf"), "state": 102},
                 {"key": "2", "qid": float("nan"), "state": 102},
                 {"key": "3", "qid": True, "state": 102},
                 {"key": "4", "qid": "1425", "state": 102},
                 {"key": "5", "qid": 1425, "state": "bad"},
                 {"key": "x" * 40, "qid": 1425, "state": 102},
                 {"key": "7", "qid": 1425, "state": 102.0, "kinds": [2]}]
        tr = make_bad_transport(lambda c: {"s": "resolved", "f": True, "items": items})
        out = bb.Board0172(FakeRunner(tr)).read_candidates(poll_timeout=0.01)
        self.assertTrue(out["ok"])
        self.assertEqual([i["key"] for i in out["items"]], ["7"])
        self.assertEqual([s["index"] for s in out["skipped"]], [0, 1, 2, 3, 4, 5, 6, 7, 8, 9])
        reasons = [s["reason"] for s in out["skipped"]]
        for r in ("not_dict", "bad_key", "bad_qid", "bad_state"):
            self.assertIn(r, reasons)
        self.assertEqual(len(out["reasons"]), 10)
        self.assertTrue(all(isinstance(r, str) for r in out["reasons"]))

    def test_items_not_list_is_skipped_not_crash(self):
        tr = make_bad_transport(lambda c: {"s": "resolved", "f": True, "items": {"key": "1"}})
        out = bb.Board0172(FakeRunner(tr)).read_candidates(poll_timeout=0.01)
        self.assertTrue(out["ok"])
        self.assertEqual(out["items"], [])
        self.assertEqual(out["reasons"], ["items:not_list"])

    def test_js_skipped_reasons_merged(self):
        tr = make_bad_transport(lambda c: {"s": "resolved", "f": True, "items": [],
                                           "skipped": [{"k": "12", "r": "qid"}, {"k": "13", "r": "row"}]})
        out = bb.Board0172(FakeRunner(tr)).read_candidates(poll_timeout=0.01)
        self.assertEqual([s["reason"] for s in out["skipped"]], ["js_qid", "js_row"])
        self.assertTrue(any("js:" in r for r in out["reasons"]))

    def test_bad_poll_timeout_refused_without_invoke(self):
        for bad in ("10", None, float("inf"), float("nan"), -1, -0.5, True, False, [1], {"a": 1}):
            tr = FakeTransport()
            b = bb.Board0172(FakeRunner(tr))
            out = b.read_candidates(poll_timeout=bad)
            self.assertFalse(out["ok"], bad)
            self.assertEqual(out["reason"], "bad_poll_timeout", bad)
            self.assertEqual(tr.calls, [], bad)
            res = b.take("6", 1421, "t_a", poll_timeout=bad)
            self.assertFalse(res["ok"], bad)
            self.assertEqual(res["reason"], "bad_poll_timeout", bad)
            self.assertEqual(tr.calls, [], bad)
        # valid edge: 0 and integral float allowed
        tr = FakeTransport()
        self.assertTrue(bb.Board0172(FakeRunner(tr)).read_candidates(poll_timeout=0)["ok"])
        self.assertTrue(bb.Board0172(FakeRunner(tr)).take("6", 1421, "t_a", poll_timeout=3)["ok"])
        self.assertEqual(len(tr.calls), 2)


class TakeStrictValidationTests(unittest.TestCase):
    """F2/F3: full-string match, str-only key, 2**53-1 bounds, no invoke on rejection."""

    def test_trailing_newline_and_control_chars_rejected(self):
        tr = FakeTransport()
        b = bb.Board0172(FakeRunner(tr))
        bads = [("123\n", 1425, "t_abc"), ("6\n", 1425, "t_abc"), ("\n6", 1425, "t_abc"),
                (" 6", 1425, "t_abc"), ("6 ", 1425, "t_abc"), ("6\r\n", 1425, "t_abc"),
                ("6", 1425, "t_abc\n"), ("6", 1425, "t_abc\r"), ("6", 1425, "t_abc\nx"),
                ("6", 1425, "t_abc "), ("6", 1425, " t_abc")]
        for key, qid, aid in bads:
            out = b.take(key, qid, aid)
            self.assertFalse(out["ok"], (key, qid, aid))
            self.assertTrue(out["reason"].startswith("bad_"), (key, qid, aid, out["reason"]))
        self.assertEqual(tr.calls, [])

    def test_key_only_str_accepted(self):
        tr = FakeTransport()
        b = bb.Board0172(FakeRunner(tr))
        for k in (6, 0, 1.0, True, None, b"6", ["6"], {"6": 1}):
            out = b.take(k, 1425, "t_abc")
            self.assertEqual(out["reason"], "bad_key", k)
        self.assertEqual(tr.calls, [])
        out = b.take("6", 1425, "t_abc")
        self.assertTrue(out["ok"])
        self.assertEqual(tr.calls[0]["cmd"]["key"], "6")

    def test_qid_bounds_and_action_shape(self):
        tr = FakeTransport()
        b = bb.Board0172(FakeRunner(tr))
        M = 9007199254740991
        for q in (0, -1, M + 1, 2 ** 64, 1.0, "1425", True, None, float("inf")):
            out = b.take("6", q, "t_abc")
            self.assertEqual(out["reason"], "bad_qid", q)
        for aid in ("t_a" * 1 + "\n", "T_abc", "t-abc", "t_", "t_" + "a" * 61, "tt_abc", "", None, 5,
                    "t_ab\ncd", "t_abc\x00"):
            out = b.take("6", 1425, aid)
            self.assertFalse(out["ok"], aid)
            self.assertTrue(out["reason"].startswith("bad_"), (aid, out["reason"]))
        self.assertEqual(tr.calls, [])
        out = b.take("6", M, "t_" + "a" * 60)
        self.assertTrue(out["ok"])
        self.assertEqual(tr.calls[0]["cmd"]["qid"], M)

    def test_key_upper_bound_2_53_minus_1(self):
        M = 9007199254740991
        tr = FakeTransport()
        b = bb.Board0172(FakeRunner(tr))
        for k in (str(M + 1), "9" * 17, "9" * 32, "0" * 17 + "1", "9007199254740992"):
            out = b.take(k, 1425, "t_abc")
            self.assertEqual(out["reason"], "bad_key", k)
        self.assertEqual(tr.calls, [])
        for k in (str(M), "1", "0" * 16, "0" * 15 + "1"):
            tr.calls.clear()
            out = b.take(k, 1425, "t_abc")
            self.assertTrue(out["ok"], k)
            self.assertEqual(tr.calls[0]["cmd"]["key"], k)


class SafeKillCandidatesTests(unittest.TestCase):
    """F4: conservative kinds normalization + safe_kill_candidates filter."""

    def _items(self, raw_items):
        tr = make_bad_transport(lambda c: {"s": "resolved", "f": True, "items": raw_items})
        return bb.Board0172(FakeRunner(tr)).read_candidates(poll_timeout=0.01)

    def test_mixed_kind_string_not_coerced(self):
        out = self._items([{"key": "1", "qid": 1421, "state": 102, "kinds": [2, "3"]},
                           {"key": "2", "qid": 1422, "state": 102, "kinds": [2, 2]},
                           {"key": "3", "qid": 1423, "state": 102, "kinds": ["3"]},
                           {"key": "4", "qid": 1424, "state": 102, "kinds": [2, 3]},
                           {"key": "5", "qid": 1425, "state": 102, "kinds": [2, 2.0]},
                           {"key": "6", "qid": 1426, "state": 102, "kinds": [2, True]},
                           {"key": "7", "qid": 1427, "state": 102, "kinds": None},
                           {"key": "8", "qid": 1428, "state": 102, "kinds": []},
                           {"key": "9", "qid": 1429, "state": 102, "kinds": [1, 2]},
                           {"key": "10", "qid": 1430, "state": 103, "kinds": [2]},
                           {"key": "11", "qid": 1431, "state": 102, "kinds": [3]}])
        got = {i["key"]: i for i in out["items"]}
        self.assertTrue(out["ok"])
        for k in ("1", "3", "5", "6", "7", "8"):
            self.assertIsNone(got[k]["kinds"], k)
            self.assertTrue(got[k]["kindsUnknown"], k)
        self.assertEqual(got["2"]["kinds"], [2, 2])
        self.assertFalse(got["2"]["kindsUnknown"])
        self.assertEqual(got["4"]["kinds"], [2, 3])
        self.assertEqual(got["9"]["kinds"], [1, 2])
        self.assertEqual(got["11"]["kinds"], [3])
        safe, skipped = bb.safe_kill_candidates(out)
        self.assertEqual([i["key"] for i in safe], ["2", "9"])
        reasons = {s["key"]: s["reason"] for s in skipped}
        self.assertEqual(reasons["1"], "kinds_unknown")
        self.assertEqual(reasons["3"], "kinds_unknown")
        self.assertEqual(reasons["4"], "kind_not_allowed")
        self.assertEqual(reasons["10"], "not_state_102")
        self.assertEqual(reasons["11"], "kind_not_allowed")

    def test_unknown_flag_from_js_forces_none_even_if_kinds_list(self):
        out = self._items([{"key": "1", "qid": 1421, "state": 102, "kinds": [2], "kindsUnknown": True},
                           {"key": "2", "qid": 1422, "state": 102, "kinds": [2]}])
        got = {i["key"]: i for i in out["items"]}
        self.assertIsNone(got["1"]["kinds"])
        self.assertTrue(got["1"]["kindsUnknown"])
        self.assertEqual(got["2"]["kinds"], [2])
        safe, _ = bb.safe_kill_candidates(out)
        self.assertEqual([i["key"] for i in safe], ["2"])

    def test_ok_false_when_f_false_and_safe_rejects(self):
        tr = make_bad_transport(lambda c: {"s": "resolved", "f": False, "t": 1, "n": 0,
                                           "items": [{"key": "1", "qid": 1439, "state": 102, "kinds": [2]}]})
        out = bb.Board0172(FakeRunner(tr)).read_candidates(poll_timeout=0.01)
        self.assertFalse(out["ok"])
        self.assertFalse(out["f"])
        self.assertEqual(out["reason"], "f_false")
        self.assertEqual(len(out["items"]), 1)  # attached but must not be used
        safe, skipped = bb.safe_kill_candidates(out)
        self.assertEqual(safe, [])
        self.assertEqual([s["reason"] for s in skipped], ["not_ok"])
        # f missing or truthy non-bool is not true
        for fv in (1, "true", None):
            out2 = self._items([{"key": "1", "qid": 1439, "state": 102, "kinds": [2]}])
            out2["f"] = fv
            self.assertEqual(bb.safe_kill_candidates(out2)[0], [], fv)

    def test_safe_kill_candidates_accepts_plain_items_and_validates(self):
        items = [{"key": "1", "qid": 1439, "state": 102, "kinds": [1]},
                 {"key": "2", "qid": 1425, "state": 102, "kinds": [2, 1]},
                 {"key": "3", "qid": 1426, "state": 101, "kinds": [2]},
                 {"key": "4", "qid": 9007199254740992, "state": 102, "kinds": [2]},
                 {"key": 5, "qid": 1425, "state": 102, "kinds": [2]},
                 {"key": "6", "qid": 1425, "state": 102, "kinds": (2,)},
                 {"key": "7", "qid": 1425, "state": True, "kinds": [2]},
                 {"key": "8", "qid": 1425, "state": 102, "kinds": []},
                 {"key": "9", "qid": 1425, "state": 102, "kinds": [2], "kindsUnknown": True},
                 {"key": "10", "qid": 1425, "state": 102, "kinds": [2, "2"]}]
        safe, skipped = bb.safe_kill_candidates(items)
        self.assertEqual([i["key"] for i in safe], ["1", "2"])
        reasons = [s["reason"] for s in skipped]
        self.assertEqual(reasons, ["not_state_102", "bad_qid", "bad_key", "kinds_empty", "not_state_102",
                                   "kinds_empty", "kinds_unknown", "kinds_not_int"])
        # direct list with valid shape
        safe2, skip2 = bb.safe_kill_candidates([{"key": "9", "qid": 1478, "state": 102, "kinds": [2, 2], "kindsUnknown": False}])
        self.assertEqual(len(safe2), 1)
        self.assertEqual(skip2, [])
        self.assertEqual(bb.safe_kill_candidates("garbage"), ([], [{"index": None, "reason": "bad_input"}]))
        self.assertEqual(bb.safe_kill_candidates({"ok": False, "f": False, "items": []})[0], [])
        self.assertEqual(bb.safe_kill_candidates({"ok": True, "f": True, "items": "x"})[1][0]["reason"], "items_not_list")


if __name__ == "__main__":
    unittest.main(verbosity=2)
