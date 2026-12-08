"""Asterisk conversations: recorded, masked, kept one year, reviewable (Dec 2026).

    Public
      POST /api/chat/feedback                {session_id, turn, vote: up|down}
    Admin → Inbox → Asterisk chats (section "asterisk-chats": super admins and
    people a super admin grants it to — NOT in the manager preset)
      GET    /api/admin/asterisk-chats?q=&flag=&page=
      GET    /api/admin/asterisk-chats/stats
      GET    /api/admin/asterisk-chats/{id}
      DELETE /api/admin/asterisk-chats/{id}   super admin (erasure on request)

WHY RECORD AT ALL: to see what customers ask, where Asterisk fails (refuses,
sends people to email, gets a thumbs-down), and train it better.

PRIVACY (DPDP Act 2023 + DPDP Rules 2025):
  * Notice: the chat says "Chats are saved to improve Asterisk" with a link to
    the privacy policy, which has a matching paragraph (legal_defaults.py).
  * Minimum data: email addresses, phone numbers, card-like digit runs and
    PIN codes are masked BEFORE anything is stored (mask()). Order numbers
    are kept — they're what support needs and aren't personal on their own.
  * Linked to the customer's account (user_id only — name/email are looked up
    when an authorised admin opens the chat, so nothing is copied), because
    that's the useful version for support; access is limited to the
    "asterisk-chats" section.
  * Retention: ONE YEAR from the last message, then erased automatically (a
    TTL index, plus a purge on read in case the index isn't there). Rule 8(3)
    of the DPDP Rules 2025 asks every Data Fiduciary to keep personal data,
    traffic data and logs for at least a year; the Act (s. 8(7)) asks for
    erasure once the purpose is served — a year satisfies both.
  * Erasure on request: a super admin can delete a conversation outright.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from audit import audit_log
from extensions import db, require_admin

log = logging.getLogger(__name__)
public_router = APIRouter(prefix="/api/chat", tags=["asterisk"])
admin_router = APIRouter(prefix="/api/admin/asterisk-chats", tags=["asterisk-admin"], dependencies=[Depends(require_admin)])

KEEP_DAYS = 365
MAX_TURNS = 200            # one session can't grow without bound
SESSION_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")

# ------------------------------------------------------------------ masking ---
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
# 10+ digits, allowing spaces / dashes / a leading +: phones, card numbers, account numbers.
_LONG_DIGITS = re.compile(r"(?<![A-Za-z0-9-])\+?\d(?:[\s-]?\d){9,}(?![A-Za-z0-9])")
_DASH = "\\-\u2010\u2011\u2012\u2013\u2014\u2212"   # the model sometimes writes non-breaking hyphens
_PIN = re.compile(r"(?<![\d" + _DASH + r"])\d{6}(?![\d" + _DASH + r"])")
_ORDER = re.compile(r"\b(?:OAK|OB)[\s" + _DASH + r"]?\d{6}[\s" + _DASH + r"]?[A-Z0-9]{4,8}\b", re.I)
_OUR_EMAIL = re.compile(r"@oakbridge\.in$", re.I)


def mask(text: str) -> str:
    """Contact details and card-like numbers out, order numbers in."""
    t = str(text or "")
    keep = {}

    def hold(m):  # protect order numbers from the digit rules
        k = f"\x00{len(keep)}\x00"
        keep[k] = m.group(0)
        return k
    t = _ORDER.sub(hold, t)
    # Our own addresses (info@oakbridge.in …) aren't anyone's personal data.
    t = _EMAIL.sub(lambda m: m.group(0) if _OUR_EMAIL.search(m.group(0)) else "[email]", t)
    t = _LONG_DIGITS.sub("[number]", t)
    t = _PIN.sub("[pincode]", t)
    for k, v in keep.items():
        t = t.replace(k, v)
    return t


# ------------------------------------------------------------------- flags ---
REFUSAL_START = "I'm the Oakbridge website assistant"


def flags_for(reply: str, error: bool = False) -> list:
    """What made this answer worth a second look."""
    out = []
    r = (reply or "").lower()
    if error:
        out.append("error")
    if (reply or "").startswith(REFUSAL_START):
        out.append("refused")
    if "info@oakbridge.in" in r or "email us" in r or "write to us" in r:
        out.append("sent_to_email")
    return out


# --------------------------------------------------------- order deep link ---
def _secret() -> bytes:
    return (os.environ.get("JWT_SECRET") or "dev-only-not-secret").encode()


def order_token(order_id: str) -> str:
    """Proves an order link came from OUR email (so Asterisk can show that
    order to someone who isn't signed in). Not guessable; one per order."""
    return hmac.new(_secret(), f"asterisk:{order_id}".encode(), hashlib.sha256).hexdigest()[:24]


def token_ok(order_id: str, token: str) -> bool:
    return bool(token) and hmac.compare_digest(order_token(order_id), str(token))


# ------------------------------------------------------------------ record ---
def _now() -> datetime:
    return datetime.now(timezone.utc)


async def record(session_id: Optional[str], user: Optional[dict], question: str, reply: str, *,
                 error: bool = False, source: str = "", order_number: Optional[str] = None) -> Optional[int]:
    """Append one exchange; returns its turn index (for 👍/👎). Never raises —
    a logging problem must never cost a customer their answer."""
    try:
        if not session_id or not SESSION_RE.match(session_id):
            return None
        now = _now()
        turn = {"at": now.isoformat(), "q": mask(question)[:1000], "a": mask(reply)[:4000], "flags": flags_for(reply, error)}
        doc = await db.asterisk_chats.find_one({"id": session_id}, {"_id": 0, "n": 1})
        n = int((doc or {}).get("n") or 0)
        if n >= MAX_TURNS:
            return None
        upd = {"$push": {"turns": turn}, "$inc": {"n": 1},
               "$set": {"last_at": now.isoformat(), "expires_at": now + timedelta(days=KEEP_DAYS)},
               "$setOnInsert": {"started_at": now.isoformat(), "source": (source or "")[:40]}}
        if user and user.get("id"):
            upd["$set"]["user_id"] = user["id"]
        if order_number:
            on = re.sub(r"[^A-Z0-9]", "", str(order_number).upper())
            pretty = f"{on[:3]}-{on[3:9]}-{on[9:]}" if len(on) == 15 and on.startswith("OAK") else str(order_number)
            upd["$addToSet"] = {"orders": pretty[:40]}
        if turn["flags"]:
            upd["$addToSet"] = {**upd.get("$addToSet", {}), "flags": {"$each": turn["flags"]}}
        await db.asterisk_chats.update_one({"id": session_id}, upd, upsert=True)
        return n
    except Exception:  # noqa: BLE001
        log.exception("asterisk: could not record a chat turn")
        return None


async def ensure_indexes() -> None:
    try:
        await db.asterisk_chats.create_index("id", unique=True)
        await db.asterisk_chats.create_index("expires_at", expireAfterSeconds=0)   # the one-year erasure
        await db.asterisk_chats.create_index([("last_at", -1)])
    except Exception:  # noqa: BLE001
        log.exception("asterisk: index creation failed")


async def purge_expired() -> int:
    """Belt and braces for the TTL index."""
    r = await db.asterisk_chats.delete_many({"expires_at": {"$lt": _now()}})
    return r.deleted_count


# ---------------------------------------------------------------- feedback ---
class FeedbackBody(BaseModel):
    session_id: str
    turn: int
    vote: str


@public_router.post("/feedback")
async def feedback(body: FeedbackBody):
    if body.vote not in ("up", "down") or not SESSION_RE.match(body.session_id or "") or not 0 <= body.turn < MAX_TURNS:
        raise HTTPException(status_code=400, detail="Bad feedback")
    upd = {"$set": {f"turns.{body.turn}.vote": body.vote}}
    if body.vote == "down":
        upd["$addToSet"] = {"flags": "thumbs_down"}
    res = await db.asterisk_chats.update_one({"id": body.session_id, "n": {"$gt": body.turn}}, upd)
    if not res.matched_count:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {"ok": True}


# ------------------------------------------------------------------- admin ---
async def _who(user_ids: list) -> dict:
    ids = [u for u in set(user_ids) if u]
    if not ids:
        return {}
    return {u["id"]: {"name": u.get("name", ""), "email": u.get("email", "")}
            async for u in db.users.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "name": 1, "email": 1})}


