# -*- coding: utf-8 -*-
"""Offline tests for the 0.17.2 official builtin auto-battle autostart template + enable_auto().

No Frida, no game connection, no writes to real runs. Template is exercised in a
Node vm sandbox with fake ScreenManager/game/auto objects; enable_auto() is tested
against scripted transports.
"""
import json
import re
import shutil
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
import bounty_0172 as a172  # noqa: E402

TPL = KIT / "js" / "moli_q0172_autostart.js"
NODE = shutil.which("node")


class AutostartTemplateStaticTests(unittest.TestCase):
    def setUp(self):
        self.raw = TPL.read_bytes()
        self.src = self.raw.decode("utf-8")

    def test_ascii_and_size_budget(self):
        self.assertTrue(all(b < 128 for b in self.raw))
        self.assertLess(len(self.raw), 6144)
        cmd = {"op": "autostart", "nonce": "n" + "c" * 12, "id": "a" + "b" * 10}
        code = self.src.replace("__MOLI_CMD__", json.dumps(cmd, separators=(",", ":")))
        self.assertLess(len(code.encode("utf-8")), 6144)

    def test_contains_only_official_autostart_call(self):
        self.assertIn('C.op!=="autostart"', self.src)
        self.assertEqual(len(re.findall(r"startAuto\s*\(", self.src)), 1)
        self.assertIn("au.startAuto()", self.src)
        # method called on the object owning it (not detached)
        self.assertNotIn("var sa=au.startAuto", self.src)

    def test_forbidden_calls_absent(self):
        for bad in ("stopAuto", "hidePanel", "pressAuto", "restore(", "startedFight", "endedFight",
                    "useItemGold", "useItem", "useTransport", "net.call", "net.notify", "g.ask",
                    ".ask(", ".send(", "battleCmd", "pressUnit", "clicker", "clickNpc", "hitNpc",
                    "quests.finish", "takeCBQuest", "cancelQuest", "autoTask", "autoExp"):
            self.assertNotIn(bad, self.src, bad)

    def test_only_captures_active_getter_hook_and_full_result_shape(self):
        for marker in ("__moli0172", "ScreenManager.js", "already_on", "called", "autoKnown", "autoShown", "autoPlayed"):
            self.assertIn(marker, self.src, marker)
        # template itself never assigns auto fields directly (only the official method call); === comparisons are fine
        self.assertNotRegex(self.src, r"\bau\.(auto|shown|played)\s*=(?!=)")
        self.assertNotIn("g.auto.auto=", self.src)

    def test_bounty_0172_routes_autostart_and_exposes_enable_auto(self):
        src = (KIT / "bounty_0172.py").read_text(encoding="utf-8")
        self.assertIn('AUTOSTART = HERE / "js" / "moli_q0172_autostart.js"', src)
        self.assertIn('if cmd.get("op") == "autostart":', src)
        self.assertIn("def enable_auto(runner, poll_timeout=5.0):", src)


