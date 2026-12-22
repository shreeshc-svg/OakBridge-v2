"""Academy insights (academy_insights_core + academy_insights.py), Dec 2026.
Fake DB; marketing/audit are stubs, growth is real (its counting rule is what
is tested) except its request filter and its email sender. Run: python backend/tests/test_academy_insights.py"""
import asyncio
import json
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
        for c in reversed(type(self).__mro__):
            for kk, v in c.__dict__.items():
                if not kk.startswith("_") and not callable(v):
                    setattr(self, kk, list(v) if isinstance(v, list) else v)
        self.__dict__.update(k)


def _mod(name, **attrs):
    m = types.ModuleType(name)
    m.__dict__.update(attrs)
    sys.modules[name] = m


class Req:
    def __init__(self, body, ua="Mozilla", token=None):
        self.body_, self.ua, self.token = body, ua, token
        self.headers = {"user-agent": ua}


db, SENT, AUD = DB(), [], []
USERS = {"tok-cust": {"id": "u1", "email": "asha@x.in", "name": "Asha", "role": "customer"},
         "tok-cust2": {"id": "u2", "email": "vik@x.in", "name": "Vik", "role": "customer"},
         "tok-staff": {"id": "s1", "email": "staff@oakbridge.in", "name": "Staff", "role": "manager"}}


async def _beacon(request):
    if "bot" in request.ua:
        return None
    return json.loads(request.body_), {}, "Direct", request.ua


async def _user_opt(request):
    return USERS.get(request.token)


async def _send_auto(kind, contact, order, subject, blocks, occasion=None):
    SENT.append({"kind": kind, "to": contact["email"], "blocks": blocks, "occasion": occasion})
    return True


async def _audit(db_, action, **k):
    AUD.append(action)


_mod("fastapi", APIRouter=_Router, HTTPException=HTTPException, Depends=lambda *a, **k: None, Request=object)
_mod("fastapi.responses", Response=lambda status_code=200: {"status": status_code})
_mod("pydantic", BaseModel=BaseModel)
_mod("audit", audit_log=_audit)
_mod("extensions", db=db, require_admin=None, require_superadmin=None, get_current_user=None, get_current_user_optional=_user_opt)
_mod("rbac", ADMIN_ROLES=frozenset({"admin", "editor", "fulfilment", "manager", "superadmin", "warehouse"}))
_mod("marketing_core", normalise_email=lambda e: (e or "").strip().lower())
_mod("marketing", SITE="https://www.oakbridge.in")
import growth  # noqa: E402
growth._beacon, growth._send_auto = _beacon, _send_auto
import academy_insights_core as core  # noqa: E402
import academy_insights as ai  # noqa: E402

print("-- rules --")
check(core.clean_key("step", "pay") == "pay" and core.clean_key("step", "hack") is None and core.clean_key("visit", "page") == "page", "steps from a fixed list")
check(core.clean_key("click", "  Register\n now  ") == "Register now" and core.clean_key("click", "<b>x</b>") == "bx/b" and len(core.clean_key("click", "x" * 200)) == 60,
      "click labels: one line, no markup, capped")
check(core.clean_key("evil", "x") is None and core.clean_key("click", "") is None, "unknown kinds / empty keys dropped")
check(core.furthest("books", "register") == "books" and core.furthest("books", "pay") == "pay" and core.furthest(None, "page") == "page", "furthest step kept")
sub = {"email_consent": {"status": "subscribed"}}
check(core.can_market(sub) and not core.can_market({"email_consent": {"status": "transactional"}}) and not core.can_market({**sub, "suppressed": True})
      and not core.can_market(None), "marketing only with consent (and not suppressed)")


