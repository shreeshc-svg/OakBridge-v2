"""
In-house warehouse system — Phase 1 (trial).

WHAT IT DOES
A phone screen (/warehouse) for the warehouse person and an admin view
(/admin/warehouse). Every copy that enters or leaves the warehouse becomes a
stock MOVEMENT; a book's warehouse count (`books.wh_stock`) is the running
total of its movements.

  in   printer bills — photographed, read by AWS Textract (title + quantity;
       these bills carry no ISBN), matched to the catalogue, confirmed by him.
  out  Tally invoices — PDF text read directly (ISBN on every line), packed
       into a carton by scanning, then confirmed. A photo of one goes through
       Textract instead. Consignee matching an author => "Author copy".
  any  single movements by ISBN (returns, damaged, samples, corrections), and
       every line can be typed by hand — automation is never the only way.
  web  paid website orders write their own movement (payments.py), so the
       warehouse count tracks website sales too.

TRIAL FIRST (state.mode)
  trial  movements change `wh_stock` only. Website stock (`books.stock`) stays
         with the Google-sheet sync. Admin compares the two daily.
  live   movements change both; the sheet sync stands down (inventory_sync.py);
         stock arriving for a pre-order releases it as a normal listed book.
Going live is a superadmin action that copies the warehouse counts onto the
website in one step, after the comparison shows they agree.

MEASURED, NOT TRUSTED
Every document keeps what the system READ and what the person CONFIRMED; the
difference is scored per line (warehouse_core.score_corrections) and shown as
accuracy by document type and supplier. Confirmed documents can be marked as
test cases and re-read later to check a parser change helps rather than hurts.
Practice mode runs the whole flow without moving stock.

Files (bill photos, invoice PDFs — the latter carry bank details) go to the
PRIVATE bucket under oakbridge/warehouse/ and are served only through
authenticated endpoints here; features.py treats that segment as private.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import logging
import os
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

import rbac
import order_stock
import warehouse_core as core
from audit import audit_log
from extensions import _notify_back_in_stock, db, get_current_user, require_admin, require_superadmin
from features import APP_NAME, delete_object, get_object, put_object
from uploads_guard import is_pdf, read_limited, require_safe_pdf, sniff_image

log = logging.getLogger(__name__)

MAX_FILE = 15 * 1024 * 1024
STATE_KEY = "warehouse"
UNDO_HOURS = 24
# Documents whose stock change stands (or, for a carton awaiting approval, is
# already taken off): uploading the same file/number again is a duplicate.
LIVE_STATUSES = ["confirmed", "awaiting_approval"]
# ...plus a carton sent back to be repacked: it is still that invoice's carton,
# and the way forward is "Pack again", not a second copy of the invoice.
TAKEN_STATUSES = LIVE_STATUSES + ["sent_back"]
TEXTRACT_REGION = os.environ.get("TEXTRACT_REGION") or os.environ.get("S3_REGION") or "us-east-1"

NOT_COUNTED = ("hamper", "pack")
# Courier-sheet parcel types -> the movement reason they deduct as (website
# orders deduct nothing: their copies came off when the customer paid).
COURIER_DEDUCT = {"dealer_order": "sale_offline", "author_copy": "author_copy", "free_copy": "sample"}
COURIER_KINDS = set(COURIER_DEDUCT) | {"website_order", "skip"}
IN_REASONS = {"printer", "return", "correction_in", "opening"}
# "short_cancelled" (warehouse_shortship.py): copies a website order paid for
# but that were never sent and won't be — back into stock. Written only there.
OUT_REASONS = {"damaged", "sample", "author_copy", "sale_offline", "correction_out", "amazon_fba", "amazon_vendor_po", "office"}
# Cartons can go to a dealer, an author, Amazon's FBA warehouse (our own stock,
# moved to Amazon) or Amazon Retail against a Vendor Central purchase order
# (a sale). Kept apart so reports never mix Amazon with dealer sales.
# "office" (Nov 2026): copies the office asks for (for meetings, events,
# authors visiting, the display shelf). Still company copies, but no longer in
# the warehouse, so they leave its count like any carton — and are reported
# apart from sales.
CARTON_KINDS = ("sale_offline", "author_copy", "amazon_fba", "amazon_vendor_po", "office")


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ------------------------------------------------------------------ auth ---
async def require_warehouse(user: dict = Depends(get_current_user)) -> dict:
    """The phone screen: anyone whose role or section list grants "warehouse"."""
    if user.get("role") not in rbac.ADMIN_ROLES or "warehouse" not in rbac.effective_sections(user):
        raise HTTPException(status_code=403, detail="Warehouse access required")
    return user


# ----------------------------------------------------------------- state ---
async def get_state() -> dict:
    doc = await db.integrations.find_one({"key": STATE_KEY}, {"_id": 0}) or {}
    return {
        "mode": doc.get("mode") if doc.get("mode") in ("trial", "live") else "off",
        "started_at": doc.get("started_at"),
        "live_at": doc.get("live_at"),
    }


async def warehouse_is_master() -> bool:
    """True once live: the Google-sheet sync must not write stock any more."""
    return (await get_state())["mode"] == "live"


# ------------------------------------------------------------- movements ---
async def _apply(book_id: str, qty: int, reason: str, *, actor: dict, doc_id: str = "",
                 party: str = "", note: str = "", touch_stock: Optional[bool] = None) -> dict:
    """Write one movement and move the counts. qty is signed (+in, -out)."""
    state = await get_state()
    if state["mode"] == "off":
        raise HTTPException(status_code=409, detail="The warehouse trial has not been started yet (Admin → Warehouse).")
    book = await db.books.find_one(
        {"id": book_id}, {"_id": 0, "id": 1, "isbn": 1, "title": 1, "stock": 1, "coming_soon": 1})
    if not book:
        raise HTTPException(status_code=404, detail="Book not found")
    live = state["mode"] == "live"
    touch = live if touch_stock is None else (touch_stock and live)
    inc = {"wh_stock": qty}
    if touch:
        inc["stock"] = qty
    await db.books.update_one({"id": book_id}, {"$inc": inc})
    released = False
    filled = {"filled": [], "copies": 0}
    if touch and qty > 0:
        fresh = await db.books.find_one({"id": book_id}, {"_id": 0})
        # Copies have arrived: a pre-order becomes an ordinary listed book,
        # the same rule the sheet sync applies (inventory_sync.py).
        if fresh.get("coming_soon"):
            await db.books.update_one({"id": book_id}, {"$set": {"coming_soon": False}})
            released = True
        # Paid pre-orders and backorders get these copies first; only what is
        # left goes on sale (order_stock.fill_waiting_orders). The warehouse
        # count already took them off when those orders were paid.
        filled = await order_stock.fill_waiting_orders(db, book_id, by=actor.get("email", "") or "warehouse")
        if filled["copies"]:
            fresh = await db.books.find_one({"id": book_id}, {"_id": 0})
        if int(fresh.get("stock") or 0) > 0 and (int(book.get("stock") or 0) <= 0 or released):
            await _notify_back_in_stock(fresh)
    mv = {
        "id": str(uuid.uuid4()), "at": _now().isoformat(), "book_id": book_id,
        "isbn": book.get("isbn", ""), "title": (book.get("title") or "")[:120],
        "qty": qty, "reason": reason, "doc_id": doc_id, "party": party[:120], "note": note[:300],
        "mode": state["mode"], "touched_stock": touch, "released_preorder": released,
        "filled_orders": [{"order": o, "qty": q} for o, q in filled["filled"]],
        "by": actor.get("email", ""), "undone": False,
    }
    await db.stock_movements.insert_one(dict(mv))
    return mv


async def _not_tracked(book_ids) -> set:
    """Hampers and packs among these ids. The warehouse counts books; a
    hamper's contents are counted as the books they are (order_stock expands
    them), and a pack is its own website-only stock. Counting the box as well
    sent hamper counts below zero during the trial — and Go live copies
    warehouse counts onto the site, so every hamper sold in the trial would
    have shown out of stock the moment the warehouse went live."""
    ids = list({b for b in book_ids if b})
    if not ids:
        return set()
    return {b["id"] async for b in db.books.find(
        {"id": {"$in": ids}, "product_type": {"$in": list(NOT_COUNTED)}}, {"_id": 0, "id": 1})}


async def _below_zero(book_ids) -> list:
    """Books among these whose warehouse count is now under 0, with how many
    copies waiting orders account for — so the phone can say "count this"."""
    ids = list({b for b in book_ids if b})
    if not ids:
        return []
    neg = await db.books.find({"id": {"$in": ids}, "wh_stock": {"$lt": 0}},
                              {"_id": 0, "id": 1, "title": 1, "wh_stock": 1, "stock": 1}).to_list(200)
    if not neg:
        return []
    owed = await order_stock.owed_by_book(db)
    mode = (await get_state())["mode"]
    return [{"book_id": b["id"], "title": b.get("title", ""), "wh_stock": int(b["wh_stock"]),
             "owed": owed.get(b["id"], 0),
             "note": core.below_zero_note(int(b["wh_stock"]), owed.get(b["id"], 0), int(b.get("stock") or 0), mode)}
            for b in neg]


async def record_website_sale(order: dict, lines: list) -> None:
    """Paid website order -> movement per book. Never raises (payment path).

    Website stock was already decremented by payments.py, so these only move
    the warehouse count — in live mode too, where it keeps the two equal.
    """
    try:
        if (await get_state())["mode"] == "off":
            return
        skip = await _not_tracked(b for b, _ in lines)
        for bid, qty in lines:
            if bid in skip:
                continue
            await _apply(bid, -int(qty), "website_order", actor={"email": "website"},
                         doc_id=order.get("order_number", ""), touch_stock=False)
    except Exception:  # noqa: BLE001
        log.exception("warehouse: could not record website order %s", order.get("order_number"))


async def record_fill(order: dict, book_id: str, qty: int) -> None:
    """Copies given to a waiting order (order_stock.fill_waiting_orders).

    An order paid during the trial already has its website_order movement —
    the warehouse count took the copies off at payment. One paid BEFORE the
    trial does not, so the opening count still includes those copies: take
    them off now. Never raises."""
    try:
        if (await get_state())["mode"] == "off" or not order.get("order_number"):
            return
        if book_id in await _not_tracked([book_id]):
            return
        if await db.stock_movements.find_one(
                {"doc_id": order["order_number"], "book_id": book_id, "reason": "website_order", "undone": False},
                {"_id": 0, "id": 1}):
            return
        await _apply(book_id, -int(qty), "website_order", actor={"email": "website"},
                     doc_id=order["order_number"], touch_stock=False,
                     note="Order paid before the warehouse trial — copies given now")
    except Exception:  # noqa: BLE001
        log.exception("warehouse: could not record fill for %s", order.get("order_number"))


RETAKE_NOTE = core.RETAKE_NOTE


async def sync_order_ledger(order: dict, *, out: bool, lines: Optional[list] = None,
                            by: str = "", note: str = "") -> None:
    """Bring the warehouse count for one website order to where it should be.

    out=False: the order was cancelled and its copies are back.
    out=True:  it was un-cancelled and the copies are out again.
    The arithmetic is core.order_ledger_diffs. Worked out from the order's own movements rather than replayed, so calling
    it twice, or after a partial failure, lands in the same place. Never
    raises (it runs after website stock has already changed).
    """
    try:
        if (await get_state())["mode"] == "off" or not order.get("order_number"):
            return
        moves = await db.stock_movements.find(
            {"doc_id": order["order_number"], "reason": {"$in": ["website_order", "website_return"]},
             "undone": False}, {"_id": 0, "book_id": 1, "qty": 1, "reason": 1, "note": 1}).to_list(500)
        actor = {"email": by or "website"}
        skip = await _not_tracked([m["book_id"] for m in moves] + [b for b, _ in lines or []])
        moves = [m for m in moves if m["book_id"] not in skip]
        lines = [(b, q) for b, q in lines or [] if b not in skip]
        for bid, diff in core.order_ledger_diffs(moves, lines, out=out).items():
            await _apply(bid, diff, "website_return" if diff > 0 else "website_order", actor=actor,
                         doc_id=order["order_number"], touch_stock=False,
                         # A re-take must carry RETAKE_NOTE: it is how the next
                         # run tells it apart from the original sale.
                         note=(RETAKE_NOTE if diff < 0 else (note or ""))[:300])
    except Exception:  # noqa: BLE001
        log.exception("warehouse: could not sync ledger for order %s", order.get("order_number"))


async def record_admin_stock_edit(book_id: str, prev: int, new: int) -> None:
    """Admin typed a new stock number (Books form / Inventory screen).

    Live only: the website count is the warehouse count then, so the edit is
    logged as a correction and the ledger follows it. During the trial a typed
    number is the sheet's world, not the warehouse's, and is left alone.
    Never raises — it runs after the edit has already been saved.
    """
    try:
        if prev == new or (await get_state())["mode"] != "live":
            return
        await _apply(book_id, new - prev, "correction_in" if new > prev else "correction_out",
                     actor={"email": "admin-stock-edit"}, note="Stock typed in Admin", touch_stock=False)
    except Exception:  # noqa: BLE001
        log.exception("warehouse: could not log admin stock edit for %s", book_id)


# ---------------------------------------------------------------- reading ---
def _textract(images: list) -> tuple[list, str]:
    import boto3

    client = boto3.client("textract", region_name=TEXTRACT_REGION)
    rows, texts = [], []
    for img in images:
        res = client.analyze_document(Document={"Bytes": img}, FeatureTypes=["TABLES"])
        blocks = res.get("Blocks") or []
        rows.extend(core.parse_goods_tables(core.textract_tables(blocks)))
        texts.append(core.textract_text(blocks))
    return rows, "\n".join(texts)


# Courier sheets (Oct 2026): a label sheet is plain lines, never a table, so
# it is read with DetectDocumentText — the plain-text call, about a tenth of
# AnalyzeDocument+TABLES' price and quicker — and up to COURIER_MAX_PAGES
# pages, read four at a time. It used to be the table call on the first THREE
# pages only, one after another: every parcel from page 4 on was silently
# missing. If the AWS key is not allowed the plain-text call, the table call
# (which it is allowed) is used instead, so nothing stops working.
COURIER_MAX_PAGES = 12


def _textract_lines(images: list) -> str:
    import boto3
    from concurrent.futures import ThreadPoolExecutor

    client = boto3.client("textract", region_name=TEXTRACT_REGION)

    def one(img: bytes) -> str:
        try:
            res = client.detect_document_text(Document={"Bytes": img})
        except Exception as e:  # noqa: BLE001
            if "AccessDenied" not in str(e) and "not authorized" not in str(e):
                raise
            res = client.analyze_document(Document={"Bytes": img}, FeatureTypes=["TABLES"])
        return core.textract_text(res.get("Blocks") or [])

    with ThreadPoolExecutor(max_workers=4) as pool:
        return "\n".join(pool.map(one, images))  # map keeps page order


def _shrink_image(data: bytes) -> bytes:
    """Phone photos -> JPEG under Textract's 10 MB synchronous limit."""
    from PIL import Image, ImageOps

    im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    im.thumbnail((3000, 3000))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=85)
    return out.getvalue()


