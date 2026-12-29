"""Workshop eBook codes from the eReader API (workshop_ebooks*.py), Dec 2026.
Fake DB; the eReader is a stand-in that follows its written contract
("eBook Access Codes API", 29 Dec 2026). Razorpay, email and audit are stubs.
Run: python backend/tests/test_workshop_ebooks.py"""
import asyncio
import copy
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
        for c in reversed(type(self).__mro__):
            for kk, v in c.__dict__.items():
                if not kk.startswith("_") and not callable(v) and not isinstance(v, (staticmethod, classmethod, property)):
                    setattr(self, kk, copy.deepcopy(v) if isinstance(v, (list, dict)) else v)
        self.__dict__.update(k)

    def model_dump(self, exclude_none=False):
        out = {}
        for k, v in self.__dict__.items():
            v = v.model_dump() if isinstance(v, BaseModel) else [x.model_dump() if isinstance(x, BaseModel) else x for x in v] if isinstance(v, list) else v
            if not (exclude_none and v is None):
                out[k] = v
        return out


def _mod(name, **attrs):
    m = types.ModuleType(name)
    m.__dict__.update(attrs)
    sys.modules[name] = m
    return m


db, MAILS, AUD, ORDERS = DB(), [], [], []
RZP = {"payments": {}, "order_items": {}}


async def _audit(db_, action, **k):
    AUD.append((action, k.get("meta")))


async def _send_email(to, subject, html, reply_to=None, attachments=None, **k):
    MAILS.append({"to": to, "subject": subject, "html": html, "att": attachments})
    return True


class _Orders:
    def create(self, d):
        ORDERS.append(d)
        return {"id": f"order_{len(ORDERS)}"}


class _Util:
    def verify_payment_signature(self, d):
        if d["razorpay_signature"] != "good":
            raise ValueError("bad")


class _Client:
    order = _Orders()
    utility = _Util()


async def _fetch_payment(pid):
    return RZP["payments"].get(pid)


async def _fetch_order_payments(oid):
    return RZP["order_items"].get(oid, [])


_mod("fastapi", APIRouter=_Router, HTTPException=HTTPException, Depends=lambda *a, **k: None)
_mod("fastapi.responses", Response=lambda **k: k)
_mod("pydantic", BaseModel=BaseModel)
_mod("audit", audit_log=_audit)
_mod("extensions", db=db, require_admin=None, require_superadmin=None)
_mod("payments", _require_client=lambda: _Client(), RAZORPAY_KEY_ID="rzp_test_x", _fetch_payment=_fetch_payment,
     _fetch_order_payments=_fetch_order_payments)
_mod("emailer", send_email=_send_email, ADMIN_NOTIFY_EMAIL="team@oakbridge.in")
MX = {"gmial.com": False, "nowhere.invalid": False}


async def _domains_mx(domains):
    return {d: MX.get(d, True) for d in domains}


_mod("marketing", domains_mx=_domains_mx)
_mod("marketing_core", suggest_domain=lambda d: "gmail.com" if d == "gmial.com" else None)
_mod("csv_export", csv_response=lambda f, h, r: {"file": f, "headers": h, "rows": list(r)})
os.environ["JWT_SECRET"] = "test-secret"
import workshops_core as core  # noqa: E402
import workshops as ws_mod  # noqa: E402

W = copy.deepcopy(core.DEFAULT_WORKSHOP)
ADDR = {"line": "12 MG Road, Sector 14", "city": "Gurugram", "state": "Haryana", "pin": "122001"}
ws_mod.AttendeeIn.address = ADDR   # the existing booking tests: every attendee has a (valid) address
D = date.fromisoformat

import workshop_ebooks as we  # noqa: E402
import workshop_ebooks_core as ec  # noqa: E402

