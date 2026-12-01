"""Reading lists — subject and audience landing pages (Dec 2026).

    Public
      GET  /api/reading-lists                 the switched-on lists (index, links)
      GET  /api/reading-lists/{slug}          one list with its books, buyable first
      GET  /api/books/{book_id}/reading-lists lists a book is on ("Featured in")
    Admin (Website → Reading lists; the Pages permission via "reading-lists")
      GET    /api/admin/reading-lists
      PUT    /api/admin/reading-lists/{slug}  create or update
      DELETE /api/admin/reading-lists/{slug}  super admin

Each list is a page Google can rank and a paid ad can land on —
/reading-lists/<slug>, prerendered (scripts/prerender.js) and in the sitemap
(server.sitemap). Books are hand-picked, in the admin's order; at read time
the ones a reader can buy now come first and sold-out titles last, so a page
never opens on a dead end.

The four starter lists are seeded once (ensure_seed, idempotent — an admin's
edits are never overwritten). Their intros say only what the books' own
descriptions say.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from audit import audit_log
from extensions import db, require_admin

public_router = APIRouter(prefix="/api", tags=["reading-lists"])
admin_router = APIRouter(prefix="/api/admin/reading-lists", tags=["reading-lists-admin"], dependencies=[Depends(require_admin)])

SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MAX_BOOKS = 40
CARD = {"_id": 0}   # the full book, like the bookstore grid (BookCard reads many fields)

SEED = [
    {"slug": "in-house-counsel", "title": "In-house counsel", "heading": "Books for in-house counsel",
     "intro": "For legal teams inside companies: corporate law at a glance, data protection and technology compliance, "
              "contract drafting, and the regulators you deal with most.",
     "book_ids": ["1e03e80a-3faa-403a-a342-0e8e3cdeb7be", "1418edcd-1d96-4722-aa74-4529c7c50d7f", "c3e3e8a8-9f73-4198-ac8f-6ddfa6f58e88",
                  "e96b23e1-fa14-43a5-9d09-8704fd61c6cc", "3d63c4ccbcf943f1af78d3069ec2841a", "beaae48fdf1a43ab82654ba4137046bf",
                  "90720c92-9d24-4cd6-a748-d25c548fdf15", "d2fb8f8c-5a1a-495e-9320-e0a875a0f4ae", "e70158aa91354b2d98cb5b54865ac7e5"]},
    {"slug": "dpdp-data-protection", "title": "DPDP and data protection", "heading": "DPDP Act and data protection",
     "intro": "Books for complying with the Digital Personal Data Protection Act, 2023 — a full commentary and a practical guide — "
              "with technology regulation, AI and intellectual property, and software protection.",
     "book_ids": ["bb185564e7ae48b09ce48fa92169b8e3", "c3e3e8a8-9f73-4198-ac8f-6ddfa6f58e88", "e96b23e1-fa14-43a5-9d09-8704fd61c6cc",
                  "8eb809eb93534a6bbca5c7f3bd7fa753", "642eaddf8d4546f6999a9577def5c7da", "07ba90c2-953a-45e4-aa31-674e7a65986e"]},
    {"slug": "commercial-contracts", "title": "Commercial contracts", "heading": "Commercial contracts, drafting and disputes",
     "intro": "Draft better contracts and resolve disputes: drafting guides, construction contracts and claims, "
              "and mediation and arbitration, by practitioners.",
     "book_ids": ["3d63c4ccbcf943f1af78d3069ec2841a", "beaae48fdf1a43ab82654ba4137046bf", "bee863ca-f5f0-442d-9936-adcae3078aaf",
                  "0eafe1db-0ba0-41cb-a540-60e348e39070", "1403aa16-cd1c-4759-b9b1-f99e69d4b4b8", "6961c550059549f8a49be8313550720f",
                  "050f7f50ad1a421b83f2b0be5574e2c8", "e20d4254c522416890df047c65e9451d", "0750144f26274799a4084188b0204bdc"]},
    {"slug": "uppsc-mains", "title": "UPPSC Mains", "heading": "UPPSC Mains: General Studies",
     "intro": "For the UPPSC Combined State/Upper Subordinate (Mains) examination on the new syllabus: General Studies papers, "
              "mock tests and previous years' papers.",
     "book_ids": ["2c62049c-b2a7-48b9-b2d0-1450d4925a86", "1d947cee-55c7-40f6-aec7-00761c1cd321", "f63ee07e6a2a44cfab5780f8c6a9e134",
                  "9fe482ca-83c2-46a1-8f6a-88d8db3bd35b", "0bc090ce-f6c5-4ded-ba9b-6b900af02117", "cad57411-6a05-42fc-a7e2-38d757fe5f9a",
                  "9acc90f1-247b-4f7d-b730-88cb0888b768"]},
]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def buyable(b: dict) -> bool:
    return (isinstance(b.get("stock"), (int, float)) and b["stock"] > 0) or bool(b.get("coming_soon")) or bool(b.get("pod"))


def order_books(ids: list, docs: list) -> list:
    """The admin's order, books a reader can buy first (stable within each)."""
    by = {d["id"]: d for d in docs}
    picked = [by[i] for i in ids if i in by]
    return [b for b in picked if buyable(b)] + [b for b in picked if not buyable(b)]


_seeded = False


async def ensure_seed() -> int:
    """Create any starter list that doesn't exist yet. Never edits one that
    does. Once per process: after the first call it costs nothing."""
    global _seeded
    if _seeded:
        return 0
    n = 0
    for i, s in enumerate(SEED):
        res = await db.reading_lists.update_one({"slug": s["slug"]}, {"$setOnInsert": {**s, "enabled": True, "order": i, "seo_title": "",
                                                                                       "seo_description": "", "created_at": _now(),
                                                                                       "updated_at": _now(), "seeded": True}}, upsert=True)
        n += 1 if res.upserted_id is not None else 0
    _seeded = True
    return n


