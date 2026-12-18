# -*- coding: utf-8 -*-
"""Client 0.17.2 adapter: same Frida persistent worker + same BountyRunner safety gates.

Only the JS templates change (0.17.2 removed globalThis.__mc; active world screen is
reachable via one getter wrapper on ScreenManager.prototype.active). Attempts still go
through bounty_host.AttemptStore on the real runs directory; no existing record is edited.

Teleport (2026-12-18): user approved free client teleport and pointed at the client's own
chat-link form `[@MA|mapId|mapName]` (e.g. `[@MA|9|东玄城]`). In 0.17.2 that link runs
LinkEvents -> MapTransport.  When the bag holds a TIMED_PASS transport item (e.g. 1363
逍遥游(30天)), MapTransport.single() takes the free branch
`Core.useTransport(mapId, false)` -> `net.notify('useTransport',[mapId,false])`.
The paid branch `useItemGold` is never called by our code; the template refuses unless a
free timed pass is present. No gold/currency item is ever spent by this adapter.
"""
from __future__ import annotations
import argparse
import copy
import json
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import bounty_host as bh

RT = HERE / "js" / "moli_q0172_runtime.js"
FIN = HERE / "js" / "moli_q0172_finish.js"
TRANS = HERE / "js" / "moli_q0172_transport.js"
BOARD = HERE / "js" / "moli_q0172_board.js"
FLAGS = HERE / "js" / "moli_q0172_flags.js"
AUTOSTART = HERE / "js" / "moli_q0172_autostart.js"
REAL_RUNS = Path(r"D:/harness工作区/bounty-eb59/runs")

MA_RE = re.compile(r"^\[@MA\|(\d+)\|([^\]|]+)(?:\|[^\]|]*)*\]$")


def parse_ma_link(text):
    """Parse the client's native `[@MA|mapId|mapName]` chat link form."""
    s = (text or "").strip()
    m = MA_RE.match(s)
    if not m:
        return None
    return {"mapId": int(m.group(1)), "mapName": m.group(2).strip(), "form": s}


class Teleport0172:
    """Free client teleport via the official 0.17.2 MapTransport free branch."""

    def __init__(self, runner):
        self.r = runner
        self.tr = runner.transport

    def _invoke(self, payload, poll_timeout=0):
        return self.tr.invoke(payload, poll_timeout=poll_timeout)

    def teleport(self, map_id, expect_map=None, wait_s=8.0, poll_interval=0.5):
        st = self.r.status()
        st = st.get("status", {})
        out = {"ok": False, "phase": "teleport", "toMapId": int(map_id), "ticks": []}
        if not st.get("ready"):
            out.update({"outcome": "unknown_status_stop", "reason": st.get("reason")})
            return out
        sc = st.get("scene") or {}
        cur_map = sc.get("mapId")
        out["fromMapId"] = cur_map
        if expect_map is not None and cur_map != expect_map:
            out.update({"outcome": "unexpected_current_map", "expectMapId": expect_map})
            return out
        if cur_map == int(map_id):
            out.update({"ok": True, "outcome": "already_on_map"})
            return out
        t0 = time.monotonic()
        v = self._invoke({"op": "transport", "toMap": int(map_id), "expectMapId": cur_map}, poll_timeout=0)
        out["send"] = v
        if not isinstance(v, dict) or v.get("s") != "sent":
            out.update({"outcome": "transport_refused_" + str((v or {}).get("r") or (v or {}).get("s") or "bad")})
            return out
        # Wait until a fresh observe shows the new map (move may take a moment; do not treat sent as success).
        while time.monotonic() - t0 <= max(0.0, float(wait_s)):
            time.sleep(max(0.05, float(poll_interval)))
            st2 = self.r.status().get("status", {})
            sc2 = st2.get("scene") or {}
            out["ticks"].append({"t": round(time.monotonic() - t0, 2), "mapId": sc2.get("mapId"),
                                 "pos": [st2.get("player", {}).get("posX"), st2.get("player", {}).get("posY")],
                                 "inBattle": sc2.get("inBattle"), "fighting": sc2.get("fighting")})
            if st2.get("ready") and sc2.get("mapId") == int(map_id):
                out.update({"ok": True, "outcome": "arrived", "mapId": sc2.get("mapId"),
                            "pos": [st2.get("player", {}).get("posX"), st2.get("player", {}).get("posY")],
                            "elapsed": round(time.monotonic() - t0, 2), "after": st2})
                return out
        out.update({"outcome": "teleport_unconfirmed", "elapsed": round(time.monotonic() - t0, 2)})
        return out


