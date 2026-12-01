"""Catalogues — downloadable PDFs, kept in step with the books (Dec 2026).

    Public
      GET  /api/catalogues                          switched-on catalogues with a live PDF
      GET  /api/catalogues/{slug}/download          counts, then redirects to the PDF
    Admin — Website → Catalogues ("catalogues" ∈ rbac "pages")
      GET    /api/admin/catalogues                  list
      POST   /api/admin/catalogues                  create {title, kind, ...}
      GET    /api/admin/catalogues/{id}             one, with its books and the last PDF reading
      PUT    /api/admin/catalogues/{id}             title, subtitle, year, sections, on/off, live version
      POST   /api/admin/catalogues/{id}/upload      the designer's PDF -> read + matched to books
      PUT    /api/admin/catalogues/{id}/items       the book list (from the reading, or edited)
      POST   /api/admin/catalogues/{id}/build       generate the PDF in the template (background)
      DELETE /api/admin/catalogues/{id}             super admin
      GET/PUT /api/admin/catalogues/footer          last-page block: address, phones, socials
    Admin — Books ("book-catalogues" ∈ rbac "books")
      GET/PUT /api/admin/book-catalogues/{book_id}  which catalogue(s)/section a book is in

TWO PDFs PER CATALOGUE. `uploaded` is the designer's Illustrator file, kept
as delivered; `generated` is built here from the current book list in the same
template (catalogue_core.build_pdf). `live` says which one customers download.
Adding a book to a catalogue (Admin → Books) marks the catalogue "changed";
the admin presses Rebuild, checks the preview, and switches it live — nothing
reaches customers without that click.

Files live in the normal media storage (features.put_object), under
<app>/catalogues/<id>/. Uploads must be real, script-free PDFs
(uploads_guard.require_safe_pdf) up to 40 MB.
"""
from __future__ import annotations

import asyncio
import io
import logging
import re
import uuid
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

import catalogue_core as cc
from audit import audit_log
from extensions import db, require_admin
from features import APP_NAME, delete_object, get_object, put_object
from uploads_guard import read_limited, require_safe_pdf

log = logging.getLogger(__name__)
public_router = APIRouter(prefix="/api", tags=["catalogues"])
admin_router = APIRouter(prefix="/api/admin/catalogues", tags=["catalogues-admin"], dependencies=[Depends(require_admin)])
book_router = APIRouter(prefix="/api/admin/book-catalogues", tags=["catalogues-admin"], dependencies=[Depends(require_admin)])

MAX_PDF = 40 * 1024 * 1024
KINDS = {"law_tax": "Law & Tax", "academic": "Academic", "general": "Business & General Reading"}
FOOTER_KEY = "catalogue_footer"
FOOTER_DEFAULT = {
    "socials_label": "Follow us on", "socials": ["LinkedIn", "X", "Facebook", "Instagram"],
    "company": "OakBridge Publishing Private Limited",
    "address": "934, Tower-B3, Spaze i-Tech Park, Sector-49, Gurugram, Haryana 122018",
    "contact_line": "Tel.: +91 124 4305970 • E-mail: info@oakbridge.in • www.oakbridge.in",
    "order_label": "To place your order please call",
    "phones": [{"name": "Pankaj Matta", "phone": "9717258718"}, {"name": "Sudhir Chaudhary", "phone": "9990433201"}],
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _slug(s: str) -> str:
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", (s or "").lower())).strip("-")[:60] or "catalogue"


def _url(path: str) -> str:
    return f"/api/files/{path}" if path else ""


async def _cat(cid: str) -> dict:
    c = await db.catalogues.find_one({"id": cid, "deleted": {"$ne": True}}, {"_id": 0})
    if not c:
        raise HTTPException(status_code=404, detail="Catalogue not found")
    return c


async def footer() -> dict:
    d = await db.integrations.find_one({"key": FOOTER_KEY}, {"_id": 0}) or {}
    return {**FOOTER_DEFAULT, **(d.get("value") or {})}


def _thumb(pdf: bytes) -> Optional[bytes]:
    """Page 1 as a small JPEG for the tiles on /catalogues."""
    try:
        import pypdfium2 as pdfium
        img = pdfium.PdfDocument(pdf)[0].render(scale=0.6).to_pil().convert("RGB")
        img.thumbnail((420, 600))
        b = io.BytesIO()
        img.save(b, "JPEG", quality=78)
        return b.getvalue()
    except Exception:  # noqa: BLE001
        return None


def _small_jpeg(raw: bytes, box=(300, 450)) -> Optional[bytes]:
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(raw)).convert("RGB")
        im.thumbnail(box)
        b = io.BytesIO()
        im.save(b, "JPEG", quality=80)
        return b.getvalue()
    except Exception:  # noqa: BLE001
        return None