SA = {"email": "boss@oakbridge.in", "role": "superadmin"}
KEYS = {"free": "dpdp-lab-feb-2027-mind", "e1": "dpdp-lab-feb-2027-guide", "e2": "dpdp-lab-feb-2027-treatise"}


class EReader:
    """The contract: one code per order_ref; one per person per book; cancel; 409 once redeemed."""

    def __init__(self):
        self.codes, self.calls, self.down, self.answer, self.n, self.unknown = [], [], 0, None, 0, set()

    def http(self, method, path, body, params, timeout):
        self.calls.append((path, body or params))
        if self.down:
            self.down -= 1
            raise we.requests.ConnectionError("down")
        if self.answer:
            return self.answer
        if path == "/issue":
            if body["event_key"] not in KEYS.values():
                return 422, {"success": False, "message": f"Unknown event_key: {body['event_key']}"}
            c = next((c for c in self.codes if c["ref"] == body["order_ref"]), None) or next(
                (c for c in self.codes if c["email"] == body["email"].lower() and c["ev"] == body["event_key"] and c["status"] != "cancelled"), None)
            new = c is None
            if new:
                self.n += 1
                c = {"ref": body["order_ref"], "email": body["email"].lower(), "ev": body["event_key"], "code": f"DPDP-AAAA-{self.n:04d}", "status": "issued", "redeemed_at": None, "test": body["test"]}
                self.codes.append(c)
            return (201 if new else 200), {"success": True, "message": "Code issued", "data": {
                "created": new, "code": c["code"], "email": c["email"], "book_title": "Book " + c["ev"], "expires_at": "2027-03-31", "redeem_url": f"https://ebooks.oakbridge.in/redeem?code={c['code']}"}}
        if path == "/cancel":
            c = next((c for c in self.codes if c["ref"] == body["order_ref"]), None)
            if not c:
                return 404, {"success": False, "message": f"No code was issued for {body['order_ref']}"}
            if c["redeemed_at"] and not body["revoke_access"]:
                return 409, {"success": False, "message": "Already redeemed"}
            c["status"] = "cancelled"
            return 200, {"success": True, "message": "Code cancelled", "data": {}}
        if params["event_key"] in self.unknown:
            return 422, {"success": False, "message": f"Unknown event_key: {params['event_key']}"}
        return 200, {"success": True, "data": {"totals": {}, "codes": [{"order_ref": c["ref"], "code": c["code"], "status": c["status"], "redeemed_at": c["redeemed_at"]}
                                                                       for c in self.codes if c["ev"] == params["event_key"] and not c["test"]]}}

    def redeem(self, code):
        next(c for c in self.codes if c["code"] == code).update(status="redeemed", redeemed_at="2027-01-05T09:00:00Z")


ER = EReader()
we._http = ER.http
os.environ["EREADER_API_KEY"] = "test-key"
PAY = [0]


async def buy(people):
    """people: [(name, email, [ebooks])] -> the paid booking."""
    b = await ws_mod.book(ws_mod.BookIn(slug="dpdp", consent=True, attendees=[ws_mod.AttendeeIn(name=n, email=e, whatsapp=f"98765{PAY[0]:02d}{i:03d}", books=[x.replace("e", "b") for x in eb], ebooks=eb)
                                                                            for i, (n, e, eb) in enumerate(people)]))
    PAY[0] += 1
    await ws_mod.handle_webhook("payment.captured", {"order_id": b["rzp_order_id"], "id": f"pay_{PAY[0]}", "amount": b["amount"]})
    return await rec(b["booking_id"])


async def rec(bid):
    return await db.workshop_bookings.find_one({"id": bid}, {"_id": 0})


async def later(bid):
    """Let every wait pass, then run the sweep the worker runs."""
    b = await rec(bid)
    for i, a in enumerate(b["attendees"]):
        for k, x in (a.get("code_info") or {}).items():
            if x.get("next_at"):
                await db.workshop_bookings.update_one({"id": bid}, {"$set": {f"attendees.{i}.code_info.{k}.next_at": "2020-01-01"}})
    if b.get("ebooks_next"):
        await db.workshop_bookings.update_one({"id": bid}, {"$set": {"ebooks_next": "2020-01-01"}})
    if await we.due():
        await we._sweep({})
    return await rec(bid)