@admin_router.get("")
async def adm_list(q: str = "", flag: str = "", page: int = 1, per: int = 30):
    await purge_expired()
    flt: dict = {}
    if flag in ("refused", "sent_to_email", "thumbs_down", "error"):
        flt["flags"] = flag
    elif flag == "orders":
        flt["orders.0"] = {"$exists": True}
    if q.strip():
        rx = {"$regex": re.escape(q.strip()[:80]), "$options": "i"}
        flt["$or"] = [{"turns.q": rx}, {"turns.a": rx}, {"orders": rx}]
    per = min(max(per, 10), 100)
    total = await db.asterisk_chats.count_documents(flt)
    rows = await db.asterisk_chats.find(flt, {"_id": 0}).sort("last_at", -1).skip((max(page, 1) - 1) * per).limit(per).to_list(per)
    who = await _who([r.get("user_id") for r in rows])
    out = []
    for r in rows:
        turns = r.get("turns") or []
        out.append({"id": r["id"], "started_at": r.get("started_at"), "last_at": r.get("last_at"), "n": r.get("n", 0),
                    "first_q": (turns[0]["q"] if turns else "")[:160], "flags": r.get("flags") or [], "orders": r.get("orders") or [],
                    "customer": who.get(r.get("user_id")), "source": r.get("source", "")})
    return {"rows": out, "total": total, "page": max(page, 1), "per": per}