def _cover_bytes(cover: str) -> Optional[bytes]:
    """A book cover from OUR storage only (no fetching arbitrary URLs)."""
    m = re.match(r"^/api/files/(.+)$", cover or "")
    if not m:
        return None
    try:
        data, _ = get_object(m.group(1))
        return data
    except Exception:  # noqa: BLE001
        return None


# ---------------------------------------------------------------- public ---
@public_router.get("/catalogues")
async def public_list():
    out = []
    async for c in db.catalogues.find({"enabled": True, "deleted": {"$ne": True}}, {"_id": 0}).sort("order", 1):
        f = (c.get(c.get("live") or "uploaded") or {})
        if not f.get("path"):
            continue
        out.append({"slug": c["slug"], "title": c["title"], "subtitle": c.get("subtitle", ""), "year": c.get("year"),
                    "kind": c.get("kind"), "kind_label": KINDS.get(c.get("kind"), ""), "pages": f.get("pages"), "size": f.get("size"),
                    "updated": f.get("at", ""), "thumb": _url(f.get("thumb_path", "")), "books": len(c.get("items") or [])})
    return out


@public_router.get("/catalogues/{slug}/download")
async def public_download(slug: str):
    c = await db.catalogues.find_one({"slug": slug, "enabled": True, "deleted": {"$ne": True}}, {"_id": 0})
    f = (c or {}).get((c or {}).get("live") or "uploaded") or {}
    if not f.get("path"):
        raise HTTPException(status_code=404, detail="Catalogue not found")
    await db.catalogues.update_one({"id": c["id"]}, {"$inc": {"downloads": 1}})
    from emailer import media_url
    return RedirectResponse(media_url(_url(f["path"])), status_code=302)


# ----------------------------------------------------------------- admin ---
class CatBody(BaseModel):
    title: Optional[str] = None
    subtitle: Optional[str] = None
    year: Optional[int] = None
    kind: Optional[str] = None
    sections: Optional[list] = None
    enabled: Optional[bool] = None
    live: Optional[str] = None
    order: Optional[int] = None


def _clean_sections(secs) -> list:
    out, seen = [], set()
    for s in (secs or [])[:8]:
        label = " ".join(str((s or {}).get("label", "")).split())[:30]
        key = _slug((s or {}).get("key") or label or "all")
        if key in seen:
            continue
        seen.add(key)
        out.append({"key": key, "label": label, "style": s.get("style") if s.get("style") in cc.SECTION_STYLES else "amber"})
    return out or [{"key": "all", "label": "", "style": "amber"}]


def _summary(c: dict) -> dict:
    items = c.get("items") or []
    return {k: c.get(k) for k in ("id", "slug", "title", "subtitle", "year", "kind", "sections", "enabled", "live", "order",
                                  "uploaded", "generated", "downloads", "changed_since_build", "build_status", "build_error", "updated_at")} | {
        "kind_label": KINDS.get(c.get("kind"), ""), "book_count": len(items)}


@admin_router.get("")
async def adm_list():
    return {"rows": [_summary(c) async for c in db.catalogues.find({"deleted": {"$ne": True}}, {"_id": 0}).sort("order", 1)],
            "kinds": KINDS}


@admin_router.post("")
async def adm_create(body: CatBody, user: dict = Depends(require_admin)):
    title = " ".join((body.title or "").split())[:80]
    if len(title) < 3:
        raise HTTPException(status_code=400, detail="Give the catalogue a title (e.g. Law & Tax).")
    kind = body.kind if body.kind in KINDS else "general"
    slug, n = _slug(f"{title} {body.year or ''}"), 2
    base = slug
    while await db.catalogues.find_one({"slug": slug}, {"_id": 1}):
        slug, n = f"{base}-{n}", n + 1
    doc = {"id": str(uuid.uuid4()), "slug": slug, "title": title, "subtitle": " ".join((body.subtitle or "").split())[:40],
           "year": body.year or datetime.now().year, "kind": kind,
           "sections": _clean_sections(body.sections) if body.sections else cc.DEFAULT_SECTIONS[kind],
           "items": [], "enabled": False, "live": "uploaded", "order": await db.catalogues.count_documents({}),
           "downloads": 0, "created_at": _now(), "updated_at": _now()}
    await db.catalogues.insert_one(dict(doc))
    await audit_log(db, "CATALOGUE_CREATED", email=user.get("email", ""), role=user.get("role", ""), meta={"id": doc["id"], "title": title})
    return _summary(doc)


