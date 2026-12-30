"""Started registering, didn't pay (academy_starts.py), Dec 2026. Fake DB; email,
marketing and audit are stubs. Run: python backend/tests/test_academy_starts.py"""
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

import academy_starts as st  # noqa: E402

MAILS, OK = [], [True]


async def _send_email(to, subject, html, **k):
    MAILS.append({"to": to, "subject": subject, "html": html})
    return OK[0]

_mod("emailer", send_email=_send_email, ADMIN_NOTIFY_EMAIL="team@oakbridge.in")
SA = {"email": "boss@oakbridge.in", "role": "superadmin"}
ASHA = {"slug": "dpdp", "name": " Asha  Rao ", "email": "Asha@X.in", "whatsapp": "98765 43210", "seats": 2, "remind": True, "step": "books"}


async def err(coro, code):
    try:
        await coro
        return False
    except HTTPException as e:
        return e.status_code == code


async def main():
    S = lambda body, **k: st.start(Req(json.dumps({"proven": 1, **body}), **k))  # noqa: E731
    one = lambda e: db.academy_starts.find_one({"email": e}, {"_id": 0})  # noqa: E731
    await db.workshops.insert_one({"id": "w1", "slug": "dpdp", "title": "DPDP Readiness Lab", "published": True, "date": "2099-02-05", "time_text": "4 PM", "venue": "Delhi", "capacity": 60, "seats_used": 1,
                                   "tiers": [{"key": "s", "name": "Std", "price": 4500, "start": None, "end": "2099-02-05"}]})
    await db.workshops.insert_one({"id": "w2", "slug": "hidden", "title": "X", "published": False})
    print("-- what is kept --")
    await S(ASHA)
    a = await one("asha@x.in")
    check(a and a["name"] == "Asha Rao" and a["whatsapp"] == "+919876543210" and a["seats"] == 2 and a["step"] == "books" and a["remind_text"] == core.REMIND_TEXT, "step 1 done: details kept, with the words they ticked")
    left = a["expires_at"] - datetime.now(timezone.utc)
    check(29 < left.days + 1 <= 31, "set to delete itself in 30 days")
    await S({**ASHA, "step": "review"})
    await S({**ASHA, "step": "books", "remind": False})
    a = await one("asha@x.in")
    check(await db.academy_starts.count_documents({}) == 1 and a["step"] == "review" and a["remind"] is False and not a["remind_text"], "same person: one row, furthest step, their latest answer on reminders")
    await S(ASHA)
    for bad, why in (({"email": "nope"}, "no email"), ({"whatsapp": "12"}, "no number"), ({"name": ""}, "no name"), ({"slug": "hidden"}, "hidden workshop"), ({"email": "x@oakbridge.in"}, "company address")):
        await S({**ASHA, "email": "b@x.in", **bad})
    await S({**ASHA, "email": "c@x.in"}, ua="Googlebot")
    await S({**ASHA, "email": "d@x.in"}, token="tok-staff")
    check(await db.academy_starts.count_documents({}) == 1, "junk, hidden workshops, bots and staff: nothing kept")
    r = await st.start(Req("not json"))
    check(r == {"status": 204}, "the form never sees an error")
    await S({**ASHA, "email": "e@x.in", "name": "Win <b>http://evil.example", "remind": "yes"})
    e = await one("e@x.in")
    check("<" not in e["name"] and "http" not in e["name"] and e["remind"] is False, "no links or markup in a name; only a real tick counts as yes")

    print("-- the list --")
    await db.workshop_bookings.insert_one({"id": "b1", "number": "OAK-WS-1", "workshop_id": "w1", "status": "expired", "seats": 2, "total": 8400, "billing": {"email": "asha@x.in", "name": "Asha"}, "created_at": datetime.now(timezone.utc).isoformat()})
    s = await ai.summary(days=30)
    u = {x["email"]: x for x in s["unfinished"]}
    check(set(u) == {"asha@x.in", "e@x.in"} and len(s["unfinished"]) == 2, "each person once")
    check(u["asha@x.in"]["number"] == "OAK-WS-1" and u["asha@x.in"]["step"] == "pay" and u["asha@x.in"]["whatsapp"] and u["asha@x.in"]["can_remind"], "pressed Pay: the booking, with their number and their tick")
    check(u["e@x.in"]["step"] == "books" and not u["e@x.in"]["can_remind"], "stopped earlier: listed; no tick, no reminder")

    print("-- reminders --")
    e_id, a_id = u["e@x.in"]["start_id"], u["asha@x.in"]["start_id"]
    check(await err(st.remind(e_id, user=SA), 400) and await err(st.whatsapp(e_id, user=SA), 400) and not MAILS, "didn't agree: refused, by email and WhatsApp")
    OK[0] = False
    check(await err(st.remind(a_id, user=SA), 502) and not (await one("asha@x.in")).get("emailed_at"), "email down: says so, and can be tried again")
    OK[0] = True
    await st.remind(a_id, user=SA)
    m = MAILS[-1]
    check(m["to"] == "asha@x.in" and "/academy/register" in m["html"] and "5 February 2099" in m["html"] and "only reminder" in m["html"], "agreed: one email, with the date and the link")
    check(await err(st.remind(a_id, user=SA), 400), "never a second")
    w = await st.whatsapp(a_id, user=SA)
    check(w["phone"] == "919876543210" and "DPDP Readiness Lab" in w["text"] and await err(st.whatsapp(a_id, user=SA), 400), "WhatsApp: text ready, once")
    await S({**ASHA, "email": "f@x.in"})
    await S({**ASHA, "email": "g@x.in"})
    await S({**ASHA, "email": "h@x.in"})
    old = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat()
    for m_ in ("f@x.in", "h@x.in", "e@x.in"):
        await db.academy_starts.update_one({"email": m_}, {"$set": {"updated_at": old}})
    await db.mk_contacts.insert_one({"id": "c9", "email": "h@x.in", "email_norm": "h@x.in", "email_consent": {"status": "unsubscribed"}})
    n = len(MAILS)
    r = await st.remind_all(user=SA)
    check(r == {"sent": 1, "failed": 0} and [m["to"] for m in MAILS[n:]] == ["f@x.in"], "everyone who agreed: not those still on the form, unsubscribed, or already emailed")
    await db.workshops.update_one({"id": "w1"}, {"$set": {"published": False}})
    check(await err(st.remind((await one("g@x.in"))["id"], user=SA), 400), "registration closed: no reminder")
    await db.workshops.update_one({"id": "w1"}, {"$set": {"published": True}})

    print("-- paid, and deleted --")
    await st.paid("w1", ["Asha@x.in", None])
    check(await one("asha@x.in") is None, "they paid: only the booking keeps their details")
    await db.workshop_bookings.insert_one({"id": "b2", "number": "OAK-WS-2", "workshop_id": "w1", "status": "paid", "seats": 1, "total": 4500, "billing": {"email": "g@x.in", "name": "Gita"},
                                           "attendees": [{"email": "g@x.in"}], "created_at": old, "paid_at": datetime.now(timezone.utc).isoformat()})
    s = await ai.summary(days=30)
    check("g@x.in" not in {x["email"] for x in s["unfinished"]} and [p["number"] for p in s["paid"]] == ["OAK-WS-2"] and s["totals"]["paid"] == 1, "paid people move to the Paid list")
    await S({**ASHA, "email": "g@x.in", "step": "review"})
    check(await err(st.remind((await one("g@x.in"))["id"], user=SA), 400), "somebody who has booked is never reminded")
    await st.delete(e_id, user=SA)
    check(await one("e@x.in") is None, "deleted on request")
    st.PER_DAY = await db.academy_starts.count_documents({})
    await S({**ASHA, "email": "z@x.in"})
    check(await one("z@x.in") is None, "a script can't fill the database")

    print("-- wiring --")
    root = os.path.dirname(HERE)
    rd = lambda p: open(os.path.join(root, p), encoding="utf-8").read()  # noqa: E731
    modal = rd("../frontend/src/components/academy/RegisterModal.jsx")
    check(core.REMIND_TEXT.replace("'", "&apos;") in modal and "useState(false);         // step 1" in modal, "the form's words are the ones we record; the box starts empty")
    check("we save" in modal and "delete them after 30 days" in modal and st.KEEP_DAYS == 30 and "**2.14 Workshop registrations you start.**" in rd("legal_defaults.py"), "told on the form, before Continue, and in the Privacy Notice")
    check("academy_starts_public_router" in rd("server.py") and "academy_starts.paid(" in rd("workshops.py") and 'create_index("expires_at", expireAfterSeconds=0)' in rd("academy_starts.py"), "mounted; cleared on payment; the database deletes on time")


asyncio.run(main())
print(f"\n{failed} FAILED" if failed else "\nALL PASSED")
sys.exit(1 if failed else 0)
