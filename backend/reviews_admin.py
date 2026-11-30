"""Admin → Catalogue → Reviews (Dec 2026).

    GET    /api/admin/book-reviews                  ?book_id=&rating=&q=&hidden=
    GET    /api/admin/book-reviews/summary
    POST   /api/admin/book-reviews/{id}/hide       {hidden: bool}
    PUT    /api/admin/book-reviews/{id}/reply      {text}   ("" removes it)
    DELETE /api/admin/book-reviews/{id}             superadmin (require_admin
                                                     promotes DELETE to superadmin)
    GET    /api/admin/book-reviews/endorsements     books with quotes + suggestions
    PUT    /api/admin/book-reviews/endorsements/{book_id}  {items: [{quote, name, role}]}

Path segment "book-reviews" sits in rbac.SECTION_PATHS["books"], so whoever
manages the catalogue manages its reviews. Every change is audited.

HIDING, NOT DELETING, IS THE NORMAL TOOL. A hidden review leaves the site and
the star count (extensions.refresh_review_stats skips it) but stays on record
with who hid it and when — so a mistaken hide is one click back, and nobody
can quietly remove criticism without a trace. Deleting is for spam and
personal data, and only a super admin can.

ENDORSEMENTS are quotes from named people (a judge's foreword, a senior
advocate's praise). They are never written here: the admin types them from a
real source, or picks a "suggestion" — a quotation found word for word in the
book's own description — and confirms it. A made-up endorsement is a
false claim about a real person.
"""
from __future__ import annotations

import html
import re
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from audit import audit_log
from extensions import db, refresh_review_stats, require_admin

router = APIRouter(prefix="/api/admin/book-reviews", tags=["reviews-admin"], dependencies=[Depends(require_admin)])

MAX_ENDORSEMENTS = 5
QUOTE_RE = re.compile(r"[“\"]([^”\"]{40,600})[”\"]\s*(?:[—–-]\s*([^\n“\"]{3,120}))?")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


async def _review(rid: str) -> dict:
    r = await db.reviews.find_one({"id": rid}, {"_id": 0})
    if not r:
        raise HTTPException(status_code=404, detail="Review not found")
    return r


@router.get("")
async def adm_reviews(book_id: str = "", rating: int = 0, q: str = "", hidden: str = ""):
    query: dict = {}
    if book_id:
        query["book_id"] = book_id
    if 1 <= rating <= 5:
        query["rating"] = rating
    if hidden in ("yes", "no"):
        query["hidden"] = True if hidden == "yes" else {"$ne": True}
    rows = await db.reviews.find(query, {"_id": 0}).sort("created_at", -1).to_list(1000)
    ql = q.strip().lower()
    books = {b["id"]: b async for b in db.books.find({"id": {"$in": list({r["book_id"] for r in rows})}},
                                                       {"_id": 0, "id": 1, "title": 1})}
    users = {u["id"]: u async for u in db.users.find({"id": {"$in": list({r.get("user_id") for r in rows})}},
                                                       {"_id": 0, "id": 1, "email": 1})}
    out = []
    for r in rows:
        r["book_title"] = (books.get(r["book_id"]) or {}).get("title", "(removed)")
        r["email"] = (users.get(r.get("user_id")) or {}).get("email", "")
        if ql and ql not in f"{r['book_title']} {r.get('user_name', '')} {r['email']} {r.get('title', '')} {r.get('comment', '')}".lower():
            continue
        out.append(r)
    return {"rows": out}


@router.get("/summary")
async def adm_summary():
    per = {}
    async for g in db.reviews.aggregate([{"$match": {"hidden": {"$ne": True}}},
                                         {"$group": {"_id": "$book_id", "n": {"$sum": 1}, "avg": {"$avg": "$rating"}}}]):
        per[g["_id"]] = {"n": g["n"], "avg": round(float(g["avg"] or 0), 1)}
    listed = await db.books.count_documents({"enabled": {"$ne": False}, "product_type": {"$nin": ["hamper"]}})
    titles = {b["id"]: b["title"] async for b in db.books.find({"id": {"$in": list(per)}}, {"_id": 0, "id": 1, "title": 1})}
    rows = sorted(({"book_id": k, "title": titles.get(k, "(removed)"), **v} for k, v in per.items()), key=lambda r: (-r["n"], r["title"]))
    total = await db.reviews.count_documents({})
    hidden = await db.reviews.count_documents({"hidden": True})
    asked = await db.orders.count_documents({"review_email_at": {"$regex": "^\\d"}})
    return {"rows": rows, "books_listed": listed, "books_reviewed": len(per), "total": total, "hidden": hidden,
            "review_requests_sent": asked}


class HideBody(BaseModel):
    hidden: bool
    note: Optional[str] = ""


@router.post("/{rid}/hide")
async def adm_hide(rid: str, body: HideBody, user: dict = Depends(require_admin)):
    r = await _review(rid)
    upd = {"hidden": bool(body.hidden)}
    if body.hidden:
        upd.update({"hidden_at": _now(), "hidden_by": user.get("email", ""), "hidden_note": (body.note or "").strip()[:300]})
    await db.reviews.update_one({"id": rid}, {"$set": upd})
    await refresh_review_stats(r["book_id"])
    await audit_log(db, "REVIEW_HIDDEN" if body.hidden else "REVIEW_SHOWN", email=user.get("email", ""), role=user.get("role", ""),
                    meta={"review": rid, "book": r["book_id"], "rating": r.get("rating"), "note": upd.get("hidden_note", "")})
    return {"ok": True, "hidden": bool(body.hidden)}


