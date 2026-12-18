# -*- coding: utf-8 -*-
"""0.17.2 CallBoard (悬赏板) thin layer: official read-only `initCB` + `takeCBQuest` template calls.

Usage (offline / live):
    import bounty_0172 as a172
    from bounty_board_0172 import Board0172, safe_kill_candidates
    r, tr = a172.make_runner(pid)            # or: r = bh.BountyRunner(tr)
    b = Board0172(r)                         # also Board0172.from_transport(tr)

    cand = b.read_candidates()               # -> {ok,f,items:[{key,qid,state,kinds,kindsUnknown,name}],...}
    safe, skipped = safe_kill_candidates(cand)   # caller MUST use this filter
    res  = b.take(safe[0]["key"], safe[0]["qid"], "t_<caller-chosen-id>")

Safety contract for the orchestrator (上层必须检查 f===true，并按 safe_kill_candidates 过滤):
  * read_candidates()["ok"] is True ONLY when the reply has f === true (s === "resolved").
    A reply with f:false returns ok False (items, if any, are still attached for diagnosis).
  * Callers MUST check f is True / ok is True and MUST filter through
    safe_kill_candidates() before taking anything. Kinds are never coerced: a kind list
    containing a string/float/bool or any unknown value becomes kinds=None,
    kindsUnknown=True on BOTH the JS and the Python side.
  * `take()` is strict: key must be a str of 1..16 digits with numeric value <= 2**53-1,
    qid a positive int <= 2**53-1, action_id a str strictly matching
    t_[A-Za-z0-9_-]{1,60} (fullmatch, no trailing newline). Invalid input is refused
    without invoking the transport.

This layer never persists attempts, never retries, never confirms a take, and never
generates long-lived action semantics: the caller (orchestrator) owns the action id,
the attempts ledger and the post-take official `book.questList` / `onAddChaQuest`
confirmation. Every request is sent through the official `game.ask(...)` inside the
game client; no raw RPC packets, no shared `net.call` mutation.
"""
from __future__ import annotations
import math
import re
import time
import uuid

import bounty_host as bh

MAX_ID = 9007199254740991  # 2**53 - 1, shared upper bound for key and qid
KEY_RE = re.compile(r"[0-9]{1,16}")
ACTION_RE = re.compile(r"t_[A-Za-z0-9_-]{1,60}")
FLAG_ACTION_RE = re.compile(r"r_[A-Za-z0-9_-]{1,60}")
ALLOWED_KINDS = frozenset((1, 2))
SAFE_STATE = 102
# ITEM_CALLBOARD=[731,1330,1331,1332,1333,1335] indexed by refresh color k=0..5
# (callBoard.js refreshPlan -> game.ask('initCBByItem',[k])). k=3 is the blue flag.
CALLBOARD_FLAGS = {0: 731, 1: 1330, 2: 1331, 3: 1332, 4: 1333, 5: 1335}
DEFAULT_FLAG_COLOR = 3
DEFAULT_FLAG_TEMPLATE = 1332


def flag_item_for(k):
    """Blue/white/green/.../orange flag template id for color index k, or None."""
    if not _is_int(k) or k not in CALLBOARD_FLAGS:
        return None
    return CALLBOARD_FLAGS[k]


def _reason(v, default):
    if not isinstance(v, dict):
        return default
    r = v.get("r")
    if r is None or r == "":
        r = v.get("e")
    if r is None or r == "":
        r = v.get("info")
    if r is None or r == "":
        return str(v.get("s") or default)
    return str(r)[:200]


def _is_int(x):
    return isinstance(x, int) and not isinstance(x, bool)


def _valid_timeout(poll_timeout):
    if isinstance(poll_timeout, bool) or not isinstance(poll_timeout, (int, float)):
        return None
    try:
        v = float(poll_timeout)
    except (OverflowError, ValueError):
        return None
    if not math.isfinite(v) or v < 0:
        return None
    return v


def _num_or_none(x):
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    if isinstance(x, float) and not math.isfinite(x):
        return None
    return x