def _pdf_text_and_pages(data: bytes, max_pages: int = 3, scale: float = 2) -> tuple[str, list]:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(data)
    text = "\n".join(p.get_textpage().get_text_range() for p in pdf)
    images = []
    if len(text.strip()) < 40:  # scanned PDF: no text layer — render for Textract
        for page in list(pdf)[:max_pages]:
            buf = io.BytesIO()
            page.render(scale=scale).to_pil().convert("RGB").save(buf, "JPEG", quality=85)
            images.append(buf.getvalue())
    return text, images


async def read_document(data: bytes, kind: str, direction: str, books: Optional[list] = None) -> dict:
    """bytes -> {source, text, rows | parcels}. kind: pdf|image.

    books (courier only): the catalogue, so a line that is a book title with
    no readable quantity, or a title wrapped onto two lines, is still read as
    a book (core.title_matcher)."""
    if direction == "courier":
        # Label sheets are plain text, not tables: the PDF's own text, or
        # Textract's LINE output for a photo, read in order. Scanned pages are
        # rendered at 3x (was 2x): small label print, "-1" vs "-l".
        is_title = core.title_matcher(books) if books else None
        if kind == "pdf":
            text, images = await asyncio.to_thread(_pdf_text_and_pages, data, COURIER_MAX_PAGES, 3)
            if not images:
                return {"source": "pdf_text", "text": text, "parcels": core.parse_courier_text(text, is_title)}
            ttext = await asyncio.to_thread(_textract_lines, images)
            return {"source": "textract_pdf", "text": ttext, "parcels": core.parse_courier_text(ttext, is_title)}
        img = await asyncio.to_thread(_shrink_image, data)
        ttext = await asyncio.to_thread(_textract_lines, [img])
        return {"source": "textract_photo", "text": ttext, "parcels": core.parse_courier_text(ttext, is_title)}
    if kind == "pdf":
        text, images = await asyncio.to_thread(_pdf_text_and_pages, data)
        if not images:
            rows = core.parse_tally_text(text)
            if rows:
                return {"source": "pdf_text", "text": text, "rows": rows}
            # A text PDF that is not a Tally invoice (e.g. an emailed printer
            # bill): fall through to Textract on its rendered pages.
            import pypdfium2 as pdfium
            pdf = pdfium.PdfDocument(data)
            for page in list(pdf)[:3]:
                buf = io.BytesIO()
                page.render(scale=2).to_pil().convert("RGB").save(buf, "JPEG", quality=85)
                images.append(buf.getvalue())
        rows, ttext = await asyncio.to_thread(_textract, images)
        return {"source": "textract_pdf", "text": text or ttext, "rows": rows}
    img = await asyncio.to_thread(_shrink_image, data)
    rows, text = await asyncio.to_thread(_textract, [img])
    return {"source": "textract_photo", "text": text, "rows": rows}


async def _catalogue() -> list:
    return await db.books.find(
        {}, {"_id": 0, "id": 1, "title": 1, "author": 1, "isbn": 1, "pages": 1, "stock": 1,
             "wh_stock": 1, "coming_soon": 1, "product_type": 1},
    ).to_list(5000)


async def _aliases() -> dict:
    return {a["key"]: a["book_id"] async for a in db.warehouse_aliases.find({}, {"_id": 0, "key": 1, "book_id": 1})}


async def _learn_aliases(read_lines: list, confirmed: list, user: dict) -> int:
    """A title the person had to resolve by hand is remembered for next time.

    "LA/LR, 2nd Ed" picked as the LA/LR 2/e book once -> matched automatically
    on every later sheet (method "alias"). Only for lines that were NOT already
    right, and never from practice runs.
    """
    by_no = {r["line_no"]: r for r in read_lines}
    learned = 0
    for c in confirmed:
        r = by_no.get(c.get("line_no"))
        if not r or not c.get("include") or not c.get("book_id") or not r.get("doc_title"):
            continue
        if r.get("book_id") == c["book_id"] and r.get("match") in ("isbn", "alias"):
            continue
        key = core.fold(r["doc_title"])
        if len(key) < 3:
            continue
        await db.warehouse_aliases.update_one(
            {"key": key},
            {"$set": {"key": key, "book_id": c["book_id"], "example": r["doc_title"][:120],
                      "by": user.get("email", ""), "at": _now().isoformat()}},
            upsert=True)
        learned += 1
    return learned


async def _suggest(rows: list, books: list, start: int = 1, aliases: Optional[dict] = None) -> list:
    out = []
    aliases = aliases if aliases is not None else await _aliases()
    for i, r in enumerate(rows, start=start):
        m = core.match_line(r, books, aliases)
        out.append({
            "line_no": i, "raw": r.get("raw", ""), "doc_title": r.get("title", ""),
            "doc_isbn": r.get("isbn", ""), "pages": r.get("pages"),
            "qty": r.get("qty") or 0, "book_id": m["book_id"], "match": m["method"],
            # False when the label had the title but no readable number of
            # copies: 1 is filled in and the phone asks him to check it.
            "qty_read": r.get("qty_read", True),
            "score": m["score"], "candidates": m["candidates"],
            # Unmatched lines (Box Charge, tax rows that slipped through) start
            # unticked: the person adds them deliberately, never by accident.
            "include": bool(m["book_id"]),
        })
    return out


async def _open_web_orders() -> list:
    """Paid website orders not yet shipped (last 60 days): what a courier
    parcel may be fulfilling."""
    since = (_now() - timedelta(days=60)).isoformat()
    orders = await db.orders.find(
        {"payment_status": "paid", "status": {"$nin": ["shipped", "delivered", "cancelled"]},
         "created_at": {"$gte": since}, "warehouse_doc_id": {"$in": [None, ""]}},
        {"_id": 0, "id": 1, "order_number": 1, "full_name": 1, "phone": 1, "pincode": 1,
         "delivery_name": 1, "delivery_phone": 1, "delivery_pincode": 1, "items": 1},
    ).to_list(2000)
    return orders


def _order_items(o: dict) -> list:
    return [{"book_id": it.get("book_id"), "title": (it.get("title") or "")[:120], "qty": int(it.get("quantity") or 0)}
            for it in o.get("items") or []]


async def _suggest_parcels(parcels: list) -> list:
    """Courier parcels -> book suggestions per line + website-order match.

    A courier sheet mixes website orders with free copies / samples. A parcel
    that matches a paid, unshipped website order is suggested as
    "website_order": its copies left stock when the customer paid, so syncing
    it never takes them off again — it only marks the order packed. A parcel
    that matches no order is suggested as "skip" (nothing changes) and the
    person chooses: pick the order, or "free copy" (deducted as a sample). It
    used to default to "free copy", which deducted stock a second time
    whenever a website order failed to match.
    """
    books, aliases, orders = await _catalogue(), await _aliases(), await _open_web_orders()
    authors = [a["name"] async for a in db.authors.find({}, {"_id": 0, "name": 1})]
    out, n = [], 1
    for p in parcels:
        lines = await _suggest(p["lines"], books, start=n, aliases=aliases)
        n += len(lines)
        o = core.match_order(p, orders)
        author = None if o else (core.match_party_author(p.get("name", ""), authors)
                                 or core.match_party_author(p.get("org", ""), authors))
        out.append({
            "no": p["no"], "name": p.get("name", ""), "org": p.get("org", ""),
            "phone": p.get("phone", ""), "pincode": p.get("pincode", ""),
            "address": p.get("address", [])[:8], "lines": lines,
            # No match is never guessed into a deduction: a website order
            # whose match failed would be counted twice. He picks the type.
            "kind": "website_order" if o else ("author_copy" if author else "skip"),
            "author": author or "",
            "order_id": (o or {}).get("id", ""), "order_number": (o or {}).get("order_number", ""),
            "order_items": _order_items(o) if o else [],
            # What the label itself said, so the phone can explain a miss:
            # "OAK-… written on the sheet is not an open order".
            "written_order": p.get("order_number", ""), "web_tag": bool(p.get("web_tag")),
            "needs_order": not o,
            # The label was found but none of its book lines could be read.
            "books_unread": bool(p.get("books_unread")) and not lines,
        })
    return out




# ------------------------------------------------------------ staff API ---
wh_router = APIRouter(prefix="/api/warehouse", tags=["warehouse"])


@wh_router.get("/open-orders")
async def wh_open_orders(_: dict = Depends(require_warehouse)):
    """Paid website orders not yet shipped or packed — what a courier parcel
    can be linked to when the automatic match found nothing. Only what the
    person packing needs: number, name, town and the books."""
    out = []
    for o in sorted(await _open_web_orders(), key=lambda x: x.get("order_number") or ""):
        out.append({"id": o["id"], "order_number": o.get("order_number", ""),
                    "name": o.get("delivery_name") or o.get("full_name") or "",
                    "pincode": o.get("delivery_pincode") or o.get("pincode") or "",
                    "items": _order_items(o)})
    return {"orders": out}


@wh_router.get("/state")
async def wh_state(_: dict = Depends(require_warehouse)):
    return await get_state()


@wh_router.get("/lookup")
async def wh_lookup(code: str = "", id: str = "", _: dict = Depends(require_warehouse)):
    """Barcode / typed ISBN -> book with both counts and its last movements.
    id= : the book picked from the search box (title / author / ISBN), so a
    book with no ISBN on file can still be found."""
    if id:
        hit = await db.books.find_one({"id": id[:80]}, {"_id": 0, "id": 1})
        if not hit:
            raise HTTPException(status_code=404, detail="Book not found")
    else:
        isbn = core.norm_isbn(code)
        books = await db.books.find({}, {"_id": 0, "id": 1, "isbn": 1}).to_list(5000)
        hit = next((b for b in books if core.norm_isbn(b.get("isbn")) == isbn), None)
        if not hit:
            raise HTTPException(status_code=404, detail=f"No book with ISBN {isbn or code}")
    book = await db.books.find_one(
        {"id": hit["id"]},
        {"_id": 0, "id": 1, "title": 1, "isbn": 1, "author": 1, "stock": 1, "wh_stock": 1,
         "coming_soon": 1, "cover_image": 1})
    moves = await db.stock_movements.find({"book_id": hit["id"]}, {"_id": 0}).sort("at", -1).to_list(10)
    return {"book": book, "movements": moves}


@wh_router.get("/books")
async def wh_books(all: bool = False, _: dict = Depends(require_warehouse)):
    """Compact catalogue for picking a book by hand.

    all=true also lists packs and gift hampers — for Courier labels, where a
    website order can be for a pack ("Law & Laughter - Collector's Edition")
    and must match it. The warehouse screens keep the default: stock is
    counted per book, so a pack is never booked in or out as one item.
    """
    flt = {} if all else {"product_type": {"$nin": ["hamper", "pack"]}}
    return await db.books.find(
        flt, {"_id": 0, "id": 1, "title": 1, "isbn": 1, "author": 1, "wh_stock": 1, "stock": 1, "product_type": 1,
              # searched too (frontend lib/bookSearch.js): "2nd edition", "constitution law"
              "edition": 1, "category": 1, "binding": 1, "publication_year": 1},
    ).sort("title", 1).to_list(5000)


@wh_router.post("/docs")
async def wh_upload_doc(
    direction: str = Form(...),           # in (printer bill) | out (invoice to pack) | courier
    practice: bool = Form(False),
    file: Optional[UploadFile] = File(None),
    user: dict = Depends(require_warehouse),
):
    """Upload a bill/invoice (or none, for manual entry) -> draft with suggested lines."""
    return await _create_doc(direction, practice, file, user)


