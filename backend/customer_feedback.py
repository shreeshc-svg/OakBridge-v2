"""Customer feedback requests (Dec 2026). Rules and why: customer_feedback_core.py.

Admin (section "users", the Users screen):
    POST /api/admin/users/feedback/ask       {user_ids: [...], force?}  one or ticked customers
                                             {all: true}                every customer — super admins only
    GET  /api/admin/users/feedback/answers   answers + score; asked/answered per customer for the rows
Public (the link in the email; HMAC token, no sign-in):
    GET  /api/feedback/{rid}?t=              first name + any earlier answer (records nothing)
    POST /api/feedback/{rid}                 {t, rating 1–5, comment}

The email goes through the marketing sender like the review-request
automation (growth._send_auto): tracked in Campaigns as "Automation: customer
feedback", one-click unsubscribe, and never to anyone who unsubscribed,
complained or bounced. Customers only — staff accounts are skipped. One person
gets at most one request every 90 days (the row button can override after a
confirmation; bulk sends never do). "Ask all" runs in the background worker.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import uuid
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

import customer_feedback_core as core
import jobs as _jobs
from audit import audit_log
from extensions import db, require_admin

log = logging.getLogger(__name__)
admin_router = APIRouter(prefix="/api/admin/users/feedback", tags=["customer-feedback"], dependencies=[Depends(require_admin)])
public_router = APIRouter(prefix="/api/feedback", tags=["customer-feedback"])
# The homepage carousel. Its own prefix: under /api/feedback a fixed path would
# be swallowed by /{rid}.
wall_router = APIRouter(prefix="/api/reader-feedback", tags=["customer-feedback"])
INLINE_MAX = 25   # more than this goes to the worker


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _secret() -> str:
    return os.environ.get("JWT_SECRET") or "dev-only-not-secret"


def _site() -> str:
    return (os.environ.get("SITE_URL") or "https://www.oakbridge.in").rstrip("/")


def link(rid: str, rating: Optional[int] = None) -> str:
    return f"{_site()}/feedback/{rid}?t={core.token(_secret(), rid)}" + (f"&r={rating}" if rating else "")


def _blocks(rid: str) -> list:
    return [{"type": "heading", "text": "How are we doing, {{first_name|there}}?"},
            {"type": "text", "text": "We're a small publisher and every reader's view counts. Could you tell us how your "
                                     "experience with Oakbridge has been — the books, the website, delivery, anything? "
                                     "It's one tap and an optional line."},
            {"type": "button", "label": "Give feedback", "url": link(rid)},
            {"type": "text", "text": "Kind words may be shared on our website anonymously, as “Verified reader” — on the form "
                                     "you can ask us to mention your name instead, or to keep it private."}]


async def _send_one(u: dict, by: str, *, force: bool = False) -> str:
    """'sent' | 'skipped: <why>' | 'failed'."""
    import growth
    import marketing as mk
    if u.get("role") != "customer":
        return "skipped: not a customer"
    email = (u.get("email") or "").strip()
    if not email:
        return "skipped: no email"
    now = _now()
    last = await db.feedback_requests.find_one({"user_id": u["id"]}, {"_id": 0, "sent_at": 1}, sort=[("sent_at", -1)])
    if not force and last and core.asked_recently(last.get("sent_at"), now):
        return "skipped: asked in the last 90 days"
    c = await mk.upsert_contact(email, name=u.get("name", ""), source="account")
    c = await db.mk_contacts.find_one({"id": (c or {}).get("id")}, {"_id": 0}) if c else None
    if not growth._mailable(c, need_consent=False):
        return "skipped: unsubscribed or bounced"
    rid = uuid.uuid4().hex
    await db.feedback_requests.insert_one({"id": rid, "user_id": u["id"], "email": email, "name": u.get("name", ""),
                                           "sent_at": now.isoformat(), "by": by, "rating": None, "comment": "", "answered_at": None})
    try:
        ok = await growth._send_auto("feedback", c, {}, growth.AUTO_CAMPAIGNS["feedback"]["subject"], _blocks(rid), occasion=f"feedback:{rid}")
    except Exception:  # noqa: BLE001 — never a raw 500 ("Network Error" in the admin)
        log.exception("feedback: sending to %s failed", email)
        ok = False
    if not ok:
        await db.feedback_requests.delete_one({"id": rid})   # not sent: don't count it against the 90 days
        return "failed"
    return "sent"


async def _send_many(ids: Optional[list], by: str) -> dict:
    q = {"role": "customer"} if ids is None else {"id": {"$in": ids}, "role": "customer"}
    out = {"sent": 0, "skipped": {}, "failed": 0}
    async for u in db.users.find(q, {"_id": 0, "id": 1, "email": 1, "name": 1, "role": 1}):
        r = await _send_one(u, by)
        if r == "sent":
            out["sent"] += 1
            await asyncio.sleep(0.2)   # gentle on the mail provider
        elif r == "failed":
            out["failed"] += 1
        else:
            out["skipped"][r[9:]] = out["skipped"].get(r[9:], 0) + 1
    return out


@_jobs.handler("feedback_ask")
async def _job(payload: dict):
    res = await _send_many(payload.get("ids"), payload.get("by") or "system")
    await audit_log(db, "CUSTOMER_FEEDBACK_SENT", email=payload.get("by") or "system", role="", meta=res)
    return res


# ------------------------------------------------------------------- admin ---
class AskBody(BaseModel):
    user_ids: List[str] = []
    all: bool = False
    force: bool = False


@admin_router.post("/ask")
async def ask(body: AskBody, user: dict = Depends(require_admin)):
    from rbac import is_superadmin
    by = user.get("email", "")
    if body.all:
        if not is_superadmin(user.get("role")):
            raise HTTPException(status_code=403, detail="Only a super admin can ask every customer.")
        n = await db.users.count_documents({"role": "customer"})
        await _jobs.enqueue(db, "feedback_ask", {"ids": None, "by": by}, dedupe="all")
        await audit_log(db, "CUSTOMER_FEEDBACK_ASK_ALL", email=by, role=user.get("role", ""), meta={"customers": n})
        return {"queued": n}
    ids = list(dict.fromkeys(i for i in body.user_ids if isinstance(i, str)))[:500]
    if not ids:
        raise HTTPException(status_code=400, detail="Pick at least one customer.")
    if len(ids) == 1:
        u = await db.users.find_one({"id": ids[0]}, {"_id": 0, "id": 1, "email": 1, "name": 1, "role": 1})
        if not u:
            raise HTTPException(status_code=404, detail="Customer not found.")
        r = await _send_one(u, by, force=body.force)
        await audit_log(db, "CUSTOMER_FEEDBACK_ASK", email=by, role=user.get("role", ""), meta={"user": u["id"], "result": r, "force": body.force})
        return {"result": r}
    if len(ids) > INLINE_MAX:
        await _jobs.enqueue(db, "feedback_ask", {"ids": ids, "by": by})
        await audit_log(db, "CUSTOMER_FEEDBACK_ASK", email=by, role=user.get("role", ""), meta={"queued": len(ids)})
        return {"queued": len(ids)}
    res = await _send_many(ids, by)
    await audit_log(db, "CUSTOMER_FEEDBACK_ASK", email=by, role=user.get("role", ""), meta=res)
    return res


@admin_router.get("/answers")
async def answers():
    rows = await db.feedback_requests.find({}, {"_id": 0}).sort("sent_at", -1).to_list(5000)
    per_user: dict = {}
    for r in rows:   # newest first: keep each customer's latest request
        per_user.setdefault(r["user_id"], {"asked_at": r["sent_at"], "rating": r.get("rating")})
    answered = [{**{k: r.get(k) for k in ("id", "user_id", "name", "email", "rating", "comment", "answered_at", "sent_at",
                                          "published", "quote", "permission_asked_at")},
                 "share": core.share_choice(r), "can_ask": core.can_ask_permission(r) is None}
                for r in rows if r.get("rating")]
    answered.sort(key=lambda r: r.get("answered_at") or "", reverse=True)
    return {"stats": core.stats(rows), "answers": answered[:300], "by_user": per_user}


# ------------------------------------------------------------------ public ---
class AnswerBody(BaseModel):
    t: str
    rating: int
    comment: str = ""
    # "May we share your words on our website?" named | anonymous | private —
    # required for 4–5★ with a comment (the only answers ever shown).
    share: Optional[str] = None
    publish_ok: bool = False   # the old tick box (pages loaded before Dec 2026's change): True = "named"


async def _request(rid: str, t: str) -> dict:
    if not core.token_ok(_secret(), rid, t):
        raise HTTPException(status_code=404, detail="This feedback link isn't valid.")
    r = await db.feedback_requests.find_one({"id": rid}, {"_id": 0})
    if not r:
        raise HTTPException(status_code=404, detail="This feedback link has expired.")
    return r


@public_router.get("/{rid}")
async def view(rid: str, t: str = ""):
    r = await _request(rid, t)
    return {"first_name": core.first_name(r.get("name", "")), "rating": r.get("rating"), "comment": r.get("comment") or "",
            "share": core.share_choice(r), "short_name": core.display_name(r.get("name", "")),
            "answered": bool(r.get("answered_at")), "can_edit": core.can_edit(r.get("first_answered_at"), _now())}


@public_router.post("/{rid}")
async def answer(rid: str, body: AnswerBody):
    r = await _request(rid, body.t)
    rating = core.clean_rating(body.rating)
    if rating is None:
        raise HTTPException(status_code=400, detail="Pick 1 to 5 stars.")
    now = _now().isoformat()
    if not core.can_edit(r.get("first_answered_at"), _now()):
        raise HTTPException(status_code=409, detail="Thanks — this feedback was already received.")
    comment = core.clean_comment(body.comment)
    # The current form always sends a choice (anonymous is pre-selected — store
    # policy from 15 Dec 2026: 4–5★ comments are shared anonymously unless the
    # customer picks "mention me" or "keep private"). A page opened before that
    # change only knew the old opt-in tick box, whose page said "isn't
    # published" — so no tick there means private, never anonymous.
    share = body.share if body.share in core.SHARE_CHOICES else ("named" if body.publish_ok else "private")
    if not core.needs_share_choice(rating, comment):
        share = "private"   # 1–3★ or no comment: never shown
    # Any change by the customer takes it off the website until re-approved.
    await db.feedback_requests.update_one({"id": rid}, {"$set": {"rating": rating, "comment": comment,
                                                                 "publish_choice": share, "publish_ok": share in ("named", "anonymous"),
                                                                 "published": False,
                                                                 "answered_at": now,
                                                                 "first_answered_at": r.get("first_answered_at") or now}})
    # First answer only (not every later edit): email the enquiry people
    # (Admin → Settings → Enquiry emails). A mail problem never fails the answer.
    if not r.get("answered_at"):
        try:
            from emailer import send_feedback_admin
            await send_feedback_admin({**r, "rating": rating, "comment": comment, "publish_choice": share})
        except Exception:  # noqa: BLE001
            log.warning("feedback: admin email failed for %s", rid, exc_info=True)
    return {"ok": True}


class ShareBody(BaseModel):
    t: str
    share: str


@public_router.post("/{rid}/share")
async def share(rid: str, body: ShareBody):
    """The answer to "May we share your words?" — from the permission email, or
    later. Allowed after the 30-day edit window: it's consent, not the answer.
    Any change takes the quote off the website until it is approved again."""
    r = await _request(rid, body.t)
    if body.share not in core.SHARE_CHOICES:
        raise HTTPException(status_code=400, detail="Choose one of the options.")
    if not core.needs_share_choice(r.get("rating"), r.get("comment") or "") and body.share != "private":
        raise HTTPException(status_code=400, detail="Only 4–5 star feedback with a comment is shared.")
    await db.feedback_requests.update_one({"id": rid}, {"$set": {"publish_choice": body.share, "publish_ok": body.share != "private",
                                                                 "published": False, "share_answered_at": _now().isoformat()}})
    return {"ok": True}


def _permission_blocks(rid: str, r: dict) -> list:
    quote = core.clean_quote(None, r.get("comment"))
    quote = quote if len(quote) <= 280 else quote[:277].rstrip() + "…"
    return [{"type": "heading", "text": "May we share your words, {{first_name|there}}?"},
            {"type": "text", "text": "Thank you for your kind feedback. Other readers would find it helpful — may we show it on "
                                     "the Oakbridge website?"},
            {"type": "text", "text": f"“{quote}”"},
            {"type": "button", "label": "Choose how it's shown", "url": link(rid) + "&ask=share"},
            {"type": "text", "text": f"You can have it shown as “{core.display_name(r.get('name', ''))}”, anonymously as "
                                     f"“{core.ANON_NAME}”, or kept private. If you'd rather not, ignore this email — nothing is "
                                     "shared without your yes, and we won't ask again."}]


@admin_router.post("/{rid}/ask-permission")
async def ask_permission(rid: str, user: dict = Depends(require_admin)):
    """One email asking a customer whether their 4–5★ comment may go on the
    website. Once per answer, never a reminder."""
    import growth
    import marketing as mk
    r = await db.feedback_requests.find_one({"id": rid}, {"_id": 0})
    if not r:
        raise HTTPException(status_code=404, detail="Feedback not found.")
    why = core.can_ask_permission(r)
    if why:
        raise HTTPException(status_code=400, detail=why)
    c = await mk.upsert_contact(r.get("email", ""), name=r.get("name", ""), source="account")
    c = await db.mk_contacts.find_one({"id": (c or {}).get("id")}, {"_id": 0}) if c else None
    if not growth._mailable(c, need_consent=False):
        raise HTTPException(status_code=400, detail="This customer unsubscribed or their email bounced.")
    claim = await db.feedback_requests.update_one({"id": rid, "permission_asked_at": {"$in": [None, ""]}},
                                                  {"$set": {"permission_asked_at": _now().isoformat(), "permission_asked_by": user.get("email", "")}})
    if not claim.modified_count:
        raise HTTPException(status_code=409, detail="Already asked.")
    try:
        ok = await growth._send_auto("feedback_permission", c, {}, growth.AUTO_CAMPAIGNS["feedback_permission"]["subject"],
                                     _permission_blocks(rid, r), occasion=f"permission:{rid}")
    except Exception:  # noqa: BLE001
        log.exception("feedback: permission email for %s failed", rid)
        ok = False
    if not ok:
        await db.feedback_requests.update_one({"id": rid}, {"$set": {"permission_asked_at": None}})
        raise HTTPException(status_code=502, detail="Couldn't send the email — try again.")
    await audit_log(db, "CUSTOMER_FEEDBACK_PERMISSION_ASKED", email=user.get("email", ""), role=user.get("role", ""), meta={"id": rid})
    return {"ok": True}


# ------------------------------------------------------------ website wall ---
class PublishBody(BaseModel):
    on: bool
    quote: Optional[str] = None


@admin_router.patch("/{rid}/publish")
async def publish(rid: str, body: PublishBody, user: dict = Depends(require_admin)):
    r = await db.feedback_requests.find_one({"id": rid}, {"_id": 0})
    if not r:
        raise HTTPException(status_code=404, detail="Feedback not found.")
    if body.on:
        why = core.can_publish(r)
        if why:
            raise HTTPException(status_code=400, detail=why)
        quote = core.clean_quote(body.quote, r.get("comment"))
        if not quote:
            raise HTTPException(status_code=400, detail="The quote is empty.")
        upd = {"published": True, "quote": quote, "display_name": core.display_name(r.get("name", ""), core.share_choice(r)),
               "published_at": _now().isoformat(), "published_by": user.get("email", ""),
               "book_ids": await _bought(r)}
    else:
        upd = {"published": False}
    await db.feedback_requests.update_one({"id": rid}, {"$set": upd})
    await audit_log(db, "CUSTOMER_FEEDBACK_PUBLISHED" if body.on else "CUSTOMER_FEEDBACK_UNPUBLISHED",
                    email=user.get("email", ""), role=user.get("role", ""), meta={"id": rid})
    return {"ok": True, **upd}


async def _bought(r: dict) -> list:
    """The books this customer has paid for — so their feedback can sit on
    those book pages ("Bought this book")."""
    ors = [{"user_id": r["user_id"]}] if r.get("user_id") else []
    if r.get("email"):
        ors.append({"email": {"$regex": f"^{re.escape(r['email'])}$", "$options": "i"}})
    if not ors:
        return []
    ids: list = []
    async for o in db.orders.find({"$or": ors, "payment_status": "paid"}, {"_id": 0, "items": 1}).limit(200):
        for it in o.get("items") or []:
            b = it.get("book_id")
            if b and b not in ids:
                ids.append(b)
    return ids[:200]


@wall_router.get("")
async def wall(book: str = ""):
    """Approved 4–5 star feedback, plus 4–5 star reviews the team added
    (Admin → Catalogue → Reviews → Added reviews). No email, order or ids.

    Homepage: no `book`, all of them, newest first.
    Book page (?book=<id>): what's about THAT book — answers from customers who
    bought it, and added reviews of it — if there is any ("scope": "book");
    otherwise the store-wide feedback ("scope": "store"), so every book page
    carries some reassurance. The page shows one card, a carousel from 3."""
    rows = await db.feedback_requests.find({"published": True, "publish_ok": True, "rating": {"$gte": core.PUBLISH_MIN_RATING}},
                                           {"_id": 0}).sort("published_at", -1).limit(30).to_list(30)
    rows = [r for r in rows if r.get("quote")]
    # Approved before book links existed (Dec 2026): worked out here, not saved —
    # this handler is publicly cached and must stay read-only (cache.py rules).
    # Re-approving the answer stores them.
    for r in rows:
        if "book_ids" not in r:
            r["book_ids"] = await _bought(r)
    added = await db.added_reviews.find({"enabled": True, "rating": {"$gte": core.PUBLISH_MIN_RATING}}, {"_id": 0}) \
        .sort("reviewed_on", -1).limit(60).to_list(60)
    # One list, newest first: (sort key, public item, book ids it belongs to).
    pool = [(str(r.get("answered_at") or ""), {**core.wall_item(r)}, r.get("book_ids") or []) for r in rows] + \
           [(str(a.get("reviewed_on") or ""), core.added_item(a), [a.get("book_id")]) for a in added]
    pool.sort(key=lambda x: x[0], reverse=True)
    # Which book each card is about (Dec 2026: "mention which book"): an added
    # review names its book; a customer's feedback does when they bought exactly
    # one book (with several we can't tell which they mean). Titles are public.
    ids = {i[0] for _, _, i in pool if len(i) == 1 and i[0]}
    titles = {b["id"]: b.get("title", "") async for b in db.books.find({"id": {"$in": list(ids)}}, {"_id": 0, "id": 1, "title": 1})} if ids else {}
    for _, it, bids in pool:
        if len(bids) == 1 and titles.get(bids[0]):
            it["book"] = {"id": bids[0], "title": titles[bids[0]]}
    book = (book or "").strip()[:64]
    if book:
        mine = [({**it, "bought_this": True} if not it.get("added") else it) for _, it, ids in pool if book in ids]
        if mine:
            return {"scope": "book", "items": mine[:12]}
        return {"scope": "store", "items": [it for _, it, _ids in pool if not it.get("added")][:12]}
    return {"scope": "store", "items": [it for _, it, _ids in pool][:30]}


# ------------------------------------------------- added reviews (admin) ---
# Admin → Catalogue → Reviews → "Added reviews". Section "books" (the path
# segment book-reviews). Deleting needs a super admin (require_admin on DELETE).
added_router = APIRouter(prefix="/api/admin/book-reviews/added", tags=["customer-feedback"], dependencies=[Depends(require_admin)])


class AddedBody(BaseModel):
    book_id: str
    rating: int
    text: str
    verified_purchase: bool = False
    reviewed_on: str
    source: Optional[str] = None   # where it came from, for the team only; left out on an edit = unchanged
    enabled: bool = True


@added_router.get("")
async def added_list():
    rows = await db.added_reviews.find({}, {"_id": 0}).sort("reviewed_on", -1).to_list(2000)
    ids = list({r["book_id"] for r in rows})
    titles = {b["id"]: b.get("title", "") async for b in db.books.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "title": 1})}
    return {"rows": [{**r, "book_title": titles.get(r["book_id"], "(book not found)")} for r in rows]}


@added_router.post("")
async def added_create(body: AddedBody, user: dict = Depends(require_admin)):
    fields, why = core.clean_added(body.__dict__)
    if why:
        raise HTTPException(status_code=400, detail=why)
    if not await db.books.find_one({"id": fields["book_id"]}, {"_id": 0, "id": 1}):
        raise HTTPException(status_code=400, detail="That book isn't in the catalogue.")
    doc = {"id": uuid.uuid4().hex, **fields, "created_at": _now().isoformat(), "created_by": user.get("email", "")}
    await db.added_reviews.insert_one(dict(doc))
    await audit_log(db, "ADDED_REVIEW_CREATED", email=user.get("email", ""), role=user.get("role", ""),
                    meta={"id": doc["id"], "book_id": doc["book_id"], "rating": doc["rating"], "source": doc["source"]})
    return doc


@added_router.put("/{rid}")
async def added_update(rid: str, body: AddedBody, user: dict = Depends(require_admin)):
    fields, why = core.clean_added(body.__dict__)
    if why:
        raise HTTPException(status_code=400, detail=why)
    if body.source is None:
        fields.pop("source")   # e.g. a show/hide toggle: don't wipe where it came from
    r = await db.added_reviews.update_one({"id": rid}, {"$set": {**fields, "updated_at": _now().isoformat(), "updated_by": user.get("email", "")}})
    if not r.matched_count:
        raise HTTPException(status_code=404, detail="Review not found.")
    await audit_log(db, "ADDED_REVIEW_UPDATED", email=user.get("email", ""), role=user.get("role", ""), meta={"id": rid})
    return {"ok": True}


@added_router.delete("/{rid}")
async def added_delete(rid: str, user: dict = Depends(require_admin)):
    r = await db.added_reviews.delete_one({"id": rid})
    if not r.deleted_count:
        raise HTTPException(status_code=404, detail="Review not found.")
    await audit_log(db, "ADDED_REVIEW_DELETED", email=user.get("email", ""), role=user.get("role", ""), meta={"id": rid})
    return {"ok": True}
