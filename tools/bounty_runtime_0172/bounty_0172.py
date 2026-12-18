# -*- coding: utf-8 -*-
"""Client 0.17.2 adapter: same Frida persistent worker + same BountyRunner safety gates.

Only the JS templates change (0.17.2 removed globalThis.__mc; active world screen is
reachable via one getter wrapper on ScreenManager.prototype.active). Attempts still go
through bounty_host.AttemptStore on the real runs directory; no existing record is edited.
"""
from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import bounty_host as bh

RT = HERE / "js" / "moli_q0172_runtime.js"
FIN = HERE / "js" / "moli_q0172_finish.js"
REAL_RUNS = Path(r"D:/harness工作区/bounty-eb59/runs")


def make_runner(pid: int, runs_dir=REAL_RUNS, rpc_timeout: float = 10.0, submit_gap_min=2.0, submit_gap_max=3.0):
    tr = bh.FridaTransport(pid, runs_dir=Path(runs_dir), template=RT, persistent=True, rpc_timeout=rpc_timeout)
    tr.official_finish_template = str(FIN)
    r = bh.BountyRunner(tr, runs_dir=Path(runs_dir), rpc_timeout=rpc_timeout,
                        submit_gap_min=submit_gap_min, submit_gap_max=submit_gap_max)
    return r, tr


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--pid", type=int, required=True)
    ap.add_argument("--runs-dir", default=str(REAL_RUNS))
    ap.add_argument("--rpc-timeout", type=float, default=10.0)
    ap.add_argument("action", choices=["status", "deliver", "finish", "walk", "read-npc"])
    ap.add_argument("--qid", type=int, default=None)
    ap.add_argument("--max-wait", type=float, default=30.0)
    ap.add_argument("--poll-interval", type=float, default=0.5)
    ap.add_argument("--npc-distance", type=float, default=150.0)
    ap.add_argument("--retry-distance", action="store_true")
    ap.add_argument("--attempts", type=int, default=8)
    ap.add_argument("--arrive-wait", type=float, default=1.2)
    ap.add_argument("--x", type=float, default=None)
    ap.add_argument("--y", type=float, default=None)
    ap.add_argument("--close", action="store_true")
    ap.add_argument("--npc-id", type=int, default=None)
    ap.add_argument("--wait", type=float, default=3.5)
    a = ap.parse_args(argv)
    r, tr = make_runner(a.pid, a.runs_dir, a.rpc_timeout)
    try:
        if a.action == "status":
            out = r.status()
        elif a.action == "deliver":
            out = r.deliver(a.qid, max_wait=a.max_wait, poll_interval=a.poll_interval,
                            npc_distance=a.npc_distance, retry_rejected_distance=a.retry_distance,
                            attempts=a.attempts, arrive_wait=a.arrive_wait)
        elif a.action == "finish":
            out = r.finish(a.qid, wait=a.wait)
        elif a.action == "walk":
            out = r.walk(a.x, a.y, close=a.close)
        else:
            out = r.read_npc(a.npc_id)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0 if out.get("ok") else 1
    finally:
        try:
            tr._stop_persistent()
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(main())