def _top_questions(firsts: list, n: int = 15) -> list:
    """The questions people open with, grouped loosely (case, punctuation)."""
    counts: dict = {}
    sample: dict = {}
    for q in firsts:
        k = re.sub(r"[^a-z0-9 ]+", "", (q or "").lower()).strip()
        k = re.sub(r"\s+", " ", k)[:80]
        if not k:
            continue
        counts[k] = counts.get(k, 0) + 1
        sample.setdefault(k, q)
    return [{"question": sample[k], "count": c} for k, c in sorted(counts.items(), key=lambda x: -x[1])[:n]]


@admin_router.get("/stats")
async def adm_stats(days: int = 30):
    days = min(max(days, 1), 365)
    since = (_now() - timedelta(days=days)).isoformat()
    convs = await db.asterisk_chats.find({"last_at": {"$gte": since}}, {"_id": 0, "turns": 1, "flags": 1, "user_id": 1, "orders": 1}).to_list(20000)
    turns = [t for c in convs for t in (c.get("turns") or []) if (t.get("at") or "") >= since]
    flagged = lambda f: sum(1 for t in turns if f in (t.get("flags") or []))
    up = sum(1 for t in turns if t.get("vote") == "up")
    down = sum(1 for t in turns if t.get("vote") == "down")
    n = len(turns)
    helped = n - sum(1 for t in turns if set(t.get("flags") or []) & {"refused", "sent_to_email", "error"})
    return {"days": days, "conversations": len(convs), "messages": n,
            "signed_in": sum(1 for c in convs if c.get("user_id")), "about_orders": sum(1 for c in convs if c.get("orders")),
            "answered_in_chat_pct": round(100 * helped / n) if n else None,
            "refused": flagged("refused"), "sent_to_email": flagged("sent_to_email"), "errors": flagged("error"),
            "thumbs_up": up, "thumbs_down": down,
            "top_questions": _top_questions([(c.get("turns") or [{}])[0].get("q", "") for c in convs])}


@admin_router.get("/{chat_id}")
async def adm_get(chat_id: str, user: dict = Depends(require_admin)):
    c = await db.asterisk_chats.find_one({"id": chat_id}, {"_id": 0})
    if not c:
        raise HTTPException(status_code=404, detail="Conversation not found")
    c["customer"] = (await _who([c.get("user_id")])).get(c.get("user_id"))
    c.pop("expires_at", None)
    # Reading a linked conversation is access to a customer's personal data: logged.
    await audit_log(db, "ASTERISK_CHAT_VIEWED", email=user.get("email", ""), role=user.get("role", ""),
                    meta={"chat": chat_id, "linked": bool(c.get("user_id"))})
    return c


@admin_router.delete("/{chat_id}")
async def adm_delete(chat_id: str, user: dict = Depends(require_admin)):
    # require_admin refuses DELETE below super admin.
    res = await db.asterisk_chats.delete_one({"id": chat_id})
    if not res.deleted_count:
        raise HTTPException(status_code=404, detail="Conversation not found")
    await audit_log(db, "ASTERISK_CHAT_ERASED", email=user.get("email", ""), role=user.get("role", ""), meta={"chat": chat_id})
    return {"ok": True}
