"""Admin → Catalogue → Reviews and endorsements (backend/reviews_admin.py),
Dec 2026, on the fake DB. Run: python backend/tests/test_reviews_admin.py"""
import asyncio
import os
import re
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
BACK = os.path.dirname(HERE)
sys.path.insert(0, BACK)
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

_mod("fastapi", APIRouter=_Router, HTTPException=HTTPException, Depends=lambda *a, **k: None)
_mod("pydantic", BaseModel=BaseModel)
db = DB()
AUD = []


async def _audit(db_, action, **k):
    AUD.append(action)

STATS = []


async def _refresh(book_id=None):
    STATS.append(book_id)

_mod("extensions", db=db, require_admin=None, refresh_review_stats=_refresh)
_mod("audit", audit_log=_audit)
import reviews_admin as R  # noqa: E402

ADMIN = {"email": "ops@oakbridge.in", "role": "editor"}


async def main():
    await db.books.insert_one({"id": "b1", "title": "The Art of Legal Writing", "category": "law",
                               "description": "Praise for the book: “… a commendable work which fills the void of adequate literature on legal drafting in India” — Justice A Sharma. More text."})
    await db.books.insert_one({"id": "b2", "title": "Plain Book", "category": "law", "description": "No quotes here."})
    await db.reviews.insert_one({"id": "r1", "book_id": "b1", "user_id": "u1", "user_name": "Asha", "rating": 5, "title": "Superb", "comment": "Clear and practical.", "created_at": "2026-12-01"})
    await db.reviews.insert_one({"id": "r2", "book_id": "b1", "user_id": "u2", "user_name": "Spammer", "rating": 1, "title": "buy now", "comment": "call 98...", "created_at": "2026-12-02"})
    await db.users.insert_one({"id": "u1", "email": "asha@x.in"})

    rows = (await R.adm_reviews(q="asha"))["rows"]
    check([r["id"] for r in rows] == ["r1"] and rows[0]["email"] == "asha@x.in" and rows[0]["book_title"] == "The Art of Legal Writing",
          "search by reviewer email; book title attached")
    await R.adm_hide("r2", R.HideBody(hidden=True, note="spam"), ADMIN)
    r2 = await db.reviews.find_one({"id": "r2"})
    check(r2["hidden"] and r2["hidden_by"] == "ops@oakbridge.in" and r2["hidden_note"] == "spam" and STATS[-1] == "b1" and AUD[-1] == "REVIEW_HIDDEN",
          "hide: kept on record with who/why, star count refreshed, audited")
    check([r["id"] for r in (await R.adm_reviews(hidden="no"))["rows"]] == ["r1"], "filter: visible only")
    await R.adm_reply("r1", R.ReplyBody(text="  Thank you,   Asha! "), ADMIN)
    check((await db.reviews.find_one({"id": "r1"}))["reply"]["text"] == "Thank you, Asha!", "public reply saved (whitespace tidied)")
    await R.adm_reply("r1", R.ReplyBody(text=""), ADMIN)
    check("reply" not in await db.reviews.find_one({"id": "r1"}), "an empty reply removes it")
    s = await R.adm_summary()
    check(s["books_reviewed"] == 1 and s["rows"][0]["n"] == 1 and s["hidden"] == 1 and s["total"] == 2, f"summary skips hidden reviews ({s['rows']})")
    await R.adm_delete("r2", ADMIN)
    check(await db.reviews.find_one({"id": "r2"}) is None and AUD[-1] == "REVIEW_DELETED", "delete (super admin via require_admin on DELETE), audited")

    sug = R.suggest_quotes((await db.books.find_one({"id": "b1"}))["description"])
    check(len(sug) == 1 and sug[0]["quote"].startswith("a commendable work") and sug[0]["name"] == "Justice A Sharma",
          f"suggestion: the quote word for word, with its attribution ({sug})")
    junk = R.suggest_quotes('Toppers say: “This book changed how I prepare for the mains examination entirely” &nbsp;&nbsp;— Manish Ranjan (AIR-287)<br>'
                            ' “Discusses the manner of application and determination of ALP methods” - Discusses the manner of application and determination of ALP under various TP methods with the help of illustrations')
    check([j["name"] for j in junk] == ["Manish Ranjan (AIR-287)", ""], f"HTML entities stripped; a sentence is not taken as a name ({junk})")
    e = (await R.adm_endorsements())["rows"]
    check([r["book_id"] for r in e] == ["b1"] and e[0]["suggestions"], "only books with quotes or suggestions are listed")
    try:
        await R.adm_save_endorsements("b1", R.EndorsementsBody(items=[R.Endorsement(quote="Great", name="")]), ADMIN)
        check(False, "a quote needs a name")
    except HTTPException as ex:
        check(ex.status_code == 400, "a quote without the person's name is refused")
    await R.adm_save_endorsements("b1", R.EndorsementsBody(items=[R.Endorsement(**sug[0])]), ADMIN)
    b1 = await db.books.find_one({"id": "b1"})
    check(b1["endorsements"][0]["name"] == "Justice A Sharma" and AUD[-1] == "BOOK_ENDORSEMENTS_SAVED", "saved on the book, audited")
    check(not (await R.adm_endorsements())["rows"][0]["suggestions"], "a used suggestion isn't suggested again")

asyncio.run(main())
ext = open(os.path.join(BACK, "extensions.py"), encoding="utf-8").read()
check('db.reviews.find({"book_id": book_id, "hidden": {"$ne": True}}' in ext and '"hidden": {"$ne": True}}\n    n = 0' in ext,
      "the site's review list and star counts skip hidden reviews")
check("endorsements: Optional[list] = None" in open(os.path.join(BACK, "server.py"), encoding="utf-8").read(), "Book model carries endorsements (not dropped)")
check('"book-reviews"' in open(os.path.join(BACK, "rbac.py"), encoding="utf-8").read(), "Books permission covers /api/admin/book-reviews")
print("\n" + ("ALL PASSED" if not failed else f"{failed} FAILED"))
sys.exit(1 if failed else 0)
