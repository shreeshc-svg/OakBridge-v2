"""Wishlist (heart) and new-edition alerts — Dec 2026.

    Customer (signed in)
      GET    /api/my/wishlist                    -> {"book_ids": [...]}
      PUT    /api/my/wishlist/{book_id}          save
      DELETE /api/my/wishlist/{book_id}          remove
      POST   /api/my/wishlist/merge {book_ids}   a guest's browser list joins
                                                 the account at sign-in
      GET    /api/my/edition-alerts              -> {"book_ids": [...]}
      PUT    /api/my/edition-alerts/{book_id}    "email me when a new edition is out"
      DELETE /api/my/edition-alerts/{book_id}
    Public
      GET    /api/wishlist/books?ids=a,b         the cards for a wishlist page
                                                 (a guest's list lives in their
                                                 browser only)
      POST   /api/edition-alerts {book_id, email}  a guest asks for the alert
    Admin (Marketing → Wishlists; marketing permission via the path)
      GET    /api/admin/marketing/wishlists/summary
      GET    /api/admin/marketing/wishlists/people
      GET    /api/admin/marketing/wishlists/export.csv

CONSENT: saving a book is not consent to anything. Only the separate,
unticked "email me when a new edition is out" is — for that one kind of email
about that one book — and what they agreed to is stored with the signup
(same shape as the careers form's consent record). The alerts themselves are
sent by a later step (new-edition linking in Admin → Books).

GUESTS: their hearts stay in their own browser (lib/wishlist.js) — nothing is
stored about a visitor who hasn't asked us to. They appear in Admin only if
they leave an email for an alert.
"""
from __future__ import annotations

import csv
import io
import re
import uuid
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel

from extensions import db, get_current_user, require_admin

MAX_ITEMS = 200
CONSENT_TEXT = "Email me when a new edition of this book is out."
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[A-Za-z]{2,}$")
BOOK_FIELDS = {"_id": 0, "id": 1, "title": 1, "author": 1, "price": 1, "original_price": 1, "stock": 1,
               "cover_image": 1, "coming_soon": 1, "pod": 1, "binding": 1, "launch_at": 1}

customer_router = APIRouter(prefix="/api/my", tags=["wishlist"])
public_router = APIRouter(prefix="/api", tags=["wishlist-public"])
admin_router = APIRouter(prefix="/api/admin/marketing/wishlists", tags=["wishlist-admin"],
                         dependencies=[Depends(require_admin)])


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _norm_email(e: str) -> str:
    return (e or "").strip().lower()


async def _live_ids(ids: list) -> list:
    """Only real, listed books, de-duplicated, order kept, capped."""
    want = [str(i) for i in dict.fromkeys(ids or []) if i][:MAX_ITEMS]
    if not want:
        return []
    have = {b["id"] async for b in db.books.find({"id": {"$in": want}, "enabled": {"$ne": False}}, {"_id": 0, "id": 1})}
    return [i for i in want if i in have]


async def _book_or_404(book_id: str) -> dict:
    b = await db.books.find_one({"id": book_id, "enabled": {"$ne": False}}, {"_id": 0, "id": 1, "title": 1})
    if not b:
        raise HTTPException(status_code=404, detail="Book not found")
    return b


# ------------------------------------------------------------------ customer ---
class MergeBody(BaseModel):
    book_ids: List[str] = []


@customer_router.get("/wishlist")
async def my_wishlist(user: dict = Depends(get_current_user)):
    rows = await db.wishlists.find({"user_id": user["id"]}, {"_id": 0, "book_id": 1}).sort("added_at", -1).to_list(MAX_ITEMS)
    return {"book_ids": [r["book_id"] for r in rows]}


@customer_router.put("/wishlist/{book_id}")
async def my_wishlist_add(book_id: str, user: dict = Depends(get_current_user)):
    await _book_or_404(book_id)
    if await db.wishlists.count_documents({"user_id": user["id"]}) >= MAX_ITEMS:
        raise HTTPException(status_code=400, detail=f"Your wishlist is full ({MAX_ITEMS} books).")
    await db.wishlists.update_one({"user_id": user["id"], "book_id": book_id},
                                  {"$setOnInsert": {"user_id": user["id"], "book_id": book_id, "added_at": _now()}}, upsert=True)
    return {"ok": True}


@customer_router.delete("/wishlist/{book_id}")
async def my_wishlist_remove(book_id: str, user: dict = Depends(get_current_user)):
    await db.wishlists.delete_one({"user_id": user["id"], "book_id": book_id})
    return {"ok": True}