class Frida0172(bh.FridaTransport):
    """FridaTransport that also routes op=transport to the 0.17.2 free-teleport template.

    bounty_host.invoke only special-cases op=questfinish; overriding invoke here keeps the
    upstream host file byte-identical to the published version while adding teleport.
    """

    def invoke(self, cmd, poll_timeout=10.0, allow_pending=False):
        if cmd.get("op") == "transport":
            return self._invoke_with_template(TRANS, cmd, poll_timeout=poll_timeout, allow_pending=allow_pending)
        if cmd.get("op") in ("cbinit", "cbtake"):
            return self._invoke_with_template(BOARD, cmd, poll_timeout=poll_timeout, allow_pending=allow_pending)
        if cmd.get("op") in ("cbflag", "cbflagcount"):
            return self._invoke_with_template(FLAGS, cmd, poll_timeout=poll_timeout, allow_pending=allow_pending)
        if cmd.get("op") == "autostart":
            return self._invoke_with_template(AUTOSTART, cmd, poll_timeout=poll_timeout, allow_pending=allow_pending)
        return super().invoke(cmd, poll_timeout=poll_timeout, allow_pending=allow_pending)

    def _invoke_with_template(self, template_path, cmd, poll_timeout=10.0, allow_pending=False):
        if self.persistent:
            saved = self.template
            self.template = str(template_path)
            try:
                return self._invoke_persistent(cmd, poll_timeout=poll_timeout, allow_pending=allow_pending)
            finally:
                self.template = saved
        saved = self.template
        self.template = str(template_path)
        try:
            return super().invoke(cmd, poll_timeout=poll_timeout, allow_pending=allow_pending)
        finally:
            self.template = saved


class Ledger0172(bh.AttemptStore):
    """AttemptStore that also loads/persists the official flag-refresh bucket 'flag'.

    The accepted upstream AttemptStore only knows 'take' and 'finish'; its on-disk format
    is a JSON object keyed by bucket. Subclassing here keeps bounty_host.py untouched and
    keeps existing take/finish records byte-compatible: this class only adds a third
    bucket. Old ledgers without 'flag' load as {'take':..., 'finish':..., 'flag':{}}.
    """

    def __init__(self, path, log_dir=None):
        super().__init__(path, log_dir=log_dir)
        self.data.setdefault("flag", {})
        if self.data.get("_load_error"):
            return
        try:
            if self.path.exists():
                j = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(j, dict) and isinstance(j.get("flag"), dict):
                    self.data["flag"] = dict(j["flag"])
                if isinstance(j, dict) and isinstance(j.get("archive"), dict):
                    self.data["archive"] = copy.deepcopy(j["archive"])
        except Exception:
            pass

    def archive_finish_cycle(self, qid, reason="new_cycle_after_retake"):
        """Move the current finish record of qid into archive (new retake cycle).

        The old record is deep-copied with every field intact, plus archivedAt and
        archiveReason, appended to data['archive']['finish'][qid], then removed from
        the live finish bucket so the next official finish claims a fresh action id.
        """
        if self.data.get("_load_error"):
            return None
        k = str(qid)
        bucket = self.data.get("finish")
        if not isinstance(bucket, dict) or k not in bucket:
            return None
        old = bucket.get(k)
        arch = self.data.setdefault("archive", {})
        if not isinstance(arch, dict):
            arch = {}
            self.data["archive"] = arch
        fin = arch.setdefault("finish", {})
        if not isinstance(fin, dict):
            fin = {}
            arch["finish"] = fin
        lst = fin.get(k)
        if not isinstance(lst, list):
            lst = []
            fin[k] = lst
        now = bh.now_iso()
        entry = copy.deepcopy(old) if isinstance(old, dict) else {"value": copy.deepcopy(old)}
        entry["archivedAt"] = now
        entry["archiveReason"] = reason
        lst.append(entry)
        del bucket[k]
        bh.atomic_write(self.path, self.data)
        return {"ok": True, "qid": qid, "archivedActionId": old.get("action_id") if isinstance(old, dict) else None,
                "archivedStatus": old.get("status") if isinstance(old, dict) else None,
                "archivedAt": now, "archiveReason": reason, "archivedCount": len(lst)}

    def archive_take_offer(self, key, reason="new_offer_same_key"):
        """Move a prior take[key] record into archive.take[key] before a new offer.

        The board reuses small numeric keys across refreshes for different qids.
        Only when the incoming qid differs from the archived record's qid is this
        called; every old field is preserved plus archivedAt/archiveReason.
        """
        if self.data.get("_load_error"):
            return None
        k = str(key)
        bucket = self.data.get("take")
        if not isinstance(bucket, dict) or k not in bucket:
            return None
        old = bucket.get(k)
        arch = self.data.setdefault("archive", {})
        if not isinstance(arch, dict):
            arch = {}
            self.data["archive"] = arch
        tk = arch.setdefault("take", {})
        if not isinstance(tk, dict):
            tk = {}
            arch["take"] = tk
        lst = tk.get(k)
        if not isinstance(lst, list):
            lst = []
            tk[k] = lst
        now = bh.now_iso()
        entry = copy.deepcopy(old) if isinstance(old, dict) else {"value": copy.deepcopy(old)}
        entry["archivedAt"] = now
        entry["archiveReason"] = reason
        lst.append(entry)
        del bucket[k]
        bh.atomic_write(self.path, self.data)
        return {"ok": True, "key": k, "qid": old.get("qid") if isinstance(old, dict) else None,
                "archivedActionId": old.get("action_id") if isinstance(old, dict) else None,
                "archivedStatus": old.get("status") if isinstance(old, dict) else None,
                "archivedAt": now, "archiveReason": reason, "archivedCount": len(lst)}