async def main():
    T = lambda body, **k: ai.track(Req(json.dumps(body), **k))  # noqa: E731
    print("-- tracking --")
    await T({"kind": "visit", "key": "page"})
    await T({"kind": "click", "key": "Register"})
    await T({"kind": "visit", "key": "page"}, ua="Googlebot")
    await T({"kind": "visit", "key": "page"}, token="tok-staff")
    await T({"kind": "click", "key": "Register"}, token="tok-staff")
    rows = await db.academy_stats.find({}, {"_id": 0}).to_list(100)
    tally = {(r["kind"], r["key"]): r["n"] for r in rows}
    check(tally.get(("visit", "page")) == 1 and tally.get(("click", "Register")) == 1, "anonymous visit + click counted; bots and staff not")
    check(await db.academy_leads.count_documents({}) == 0, "anonymous visitors leave no lead record")
    await T({"kind": "visit", "key": "page"}, token="tok-cust")
    await T({"kind": "click", "key": "Attend the Workshop"}, token="tok-cust")
    await T({"kind": "visit", "key": "register"}, token="tok-cust")
    await T({"kind": "step", "key": "books"}, token="tok-cust")
    await T({"kind": "visit", "key": "page"}, token="tok-cust2")
    lead = await db.academy_leads.find_one({"user_id": "u1"}, {"_id": 0})
    lc = await db.academy_lead_clicks.find_one({"user_id": "u1", "key": "Attend the Workshop"}, {"_id": 0})
    check(lead.get("visits") == 1 and lc["n"] == 1 and lead["furthest"] == "books" and lead["email"] == "asha@x.in",
          "signed-in customer: visits, clicks and furthest step on their lead")

    print("-- admin summary --")
    await db.mk_contacts.insert_one({"id": "c1", "email": "asha@x.in", "email_norm": "asha@x.in", "email_consent": {"status": "subscribed"}})
    await db.mk_contacts.insert_one({"id": "c2", "email": "vik@x.in", "email_norm": "vik@x.in", "email_consent": {"status": "transactional"}})
    now = datetime.now(timezone.utc)
    await db.workshops.insert_one({"id": "w1", "title": "DPDP Readiness Lab", "published": True})
    await db.workshop_bookings.insert_one({"id": "b1", "number": "OAK-WS-1", "workshop_id": "w1", "status": "expired", "seats": 2, "total": 6400,
                                           "billing": {"email": "asha@x.in", "name": "Asha"}, "created_at": now.isoformat()})
    await db.workshop_bookings.insert_one({"id": "b2", "number": "OAK-WS-2", "workshop_id": "w1", "status": "pending", "seats": 1, "total": 3500,
                                           "billing": {"email": "vik@x.in", "name": "Vik"}, "created_at": now.isoformat()})
    await db.workshop_bookings.insert_one({"id": "b3", "number": "OAK-WS-3", "workshop_id": "w1", "status": "expired", "seats": 1, "total": 3500,
                                           "billing": {"email": "paid@x.in", "name": "Paid"}, "created_at": now.isoformat()})
    await db.workshop_bookings.insert_one({"id": "b4", "number": "OAK-WS-4", "workshop_id": "w1", "status": "paid", "seats": 1, "total": 3500,
                                           "billing": {"email": "paid@x.in", "name": "Paid"}, "created_at": now.isoformat(), "paid_at": now.isoformat()})
    s = await ai.summary(days=30)
    check(s["totals"]["visits"] == 3 and s["totals"]["register_opened"] == 1 and s["totals"]["paid"] == 1, "totals: visits, registration opened, paid")
    check([f["label"] for f in s["funnel"]][-1] == "Paid" and s["funnel"][0]["n"] == 3, "funnel from visit to paid")
    leads = {x["email"]: x for x in s["leads"]}
    check(leads["asha@x.in"]["top_clicks"] == [("Attend the Workshop", 1)] and leads["asha@x.in"]["can_market"] and leads["asha@x.in"]["consent"] == "subscribed" and not leads["vik@x.in"]["can_market"], "leads show consent")
    un = {x["email"] for x in s["unfinished"]}
    check(un == {"asha@x.in", "vik@x.in"}, "unfinished registrations: not paid since (someone who later paid is left out)")

    print("-- marketing list: consent only --")
    SA = {"email": "boss@oakbridge.in", "role": "superadmin"}
    r = await ai.to_list(ai.ToListIn(emails=["asha@x.in", "vik@x.in", "ghost@x.in"], name="DPDP interest"), user=SA)
    c1 = await db.mk_contacts.find_one({"id": "c1"}, {"_id": 0}); c2 = await db.mk_contacts.find_one({"id": "c2"}, {"_id": 0})
    check(r["added"] == 1 and r["left_out"] == 2 and r["list_id"] in c1.get("lists", []) and not c2.get("lists"), "only consented leads go into the list")
    try:
        await ai.to_list(ai.ToListIn(emails=["vik@x.in"]), user=SA)
        check(False, "no consented leads -> refused")
    except HTTPException as e:
        check(e.status_code == 400, "no consented leads -> refused")

    print("-- reminder: consent only, once --")
    try:
        await ai.remind("b2", user=SA)
        check(False, "no consent -> no reminder")
    except HTTPException as e:
        check(e.status_code == 400 and not SENT, "no consent -> no reminder")
    r = await ai.remind("b1", user=SA)
    check(r["sent"] and SENT[-1]["to"] == "asha@x.in" and "/academy/register" in SENT[-1]["blocks"][-1]["url"] and SENT[-1]["occasion"] == "academy-remind:b1",
          "consented: one reminder with a link to the registration page")
    try:
        await ai.remind("b1", user=SA)
        check(False, "only once per registration")
    except HTTPException:
        check(True, "only once per registration")
    try:
        await ai.remind("b4", user=SA)
        check(False, "paid bookings can't be 'reminded'")
    except HTTPException as e:
        check(e.status_code == 404, "paid bookings can't be 'reminded'")
    print("-- company addresses + removing rows --")
    USERS["tok-emp"] = {"id": "u9", "email": "khushi.mehra@oakbridge.in", "name": "Khushi", "role": "customer"}
    before = await db.academy_stats.find_one({"kind": "visit", "key": "page"}, {"_id": 0})
    await T({"kind": "visit", "key": "page"}, token="tok-emp")
    after = await db.academy_stats.find_one({"kind": "visit", "key": "page"}, {"_id": 0})
    check(after["n"] == before["n"] and await db.academy_leads.count_documents({"user_id": "u9"}) == 0, "@oakbridge.in visitors: not counted, no lead")
    await db.workshop_bookings.insert_one({"id": "b9", "number": "OAK-WS-9", "workshop_id": "w1", "status": "expired", "seats": 1, "total": 5200,
                                           "billing": {"email": "khushi.mehra@oakbridge.in", "name": "khushi"}, "created_at": now.isoformat()})
    await db.workshop_bookings.insert_one({"id": "b10", "number": "OAK-WS-10", "workshop_id": "w1", "status": "paid", "seats": 1, "total": 5200,
                                           "billing": {"email": "test@oakbridge.in", "name": "t"}, "created_at": now.isoformat(), "paid_at": now.isoformat()})
    s2 = await ai.summary(days=30)
    check("khushi.mehra@oakbridge.in" not in {x["email"] for x in s2["unfinished"]} and s2["totals"]["paid"] == 1, "company bookings left out of leads and the paid count")
    await ai.hide("b2", user=SA)
    check("vik@x.in" not in {x["email"] for x in (await ai.summary(days=30))["unfinished"]} and await db.workshop_bookings.count_documents({"id": "b2"}) == 1,
          "Remove hides a row from Insights (booking record kept)")
    try:
        await ai.hide("b4", user=SA)
        check(False, "a paid booking can't be 'removed'")
    except HTTPException as e:
        check(e.status_code == 404, "a paid booking can't be 'removed'")

    print("-- withdrawing consent (Privacy Notice §2.13) --")
    await db.users.insert_one({"id": "u1", "email": "asha@x.in"})
    await ai.forget("u1", user=SA)
    check(await db.academy_leads.count_documents({"user_id": "u1"}) == 0 and await db.academy_lead_clicks.count_documents({"user_id": "u1"}) == 0,
          "Forget deletes their Academy record")
    USERS["tok-cust"]["academy_optout"] = True
    await T({"kind": "visit", "key": "page"}, token="tok-cust")
    check(await db.academy_leads.count_documents({"user_id": "u1"}) == 0, "...and nothing new is recorded for them")
    legal = open(os.path.join(os.path.dirname(HERE), "legal_defaults.py")).read()
    check("**2.13 Oakbridge Academy activity.**" in legal and '_AGREEMENT_VERSION = "21 December 2026"' in legal, "Privacy Notice §2.13 added; signed-in users asked to re-accept")
    src = open(os.path.join(os.path.dirname(HERE), "server.py")).read()
    check("app.include_router(academy_insights_public_router)" in src and "app.include_router(academy_insights_admin_router)" in src, "routers mounted")
    rb = open(os.path.join(os.path.dirname(HERE), "rbac.py")).read()
    check('"academy-insights"' in rb, "RBAC: Academy workshops section")


