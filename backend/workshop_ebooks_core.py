"""Workshop eBook codes from the eReader's API — the rules, no I/O (Dec 2026).

Contract: "eBook Access Codes API" (ebooks.oakbridge.in, 29 Dec 2026).

ONE CODE PER ATTENDEE PER BOOK. A booking can hold ten people, each owed the
free eBook plus any they bought, so the reference we send is
BOOKING-SEAT-BOOK ("WS-…-2-e1"), never the booking number alone: the eReader
returns the SAME code for the same reference, and a group of four would share
one code. For the same reason a reference is never regenerated on a retry, and
only a corrected email address moves it on ("…-r2"): the old one belongs to a
cancelled code for good.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Optional

FREE = "free"
CODE_RE = re.compile(r"[A-Za-z0-9\-]{6,40}")
EVENT_RE = re.compile(r"[a-z0-9][a-z0-9\-]{2,79}")
REDEEM = "https://ebooks.oakbridge.in/redeem"
# Minutes before retry 1, 2, 3 … (then every 6 hours). ~3 days in all: an eReader
# outage must not turn into a list of failures somebody has to click through.
WAITS = (1, 5, 15, 60, 180)
MAX_TRIES = 16
ALERT_AT = 4       # ~20 minutes of trying: tell the team, keep trying
MAX_MAILS = 5


def order_ref(number: str, seat: int, key: str, rev: int = 1) -> str:
    return f"{number}-{seat + 1}-{key}" + (f"-r{rev}" if rev > 1 else "")


def titles(ws: dict) -> dict:
    """{key: title} of every eBook this workshop can owe somebody."""
    out = {}
    free = (ws.get("free_ebook") or {}).get("title")
    if free:
        out[FREE] = free
    for e in (ws.get("addons") or {}).get("ebooks") or []:
        out[e["key"]] = e["title"]
    return out


def owed(ws: dict, a: dict) -> list:
    """The eBooks this attendee must receive: the free one + what they bought."""
    return ([FREE] if (ws.get("free_ebook") or {}).get("title") else []) + list(a.get("ebooks") or [])


def clean_keys(raw: dict, ws: dict) -> tuple:
    """(the event key per eBook, None) or (None, why not). Blank = codes for that
    eBook still come from the pasted list / the shared code."""
    out, names = {}, titles(ws)
    for k, v in (raw or {}).items():
        v = str(v or "").strip().lower()
        if k not in names or not v:
            continue
        if not EVENT_RE.fullmatch(v):
            return None, f"“{v[:60]}” isn't an event key — letters, numbers and dashes only."
        if v in out.values():
            return None, f"“{v}” is used for two eBooks. Each needs its own."
        out[k] = v
    return out, None


def verdict(http: Optional[int]) -> str:
    """ok | retry | stop — the contract's rule: 2xx done; 429, 5xx, no answer =
    try again; anything else needs a person."""
    if http is None or http == 429 or http >= 500:
        return "retry"
    return "ok" if 200 <= http < 300 else "stop"


def read_issue(data: dict, email: str) -> tuple:
    """Check what the eReader sent before a customer sees it: (fields, None) or (None, why)."""
    d = data if isinstance(data, dict) else {}
    code = str(d.get("code") or "").strip()
    if not CODE_RE.fullmatch(code):
        return None, "The eReader answered without a usable code."
    if str(d.get("email") or "").strip().lower() != email.strip().lower():
        # The code only works for the address it was made for.
        return None, "The eReader made the code for a different email address."
    url = str(d.get("redeem_url") or "")
    return {"code": code, "url": url if url.startswith(REDEEM + "?") and '"' not in url and " " not in url else f"{REDEEM}?code={code}",
            "expires_at": str(d.get("expires_at") or "")[:10], "book_title": str(d.get("book_title") or "")[:200]}, None


def next_try(tries: int, now: datetime) -> Optional[str]:
    """When to try again after `tries` failures; None = stop and leave it to a person."""
    if tries >= MAX_TRIES:
        return None
    return (now + timedelta(minutes=WAITS[tries - 1] if tries <= len(WAITS) else 360)).isoformat()


def state(ws: dict, a: dict, key: str) -> str:
    """issued | redeemed | pending | failed | not_set_up — one attendee, one eBook."""
    info = (a.get("code_info") or {}).get(key) or {}
    if (a.get("codes") or {}).get(key):
        if info.get("remote") in ("cancelled", "expired") and not info.get("redeemed_at"):
            return "failed"
        return "redeemed" if info.get("redeemed_at") else "issued"
    if info.get("status") == "failed":
        return "failed"
    if not (ws.get("ereader_keys") or {}).get(key):
        return "not_set_up"
    return "pending"


def booking_next(ws: dict, b: dict, now: datetime) -> Optional[str]:
    """When the sweep should look at this booking again; None = nothing to do."""
    due, keys = [], ws.get("ereader_keys") or {}
    for a in b.get("attendees") or []:
        info, codes = a.get("code_info") or {}, a.get("codes") or {}
        if b.get("status") == "cancelled":
            due += [i.get("next_at") or now.isoformat() for i in info.values() if i.get("cancel") and i.get("status") != "failed"]
            continue
        for k in owed(ws, a):
            i = info.get(k) or {}
            if not keys.get(k):
                continue
            if not codes.get(k):
                if i.get("status") != "failed":
                    due.append(i.get("next_at") or now.isoformat())
            elif i.get("ref") and not i.get("emailed_at") and int(i.get("mail_tries") or 0) < MAX_MAILS:
                due.append((now + timedelta(minutes=30 if i.get("mail_tries") else 1)).isoformat())
    return min(due) if due else None