def make_runner(pid: int, runs_dir=REAL_RUNS, rpc_timeout: float = 10.0, submit_gap_min=2.0, submit_gap_max=3.0):
    tr = Frida0172(pid, runs_dir=Path(runs_dir), template=RT, persistent=True, rpc_timeout=rpc_timeout)
    tr.official_finish_template = str(FIN)
    r = bh.BountyRunner(tr, runs_dir=Path(runs_dir), rpc_timeout=rpc_timeout,
                        submit_gap_min=submit_gap_min, submit_gap_max=submit_gap_max)
    r.attempts = Ledger0172(Path(runs_dir) / "bounty_attempts.json", log_dir=Path(runs_dir))
    return r, tr


def deliver_any(r, qid, max_wait=40.0, poll_interval=0.5, npc_distance=150.0, retry_distance=False,
                attempts=8, arrive_wait=1.2, wait_transport=8.0):
    """Same-map deliver, but if the target NPC is on another map first do free teleport.

    Only free teleport (timed pass present) is ever attempted; paid branch is refused in JS.
    """
    st = r.status().get("status", {})
    if not st.get("ready"):
        return {"ok": False, "phase": "deliver_any", "outcome": "unknown_status_stop", "reason": st.get("reason")}
    q = bh.find_bounty(st, qid)
    if q is None:
        return {"ok": False, "phase": "deliver_any", "outcome": "quest_not_found_stop"}
    if q.get("captureBlock") is True or q.get("capture") is True:
        return {"ok": False, "phase": "deliver_any", "outcome": "capture_manual_only"}
    npc_id = q.get("finishNpc")
    static = bh._read_static_npc(npc_id, r.npc_db_path) if isinstance(npc_id, int) else None
    cur_map = (st.get("scene") or {}).get("mapId")
    tp = None
    if static is not None and cur_map != static["mapId"]:
        tp = Teleport0172(r).teleport(static["mapId"], expect_map=cur_map, wait_s=wait_transport, poll_interval=poll_interval)
        if not tp.get("ok"):
            return {"ok": False, "phase": "deliver_any", "outcome": "teleport_failed", "teleport": tp, "qid": qid}
    res = r.deliver(qid, max_wait=max_wait, poll_interval=poll_interval, npc_distance=npc_distance,
                    retry_rejected_distance=retry_distance, attempts=attempts, arrive_wait=arrive_wait)
    if tp is not None:
        res = dict(res); res["teleport"] = tp
    return res