async def people_only():
    """Dec 2026: from the first proven visit on, only people are counted."""
    print("-- people, not machines --")
    T = lambda body, **k: ai.track(Req(json.dumps(body), **k))  # noqa: E731
    today = ai._day()
    for c in ("academy_stats", "academy_leads", "visit_stats", "workshop_bookings"):
        await getattr(db, c).delete_many({})
    growth._PEOPLE["since"] = None
    old_day = ai._day(datetime.now(timezone.utc) - timedelta(days=3))
    await db.academy_stats.insert_one({"day": old_day, "kind": "visit", "key": "page", "n": 7})   # counted the old way, days ago
    await T({"kind": "visit", "key": "page"})                                                     # an old tab, hours before the switch
    s = await ai.summary(days=30)
    check(s["people_since"] is None and s["machines"] == 0 and s["totals"]["visits"] == 8, "before the switch: counted as before, no switch day, no machines")

    await growth.track_visit(Req(json.dumps({"proven": 1, "path": "/academy/register"})))         # the first proven visit = the switch
    await T({"kind": "visit", "key": "register", "utm_source": "email", "proven": 1})
    await T({"kind": "step", "key": "books", "proven": 1})
    await T({"kind": "click", "key": "Next", "proven": 1})
    await T({"kind": "visit", "key": "page"})                                                     # an old tab after it
    await T({"kind": "visit", "key": "page"}, token="tok-cust2")
    await growth.track_visit(Req(json.dumps({"machine": 1, "path": "/academy"})))
    await growth.track_visit(Req(json.dumps({"machine": 1, "path": "/academy/register"})))
    await growth.track_visit(Req(json.dumps({"machine": 1, "path": "/books/academy"})))
    s = await ai.summary(days=30)
    f = {x["label"]: x for x in s["funnel"]}
    check(s["people_since"] == today and s["machines"] == 2, "switch day known; only machines that landed on the Academy")
    check(s["totals"]["visits"] == 7 and next(d for d in s["daily"] if d["day"] == today)["visits"] == 0, "old days untouched; unmarked calls on the switch day left out")
    check(s["totals"]["register_opened"] == 1 and s["totals"]["from_email"] == 1 and f["Reached Books"]["n"] == 1 and s["clicks"] == [{"key": "Next", "n": 1}], "proven visit, step, click and email source counted")
    check(await db.academy_leads.count_documents({}) == 0, "an unmarked call after the switch leaves no lead either")

    print("-- a funnel step larger than the one above explains itself --")
    await db.academy_stats.delete_many({"day": old_day})
    f = (await ai.summary(days=30))["funnel"]
    check(f[0]["n"] == 0 and f[1]["n"] == 1 and "directly" in f[1]["note"] and not any(x["note"] for x in (f[0], f[2], f[3])), "registration > page: says many links open it directly")
    check("bookings" in core.funnel_notes([("Pressed Pay", 0), ("Paid", 2)])[1]["note"] and "before this period" in core.funnel_notes([("Opened registration", 1), ("Reached Books", 2)])[1]["note"], "...and the other steps too")

    print("-- click labels can't grow without end --")
    core.CLICK_KEYS_PER_DAY = 3
    for i in range(6):
        await T({"kind": "click", "key": f"junk {i}", "proven": 1})
    await T({"kind": "click", "key": "Next", "proven": 1})
    c = {x["key"]: x["n"] for x in (await ai.summary(days=30))["clicks"]}
    check(c == {"Next": 2, "junk 0": 1, "junk 1": 1, "(other)": 4}, f"past the daily limit new labels share one row; known ones still count ({c})")


asyncio.run(main())
asyncio.run(people_only())
print(f"\n{failed} FAILED" if failed else "\nALL PASSED")
sys.exit(1 if failed else 0)
