"""Admin → Reports (reports_core.py, reports.py, site_changes.py), Dec 2026.
Fake DB; the HRM, email and audit are stubs.
Run: python backend/tests/test_reports.py"""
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

PEOPLE = {"renu": {"name": "Renu Rawat", "status": "active", "work_email": "renu@x.in"}, "riya": {"name": "Riya S", "status": "active", "work_email": "riya@x.in"},
          "gone": {"name": "Old Hand", "status": "exited", "work_email": "old@x.in"},
          "58dc542c-294e-457c-811b-cc232bc319da": {"name": "Rohan Kapoor", "status": "active", "work_email": "rohan@x.in"}}


async def _people():
    return {i: dict(p, id=i) for i, p in PEOPLE.items()}


async def _calendar(fy, emp=None):
    return ["2027-01-26"], [], {"weekdays": [6], "saturdays": [2]}

_mod("fastapi", APIRouter=_Router, HTTPException=HTTPException, Depends=lambda *a, **k: None)
_mod("pydantic", BaseModel=BaseModel)
_mod("audit", audit_log=_audit)
_mod("extensions", db=db, require_admin=None, require_superadmin=None)
_mod("emailer", send_email=_send)
_mod("hrm", _people=_people)
_mod("hrm_leave", _calendar=_calendar)
import reports as rp  # noqa: E402
import reports_core as core  # noqa: E402
from site_changes import CHANGES  # noqa: E402

D = date.fromisoformat
CLOCK = [datetime(2026, 12, 30, 4, 0, tzinfo=timezone.utc)]
rp._now = lambda: CLOCK[0]
SA = {"email": "rohan@x.in", "role": "superadmin"}


def at(s):   # an India time
    CLOCK[0] = datetime.fromisoformat(s).replace(tzinfo=core.IST).astimezone(timezone.utc)


async def tick():
    rp._checked = -1e9
    if await rp.due():
        await rp._job({})
        return True
    return False


async def err(coro, code, text=""):
    try:
        await coro
        return False
    except HTTPException as e:
        return e.status_code == code and text in str(e.detail)


def order(n, paid, total, title="Book A", qty=1, **k):
    return {"id": n, "order_number": n, "payment_status": "paid", "status": "confirmed", "paid_at": paid, "created_at": paid, "total": total, "state": "Delhi",
            "full_name": "Secret Person", "email": "secret@buyer.in", "items": [{"title": title, "quantity": qty}], **k}