@admin_router.get("/footer")
async def adm_footer():
    return await footer()


class FooterBody(BaseModel):
    value: dict


@admin_router.put("/footer")
async def adm_footer_save(body: FooterBody, user: dict = Depends(require_admin)):
    v = body.value or {}
    clean = {k: " ".join(str(v.get(k) or "").split())[:200] for k in ("socials_label", "company", "address", "contact_line", "order_label")}
    clean["socials"] = [" ".join(str(s).split())[:20] for s in (v.get("socials") or [])][:6]
    clean["phones"] = [{"name": " ".join(str(p.get("name") or "").split())[:40], "phone": re.sub(r"[^0-9+ ]", "", str(p.get("phone") or ""))[:16]}
                       for p in (v.get("phones") or []) if isinstance(p, dict)][:4]
    await db.integrations.update_one({"key": FOOTER_KEY}, {"$set": {"key": FOOTER_KEY, "value": clean}}, upsert=True)
    await db.catalogues.update_many({"deleted": {"$ne": True}}, {"$set": {"changed_since_build": True}})
    await audit_log(db, "CATALOGUE_FOOTER_SAVED", email=user.get("email", ""), role=user.get("role", ""), meta={"phones": clean["phones"]})
    return clean


@admin_router.get("/{cid}")
async def adm_get(cid: str):
    c = await _cat(cid)
    ids = [i["book_id"] for i in c.get("items") or []]
    books = {b["id"]: b async for b in db.books.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "title": 1, "author": 1, "price": 1,
                                                                             "original_price": 1, "cover_image": 1, "stock": 1, "enabled": 1})}
    items = [{**i, "book": books.get(i["book_id"])} for i in c.get("items") or []]
    return {**_summary(c), "items": items, "analysis": c.get("analysis")}


@admin_router.put("/{cid}")
async def adm_update(cid: str, body: CatBody, user: dict = Depends(require_admin)):
    await _cat(cid)
    upd = {}
    if body.title is not None:
        upd["title"] = " ".join(body.title.split())[:80] or "Catalogue"
    if body.subtitle is not None:
        upd["subtitle"] = " ".join(body.subtitle.split())[:40]
    if body.year is not None:
        upd["year"] = max(2000, min(int(body.year), 2100))
    if body.kind in KINDS:
        upd["kind"] = body.kind
        cur = await _cat(cid)
        if body.kind != cur.get("kind") and body.sections is None:
            # A new type brings its own sections (Law & Tax has LAW / TAX /
            # LAW SCHOOL; the others one grid). Books keep their place,
            # moved into the new first section where theirs no longer exists.
            secs = cc.DEFAULT_SECTIONS[body.kind]
            keys = {x["key"] for x in secs}
            upd["sections"] = secs
            upd["items"] = [{**i, "section": i.get("section") if i.get("section") in keys else secs[0]["key"]} for i in cur.get("items") or []]
    if body.sections is not None:
        upd["sections"] = _clean_sections(body.sections)
    if body.enabled is not None:
        upd["enabled"] = bool(body.enabled)
    if body.order is not None:
        upd["order"] = int(body.order)
    if body.live is not None:
        if body.live not in ("uploaded", "generated"):
            raise HTTPException(status_code=400, detail="Choose the designer's PDF or the generated one.")
        c = await _cat(cid)
        if not (c.get(body.live) or {}).get("path"):
            raise HTTPException(status_code=409, detail="That version doesn't exist yet — upload or build it first.")
        upd["live"] = body.live
    if any(k in upd for k in ("title", "subtitle", "year", "sections")):
        upd["changed_since_build"] = True
    upd["updated_at"] = _now()
    await db.catalogues.update_one({"id": cid}, {"$set": upd})
    await audit_log(db, "CATALOGUE_UPDATED", email=user.get("email", ""), role=user.get("role", ""), meta={"id": cid, **{k: v for k, v in upd.items() if k != "sections"}})
    return _summary(await _cat(cid))


