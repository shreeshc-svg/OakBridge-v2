"""More than one page per warehouse document (Dec 2026).

    POST /api/warehouse/docs/{doc_id}/pages      a photo / PDF of the NEXT page

The case: a printer's bill or a sale invoice runs to two or three pages, and a
courier label sheet can be several sheets — one photo was all the phone could
take, so the rest of the books (or parcels) had to be typed by hand, or a
second document was made and the office had to stitch them together.

Now the first page makes the document as before (warehouse._create_doc), and
each further page is read the same way and ADDED to that same draft:
  * bill / invoice: its book lines are appended, numbered on from the last;
    the invoice number, party and GSTIN are filled from it only if page 1
    didn't have them (page 1 wins — it's the one with the header).
  * courier sheet: its parcels are appended, numbered on from the last; the
    "labels seen" count adds up, so a label lost on page 2 is still caught.
Each page's file is kept (doc.pages, page 1 stays in doc.file_path) and can
be opened from the phone and from Admin (…/file?page=N).

Rules: only a DRAFT (nothing confirmed can change under it), only the person
who started it or the office's job on the phone, at most 10 pages, and the
same photo can't be added twice (it would double every line).
Kept in its own module so warehouse.py changes stay small.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

import warehouse as wh
from audit import audit_log
from extensions import db
from features import APP_NAME, put_object
from uploads_guard import is_pdf, read_limited, require_safe_pdf, sniff_image

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/warehouse", tags=["warehouse"])
MAX_PAGES = 10


def page_count(doc: dict) -> int:
    return (1 if doc.get("file_path") else 0) + len(doc.get("pages") or [])


def merge_lines(existing: list, new: list) -> list:
    """Append a page's suggested lines, numbered on from the last."""
    start = max([int(ln.get("line_no") or 0) for ln in existing] or [0])
    out = []
    for i, ln in enumerate(new, start=1):
        out.append({**ln, "line_no": start + i, "page": None})
    return out


def merge_parcels(existing: list, new: list) -> list:
    start = max([int(p.get("no") or 0) for p in existing] or [0])
    return [{**p, "no": start + i} for i, p in enumerate(new, start=1)]


@router.post("/docs/{doc_id}/pages")
async def add_page(doc_id: str, file: UploadFile = File(...), user: dict = Depends(wh.require_warehouse)):
    doc = await db.warehouse_docs.find_one({"id": doc_id}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    if doc.get("status") != "draft" or doc.get("archived"):
        raise HTTPException(status_code=409, detail="Pages can only be added before the document is confirmed.")
    if doc.get("created_by") != user.get("email") and not doc.get("from_office") and user.get("role") not in ("admin", "superadmin"):
        raise HTTPException(status_code=403, detail="Only the person who started this document can add pages to it.")
    if page_count(doc) >= MAX_PAGES:
        raise HTTPException(status_code=400, detail=f"At most {MAX_PAGES} pages per document — start a new one for the rest.")

    data = await read_limited(file, wh.MAX_FILE, "File")
    kind = "pdf" if is_pdf(data) else ("image" if sniff_image(data) in ("jpg", "png", "webp") else None)
    if not kind:
        raise HTTPException(status_code=400, detail="Send a PDF or a photo (JPG/PNG).")
    if kind == "pdf":
        require_safe_pdf(data, "This PDF", allow_encrypted=True)
    sha = hashlib.sha256(data).hexdigest()
    if sha == doc.get("sha256") or any(p.get("sha256") == sha for p in doc.get("pages") or []):
        raise HTTPException(status_code=409, detail="This page is already added — take a photo of the next page.")

    direction = doc["direction"]
    n = page_count(doc) + 1
    ext = "pdf" if kind == "pdf" else sniff_image(data)
    started = wh._now()
    path = f"{APP_NAME}/warehouse/{started:%Y/%m}/{doc_id}-p{n}.{ext}"
    await asyncio.to_thread(put_object, path, data, "application/pdf" if kind == "pdf" else f"image/{ext}")
    page = {"n": n, "path": path, "type": kind, "sha256": sha, "at": started.isoformat(), "by": user.get("email", "")}

    upd: dict = {}
    added = 0
    note = ""
    try:
        res = await wh.read_document(data, kind, direction, await wh._catalogue() if direction == "courier" else None)
        text = res.get("text", "")
        if direction == "courier":
            new = merge_parcels(doc.get("parcels") or [], await wh._suggest_parcels(res["parcels"]))
            upd["parcels"] = (doc.get("parcels") or []) + new
            upd["read_lines"] = [ln for p in upd["parcels"] for ln in p["lines"]]
            upd["labels_seen"] = int(doc.get("labels_seen") or 0) + int(wh.core.count_labels(text) or 0)
            added = len(new)
            if not new:
                note = "No parcels could be read on this page — enter them by hand."
        else:
            rows = await wh._suggest(res["rows"], await wh._catalogue())
            new = merge_lines(doc.get("read_lines") or [], rows)
            for ln in new:
                ln["page"] = n
            upd["read_lines"] = (doc.get("read_lines") or []) + new
            hdr = wh.core.header_fields(text, direction)
            for k in ("doc_number", "party_name", "party_gstin"):
                if hdr.get(k) and not doc.get(k):
                    upd[k] = hdr[k]
            added = len(new)
            if not new:
                note = "No book lines could be read on this page — enter them by hand."
        upd["read_text"] = (doc.get("read_text") or "") + f"\n\n--- page {n} ---\n" + wh.core.masked_text(text, 8000)
        if added:
            upd["error"] = ""
    except Exception as e:  # noqa: BLE001 — the photo is kept; he types the lines
        log.warning("warehouse page read failed: %s", e)
        note = "Could not read this page automatically — enter its lines by hand."
        page["read_error"] = str(e)[:300]
    page["added"] = added
    res = await db.warehouse_docs.update_one({"id": doc_id, "status": "draft"}, {"$set": upd, "$push": {"pages": page}})
    if res.modified_count != 1:
        raise HTTPException(status_code=409, detail="This document has just changed — refresh.")
    await audit_log(db, "WAREHOUSE_PAGE_ADDED", email=user.get("email", ""), role=user.get("role", ""),
                    meta={"doc": doc_id, "page": n, "added": added, "direction": direction})
    fresh = await db.warehouse_docs.find_one({"id": doc_id}, {"_id": 0, "read_text": 0})
    return {"doc": fresh, "page": n, "added": added, "note": note}