@customer_router.post("/wishlist/merge")
async def my_wishlist_merge(body: MergeBody, user: dict = Depends(get_current_user)):
    """At sign-in: the browser's hearts join the account (never removes any)."""
    have = {r["book_id"] async for r in db.wishlists.find({"user_id": user["id"]}, {"_id": 0, "book_id": 1})}
    room = max(0, MAX_ITEMS - len(have))
    for bid in [i for i in await _live_ids(body.book_ids) if i not in have][:room]:
        await db.wishlists.update_one({"user_id": user["id"], "book_id": bid},
                                      {"$setOnInsert": {"user_id": user["id"], "book_id": bid, "added_at": _now()}}, upsert=True)
    return await my_wishlist(user)


@customer_router.get("/edition-alerts")
async def my_alerts(user: dict = Depends(get_current_user)):
    rows = await db.edition_alerts.find({"email_norm": _norm_email(user.get("email")), "status": "active"},
                                        {"_id": 0, "book_id": 1}).to_list(MAX_ITEMS)
    return {"book_ids": [r["book_id"] for r in rows]}


async def _add_alert(book_id: str, email: str, user_id: Optional[str], source: str) -> bool:
    """True when this is a new signup (an existing one is left as it was)."""
    now = _now()
    res = await db.edition_alerts.update_one(
        {"book_id": book_id, "email_norm": _norm_email(email)},
        {"$set": {"status": "active", **({"user_id": user_id} if user_id else {})},
         "$setOnInsert": {"id": str(uuid.uuid4()), "book_id": book_id, "email": email.strip(), "email_norm": _norm_email(email),
                          "created_at": now, "source": source,
                          "consent": {"given": True, "at": now, "text": CONSENT_TEXT, "source": source,
                                      "purpose": "one email when a new edition of this book is published"}}},
        upsert=True)
    return res.upserted_id is not None


@customer_router.put("/edition-alerts/{book_id}")
async def my_alert_on(book_id: str, user: dict = Depends(get_current_user)):
    await _book_or_404(book_id)
    await _add_alert(book_id, user.get("email") or "", user["id"], "book page (signed in)")
    return {"ok": True}


@customer_router.delete("/edition-alerts/{book_id}")
async def my_alert_off(book_id: str, user: dict = Depends(get_current_user)):
    await db.edition_alerts.update_one({"book_id": book_id, "email_norm": _norm_email(user.get("email"))},
                                       {"$set": {"status": "cancelled", "cancelled_at": _now()}})
    return {"ok": True}


# -------------------------------------------------------------------- public ---
@public_router.get("/wishlist/books")
async def wishlist_books(ids: str = Query("", max_length=8000)):
    """Card data for the ids a (guest) wishlist holds, in the order given."""
    want = [i for i in dict.fromkeys(x.strip() for x in ids.split(",")) if i][:MAX_ITEMS]
    if not want:
        return []
    by = {b["id"]: b async for b in db.books.find({"id": {"$in": want}, "enabled": {"$ne": False}}, BOOK_FIELDS)}
    return [by[i] for i in want if i in by]


class AlertBody(BaseModel):
    book_id: str
    email: str
    website: Optional[str] = None   # honeypot: people never fill a hidden field


@public_router.post("/edition-alerts")
async def guest_alert(body: AlertBody):
    if body.website:
        return {"ok": True}   # a bot; say nothing useful
    email = (body.email or "").strip()
    if len(email) > 254 or not EMAIL_RE.match(email):
        raise HTTPException(status_code=400, detail="Enter a valid email address.")
    await _book_or_404(body.book_id)
    await _add_alert(body.book_id, email, None, "book page (guest)")
    return {"ok": True, "message": "Done — we'll email you once, when a new edition is out."}


# --------------------------------------------------------------------- admin ---
async def _titles(ids) -> dict:
    return {b["id"]: b async for b in db.books.find({"id": {"$in": list(ids)}}, {"_id": 0, "id": 1, "title": 1, "binding": 1, "stock": 1})}