async def _create_doc(direction: str, practice: bool, file: Optional[UploadFile], user: dict,
                      from_office: bool = False) -> dict:
    """Store + read a document as a draft. Shared by the phone and by Admin's
    "New document" (from_office: it then waits on the phone as a job to do)."""
    if direction not in ("in", "out", "courier"):
        raise HTTPException(status_code=400, detail="direction must be in, out or courier")
    started = _now()
    doc = {
        "id": str(uuid.uuid4()), "direction": direction, "practice": bool(practice),
        "from_office": bool(from_office), "archived": False,
        "status": "draft", "created_at": started.isoformat(), "created_by": user.get("email", ""),
        "source": "manual", "file_path": "", "file_type": "", "sha256": "",
        "doc_number": "", "party_name": "", "party_gstin": "", "party_kind": "",
        "total_qty": None, "read_lines": [], "error": "", "test_case": False, "reports": [],
    }
    if file is not None:
        data = await read_limited(file, MAX_FILE, "File")
        kind = "pdf" if is_pdf(data) else ("image" if sniff_image(data) in ("jpg", "png", "webp") else None)
        if not kind:
            raise HTTPException(status_code=400, detail="Send a PDF or a photo (JPG/PNG).")
        if kind == "pdf":
            # Opened by staff in their browsers: nothing in it may run.
            require_safe_pdf(data, "This PDF", allow_encrypted=True)
        sha = hashlib.sha256(data).hexdigest()
        dup = await db.warehouse_docs.find_one(
            {"sha256": sha, "practice": False, "status": {"$in": TAKEN_STATUSES}}, {"_id": 0, "id": 1, "doc_number": 1})
        ext = "pdf" if kind == "pdf" else sniff_image(data)
        path = f"{APP_NAME}/warehouse/{started:%Y/%m}/{doc['id']}.{ext}"
        await asyncio.to_thread(put_object, path, data, "application/pdf" if kind == "pdf" else f"image/{ext}")
        doc.update({"file_path": path, "file_type": kind, "sha256": sha,
                    "duplicate_of": (dup or {}).get("id", "")})
        try:
            res = await read_document(data, kind, direction,
                                      await _catalogue() if direction == "courier" else None)
            if direction == "courier":
                doc["source"] = res["source"]
                doc["parcels"] = await _suggest_parcels(res["parcels"])
                doc["read_lines"] = [ln for p in doc["parcels"] for ln in p["lines"]]
                # What the photo said, for Admin to see why a line was missed
                # (was only kept for bills). Never sent to the phone.
                doc["read_text"] = core.masked_text(res["text"], 8000)
                # Labels on the sheet vs parcels read: a lost label is shown
                # on the phone and must be dealt with before confirming.
                doc["labels_seen"] = core.count_labels(res["text"])
                if not doc["parcels"]:
                    doc["error"] = "No parcels could be read — enter them by hand."
            else:
                hdr = core.header_fields(res["text"], direction)
                doc.update({"source": res["source"], **hdr})
                doc["read_text"] = core.masked_text(res["text"])
                if hdr.get("party_gstin"):
                    # The name the office last confirmed for this GSTIN beats
                    # whatever line the photo put after "Consignee".
                    known = await db.warehouse_docs.find_one(
                        {"party_gstin": hdr["party_gstin"], "direction": direction, "practice": False,
                         "status": {"$in": TAKEN_STATUSES}, "party_name": {"$nin": ["", None]}},
                        {"_id": 0, "party_name": 1}, sort=[("confirmed_at", -1)])
                    if known and known["party_name"] != hdr.get("party_name"):
                        doc["party_name_read"] = hdr.get("party_name", "")
                        doc["party_name"] = known["party_name"]
                doc["read_lines"] = await _suggest(res["rows"], await _catalogue())
                if not res["rows"]:
                    doc["error"] = "No book lines could be read — enter them by hand."
        except Exception as e:  # noqa: BLE001
            # Reading failed (Textract not permitted, blurry photo, odd layout):
            # the photo is kept and the person carries on by hand.
            log.warning("warehouse read failed: %s", e)
            doc["error"] = "Could not read this document automatically — enter the lines by hand."
            doc["read_error"] = str(e)[:300]
        if direction == "out" and doc.get("party_name"):
            authors = [a["name"] async for a in db.authors.find({}, {"_id": 0, "name": 1})]
            who = core.match_party_author(doc["party_name"], authors)
            doc["party_kind"] = "author_copy" if who else "sale_offline"
            doc["party_author"] = who or ""
        if doc.get("doc_number"):
            prior = await db.warehouse_docs.find_one(
                {"doc_number": doc["doc_number"], "direction": direction, "practice": False,
                 "status": {"$in": TAKEN_STATUSES}, "party_gstin": doc.get("party_gstin", "")},
                {"_id": 0, "id": 1, "confirmed_at": 1})
            if prior:
                doc["duplicate_of"] = prior["id"]
        if not practice and direction != "courier" and not doc.get("duplicate_of"):
            # No number read (most photos): a document with the same party and
            # the same books is very likely the same invoice photographed
            # again. Warn now; confirm asks once more before counting it.
            sim = await _similar_doc(doc, doc.get("party_name", ""), doc.get("read_lines") or [],
                                     statuses=TAKEN_STATUSES)
            if sim:
                doc["similar_to"] = sim
            draft = await _similar_doc(doc, doc.get("party_name", ""), doc.get("read_lines") or [],
                                       statuses=["draft"], days=1)
            if draft:
                doc["open_draft_of"] = {"id": draft["id"], "created_by": draft.get("created_by", ""),
                                        "created_at": draft.get("created_at", "")}
        if not practice and not doc.get("open_draft_of"):
            # Not blocking: the first photo may have been blurry. He is told
            # another screen has it open; the real check runs at confirm.
            open_q = [{"sha256": sha}]
            if doc.get("doc_number"):
                open_q.append({"doc_number": doc["doc_number"], "party_gstin": doc.get("party_gstin", "")})
            other = await db.warehouse_docs.find_one(
                {"direction": direction, "practice": False, "status": "draft", "$or": open_q},
                {"_id": 0, "id": 1, "created_by": 1, "created_at": 1})
            if other:
                doc["open_draft_of"] = other
        doc["read_ms"] = int((_now() - started).total_seconds() * 1000)
    if direction == "out" and not doc["party_kind"]:
        doc["party_kind"] = "sale_offline"
    if direction == "courier" and "parcels" not in doc:
        doc["parcels"] = []
    if doc.get("duplicate_of") and not practice and direction in ("in", "out"):
        # Already added (same photo, or same number from the same party): stop
        # HERE rather than make him read and check every line only to be told
        # at the end. The copy is archived at once — the office can restore it
        # (Admin → Warehouse → Bills & invoices → Archived) if it really is a
        # second delivery — and the phone shows one plain line.
        prior = await db.warehouse_docs.find_one(
            {"id": doc["duplicate_of"]},
            {"_id": 0, "doc_number": 1, "party_name": 1, "confirmed_at": 1, "confirmed_by": 1, "created_by": 1, "status": 1}) or {}
        doc.update(archived=True, archived_at=_now().isoformat(), archived_by="auto: already added",
                   duplicate_info={"doc_number": prior.get("doc_number", ""), "party_name": prior.get("party_name", ""),
                                   "at": prior.get("confirmed_at") or "", "by": prior.get("confirmed_by") or prior.get("created_by", ""),
                                   "status": prior.get("status", "")})
    await db.warehouse_docs.insert_one(dict(doc))
    doc.pop("read_text", None)        # kept for diagnosis in Admin, not sent to the phone
    return doc


class ConfirmLine(BaseModel):
    line_no: Optional[int] = None
    book_id: Optional[str] = None
    qty: int = 0
    include: bool = True
    invoiced: Optional[int] = None   # out: copies on the invoice (qty = copies packed)
    # courier: copies on the LABEL when fewer were sent (qty = copies sent).
    # ordered > qty makes an owed line — warehouse_shortship.py.
    ordered: Optional[int] = None


class ConfirmParcel(BaseModel):
    no: int
    kind: str                       # website_order | dealer_order | author_copy | free_copy | skip
    order_id: Optional[str] = None
    lines: list[ConfirmLine] = []


class ConfirmBody(BaseModel):
    lines: list[ConfirmLine] = []
    parcels: Optional[list[ConfirmParcel]] = None
    doc_number: Optional[str] = None
    party_name: Optional[str] = None
    party_kind: Optional[str] = None   # out: one of CARTON_KINDS
    allow_duplicate: bool = False
    # "Yes, this really is a second carton/bill" after the same-party,
    # same-books warning. Narrower than allow_duplicate: it never overrides a
    # same-file or same-number duplicate.
    confirm_similar: bool = False
    note: Optional[str] = None


async def _similar_doc(doc: dict, party: str, lines: list, *, statuses: list, days: int = 7) -> Optional[dict]:
    """Another real document, same direction, same party and exactly the same
    books and quantities, within `days` (1 day when no party is known).
    Carton quantities are compared as invoiced, so a short-packed carton still
    matches its earlier photo."""
    if not core.line_set(lines):
        return None
    days = days if core.party_key(party) or doc.get("party_gstin") else 1
    since = (_now() - timedelta(days=days)).isoformat()
    when = "created_at" if statuses == ["draft"] else "confirmed_at"
    cands = await db.warehouse_docs.find(
        {"id": {"$ne": doc["id"]}, "direction": doc["direction"], "practice": False,
         "status": {"$in": statuses}, when: {"$gte": since}},
        {"_id": 0, "id": 1, "party_name": 1, "party_gstin": 1, "doc_number": 1, "status": 1,
         "confirmed_lines": 1, "read_lines": 1, "confirmed_at": 1, "confirmed_by": 1,
         "created_at": 1, "created_by": 1}).sort(when, -1).to_list(500)

    def as_invoiced(ls):
        return [{**ln, "qty": ln["invoiced"]} if ln.get("invoiced") is not None else ln for ln in ls or []]

    me = {"direction": doc["direction"], "party_gstin": doc.get("party_gstin", ""), "party_name": party,
          "doc_number": doc.get("doc_number", ""), "lines": as_invoiced(lines)}
    for c in cands:
        other = {"direction": doc["direction"], "party_gstin": c.get("party_gstin", ""),
                 "party_name": c.get("party_name", ""), "doc_number": c.get("doc_number", ""),
                 "lines": as_invoiced(c.get("confirmed_lines") if statuses != ["draft"] else c.get("read_lines"))}
        if core.same_document(me, other):
            return {k: c.get(k) for k in ("id", "party_name", "doc_number", "status", "confirmed_at",
                                          "confirmed_by", "created_at", "created_by")}
    return None


async def _taken_twin(doc: dict, doc_number: str) -> Optional[dict]:
    """Another real document for the same file or the same number from the
    same party that has already moved stock (or is a carton in progress)."""
    ors = []
    if doc.get("sha256"):
        ors.append({"sha256": doc["sha256"]})
    # Our Tally invoice numbers are one series, so the number alone is the
    # invoice. Printer bill numbers repeat across printers: only with the
    # printer's GSTIN is the number evidence of a duplicate.
    # A COURIER sheet's "number" is just the office run's name ("Courier
    # 16.11.2026") and two runs on one day share it — matching on it refused
    # the second run's Done as "already done" (17 Nov 2026). Courier sheets
    # are matched on the file only.
    if doc_number and (doc["direction"] == "out" or (doc["direction"] == "in" and doc.get("party_gstin"))):
        ors.append({"doc_number": doc_number, "party_gstin": doc.get("party_gstin", "")})
    if not ors:
        return None
    return await db.warehouse_docs.find_one(
        {"id": {"$ne": doc["id"]}, "direction": doc["direction"], "practice": False,
         "status": {"$in": TAKEN_STATUSES}, "$or": ors},
        {"_id": 0, "id": 1, "status": 1, "confirmed_by": 1, "confirmed_at": 1})


@wh_router.post("/docs/{doc_id}/confirm")
async def wh_confirm(doc_id: str, body: ConfirmBody, user: dict = Depends(require_warehouse)):
    """He has checked the lines (and packed the carton) — apply them."""
    doc = await db.warehouse_docs.find_one({"id": doc_id}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    if doc["status"] != "draft":
        raise HTTPException(status_code=409, detail="This document was already synced.")
    if doc.get("duplicate_of") and not doc["practice"] and not body.allow_duplicate:
        raise HTTPException(status_code=409, detail="This bill/invoice was already synced once. Ask a manager before adding it again.")
    courier = doc["direction"] == "courier"
    if courier:
        if body.parcels is None:
            raise HTTPException(status_code=400, detail="Send the parcels.")
        for p in body.parcels:
            if p.kind not in COURIER_KINDS:
                raise HTTPException(status_code=400, detail="Unknown parcel type")
            if p.kind == "website_order" and not p.order_id:
                raise HTTPException(status_code=400, detail=f"Parcel {p.no}: choose which website order it is.")
        body.lines = [ln for p in body.parcels for ln in p.lines]
        # Only free copies move stock: a website order's copies already left
        # when the customer paid (payments.py), and a skipped parcel is none.
        kept = [ln for p in body.parcels if p.kind in COURIER_DEDUCT
                for ln in p.lines if ln.include and ln.book_id and ln.qty > 0]
    else:
        kept = [ln for ln in body.lines if ln.include and ln.book_id and ln.qty > 0]
    if not kept and not doc["practice"] and not courier:
        raise HTTPException(status_code=400, detail="Tick at least one book with a quantity.")
    if any(ln.qty > 100000 for ln in kept):
        raise HTTPException(status_code=400, detail="That quantity looks wrong (over 1,00,000).")
    doc_number = (body.doc_number if body.doc_number is not None else doc.get("doc_number")) or ""
    party = (body.party_name if body.party_name is not None else doc.get("party_name")) or ""
    party_kind = body.party_kind or doc.get("party_kind") or ""
    if doc["direction"] == "out" and party_kind not in CARTON_KINDS:
        party_kind = "sale_offline"

    if not doc["practice"] and (await get_state())["mode"] == "off":
        raise HTTPException(status_code=409, detail="The warehouse trial has not been started yet — use Practice, or ask a manager.")
    if not doc["practice"] and not body.allow_duplicate:
        # Checked again here, not only at upload: two drafts of one invoice
        # both pass the upload check (neither was synced yet), and the first
        # to be confirmed must stop the second.
        twin = await _taken_twin(doc, doc_number)
        if twin:
            raise HTTPException(status_code=409, detail=(
                f"This {'bill' if doc['direction'] == 'in' else 'invoice'} "
                f"{('(' + doc_number + ') ') if doc_number else ''}is already done — "
                f"{twin['status'].replace('_', ' ')} by {twin.get('confirmed_by') or '?'}"
                f"{' at ' + twin['confirmed_at'][11:16] if twin.get('confirmed_at') else ''}. "
                "Not added again. Ask a manager if it really is a second delivery."))
    if not doc["practice"] and not courier and not body.allow_duplicate and not body.confirm_similar:
        sim = await _similar_doc({**doc, "doc_number": doc_number}, party,
                                 [ln.model_dump() for ln in body.lines], statuses=TAKEN_STATUSES)
        if sim:
            at = (sim.get("confirmed_at") or "")
            raise HTTPException(status_code=409, detail={
                "code": "similar_doc", "twin": sim,
                "msg": (f"The same books and quantities{(' for ' + sim['party_name']) if sim.get('party_name') else ''} "
                        f"were already {'packed' if doc['direction'] == 'out' else 'received'}"
                        f"{' by ' + sim['confirmed_by'] if sim.get('confirmed_by') else ''}"
                        f"{' on ' + at[:10] + ' at ' + at[11:16] + ' UTC' if at else ''}. "
                        "Is this really a second " + ("carton" if doc["direction"] == "out" else "delivery") + "?")})
    if courier:
        for p in body.parcels:
            for ln in p.lines:
                if getattr(ln, "ordered", None) is not None and (ln.ordered < 0 or ln.qty > ln.ordered):
                    raise HTTPException(status_code=400, detail=f"Parcel {p.no}: more copies sent than on the label — correct the label number.")
    if not doc["practice"] and courier:
        read_parcels = {p["no"]: p for p in doc.get("parcels") or []}
        shorts = []
        for p in body.parcels:
            rp = read_parcels.get(p.no, {})
            who = ", ".join(x for x in (rp.get("name"), rp.get("org")) if x) or f"Parcel {p.no}"
            if p.kind != "skip":
                shorts += [(p, ln, who) for ln in p.lines
                           if ln.include and ln.book_id and getattr(ln, "ordered", None) is not None and ln.ordered > ln.qty]
            if p.kind in COURIER_DEDUCT:
                # Phone / dealer / university / coaching orders sent by DTDC
                # are SALES (no Tally invoice goes with a courier parcel), not
                # free samples — recorded as such so sales and sample reports
                # are right. Author copies and free copies keep their own reason.
                for ln in p.lines:
                    if ln.include and ln.book_id and ln.qty > 0:
                        await _apply(ln.book_id, -ln.qty, COURIER_DEDUCT[p.kind], actor=user, doc_id=doc_id,
                                     party=who, note="Courier sheet")
            elif p.kind == "website_order" and p.order_id:
                await db.orders.update_one(
                    {"id": p.order_id, "payment_status": "paid"},
                    {"$set": {"warehouse_doc_id": doc_id, "warehouse_packed_at": _now().isoformat()}})
        if shorts:
            # "Label says 9, only 7 went": the rest waits as owed lines
            # (Still to send) until sent or cancelled — warehouse_shortship.py.
            from warehouse_shortship import record_shorts
            await record_shorts(doc_id, shorts, user)
    elif not doc["practice"]:
        sign = 1 if doc["direction"] == "in" else -1
        reason = "printer" if doc["direction"] == "in" else party_kind
        for ln in kept:
            await _apply(ln.book_id, sign * ln.qty, reason, actor=user, doc_id=doc_id,
                         party=party, note=(body.note or "")[:300])

    read = [{"line_no": r["line_no"], "book_id": r.get("book_id"), "qty": r.get("qty"),
             "include": r.get("include")} for r in doc.get("read_lines") or []]
    confirmed = [ln.model_dump() for ln in body.lines]
    # An office courier run was typed, not read: nothing to score or learn.
    automated = doc.get("source") not in ("manual", "office_run")
    # A carton's qty is what he packed; the reader read the invoice. Scoring
    # packed against read counted every short or unscanned carton as a reading
    # error (practice cartons showed "read 0% right").
    scored = [{**c, "qty": c["invoiced"]} if c.get("invoiced") is not None else c for c in confirmed]
    metrics = core.score_corrections(read, scored) if automated else None
    if metrics is not None and courier:
        suggested = {p["no"]: p.get("kind") for p in doc.get("parcels") or []}
        metrics["parcel_kind_changed"] = sum(
            1 for p in body.parcels if suggested.get(p.no) and suggested[p.no] != p.kind)
    if automated and not doc["practice"]:
        await _learn_aliases(doc.get("read_lines") or [], confirmed, user)
    total_ok = None
    if doc.get("total_qty"):
        total_ok = sum(ln.qty for ln in kept) == doc["total_qty"]
    now = _now()
    # A real outgoing carton waits for the order-management team before it may
    # ship; its copies are already off the count (applied above).
    needs_approval = doc["direction"] == "out" and not doc["practice"]
    await db.warehouse_docs.update_one({"id": doc_id}, {"$set": {
        "status": "awaiting_approval" if needs_approval else "confirmed",
        "confirmed_at": now.isoformat(), "confirmed_by": user.get("email", ""),
        "review_note": "",
        "confirmed_lines": confirmed, "doc_number": doc_number, "party_name": party,
        "party_kind": party_kind, "metrics": metrics, "total_matches": total_ok,
        "confirmed_parcels": [p.model_dump() for p in body.parcels] if courier else None,
        "seconds_to_confirm": int((now - datetime.fromisoformat(doc["created_at"])).total_seconds()),
    }})
    await audit_log(db, "WAREHOUSE_DOC_CONFIRMED", email=user.get("email", ""), role=user.get("role", ""),
                    meta={"doc": doc_id, "direction": doc["direction"], "number": doc_number,
                          "practice": doc["practice"], "units": sum(ln.qty for ln in kept),
                          "confirmed_similar": bool(body.confirm_similar)})
    below = []
    if not doc["practice"] and (doc["direction"] == "out" or courier):
        below = await _below_zero([ln.book_id for ln in kept])
    return {"ok": True, "metrics": metrics, "total_matches": total_ok, "practice": doc["practice"],
            "awaiting_approval": needs_approval, "below_zero": below}


async def _lines_view(doc: dict) -> list:
    """Confirmed lines with titles, packed vs on the invoice — what the
    approver checks and what the warehouse sees in his inbox."""
    lines = [ln for ln in doc.get("confirmed_lines") or [] if ln.get("include") and ln.get("book_id")]
    ids = list({ln["book_id"] for ln in lines})
    books = {b["id"]: b async for b in db.books.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "title": 1, "isbn": 1})}
    read = {r.get("line_no"): r for r in doc.get("read_lines") or [] if r.get("line_no") is not None}
    out = []
    for ln in lines:
        b = books.get(ln["book_id"], {})
        r = read.get(ln.get("line_no")) or {}
        out.append({"book_id": ln["book_id"], "title": b.get("title", "?"), "isbn": b.get("isbn", ""),
                    "packed": int(ln.get("qty") or 0),
                    "invoiced": ln.get("invoiced") if ln.get("invoiced") is not None else r.get("qty")})
    return out


