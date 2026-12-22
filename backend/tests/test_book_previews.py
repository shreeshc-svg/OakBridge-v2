""""Look inside" uploads (features.py: _render_pdf_pages, admin_upload_preview,
admin_list_previews), pulled out with ast because features needs the whole app
to import. Real PDFs through pdfium; storage and Mongo are stand-ins.

* a preview is rendered page by page, capped, and the API keeps answering
  other requests while it happens;
* two uploads at once are rendered one after the other (512 MB server);
* a damaged or password-locked PDF is a clear 400 and leaves the book's
  existing pages alone;
* GET /admin/books/previews lists only books that have pages, and is routed.

Run: python backend/tests/test_book_previews.py   (needs pypdfium2 + Pillow)
"""
import ast
import asyncio
import io
import os
import sys
import types
import uuid
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
BACK = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, BACK)
from _fakedb import DB  # noqa: E402

try:
    import pypdfium2 as pdfium
except ImportError:
    print("SKIP: pypdfium2 not installed")
    sys.exit(0)

try:
    from fastapi import HTTPException
except ImportError:  # a machine without the web stack: uploads_guard needs only these two names
    class HTTPException(Exception):
        def __init__(self, status_code=500, detail=""):
            super().__init__(detail)
            self.status_code, self.detail = status_code, detail
    sys.modules["fastapi"] = types.SimpleNamespace(HTTPException=HTTPException, UploadFile=object)
import uploads_guard  # noqa: E402

failed = 0


def check(cond, label):
    global failed
    print(("ok   " if cond else "FAIL ") + label)
    if not cond:
        failed += 1


NAMES = {"_render_pdf_pages", "admin_upload_preview", "admin_list_previews"}
tree = ast.parse(open(os.path.join(BACK, "features.py"), encoding="utf-8").read())
fns = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in NAMES]
assert {f.name for f in fns} == NAMES
routes = {f.name: [ast.unparse(d) for d in f.decorator_list] for f in fns}
check(routes["admin_list_previews"] == ["admin_router.get('/books/previews')"], "GET /admin/books/previews is an admin route")
check(routes["admin_upload_preview"] == ["admin_router.post('/books/{book_id}/preview')"], "the upload endpoint kept its address")
for f in fns:
    f.decorator_list = []

stored = {}
active = {"now": 0, "max": 0}


def put_object(path, data, content_type):
    stored[path] = (data, content_type)
    return {"path": path}


db = DB()
ns = {"asyncio": asyncio, "io": io, "uuid": uuid, "datetime": datetime, "timezone": timezone, "HTTPException": HTTPException,
      "UploadFile": object, "File": lambda *a, **k: None, "uploads_guard": uploads_guard, "db": db, "APP_NAME": "oakbridge",
      "PREVIEW_MAX_PAGES": 40, "_PREVIEW_LOCK": asyncio.Lock(), "put_object": put_object}
mod = ast.Module(body=[ast.parse("from __future__ import annotations").body[0], *fns], type_ignores=[])
exec(compile(mod, "features.py", "exec"), ns)
upload = ns["admin_upload_preview"]


def pdf(pages):
    d = pdfium.PdfDocument.new()
    for _ in range(pages):
        d.new_page(200, 300)
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


class Upload:
    def __init__(self, data, name="9788169999090.pdf"):
        self.b, self.filename = io.BytesIO(data), name

    async def read(self, n=-1):
        return self.b.read(n)


async def refused(book_id, up):
    try:
        await upload(book_id, up, 40)
    except HTTPException as e:
        return e.status_code, e.detail
    return None


async def main():
    await db.books.insert_one({"id": "a", "title": "A", "isbn": "9788169999090"})
    await db.books.insert_one({"id": "b", "title": "B", "preview_paths": []})
    await db.books.insert_one({"id": "c", "title": "C"})

    ticks = 0

    async def other_requests():
        nonlocal ticks
        while True:
            ticks += 1
            await asyncio.sleep(0)
    t = asyncio.create_task(other_requests())
    await asyncio.sleep(0)
    before = ticks
    r = await upload("a", Upload(pdf(5)), 3)
    t.cancel()
    check(r == {"ok": True, "pages": 3, "source_pages": 5}, "5-page PDF, cap 3 -> 3 pages live, 5 reported")
    check(ticks - before >= 3, "other requests are served between pages")
    a = await db.books.find_one({"id": "a"})
    check(len(a["preview_paths"]) == 3 and all(stored[p][1] == "image/jpeg" and stored[p][0][:3] == b"\xff\xd8\xff" for p in a["preview_paths"]),
          "pages stored as JPEGs, in order, under the book")
    check(a["preview_paths"] == sorted(a["preview_paths"]) and all("/previews/a/" in p for p in a["preview_paths"]), "paths belong to this book")

    # Overlap: count renders in flight around the real function.
    real = ns["_render_pdf_pages"]

    async def counted(*args):
        active["now"] += 1
        active["max"] = max(active["max"], active["now"])
        try:
            return await real(*args)
        finally:
            active["now"] -= 1
    ns["_render_pdf_pages"] = counted
    await asyncio.gather(upload("a", Upload(pdf(2)), 40), upload("c", Upload(pdf(2)), 40))
    check(active["max"] == 1, "two uploads at once are rendered one after the other")

    keep = (await db.books.find_one({"id": "a"}))["preview_paths"]
    bad = await refused("a", Upload(b"%PDF-1.7\n" + b"garbage " * 50))
    check(bad and bad[0] == 400 and "could not be opened" in bad[1], "a damaged PDF: 400 with a reason, not a 500")
    fake = await refused("a", Upload(b"MZ\x90\x00 not a pdf"))
    check(fake and fake[0] == 400, "a file only named .pdf is refused")
    check((await refused("a", Upload(pdf(1), "x.docx")))[0] == 400, "another file type is refused")
    check((await refused("zzz", Upload(pdf(1))))[0] == 404, "unknown book: 404")
    check((await db.books.find_one({"id": "a"}))["preview_paths"] == keep, "a refused file leaves the current pages in place")
    check(not ns["_PREVIEW_LOCK"].locked(), "a refused file doesn't block the next one")

    got = await ns["admin_list_previews"]()
    check(set(got) == {"a", "c"} and got["a"]["pages"] == 2 and got["a"]["filename"] == "9788169999090.pdf",
          "list: only books with pages (an empty list is not a preview), with the count and file name")


asyncio.run(main())
print(f"\n{failed} FAILED" if failed else "\nALL PASSED")
sys.exit(1 if failed else 0)
