"""Catalogues (catalogue_core + catalogues.py), Dec 2026.
Core: build a PDF in the template, read it back (round trip), match tiles to
books. Endpoints: book list / "Add to catalogue" on the fake DB.
Run: python backend/tests/test_catalogues.py"""
import asyncio
import io
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from _fakedb import DB  # noqa: E402
import catalogue_core as cc  # noqa: E402

failed = 0


def check(cond, label):
    global failed
    print(("ok   " if cond else "FAIL ") + label)
    failed += 0 if cond else 1


try:
    from PIL import Image
    import pypdfium2  # noqa: F401
    HAVE_PDF = True
except ImportError:
    HAVE_PDF = False

print("-- matching --")
books = [{"id": "ih", "title": "In-House Matters", "author": "Pramod Rao, Ritvik Lukose & Balanand Menon", "original_price": 795},
         {"id": "m1", "title": "Fun in Law", "author": "Raju Z. Moray", "original_price": 495},
         {"id": "m2", "title": "Court Jester", "author": "Raju Z Moray", "original_price": 495},
         {"id": "kk", "title": "Competition Act", "author": "Dr K K Khandelwal", "original_price": 995}]
check(cc.name_tokens("Dr. K K Khandelwal, IAS (Rtd)") == {"khandelwal", "rtd"} - {"rtd"} | {"khandelwal"}, "titles (Dr, IAS) and initials dropped from names")
r = cc.match_tiles([{"authors": "Pramod Rao, Ritvik Lukose & Balanand Menon", "price": 795.0},
                    {"authors": "Dr K K Khandelwal", "price": 1295.0},
                    {"authors": "Raju Z. Moray", "price": 495.0},
                    {"authors": "Somebody Else", "price": 300.0}], books)
check(r[0]["status"] == "matched" and r[0]["book_id"] == "ih", "author + MRP -> matched")
check(r[1]["status"] == "unsure" and r[1]["book_id"] == "kk" and r[1]["price_diff"] == {"catalogue": 1295.0, "website": 995.0},
      "right author, different MRP -> unsure, with the price difference flagged")
check(r[2]["status"] == "unsure" and r[2]["book_id"] is None and set(r[2]["candidates"]) == {"m1", "m2"},
      "two books by one author at one price -> unsure, both offered")
check(r[3]["status"] == "missing", "nobody matching -> not on the website")
g = cc.match_tiles([{"authors": "Dr K K Khandelwalmy", "price": 995.0}, {"authors": "DDhana Madhri", "price": 1.0}],
                   books + [{"id": "dg", "author": "Dhana Madhri Guruswamy", "original_price": 425}])
check(g[0]["book_id"] == "kk" and g[0]["status"] == "matched" and g[1]["book_id"] == "dg",
      "letters glued on by the PDF ('Khandelwalmy', 'DDhana') still match")
if HAVE_PDF:
    red = Image.new("RGB", (60, 90), (200, 30, 30))
    blue = Image.new("RGB", (60, 90), (20, 40, 200))
    for x in range(0, 60, 2):
        for y in range(90):
            blue.putpixel((x, y), (250, 250, 250))
    r2 = cc.match_tiles([{"authors": "Raju Z. Moray", "price": 495.0, "image": blue.copy()}], books,
                        cover_hash=lambda b: cc.dhash(blue if b["id"] == "m2" else red))
    check(r2[0]["status"] == "matched" and r2[0]["book_id"] == "m2", "a tie is broken by the cover picture")
    r3 = cc.match_tiles([{"authors": "", "price": 495.0, "image": blue.copy()}], books,
                        cover_hash=lambda b: cc.dhash(blue if b["id"] == "m1" else red))
    check(r3[0]["status"] == "matched" and r3[0]["book_id"] == "m1", "a tile with no author text: matched by MRP + cover picture")

if HAVE_PDF:
    print("-- build, then read back --")

    def cover(color):
        b = io.BytesIO()
        Image.new("RGB", (200, 290), color).save(b, "JPEG")
        return b.getvalue()
    covers = {"a": cover((180, 20, 40)), "b": cover((20, 60, 160))}
    items = [{"section": "law", "note": "", "book": {"title": "A", "author": "Justice S K Katriar", "original_price": 995, "cover_image": "a"}},
             {"section": "law", "note": "Set of 2 Vols.", "book": {"title": "B", "author": "Dr Sumit Pahwa", "original_price": 4800, "cover_image": "b"}},
             {"section": "tax", "note": "", "book": {"title": "C", "author": "Ashish Khetan", "original_price": 1895, "cover_image": "a"}},
             {"section": "law-school", "note": "", "book": {"title": "No cover book", "author": "Richa Kachhwaha", "price": 695, "cover_image": ""}}]
    cat = {"title": "Law & Tax", "year": 2026, "subtitle": "Professional", "sections": cc.DEFAULT_SECTIONS["law_tax"]}
    foot = {"phones": [{"name": "Pankaj Matta", "phone": "9717258718"}], "address": "Gurugram"}
    pdf = cc.build_pdf(cat, items, foot, lambda k: covers.get(k))
    check(pdf[:5] == b"%PDF-" and len(pdf) < 400_000, f"a real PDF ({len(pdf) // 1024} KB)")
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(pdf)
    text = " ".join(" ".join(doc[i].get_textpage().get_text_range() for i in range(len(doc))).split())
    check("₹ 4,800.00 (Set of 2 Vols.)" in text and "₹ 995.00" in text, "MRP with the rupee sign and the note")
    check("To place your order please call: Pankaj Matta 9717258718" in text and "PROFESSIONAL" in text and "LAW SCHOOL" in text,
          "template parts: subtitle bar, section headings, order bar with the phone")
    check("No cover book" in text, "a book without a cover gets its title on a card, not a blank hole")
    back = cc.read_tiles(pdf, ["LAW", "TAX", "LAW SCHOOL"])["tiles"]
    got = [(t["authors"], t["price"], t["section"]) for t in back]
    check(got == [("Justice S K Katriar", 995.0, "LAW"), ("Dr Sumit Pahwa", 4800.0, "LAW"), ("Ashish Khetan", 1895.0, "TAX")],
          f"reading the generated PDF finds each tile, its MRP and its section ({got})")