@admin_router.get("/summary")
async def adm_summary():
    """Most-wished books: saves by signed-in readers, and alert signups."""
    saved, alerts = {}, {}
    async for r in db.wishlists.aggregate([{"$group": {"_id": "$book_id", "n": {"$sum": 1}}}]):
        saved[r["_id"]] = r["n"]
    async for r in db.edition_alerts.aggregate([{"$match": {"status": "active"}}, {"$group": {"_id": "$book_id", "n": {"$sum": 1}}}]):
        alerts[r["_id"]] = r["n"]
    ids = set(saved) | set(alerts)
    t = await _titles(ids)
    rows = [{"book_id": i, "title": (t.get(i) or {}).get("title", "(removed)"), "binding": (t.get(i) or {}).get("binding", ""),
             "stock": (t.get(i) or {}).get("stock"), "saved": saved.get(i, 0), "alerts": alerts.get(i, 0)} for i in ids]
    rows.sort(key=lambda r: (-(r["saved"] + r["alerts"]), r["title"]))
    return {"rows": rows, "people_saving": len({r["user_id"] async for r in db.wishlists.find({}, {"_id": 0, "user_id": 1})}),
            "alert_signups": sum(alerts.values())}


async def _people() -> list:
    users = {}
    rows = []
    async for w in db.wishlists.find({}, {"_id": 0}).sort("added_at", -1).limit(5000):
        users.setdefault(w["user_id"], None)
        rows.append({"kind": "saved", "user_id": w["user_id"], "book_id": w["book_id"], "at": w.get("added_at", "")})
    async for u in db.users.find({"id": {"$in": list(users)}}, {"_id": 0, "id": 1, "name": 1, "email": 1}):
        users[u["id"]] = u
    async for a in db.edition_alerts.find({}, {"_id": 0}).sort("created_at", -1).limit(5000):
        rows.append({"kind": "alert", "email": a.get("email", ""), "book_id": a["book_id"], "at": a.get("created_at", ""),
                     "status": a.get("status", "active"), "source": a.get("source", "")})
    t = await _titles({r["book_id"] for r in rows})
    for r in rows:
        u = users.get(r.get("user_id")) or {}
        r["name"] = u.get("name", "")
        r["email"] = r.get("email") or u.get("email", "")
        r["title"] = (t.get(r["book_id"]) or {}).get("title", "(removed)")
        r.pop("user_id", None)
    rows.sort(key=lambda r: r["at"], reverse=True)
    return rows


@admin_router.get("/people")
async def adm_people():
    return {"rows": await _people()}