class EnableAutoFunctionTests(unittest.TestCase):
    def runner(self, reply):
        calls = []

        class Tr:
            def invoke(self, cmd, poll_timeout=0, allow_pending=False):
                calls.append(dict(cmd))
                if isinstance(reply, Exception):
                    raise reply
                return reply
        return type("R", (), {"transport": Tr()})(), calls

    def test_called_after_true_is_ok(self):
        r, calls = self.runner({"s": "called", "before": False, "after": True, "auto": True, "autoKnown": True,
                                "autoShown": True, "autoPlayed": 0, "inBattle": False, "mapId": 28})
        out = a172.enable_auto(r)
        self.assertTrue(out["ok"])
        self.assertTrue(out["called"])
        self.assertEqual(out["outcome"], "auto_enabled")
        self.assertEqual(out["auto"], True)
        self.assertEqual(out["autoKnown"], True)
        self.assertEqual(out["autoShown"], True)
        self.assertEqual(out["autoPlayed"], 0)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].get("op"), "autostart")

    def test_already_on_is_ok_not_called(self):
        r, calls = self.runner({"s": "already_on", "auto": True, "autoKnown": True, "autoShown": True, "autoPlayed": 3})
        out = a172.enable_auto(r)
        self.assertTrue(out["ok"])
        self.assertFalse(out["called"])
        self.assertEqual(out["outcome"], "already_on")
        self.assertEqual(out["auto"], True)
        self.assertEqual(out["autoPlayed"], 3)
        self.assertEqual(len(calls), 1)

    def test_called_but_after_false_is_not_ok(self):
        r, calls = self.runner({"s": "called", "before": False, "after": False, "auto": False, "autoKnown": True})
        out = a172.enable_auto(r)
        self.assertFalse(out["ok"])
        self.assertTrue(out["called"])
        self.assertEqual(out["outcome"], "still_off")
        self.assertEqual(len(calls), 1)

    def test_refused_or_unknown_is_not_ok(self):
        for reply, outcome in (({"s": "refused", "r": "no_auto_state"}, "refused"),
                               ({"s": "unknown", "r": "auto_state_unknown"}, "unknown"),
                               ({"s": "unknown", "r": "not_world"}, "unknown"),
                               (None, "bad_result"), ("junk", "bad_result")):
            r, calls = self.runner(reply)
            out = a172.enable_auto(r)
            self.assertFalse(out["ok"], reply)
            self.assertEqual(out["outcome"], outcome, reply)
            self.assertEqual(len(calls), 1)
            self.assertNotIn("retry", out)

    def test_exception_never_raises(self):
        r, calls = self.runner(bh.TransportError("worker_died"))
        out = a172.enable_auto(r)
        self.assertFalse(out["ok"])
        self.assertEqual(out["outcome"], "transport_error")
        self.assertIn("worker_died", out["reason"])
        self.assertEqual(len(calls), 1)

    def test_no_transport(self):
        out = a172.enable_auto(object())
        self.assertFalse(out["ok"])
        self.assertEqual(out["outcome"], "no_transport")