def _norm_state(x):
    if isinstance(x, bool):
        return None
    if isinstance(x, int):
        return x
    if isinstance(x, float):
        if not math.isfinite(x) or x != math.floor(x):
            return None
        return int(x)
    return None


def _key_ok(key):
    return isinstance(key, str) and KEY_RE.fullmatch(key) is not None and int(key) <= MAX_ID


def _norm_items(raw_items):
    """Normalize template items conservatively. Returns (items, skipped, reasons).

    Never raises on malformed rows: a bad row is skipped and its reason recorded.
    kinds is kept ONLY when it is a list whose every element is a real int (bool is
    not int here); otherwise kinds=None with kindsUnknown=True. No coercion ever.
    """
    items = []
    skipped = []
    reasons = []
    if not isinstance(raw_items, list):
        reasons.append("items:not_list")
        return items, skipped, reasons
    for i, it in enumerate(raw_items):
        reason = None
        if not isinstance(it, dict):
            reason = "not_dict"
        else:
            key = it.get("key")
            if not _key_ok(key):
                reason = "bad_key"
            else:
                qid = it.get("qid")
                if not _is_int(qid) or qid <= 0 or qid > MAX_ID:
                    reason = "bad_qid"
                else:
                    st = _norm_state(it.get("state"))
                    if st is None:
                        reason = "bad_state"
        if reason is not None:
            entry = {"index": i, "reason": reason}
            if isinstance(it, dict):
                k = it.get("key")
                if isinstance(k, str):
                    entry["key"] = k[:40]
                q = it.get("qid")
                if _is_int(q):
                    entry["qid"] = q
            skipped.append(entry)
            reasons.append("items[%d]:%s" % (i, reason))
            continue
        kinds_raw = it.get("kinds")
        unknown = it.get("kindsUnknown") is True
        if isinstance(kinds_raw, list) and len(kinds_raw) > 0 and not unknown and all(type(k) is int for k in kinds_raw):
            kinds = list(kinds_raw)
            kinds_unknown = False
        else:
            kinds = None
            kinds_unknown = True
        name = it.get("name")
        name = name if isinstance(name, str) else None
        items.append({"key": key, "qid": qid, "state": st, "kinds": kinds,
                      "kindsUnknown": kinds_unknown, "name": name})
    return items, skipped, reasons


def _skip_entry(it, idx, reason):
    if isinstance(it, dict):
        e = dict(it)
        e["index"] = idx
        e["reason"] = reason
        return e
    return {"index": idx, "reason": reason}


def safe_kill_candidates(reply_or_items):
    """Return (safe, skipped): only candidates the orchestrator may ever take.

    reply_or_items: the dict returned by read_candidates() (preferred) or an items list.
    A dict is accepted only when ok is True and f is True; f:false / ok:false replies
    are rejected wholesale. Each kept item must have state == 102 and kinds a non-empty
    list of real ints (bool/float/str excluded) all in {1, 2}; duplicates like [2, 2]
    are kept. kind 3 (capture), mixed kinds e.g. [2, 3], empty kinds, unknown kinds and
    any item flagged kindsUnknown=True are rejected with a reason in skipped.
    """
    safe = []
    skipped = []
    if isinstance(reply_or_items, dict):
        ok = reply_or_items.get("ok") is True
        f = reply_or_items.get("f") is True
        if not (ok and f):
            items = reply_or_items.get("items")
            if isinstance(items, list):
                for i, it in enumerate(items):
                    skipped.append(_skip_entry(it, i, "not_ok"))
            else:
                skipped.append({"index": None, "reason": "not_ok"})
            return safe, skipped
        items = reply_or_items.get("items")
    elif isinstance(reply_or_items, list):
        items = reply_or_items
    else:
        return safe, [{"index": None, "reason": "bad_input"}]
    if not isinstance(items, list):
        return safe, [{"index": None, "reason": "items_not_list"}]
    for i, it in enumerate(items):
        if not isinstance(it, dict):
            skipped.append({"index": i, "reason": "not_dict"})
            continue
        reason = None
        if not _key_ok(it.get("key")):
            reason = "bad_key"
        qid = it.get("qid")
        if reason is None and (not _is_int(qid) or qid <= 0 or qid > MAX_ID):
            reason = "bad_qid"
        state = it.get("state")
        if reason is None and not (_is_int(state) and state == SAFE_STATE):
            reason = "not_state_102"
        if reason is None and it.get("kindsUnknown") is True:
            reason = "kinds_unknown"
        if reason is None:
            kinds = it.get("kinds")
            if not isinstance(kinds, list) or len(kinds) == 0:
                reason = "kinds_empty"
            elif not all(type(k) is int for k in kinds):
                reason = "kinds_not_int"
            elif any(k not in ALLOWED_KINDS for k in kinds):
                reason = "kind_not_allowed"
        if reason is None:
            safe.append(it)
        else:
            skipped.append(_skip_entry(it, i, reason))
    return safe, skipped


