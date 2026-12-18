# -*- coding: utf-8 -*-
"""Deliver several eligible same-map bounties in ONE persistent 0.17.2 session.

Safety: reuses bounty_host.BountyRunner.deliver gates (non-capture live integer kinds
{1,2}, state 104, fresh runtime NPC distance, official g.quests.finish). Existing
attempts (any status) are never resent. Submits are paced by the runner's 2-3s rng.
"""
from __future__ import annotations
import json, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import bounty_0172 as a0172

pid = int(sys.argv[1])
qids = [int(x) for x in sys.argv[2].split(",") if x.strip()]
log = Path(sys.argv[3])
r, tr = a0172.make_runner(pid)
results = []
try:
    for qid in qids:
        t0 = time.monotonic()
        try:
            out = r.deliver(qid, max_wait=35, poll_interval=0.5, npc_distance=150.0,
                            retry_rejected_distance=False, attempts=4, arrive_wait=1.2)
        except Exception as e:
            out = {"ok": False, "outcome": "exception", "reason": type(e).__name__ + ":" + str(e)[:200]}
        last = out.get("last") or {}
        row = {
            "qid": qid, "ok": out.get("ok"), "outcome": out.get("outcome"),
            "attemptsMade": out.get("attemptsMade"), "actionId": out.get("actionId"),
            "distance": out.get("distance"), "response": out.get("response"),
            "finishOutcome": out.get("finishOutcome") or last.get("outcome"),
            "reason": out.get("reason") or last.get("reason"),
            "officialResult": last.get("officialResult") or out.get("officialResult"),
            "pacing": last.get("pacing"), "elapsedS": round(time.monotonic() - t0, 1),
            "afterSummary": {k: (out.get("after") or {}).get("summary", {}).get(k) for k in ("totalBounties", "readyQids", "inProgressQids")},
        }
        results.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)
        log.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
        # Ambiguous/failed outcome: stop batch (never resend anything automatically).
        if not out.get("ok"):
            break
    st = r.status()
    stt = st.get("status", {})
    summary = {"ok": st.get("ok"), "ready": stt.get("ready"), "player": stt.get("player"),
               "scene": stt.get("scene"), "summary": stt.get("summary"), "observedAt": stt.get("observedAt")}
    (log.parent / (log.stem + "_after.json")).write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print("FINAL", json.dumps(summary.get("summary"), ensure_ascii=False), flush=True)
finally:
    try:
        tr._stop_persistent()
    except Exception:
        pass