@unittest.skipUnless(NODE, "node not available")
class AutostartTemplateVmTests(unittest.TestCase):
    """Runs the real JS template in Node with a fake client environment."""

    def run_tpl(self, state, auto=None, op="autostart"):
        script = r"""
const fs=require('fs'), vm=require('vm');
const tplPath=process.argv[1], state=JSON.parse(process.argv[2]), op=process.argv[3];
const src=fs.readFileSync(tplPath,'utf8');
const cmd={op:op,nonce:'nonce1',id:'a1234567890'};
const code=src.replace('__MOLI_CMD__', JSON.stringify(cmd));
const written={};
const logs=[];
// fake auto state with official semantics
const au = state.auto || {};
au.calls = 0;
if (state.withStartAuto !== false) {
  au.startAuto = function(){ au.calls++; au.shown=true; au.auto=true; au.played=0; logs.push('startAuto'); return undefined; };
}
const g={auto: state.autoState === 'missing' ? undefined : au, player:{}};
const world={name: state.worldName || 'world', mapId: state.mapId || 28, inBattle: state.inBattle === true, game:g};
let current=world;
if (state.notWorld) { current={name:'login'}; }
const ScreenManager=function(){};
Object.defineProperty(ScreenManager.prototype,'active',{get:function(){return this.current;},set:function(v){this.current=v;},configurable:true});
const activeObj=new ScreenManager(); activeObj.current=current;
const ctx={
  __MOLI_CMD__:undefined,
  System:{get:(k)=> k.includes('ScreenManager.js') ? {ScreenManager} : null},
  jsb:{fileUtils:{getWritablePath:()=>'', writeStringToFile:(txt)=>{written.txt=txt;return true;}}},
  Date, JSON, Number, String, Object, Array, Math, isFinite,
};
ctx.globalThis=ctx;
vm.createContext(ctx);
// template uses __MOLI_CMD__ as a bare var
ctx.__MOLI_CMD__=cmd;
// The wrapper getter installed by the hook captures st.sm when the game reads active later;
// simulate the shared state already captured by a prior template pass.
ctx.__moli0172={sm:activeObj};
let ret;
try{ ret = vm.runInContext(code, ctx, {timeout:2000}); }catch(e){ console.log(JSON.stringify({thrown:String(e)})); process.exit(0); }
let out=null; try{ out=JSON.parse(written.txt); }catch(e){ out={parseError:String(e), raw:written.txt}; }
console.log(JSON.stringify({ret:ret, out:out.v, calls:au.calls, autoAfter:au.auto, shownAfter:au.shown, playedAfter:au.played}));
"""
        timeout = 10
        proc = subprocess.run([NODE, "-e", script, str(TPL), json.dumps(state), op], capture_output=True, text=True, timeout=timeout)
        if proc.returncode != 0:
            self.fail("node failed: %s %s" % (proc.stdout, proc.stderr))
        line = [x for x in proc.stdout.splitlines() if x.strip().startswith("{")]
        self.assertTrue(line, proc.stdout + proc.stderr)
        return json.loads(line[-1])

    def test_wild_map_auto_off_calls_official_startAuto_and_reports_after_true(self):
        res = self.run_tpl({"auto": {"auto": False, "shown": False, "played": 0}, "mapId": 28})
        v = res["out"]
        self.assertEqual(v["s"], "called")
        self.assertEqual(v["before"], False)
        self.assertEqual(v["after"], True)
        self.assertEqual(v["auto"], True)
        self.assertIs(v["autoKnown"], True)
        self.assertEqual(v["autoShown"], True)
        self.assertEqual(v["autoPlayed"], 0)
        self.assertEqual(v["inBattle"], False)
        self.assertEqual(v["mapId"], 28)
        self.assertEqual(res["calls"], 1)
        self.assertIs(res["autoAfter"], True)
        self.assertEqual(res["ret"], '{"ok":true,"nonce":"nonce1"}')

    def test_already_on_is_idempotent_no_second_call(self):
        res = self.run_tpl({"auto": {"auto": True, "shown": False, "played": 7}, "mapId": 28})
        v = res["out"]
        self.assertEqual(v["s"], "already_on")
        self.assertEqual(v["auto"], True)
        self.assertEqual(v["autoPlayed"], 7)
        self.assertEqual(res["calls"], 0)

    def test_unknown_auto_state_is_not_called(self):
        for st in ({"auto": {"auto": "true", "shown": False, "played": 0}}, {"auto": {"shown": False}}, {"auto": {"auto": None}}):
            res = self.run_tpl(st)
            self.assertEqual(res["out"], {"s": "unknown", "r": "auto_state_unknown"})
            self.assertEqual(res["calls"], 0)

    def test_missing_auto_object_refused(self):
        res = self.run_tpl({"autoState": "missing"})
        self.assertEqual(res["out"], {"s": "refused", "r": "no_auto_state"})

    def test_missing_startAuto_is_unknown_not_called(self):
        res = self.run_tpl({"auto": {"auto": False, "shown": False, "played": 0}, "withStartAuto": False})
        self.assertEqual(res["out"], {"s": "unknown", "r": "auto_api_unavailable"})

    def test_not_world_or_wrong_op_refused(self):
        res = self.run_tpl({"auto": {"auto": False, "shown": False, "played": 0}, "notWorld": True})
        self.assertEqual(res["out"], {"s": "unknown", "r": "not_world"})
        res2 = self.run_tpl({"auto": {"auto": False, "shown": False, "played": 0}}, op="other")
        self.assertEqual(res2["out"], {"s": "refused", "r": "op"})
        self.assertEqual(res2["calls"], 0)

    def test_startAuto_exception_reported_not_swallowed(self):
        script = r"""
const fs=require('fs');
const src=fs.readFileSync(process.argv[1],'utf8');
const vm=require('vm');
const cmd={op:'autostart',nonce:'n1'};
const code=src.replace('__MOLI_CMD__', JSON.stringify(cmd));
const written={};
const au={auto:false,shown:false,played:0,startAuto:function(){au.auto=true;throw new Error('boom');}};
const g={auto:au,player:{}};
const world={name:'world',mapId:28,inBattle:false,game:g};
function SM(){}
Object.defineProperty(SM.prototype,'active',{get:function(){return world;},configurable:true});
const obj=new SM(); obj.current=world;
const ctx={System:{get:()=>({ScreenManager:SM})},jsb:{fileUtils:{getWritablePath:()=>'',writeStringToFile:(t)=>{written.txt=t;return true;}}},Date,JSON,Number,String,Object,Array,Math,isFinite,__MOLI_CMD__:cmd};
ctx.globalThis=ctx; ctx.__moli0172={sm:obj}; vm.createContext(ctx);
vm.runInContext(code,ctx);
console.log(JSON.stringify(JSON.parse(written.txt).v));
"""
        proc = subprocess.run([NODE, "-e", script, str(TPL)], capture_output=True, text=True, timeout=10)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        v = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertEqual(v["s"], "error")
        self.assertIn("start_auto_throw", v["r"])
        self.assertIn("boom", v["r"])


if __name__ == "__main__":
    unittest.main()
