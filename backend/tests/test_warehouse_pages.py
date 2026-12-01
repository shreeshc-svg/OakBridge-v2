"""More than one page per warehouse document (warehouse_pages.py), Dec 2026,
on the fake DB with the reader stubbed. Run: python backend/tests/test_warehouse_pages.py"""
import asyncio
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from _fakedb import DB  # noqa: E402

failed = 0


def check(cond, label):
    global failed
    print(("ok   " if cond else "FAIL ") + label)
    failed += 0 if cond else 1


class HTTPException(Exception):
    def __init__(self, status_code=500, detail=""):
        super().__init__(str(detail))
        self.status_code, self.detail = status_code, detail


class _Router:
    def __init__(self, *a, **k):
        pass

    def __getattr__(self, name):
        return lambda *a, **k: (lambda fn: fn)


def _mod(name, **attrs):
    m = types.ModuleType(name)
    m.__dict__.update(attrs)
    sys.modules[name] = m
    return m

from datetime import datetime, timezone  # noqa: E402
db = DB()
AUD, STORED = [], []
PAGE = {"rows": [], "parcels": [], "text": ""}


async def _audit(db_, action, **k):
    AUD.append((action, k.get("meta")))


async def _read(data, kind, direction, cat):
    return PAGE


async def _suggest(rows, books, start=1, aliases=None):
    return [{"line_no": i, "raw": r["raw"], "book_id": r.get("book_id"), "qty": r.get("qty", 1)} for i, r in enumerate(rows, start=start)]


async def _suggest_parcels(parcels):
    return [{"no": i + 1, "kind": "skip", "lines": [{"line_no": None, "book_id": "b"}]} for i, _ in enumerate(parcels)]


async def _cat():
    return []

core = types.SimpleNamespace(count_labels=lambda t: t.count("LABEL"), masked_text=lambda t, n=0: t,
                             header_fields=lambda t, d: {"doc_number": "INV-9"} if "INV-9" in t else {})
_mod("fastapi", APIRouter=_Router, HTTPException=HTTPException, Depends=lambda *a, **k: None, File=lambda *a, **k: None, UploadFile=object)
_mod("warehouse", require_warehouse=None, MAX_FILE=10_000_000, read_document=_read, _suggest=_suggest, _suggest_parcels=_suggest_parcels,
     _catalogue=_cat, core=core, _now=lambda: datetime(2026, 12, 2, tzinfo=timezone.utc))
_mod("audit", audit_log=_audit)
_mod("extensions", db=db)
_mod("features", APP_NAME="oakbridge", put_object=lambda p, d, t: STORED.append(p) or {"path": p})


async def _read_limited(f, limit, label):
    return f


_mod("uploads_guard", is_pdf=lambda d: d.startswith(b"%PDF"), read_limited=_read_limited, require_safe_pdf=lambda *a, **k: None,
     sniff_image=lambda d: "jpg" if d.startswith(b"\xff\xd8") else None)
import warehouse_pages as WP  # noqa: E402

MAN = {"email": "wh@oakbridge.in", "role": "warehouse"}


async def expect(coro, status, label):
    try:
        await coro
    except HTTPException as e:
        check(e.status_code == status, f"{label} ({e.status_code})")
        return
    check(False, f"{label} (no error)")


async def main():
    await db.warehouse_docs.insert_one({"id": "bill", "direction": "in", "status": "draft", "created_by": MAN["email"], "file_path": "p1.jpg",
                                        "sha256": "x", "doc_number": "", "read_lines": [{"line_no": 1, "raw": "Book A"}, {"line_no": 2, "raw": "Book B"}]})
    PAGE.update(rows=[{"raw": "Book C"}, {"raw": "Book D"}], text="INV-9 page two")
    r = await WP.add_page("bill", b"\xff\xd8page2", MAN)
    d = r["doc"]
    check(r["page"] == 2 and r["added"] == 2, "page 2 read: 2 lines added")
    check([ln["line_no"] for ln in d["read_lines"]] == [1, 2, 3, 4] and [ln.get("page") for ln in d["read_lines"][2:]] == [2, 2],
          "lines numbered on (3, 4) and marked as page 2; page 1's lines untouched")
    check(d["doc_number"] == "INV-9", "invoice number filled from page 2 because page 1 had none")
    check(d["pages"][0]["path"].endswith("bill-p2.jpg") and STORED[-1].endswith("bill-p2.jpg"), "page 2's photo kept with the document")
    await expect(WP.add_page("bill", b"\xff\xd8page2", MAN), 409, "the same photo twice is refused (it would double every line)")
    await expect(WP.add_page("bill", b"hello", MAN), 400, "not a photo or PDF")
    await expect(WP.add_page("bill", b"\xff\xd8x", {"email": "other@oakbridge.in", "role": "warehouse"}), 403, "someone else's document")
    await db.warehouse_docs.update_one({"id": "bill"}, {"$set": {"status": "confirmed"}})
    await expect(WP.add_page("bill", b"\xff\xd8page3", MAN), 409, "confirmed: no more pages")

    await db.warehouse_docs.insert_one({"id": "sheet", "direction": "courier", "status": "draft", "created_by": MAN["email"], "file_path": "s1.pdf",
                                        "sha256": "s", "labels_seen": 3, "parcels": [{"no": 1, "lines": []}, {"no": 2, "lines": []}, {"no": 3, "lines": []}]})
    PAGE.update(parcels=[{}, {}], text="LABEL LABEL")
    r = await WP.add_page("sheet", b"%PDF-sheet2", MAN)
    check([p["no"] for p in r["doc"]["parcels"]] == [1, 2, 3, 4, 5] and r["doc"]["labels_seen"] == 5,
          "courier page 2: parcels 4–5 added, labels counted across both pages")
    await db.warehouse_docs.update_one({"id": "sheet"}, {"$set": {"pages": [{"n": i} for i in range(2, 11)]}})
    await expect(WP.add_page("sheet", b"%PDF-11", MAN), 400, "at most 10 pages")
    check(AUD[-1][0] == "WAREHOUSE_PAGE_ADDED", "audited")

asyncio.run(main())
print("\n" + ("ALL PASSED" if not failed else f"{failed} FAILED"))
sys.exit(1 if failed else 0)