async def _books_for_matching() -> list:
    return await db.books.find({"product_type": {"$nin": ["hamper"]}},
                               {"_id": 0, "id": 1, "title": 1, "author": 1, "price": 1, "original_price": 1, "cover_image": 1}).to_list(5000)


async def _read_and_store(c: dict, data: bytes, user: dict, store_file: bool, filename: str = "") -> dict:
    """Read the PDF, match every tile to a book, keep tile thumbnails; with
    store_file, also keep the PDF itself as the designer's version."""
    cid = c["id"]
    labels = [s.get("label") for s in c.get("sections") or [] if s.get("label")]
    try:
        read = await asyncio.to_thread(cc.read_tiles, data, labels, True)
    except Exception as e:  # noqa: BLE001
        log.warning("catalogue read failed: %s", e)
        raise HTTPException(status_code=400, detail="This PDF couldn't be read. Export it again from Illustrator as a standard PDF.")
    books = await _books_for_matching()
    hashes: dict = {}

    def cover_hash(b):
        if b["id"] not in hashes:
            raw = _cover_bytes(b.get("cover_image") or "")
            try:
                from PIL import Image
                hashes[b["id"]] = cc.dhash(Image.open(io.BytesIO(raw))) if raw else None
            except Exception:  # noqa: BLE001
                hashes[b["id"]] = None
        return hashes[b["id"]]

    matches = await asyncio.to_thread(cc.match_tiles, read["tiles"], books, cover_hash)
    by_label = {(s.get("label") or "").upper(): s["key"] for s in c.get("sections") or []}
    base = f"{APP_NAME}/catalogues/{cid}"
    upd: dict = {}
    if store_file:
        stored = await asyncio.to_thread(put_object, f"{base}/{c['slug']}-designer.pdf", data, "application/pdf")
        thumb = await asyncio.to_thread(_thumb, data)
        thumb_path = (await asyncio.to_thread(put_object, f"{base}/cover-designer.jpg", thumb, "image/jpeg"))["path"] if thumb else ""
        upd["uploaded"] = {"path": stored["path"], "size": len(data), "pages": read["pages"], "at": _now(), "by": user.get("email", ""),
                           "filename": (filename or "")[:120], "thumb_path": thumb_path}
    tiles = []
    for i, (t, m) in enumerate(zip(read["tiles"], matches)):
        tp = ""
        if t.get("image") is not None:
            b = io.BytesIO()
            try:
                t["image"].save(b, "JPEG", quality=75)
                tp = (await asyncio.to_thread(put_object, f"{base}/tiles/{i}.jpg", b.getvalue(), "image/jpeg"))["path"]
            except Exception:  # noqa: BLE001
                tp = ""
        tiles.append({"i": i, "page": t["page"], "authors": t["authors"], "price": t["price"], "note": t["note"],
                      "section": by_label.get((t.get("section") or "").upper(), (c.get("sections") or [{"key": "all"}])[0]["key"]),
                      "thumb": _url(tp), **m})
    counts = {k: sum(1 for t in tiles if t["status"] == k) for k in ("matched", "unsure", "missing")}
    upd.update({"analysis": {"at": _now(), "tiles": tiles, "counts": counts}, "updated_at": _now()})
    await db.catalogues.update_one({"id": cid}, {"$set": upd})
    await audit_log(db, "CATALOGUE_UPLOADED" if store_file else "CATALOGUE_REREAD", email=user.get("email", ""), role=user.get("role", ""),
                    meta={"id": cid, "pages": read["pages"], "tiles": len(tiles), **counts})
    return {"ok": True, "pages": read["pages"], "tiles": len(tiles), "counts": counts}


@admin_router.post("/{cid}/upload")
async def adm_upload(cid: str, file: UploadFile = File(...), user: dict = Depends(require_admin)):
    c = await _cat(cid)
    data = await read_limited(file, MAX_PDF, "Catalogue")
    require_safe_pdf(data, "Catalogue")
    return await _read_and_store(c, data, user, True, file.filename or "")