@public_router.get("/reading-lists")
async def lists_index():
    """Tiles for /reading-lists: each list with up to 4 covers (books a reader
    can buy first) and the lowest price — "from ₹316" — so the index sells
    the shelf instead of just naming it (Dec 2026 redesign)."""
    await ensure_seed()
    lists = await db.reading_lists.find({"enabled": True, "deleted": {"$ne": True}}, {"_id": 0}).sort("order", 1).to_list(100)
    ids = list({i for r in lists for i in (r.get("book_ids") or [])})
    docs = await db.books.find({"id": {"$in": ids}, "enabled": {"$ne": False}},
                               {"_id": 0, "id": 1, "title": 1, "cover_image": 1, "price": 1, "stock": 1, "coming_soon": 1, "pod": 1}).to_list(len(ids) or 1)
    out = []
    for r in lists:
        books = order_books(r.get("book_ids") or [], docs)
        prices = [float(b["price"]) for b in books if buyable(b) and isinstance(b.get("price"), (int, float)) and b["price"] > 0]
        out.append({k: r.get(k) for k in ("slug", "title", "heading", "intro")} | {
            "count": len(books),
            "covers": [{"id": b["id"], "title": b.get("title", ""), "cover": b["cover_image"]} for b in books if b.get("cover_image")][:4],
            "from_price": min(prices) if prices else None})
    return out


@public_router.get("/reading-lists/{slug}")
async def list_detail(slug: str):
    await ensure_seed()
    r = await db.reading_lists.find_one({"slug": slug, "enabled": True}, {"_id": 0})
    if not r:
        raise HTTPException(status_code=404, detail="Reading list not found")
    ids = r.get("book_ids") or []
    docs = await db.books.find({"id": {"$in": ids}, "enabled": {"$ne": False}}, CARD).to_list(len(ids) or 1)
    try:
        from server import _decorate_book  # the bookstore's own card shaping
        docs = [_decorate_book(d) for d in docs]
    except Exception:  # noqa: BLE001 — plain docs still render
        pass
    return {**{k: r.get(k) for k in ("slug", "title", "heading", "intro", "seo_title", "seo_description")}, "books": order_books(ids, docs)}


@public_router.get("/books/{book_id}/reading-lists")
async def lists_for_book(book_id: str):
    return [{"slug": r["slug"], "title": r["title"]} async for r in
            db.reading_lists.find({"enabled": True, "book_ids": book_id}, {"_id": 0, "slug": 1, "title": 1}).sort("order", 1)]


class ListBody(BaseModel):
    title: str
    heading: Optional[str] = ""
    intro: Optional[str] = ""
    book_ids: List[str] = []
    enabled: bool = True
    order: Optional[int] = None
    seo_title: Optional[str] = ""
    seo_description: Optional[str] = ""


@admin_router.get("")
async def adm_lists():
    await ensure_seed()
    return {"rows": await db.reading_lists.find({"deleted": {"$ne": True}}, {"_id": 0}).sort("order", 1).to_list(200)}


@admin_router.put("/{slug}")
async def adm_save(slug: str, body: ListBody, user: dict = Depends(require_admin)):
    if not SLUG_RE.match(slug) or len(slug) > 60:
        raise HTTPException(status_code=400, detail="The address may use lower-case letters, numbers and hyphens (e.g. in-house-counsel).")
    title = " ".join((body.title or "").split())[:80]
    if len(title) < 3:
        raise HTTPException(status_code=400, detail="Give the list a title.")
    ids = [i for i in dict.fromkeys(body.book_ids or []) if i][:MAX_BOOKS]
    have = {b["id"] async for b in db.books.find({"id": {"$in": ids}}, {"_id": 0, "id": 1})}
    if set(ids) - have:
        raise HTTPException(status_code=400, detail="One of the books doesn't exist any more — remove it and save again.")
    prev = await db.reading_lists.find_one({"slug": slug}, {"_id": 0, "order": 1})
    order = body.order if body.order is not None else (prev or {}).get("order", await db.reading_lists.count_documents({}))
    doc = {"slug": slug, "title": title, "heading": " ".join((body.heading or "").split())[:120] or title,
           "intro": " ".join((body.intro or "").split())[:600], "book_ids": ids, "enabled": bool(body.enabled), "order": int(order),
           "seo_title": " ".join((body.seo_title or "").split())[:70], "seo_description": " ".join((body.seo_description or "").split())[:160],
           "updated_at": _now(), "updated_by": user.get("email", ""), "deleted": False}
    await db.reading_lists.update_one({"slug": slug}, {"$set": doc, "$setOnInsert": {"created_at": _now()}}, upsert=True)
    await audit_log(db, "READING_LIST_SAVED", email=user.get("email", ""), role=user.get("role", ""),
                    meta={"slug": slug, "books": len(ids), "enabled": doc["enabled"]})
    return {"ok": True, "list": doc}


@admin_router.delete("/{slug}")
async def adm_delete(slug: str, user: dict = Depends(require_admin)):
    # Kept as a marker (not erased) so ensure_seed never brings a deliberately
    # deleted starter back; the page 404s like any switched-off list.
    res = await db.reading_lists.update_one({"slug": slug, "deleted": {"$ne": True}}, {"$set": {"deleted": True, "enabled": False, "deleted_at": _now()}})
    if not res.modified_count:
        raise HTTPException(status_code=404, detail="Reading list not found")
    await audit_log(db, "READING_LIST_DELETED", email=user.get("email", ""), role=user.get("role", ""), meta={"slug": slug})
    return {"ok": True}
