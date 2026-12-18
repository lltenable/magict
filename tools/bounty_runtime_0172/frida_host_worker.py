#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""One-attach Frida host worker for the existing moli V8 templates.

The worker attaches to an already running MCGame.exe once, installs one read-only
WriteUtf8 hook, and evaluates ASCII JS templates on demand from the same handle.
It does not open a new game, modify game files, or send network packets itself.
Requests and replies are JSON lines on stdin/stdout.
"""
from __future__ import annotations
import argparse
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
VENDOR = str(HERE / "vendor")
if VENDOR not in sys.path:
    sys.path.insert(0, VENDOR)
import frida  # noqa: E402

AGENT = r'''
'use strict';
var resultLog = [];
var v8 = Process.findModuleByName('v8.dll');
if (!v8) throw new Error('v8.dll not found');
var ex = v8.enumerateExports();
function find(sub) { for (var i = 0; i < ex.length; i++) if (ex[i].name.indexOf(sub) >= 0) return ex[i]; return null; }
var eGetCur = find('?GetCurrent@Isolate@v8@@');
var eGetCtx = find('?GetCurrentContext@Isolate@v8@@');
var eNewStr = find('?NewFromUtf8@String@v8@@');
var eCompile = find('?Compile@Script@v8@@SA?AV?$MaybeLocal@VScript');
var eRun = find('?Run@Script@v8@@QEAA?AV?$MaybeLocal@VValue');
var eWriteUtf8 = find('?WriteUtf8@String@v8@@QEBAH');
if (!eGetCur || !eGetCtx || !eNewStr || !eCompile || !eRun || !eWriteUtf8) throw new Error('missing V8 exports');
var state = {armed:false, done:false, busy:false, codeStr:null};
var fnGetCur = new NativeFunction(eGetCur.address, 'pointer', []);
var fnGetCtx = new NativeFunction(eGetCtx.address, 'pointer', ['pointer', 'pointer']);
var fnNewStr = new NativeFunction(eNewStr.address, 'pointer', ['pointer', 'pointer', 'pointer', 'int', 'int']);
var fnCompile = new NativeFunction(eCompile.address, 'pointer', ['pointer', 'pointer', 'pointer', 'pointer']);
var fnRun = new NativeFunction(eRun.address, 'pointer', ['pointer', 'pointer', 'pointer']);
function hex(p) { return p ? p.toString() : String(p); }
Interceptor.attach(eWriteUtf8.address, { onEnter: function () {
  if (state.busy || state.done || !state.armed) return;
  var codeStr = state.codeStr;
  if (typeof codeStr !== 'string' || !codeStr) return;
  state.busy = true;
  try {
    var iso = fnGetCur();
    if (!iso || iso.isNull()) { state.busy = false; return; }
    var sret = Memory.alloc(8); sret.writePointer(NULL);
    fnGetCtx(iso, sret);
    var ctx = sret.readPointer();
    if (!ctx || ctx.isNull()) { resultLog.push('ctx-null'); state.done = true; state.armed = false; state.busy = false; return; }
    var buf = Memory.allocUtf8String(codeStr);
    var sretS = Memory.alloc(8); sretS.writePointer(NULL);
    var rr1 = fnNewStr(sretS, iso, buf, 0, codeStr.length);
    var strVal = sretS.readPointer();
    if (!strVal || strVal.toString() === '0x0') { resultLog.push('newStr-failed'); state.done = true; state.armed = false; state.busy = false; return; }
    var sretC = Memory.alloc(8); sretC.writePointer(NULL);
    var rr2 = fnCompile(sretC, ctx, strVal, ptr(0));
    var scriptVal = sretC.readPointer();
    if (!scriptVal || scriptVal.toString() === '0x0') { resultLog.push('compile-failed'); state.done = true; state.armed = false; state.busy = false; return; }
    var sretR = Memory.alloc(8); sretR.writePointer(NULL);
    var rr3 = fnRun(scriptVal, sretR, ctx);
    resultLog.push('run=' + hex(rr3) + ' ret=' + hex(sretR.readPointer()));
  } catch (e) { resultLog.push('ERR ' + String(e && e.stack || e).slice(0, 200)); }
  finally { state.done = true; state.armed = false; state.busy = false; }
}});
rpc.exports = {
  arm: function (s) {
    if (typeof s !== 'string' || !s) return -1;
    state.codeStr = s; state.done = false; state.busy = false; state.armed = true; state.startedAt = Date.now();
    resultLog.length = 0;
    return s.length;
  },
  status: function () { return {armed: state.armed, done: state.done, busy: state.busy, log: resultLog.slice(-4), length: typeof state.codeStr === 'string' ? state.codeStr.length : 0}; }
};
'''


def emit(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=True, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def read_envelope(path: Path, nonce: str):
    try:
        st = path.stat()
        j = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None, None
    if not isinstance(j, dict) or j.get("ok") is not True or j.get("nonce") != nonce:
        return None, None
    v = j.get("v")
    if not isinstance(v, dict):
        return None, None
    return v, (st.st_mtime_ns, st.st_size)


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--pid", type=int, required=True)
    ap.add_argument("--out-fragment", default="moli-bounty-result.json")
    ap.add_argument("--timeout", type=float, default=18.0)
    a = ap.parse_args()
    local = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/AppData/Local")
    out_path = Path(local) / "MCGame" / a.out_fragment
    session = None
    agent = None
    try:
        session = frida.attach(int(a.pid))
        agent = session.create_script(AGENT)
        agent.load()
        emit({"ok": True, "ready": True, "pid": a.pid, "frida": frida.__version__, "out": str(out_path)})
    except Exception as e:
        emit({"ok": False, "error": "attach_or_agent:" + (str(e) or type(e).__name__)[:240]})
        try:
            if session is not None:
                session.detach()
        except Exception:
            pass
        return 2
    try:
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                req = json.loads(line)
                cmd = req.get("cmd")
                if cmd == "quit":
                    emit({"ok": True, "bye": True})
                    break
                if cmd == "ping":
                    emit({"ok": True, "pong": True, "status": agent.exports_sync.status()})
                    continue
                if cmd == "read":
                    nonce = str(req.get("nonce") or "")
                    v, stamp = read_envelope(out_path, nonce)
                    emit({"ok": True, "nonce": nonce, "v": v, "missing": v is None})
                    continue
                if cmd == "eval":
                    code = req.get("code")
                    if not isinstance(code, str) or not code:
                        emit({"ok": False, "error": "empty_code"})
                        continue
                    try:
                        before = out_path.stat()
                        before_stamp = (before.st_mtime_ns, before.st_size)
                    except Exception:
                        before_stamp = None
                    armed = agent.exports_sync.arm(code)
                    if not isinstance(armed, int) or armed < 0:
                        emit({"ok": False, "error": "arm_failed", "armed": str(armed)})
                        continue
                    deadline = time.monotonic() + float(a.timeout)
                    v = None
                    nonce = str(req.get("nonce") or "")
                    try:
                        # Nonce is embedded by the host in the template; retrieve it from
                        # the fresh output after the hook runs, then return the full envelope.
                        while time.monotonic() < deadline:
                            try:
                                st = out_path.stat()
                                if before_stamp is None or (st.st_mtime_ns, st.st_size) != before_stamp:
                                    j = json.loads(out_path.read_text(encoding="utf-8"))
                                    if isinstance(j, dict) and j.get("ok") is True and isinstance(j.get("v"), dict) and (not nonce or j.get("nonce") == nonce):
                                        v = j["v"]
                                        nonce = j.get("nonce")
                                        break
                            except Exception:
                                pass
                            time.sleep(0.01)
                    except Exception as e:
                        emit({"ok": False, "error": "read_after_eval:" + str(e)[:160]})
                        continue
                    if v is None:
                        try:
                            emit({"ok": False, "error": "eval_timeout", "status": agent.exports_sync.status()})
                        except Exception as e:
                            emit({"ok": False, "error": "eval_timeout_status:" + str(e)[:120]})
                        continue
                    emit({"ok": True, "nonce": nonce, "v": v})
                    continue
                emit({"ok": False, "error": "unknown_cmd"})
            except Exception as e:
                emit({"ok": False, "error": "worker_request:" + (type(e).__name__ + ":" + str(e))[:200]})
    finally:
        try:
            if session is not None:
                session.detach()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
