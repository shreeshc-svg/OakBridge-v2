"""Admin notification centre (admin_notifications_core + admin_notifications.py), Dec 2026.
Fake DB. Run: python backend/tests/test_admin_notifications.py"""
import asyncio
import os
import sys
import types
from datetime import datetime, timedelta, timezone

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
        self.__dict__.update(k)


def _mod(name, **attrs):
    m = types.ModuleType(name)
    m.__dict__.update(attrs)
    sys.modules[name] = m
    return m


db = DB()
_mod("fastapi", APIRouter=_Router, HTTPException=HTTPException, Depends=lambda *a, **k: None)
_mod("pydantic", BaseModel=BaseModel)
_mod("extensions", db=db, get_current_user=None)
import rbac  # noqa: E402  (the real one)
import admin_notifications_core as core  # noqa: E402
import admin_notifications as an  # noqa: E402

now = datetime.now(timezone.utc)
iso = lambda **k: (now - timedelta(**k)).isoformat()  # noqa: E731

print("-- core --")
check(set(core.visible_sources(True, set())) == set(core.SOURCES), "super admins see every source")
check(core.visible_sources(False, {"orders"}) == ["order"], "staff see only their sections' sources")
check("extension" not in core.visible_sources(False, set(rbac.SECTIONS)), "OOS 'more time' requests: super admins only")
check(all(v[0] is None or v[0] in rbac.SECTIONS for v in core.SOURCES.values()), "every source names a real RBAC section")
o = core.item("order", {"id": "o1", "order_number": "OAK-261215-ABC123", "full_name": "Asha Rao", "total": 1240, "items": [{}, {}], "paid_at": iso(minutes=5)})
check(o["title"] == "OAK-261215-ABC123 · ₹1,240" and o["sub"] == "Asha Rao · 2 items" and o["link"] == "/admin/orders?q=OAK-261215-ABC123",
      "order notification + deep link")
check(core.item("message", {"id": "m", "created_at": None}) is None, "no time -> skipped")
check(core.utc_iso("2026-12-15T10:00:00+05:30") == "2026-12-15T04:30:00+00:00", "times normalised to UTC for sorting")
m = core.merge([{"id": "a", "at": "2026-12-15T10:00:00+00:00"}, {"id": "b", "at": "2026-12-14T10:00:00+00:00"},
                {"id": "c", "at": "2026-12-15T11:00:00+00:00"}], "2026-12-15T00:00:00+00:00", ["a"])
check([r["id"] for r in m["items"]] == ["c", "a", "b"] and m["unread"] == 1, "newest first; seen-up-to + opened items are read")
check(len(core.add_read([str(i) for i in range(core.READ_IDS_MAX)], "new")) == core.READ_IDS_MAX, "read list capped")


async def main():
    await db.orders.insert_one({"id": "o1", "order_number": "OAK-1", "full_name": "A", "total": 500, "items": [], "payment_status": "paid", "paid_at": iso(minutes=10)})
    await db.orders.insert_one({"id": "o2", "order_number": "OAK-2", "payment_status": "pending", "paid_at": None})
    await db.orders.insert_one({"id": "o3", "order_number": "OAK-OLD", "payment_status": "paid", "paid_at": iso(days=30)})
    await db.contact_messages.insert_one({"id": "m1", "name": "B", "subject": "Bulk order", "created_at": iso(minutes=20)})
    await db.warehouse_docs.insert_one({"id": "w1", "doc_number": "C-9", "status": "awaiting_approval", "confirmed_at": iso(minutes=30)})
    await db.warehouse_docs.insert_one({"id": "w2", "doc_number": "C-8", "status": "confirmed", "confirmed_at": iso(minutes=30)})
    await db.oos_extensions.insert_one({"id": "x1", "label": "Proofing", "status": "pending", "at": iso(minutes=40)})
    await db.asterisk_chats.insert_one({"id": "a1", "flags": ["thumbs_down"], "last_at": iso(minutes=50),
                                        "turns": [{"q": "where is my book", "vote": "down"}]})

    SA = {"id": "sa", "role": "superadmin"}
    r = await an.notifications(user=SA)
    ids = [i["id"] for i in r["items"]]
    check(ids == ["order:o1", "message:m1", "approval:w1", "extension:x1", "ai_down:a1"] and r["unread"] == 5,
          f"super admin: newest first; unpaid, old and already-approved left out ({ids})")
    FUL = {"id": "f", "role": "fulfilment"}
    secs = rbac.effective_sections(FUL)
    r = await an.notifications(user=FUL)
    check(all(core.SOURCES[i["kind"]][0] in secs for i in r["items"]) and not any(i["kind"] == "extension" for i in r["items"]),
          f"fulfilment sees only its sections ({sorted({i['kind'] for i in r['items']})})")
    try:
        await an.notifications(user={"id": "c", "role": "customer"})
        check(False, "customer refused")
    except HTTPException as e:
        check(e.status_code == 403, "customers get no bell")

    await an.read_one(an.ReadBody(id="order:o1"), user=SA)
    r = await an.notifications(user=SA)
    check(r["unread"] == 4 and not next(i for i in r["items"] if i["id"] == "order:o1")["unread"], "opening one marks it read")
    await an.read_all(user=SA)
    r = await an.notifications(user=SA)
    check(r["unread"] == 0, "mark all read")
    await db.contact_messages.insert_one({"id": "m2", "name": "C", "subject": "Hello", "created_at": (datetime.now(timezone.utc) + timedelta(seconds=1)).isoformat()})
    r = await an.notifications(user=SA)
    check(r["unread"] == 1 and r["items"][0]["id"] == "message:m2", "something new after that is unread again")
    r2 = await an.notifications(user=FUL)
    check(r2["unread"] >= 1 or not any(True for _ in r2["items"]), "read state is per person")

asyncio.run(main())
print(f"\n{'ALL OK' if not failed else f'{failed} FAILED'}")
sys.exit(1 if failed else 0)
