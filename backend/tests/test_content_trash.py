"""Recently deleted page content (content_trash.py), Dec 2026. Fake DB; audit is a stub.
Run: python backend/tests/test_content_trash.py"""
import asyncio
import os
import sys
import types
from datetime import date, datetime, timedelta, timezone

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
    def __init__(self, **k):
        for kk, v in type(self).__dict__.items():
            if not kk.startswith("_") and not callable(v):
                setattr(self, kk, v)
        self.__dict__.update(k)


def _mod(name, **attrs):
    m = types.ModuleType(name)
    m.__dict__.update(attrs)
    sys.modules[name] = m
    return m


db, MAILS, MAIL_OK = DB(), [], [True]


async def _send(to, subject, html, reply_to=None, **k):
    MAILS.append({"to": to, "subject": subject, "html": html})
    return MAIL_OK[0]


async def _audit(*a, **k):
    pass


_mod("fastapi", APIRouter=_Router, HTTPException=HTTPException, Depends=lambda *a, **k: None)
_mod("audit", audit_log=_audit)
_mod("extensions", db=db, require_admin=None)
import content_trash as ct  # noqa: E402

SA = {"email": "boss@x.in", "role": "superadmin"}
A, B, C = {"id": "a", "title": "Alpha"}, {"id": "b", "title": "Beta"}, {"id": "c", "title": "Gamma"}


async def save(key, items):
    """features.set_collection, in the order it does things."""
    old = await db.content_collections.find_one({"key": key}, {"_id": 0}) or {}
    await ct.remember(key, old.get("items") or [], items, "boss@x.in")
    await db.content_collections.update_one({"key": key}, {"$set": {"key": key, "items": items}}, upsert=True)


async def main():
    check(ct.removed([A, B, C], [C, {**A, "title": "New"}]) == [B], "with ids: reordered and edited items aren't deleted ones")
    q = [{"quote": "one"}, {"quote": "two"}, {"quote": "three"}]
    check(ct.removed(q, [q[0], q[2]]) == [q[1]] and ct.removed(q, [q[0], {"quote": "TWO"}, q[2]]) == [], "without ids: only when the list got shorter")
    check(ct.removed([{"id": "x", "enabled": True}], []) == [] and ct.removed(None, None) == [], "an empty new row, or nothing at all, isn't kept")
    await save("home_biz_cards", [A, B, C])
    await save("home_biz_cards", [A, C])
    await save("about_team", [{"name": "P"}])
    await save("about_team", [])
    rows = (await ct.listing("home_"))["rows"]
    check([r["name"] for r in rows] == ["Beta"] and rows[0]["by"] == "boss@x.in", "the homepage's own list: what, who, when")
    check(len((await ct.listing(""))["rows"]) == 2, "every list on the site is covered")
    await ct.restore(rows[0]["id"], user=SA)
    now = (await db.content_collections.find_one({"key": "home_biz_cards"}))["items"]
    check(now == [A, C, B] and not (await ct.listing("home_"))["rows"], "restored whole, at the end, and off the list")
    try:
        await ct.restore(rows[0]["id"], user=SA)
        check(False, "restoring twice")
    except HTTPException as e:
        check(e.status_code == 404, "restoring twice is refused")
    await save("home_biz_cards", [A])
    check(29 <= (db.content_deleted.docs[0]["expires_at"] - datetime.now(timezone.utc)).days <= 30, "gone by itself after 30 days")
    class Broken:
        def __getattr__(self, n):
            raise RuntimeError("db down")
    keep, ct.db = ct.db, Broken()
    check(await ct.remember("k", [A], [], "x") == 0, "if keeping it fails, the save still goes through")
    ct.db = keep
    root = os.path.dirname(HERE)
    f, s = open(os.path.join(root, "features.py"), encoding="utf-8").read(), open(os.path.join(root, "server.py"), encoding="utf-8").read()
    check('"item": 0' in open(os.path.join(root, "content_trash.py"), encoding="utf-8").read(), "the list itself doesn't carry the contents")
    check(f.index('"/collections/home-bundle"') < f.index('@public_router.get("/collections/{key}")') and "content_trash.remember(" in f and "content_trash_router" in s, "wired; the bundle is matched before {key}")
    js = open(os.path.join(root, "..", "frontend", "src", "lib", "homeCards.js"), encoding="utf-8").read()
    import re as _re
    keys = dict(_re.findall(r'(\w+): "(home_\w+)"', js[js.index("BUNDLE_KEYS"):js.index("ICONS")]))
    pyk = dict(_re.findall(r'"(\w+)": "(home_\w+)"', f[f.index("HOME_BUNDLE = {"):f.index("}", f.index("HOME_BUNDLE = {"))]))
    check(keys == pyk and len(keys) == 5, "the page and the server name the same five lists")


asyncio.run(main())
print(f"\n{failed} FAILED" if failed else "\nALL PASSED")
sys.exit(1 if failed else 0)