@admin_router.get("/export.csv")
async def adm_export():
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["type", "name", "email", "book", "date", "alert status", "source"])
    for r in await _people():
        # A leading = + - @ would run as a formula when opened in Excel.
        safe = lambda v: ("'" + v) if isinstance(v, str) and v[:1] in "=+-@" else v  # noqa: E731
        w.writerow([safe(x) for x in ("Saved" if r["kind"] == "saved" else "New-edition alert", r["name"], r["email"],
                                      r["title"], r["at"][:10], r.get("status", ""), r.get("source", ""))])
    return Response(content=buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="wishlists.csv"'})


# ------------------------------------------------------------ new editions ---
# Admin → Marketing → Wishlists → New editions. The admin links a new edition
# to the one it replaces (suggestions: same author, same title once edition
# marks are taken off), then presses "Send alerts" once the new edition can be
# bought. Each person who asked gets ONE email; their signup is then marked
# sent, so a second press can never mail them twice. Only people who ticked
# "email me when a new edition is out" — never everyone who bought the old one.
_ED = re.compile(r"\(?\b\d{1,2}\s*/\s*e\b\)?|\b\d{1,2}(?:st|nd|rd|th)\s+(?:edition|ed\.?)\b|\bedition\b|[®™]|\(\d{4}[-–]\d{2,4}\)", re.I)


def title_key(t: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", _ED.sub(" ", (t or "").lower())).split())


def _year(b: dict) -> int:
    try:
        return int(b.get("publication_year") or 0)
    except (TypeError, ValueError):
        return 0


def edition_suggestions(books: list) -> list:
    """Pairs (newer, older) with the same author and the same title once
    edition marks are removed — never two formats of one edition."""
    groups: dict = {}
    for b in books:
        k = (title_key(b.get("title")), " ".join((b.get("author") or "").lower().split()))
        if k[0]:
            groups.setdefault(k, []).append(b)
    out = []
    for g in groups.values():
        if len(g) < 2:
            continue
        g = sorted(g, key=lambda b: (_year(b), -(b.get("release_rank") or 10**6)), reverse=True)
        new = g[0]
        for old in g[1:]:
            if new.get("format_group") and new.get("format_group") == old.get("format_group"):
                continue
            if new.get("new_edition_of") == old["id"]:
                continue
            out.append({"new_id": new["id"], "new_title": new["title"], "old_id": old["id"], "old_title": old["title"],
                        "why": f"same title and author{' · ' + str(_year(new)) + ' vs ' + str(_year(old)) if _year(new) and _year(old) else ''}"})
    return out


@admin_router.get("/editions")
async def adm_editions():
    books = await db.books.find({"enabled": {"$ne": False}, "product_type": {"$nin": ["hamper", "pack"]}},
                                {"_id": 0, "id": 1, "title": 1, "author": 1, "publication_year": 1, "release_rank": 1, "format_group": 1,
                                 "new_edition_of": 1, "stock": 1, "coming_soon": 1, "pod": 1, "edition_alerts_sent_at": 1}).to_list(5000)
    by = {b["id"]: b for b in books}
    links = []
    for b in books:
        old = by.get(b.get("new_edition_of") or "")
        if not b.get("new_edition_of"):
            continue
        waiting = await db.edition_alerts.count_documents({"book_id": b["new_edition_of"], "status": "active"})
        links.append({"new_id": b["id"], "new_title": b["title"], "old_id": b["new_edition_of"], "old_title": (old or {}).get("title", "(removed)"),
                      "waiting": waiting, "buyable": bool((isinstance(b.get("stock"), (int, float)) and b["stock"] > 0) or b.get("coming_soon") or b.get("pod")),
                      "sent_at": b.get("edition_alerts_sent_at", "")})
    return {"links": links, "suggestions": edition_suggestions(books)}


class EditionLink(BaseModel):
    new_id: str
    old_id: str = ""


@admin_router.put("/editions")
async def adm_link_edition(body: EditionLink, user: dict = Depends(require_admin)):
    if body.old_id and body.old_id == body.new_id:
        raise HTTPException(status_code=400, detail="A book can't be a new edition of itself.")
    for i in [body.new_id] + ([body.old_id] if body.old_id else []):
        if not await db.books.find_one({"id": i}, {"_id": 1}):
            raise HTTPException(status_code=404, detail="Book not found")
    if body.old_id:
        await db.books.update_one({"id": body.new_id}, {"$set": {"new_edition_of": body.old_id}})
    else:
        await db.books.update_one({"id": body.new_id}, {"$unset": {"new_edition_of": ""}})
    from audit import audit_log
    await audit_log(db, "NEW_EDITION_LINKED" if body.old_id else "NEW_EDITION_UNLINKED", email=user.get("email", ""), role=user.get("role", ""),
                    meta={"new": body.new_id, "old": body.old_id})
    return {"ok": True}


@admin_router.post("/editions/{new_id}/send")
async def adm_send_edition_alerts(new_id: str, user: dict = Depends(require_admin)):
    new = await db.books.find_one({"id": new_id}, {"_id": 0})
    if not new or not new.get("new_edition_of"):
        raise HTTPException(status_code=400, detail="Link this book to the edition it replaces first.")
    if not ((isinstance(new.get("stock"), (int, float)) and new["stock"] > 0) or new.get("coming_soon") or new.get("pod")):
        raise HTTPException(status_code=409, detail="The new edition can't be bought yet (no stock, no pre-order) — send when it can.")
    old = await db.books.find_one({"id": new["new_edition_of"]}, {"_id": 0}) or {"title": "the earlier edition"}
    from emailer import send_email
    site = __import__("os").environ.get("SITE_URL", "https://www.oakbridge.in").rstrip("/")
    url = f"{site}/books/{new_id}?utm_source=oakbridge&utm_medium=email&utm_campaign=new-edition"
    from emailer import render_new_edition_html
    html = render_new_edition_html(new, old, url)
    sent = failed = 0
    async for a in db.edition_alerts.find({"book_id": new["new_edition_of"], "status": "active"}, {"_id": 0}):
        # Claimed first: a second press (or a second admin) can't mail twice.
        claim = await db.edition_alerts.update_one({"id": a["id"], "status": "active"},
                                                   {"$set": {"status": "sent", "sent_at": _now(), "sent_for": new_id}})
        if claim.modified_count != 1:
            continue
        if await send_email(to=a["email"], subject=f"New edition: {new.get('title', '')}", html=html, kind="new_edition_alert",
                            ctx={"books": new.get("title", "")}):
            sent += 1
        else:
            failed += 1
            await db.edition_alerts.update_one({"id": a["id"]}, {"$set": {"status": "active"}, "$unset": {"sent_at": "", "sent_for": ""}})
    await db.books.update_one({"id": new_id}, {"$set": {"edition_alerts_sent_at": _now()}})
    from audit import audit_log
    await audit_log(db, "NEW_EDITION_ALERTS_SENT", email=user.get("email", ""), role=user.get("role", ""),
                    meta={"new": new_id, "old": new["new_edition_of"], "sent": sent, "failed": failed})
    return {"ok": True, "sent": sent, "failed": failed}