STALE_DRAFT_DAYS = 2


async def tidy_stale_drafts(days: int = STALE_DRAFT_DAYS) -> int:
    """Drafts HE started and never finished (bad photo, retaken, interrupted)
    are archived after `days` days, so his screens and the go-live checklist
    show only real work. Nothing was ever synced from a draft, so no stock
    moves; the office can restore any of them from Archived. Office-made jobs
    (from_office) are never touched — they wait for him on purpose."""
    cut = (_now() - timedelta(days=days)).isoformat()
    res = await db.warehouse_docs.update_many(
        {"status": "draft", "archived": {"$ne": True}, "from_office": {"$ne": True}, "created_at": {"$lt": cut}},
        {"$set": {"archived": True, "archived_at": _now().isoformat(), "archived_by": f"auto: unfinished {days}+ days"}})
    if res.modified_count:
        log.info("warehouse: archived %s stale drafts", res.modified_count)
    return res.modified_count


try:
    import jobs as _jobs

    @_jobs.handler("wh_tidy_drafts")
    async def _job_tidy(p: dict) -> None:
        await tidy_stale_drafts()
except Exception:  # noqa: BLE001 — tests import without the job system
    pass


@wh_router.get("/inbox")
async def wh_inbox(_: dict = Depends(require_warehouse)):
    """The phone's notifications: cartons approved, sent back, or cancelled."""
    since = (_now() - timedelta(days=60)).isoformat()
    docs = await db.warehouse_docs.find(
        {"direction": "out", "practice": False, "created_at": {"$gte": since}, "archived": {"$ne": True},
         "status": {"$in": ["awaiting_approval", "sent_back", "cancelled", "confirmed"]}},
        {"_id": 0, "read_error": 0}).sort("confirmed_at", -1).to_list(300)
    out = {"ready": [], "sent_back": [], "cancelled": [], "waiting": []}
    for d in docs:
        bucket = core.inbox_bucket(d)
        if not bucket:
            continue
        lines = await _lines_view(d)
        out[bucket].append({
            "id": d["id"], "doc_number": d.get("doc_number", ""), "party_name": d.get("party_name", ""),
            "party_kind": d.get("party_kind", ""), "units": sum(ln["packed"] for ln in lines), "lines": lines,
            "packed_at": d.get("confirmed_at"), "approved_at": d.get("approved_at"),
            "approved_by": d.get("approved_by", ""), "review_note": d.get("review_note", ""),
        })
    # Documents the office uploaded in Admin for him to do (pack / book in).
    out["to_do"] = [
        {"id": d["id"], "direction": d["direction"], "doc_number": d.get("doc_number", ""),
         "party_name": d.get("party_name", ""), "created_by": d.get("created_by", ""),
         "lines": len(d.get("read_lines") or []), "parcels": len(d.get("parcels") or [])}
        async for d in db.warehouse_docs.find(
            {"from_office": True, "status": "draft", "practice": False, "archived": {"$ne": True}},
            {"_id": 0, "id": 1, "direction": 1, "doc_number": 1, "party_name": 1, "created_by": 1,
             "read_lines": 1, "parcels": 1}).sort("created_at", 1).limit(100)
    ]
    # Website orders cancelled after he packed them onto a courier sheet. Only
    # he knows whether the parcel is still on the floor or already with the
    # courier, so stock waits for his answer (order_stock.py).
    out["cancelled_orders"] = [
        {"id": o["id"], "order_number": o.get("order_number", ""),
         "name": o.get("delivery_name") or o.get("full_name", ""),
         "lines": [{"title": it.get("title", "?"), "qty": it.get("quantity", 0)} for it in o.get("items") or []],
         "cancel_reason": o.get("cancel_reason", "")}
        async for o in db.orders.find(
            {"wh_cancel_pending": True, "stock_restored": {"$ne": True}, "status": "cancelled"},
            {"_id": 0, "id": 1, "order_number": 1, "full_name": 1, "delivery_name": 1, "items": 1,
             "cancel_reason": 1}).sort("created_at", -1).limit(100)
    ]
    return out


class CancelledParcelBody(BaseModel):
    still_here: bool


@wh_router.post("/orders/{order_id}/cancelled-parcel")
async def wh_cancelled_parcel(order_id: str, body: CancelledParcelBody, user: dict = Depends(require_warehouse)):
    """A cancelled website order he had packed: still here (unpack, copies
    back in stock) or already gone with the courier (wait for the return)."""
    from order_stock import restore_order_stock

    order = await db.orders.find_one({"id": order_id, "wh_cancel_pending": True, "status": "cancelled"},
                                     {"_id": 0, "id": 1, "order_number": 1})
    if not order:
        raise HTTPException(status_code=409, detail="This order has changed — pull down to refresh.")
    copies = 0
    if body.still_here:
        copies = (await restore_order_stock(db, order_id, by=user.get("email", ""),
                                            why="Cancelled — unpacked at the warehouse"))["copies"]
    await db.orders.update_one({"id": order_id}, {"$set": {
        "wh_cancel_pending": False, "wh_parcel_gone": not body.still_here,
        "wh_cancel_answered_at": _now().isoformat(), "wh_cancel_answered_by": user.get("email", "")}})
    await audit_log(db, "WAREHOUSE_CANCELLED_PARCEL", email=user.get("email", ""), role=user.get("role", ""),
                    meta={"order": order.get("order_number"), "still_here": body.still_here, "copies": copies})
    return {"ok": True, "copies": copies}


class AckBody(BaseModel):
    action: str  # shipped | unpacked


@wh_router.post("/docs/{doc_id}/ack")
async def wh_ack(doc_id: str, body: AckBody, user: dict = Depends(require_warehouse)):
    """He has shipped an approved carton, or unpacked a cancelled one."""
    now = _now().isoformat()
    if body.action == "shipped":
        q = {"id": doc_id, "direction": "out", "status": "confirmed",
             "approved_at": {"$nin": [None, ""]}, "shipped_at": {"$in": [None, ""]}}
        upd = {"shipped_at": now, "shipped_by": user.get("email", "")}
    elif body.action == "unpacked":
        q = {"id": doc_id, "direction": "out", "status": "cancelled", "wh_ack_at": {"$in": [None, ""]}}
        upd = {"wh_ack_at": now, "wh_ack_by": user.get("email", "")}
    else:
        raise HTTPException(status_code=400, detail="Unknown action")
    res = await db.warehouse_docs.update_one(q, {"$set": upd})
    if res.modified_count != 1:
        raise HTTPException(status_code=409, detail="This carton has changed — pull down to refresh.")
    await audit_log(db, f"WAREHOUSE_CARTON_{body.action.upper()}", email=user.get("email", ""),
                    role=user.get("role", ""), meta={"doc": doc_id})
    return {"ok": True}


