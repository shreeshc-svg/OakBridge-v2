"""Academy insights (Dec 2026) — rules, no I/O. Routes: academy_insights.py.

What is recorded, and why it is allowed (DPDP):
* Everyone: anonymous daily tallies only — page visits, button clicks, how far
  people get in registration. No identifier, no IP stored (the beacon filter in
  growth._beacon compares the office IP and drops bots, never stores them).
* Signed-in customers: their own Academy activity, linked to their account, so
  the team can see who is interested. Disclosed in the Privacy Policy.
* Using a lead for MARKETING (adding to a Marketing list, the "complete your
  booking" reminder) needs that person's marketing consent — enforced here in
  code (can_market), not left to whoever presses the button.
"""
from __future__ import annotations

import re
from typing import Optional

KINDS = ("visit", "click", "step")
# Company addresses are never leads or counted (employees testing the page) — Dec 2026.
INTERNAL_DOMAINS = ("oakbridge.in",)


def is_internal(email) -> bool:
    e = str(email or "").strip().lower()
    return any(e.endswith("@" + d) or e.endswith("." + d) for d in INTERNAL_DOMAINS)
# How far into registration someone got, in order. "paid" comes from bookings, not the browser.
STEPS = ("page", "register", "books", "review", "pay")
STEP_RANK = {s: i for i, s in enumerate(STEPS)}
KEY_MAX = 60
CLICK_KEYS_PER_DAY = 200   # different click labels kept per day; the page has a few dozen


def clean_key(kind: str, key) -> Optional[str]:
    """A tally key the browser sent, made safe: steps from a fixed list; click
    labels trimmed, single-line, capped; anything empty or odd -> None."""
    if kind not in KINDS:
        return None
    k = " ".join(str(key or "").split())[:KEY_MAX]
    if not k:
        return None
    if kind in ("visit", "step"):
        return k if k in STEPS else None
    # click labels: printable text only (no markup / control characters)
    k = re.sub(r"[<>\x00-\x1f]", "", k).strip()
    return k or None


def furthest(cur: Optional[str], new: str) -> str:
    """Keep the furthest registration step reached."""
    if cur not in STEP_RANK:
        return new
    return new if STEP_RANK.get(new, -1) > STEP_RANK[cur] else cur


# Shown beside the tick box on the form (RegisterModal.jsx) and kept with the answer.
REMIND_TEXT = "Remind me by email or WhatsApp if I don't finish booking."


def clean_start(d: dict) -> Optional[dict]:
    """Step 1 of the registration, as typed -> what we keep, or None if it isn't
    a person's name, email and number. Same rules as a booking's attendee."""
    import workshops_core as w
    name = " ".join(re.sub(r"[<>\x00-\x1f]|https?:|www\.", " ", str(d.get("name") or "")).split())[:w.NAME_MAX]
    email = str(d.get("email") or "").strip().lower()[:w.EMAIL_MAX]
    wa = w.whatsapp(d.get("whatsapp"))
    step = d.get("step") if d.get("step") in ("register", "books", "review") else "register"
    try:
        seats = max(1, min(int(d.get("seats") or 1), 20))
    except (TypeError, ValueError):
        seats = 1
    if len(name) < 2 or not w.EMAIL_RE.match(email) or not wa:
        return None
    return {"name": name, "email": email, "whatsapp": wa, "seats": seats, "step": step, "remind": d.get("remind") is True}


def can_remind(start: dict, contact: Optional[dict]) -> bool:
    """One reminder is allowed with their own tick on the form, or marketing
    consent — never to somebody who unsubscribed, complained or can't be reached."""
    c = contact or {}
    if c.get("suppressed") or c.get("email_status") in ("invalid", "suppressed") or (c.get("email_consent") or {}).get("status") in ("unsubscribed", "complained"):
        return False
    return start.get("remind") is True or can_market(contact)


def long_date(s) -> str:
    from datetime import date
    try:
        d = date.fromisoformat(str(s)[:10])
    except ValueError:
        return ""
    return f"{d.day} {d.strftime('%B %Y')}"


def can_market(contact: Optional[dict]) -> bool:
    """Marketing email allowed: a contact who subscribed (marketing consent),
    not unsubscribed / complained / lapsed, not suppressed or invalid. Same
    rule as growth._mailable(need_consent=True)."""
    if not contact or contact.get("suppressed") or contact.get("email_status") in ("invalid", "suppressed"):
        return False
    return (contact.get("email_consent") or {}).get("status") == "subscribed"


def consent_label(contact: Optional[dict]) -> str:
    if not contact:
        return "no consent"
    st = (contact.get("email_consent") or {}).get("status") or ""
    if can_market(contact):
        return "subscribed"
    return {"unsubscribed": "unsubscribed", "complained": "unsubscribed", "lapsed": "lapsed", "pending": "pending confirmation"}.get(st, "no consent")


def funnel(step_counts: dict, paid: int) -> list:
    """[(label, n)] in order, ending with paid bookings."""
    names = {"page": "Visited the Academy page", "register": "Opened registration", "books": "Reached Books",
             "review": "Reached Review & pay", "pay": "Pressed Pay"}
    return [(names[s], int(step_counts.get(s, 0))) for s in STEPS] + [("Paid", int(paid))]


def funnel_notes(rows: list) -> list:
    """The funnel for the screen: [{label, n, note}]. A step can honestly be
    larger than the one above it; shown bare, that looks like a counting error,
    so such a step says why."""
    out = []
    for i, (label, n) in enumerate(rows):
        note = ""
        if i and n > rows[i - 1][1]:
            note = {"Opened registration": "More than the step above: many links open registration directly, without the Academy page.",
                    "Paid": "More than the step above: this comes from the bookings, so it includes people whose browser blocks counting.",
                    }.get(label, "More than the step above: some people began registering before this period.")
        out.append({"label": label, "n": n, "note": note})
    return out