@admin_router.post("/{cid}/reread")
async def adm_reread(cid: str, user: dict = Depends(require_admin)):
    """Read the already-uploaded PDF again — after the type/sections change,
    or when matching improves — without uploading it again."""
    c = await _cat(cid)
    path = (c.get("uploaded") or {}).get("path")
    if not path:
        raise HTTPException(status_code=409, detail="Upload the designer's PDF first.")
    data, _ = await asyncio.to_thread(get_object, path)
    return await _read_and_store(c, data, user, False)


class Item(BaseModel):
    book_id: str
    section: Optional[str] = ""
    note: Optional[str] = ""


class ItemsBody(BaseModel):
    items: List[Item]


@admin_router.put("/{cid}/items")
async def adm_items(cid: str, body: ItemsBody, user: dict = Depends(require_admin)):
    c = await _cat(cid)
    keys = {s["key"] for s in c.get("sections") or []} or {"all"}
    first = (c.get("sections") or [{"key": "all"}])[0]["key"]
    ids = [i.book_id for i in body.items]
    have = {b["id"] async for b in db.books.find({"id": {"$in": ids}}, {"_id": 0, "id": 1})}
    if set(ids) - have:
        raise HTTPException(status_code=400, detail="One of the books doesn't exist any more — remove it and save again.")
    seen, items = set(), []
    for i in body.items[:400]:
        if i.book_id in seen:
            continue
        seen.add(i.book_id)
        items.append({"book_id": i.book_id, "section": i.section if i.section in keys else first, "note": " ".join((i.note or "").split())[:40]})
    await db.catalogues.update_one({"id": cid}, {"$set": {"items": items, "changed_since_build": True, "updated_at": _now()}})
    await audit_log(db, "CATALOGUE_BOOKS_SAVED", email=user.get("email", ""), role=user.get("role", ""), meta={"id": cid, "books": len(items)})
    return {"ok": True, "books": len(items)}


async def _build(cid: str, by: str) -> None:
    try:
        c = await _cat(cid)
        ids = [i["book_id"] for i in c.get("items") or []]
        books = {b["id"]: b async for b in db.books.find({"id": {"$in": ids}}, {"_id": 0})}
        items = [{"section": i.get("section"), "note": i.get("note", ""), "book": books[i["book_id"]]}
                 for i in c.get("items") or [] if i["book_id"] in books]
        f = await footer()
        logo = None
        try:
            with open(f"{cc.ASSETS}/invoice_logo.jpg", "rb") as fh:
                logo = fh.read()
        except OSError:
            pass
        cache: dict = {}

        def load(cover):
            if cover not in cache:
                raw = _cover_bytes(cover)
                cache[cover] = _small_jpeg(raw) if raw else None
            return cache[cover]

        pdf = await asyncio.to_thread(cc.build_pdf, c, items, f, load, logo)
        import pypdfium2 as pdfium
        pages = len(pdfium.PdfDocument(pdf))
        base = f"{APP_NAME}/catalogues/{cid}"
        version = int(((c.get("generated") or {}).get("version") or 0)) + 1
        stored = await asyncio.to_thread(put_object, f"{base}/{c['slug']}-v{version}.pdf", pdf, "application/pdf")
        thumb = await asyncio.to_thread(_thumb, pdf)
        tp = (await asyncio.to_thread(put_object, f"{base}/cover-v{version}.jpg", thumb, "image/jpeg"))["path"] if thumb else ""
        old = (c.get("generated") or {}).get("path")
        await db.catalogues.update_one({"id": cid}, {"$set": {
            "generated": {"path": stored["path"], "size": len(pdf), "pages": pages, "at": _now(), "by": by, "version": version,
                          "thumb_path": tp, "books": len(items)},
            "build_status": "ready", "build_error": "", "changed_since_build": False}})
        if old and old != stored["path"]:
            await asyncio.to_thread(delete_object, old)
    except Exception as e:  # noqa: BLE001
        log.exception("catalogue build failed for %s", cid)
        await db.catalogues.update_one({"id": cid}, {"$set": {"build_status": "failed", "build_error": str(e)[:200]}})


