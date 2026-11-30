"""Wishlist + new-edition alert signups (backend/wishlist.py), Dec 2026, on
the fake DB with fastapi/extensions stubbed. Run: python backend/tests/test_wishlist.py"""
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
    return m

_mod("fastapi", APIRouter=_Router, HTTPException=HTTPException, Depends=lambda *a, **k: None, Query=lambda d=None, **k: d)
_mod("fastapi.responses", Response=lambda **k: k)
sys.modules["fastapi"].responses = sys.modules["fastapi.responses"]
_mod("pydantic", BaseModel=BaseModel)
db = DB()
_mod("extensions", db=db, get_current_user=None, require_admin=None)
import wishlist as W  # noqa: E402

ASHA = {"id": "u1", "email": "Asha@X.in", "name": "Asha"}


async def expect(coro, status, label):
    try:
        await coro
    except HTTPException as e:
        check(e.status_code == status, f"{label} ({e.status_code})")
        return
    check(False, f"{label} (no error)")


async def main():
    for i, t in (("b1", "In-House Matters"), ("b2", "DPDP Guide"), ("b3", "Old Pack")):
        await db.books.insert_one({"id": i, "title": t, "price": 500, "stock": 3, **({"enabled": False} if i == "b3" else {})})
    await W.my_wishlist_add("b1", ASHA)
    await W.my_wishlist_add("b1", ASHA)
    check((await W.my_wishlist(ASHA))["book_ids"] == ["b1"], "saving twice keeps one")
    await expect(W.my_wishlist_add("nope", ASHA), 404, "an unknown book can't be saved")
    await expect(W.my_wishlist_add("b3", ASHA), 404, "a switched-off book can't be saved")
    r = await W.my_wishlist_merge(W.MergeBody(book_ids=["b2", "b1", "b3", "zzz", "b2"]), ASHA)
    check(sorted(r["book_ids"]) == ["b1", "b2"], f"sign-in merge adds the browser's real books, never duplicates ({r['book_ids']})")
    await W.my_wishlist_remove("b1", ASHA)
    check((await W.my_wishlist(ASHA))["book_ids"] == ["b2"], "remove")
    cards = await W.wishlist_books("b2,b3,b1,b2")
    check([c["id"] for c in cards] == ["b2", "b1"] and "stock" in cards[0], "guest list cards: real books, in order, with stock")

    await expect(W.guest_alert(W.AlertBody(book_id="b1", email="not-an-email")), 400, "a bad email is refused")
    check((await W.guest_alert(W.AlertBody(book_id="b1", email="bot@x.in", website="spam")))["ok"] and not db.edition_alerts.docs,
          "honeypot: a bot is told ok, nothing stored")
    await W.guest_alert(W.AlertBody(book_id="b1", email="Ravi@x.in"))
    await W.guest_alert(W.AlertBody(book_id="b1", email="ravi@X.in "))
    a = db.edition_alerts.docs
    check(len(a) == 1 and a[0]["consent"]["text"] == W.CONSENT_TEXT and a[0]["consent"]["given"], "one signup per person+book, with the consent wording stored")
    await W.my_alert_on("b2", ASHA)
    check((await W.my_alerts(ASHA))["book_ids"] == ["b2"], "signed-in alert")
    await W.my_alert_off("b2", ASHA)
    check((await W.my_alerts(ASHA))["book_ids"] == [], "…and off (kept as cancelled, not erased)")

    s = await W.adm_summary()
    by = {r["book_id"]: r for r in s["rows"]}
    check(by["b2"]["saved"] == 1 and by["b1"]["alerts"] == 1 and s["people_saving"] == 1 and s["alert_signups"] == 1,
          f"admin summary: saves and active alert signups per book ({s})")
    await db.users.insert_one({"id": "u1", "name": "Asha", "email": "asha@x.in"})
    p = (await W.adm_people())["rows"]
    check({(r["kind"], r["email"], r["title"]) for r in p} >= {("saved", "asha@x.in", "DPDP Guide"), ("alert", "Ravi@x.in", "In-House Matters")},
          "admin people: who saved what, and who asked for alerts")

asyncio.run(main())
print("\n" + ("ALL PASSED" if not failed else f"{failed} FAILED"))
sys.exit(1 if failed else 0)