async def main():
    print("-- rules --")
    check(core.ist_day("2026-12-28T19:00:00+00:00") == D("2026-12-29") and core.ist_day("2026-12-28T18:00:00Z") == D("2026-12-28") and core.ist_day("x") is None, "days are India's days")
    check(core.daily_window(D("2026-12-30"), None) == (D("2026-12-29"), D("2026-12-29")), "first report: yesterday")
    check(core.daily_window(D("2027-01-04"), D("2027-01-01")) == (D("2027-01-02"), D("2027-01-03")), "after a weekend: the days since the last one")
    check(core.daily_window(D("2027-03-01"), D("2026-12-29"))[0] == D("2027-02-19"), "at most 10 days")
    check([core.rupees(x) for x in (0, 999, 1000, 123456, 12345678.6, -1500)] == ["₹0", "₹999", "₹1,000", "₹1,23,456", "₹1,23,45,679", "-₹1,500"], "rupees")
    check(core.change(120, 100) == "up 20%" and core.change(5, 0) == "" and core.month_end(D("2027-02-05")) == D("2027-02-28") and core.prev_month(D("2027-01-31")) == D("2026-12-01"), "change, months")
    f = core.sales_figures([order("a", "2027-02-28T05:00:00Z", 10), order("b", "2027-03-31T05:00:00Z", 30)], D("2027-03-31"), D("2027-03-31"))
    check(f["last_same"]["amount"] == 10 and f["last_same_to"] == "2027-02-28", "31 March compares with all of February")
    check(core.clean_costs([{"name": "Ads", "amount": "-1"}])[1] and core.clean_costs([{"name": "Ads", "amount": "nan"}])[1] and core.clean_costs([{"name": "", "amount": 1}])[1] and core.clean_costs([{"name": "Ads", "amount": "12.5"}])[0][0]["amount"] == 12.5, "costs checked")
    ids = [c[0] for c in CHANGES]
    check(len(ids) == len(set(ids)) and all(c[2] in ("new", "upgrade") and D(c[1]) and all(c[3:]) for c in CHANGES), "site_changes.py: unique ids, valid dates and kinds")

    print("-- daily report --")
    await db.orders.insert_many([
        order("OAK-1", "2026-12-29T05:00:00+00:00", 700, "DPDP Guide", 2), order("OAK-2", "2026-12-28T19:30:00+00:00", 300, "<Tax> & Law"),
        order("OAK-3", "2026-12-29T19:00:00+00:00", 999), order("OAK-4", "2026-12-29T06:00:00+00:00", 450, status="cancelled"),
        order("OAK-5", "2026-11-10T06:00:00+00:00", 500), {**order("OAK-6", None, 800), "payment_status": "pending", "created_at": "2026-12-29T07:00:00+00:00"},
        {**order("OAK-7", "2026-12-29T07:00:00+00:00", 100, "DPDP Guide"), "attribution": {"utm_source": "Newsletter"}}])
    at("2026-12-30T09:45")
    check(not await tick() and not MAILS, "off until switched on: nothing is sent")
    check(await err(rp.put_config(rp.ConfigIn(daily_on=True), user=SA), 400, "Choose who") and await err(rp.put_config(rp.ConfigIn(recipients={"sales": {"people": ["gone"]}}), user=SA), 400)
          and await err(rp.put_config(rp.ConfigIn(recipients={"sales": {"emails": ["nope"]}}), user=SA), 400), "needs recipients; leavers and bad addresses refused")
    ov = await rp.overview()
    check(ov["recipients"]["upgrades"]["people"] == ["renu", "riya"] and ov["to"]["upgrades"] == [] and not ov["saved"], "Renu and Riya suggested, but nobody gets anything until saved")
    omt = {"people": ["renu", "riya"], "emails": []}
    r = await rp.put_config(rp.ConfigIn(recipients={"sales": {"people": ["riya"], "emails": ["Dir@x.in", "dir@x.in"]}, "upgrades": omt, "initiatives": omt, "investment": {"emails": ["dir@x.in"]}}, daily_on=True), user=SA)
    check(r["daily_from"] == "2026-12-31" and not await tick(), "switched on after 9:30: starts tomorrow, not this minute")
    pv = await rp.daily_preview()
    check("3 orders, ₹1,100" in pv["html"] and "Tue 29 Dec 2026" in pv["subject"], "yesterday, by India's clock: 3 orders, ₹1,100")
    check("1 paid order later cancelled" in pv["html"] and "1 checkout was started" in pv["html"], "cancelled and unpaid shown apart")
    check("&lt;Tax&gt; &amp; Law" in pv["html"] and "Secret" not in pv["html"] and "secret@" not in pv["html"], "titles escaped; no customer's name or email")
    check(not MAILS, "a preview sends nothing")
    await rp.send_test(rp.TestIn(id="sales"), user=SA)
    check([m["to"] for m in MAILS] == ["rohan@x.in"] and MAILS[0]["subject"].startswith("[TEST]"), "a test goes only to the person who pressed it")
    MAILS.clear()
    at("2026-12-31T09:29")
    check(not await tick(), "not before 9:30")
    at("2026-12-31T09:31")
    await tick()
    check(len(MAILS) == 1 and sorted(MAILS[0]["to"]) == ["Dir@x.in", "riya@x.in"] or sorted(MAILS[0]["to"]) == ["dir@x.in", "riya@x.in"], "sent at 9:30 to the saved people, each once")
    check("Wed 30 Dec 2026" in MAILS[0]["subject"] and "₹999" in MAILS[0]["html"], "covers yesterday")
    for _ in range(3):
        await tick()
    check(len(MAILS) == 1, "once a day")

    print("-- days off and failures --")
    MAILS.clear()
    at("2027-01-01T09:31")
    MAIL_OK[0] = False
    await tick()
    n = len([m for m in MAILS if "Website sales" in m["subject"]])
    await tick()
    check(n == 1 and len([m for m in MAILS if "Website sales" in m["subject"]]) == 1, "email down: waits before trying again")
    MAIL_OK[0] = True
    at("2027-01-01T09:50")
    await tick()
    rec = await db.reports.find_one({"id": "sales-2027-01-01"})
    check(rec["status"] == "sent" and rec["tries"] == 2, "then sent")
    MAILS.clear()
    at("2027-01-03T10:00")
    check(not await tick() and not MAILS, "Sunday: nothing")
    at("2027-01-04T10:00")
    await tick()
    check("Fri 1 Jan 2027 to Sun 3 Jan 2027" in MAILS[0]["subject"] and "no paid orders" in MAILS[0]["subject"], "Monday covers the days since, and says when there were no orders")
    at("2027-01-26T10:00")
    rp._checked = -1e9
    check(not await rp._daily_due(await rp._config()), "a company holiday: nothing")

    print("-- monthly drafts --")
    drafts = {k: await db.reports.find_one({"id": f"{k}-2026-12"}, {"_id": 0}) for k in core.MONTHLY}
    check(all(d and d["status"] == "draft" for d in drafts.values()), "the 1st: three drafts for December")
    check(await db.reports.find_one({"id": "upgrades-2026-11"}) is None, "none for months before the reports began")
    up = await rp.get_one("upgrades-2026-12")
    check(len(up["report"]["items"]) == sum(c[2] == "upgrade" for c in CHANGES) and not up["not_ready"] and sorted(up["to"]) == ["renu@x.in", "riya@x.in"], "Updates & Upgrade: filled in, for Renu and Riya")
    items = [{**up["report"]["items"][0], "title": "Edited <b>"}]
    b = up["report"]["updated_at"]
    CLOCK[0] += timedelta(seconds=1)
    up = await rp.edit("upgrades-2026-12", rp.EditIn(items=items, note="Hello\nteam", base=b), user=SA)
    check("Edited &lt;b&gt;" in up["html"] and "Hello<br>team" in up["html"] and up["new_items"] == 0, "edited; removed items aren't offered again")
    check(await err(rp.edit("upgrades-2026-12", rp.EditIn(items=[], base=b), user=SA), 409), "an old copy can't overwrite a newer one")
    m0 = len(MAILS)
    await rp.send("upgrades-2026-12", user=SA)
    check(len(MAILS) == m0 + 1 and sorted(MAILS[-1]["to"]) == ["renu@x.in", "riya@x.in"] and MAILS[-1]["subject"] == "Updates and Upgrade Report, December 2026", "sent when a person presses Send")
    check(await err(rp.send("upgrades-2026-12", user=SA), 409) and len(MAILS) == m0 + 1, "a second press sends nothing")
    await rp.reopen("upgrades-2026-12", user=SA)
    await rp.send("upgrades-2026-12", user=SA)
    check(MAILS[-1]["subject"].startswith("Corrected:"), "a correction says so")
    await rp.make(rp.MakeIn(kind="initiatives", month="2027-01"), user=SA)
    check(await err(rp.send("initiatives-2027-01", user=SA), 400, "isn't over yet") and await err(rp.make(rp.MakeIn(kind="initiatives", month="2027-02"), user=SA), 400), "a month can be drafted early, not sent early")

    print("-- investment --")
    inv = await rp.get_one("investment-2026-12")
    check("Enter an amount" in inv["not_ready"] and await err(rp.send("investment-2026-12", user=SA), 400, "Enter an amount"), "a blank bill can't go out as zero")
    f = inv["report"]["figures"]
    check(f["now"]["orders"] == 4 and f["now"]["amount"] == 2099 and f["before"]["amount"] == 500 and f["now"]["traced"] == [{"source": "newsletter", "orders": 1, "amount": 100}], f"December against November; orders traced to a link ({f['now']})")
    await rp.edit("investment-2026-12", rp.EditIn(costs=[{"name": "Ads", "amount": 5000}, {"name": "Hosting", "amount": 0}], base=inv["report"]["updated_at"]), user=SA)
    await rp.send("investment-2026-12", user=SA)
    check(MAILS[-1]["to"] == ["dir@x.in"] and "₹5,000 spent" in MAILS[-1]["html"] and "not proof" in MAILS[-1]["html"], "to the directors only; spend beside sales, no claim")
    at("2027-02-01T10:00")
    await tick()
    jan = await rp.get_one("investment-2027-01")
    check([c["amount"] for c in jan["report"]["costs"]] == [5000, 0] and "Check last month's" in jan["not_ready"], "last month's bills carry over, and must be confirmed")
    m0 = len(MAILS)
    at("2027-02-05T10:00")
    await tick()
    await tick()
    check(len([m for m in MAILS[m0:] if m["subject"].startswith("Reminder")]) == 1, "one reminder from the 5th")

    print("-- wiring --")
    root = os.path.dirname(HERE)
    rd = lambda n: open(os.path.join(root, n), encoding="utf-8").read()  # noqa: E731
    check("Depends(require_superadmin)]" in rd("reports.py").split("router = ")[1].split("\n")[0], "every route: super admins only")
    check("reports_router" in rd("server.py") and "import reports " in rd("worker.py") and 'dispatch("reports"' in rd("marketing.py"), "mounted; the worker runs it")
    check('"reports"' not in rd("rbac.py"), "not a section that can be granted")


asyncio.run(main())
print(f"\n{failed} FAILED" if failed else "\nALL PASSED")
sys.exit(1 if failed else 0)
