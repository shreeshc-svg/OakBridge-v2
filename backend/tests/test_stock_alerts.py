"""Low / out-of-stock emails (stock_alerts_core + stock_alerts.py), Dec 2026.
Fake DB; the emailer, HRM and threshold are stubs.
Run: python backend/tests/test_stock_alerts.py"""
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


db, SENT, AUD = DB(), [], []
STATE = {"send_ok": True, "threshold": 10}


async def _send_email(to, subject, html, **k):
    SENT.append({"to": to, "subject": subject, "html": html})
    return STATE["send_ok"]


async def _thr(explicit=None):
    return STATE["threshold"]


PEOPLE = {
    "9e00e22d-4d1d-4f92-b37f-bc6a9cb88b59": {"id": "9e00e22d-4d1d-4f92-b37f-bc6a9cb88b59", "name": "Bhupendra Yadav", "work_email": "bhupendra.y@oakbridge.in", "status": "active"},
    "20a3738e-3112-45f2-9c50-d6c9a7553375": {"id": "20a3738e-3112-45f2-9c50-d6c9a7553375", "name": "Shreesh Chandra", "work_email": "shreesh.chandra@oakbridge.in", "status": "active"},
    "013b0940-2425-4c2f-8020-bf0fb2b81ae7": {"id": "013b0940-2425-4c2f-8020-bf0fb2b81ae7", "name": "Vikesh Dhyani", "work_email": "vikes.dhyani@oakbridge.in", "status": "active"},
    "15753ca7-44ae-46d9-b889-e4697139375d": {"id": "15753ca7-44ae-46d9-b889-e4697139375d", "name": "Renu Rawat", "work_email": "renu.rawat@oakbridge.in", "status": "active"},
    "58dc542c-294e-457c-811b-cc232bc319da": {"id": "58dc542c-294e-457c-811b-cc232bc319da", "name": "Rohan Kapoor", "work_email": "rohan.kapoor@oakbridge.in", "status": "active"},
    "x-left": {"id": "x-left", "name": "Left Person", "work_email": "left@oakbridge.in", "status": "exited"},
    "x-other": {"id": "x-other", "name": "Other Person", "work_email": "other@oakbridge.in", "status": "active"},
}


async def _people():
    return {k: dict(v) for k, v in PEOPLE.items()}


async def _audit(db_, action, **k):
    AUD.append((action, k.get("meta")))


_handlers = {}
_mod("jobs", handler=lambda kind: (lambda fn: _handlers.setdefault(kind, fn)))
_mod("fastapi", APIRouter=_Router, HTTPException=HTTPException, Depends=lambda *a, **k: None)
_mod("pydantic", BaseModel=BaseModel)
_mod("audit", audit_log=_audit)
_mod("extensions", db=db, require_admin=None, require_superadmin=None)
_mod("emailer", send_email=_send_email)
_mod("features", _low_stock_threshold=_thr)
_mod("hrm", _people=_people)
import stock_alerts_core as core  # noqa: E402
import stock_alerts as sa  # noqa: E402
import warehouse_core  # noqa: E402,F401  (real inventory_kind)

print("-- core --")
check(core.level(0, 10) == "out" and core.level(-3, 10) == "out" and core.level(1, 10) == "low" and core.level(10, 10) == "low"
      and core.level(11, 10) == "ok" and core.level(None, 10) == "out", "levels: <=0 out, 1..threshold low, above ok")
B = lambda i, s, **k: ({"id": i, "title": f"Book {i}", "isbn": "978" + i, "stock": s, "wh_stock": s, **k}, k.pop("_kind", "book"))  # noqa: E731
ch, lv = core.sweep([B("a", 0), B("b", 5), B("c", 50)], {}, 10, first_run=True)
check(ch == [] and lv == {"a": "out", "b": "low", "c": "ok"}, "first run records levels, emails nothing")
ch, lv = core.sweep([B("a", 0), B("b", 0), B("c", 8), B("d", 3)], {"a": "out", "b": "low", "c": "ok"}, 10, first_run=False)
check([(c["id"], c["level"], c["was"]) for c in ch] == [("b", "out", "low"), ("d", "low", "ok"), ("c", "low", "ok")],
      "only changes for the worse; out first, then fewest copies")
ch, _ = core.sweep([B("a", 0)], {"a": "out"}, 10, False)
check(ch == [], "already out -> no repeat")
ch, lv = core.sweep([B("a", 40)], {"a": "out"}, 10, False)
check(ch == [] and lv == {"a": "ok"}, "restocked -> silent, can alert again")
ch, _ = core.sweep([B("a", 0)], {"a": "ok"}, 10, False)
check(len(ch) == 1 and ch[0]["level"] == "out", "...and does, when it runs out again")
ch, lv = core.sweep([({"id": "h", "stock": 0, "product_type": "hamper"}, "book"), ({"id": "p", "stock": 0}, "preorder"),
                     ({"id": "q", "stock": 0}, "pod"), ({"id": "e", "stock": 0, "enabled": False}, "book"),
                     ({"id": "l", "stock": 0, "title": "Launched"}, "launched_empty")], {}, 10, False)