def enable_auto(runner, poll_timeout=5.0):
    """Turn on the user's built-in auto battle via the official g.auto.startAuto().

    Single official call through op="autostart". The JS method returns undefined, so
    success is judged only by the immediate re-read: auto===true. Never raises; never
    touches other fields (shown/played/defend*/game.ui) and never stops the auto.

    Returns {"ok", "called", "attempted", "outcome", "auto", "autoKnown", "autoShown",
             "autoPlayed", "inBattle", "mapId", ...}. ok True only when auto is confirmed
    true after the call (or was already on).
    """
    out = {"ok": False, "called": False, "attempted": False, "phase": "enable_auto",
           "outcome": "not_started", "auto": None, "autoKnown": None,
           "autoShown": None, "autoPlayed": None, "inBattle": None, "mapId": None}
    tr = getattr(runner, "transport", None)
    invoke = getattr(tr, "invoke", None)
    if not callable(invoke):
        out["outcome"] = "no_transport"
        return out
    out["attempted"] = True
    try:
        v = invoke({"op": "autostart"}, poll_timeout=poll_timeout)
    except Exception as exc:
        out.update({"outcome": "transport_error", "reason": "%s:%s" % (type(exc).__name__, str(exc)[:160])})
        return out
    out["raw"] = v if isinstance(v, dict) else None
    if not isinstance(v, dict):
        out["outcome"] = "bad_result"
        return out
    for k in ("auto", "autoKnown", "autoShown", "autoPlayed", "inBattle", "mapId"):
        if k in v:
            out[k] = v.get(k)
    s = v.get("s")
    out["s"] = s if isinstance(s, str) else None
    if s == "called":
        out["called"] = True
        if v.get("after") is True and v.get("auto") is True:
            out.update({"ok": True, "outcome": "auto_enabled", "auto": True, "autoKnown": True})
        else:
            out.update({"ok": False, "outcome": "still_off",
                        "reason": "official_startAuto_called_but_auto_not_true"})
        return out
    if s == "already_on":
        out.update({"ok": True, "called": False, "outcome": "already_on", "auto": True, "autoKnown": True})
        return out
    reason = v.get("r") or v.get("e") or s or "unknown"
    out.update({"ok": False, "called": False, "outcome": str(s or "refused"), "reason": str(reason)[:200]})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--pid", type=int, required=True)
    ap.add_argument("--runs-dir", default=str(REAL_RUNS))
    ap.add_argument("--rpc-timeout", type=float, default=10.0)
    ap.add_argument("action", choices=["status", "deliver", "deliver-any", "finish", "walk", "read-npc", "teleport"])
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
    ap.add_argument("--map", type=int, default=None)
    ap.add_argument("--link", type=str, default=None, help="client chat-link form, e.g. [@MA|9|东玄城]")
    ap.add_argument("--teleport-wait", type=float, default=8.0)
    a = ap.parse_args(argv)
    r, tr = make_runner(a.pid, a.runs_dir, a.rpc_timeout)
    try:
        if a.action == "status":
            out = r.status()
        elif a.action == "deliver":
            out = r.deliver(a.qid, max_wait=a.max_wait, poll_interval=a.poll_interval,
                            npc_distance=a.npc_distance, retry_rejected_distance=a.retry_distance,
                            attempts=a.attempts, arrive_wait=a.arrive_wait)
        elif a.action == "deliver-any":
            out = deliver_any(r, a.qid, max_wait=a.max_wait, poll_interval=a.poll_interval,
                              npc_distance=a.npc_distance, retry_distance=a.retry_distance,
                              attempts=a.attempts, arrive_wait=a.arrive_wait, wait_transport=a.teleport_wait)
        elif a.action == "finish":
            out = r.finish(a.qid, wait=a.wait)
        elif a.action == "walk":
            out = r.walk(a.x, a.y, close=a.close)
        elif a.action == "teleport":
            if a.link:
                parsed = parse_ma_link(a.link)
                if not parsed:
                    raise SystemExit("invalid [@MA|mapId|mapName] link: %r" % (a.link,))
                map_id = parsed["mapId"]
            else:
                map_id = a.map
            if map_id is None:
                raise SystemExit("teleport requires --map N or --link '[@MA|N|Name]'")
            out = Teleport0172(r).teleport(map_id, wait_s=a.teleport_wait, poll_interval=a.poll_interval)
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
