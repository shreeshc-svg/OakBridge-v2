"""Customer feedback requests — the rules, no I/O (Dec 2026).

Admin → Users: "Ask for feedback" on a customer's row, for the ticked ones, or
for all customers. Each gets an email with a personal link to a one-screen
form (1–5 stars + an optional comment, no sign-in). Answers show in Admin →
Users → Customer feedback.

Rules kept here so they're tested without a server:
* The link carries an HMAC of the request id (JWT_SECRET), so nobody can
  answer — or read the first name on — someone else's request by guessing ids.
* Email link scanners open links on their own; opening the page never records
  anything. Only pressing Send does (a POST from the page).
* Asked at most once every COOLDOWN_DAYS. A bulk send skips anyone asked
  recently; the single-row button can ask again after a confirmation.
* An answer can be changed for EDIT_DAYS after it was first given, then the
  link only says thanks.
"""
from __future__ import annotations

import hashlib
import hmac
from datetime import datetime, timedelta
from typing import Optional

COOLDOWN_DAYS = 90
EDIT_DAYS = 30
COMMENT_MAX = 2000


def token(secret: str, rid: str) -> str:
    return hmac.new(secret.encode(), f"fb:{rid}".encode(), hashlib.sha256).hexdigest()[:32]


def token_ok(secret: str, rid: str, t: str) -> bool:
    return bool(t) and bool(rid) and hmac.compare_digest(token(secret, rid), str(t))


def clean_rating(v) -> Optional[int]:
    try:
        n = int(v)
    except (TypeError, ValueError):
        return None
    return n if 1 <= n <= 5 else None


def clean_comment(v) -> str:
    return str(v or "").replace("\r", "").strip()[:COMMENT_MAX]


def asked_recently(last_asked: Optional[str], now: datetime) -> bool:
    if not last_asked:
        return False
    try:
        at = datetime.fromisoformat(str(last_asked).replace("Z", "+00:00"))
    except ValueError:
        return False
    return now - at < timedelta(days=COOLDOWN_DAYS)


def can_edit(answered_at: Optional[str], now: datetime) -> bool:
    if not answered_at:
        return True
    try:
        at = datetime.fromisoformat(str(answered_at).replace("Z", "+00:00"))
    except ValueError:
        return False
    return now - at < timedelta(days=EDIT_DAYS)


def first_name(name: str, email: str = "") -> str:
    n = (name or "").strip().split(" ")[0] if (name or "").strip() else ""
    return n[:40] or "there"


def stats(rows: list) -> dict:
    rated = [r["rating"] for r in rows if isinstance(r.get("rating"), int)]
    dist = {str(i): sum(1 for x in rated if x == i) for i in range(1, 6)}
    return {"asked": len(rows), "answered": len(rated),
            "average": round(sum(rated) / len(rated), 2) if rated else None,
            "response_rate": round(100 * len(rated) / len(rows)) if rows else None, "distribution": dist}


# ------------------------------------------------ on the website (Dec 2026) ---
# Only 4–5 star answers, only from customers who ticked "you may show my
# comment and first name on the website", and only after an admin switched it
# on (the comment is a customer's free text: it can hold a phone number, a
# name, or something that shouldn't be on the homepage). Any later change by
# the customer takes it off again until it is re-approved.
PUBLISH_MIN_RATING = 4
QUOTE_MAX = 300


# "May we share your words on our website?" (Dec 2026). Asked as a clear
# choice — a tick box under the comment was easy to miss — and only for 4–5★
# with a comment, the only answers ever shown.
SHARE_CHOICES = ("named", "anonymous", "private")
ANON_NAME = "Verified reader"


def share_choice(r: dict) -> Optional[str]:
    """named | anonymous | private | None (never asked). Answers from before the
    choice existed carry only publish_ok=True, which meant "named"."""
    c = r.get("publish_choice")
    if c in SHARE_CHOICES:
        return c
    return "named" if r.get("publish_ok") else None


def needs_share_choice(rating, comment: str) -> bool:
    return isinstance(rating, int) and rating >= PUBLISH_MIN_RATING and bool((comment or "").strip())


def display_name(name: str, choice: str = "named") -> str:
    """'Asha Rao' -> 'Asha R.'; anonymous -> 'Verified reader'. Never the full
    surname or the email."""
    if choice == "anonymous":
        return ANON_NAME
    parts = [p for p in (name or "").strip().split() if p]
    if not parts:
        return "An Oakbridge reader"
    first = parts[0][:30].capitalize() if parts[0].isupper() else parts[0][:30]
    return f"{first} {parts[-1][0].upper()}." if len(parts) > 1 else first


def can_publish(r: dict) -> Optional[str]:
    """None if this answer may go on the website, else why not."""
    if not isinstance(r.get("rating"), int) or r["rating"] < PUBLISH_MIN_RATING:
        return "Only 4 and 5 star feedback can be shown."
    if not (r.get("comment") or "").strip():
        return "There's no comment to show."
    c = share_choice(r)
    if c is None:
        return "The customer hasn't said whether we may share it — use “Ask permission to quote”."
    if c == "private":
        return "The customer asked us to keep it private."
    return None


def can_ask_permission(r: dict) -> Optional[str]:
    """None if we may email this customer once to ask about sharing."""
    if not needs_share_choice(r.get("rating"), r.get("comment") or ""):
        return "Only 4–5★ feedback with a comment can be shared."
    if share_choice(r) is not None:
        return "The customer has already chosen."
    if r.get("permission_asked_at"):
        return "Already asked once — we don't remind."
    return None


def clean_quote(v, fallback: str) -> str:
    q = " ".join(str(v if v is not None else fallback or "").split())
    return q[:QUOTE_MAX]


def wall_item(r: dict) -> dict:
    at = str(r.get("answered_at") or "")[:7]   # YYYY-MM
    return {"quote": r.get("quote") or "", "name": r.get("display_name") or "An Oakbridge reader",
            "rating": r.get("rating"), "month": at}

