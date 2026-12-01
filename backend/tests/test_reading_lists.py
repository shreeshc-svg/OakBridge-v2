"""Reading lists (reading_lists.py) and new-edition alerts (wishlist.py),
Dec 2026, on the fake DB. Run: python backend/tests/test_reading_lists.py"""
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

_mod("fastapi", APIRouter=_Router, HTTPException=HTTPException, Depends=lambda *a, **k: None, Query=lambda d=None, **k: d)
_mod("fastapi.responses", Response=lambda **k: k)
sys.modules["fastapi"].responses = sys.modules["fastapi.responses"]
_mod("pydantic", BaseModel=BaseModel)
db = DB()
AUD = []


async def _audit(db_, action, **k):
    AUD.append((action, k.get("meta")))

_mod("extensions", db=db, require_admin=None, get_current_user=None)
_mod("audit", audit_log=_audit)
SENT = []


async def _send(to, subject, html, kind=None, ctx=None, **k):
    SENT.append((to, subject, kind))
    return to != "bounce@x.in"

_mod("emailer", send_email=_send, render_new_edition_html=lambda new, old, url: f"<a href='{url}'>{new['title']}</a>")
import reading_lists as RL  # noqa: E402
import wishlist as W  # noqa: E402

ADMIN = {"email": "ops@oakbridge.in", "role": "editor"}


async def expect(coro, status, label):
    try:
        await coro
    except HTTPException as e:
        check(e.status_code == status, f"{label} ({e.status_code})")
        return
    check(False, f"{label} (no error)")


async def main():
    print("-- reading lists --")
    check(RL.order_books(["a", "b", "c", "x"], [{"id": "a", "stock": 0}, {"id": "b", "stock": 2}, {"id": "c", "coming_soon": True}]) and
          [b["id"] for b in RL.order_books(["a", "b", "c", "x"], [{"id": "a", "stock": 0}, {"id": "b", "stock": 2}, {"id": "c", "coming_soon": True}])] == ["b", "c", "a"],
          "admin's order, buyable first, sold-out last, missing dropped")
    n1 = await RL.ensure_seed()
    RL._seeded = False
    check(n1 == 4 and await RL.ensure_seed() == 0, "4 starter lists seeded once")
    await db.reading_lists.update_one({"slug": "uppsc-mains"}, {"$set": {"intro": "Edited by admin"}})
    RL._seeded = False
    await RL.ensure_seed()
    check((await db.reading_lists.find_one({"slug": "uppsc-mains"}))["intro"] == "Edited by admin", "an admin's edit is never overwritten by the seed")
    await db.books.insert_one({"id": "1e03e80a-3faa-403a-a342-0e8e3cdeb7be", "title": "In-House Matters", "cover_image": "/c/ih.jpg", "price": 636, "stock": 5})
    await db.books.insert_one({"id": "1418edcd-1d96-4722-aa74-4529c7c50d7f", "title": "CLR", "cover_image": "/c/clr.jpg", "price": 3840, "stock": 0})
    idx = await RL.lists_index()
    ih = idx[0]
    check(ih["count"] == 2 and ih["from_price"] == 636 and [c["id"] for c in ih["covers"]] == ["1e03e80a-3faa-403a-a342-0e8e3cdeb7be", "1418edcd-1d96-4722-aa74-4529c7c50d7f"],
          f"index tiles: covers (buyable first) and the lowest price a reader can buy at ({ih['count']}, {ih['from_price']})")
    check([l["slug"] for l in idx] == ["in-house-counsel", "dpdp-data-protection", "commercial-contracts", "uppsc-mains"], "index in order")
    await db.books.insert_one({"id": "b1", "title": "A", "stock": 3})
    await db.books.insert_one({"id": "b2", "title": "B", "stock": 0})
    await expect(RL.adm_save("Bad Slug", RL.ListBody(title="Test list"), ADMIN), 400, "slug must be lower-case-and-hyphens")
    await expect(RL.adm_save("test", RL.ListBody(title="Test", book_ids=["b1", "nope"]), ADMIN), 400, "a missing book is refused")
    await RL.adm_save("test", RL.ListBody(title="Test list", book_ids=["b2", "b1", "b1"]), ADMIN)
    d = await RL.list_detail("test")
    check([b["id"] for b in d["books"]] == ["b1", "b2"] and d["heading"] == "Test list", "detail: buyable first; heading defaults to the title")
    check([l["slug"] for l in await RL.lists_for_book("b2")] == ["test"], "a book knows its lists (Featured in)")
    await RL.adm_delete("test", ADMIN)
    await expect(RL.list_detail("test"), 404, "a deleted list's page is gone")
    await RL.adm_delete("uppsc-mains", ADMIN)
    RL._seeded = False
    await RL.ensure_seed()
    check(not (await db.reading_lists.find_one({"slug": "uppsc-mains"})).get("enabled"), "a deleted starter is not re-seeded")
    check("test" not in [r["slug"] for r in (await RL.adm_lists())["rows"]], "admin list hides deleted ones")

    print("-- new editions --")
    check(W.title_key("Corporate Law Referencer 12/e") == W.title_key("Corporate Law Referencer®") == "corporate law referencer", "edition marks removed for matching")
    sug = W.edition_suggestions([
        {"id": "n", "title": "Corporate Law Referencer 12/e", "author": "Dr Sumit Pahwa", "publication_year": 2026},
        {"id": "o", "title": "Corporate Law Referencer®", "author": "Dr Sumit Pahwa", "publication_year": 2025},
        {"id": "hb", "title": "Story of the Clan", "author": "S", "format_group": "g", "publication_year": 2024},
        {"id": "pb", "title": "Story of the Clan", "author": "S", "format_group": "g", "publication_year": 2024}])
    check([(s["new_id"], s["old_id"]) for s in sug] == [("n", "o")], f"suggests newer -> older, never two formats of one edition ({sug})")
    await db.books.insert_one({"id": "new", "title": "CLR 12/e", "stock": 0, "new_edition_of": "old"})
    await db.books.insert_one({"id": "old", "title": "CLR 11/e", "stock": 5})
    for i, e in enumerate(("a@x.in", "bounce@x.in", "c@x.in")):
        await db.edition_alerts.insert_one({"id": f"e{i}", "book_id": "old", "email": e, "email_norm": e, "status": "active" if e != "c@x.in" else "cancelled"})
    await expect(W.adm_send_edition_alerts("new", ADMIN), 409, "not on sale yet -> nothing sent")
    await db.books.update_one({"id": "new"}, {"$set": {"stock": 10}})
    r = await W.adm_send_edition_alerts("new", ADMIN)
    check(r["sent"] == 1 and r["failed"] == 1 and [s[0] for s in SENT] == ["a@x.in", "bounce@x.in"], f"only active signups; cancelled skipped ({r})")
    check((await db.edition_alerts.find_one({"id": "e0"}))["status"] == "sent" and (await db.edition_alerts.find_one({"id": "e1"}))["status"] == "active",
          "sent ones marked; a failed send stays active for next time")
    r2 = await W.adm_send_edition_alerts("new", ADMIN)
    check(r2["sent"] == 0 and len(SENT) == 3, "pressing again never re-mails someone already told")
    check(AUD[-1][0] == "NEW_EDITION_ALERTS_SENT", "audited")

asyncio.run(main())
print("\n" + ("ALL PASSED" if not failed else f"{failed} FAILED"))
sys.exit(1 if failed else 0)