class ReplyBody(BaseModel):
    text: str = ""


@router.put("/{rid}/reply")
async def adm_reply(rid: str, body: ReplyBody, user: dict = Depends(require_admin)):
    r = await _review(rid)
    text = " ".join((body.text or "").split())[:1000]
    if text:
        await db.reviews.update_one({"id": rid}, {"$set": {"reply": {"text": text, "at": _now(), "by": user.get("email", "")}}})
    else:
        await db.reviews.update_one({"id": rid}, {"$unset": {"reply": ""}})
    await audit_log(db, "REVIEW_REPLIED" if text else "REVIEW_REPLY_REMOVED", email=user.get("email", ""), role=user.get("role", ""),
                    meta={"review": rid, "book": r["book_id"]})
    return {"ok": True, "reply": text or None}


@router.delete("/{rid}")
async def adm_delete(rid: str, user: dict = Depends(require_admin)):
    r = await _review(rid)
    await db.reviews.delete_one({"id": rid})
    await refresh_review_stats(r["book_id"])
    await audit_log(db, "REVIEW_DELETED", email=user.get("email", ""), role=user.get("role", ""),
                    meta={"review": rid, "book": r["book_id"], "rating": r.get("rating"), "title": r.get("title", "")[:120],
                          "by_user": r.get("user_name", "")})
    return {"ok": True}


# -------------------------------------------------------------- endorsements ---
_ABBR = {"dr", "mr", "mrs", "ms", "prof", "hon", "sr", "jr", "st", "adv", "retd", "rtd"}


def _cut_attribution(who: str) -> str:
    """'Justice A. K. Sikri, former Judge. More text' -> up to the first real
    sentence end; an initial ("A.") or a title ("Dr.") is not one."""
    for m in re.finditer(r"\.\s+", who):
        before = who[: m.start()].split()[-1:] or [""]
        tok = before[0].strip(",(")
        if len(tok) == 1 and tok.isupper() or tok.lower() in _ABBR:
            continue
        return who[: m.start()]
    return who


def suggest_quotes(description: str) -> list:
    """Quotations found WORD FOR WORD in a book's own description, with the
    attribution that follows them if there is one. Only suggestions: the admin
    confirms each before it shows."""
    # Descriptions come from the Title Master and the old site: HTML tags and
    # entities (&nbsp;) are text here, not markup (seen live, Dec 2026).
    text = re.sub(r"<[^>]+>", " ", html.unescape(description or "")).replace("\xa0", " ")
    out = []
    for m in QUOTE_RE.finditer(text):
        quote = " ".join(m.group(1).split()).strip(" .…")
        who = _cut_attribution(" ".join((m.group(2) or "").split())).strip(" ,.-–—")
        # A name, not a sentence: short, few words. Anything else is left
        # blank for the admin to fill ("Discusses the manner of …" is not a
        # person — seen live on Transfer Pricing in India).
        if len(who) > 80 or len(who.split()) > 12:
            who = ""
        if len(quote) >= 40:
            out.append({"quote": quote, "name": who, "role": ""})
    return out[:5]


@router.get("/endorsements")
async def adm_endorsements():
    rows = []
    async for b in db.books.find({"enabled": {"$ne": False}, "product_type": {"$nin": ["hamper", "pack"]}},
                                 {"_id": 0, "id": 1, "title": 1, "category": 1, "endorsements": 1, "description": 1}):
        have = b.get("endorsements") or []
        sugg = [s for s in suggest_quotes(b.get("description", "")) if s["quote"] not in {e.get("quote") for e in have}]
        if have or sugg:
            rows.append({"book_id": b["id"], "title": b["title"], "category": b.get("category", ""), "endorsements": have, "suggestions": sugg})
    rows.sort(key=lambda r: (not r["endorsements"], r["category"] != "law", r["title"]))
    return {"rows": rows}


class Endorsement(BaseModel):
    quote: str
    name: str
    role: Optional[str] = ""


class EndorsementsBody(BaseModel):
    items: List[Endorsement] = []


@router.put("/endorsements/{book_id}")
async def adm_save_endorsements(book_id: str, body: EndorsementsBody, user: dict = Depends(require_admin)):
    if not await db.books.find_one({"id": book_id}, {"_id": 1}):
        raise HTTPException(status_code=404, detail="Book not found")
    if len(body.items) > MAX_ENDORSEMENTS:
        raise HTTPException(status_code=400, detail=f"At most {MAX_ENDORSEMENTS} endorsements per book.")
    items = []
    for e in body.items:
        q, n, r = " ".join(e.quote.split())[:400], " ".join(e.name.split())[:80], " ".join((e.role or "").split())[:120]
        if len(q) < 10 or len(n) < 2:
            raise HTTPException(status_code=400, detail="Each endorsement needs the quote and the person's name.")
        items.append({"quote": q, "name": n, "role": r})
    await db.books.update_one({"id": book_id}, {"$set": {"endorsements": items}})
    await audit_log(db, "BOOK_ENDORSEMENTS_SAVED", email=user.get("email", ""), role=user.get("role", ""),
                    meta={"book": book_id, "count": len(items), "names": [i["name"] for i in items]})
    return {"ok": True, "endorsements": items}