def mails(to, since=0):
    return [m for m in MAILS[since:] if m["to"] == to]


async def err(coro, code):
    try:
        await coro
        return False
    except HTTPException as e:
        return e.status_code == code


async def main():
    print("-- rules --")
    check(ec.order_ref("WS-1", 0, "free") == "WS-1-1-free" and ec.order_ref("WS-1", 3, "e1", 2) == "WS-1-4-e1-r2", "reference = booking-seat-book, moved on only by a correction")
    check([ec.verdict(x) for x in (200, 201, None, 429, 503, 401, 404, 409, 422)] == ["ok", "ok", "retry", "retry", "retry", "stop", "stop", "stop", "stop"], "retry / stop as the contract says")
    good = {"code": "DPDP-XCME-DAVN", "email": "A@x.in", "expires_at": "2027-03-31", "redeem_url": "https://ebooks.oakbridge.in/redeem?code=DPDP-XCME-DAVN"}
    check(ec.read_issue(good, "a@x.in")[0]["url"] == good["redeem_url"], "a good answer is read; case of the address doesn't matter")
    check(ec.read_issue({**good, "email": "b@x.in"}, "a@x.in")[1] and ec.read_issue({**good, "code": "<b>"}, "a@x.in")[1] and ec.read_issue(None, "a@x.in")[1], "someone else's code, junk, or nothing: refused")
    check(ec.read_issue({**good, "redeem_url": "https://evil.example/redeem?code=1"}, "a@x.in")[0]["url"].startswith("https://ebooks.oakbridge.in/redeem?code="), "a link to another site never reaches a customer")

    w = {**copy.deepcopy(core.DEFAULT_WORKSHOP), "id": "w1", "slug": "dpdp", "published": True, "seats_used": 0, "date": "2099-02-05", "capacity": 60,
         "tiers": [{"key": "std", "name": "Standard", "price": 4500, "price2": 4200, "price3": 4000, "start": None, "end": "2099-02-05"}]}
    await db.workshops.insert_one(w)

    print("-- before it is connected --")
    b0 = await buy([("First Buyer", "first@x.in", [])])
    check(b0["status"] == "paid" and not ER.calls, "no event keys: nothing is called, booking as before")
    check(await err(we.set_keys("w1", we.KeysIn(keys={"free": "a b"}), user=SA), 400) and await err(we.set_keys("w1", we.KeysIn(keys={"free": "same-key", "e1": "same-key"}), user=SA), 400), "a malformed or repeated event key is refused")
    await we.set_keys("w1", we.KeysIn(keys={**KEYS, "zz": "x-1"}), user=SA)
    check((await db.workshops.find_one({"id": "w1"}))["ereader_keys"] == KEYS, "keys saved; unknown eBooks dropped")
    check(not ER.calls and len(mails("first@x.in")) == 1, "saving the keys emails nobody")

    print("-- a group booking --")
    b = await buy([("Asha Rao", "Asha@x.in", ["e1", "e2"]), ("Vik Sen", "vik@x.in", [])])
    codes = [c for a in b["attendees"] for c in a["codes"].values()]
    check(sorted(b["attendees"][0]["codes"]) == ["e1", "e2", "free"] and sorted(b["attendees"][1]["codes"]) == ["free"] and len(set(codes)) == 4, "each attendee, each eBook: its own code")
    refs = [x[1]["order_ref"] for x in ER.calls]
    check(sorted(refs) == sorted(f"{b['number']}-{s}" for s in ("1-free", "1-e1", "1-e2", "2-free")), "references: booking-seat-book")
    m = mails(b["attendees"][0]["email"])
    check(len(m) == 1 and all(c in m[0]["html"] for c in b["attendees"][0]["codes"].values()) and "redeem?code=" in m[0]["html"] and "31 March 2027" in m[0]["html"] and "this same email address" in m[0]["html"],
          "one email: codes, links, redeem-by date, 'same email address'")
    check(b["ebooks_next"] is None and not await we.due(), "nothing left to do")
    n = len(ER.calls)
    await we.process(b["id"], force=True)
    check(len(ER.calls) == n and len(mails("vik@x.in")) == 1, "pressing again: no call, no second email")
    v = await ws_mod.booking_view(b["id"], t=ws_mod.booking_token(b["id"]))
    check(v["attendees"][0]["links"]["e1"].startswith("https://ebooks.oakbridge.in/redeem?code="), "the confirmation page has the links")

    print("-- the eReader is down --")
    ER.down, m0 = 99, len(MAILS)
    b2 = await buy([("Dee Roy", "dee@x.in", ["e1"])])
    a = b2["attendees"][0]
    check(b2["status"] == "paid" and b2["invoice_no"] and not a.get("codes") and "code to follow" in mails("dee@x.in", m0)[0]["html"], "still booked, invoiced and confirmed: 'code to follow'")
    check(a["code_info"]["free"]["status"] == "pending" and b2["ebooks_next"], "set to try again")
    check(not any("not issued" in m["subject"] for m in MAILS[m0:]), "no alarm on the first miss")
    for _ in range(4):
        b2 = await later(b2["id"])
    al = [m for m in MAILS[m0:] if "not issued" in m["subject"]]
    check(len(al) == 1 and al[0]["to"] == "team@oakbridge.in" and "Still trying" in al[0]["html"], "team told once, after a few tries")
    ER.down = 0
    b2 = await later(b2["id"])
    d = mails("dee@x.in", m0)
    check(all(b2["attendees"][0]["codes"].values()) and len(d) == 2 and d[1]["subject"].startswith("Your eBook codes") and b2["attendees"][0]["codes"]["e1"] in d[1]["html"], "back up: codes arrive and are emailed by themselves")
    b2 = await later(b2["id"])
    check(len(mails("dee@x.in", m0)) == 2 and b2["ebooks_next"] is None, "and only once")
    ER.answer = (201, {"data": {"code": "DPDP-ZZZZ-0001", "email": "wrong@x.in"}})
    bx = await buy([("Odd One", "odd@x.in", [])])
    check(not bx["attendees"][0].get("codes") and bx["attendees"][0]["code_info"]["free"]["status"] == "failed", "a code made for another address is never handed over")
    ER.answer = None
    await we.issue_now("w1", we.IssueIn(booking_id=bx["id"]), user=SA)
    check((await rec(bx["id"]))["attendees"][0]["codes"]["free"], "'Issue now' fixes it")

    print("-- a wrong key --")
    ER.answer, m0 = (401, {"message": "API key is not valid"}), len(MAILS)
    b3 = await buy([("Kay Lal", "kay@x.in", [])])
    b4 = await buy([("Lee Das", "lee@x.in", [])])
    check(b3["attendees"][0]["code_info"]["free"]["status"] == "failed" and len([m for m in MAILS[m0:] if "not issued" in m["subject"]]) == 1, "stops at once; one alarm, not one per booking")
    ov = await we.overview("w1")
    bad = [r for r in ov["rows"] if r["state"] not in ("issued", "redeemed")]
    check({r["email"] for r in bad} == {"first@x.in", "kay@x.in", "lee@x.in"} and any("not valid" in r["error"] for r in bad), "all three on the list, with why")
    check(ov["totals"]["owed"] - ov["totals"]["issued"] == 3 == (await we.attention("w1", await db.workshops.find_one({"id": "w1"}))), "owed − issued = the number on the tab")
    check(len((await we.attempts("w1", b3["id"], 0, "free"))["rows"]) == 1 and "test-key" not in str(db.workshop_code_log.docs), "every attempt logged; never the key")
    ER.answer = None
    sys.modules["marketing"].dispatch = lambda *a, **k: None
    r = await we.issue_now("w1", we.IssueIn(), user=SA)
    await we._sweep({})
    ov = await we.overview("w1")
    check(r["bookings"] == 3 and ov["totals"]["owed"] == ov["totals"]["issued"], "'Issue all missing' clears it, the first buyer included")
    f = mails("first@x.in")
    check(len(f) == 2 and "Your eBook code:" in f[1]["subject"], "the first buyer gets just the code email, not a second invoice")

    print("-- a corrected email address --")
    old = dict(b["attendees"][1]["codes"])
    m0 = len(MAILS)
    r = await ws_mod.adm_edit_attendee("w1", b["id"], ws_mod.AttendeeEdit(attendee=1, name="Vik Sen", email="vik.sen@x.in", whatsapp="9876500099"), user=SA)
    b = await rec(b["id"])
    new = b["attendees"][1]
    check(r["new_codes"] and new["codes"]["free"] != old["free"] and new["code_info"]["free"]["ref"].endswith("-2-free-r2"), "a new code under a new reference")
    check(next(c for c in ER.codes if c["code"] == old["free"])["status"] == "cancelled" and len(mails("vik.sen@x.in", m0)) == 1 and not mails("vik@x.in", m0), "the old one is switched off; only the new address is emailed")
    ER.redeem(new["codes"]["free"])
    m0 = len(MAILS)
    await ws_mod.adm_edit_attendee("w1", b["id"], ws_mod.AttendeeEdit(attendee=1, name="Vik Sen", email="v3@x.in", whatsapp="9876500099"), user=SA)
    a = (await rec(b["id"]))["attendees"][1]
    check(a["codes"]["free"] == new["codes"]["free"] and "previous email" in a["code_info"]["free"]["note"] and not mails("v3@x.in", m0), "already redeemed: they keep the book, no second code")
    n = len(ER.calls)
    await ws_mod.adm_edit_attendee("w1", b["id"], ws_mod.AttendeeEdit(attendee=0, name="Asha R Rao", email=b["attendees"][0]["email"], whatsapp="9876500098"), user=SA)
    check(len(ER.calls) == n, "a corrected name alone touches no code")

    print("-- who has redeemed --")
    ER.redeem(b2["attendees"][0]["codes"]["e1"])
    await we.sync("w1")
    ov = await we.overview("w1")
    check(ov["totals"]["redeemed"] == 2 and next(r for r in ov["rows"] if r["email"] == "dee@x.in" and r["key"] == "e1")["state"] == "redeemed", "redemptions shown per person")
    ER.unknown = {KEYS["e2"]}
    ER.redeem((await rec(b4["id"]))["attendees"][0]["codes"]["free"])
    r = await we.sync("w1")
    check(len(r["problems"]) == 1 and "Unknown event_key" in r["problems"][0] and (await we.overview("w1"))["totals"]["redeemed"] == 3, "one book the eReader doesn't know: the others are still checked, and it is named")
    ER.unknown = set(KEYS.values())
    check(await err(we.sync("w1"), 502), "none of them known: an error")
    ER.unknown = set()
    next(c for c in ER.codes if c["email"] == "lee@x.in").update(status="issued", redeemed_at=None)
    kay = (await rec(b3["id"]))["attendees"][0]["codes"]["free"]
    next(c for c in ER.codes if c["code"] == kay)["status"] = "cancelled"
    await we.sync("w1")
    check(next(r for r in (await we.overview("w1"))["rows"] if r["email"] == "kay@x.in")["state"] == "failed", "a code switched off on the eReader comes back onto the list")
    await we.issue_now("w1", we.IssueIn(booking_id=b3["id"]), user=SA)
    k = (await rec(b3["id"]))["attendees"][0]
    check(k["codes"]["free"] and k["code_info"]["free"]["ref"].endswith("-r2"), "'Issue now' makes a fresh one")

    print("-- cancelled bookings --")
    again = await buy([("Lee Das", "lee@x.in", [])])
    lee = (await rec(b4["id"]))["attendees"][0]["codes"]["free"]
    check(again["attendees"][0]["codes"]["free"] == lee, "the same person twice: the same code")
    await ws_mod.adm_cancel("w1", b4["id"], ws_mod.CancelIn(reason="dup"), user=SA)
    check(next(c for c in ER.codes if c["code"] == lee)["status"] == "issued", "cancelling one of the two keeps the code the other relies on")
    ER.down = 1
    await ws_mod.adm_cancel("w1", bx["id"], ws_mod.CancelIn(reason="x"), user=SA)
    code = (await rec(bx["id"]))["attendees"][0]["codes"]["free"]
    live = next(c for c in ER.codes if c["code"] == code)
    was = live["status"]
    await later(bx["id"])
    check(was == "issued" and live["status"] == "cancelled" and (await rec(bx["id"]))["ebooks_next"] is None, "eReader down at that moment: the code is switched off later")
    ER.answer = (404, {"message": "Cannot POST /cancel"})
    http = await we._cancel(again, 0, "free", "REF", "", "x", 5)
    check(http[0] == "stop", "a missing /cancel address isn't mistaken for 'nothing to cancel'")
    ER.answer = None

    print("-- guests, tests, access --")
    r = await we.guest("w1", we.GuestIn(key="free", name="Guest Speaker", email="Guest@x.in"), user=SA)
    r2 = await we.guest("w1", we.GuestIn(key="free", name="Guest Speaker", email="guest@x.in"), user=SA)
    check(r["code"] == r2["code"] and r["emailed"] and len(db.workshop_guest_codes.docs) == 1, "a guest code; asking twice gives the same one")
    t = await we.guest("w1", we.GuestIn(key="e1", email="me@oakbridge.in", test=True), user=SA)
    check(next(c for c in ER.codes if c["code"] == t["code"])["test"] and "guide" in t["book_title"], "a test code is marked as a test and says which book it opens")
    check(await err(we.guest("w1", we.GuestIn(key="free", name="", email="g@x.in"), user=SA), 400) and await err(we.guest("w1", we.GuestIn(key="nope", name="G", email="g@x.in"), user=SA), 400), "no name or unknown eBook: refused")
    os.environ["EREADER_API_KEY"] = ""
    b5 = await buy([("No Key", "nokey@x.in", [])])
    check(b5["status"] == "paid" and "EREADER_API_KEY" in b5["attendees"][0]["code_info"]["free"]["error"], "no key on the server: booked anyway, and it says so")
    os.environ["EREADER_API_KEY"] = "test-key"
    check((await ws_mod.current())["workshop"] and "ereader" not in str(await ws_mod.current()), "event keys aren't on the public page")
    root = os.path.dirname(HERE)
    s = open(os.path.join(root, "workshop_ebooks.py"), encoding="utf-8").read()
    check(all(f"async def {f}(" in s and "require_superadmin" in s.split(f"async def {f}(")[1].split("):")[0] for f in ("set_keys", "guest")), "event keys and giveaways are super-admin only")
    check("workshop_ebooks_router" in open(os.path.join(root, "server.py"), encoding="utf-8").read() and "import workshop_ebooks" in open(os.path.join(root, "worker.py"), encoding="utf-8").read()
          and 'dispatch("ws_ebooks"' in open(os.path.join(root, "marketing.py"), encoding="utf-8").read(), "routes mounted; the worker retries")


asyncio.run(main())
print(f"\n{failed} FAILED" if failed else "\nALL PASSED")
sys.exit(1 if failed else 0)