class Board0172:
    """CallBoard access over an existing 0.17.2 runner/transport.

    runner: bh.BountyRunner instance (uses runner.transport), or a transport object
    exposing invoke(cmd, poll_timeout=...). Construct from a transport directly with
    Board0172.from_transport(tr).

    Callers MUST check reply["f"] is True (and reply["ok"] is True) and filter items
    through safe_kill_candidates() before any take.
    """

    def __init__(self, runner):
        tr = getattr(runner, "transport", None)
        if tr is None and hasattr(runner, "invoke"):
            tr = runner
        if tr is None or not hasattr(tr, "invoke"):
            raise TypeError("Board0172 requires a runner with .transport or a transport with .invoke")
        self.runner = runner
        self.transport = tr

    @classmethod
    def from_transport(cls, transport):
        return cls(transport)

    def _invoke(self, payload, poll_timeout):
        try:
            return self.transport.invoke(payload, poll_timeout=poll_timeout), None
        except Exception as e:  # transport timeout / worker death / refused payload
            return None, "transport_error:" + str(e)[:160]

    def read_candidates(self, poll_timeout=10.0):
        """Read-only `initCB`. Never raises on failure.

        ok is True only when s == "resolved" and f is True. Items are normalized
        conservatively; malformed rows are skipped into `skipped`/`reasons` while
        still returning ok True if f was true and at least the reply was valid.
        poll_timeout must be a finite non-negative int/float, else ok False without
        any transport invoke.
        """
        aid = "cb_" + uuid.uuid4().hex[:10]
        out = {"ok": False, "f": None, "items": [], "skipped": [], "reasons": [],
               "n": None, "t": None, "info": None, "s": None, "reason": None,
               "id": aid, "raw": None}
        pt = _valid_timeout(poll_timeout)
        if pt is None:
            out["reason"] = "bad_poll_timeout"
            out["reasons"].append("poll_timeout:invalid")
            out["id"] = None
            return out
        deadline = time.monotonic() + pt
        while True:
            v, err = self._invoke({"op": "cbinit", "id": aid}, pt)
            # "unknown" means the template refused before sending anything (context not
            # captured yet); re-reading the same id cannot duplicate a request.
            if err or not isinstance(v, dict) or v.get("s") != "unknown":
                break
            if v.get("r") not in ("no_mc", "no_active", "not_world", "no_game") or time.monotonic() >= deadline:
                break
            time.sleep(0.15)
        if err:
            out["reason"] = err
            return out
        if not isinstance(v, dict):
            out["reason"] = "bad_result"
            return out
        out["raw"] = v
        self._apply_reply(v, out, "initCB_failed")
        return out

    @staticmethod
    def _apply_reply(v, out, default_reason):
        s = v.get("s")
        out["s"] = s if isinstance(s, str) else None
        if s == "resolved":
            f = v.get("f") is True
            out["f"] = f
            out["ok"] = f
            out["n"] = _num_or_none(v.get("n"))
            out["t"] = _num_or_none(v.get("t"))
            info = v.get("info")
            out["info"] = info if isinstance(info, str) else None
            items, skipped, reasons = _norm_items(v.get("items"))
            remote = v.get("skipped")
            if isinstance(remote, list):
                for ent in remote:
                    if not isinstance(ent, dict):
                        continue
                    ent = dict(ent)
                    ent["reason"] = "js_" + str(ent.get("r") or "skip")[:20]
                    ent.pop("r", None)
                    skipped.append(ent)
                    reasons.append("js:%s:%s" % (str(ent.get("k", ""))[:32], ent["reason"]))
            out["items"] = items
            out["skipped"] = skipped
            out["reasons"] = reasons
            if not f:
                out["reason"] = "f_false"
            return out
        if s == "pending":
            out["reason"] = "pending_timeout"
        else:
            out["reason"] = _reason(v, default_reason)
        return out

    def flag_count(self, k=DEFAULT_FLAG_COLOR, poll_timeout=10.0):
        """Read-only bag count of the colored call-board flag: itemNum(29, ITEM_CALLBOARD[k]).

        Uses op=cbflagcount, which never calls g.ask and never touches the refresh
        cache. Lets callers decide whether a refresh is possible BEFORE claiming an
        action id / writing the attempts ledger. Returns {ok, known, count, itemId,
        k, s, reason, raw}; ok is True only for a real non-negative numeric count.
        """
        expected_item = CALLBOARD_FLAGS.get(k) if _is_int(k) else None
        out = {"ok": False, "known": False, "count": None, "itemId": expected_item,
               "k": k, "s": None, "reason": None, "raw": None}
        if expected_item is None:
            out["reason"] = "bad_k"
            return out
        pt = _valid_timeout(poll_timeout)
        if pt is None:
            out["reason"] = "bad_poll_timeout"
            return out
        deadline = time.monotonic() + pt
        while True:
            v, err = self._invoke({"op": "cbflagcount", "k": k}, pt)
            if err or not isinstance(v, dict) or v.get("s") != "unknown":
                break
            if v.get("r") not in ("no_mc", "no_active", "not_world", "no_game") or time.monotonic() >= deadline:
                break
            time.sleep(0.15)
        if err:
            out["reason"] = err
            return out
        if not isinstance(v, dict):
            out["reason"] = "bad_result"
            return out
        out["raw"] = v
        s = v.get("s")
        out["s"] = s if isinstance(s, str) else None
        if s == "refused":
            r = v.get("r")
            out["reason"] = r if isinstance(r, str) and r else "refused"
            return out
        if s != "ok":
            out["reason"] = _reason(v, "flag_count_failed")
            return out
        if _is_int(v.get("itemId")) and v.get("itemId") > 0:
            out["itemId"] = v.get("itemId")
        cnt = _num_or_none(v.get("flagCount"))
        if v.get("known") is True and cnt is not None and cnt >= 0:
            out.update({"ok": True, "known": True, "count": cnt})
        else:
            r = v.get("r")
            out["reason"] = r if isinstance(r, str) and r else "flag_count_unknown"
        return out

    def refresh(self, k=DEFAULT_FLAG_COLOR, action_id=None, poll_timeout=10.0, flag_template_id=None):
        """Official `game.ask('initCBByItem',[k])`: refresh the call board with a colored flag.

        k is the color index 0..5 of ITEM_CALLBOARD (3 = blue 东玄令旗, template 1332).
        This CONSUMES one flag of that color on the server; callers own the action id,
        the attempts ledger entry (claim before send) and the usage log. No retry is
        ever performed here: the template caches by action_id, so re-invoking with the
        same id only re-reads the pending promise's result and never sends twice.

        Returns dict with: ok (only when s==resolved and f is True), f, s, items
        (normalized new candidates), skipped, reasons, n, t, info, reason, id, k,
        itemId (expected flag template id), flagBefore, flagAfter, consumed, raw.
        """
        expected_item = CALLBOARD_FLAGS.get(k) if _is_int(k) else None
        out = {"ok": False, "f": None, "items": [], "skipped": [], "reasons": [],
               "n": None, "t": None, "info": None, "s": None, "reason": None,
               "id": action_id if isinstance(action_id, str) else None, "raw": None,
               "k": k, "itemId": expected_item if expected_item is not None else flag_template_id,
               "flagBefore": None, "flagAfter": None, "consumed": None}
        if expected_item is None:
            out["reason"] = "bad_k"
            out["reasons"].append("k:invalid")
            out["id"] = None
            return out
        if action_id is None:
            action_id = "r_" + uuid.uuid4().hex[:10]
            out["id"] = action_id
        if not isinstance(action_id, str) or FLAG_ACTION_RE.fullmatch(action_id) is None:
            out["reason"] = "bad_action_id"
            out["id"] = action_id[:80] if isinstance(action_id, str) else None
            return out
        pt = _valid_timeout(poll_timeout)
        if pt is None:
            out["reason"] = "bad_poll_timeout"
            out["reasons"].append("poll_timeout:invalid")
            out["id"] = None
            return out
        deadline = time.monotonic() + pt
        while True:
            v, err = self._invoke({"op": "cbflag", "k": k, "id": action_id}, pt)
            if err or not isinstance(v, dict) or v.get("s") != "unknown":
                break
            if v.get("r") not in ("no_mc", "no_active", "not_world", "no_game") or time.monotonic() >= deadline:
                break
            time.sleep(0.15)
        if err:
            out["reason"] = err
            return out
        if not isinstance(v, dict):
            out["reason"] = "bad_result"
            return out
        out["raw"] = v
        for key in ("flagBefore", "flagAfter", "consumed"):
            out[key] = _num_or_none(v.get(key))
        if _is_int(v.get("itemId")) and v.get("itemId") > 0:
            out["itemId"] = v.get("itemId")
        s = v.get("s")
        if s == "refused":
            out["s"] = "refused"
            r = v.get("r")
            out["reason"] = r if isinstance(r, str) and r else "refused"
            fc = _num_or_none(v.get("flagCount"))
            if fc is not None:
                out["flagBefore"] = fc
                out["flagAfter"] = fc
            return out
        self._apply_reply(v, out, "initCBByItem_failed")
        return out

    def take(self, key, qid, action_id, poll_timeout=10.0):
        """One official `takeCBQuest [String(key)]` attempt. No persistence, no retry.

        Strict validation before any transport invoke: key is a str of digits only
        (numeric value <= 2**53-1), qid a positive int <= 2**53-1, action_id a str
        fully matching t_[A-Za-z0-9_-]{1,60}. Rejections return ok False with a
        bad_* reason and never call invoke.
        """
        out = {"ok": False, "f": False, "i": None, "info": None, "s": None,
               "reason": None, "id": action_id[:80] if isinstance(action_id, str) else None}
        if not _key_ok(key):
            out["reason"] = "bad_key"
            return out
        if not _is_int(qid) or qid <= 0 or qid > MAX_ID:
            out["reason"] = "bad_qid"
            return out
        if not isinstance(action_id, str) or ACTION_RE.fullmatch(action_id) is None:
            out["reason"] = "bad_action_id"
            return out
        pt = _valid_timeout(poll_timeout)
        if pt is None:
            out["reason"] = "bad_poll_timeout"
            return out
        v, err = self._invoke({"op": "cbtake", "key": key, "qid": qid, "id": action_id}, pt)
        if err:
            out["reason"] = err
            return out
        if not isinstance(v, dict):
            out["reason"] = "bad_result"
            return out
        s = v.get("s")
        out["s"] = s if isinstance(s, str) else None
        if s == "resolved":
            f = v.get("f") is True
            i = v.get("i")
            if isinstance(i, (dict, list)):
                i = None
            info = v.get("info")
            info = info if isinstance(info, (str, int, float)) and not isinstance(info, bool) else None
            out["f"] = f
            out["i"] = i
            out["info"] = info
            out["ok"] = f is True
            if not f:
                out["reason"] = str(info) if info not in (None, "") else "f_false"
            return out
        if s == "pending":
            out["reason"] = "pending_timeout"
        else:
            out["reason"] = _reason(v, "takeCBQuest_failed")
        return out