@wh_router.get("/docs/{doc_id}")
async def wh_get_doc(doc_id: str, _: dict = Depends(require_warehouse)):
    """Open a draft (e.g. one the office sent) on the phone."""
    doc = await db.warehouse_docs.find_one(
        {"id": doc_id, "status": "draft", "archived": {"$ne": True}}, {"_id": 0, "read_error": 0, "read_text": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="This document is no longer waiting — pull down to refresh.")
    return doc


@wh_router.post("/docs/{doc_id}/reopen")
async def wh_reopen(doc_id: str, user: dict = Depends(require_warehouse)):
    """A carton sent back by the team goes back to the packing screen."""
    res = await db.warehouse_docs.update_one(
        {"id": doc_id, "direction": "out", "status": "sent_back"},
        {"$set": {"status": "draft", "reopened_at": _now().isoformat(), "reopened_by": user.get("email", "")}})
    if res.modified_count != 1:
        raise HTTPException(status_code=409, detail="This carton is not waiting to be repacked.")
    return await db.warehouse_docs.find_one({"id": doc_id}, {"_id": 0, "read_error": 0})


class MoveBody(BaseModel):
    code: str = ""
    book_id: Optional[str] = None   # a book picked from the search box (may have no ISBN)
    qty: int
    reason: str
    note: Optional[str] = None
    practice: bool = False


@wh_router.post("/move")
async def wh_move(body: MoveBody, user: dict = Depends(require_warehouse)):
    """One book in or out by ISBN — returns, damaged, samples, corrections."""
    if body.reason not in IN_REASONS | OUT_REASONS or body.reason == "opening":
        raise HTTPException(status_code=400, detail="Unknown reason")
    if body.qty <= 0 or body.qty > 100000:
        raise HTTPException(status_code=400, detail="Enter a quantity above 0.")
    if body.book_id:
        hit = await db.books.find_one({"id": body.book_id[:80]}, {"_id": 0, "id": 1, "isbn": 1, "title": 1})
        if not hit:
            raise HTTPException(status_code=404, detail="Book not found")
    else:
        isbn = core.norm_isbn(body.code)
        books = await db.books.find({}, {"_id": 0, "id": 1, "isbn": 1, "title": 1}).to_list(5000)
        hit = next((b for b in books if core.norm_isbn(b.get("isbn")) == isbn), None)
        if not hit:
            raise HTTPException(status_code=404, detail=f"No book with ISBN {isbn or body.code}")
    if body.practice:
        return {"ok": True, "practice": True, "book": hit}
    sign = 1 if body.reason in IN_REASONS else -1
    mv = await _apply(hit["id"], sign * body.qty, body.reason, actor=user, note=body.note or "")
    return {"ok": True, "movement": mv, "below_zero": await _below_zero([hit["id"]]) if sign < 0 else []}


@wh_router.post("/docs/{doc_id}/report")
async def wh_report(doc_id: str, payload: dict, user: dict = Depends(require_warehouse)):
    note = str(payload.get("note") or "").strip()[:500]
    if not note:
        raise HTTPException(status_code=400, detail="Write what went wrong.")
    await db.warehouse_docs.update_one({"id": doc_id}, {"$push": {"reports": {
        "at": _now().isoformat(), "by": user.get("email", ""), "line_no": payload.get("line_no"), "note": note}}})
    return {"ok": True}


async def _file_response(doc_id: str, page: int = 1) -> Response:
    """Page 1 is the first upload (file_path); 2.. are the pages added later
    (warehouse_pages.py, doc.pages)."""
    doc = await db.warehouse_docs.find_one({"id": doc_id}, {"_id": 0, "file_path": 1, "pages": 1})
    path = (doc or {}).get("file_path") if page <= 1 else next((p["path"] for p in (doc or {}).get("pages") or [] if p.get("n") == page), "")
    if not path:
        raise HTTPException(status_code=404, detail="No file for this document")
    data, ctype = await asyncio.to_thread(get_object, path)
    return Response(content=data, media_type=ctype,
                    headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@wh_router.get("/docs/{doc_id}/file")
async def wh_file(doc_id: str, page: int = 1, _: dict = Depends(require_warehouse)):
    return await _file_response(doc_id, page)


# ------------------------------------------------------------ admin API ---
wh_admin_router = APIRouter(prefix="/api/admin/warehouse", tags=["warehouse-admin"],
                            dependencies=[Depends(require_admin)])


@wh_admin_router.get("/overview")
async def adm_overview():
    state = await get_state()
    books = await db.books.find(
        {"product_type": {"$nin": ["hamper", "pack"]}},
        {"_id": 0, "id": 1, "title": 1, "isbn": 1, "stock": 1, "wh_stock": 1, "coming_soon": 1}).to_list(5000)
    diffs = [
        {**b, "diff": int(b.get("wh_stock") or 0) - int(b.get("stock") or 0)}
        for b in books if "wh_stock" in b and int(b.get("wh_stock") or 0) != int(b.get("stock") or 0)
    ]
    diffs.sort(key=lambda d: -abs(d["diff"]))
    # Below zero cannot be a shelf. Up to what waiting orders are owed it is
    # expected (pre-orders/backorders take their copies when paid); beyond
    # that the count is wrong and the book needs counting before Go live.
    neg = [b for b in books if int(b.get("wh_stock") or 0) < 0]
    below = []
    if neg:
        owed = await order_stock.owed_by_book(db, since=state.get("started_at"))
        for b in sorted(neg, key=lambda x: int(x["wh_stock"])):
            o = owed.get(b["id"], 0)
            below.append({"id": b["id"], "title": b.get("title", ""), "isbn": b.get("isbn", ""),
                          "wh_stock": int(b["wh_stock"]), "stock": int(b.get("stock") or 0), "owed": o,
                          "unexplained": max(0, -int(b["wh_stock"]) - o),
                          "note": core.below_zero_note(int(b["wh_stock"]), o, int(b.get("stock") or 0), state["mode"])})
    return {**state, "books": len(books), "differences": diffs[:300], "difference_count": len(diffs),
            "below_zero": below, "below_zero_unexplained": sum(1 for b in below if b["unexplained"] > 0)}


# ------------------------------------------------- warehouse inventory ---
# Admin → Warehouse → Inventory (Oct 2026): the warehouse's own counts, with
# the same search / view / edit / export as Admin → Inventory, but every
# change is a MOVEMENT in the ledger (who, when, why) — never a silent
# overwrite. Nothing here deletes: a book leaves the warehouse count only by a
# movement out, and a wrong movement is undone in Movements (24 h).
INV_FIELDS = {"_id": 0, "id": 1, "title": 1, "author": 1, "isbn": 1, "category": 1, "price": 1, "cover_image": 1,
              "stock": 1, "wh_stock": 1, "coming_soon": 1, "pod": 1, "original_price": 1, "edition": 1, "binding": 1,
              "pages": 1, "publication_year": 1, "enabled": 1, "launch_at": 1}


async def _inventory_rows() -> tuple[list, int, dict]:
    from features import _low_stock_threshold
    state = await get_state()
    books = await db.books.find({"product_type": {"$nin": list(NOT_COUNTED)}}, INV_FIELDS).sort("title", 1).to_list(5000)
    owed = await order_stock.owed_by_book(db, since=state.get("started_at")) if state.get("started_at") else {}
    # Copies on the shelf that a paid website order still owns: its parcel
    # went short and the rest is waiting (warehouse_shortship.py). They're
    # already off the count, so a shelf count must leave them out.
    from warehouse_shortship import set_aside_by_book
    aside = await set_aside_by_book()
    last = {r["_id"]: r async for r in db.stock_movements.aggregate([
        {"$match": {"undone": {"$ne": True}}}, {"$sort": {"at": -1}},
        {"$group": {"_id": "$book_id", "at": {"$first": "$at"}, "reason": {"$first": "$reason"}, "n": {"$sum": 1}}}])}
    rows = []
    now = _now()
    for b in books:
        wh = b.get("wh_stock")
        lm = last.get(b["id"]) or {}
        o = int(owed.get(b["id"], 0))
        # kind: book | preorder | pod | launched_empty (warehouse_core.inventory_kind);
        # diff allows for owed copies, so a paid pre-order is not "≠ website".
        rows.append({**b, "wh_stock": int(wh) if wh is not None else None, "stock": int(b.get("stock") or 0),
                     "owed": o, "set_aside": int(aside.get(b["id"], 0)),
                     "diff": core.owed_diff(wh, o, b.get("stock")) or None if wh is not None else None,
                     "kind": core.inventory_kind(b, now),
                     "last_at": lm.get("at"), "last_reason": lm.get("reason"), "moves": int(lm.get("n") or 0)})
    return rows, await _low_stock_threshold(), state


@wh_admin_router.get("/inventory")
async def adm_inventory():
    rows, threshold, state = await _inventory_rows()
    return {"mode": state["mode"], "threshold": threshold, "rows": rows}


@wh_admin_router.get("/inventory/export.csv")
async def adm_inventory_export(user: dict = Depends(require_admin)):
    from csv_export import csv_response
    from inventory_reports import reason_label, status_of
    rows, threshold, state = await _inventory_rows()
    await audit_log(db, "WAREHOUSE_INVENTORY_EXPORT", email=user.get("email", ""), role=user.get("role", ""),
                    meta={"rows": len(rows)})
    return csv_response(
        f"warehouse-inventory-{_now():%Y-%m-%d}.csv",
        ["Title", "Author", "ISBN", "Category", "Price", "Warehouse count", "Website stock", "Owed to orders",
         "Set aside (short parcels)", "Difference", "Status", "Last movement", "Last reason", "Movements"],
        ([r.get("title", ""), r.get("author", ""), r.get("isbn", ""), r.get("category", ""), r.get("price", ""),
          "" if r["wh_stock"] is None else r["wh_stock"], r["stock"], r["owed"], r.get("set_aside", 0),
          "" if r["diff"] is None else r["diff"], status_of(r, threshold),
          (r.get("last_at") or "")[:16], reason_label(r.get("last_reason")), r["moves"]] for r in rows))


async def _category_names() -> dict:
    return {c["id"]: c.get("name", c["id"]) async for c in db.categories.find({}, {"_id": 0, "id": 1, "name": 1}).sort("order", 1)}


@wh_admin_router.get("/inventory/export.xlsx")
async def adm_inventory_xlsx(user: dict = Depends(require_admin)):
    """Founders / internal reports: Summary + Inventory sheets."""
    import inventory_reports as ir
    rows, threshold, state = await _inventory_rows()
    data = await asyncio.to_thread(ir.inventory_xlsx, rows, threshold, state["mode"], await _category_names())
    await audit_log(db, "WAREHOUSE_INVENTORY_EXPORT", email=user.get("email", ""), role=user.get("role", ""),
                    meta={"rows": len(rows), "format": "xlsx"})
    return Response(content=data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="warehouse-inventory-{_now():%Y-%m-%d}.xlsx"',
                             "Cache-Control": "private, no-store"})


def _storage_key(url: str) -> Optional[str]:
    """Our own cover path ('/api/files/oakbridge/covers/x.jpg') -> storage key.
    Only our storage is read; outside URLs are skipped (no fetching the web)."""
    m = re.match(r"^/api/files/([A-Za-z0-9_\-./]+\.(?:jpe?g|png|webp))$", url or "")
    return m.group(1) if m and ".." not in m.group(1) else None


@wh_admin_router.get("/inventory/brochure.pdf")
async def adm_inventory_brochure(category: str = "", available_only: bool = True, covers: bool = True,
                                 user: dict = Depends(require_admin)):
    """Vendor catalogue PDF — titles, MRP, availability; no internal counts."""
    import inventory_reports as ir
    from concurrent.futures import ThreadPoolExecutor
    rows, _, _ = await _inventory_rows()
    rows = [r for r in rows if r.get("enabled") is not False and (not category or r.get("category") == category)]
    if available_only:
        rows = [r for r in rows if ir.availability(r) != "Out of stock"]
    if not rows:
        raise HTTPException(status_code=400, detail="No titles match — try including out-of-stock titles or another category.")
    imgs = None
    if covers:
        keys = {r["id"]: _storage_key(r.get("cover_image") or "") for r in rows}

        def fetch(item):
            bid, key = item
            if not key:
                return bid, None
            try:
                data, _ = get_object(key)
                return bid, ir.thumbnail(data)
            except Exception:  # noqa: BLE001 — a missing cover leaves a gap, never an error
                return bid, None

        def fetch_all():
            with ThreadPoolExecutor(max_workers=8) as pool:
                return {b: d for b, d in pool.map(fetch, keys.items()) if d}
        imgs = await asyncio.to_thread(fetch_all)
    names = await _category_names()
    label = f"{names.get(category, category)} catalogue" if category else "Catalogue"
    data = await asyncio.to_thread(ir.brochure_pdf, rows, names, imgs, title=label)
    await audit_log(db, "WAREHOUSE_BROCHURE", email=user.get("email", ""), role=user.get("role", ""),
                    meta={"rows": len(rows), "category": category, "covers": covers})
    slug = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")
    return Response(content=data, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="oakbridge-{slug}-{_now():%Y-%m}.pdf"',
                             "Cache-Control": "private, no-store"})


class CountBody(BaseModel):
    count: int
    note: str


class AdminMoveBody(BaseModel):
    qty: int
    reason: str
    note: Optional[str] = ""


@wh_admin_router.post("/inventory/{book_id}/count")
async def adm_set_count(book_id: str, body: CountBody, user: dict = Depends(require_admin)):
    """'There are N on the shelf' — saved as the correction that gets there.
    N is what is PHYSICALLY on the shelf; copies set aside for short website
    parcels (already sold, already off the count) are taken out of it, or a
    count would add them back and they'd be sold twice."""
    if not (0 <= body.count <= 100000):
        raise HTTPException(status_code=400, detail="Enter a count between 0 and 1,00,000.")
    from warehouse_shortship import set_aside_by_book
    aside = int((await set_aside_by_book([book_id])).get(book_id, 0))
    note = (body.note or "").strip()
    if len(note) < 3:
        raise HTTPException(status_code=400, detail="Say why (e.g. 'shelf counted 28 Oct').")
    b = await db.books.find_one({"id": book_id, "product_type": {"$nin": list(NOT_COUNTED)}}, {"_id": 0, "wh_stock": 1})
    if not b:
        raise HTTPException(status_code=404, detail="Book not found (packs and hampers are counted per book).")
    diff = (body.count - aside) - int(b.get("wh_stock") or 0)
    if diff == 0:
        return {"ok": True, "unchanged": True, "set_aside": aside}
    mv = await _apply(book_id, diff, "correction_in" if diff > 0 else "correction_out", actor=user,
                      note=(f"Counted in Admin: {note}" + (f" (shelf {body.count} incl. {aside} set aside for short parcels)" if aside else ""))[:300])
    await audit_log(db, "WAREHOUSE_COUNT_SET", email=user.get("email", ""), role=user.get("role", ""),
                    meta={"book": book_id, "count": body.count, "set_aside": aside, "change": diff})
    return {"ok": True, "movement": mv, "set_aside": aside, "below_zero": await _below_zero([book_id]) if diff < 0 else []}


@wh_admin_router.post("/inventory/{book_id}/move")
async def adm_inventory_move(book_id: str, body: AdminMoveBody, user: dict = Depends(require_admin)):
    """Copies in (printer, return) or out (damaged, sample, author copy, offline sale)."""
    if body.reason not in (IN_REASONS | OUT_REASONS) - {"opening"}:
        raise HTTPException(status_code=400, detail="Unknown reason")
    if not (0 < body.qty <= 100000):
        raise HTTPException(status_code=400, detail="Enter a quantity above 0.")
    if not await db.books.find_one({"id": book_id, "product_type": {"$nin": list(NOT_COUNTED)}}, {"_id": 1}):
        raise HTTPException(status_code=404, detail="Book not found (packs and hampers are counted per book).")
    sign = 1 if body.reason in IN_REASONS else -1
    mv = await _apply(book_id, sign * body.qty, body.reason, actor=user, note=f"Admin: {(body.note or '').strip()}"[:300])
    return {"ok": True, "movement": mv, "below_zero": await _below_zero([book_id]) if sign < 0 else []}


@wh_admin_router.get("/docs")
async def adm_docs(limit: int = 100, status: Optional[str] = None, q: Optional[str] = None,
                   direction: Optional[str] = None, practice: Optional[str] = None,
                   date_from: Optional[str] = None, date_to: Optional[str] = None,
                   archived: bool = False):
    """Search documents. Archived (deleted) ones only when asked for."""
    flt: dict = {"archived": True} if archived else {"archived": {"$ne": True}}
    if status:
        flt["status"] = status
        if status == "awaiting_approval":
            flt["practice"] = False
    if direction in ("in", "out", "courier"):
        flt["direction"] = direction
    if practice in ("real", "practice"):
        flt["practice"] = practice == "practice"
    if date_from or date_to:
        rng = {}
        if date_from:
            rng["$gte"] = date_from[:10]
        if date_to:
            rng["$lte"] = date_to[:10] + "T23:59:59.999999+99:99"
        flt["created_at"] = rng
    text = (q or "").strip()[:80]
    if text:
        # Escaped: the search box is user input and must never be a regex.
        rx = {"$regex": re.escape(text), "$options": "i"}
        flt["$or"] = [{"doc_number": rx}, {"party_name": rx}, {"party_author": rx}, {"created_by": rx},
                      {"confirmed_by": rx}, {"parcels.name": rx}, {"parcels.org": rx},
                      {"read_lines.doc_title": rx}]
    return await db.warehouse_docs.find(
        flt, {"_id": 0, "read_error": 0, "read_text": 0}).sort("created_at", -1).to_list(min(max(limit, 1), 500))


def _approval_refusal(user: dict, doc: dict) -> Optional[str]:
    return core.approval_refusal(
        user.get("role") or "", rbac.effective_sections(user), user.get("email", ""),
        doc.get("confirmed_by", ""), rbac.is_superadmin(user.get("role")))