@admin_router.post("/{cid}/build")
async def adm_build(cid: str, background: BackgroundTasks, user: dict = Depends(require_admin)):
    c = await _cat(cid)
    if not c.get("items"):
        raise HTTPException(status_code=409, detail="Add books to the catalogue first.")
    if c.get("build_status") == "building":
        raise HTTPException(status_code=409, detail="Already building — it takes under a minute.")
    await db.catalogues.update_one({"id": cid}, {"$set": {"build_status": "building", "build_error": ""}})
    background.add_task(_build, cid, user.get("email", ""))
    await audit_log(db, "CATALOGUE_BUILD", email=user.get("email", ""), role=user.get("role", ""), meta={"id": cid, "books": len(c["items"])})
    return {"ok": True, "status": "building"}


@admin_router.delete("/{cid}")
async def adm_delete(cid: str, user: dict = Depends(require_admin)):
    c = await _cat(cid)
    await db.catalogues.update_one({"id": cid}, {"$set": {"deleted": True, "enabled": False, "deleted_at": _now(), "deleted_by": user.get("email", "")}})
    for v in ("uploaded", "generated"):
        for k in ("path", "thumb_path"):
            p = (c.get(v) or {}).get(k)
            if p:
                await asyncio.to_thread(delete_object, p)
    await audit_log(db, "CATALOGUE_DELETED", email=user.get("email", ""), role=user.get("role", ""), meta={"id": cid, "title": c.get("title")})
    return {"ok": True}


# ----------------------------------------------------------------- books ---
DEFAULT_SECTION_BY_CATEGORY = {"law": ("law_tax", "law"), "tax": ("law_tax", "tax"), "academic": ("academic", None),
                               "bgr": ("general", None), "coffee-table": ("general", None)}


@book_router.get("/{book_id}")
async def book_catalogues(book_id: str, category: str = ""):
    # A new book (no id yet) sends its category so the suggestion still works.
    b = await db.books.find_one({"id": book_id}, {"_id": 0, "category": 1}) or {}
    sug = DEFAULT_SECTION_BY_CATEGORY.get(b.get("category") or category or "")
    out = []
    async for c in db.catalogues.find({"deleted": {"$ne": True}}, {"_id": 0}).sort("order", 1):
        mine = next((i for i in c.get("items") or [] if i["book_id"] == book_id), None)
        secs = c.get("sections") or [{"key": "all", "label": ""}]
        suggested = (sug and c.get("kind") == sug[0])
        out.append({"id": c["id"], "title": c["title"], "year": c.get("year"), "sections": secs, "in": bool(mine),
                    "section": (mine or {}).get("section") or (sug[1] if suggested and sug[1] else secs[0]["key"]),
                    "suggested": bool(suggested)})
    return {"rows": out}


class Membership(BaseModel):
    catalogue_id: str
    section: Optional[str] = ""
    include: bool


class MembershipBody(BaseModel):
    entries: List[Membership]


@book_router.put("/{book_id}")
async def book_catalogues_save(book_id: str, body: MembershipBody, user: dict = Depends(require_admin)):
    if not await db.books.find_one({"id": book_id}, {"_id": 1}):
        raise HTTPException(status_code=404, detail="Book not found")
    changed = []
    for e in body.entries:
        c = await db.catalogues.find_one({"id": e.catalogue_id, "deleted": {"$ne": True}}, {"_id": 0})
        if not c:
            continue
        items = list(c.get("items") or [])
        keys = [s["key"] for s in c.get("sections") or []] or ["all"]
        sec = e.section if e.section in keys else keys[0]
        cur = next((i for i in items if i["book_id"] == book_id), None)
        if e.include and not cur:
            # Placed at the end of its section, before the next section's books.
            last = max((n for n, i in enumerate(items) if i.get("section") == sec), default=None)
            entry = {"book_id": book_id, "section": sec, "note": ""}
            items.insert(last + 1 if last is not None else len(items), entry)
        elif e.include and cur and cur.get("section") != sec:
            cur["section"] = sec
        elif not e.include and cur:
            items = [i for i in items if i["book_id"] != book_id]
        else:
            continue
        await db.catalogues.update_one({"id": c["id"]}, {"$set": {"items": items, "changed_since_build": True, "updated_at": _now()}})
        changed.append(c["title"])
    if changed:
        await audit_log(db, "BOOK_CATALOGUES_SAVED", email=user.get("email", ""), role=user.get("role", ""), meta={"book": book_id, "catalogues": changed})
    return {"ok": True, "changed": changed}