check([c["id"] for c in ch] == ["l"] and set(lv) == {"l"}, "hampers, pre-orders, POD, disabled skipped; launched-with-no-copies alerts")
check(core.subject([{"title": "Court Jester", "level": "out", "stock": 0}]) == "Stock alert: Court Jester — out of stock", "subject: one book out")
check(core.subject([{"title": "X", "level": "low", "stock": 3}]) == "Stock alert: X — only 3 left", "subject: one book low")
check(core.subject([{"title": "X", "level": "out", "stock": 0}, {"title": "Y", "level": "low", "stock": 2}, {"title": "Z", "level": "low", "stock": 4}])
      == "Stock alert: 1 out of stock, 2 running low", "subject: several")


async def main():
    print("-- sweep (fake DB) --")
    await db.books.insert_one({"id": "b1", "title": "Court Jester", "isbn": "9781", "stock": 20, "wh_stock": 20})
    await db.books.insert_one({"id": "b2", "title": "Law & <Laughter>", "isbn": "9782", "stock": 4, "wh_stock": None})
    await db.books.insert_one({"id": "b3", "title": "Hamper", "stock": 0, "product_type": "hamper"})
    r = await sa.run_sweep()
    check(r["first_run"] and not SENT, "switching on: today's levels saved, no email")
    await db.books.update_one({"id": "b1"}, {"$set": {"stock": 0}})
    await db.books.update_one({"id": "b2"}, {"$set": {"stock": 2}})
    r = await sa.run_sweep()
    check(r == {"first_run": False, "changes": 1, "sent": True} and len(SENT) == 1, "Court Jester ran out -> one email (b2 already low: silent)")
    m = SENT[-1]
    check(sorted(m["to"]) == sorted(p["work_email"] for p in PEOPLE.values() if p["id"] in sa.DEFAULT_PEOPLE),
          "sent to Bhupendra, Shreesh, Vikesh, Renu, Rohan (their HRM work emails)")
    check(m["subject"] == "Stock alert: Court Jester — out of stock" and "OUT OF STOCK" in m["html"] and "/admin/inventory" in m["html"], "email content")
    await sa.run_sweep()
    check(len(SENT) == 1, "next sweep: nothing new -> no email")

    print("-- send failure retries --")
    STATE["send_ok"] = False
    await db.books.update_one({"id": "b1"}, {"$set": {"stock": 30}})
    await sa.run_sweep()
    await db.books.update_one({"id": "b1"}, {"$set": {"stock": 3}})
    await sa.run_sweep()
    check(len(SENT) == 2, "low again -> tried")
    STATE["send_ok"] = True
    await sa.run_sweep()
    check(len(SENT) == 3 and SENT[-1]["subject"] == "Stock alert: Court Jester — only 3 left", "failed send is retried on the next sweep")
    await sa.run_sweep()
    check(len(SENT) == 3, "...once")

    print("-- escaping --")
    await db.books.update_one({"id": "b2"}, {"$set": {"stock": 0}})
    await sa.run_sweep()
    check("Law &amp; &lt;Laughter&gt;" in SENT[-1]["html"] and "<Laughter>" not in SENT[-1]["html"], "book titles HTML-escaped in the email")
    check("not counted" in SENT[-1]["html"], "no shelf count -> 'not counted'")

    print("-- recipients --")
    try:
        await sa.set_config(sa.PeopleBody(people=["x-left"]), user={"email": "boss@x", "role": "superadmin"})
        check(False, "exited employee refused")
    except HTTPException as e:
        check(e.status_code == 400, "exited employee refused")
    await sa.set_config(sa.PeopleBody(people=["x-other", "20a3738e-3112-45f2-9c50-d6c9a7553375"]), user={"email": "boss@x", "role": "superadmin"})
    check(AUD[-1][0] == "STOCK_ALERT_RECIPIENTS_SET", "change audited")
    check(sorted(await sa._recipients()) == ["other@oakbridge.in", "shreesh.chandra@oakbridge.in"], "saved list used instead of the default")
    PEOPLE["x-other"]["status"] = "exited"
    check(await sa._recipients() == ["shreesh.chandra@oakbridge.in"], "someone who leaves stops getting it")
    cfg = await sa.get_config(user={"role": "superadmin"})
    check(cfg["missing"] == ["x-other"] and not any(p["id"] == "x-left" for p in cfg["people"]), "screen lists active people; flags a chosen leaver")
    check("stock_alerts" in _handlers, "job registered")

    src = open(os.path.join(os.path.dirname(HERE), "stock_alerts.py"), encoding="utf-8").read()
    check("async def set_config(body: PeopleBody, user: dict = Depends(require_superadmin)):" in src
          and "async def get_config(user: dict = Depends(require_superadmin)):" in src, "recipients: super admins only")
    check("db.settings" not in src.split('"""', 2)[2], "recipients not kept in db.settings (served publicly)")
    mk = open(os.path.join(os.path.dirname(HERE), "marketing.py"), encoding="utf-8").read()
    wk = open(os.path.join(os.path.dirname(HERE), "worker.py"), encoding="utf-8").read()
    check('dispatch("stock_alerts", dedupe=ten_min)' in mk and "import stock_alerts" in wk, "queued every 10 minutes; the worker runs it")

asyncio.run(main())
print(f"\n{'ALL OK' if not failed else f'{failed} FAILED'}")
sys.exit(1 if failed else 0)