@wh_admin_router.get("/docs/{doc_id}")
async def adm_doc(doc_id: str, user: dict = Depends(require_admin)):
    doc = await db.warehouse_docs.find_one({"id": doc_id}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    doc["movements"] = await db.stock_movements.find({"doc_id": doc_id}, {"_id": 0}).to_list(500)
    doc["lines_view"] = await _lines_view(doc)
    # Shown to the UI so it can explain why there is no Approve button; the
    # approve endpoint re-checks, this is never the control itself.
    doc["approval_refusal"] = _approval_refusal(user, doc) if doc.get("status") == "awaiting_approval" else None
    return doc


class ReviewBody(BaseModel):
    action: str                 # approve | send_back | cancel
    note: Optional[str] = None  # required for send_back / cancel: he must know why


@wh_admin_router.post("/docs/{doc_id}/review")
async def adm_review(doc_id: str, body: ReviewBody, user: dict = Depends(require_admin)):
    """Order-management team: approve a packed carton for shipping, send it
    back to be repacked, or cancel it. Copies were taken off at packing; send
    back and cancel put them back on the count."""
    if body.action not in ("approve", "send_back", "cancel"):
        raise HTTPException(status_code=400, detail="Unknown action")
    note = (body.note or "").strip()[:300]
    if body.action != "approve" and not note:
        raise HTTPException(status_code=400, detail="Write what the warehouse should fix or why it is cancelled.")
    doc = await db.warehouse_docs.find_one({"id": doc_id}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    if doc.get("status") != "awaiting_approval":
        raise HTTPException(status_code=409, detail="This carton is not waiting for approval.")
    why = _approval_refusal(user, doc)
    if why:
        raise HTTPException(status_code=403, detail=why)
    now = _now().isoformat()
    new_status = {"approve": "confirmed", "send_back": "sent_back", "cancel": "cancelled"}[body.action]
    upd = {"status": new_status, "reviewed_at": now, "reviewed_by": user.get("email", ""), "review_note": note}
    if body.action == "approve":
        upd.update({"approved_at": now, "approved_by": user.get("email", "")})
    # Conditional on the status so two people clicking at once cannot both
    # act (e.g. one approves while the other's send-back restores stock).
    res = await db.warehouse_docs.update_one({"id": doc_id, "status": "awaiting_approval"}, {"$set": upd})
    if res.modified_count != 1:
        raise HTTPException(status_code=409, detail="Someone else has just reviewed this carton.")
    restored = 0
    if body.action != "approve":
        for mv in await db.stock_movements.find({"doc_id": doc_id, "undone": False}, {"_id": 0}).to_list(500):
            await _reverse(mv, user)
            restored += -int(mv["qty"])
    await audit_log(db, f"WAREHOUSE_CARTON_{body.action.upper()}", email=user.get("email", ""),
                    role=user.get("role", ""),
                    meta={"doc": doc_id, "number": doc.get("doc_number"), "note": note, "restored": restored})
    return {"ok": True, "status": new_status, "restored": restored}


# ------------------------------------------- admin: create / edit / delete ---
def _office_only(user: dict) -> None:
    """The warehouse login holds the "warehouse" section, which also opens
    /api/admin/warehouse. Changing the record from the office side (edit,
    correct, delete, undo) is the office's job, not the phone's."""
    if user.get("role") == "warehouse":
        raise HTTPException(status_code=403, detail="The warehouse login cannot change documents here.")


@wh_admin_router.post("/docs")
async def adm_create_doc(
    direction: str = Form(...),
    file: Optional[UploadFile] = File(None),
    user: dict = Depends(require_admin),
):
    """Office uploads a Tally invoice / printer bill / courier sheet. It is read
    like a phone upload and waits on the warehouse phone as a job to do."""
    _office_only(user)
    doc = await _create_doc(direction, False, file, user, from_office=True)
    await audit_log(db, "WAREHOUSE_DOC_CREATED_BY_OFFICE", email=user.get("email", ""), role=user.get("role", ""),
                    meta={"doc": doc["id"], "direction": direction})
    return doc


class DocDetailsBody(BaseModel):
    doc_number: Optional[str] = None
    party_name: Optional[str] = None
    party_kind: Optional[str] = None   # out: one of CARTON_KINDS
    note: Optional[str] = None


@wh_admin_router.patch("/docs/{doc_id}")
async def adm_edit_details(doc_id: str, body: DocDetailsBody, user: dict = Depends(require_admin)):
    """Correct a document's details. Stock does not change."""
    _office_only(user)
    doc = await db.warehouse_docs.find_one({"id": doc_id}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    upd: dict = {}
    if body.doc_number is not None:
        upd["doc_number"] = body.doc_number.strip()[:60]
    if body.party_name is not None:
        upd["party_name"] = body.party_name.strip()[:160]
    if body.note is not None:
        upd["office_note"] = body.note.strip()[:500]
    if body.party_kind is not None:
        if doc["direction"] != "out" or body.party_kind not in CARTON_KINDS:
            raise HTTPException(status_code=400, detail="Sale / author copy applies to outgoing invoices only.")
        upd["party_kind"] = body.party_kind
    if not upd:
        return doc
    before = {k: doc.get(k) for k in upd}
    upd.update({"edited_at": _now().isoformat(), "edited_by": user.get("email", "")})
    await db.warehouse_docs.update_one({"id": doc_id}, {"$set": upd})
    # Movement labels follow the document, so ledger reports agree with it.
    mv_set = {}
    if "party_name" in upd and doc["direction"] != "courier":
        mv_set["party"] = upd["party_name"][:120]
    if mv_set:
        await db.stock_movements.update_many({"doc_id": doc_id}, {"$set": mv_set})
    if "party_kind" in upd:
        await db.stock_movements.update_many(
            {"doc_id": doc_id, "reason": {"$in": list(CARTON_KINDS)}},
            {"$set": {"reason": upd["party_kind"]}})
    await audit_log(db, "WAREHOUSE_DOC_EDITED", email=user.get("email", ""), role=user.get("role", ""),
                    meta={"doc": doc_id, "before": before, "after": {k: upd[k] for k in before}})
    return await db.warehouse_docs.find_one({"id": doc_id}, {"_id": 0, "read_error": 0})


class LineFix(BaseModel):
    book_id: str
    qty: int


class LinesBody(BaseModel):
    lines: list[LineFix]
    note: str


@wh_admin_router.post("/docs/{doc_id}/lines")
async def adm_edit_lines(doc_id: str, body: LinesBody, user: dict = Depends(require_admin)):
    """Correct the books / quantities of a synced bill or carton.

    The stock already moved, so the change is posted as correction movements
    for the difference (core.line_corrections) — the history keeps both the
    original and the fix, with who and why. The accuracy score is left alone:
    it measures the reader against what the person confirmed at the time.
    """
    _office_only(user)
    note = (body.note or "").strip()[:300]
    if not note:
        raise HTTPException(status_code=400, detail="Write why the lines are being corrected.")
    doc = await db.warehouse_docs.find_one({"id": doc_id}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    if doc.get("practice") or doc.get("archived") or doc["direction"] not in ("in", "out") \
            or doc["status"] not in ("confirmed", "awaiting_approval"):
        raise HTTPException(status_code=409, detail=(
            "Only a synced printer bill or carton can be corrected here "
            "(practice runs, drafts, courier sheets and undone documents cannot)."))
    if any(ln.qty < 0 or ln.qty > 100000 for ln in body.lines):
        raise HTTPException(status_code=400, detail="Quantities must be between 0 and 1,00,000.")
    ids = {ln.book_id for ln in body.lines}
    found = {b["id"] async for b in db.books.find({"id": {"$in": list(ids)}}, {"_id": 0, "id": 1})}
    if ids - found:
        raise HTTPException(status_code=400, detail="One of the books no longer exists.")
    moves = await db.stock_movements.find({"doc_id": doc_id, "undone": False},
                                          {"_id": 0, "book_id": 1, "qty": 1}).to_list(1000)
    sign = 1 if doc["direction"] == "in" else -1
    diffs = core.line_corrections(moves, [(ln.book_id, ln.qty) for ln in body.lines], sign)
    for bid, d in diffs.items():
        await _apply(bid, d, "correction_in" if d > 0 else "correction_out", actor=user, doc_id=doc_id,
                     party=doc.get("party_name", ""), note=f"Edited in Admin: {note}")
    new_lines = [{"line_no": None, "book_id": ln.book_id, "qty": ln.qty, "include": ln.qty > 0}
                 for ln in body.lines]
    upd = {"confirmed_lines": new_lines, "lines_edited_at": _now().isoformat(),
           "lines_edited_by": user.get("email", ""), "lines_edit_note": note}
    if not doc.get("original_confirmed_lines"):
        upd["original_confirmed_lines"] = doc.get("confirmed_lines") or []
    await db.warehouse_docs.update_one({"id": doc_id}, {"$set": upd})
    await audit_log(db, "WAREHOUSE_DOC_LINES_CORRECTED", email=user.get("email", ""), role=user.get("role", ""),
                    meta={"doc": doc_id, "diffs": diffs, "note": note})
    return {"ok": True, "changes": diffs}


class ParcelLine(BaseModel):
    book_id: str
    qty: int


class ParcelEditBody(BaseModel):
    kind: Optional[str] = None          # dealer_order | author_copy | free_copy
    name: Optional[str] = None
    org: Optional[str] = None
    lines: list[ParcelLine]
    note: str


@wh_admin_router.post("/docs/{doc_id}/parcels/{no}")
async def adm_edit_parcel(doc_id: str, no: int, body: ParcelEditBody, user: dict = Depends(require_admin)):
    """Correct ONE parcel of a synced courier sheet — the books, quantities,
    who it went to and what kind of parcel it was (Nov 2026: "edit the orders
    going to dealers for internal record keeping").

    Stock already moved, so a quantity change is posted as the DIFFERENCE with
    the parcel's own reason (a dealer parcel 3 → 5 is two more copies sold),
    and changing the kind (free copy → phone / dealer order) relabels the
    parcel's movements so sales and sample reports agree. Website-order
    parcels are not edited here — their copies follow the order itself.
    The original parcel is kept (original_confirmed_parcels) and audited."""
    _office_only(user)
    note = (body.note or "").strip()[:300]
    if len(note) < 3:
        raise HTTPException(status_code=400, detail="Write why this parcel is being corrected.")
    doc = await db.warehouse_docs.find_one({"id": doc_id}, {"_id": 0})
    if not doc or doc["direction"] != "courier":
        raise HTTPException(status_code=404, detail="Courier sheet not found")
    if doc.get("practice") or doc.get("archived") or doc["status"] != "confirmed":
        raise HTTPException(status_code=409, detail="Only a courier sheet the warehouse has confirmed can be corrected here.")
    parcels = [dict(p) for p in doc.get("confirmed_parcels") or []]
    idx = next((i for i, p in enumerate(parcels) if p.get("no") == no), None)
    if idx is None:
        raise HTTPException(status_code=404, detail="Parcel not found")
    old = parcels[idx]
    if old.get("kind") not in COURIER_DEDUCT:
        raise HTTPException(status_code=409, detail="Website-order (or not-sent) parcels can't be edited here — their copies follow the order.")
    kind = body.kind or old["kind"]
    if kind not in COURIER_DEDUCT:
        raise HTTPException(status_code=400, detail="Choose phone / dealer order, author copy or free copy.")
    if any(ln.qty < 0 or ln.qty > 100000 for ln in body.lines):
        raise HTTPException(status_code=400, detail="Quantities must be between 0 and 1,00,000.")
    ids = {ln.book_id for ln in body.lines}
    found = {b["id"] async for b in db.books.find({"id": {"$in": list(ids)}, "product_type": {"$nin": list(NOT_COUNTED)}}, {"_id": 0, "id": 1})}
    if ids - found:
        raise HTTPException(status_code=400, detail="One of the books doesn't exist (or is a pack / hamper — list its books).")
    read = next((p for p in doc.get("parcels") or [] if p.get("no") == no), {}) or {}
    old_who = ", ".join(x for x in (old.get("name") or read.get("name"), old.get("org") or read.get("org")) if x) or f"Parcel {no}"
    name = (body.name if body.name is not None else (old.get("name") or read.get("name") or "")).strip()[:120]
    org = (body.org if body.org is not None else (old.get("org") or read.get("org") or "")).strip()[:120]
    who = ", ".join(x for x in (name, org) if x) or f"Parcel {no}"
    # 1) kind / recipient: relabel what this parcel already moved
    old_reason, new_reason = COURIER_DEDUCT[old["kind"]], COURIER_DEDUCT[kind]
    if old_reason != new_reason or who != old_who:
        # Movements carry the sheet + recipient + reason, not the parcel
        # number, so a relabel would also catch ANOTHER parcel on this sheet
        # to the same person of the same kind. Refuse that one case rather
        # than silently relabel the wrong parcel's copies (quantities can
        # still be corrected — those post as new, parcel-noted movements).
        for p2 in parcels:
            if p2.get("no") == no or p2.get("kind") not in COURIER_DEDUCT or COURIER_DEDUCT[p2["kind"]] != old_reason:
                continue
            r2 = next((p for p in doc.get("parcels") or [] if p.get("no") == p2.get("no")), {}) or {}
            who2 = ", ".join(x for x in (p2.get("name") or r2.get("name"), p2.get("org") or r2.get("org")) if x) or f"Parcel {p2.get('no')}"
            if who2 == old_who:
                raise HTTPException(status_code=409, detail=f"Parcel {p2.get('no')} on this sheet went to the same recipient as the same kind — "
                                    "the type or recipient can't be changed here without mixing the two up. Change the copies only, "
                                    "or correct it with a stock adjustment.")
        await db.stock_movements.update_many({"doc_id": doc_id, "party": old_who, "reason": old_reason, "undone": False},
                                             {"$set": {"reason": new_reason, "party": who[:120]}})
    # 2) quantities: post the difference
    was: dict = {}
    for ln in old.get("lines") or []:
        ln = ln if isinstance(ln, dict) else ln.model_dump()
        if ln.get("include") and ln.get("book_id") and int(ln.get("qty") or 0) > 0:
            was[ln["book_id"]] = was.get(ln["book_id"], 0) + int(ln["qty"])
    now_q: dict = {}
    for ln in body.lines:
        if ln.qty > 0:
            now_q[ln.book_id] = now_q.get(ln.book_id, 0) + ln.qty
    diffs = {b: now_q.get(b, 0) - was.get(b, 0) for b in set(was) | set(now_q) if now_q.get(b, 0) != was.get(b, 0)}
    for bid, d in diffs.items():
        await _apply(bid, -d, new_reason, actor=user, doc_id=doc_id, party=who, note=f"Parcel {no} edited in Admin: {note}")
    parcels[idx] = {**old, "kind": kind, "name": name, "org": org,
                    "lines": [{"line_no": None, "book_id": b, "qty": q, "include": True} for b, q in now_q.items()],
                    "edited_at": _now().isoformat(), "edited_by": user.get("email", ""), "edit_note": note}
    upd = {"confirmed_parcels": parcels}
    if not doc.get("original_confirmed_parcels"):
        upd["original_confirmed_parcels"] = doc.get("confirmed_parcels") or []
    await db.warehouse_docs.update_one({"id": doc_id}, {"$set": upd})
    # The office run this sheet came from (Courier labels) shows the same
    # parcel, so it is kept in step — one record of what went to whom.
    run = await db.courier_runs.find_one({"doc_id": doc_id}, {"_id": 0, "id": 1, "parcels": 1})
    if run and 0 < no <= len(run.get("parcels") or []):
        titles = {b["id"]: b.get("title", "") async for b in db.books.find({"id": {"$in": list(now_q)}}, {"_id": 0, "id": 1, "title": 1})}
        rps = list(run["parcels"])
        rps[no - 1] = {**rps[no - 1], "kind": kind, "name": name, "org": org,
                       "lines": [{"book_id": b, "label": titles.get(b, ""), "qty": q} for b, q in now_q.items()]}
        await db.courier_runs.update_one({"id": run["id"]}, {"$set": {"parcels": rps, "edited_after_packing_at": _now().isoformat()}})
    await audit_log(db, "WAREHOUSE_PARCEL_EDITED", email=user.get("email", ""), role=user.get("role", ""),
                    meta={"doc": doc_id, "parcel": no, "kind": [old["kind"], kind], "to": [old_who, who], "diffs": diffs, "note": note})
    return {"ok": True, "changes": diffs, "kind": kind, "party": who}


@wh_admin_router.delete("/docs/{doc_id}")
async def adm_delete_doc(doc_id: str, user: dict = Depends(require_admin)):
    """Safe delete (superadmin — require_admin enforces that for DELETE).

    Practice runs and unfinished drafts never moved stock: removed for good,
    file included. Anything that moved stock is reversed and ARCHIVED, never
    erased, so every past stock number still traces to a document.
    """
    _office_only(user)
    doc = await db.warehouse_docs.find_one({"id": doc_id}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    if doc.get("shipped_at"):
        raise HTTPException(status_code=409, detail=(
            "This carton has been shipped — its copies are not on the shelf. Record a return instead."))
    live = await db.stock_movements.find({"doc_id": doc_id, "undone": False}, {"_id": 0}).to_list(1000)
    if (doc.get("practice") or doc["status"] == "draft") and not live:
        res = await db.warehouse_docs.delete_one({"id": doc_id, "status": doc["status"]})
        if res.deleted_count != 1:
            raise HTTPException(status_code=409, detail="This document has just changed — refresh.")
        for fp in [doc.get("file_path")] + [p.get("path") for p in doc.get("pages") or []]:
            if not fp:
                continue
            try:
                await asyncio.to_thread(delete_object, fp)
            except Exception:  # noqa: BLE001 — record is gone; an orphan file is harmless
                log.warning("warehouse: could not delete file %s", fp)
        await audit_log(db, "WAREHOUSE_DOC_DELETED", email=user.get("email", ""), role=user.get("role", ""),
                        meta={"doc": doc_id, "practice": doc.get("practice"), "status": doc["status"]})
        return {"ok": True, "deleted": True, "reversed": 0}
    # Claim first (conditional on the status we read) so a concurrent review
    # or a second click cannot reverse the same movements twice.
    claim = await db.warehouse_docs.update_one(
        {"id": doc_id, "status": doc["status"], "archived": {"$ne": True}},
        {"$set": {"archived": True, "archived_at": _now().isoformat(), "archived_by": user.get("email", ""),
                  "status_before_archive": doc["status"],
                  # Anything that held its invoice (synced, awaiting, sent back)
                  # becomes UNDONE, so the same file can be uploaded again.
                  "status": "undone" if live or doc["status"] in TAKEN_STATUSES else doc["status"]}})
    if claim.modified_count != 1:
        raise HTTPException(status_code=409, detail="This document has just changed — refresh.")
    reversed_units = 0
    for mv in live:
        await _reverse(mv, user)
        reversed_units += -int(mv["qty"])
    if doc["direction"] == "courier":
        # Website orders linked by this sheet are no longer "packed".
        await db.orders.update_many({"warehouse_doc_id": doc_id},
                                    {"$set": {"warehouse_doc_id": "", "warehouse_packed_at": ""}})
    await audit_log(db, "WAREHOUSE_DOC_ARCHIVED", email=user.get("email", ""), role=user.get("role", ""),
                    meta={"doc": doc_id, "number": doc.get("doc_number"), "movements_reversed": len(live),
                          "net_units_reversed": reversed_units})
    return {"ok": True, "deleted": False, "archived": True, "reversed": len(live)}


@wh_admin_router.post("/docs/{doc_id}/restore")
async def adm_restore_doc(doc_id: str, user: dict = Depends(require_superadmin)):
    """Bring an archived document back into the list. Its stock stays
    reversed (it shows as UNDONE); re-upload it if it should count again."""
    res = await db.warehouse_docs.update_one(
        {"id": doc_id, "archived": True},
        {"$set": {"archived": False, "restored_at": _now().isoformat(), "restored_by": user.get("email", "")}})
    if res.modified_count != 1:
        raise HTTPException(status_code=409, detail="This document is not archived.")
    await audit_log(db, "WAREHOUSE_DOC_RESTORED", email=user.get("email", ""), role=user.get("role", ""),
                    meta={"doc": doc_id})
    return {"ok": True}


@wh_admin_router.get("/docs/{doc_id}/file")
async def adm_file(doc_id: str, page: int = 1):
    return await _file_response(doc_id, page)


@wh_admin_router.get("/movements")
async def adm_movements(book_id: Optional[str] = None, limit: int = 200, q: Optional[str] = None,
                        before: Optional[str] = None):
    """The ledger, newest first, a page at a time: `before` = the `at` of the
    oldest row already shown, for "Load older" (Dec 2026 — the screen used to
    stop at the newest 200, so history seemed to begin on 2 Dec; nothing older
    was missing from the ledger). `q` searches everything a person would look
    for: the book (title, ISBN, author), its category (id or name), who made
    the movement, the party, the reason, the note, and the document or order
    number it belongs to. Each row comes back with its book's category."""
    flt: dict = {"book_id": book_id} if book_id else {}
    if before:
        # $lte, not $lt: one document's movements can share a timestamp, and a
        # page boundary there would skip the rest. The screen drops repeats by id.
        flt["at"] = {"$lte": str(before)[:40]}
    text = (q or "").strip()[:80]
    if text:
        # Escaped: the search box is user input and must never be a regex.
        rx = {"$regex": re.escape(text), "$options": "i"}
        cat_ids = [c["id"] async for c in db.categories.find({"$or": [{"id": rx}, {"name": rx}]}, {"_id": 0, "id": 1})]
        book_ids = [b["id"] async for b in db.books.find(
            {"$or": [{"title": rx}, {"isbn": rx}, {"author": rx}, {"category": rx},
                     *([{"category": {"$in": cat_ids}}] if cat_ids else [])]},
            {"_id": 0, "id": 1}).limit(2000)]
        doc_ids = [d["id"] async for d in db.warehouse_docs.find(
            {"$or": [{"doc_number": rx}, {"party_name": rx}]}, {"_id": 0, "id": 1}).limit(2000)]
        ors = [{"title": rx}, {"isbn": rx}, {"by": rx}, {"party": rx}, {"reason": rx}, {"note": rx}, {"doc_id": rx}]
        if book_ids:
            ors.append({"book_id": {"$in": book_ids}})
        if doc_ids:
            ors.append({"doc_id": {"$in": doc_ids}})
        flt["$or"] = ors
    moves = await db.stock_movements.find(flt, {"_id": 0}).sort("at", -1).to_list(min(max(limit, 1), 1000))
    ids = list({m["book_id"] for m in moves if m.get("book_id")})
    cats = {c["id"]: c.get("name") or c["id"] async for c in db.categories.find({}, {"_id": 0, "id": 1, "name": 1})}
    book_cat = {b["id"]: b.get("category") or "" async for b in db.books.find(
        {"id": {"$in": ids}}, {"_id": 0, "id": 1, "category": 1})}
    for m in moves:
        c = book_cat.get(m.get("book_id"), "")
        m["category"] = cats.get(c, c)
    return moves


async def _reverse(mv: dict, user: dict) -> None:
    await db.books.update_one({"id": mv["book_id"]}, {"$inc": {"wh_stock": -mv["qty"]}})
    if mv.get("touched_stock"):
        if mv["qty"] < 0:
            await db.books.update_one({"id": mv["book_id"]}, {"$inc": {"stock": -mv["qty"]}})
        else:
            # Undoing copies IN: some may already be sold or given to waiting
            # orders. Website stock stops at 0; the warehouse count (which went
            # down by the full amount above) shows the shortfall.
            for _ in range(3):
                cur = await db.books.find_one({"id": mv["book_id"]}, {"_id": 0, "stock": 1})
                have = int((cur or {}).get("stock") or 0)
                take = min(have, mv["qty"])
                if take <= 0:
                    break
                r = await db.books.update_one({"id": mv["book_id"], "stock": have}, {"$inc": {"stock": -take}})
                if r.modified_count == 1:
                    break
    await db.stock_movements.update_one({"id": mv["id"]}, {"$set": {
        "undone": True, "undone_by": user.get("email", ""), "undone_at": _now().isoformat()}})


@wh_admin_router.post("/docs/{doc_id}/undo")
async def adm_undo_doc(doc_id: str, user: dict = Depends(require_admin)):
    _office_only(user)
    doc = await db.warehouse_docs.find_one({"id": doc_id}, {"_id": 0})
    if not doc or doc["status"] != "confirmed":
        raise HTTPException(status_code=409, detail="Only a synced document can be undone.")
    # An approved carton's clock starts at approval, not at packing.
    if _now() - datetime.fromisoformat(doc.get("approved_at") or doc["confirmed_at"]) > timedelta(hours=UNDO_HOURS):
        raise HTTPException(status_code=409, detail=f"Undo is only possible within {UNDO_HOURS} hours.")
    if doc.get("shipped_at"):
        raise HTTPException(status_code=409, detail="This carton has been shipped — record a return instead.")
    for mv in await db.stock_movements.find({"doc_id": doc_id, "undone": False}, {"_id": 0}).to_list(500):
        await _reverse(mv, user)
    await db.warehouse_docs.update_one({"id": doc_id}, {"$set": {"status": "undone", "undone_by": user.get("email", "")}})
    await audit_log(db, "WAREHOUSE_DOC_UNDONE", email=user.get("email", ""), role=user.get("role", ""),
                    meta={"doc": doc_id, "number": doc.get("doc_number")})
    return {"ok": True}


@wh_admin_router.post("/movements/{mv_id}/undo")
async def adm_undo_move(mv_id: str, user: dict = Depends(require_admin)):
    _office_only(user)
    mv = await db.stock_movements.find_one({"id": mv_id}, {"_id": 0})
    # Website order/return movements follow the order's status (order_stock.py);
    # undoing one here would leave the ledger disagreeing with the order.
    if not mv or mv.get("undone") or mv.get("reason") in ("website_order", "website_return", "opening"):
        raise HTTPException(status_code=409, detail="This movement cannot be undone here.")
    if mv.get("reason") in ("amazon_mp", "flipkart_mp"):
        # Per-date ledger (warehouse_marketplace.py) must stay in step: undo the
        # whole sheet, or fix the sheet and upload it again.
        raise HTTPException(status_code=409, detail="Amazon / Flipkart sheet lines are undone as a whole sheet (Warehouse → Amazon / Flipkart sheets), or fix the sheet and upload it again.")
    if _now() - datetime.fromisoformat(mv["at"]) > timedelta(hours=UNDO_HOURS):
        raise HTTPException(status_code=409, detail=f"Undo is only possible within {UNDO_HOURS} hours.")
    await _reverse(mv, user)
    return {"ok": True}


@wh_admin_router.post("/docs/{doc_id}/test-case")
async def adm_test_case(doc_id: str, payload: dict, user: dict = Depends(require_admin)):
    _office_only(user)
    await db.warehouse_docs.update_one({"id": doc_id}, {"$set": {"test_case": bool(payload.get("on"))}})
    return {"ok": True}


@wh_admin_router.get("/accuracy")
async def adm_accuracy(days: int = 30):
    """Error rate of the automated reading, from what people had to correct."""
    since = (_now() - timedelta(days=max(1, days))).isoformat()
    docs = await db.warehouse_docs.find(
        {"status": {"$in": ["confirmed", "undone", "awaiting_approval", "sent_back", "cancelled"]},
         "confirmed_at": {"$gte": since}},
        {"_id": 0, "id": 1, "direction": 1, "source": 1, "party_name": 1, "metrics": 1,
         "seconds_to_confirm": 1, "confirmed_at": 1, "practice": 1, "doc_number": 1,
         "total_matches": 1, "reports": 1}).to_list(5000)
    groups: dict = {}
    for d in docs:
        if not d.get("metrics"):
            continue
        for key in ("all", f'{d["direction"]}:{d.get("source")}', f'party:{d.get("party_name") or "?"}'):
            g = groups.setdefault(key, {"docs": 0, "lines": 0, "correct": 0, "wrong_book": 0,
                                        "wrong_qty": 0, "missed": 0, "extra": 0, "seconds": 0})
            m = d["metrics"]
            g["docs"] += 1
            g["seconds"] += int(d.get("seconds_to_confirm") or 0)
            for k in ("lines", "correct", "wrong_book", "wrong_qty", "missed", "extra"):
                g[k] += int(m.get(k) or 0)
    for g in groups.values():
        g["accuracy"] = round(g["correct"] / g["lines"], 4) if g["lines"] else None
        g["avg_seconds"] = round(g["seconds"] / g["docs"]) if g["docs"] else None
    recent = [d for d in docs if d.get("metrics") and d["metrics"].get("correct") != d["metrics"].get("lines")]
    recent.sort(key=lambda d: d["confirmed_at"], reverse=True)
    manual = sum(1 for d in docs if not d.get("metrics"))
    return {"days": days, "groups": groups, "manual_docs": manual, "corrections": recent[:30],
            "reports": [d for d in docs if d.get("reports")][:30]}


@wh_admin_router.post("/replay")
async def adm_replay(user: dict = Depends(require_admin)):
    """Re-read every test case with today's parser; score against the confirmed answer."""
    out = []
    for d in await db.warehouse_docs.find({"test_case": True}, {"_id": 0}).to_list(200):
        if not d.get("file_path"):
            continue
        try:
            data, _ = await asyncio.to_thread(get_object, d["file_path"])
            res = await read_document(data, d.get("file_type") or "pdf", d["direction"],
                                      await _catalogue() if d["direction"] == "courier" else None)
            if d["direction"] == "courier":
                sugg = [ln for p in await _suggest_parcels(res["parcels"]) for ln in p["lines"]]
            else:
                sugg = await _suggest(res["rows"], await _catalogue())
            m = core.score_corrections(
                [{"line_no": s["line_no"], "book_id": s["book_id"], "qty": s["qty"], "include": s["include"]} for s in sugg],
                d.get("confirmed_lines") or [])
            out.append({"id": d["id"], "doc_number": d.get("doc_number"), "accuracy": m["accuracy"],
                        "was": (d.get("metrics") or {}).get("accuracy"), "details": m["details"]})
        except Exception as e:  # noqa: BLE001
            out.append({"id": d["id"], "doc_number": d.get("doc_number"), "error": str(e)[:200]})
    return {"cases": out}


class ResetBody(BaseModel):
    dry_run: bool = True
    expected: Optional[int] = None   # number of books the superadmin confirmed


@wh_admin_router.post("/reset-from-sheet")
async def adm_reset_from_sheet(body: ResetBody, user: dict = Depends(require_superadmin)):
    """Trial re-baseline: make every book's warehouse count equal the stock
    sheet (the team's own warehouse count), as it stands on the website after
    the last sheet sync.

    WHY: the trial's counts were copied from the website on day one and have
    drifted wherever stock moved in the sheet but not on the warehouse screen
    (a printer delivery typed only into the sheet, say). The sheet is the
    warehouse's count, so it is the right number to start again from.

    Target per book = website stock − copies owed to waiting paid orders
    (pre-orders / backorders take their copies off the warehouse count when
    paid; the sheet does not know about them). Each change is a correction
    movement with this reason, so the ledger still adds up and the history
    shows exactly what was reset, when and by whom. Hampers and packs are
    not counted by the warehouse and are left alone. Trial only: once live,
    the warehouse count IS the stock and the sheet is retired."""
    state = await get_state()
    if state["mode"] != "trial":
        raise HTTPException(status_code=409, detail="Only during the trial — once live, the warehouse count is the stock.")
    owed = await order_stock.owed_by_book(db)
    books = await db.books.find(
        {"product_type": {"$nin": list(NOT_COUNTED)}},
        {"_id": 0, "id": 1, "title": 1, "isbn": 1, "stock": 1, "wh_stock": 1, "coming_soon": 1}).to_list(5000)
    changes = []
    for b in books:
        target = int(b.get("stock") or 0) - int(owed.get(b["id"], 0))
        cur = int(b.get("wh_stock") or 0)
        if target != cur:
            changes.append({"id": b["id"], "title": b.get("title", ""), "isbn": b.get("isbn", ""),
                            "warehouse": cur, "sheet": int(b.get("stock") or 0), "owed": int(owed.get(b["id"], 0)),
                            "target": target, "diff": target - cur})
    changes.sort(key=lambda c: -abs(c["diff"]))
    if body.dry_run:
        return {"books": len(books), "changes": changes, "count": len(changes)}
    if body.expected is not None and body.expected != len(changes):
        raise HTTPException(status_code=409, detail=f"The numbers changed ({len(changes)} books now differ) — preview again.")
    stamp = _now().strftime("%d %b %Y %H:%M")
    for c in changes:
        await _apply(c["id"], c["diff"], "correction_in" if c["diff"] > 0 else "correction_out", actor=user,
                     touch_stock=False, note=f"Reset from the stock sheet ({stamp}): {c['warehouse']} → {c['target']}")
    await audit_log(db, "WAREHOUSE_RESET_FROM_SHEET", email=user.get("email", ""), role=user.get("role", ""),
                    meta={"books": len(changes), "net": sum(c["diff"] for c in changes)})
    return {"ok": True, "reset": len(changes)}


class ModeBody(BaseModel):
    mode: str  # trial | live | off
    # Go live with a "should" item still open: the superadmin says why (logged).
    override_reason: Optional[str] = None


GO_LIVE_DAYS = 14


async def go_live_checks() -> dict:
    """Pre-launch checklist for Go live (Admin → Warehouse → Trial).

    "must" items block Go live — going live with them open would put wrong
    numbers on the website at once. "should" items are about whether the
    team's habits are in place; a superadmin may go live past them by giving
    a reason, which is logged. All counted live from the data, never cached.
    """
    state = await get_state()
    now = _now()
    since = (now - timedelta(days=GO_LIVE_DAYS)).isoformat()
    ov = await adm_overview()
    # A difference equal to the copies owed to waiting orders is expected:
    # the warehouse took them off when paid, the website gives them out when
    # filled — exactly what Go live settles (stock = count + owed). Only the
    # rest is a real mismatch.
    owed = await order_stock.owed_by_book(db, since=state.get("started_at")) if state.get("started_at") else {}
    real_diff = [d for d in ov.get("differences") or [] if int(d.get("wh_stock") or 0) + owed.get(d["id"], 0) != int(d.get("stock") or 0)]
    # "Never counted" = a book the warehouse has no number for at all —
    # almost always a title added AFTER the trial started (the opening count
    # only covered books that existed then). Books with no copies BY DESIGN
    # (a live pre-order, print on demand at 0) have nothing on a shelf to
    # count, so they don't block Go live; everything else needs one count.
    never_books = [b async for b in db.books.find(
        {"product_type": {"$nin": list(NOT_COUNTED)}, "wh_stock": {"$exists": False}},
        {"_id": 0, "id": 1, "title": 1, "stock": 1, "coming_soon": 1, "launch_at": 1, "pod": 1})
        if core.inventory_kind(b, now) not in ("preorder", "pod")]
    never = len(never_books)
    printer = await db.stock_movements.count_documents({"reason": "printer", "undone": {"$ne": True}, "at": {"$gte": since}})
    reset_days = sorted({str(m.get("at"))[:10] async for m in db.stock_movements.find(
        {"note": {"$regex": "^Reset from the stock sheet"}, "at": {"$gte": since}}, {"_id": 0, "at": 1})})
    stale = (now - timedelta(days=2)).isoformat()
    drafts = await db.warehouse_docs.count_documents({"status": "draft", "practice": False, "archived": {"$ne": True},
                                                      "created_at": {"$lt": stale}})
    waiting = await db.warehouse_docs.count_documents({"status": "awaiting_approval", "practice": False})
    acc = (await adm_accuracy(days=30)).get("groups", {}).get("all") or {}
    started = state.get("started_at")
    trial_days = (now - datetime.fromisoformat(started)).days if started else 0
    checks = [
        {"key": "trial", "level": "must", "ok": state["mode"] == "trial",
         "label": "The trial is running", "detail": f"Mode: {state['mode']}", "fix": "Start the trial first."},
        {"key": "counted", "level": "must", "ok": never == 0,
         "label": "Every book has a warehouse count",
         "detail": (f"{never} book(s) have no warehouse count yet: " + ", ".join((b.get("title") or "")[:30] for b in never_books[:3])
                    + ("…" if never > 3 else "")) if never else "All books counted",
         "fix": "These were added after the trial started, so the opening count missed them. Count the copies on the shelf, "
                "then Inventory → click 'never counted' → Edit → type the number in 'Set count' → Save (0 if none)."},
        {"key": "match", "level": "must", "ok": not real_diff,
         "label": "Warehouse and website counts match (allowing for copies owed to waiting orders)",
         "detail": (f"{len(real_diff)} book(s) differ: " + ", ".join((d.get("title") or "")[:30] for d in real_diff[:3])
                    + ("…" if len(real_diff) > 3 else "")) if real_diff else "All match",
         "fix": "Inventory → '≠ Website' → count those books and save the counts."},
        {"key": "below_zero", "level": "must", "ok": ov["below_zero_unexplained"] == 0,
         "label": "No unexplained counts below zero",
         "detail": f"{ov['below_zero_unexplained']} book(s)" if ov["below_zero_unexplained"] else "None",
         "fix": "Count the books listed under 'Below zero' and save a correction."},
        {"key": "trial_length", "level": "should", "ok": trial_days >= GO_LIVE_DAYS,
         "label": f"Trial has run at least {GO_LIVE_DAYS} days", "detail": f"{trial_days} day(s) so far",
         "fix": "Keep running the trial."},
        {"key": "printer", "level": "should", "ok": printer > 0,
         "label": f"Printer deliveries booked in on the phone (last {GO_LIVE_DAYS} days)",
         "detail": f"{printer} booked in" if printer else "None booked in",
         "fix": "Book every delivery in with 'Books arrived from printer' — after going live, a delivery not booked in never reaches the website."},
        {"key": "no_reset", "level": "should", "ok": not reset_days,
         "label": f"No reset from the stock sheet needed (last {GO_LIVE_DAYS} days)",
         "detail": ("Reset on " + ", ".join(reset_days)) if reset_days else "No resets",
         "fix": "A reset means the counts drifted. Run two weeks without one."},
        {"key": "drafts", "level": "should", "ok": drafts == 0,
         "label": "No unfinished scans older than 2 days", "detail": f"{drafts} unfinished" if drafts else "None",
         "fix": "Bills & invoices → status: draft → confirm the real ones, delete the duplicates."},
        {"key": "approvals", "level": "should", "ok": waiting == 0,
         "label": "No cartons waiting for approval", "detail": f"{waiting} waiting" if waiting else "None",
         "fix": "To approve → approve or send back."},
        {"key": "accuracy", "level": "should", "ok": (acc.get("accuracy") or 0) >= 0.85 and (acc.get("docs") or 0) >= 10,
         "label": "Document reading at least 85% right (last 30 days, 10+ documents)",
         "detail": (f"{round((acc.get('accuracy') or 0) * 100)}% over {acc.get('docs', 0)} documents") if acc.get("docs") else "No documents yet",
         "fix": "Keep confirming documents on the phone; see the Accuracy tab."},
    ]
    must_open = [c["key"] for c in checks if c["level"] == "must" and not c["ok"]]
    should_open = [c["key"] for c in checks if c["level"] == "should" and not c["ok"]]
    return {"checks": checks, "ready": not must_open, "must_open": must_open, "should_open": should_open,
            "checked_at": now.isoformat()}


@wh_admin_router.get("/go-live-check")
async def adm_go_live_check():
    return await go_live_checks()


@wh_admin_router.post("/mode")
async def adm_mode(body: ModeBody, user: dict = Depends(require_superadmin)):
    """Superadmin: start the trial, go live, or stop."""
    state = await get_state()
    now = _now().isoformat()
    if body.mode == "trial":
        if state["mode"] == "off":
            # Day one: the warehouse count starts from today's website stock,
            # recorded as an "opening" movement per book so the ledger adds up.
            books = await db.books.find(
                {"product_type": {"$nin": ["hamper", "pack"]}}, {"_id": 0, "id": 1, "isbn": 1, "title": 1, "stock": 1}
            ).to_list(5000)
            moves = []
            for b in books:
                qty = int(b.get("stock") or 0)
                await db.books.update_one({"id": b["id"]}, {"$set": {"wh_stock": qty}})
                moves.append({"id": str(uuid.uuid4()), "at": now, "book_id": b["id"], "isbn": b.get("isbn", ""),
                              "title": (b.get("title") or "")[:120], "qty": qty, "reason": "opening", "doc_id": "",
                              "party": "", "note": "Trial start: copied from website stock", "mode": "trial",
                              "touched_stock": False, "released_preorder": False,
                              "by": user.get("email", ""), "undone": False})
            if moves:
                await db.stock_movements.insert_many(moves)
        fields = {"mode": "trial", "started_at": state.get("started_at") or now}
    elif body.mode == "live":
        if state["mode"] != "trial":
            raise HTTPException(status_code=409, detail="Start the trial first.")
        # Pre-launch checklist, enforced here as well as shown on screen.
        chk = await go_live_checks()
        if chk["must_open"]:
            raise HTTPException(status_code=409, detail={"code": "go_live_blocked", "checks": chk["checks"],
                                                         "msg": "Not ready to go live — fix the items marked 'must' first."})
        reason = (body.override_reason or "").strip()
        if chk["should_open"] and len(reason) < 10:
            raise HTTPException(status_code=409, detail={"code": "go_live_needs_reason", "checks": chk["checks"],
                                                         "msg": "Some checks are still open. Give a reason (10+ characters) to go live anyway."})
        # The warehouse becomes the stock master: its counts go onto the site.
        # Books only — hampers and packs keep their own website stock (the
        # warehouse never counted them; see _not_tracked).
        #
        # The warehouse count is already net of copies owed to waiting orders
        # (pre-orders/backorders), while those orders still show as owed on
        # the website side. So the site gets count + owed, and the owed
        # copies are then handed to those orders — otherwise they would be
        # taken off twice, once now and again when they are filled.
        owed = await order_stock.owed_by_book(db, since=state.get("started_at"))
        async for b in db.books.find({"wh_stock": {"$exists": True}, "product_type": {"$nin": list(NOT_COUNTED)}},
                                     {"_id": 0, "id": 1, "wh_stock": 1}):
            o = owed.get(b["id"], 0)
            await db.books.update_one({"id": b["id"]},
                                      {"$set": {"stock": max(0, int(b.get("wh_stock") or 0) + o)}})
        # Fill every waiting order (also ones paid before the trial, which the
        # warehouse count does not know about — record_fill takes those off).
        # Mode is still "trial" here, so record_fill's ledger write is allowed.
        for bid in set(owed) | set((await order_stock.owed_by_book(db)).keys()):
            await order_stock.fill_waiting_orders(db, bid, by="go-live")
        fields = {"mode": "live", "live_at": now}
    elif body.mode == "off":
        fields = {"mode": "off"}
    else:
        raise HTTPException(status_code=400, detail="mode must be trial, live or off")
    await db.integrations.update_one({"key": STATE_KEY}, {"$set": {"key": STATE_KEY, **fields}}, upsert=True)
    await audit_log(db, "WAREHOUSE_MODE_CHANGED", email=user.get("email", ""), role=user.get("role", ""),
                    meta={"from": state["mode"], "to": body.mode,
                          **({"override_reason": (body.override_reason or "")[:300]} if body.mode == "live" and body.override_reason else {})})
    return await get_state()