print("-- book list and 'Add to catalogue' --")


class HTTPException(Exception):
    def __init__(self, status_code=500, detail=""):
        super().__init__(str(detail))
        self.status_code, self.detail = status_code, detail


class _Router:
    def __init__(self, *a, **k):
        pass

    def __getattr__(self, name):
        return lambda *a, **k: (lambda fn: fn)


class BaseModel:
    def __init__(self, **kw):
        for k, v in type(self).__dict__.items():
            if not k.startswith("_") and not callable(v):
                setattr(self, k, v)
        self.__dict__.update(kw)


def _mod(name, **attrs):
    m = types.ModuleType(name)
    m.__dict__.update(attrs)
    sys.modules[name] = m

_mod("fastapi", APIRouter=_Router, HTTPException=HTTPException, Depends=lambda *a, **k: None, File=lambda *a, **k: None,
     UploadFile=object, BackgroundTasks=object)
_mod("fastapi.responses", RedirectResponse=lambda u, status_code=302: {"redirect": u})
sys.modules["fastapi"].responses = sys.modules["fastapi.responses"]
_mod("pydantic", BaseModel=BaseModel)
db = DB()
AUD = []


async def _audit(db_, action, **k):
    AUD.append(action)

_mod("extensions", db=db, require_admin=None)
_mod("audit", audit_log=_audit)
_mod("features", APP_NAME="oakbridge", delete_object=lambda p: True, get_object=lambda p: (b"", ""), put_object=lambda p, d, t: {"path": p})
_mod("uploads_guard", read_limited=None, require_safe_pdf=None)
import catalogues as C  # noqa: E402

ADMIN = {"email": "ops@oakbridge.in", "role": "editor"}


async def main():
    for i, cat in (("b1", "law"), ("b2", "tax"), ("b3", "law")):
        await db.books.insert_one({"id": i, "title": i.upper(), "category": cat})
    c = await C.adm_create(C.CatBody(title="Law & Tax", year=2026, kind="law_tax", subtitle="Professional"), ADMIN)
    check(c["slug"] == "law-tax-2026" and [s["label"] for s in c["sections"]] == ["LAW", "TAX", "LAW SCHOOL"] and not c["enabled"],
          "created with the template's sections, hidden until switched on")
    await C.adm_items(c["id"], C.ItemsBody(items=[C.Item(book_id="b1", section="law"), C.Item(book_id="b2", section="tax")]), ADMIN)
    rows = (await C.book_catalogues("b3"))["rows"]
    check(rows[0]["suggested"] and rows[0]["section"] == "law" and not rows[0]["in"], "a law book: Law & Tax suggested, LAW section")
    await C.book_catalogues_save("b3", C.MembershipBody(entries=[C.Membership(catalogue_id=c["id"], section="law", include=True)]), ADMIN)
    doc = await db.catalogues.find_one({"id": c["id"]})
    check([i["book_id"] for i in doc["items"]] == ["b1", "b3", "b2"] and doc["changed_since_build"],
          "added from the book form: placed at the end of its section; catalogue marked changed (rebuild)")
    await C.book_catalogues_save("b3", C.MembershipBody(entries=[C.Membership(catalogue_id=c["id"], section="law", include=False)]), ADMIN)
    check([i["book_id"] for i in (await db.catalogues.find_one({"id": c["id"]}))["items"]] == ["b1", "b2"], "…and removed")
    try:
        await C.adm_items(c["id"], C.ItemsBody(items=[C.Item(book_id="ghost")]), ADMIN)
        check(False, "unknown book refused")
    except HTTPException as e:
        check(e.status_code == 400, "a book that doesn't exist is refused")
    try:
        await C.adm_update(c["id"], C.CatBody(live="generated"), ADMIN)
        check(False, "can't go live without a file")
    except HTTPException as e:
        check(e.status_code == 409, "can't make a version live before it exists")
    await C.adm_update(c["id"], C.CatBody(kind="general"), ADMIN)
    g2 = await db.catalogues.find_one({"id": c["id"]})
    check(g2["kind"] == "general" and [x["key"] for x in g2["sections"]] == ["all"] and {i["section"] for i in g2["items"]} == {"all"},
          "changing the type brings its sections; books move into them")
    check(await C.public_list() == [], "hidden / no PDF -> not listed publicly")
    await db.catalogues.update_one({"id": c["id"]}, {"$set": {"enabled": True, "uploaded": {"path": "oakbridge/catalogues/x/law.pdf", "size": 10}}})
    pub = await C.public_list()
    check(len(pub) == 1 and pub[0]["slug"] == "law-tax-2026", "switched on with a PDF -> listed")
    await C.adm_delete(c["id"], ADMIN)
    check(await C.public_list() == [] and AUD[-1] == "CATALOGUE_DELETED", "deleted: gone from the site, audited")

asyncio.run(main())
print("\n" + ("ALL PASSED" if not failed else f"{failed} FAILED"))
sys.exit(1 if failed else 0)
