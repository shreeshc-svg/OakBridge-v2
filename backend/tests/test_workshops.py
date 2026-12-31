"""Academy workshop bookings (workshops_core + workshops.py), Dec 2026.
Fake DB; Razorpay, email and audit are stubs.
Run: python backend/tests/test_workshops.py"""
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

print("-- tiers --")
T = W["tiers"]
check(core.current_tier(T, D("2026-12-16"))["key"] == "hot" and core.current_tier(T, D("2026-12-25"))["key"] == "hot", "Hot Seat until 25 Dec (inclusive)")
check(core.current_tier(T, D("2026-12-26"))["key"] == "early" and core.current_tier(T, D("2027-01-10"))["key"] == "early", "Early Bird 26 Dec – 10 Jan")
check(core.current_tier(T, D("2027-01-11"))["key"] == "buzzer" and core.current_tier(T, D("2027-01-22"))["key"] == "buzzer", "Buzzer Beater 11 – 22 Jan")
check(core.current_tier(T, D("2027-01-23"))["key"] == "standard" and core.current_tier(T, D("2027-02-05"))["key"] == "standard", "Standard 23 Jan – 5 Feb")
check(core.current_tier(T, D("2027-02-06")) is None, "nothing on sale after the event")
lad = core.public_ladder(T, D("2026-12-16"))
check([x["state"] for x in lad] == ["on", "next", "later", "later"], "ladder: on / next / later")
check(all("start" not in x and "end" not in x for x in lad), "ladder carries NO dates")
check([x["state"] for x in core.public_ladder(T, D("2027-01-15"))] == ["past", "past", "on", "next"], "ladder: past tiers marked")

print("-- page layout --")
L = core.normalize_layout([{"key": "faq", "on": True}, {"key": "addons", "on": False}, {"key": "faq"}, {"key": "evil"}, {"key": "register", "on": False}])
check([x["key"] for x in L] == ["faq", "addons", "register", "seats", "benefits", "agenda"], "saved order kept; repeats + unknown dropped; missing sections appended")
check(next(x for x in L if x["key"] == "addons")["on"] is False and next(x for x in L if x["key"] == "register")["on"] is True, "sections can be hidden, except Register")
check([x["key"] for x in core.normalize_layout(None)] == list(core.PAGE_SECTIONS), "an old draft with no layout gets the default order")

print("-- price card --")
pc = core.clean_price_card({"badge": "  {tier}   LIVE ", "perks": ["A", " ", "B"] + ["x"] * 10, "show_strike": False})
check(pc["badge"] == "{tier} LIVE" and pc["perks"][:2] == ["A", "B"] and len(pc["perks"]) == 8 and pc["show_strike"] is False, "card text trimmed, blank perks dropped, max 8")
check(pc["button"] == core.PRICE_CARD_DEFAULT["button"] and core.clean_price_card(None)["soon_title"].endswith("goes up soon."), "missing fields fall back to the default (old drafts)")
check(core.clean_price_card({"save_text": ""})["save_text"] == "", "a line can be blanked to remove it")

print("-- seats --")
check(core.few_left_label({"capacity": 60, "seats_used": 49, "few_left": 10}) is None, "11 left -> no count shown")
check(core.few_left_label({"capacity": 60, "seats_used": 50, "few_left": 10}) == 10, "10 left -> 'Only 10 seats left'")
check(core.few_left_label({"capacity": 60, "seats_used": 60, "few_left": 10}) is None and core.seats_left({"capacity": 60, "seats_used": 61}) == 0, "sold out -> no count, never negative")
check(core.sales_state({**W, "published": False}, D("2026-12-16"), 60) == "not_published", "hidden until published")
check(core.sales_state({**W, "published": True}, D("2026-12-16"), 0) == "sold_out" and core.sales_state({**W, "published": True}, D("2027-02-06"), 5) == "closed", "sold out / closed")

print("-- pricing --")
A = {"name": "Asha Rao", "email": "asha@x.in", "whatsapp": "98765 43210", "address": ADDR}
q, why = core.quote(W, D("2026-12-16"), [{**A, "books": ["b1", "b2"], "ebooks": ["e1", "e2"]}])
lines = {ln["kind"]: ln for ln in q["attendees"][0]["lines"]}
check(why is None and q["total"] == 3500 + 1400 + 600, "Hot Seat + both books (1400) + both eBooks (600) = 5500")
check(lines["seat"]["taxable"] == 2966.10 and lines["seat"]["gst"] == 533.90, "seat price includes 18% GST (2966.10 + 533.90)")
check(lines["books"]["gst"] == 0 and lines["books"]["saving"] == 150, "print books: no GST; bundle saves 150")
check(lines["ebooks"]["taxable"] == 508.47 and lines["ebooks"]["gst"] == 91.53 and lines["ebooks"]["saving"] == 200, "eBooks include 18% GST; bundle saves 200")
check(lines["free"]["amount"] == 0 and "Who Controls Your Mind" in lines["free"]["label"], "free eBook for every attendee")
q, _ = core.quote(W, D("2026-12-16"), [{**A, "books": ["b1"], "ebooks": ["e1", "e2"]}])
check(q["attendees"][0]["ebooks"] == ["e1"] and q["total"] == 3500 + 550 + 300, "an eBook needs its print book (e2 dropped without b2)")
q, _ = core.quote(W, D("2026-12-16"), [{**A, "books": ["b2"], "ebooks": ["e2", "zz"]}])
check(q["total"] == 3500 + 1000 + 500, "single book / eBook at their own prices; unknown keys ignored")
q, _ = core.quote(W, D("2027-01-30"), [A])
check(q["total"] == 7500 and q["tier"]["key"] == "standard", "price follows today's tier (never the client)")
check(q["attendees"][0]["whatsapp"] == "+919876543210", "WhatsApp normalised to +91")
_, why = core.quote(W, D("2026-12-16"), [{**A, "email": f"a{i}@x.in"} for i in range(11)])
check(why and "Up to 10" in why, "max 10 attendees per booking")

print("-- state + PIN (mandatory) + GST split --")
q_, why = core.quote(W, D("2026-12-16"), [{**A, "address": {"state": "Haryana", "pin": "122018"}}])
check(not why and q_["tax_split"] == "cgst_sgst" and q_["attendees"][0]["address"]["pin"] == "122018", "state and PIN alone are enough; the state still sets the GST split")
print("-- sample content never reaches a customer --")
check(core.real_agenda(core.DEFAULT_WORKSHOP["agenda"]) == [] and len(core.real_agenda([{"time": "4 PM", "title": "Welcome", "speaker": ""}])) == 1, "the template's agenda isn't shown; a real one is")
PPL = [{"name": "Speaker name", "status": "confirmed"}, {"id": "s1", "name": " A Rao ", "role": "Advocate", "org": "Rao LLP", "status": "confirmed", "contact": "98100", "note": "fee agreed", "signs": True},
       {"id": "s2", "name": "B Sen", "status": "tentative"}, {"name": "C Old"}, {"name": ""}, "x"]
rt = core.real_trainers(PPL)
check([p["name"] for p in rt] == ["A Rao"] and rt[0]["org"] == "Rao LLP", "customers see confirmed speakers only; no status = not confirmed")
check("contact" not in rt[0] and "note" not in rt[0] and "98100" not in str(rt), "the team's phone and notes never leave Admin")
check([(p["name"], p.get("tentative")) for p in core.real_trainers(PPL, drafts=True)] == [("A Rao", None), ("B Sen", True), ("C Old", True)], "a staff preview shows the others, marked")
cl, why = core.clean_speakers([{"name": "A", "id": "x"}, {"name": "B", "id": "x", "status": "published"}, 5])
check(not why and len({c["id"] for c in cl}) == 2 and all(c["status"] == "tentative" for c in cl), "each row gets its own id; an unknown status is not confirmed")
check(core.clean_speakers([{"name": " "}])[1] and core.clean_speakers([{"name": "A", "link": "javascript:x"}])[1] and core.clean_speakers([{"name": "A", "photo": "data:x"}])[1], "no name, or an unsafe link or photo: refused")
ag, why = core.clean_agenda([{"title": "Welcome", "start": "16:00", "end": "16:30", "speaker_id": "s1"}, {"title": "Panel", "speaker_id": "gone", "speaker": "All speakers"}, {"title": "Close", "start": "25:99", "time": "After dinner", "speaker_id": "s2"}], PPL[1:3])
check(not why and ag[1]["speaker_id"] == "" and ag[2]["start"] == "", "a deleted speaker or an impossible time is dropped")
check(core.clean_agenda([{"title": "X", "start": "17:00", "end": "16:00"}])[1] and core.clean_agenda([{"title": ""}])[1], "ends before it starts, or no title: refused")
wa_ = {"trainers": PPL[1:3], "agenda": ag}
check(core.public_agenda(wa_) == [] and len(core.public_agenda(wa_, drafts=True)) == 3, "a draft agenda is for staff only")
pa = core.public_agenda({**wa_, "agenda_live": True})
check([(r["time"], r["speaker"]) for r in pa] == [("4:00 PM – 4:30 PM", "A Rao"), ("", "All speakers"), ("After dinner", "")], f"shown: times in words; an unconfirmed speaker's name stays hidden ({pa})")
for bad, label in (({}, "missing"), ({**ADDR, "state": ""}, "no state"), ({**ADDR, "state": "Gotham"}, "unknown state"),
                   ({**ADDR, "pin": "12345"}, "5-digit PIN"), ({**ADDR, "pin": "022001"}, "PIN starting 0")):
    _, why = core.quote(W, D("2026-12-16"), [{**A, "address": bad}])
    check(bool(why), f"address refused: {label}")
q, _ = core.quote(W, D("2026-12-16"), [{**A, "address": {**ADDR, "pin": " 122 001 "}}])
check(q["attendees"][0]["address"]["pin"] == "122001", "PIN spaces removed")
q, why = core.quote(W, D("2026-12-16"), [{**A, "address": {"line": "1 Baker Street", "city": "London", "state": "Outside India", "pin": "nw16xe"}}])
check(why is None and q["attendees"][0]["address"]["pin"] == "NW16XE" and q["tax_split"] == "igst", "outside India: postal code, IGST")
check(q["tax_split"] == "igst" and core.quote(W, D("2026-12-16"), [A])[0]["tax_split"] == "cgst_sgst", "auto: Haryana buyer -> CGST+SGST, elsewhere IGST")
check(core.quote({**W, "tax_split": "igst"}, D("2026-12-16"), [A])[0]["tax_split"] == "igst", "admin can force IGST")
check(core.quote(W, D("2026-12-16"), [A, {**A, "email": "z@x.in", "address": {**ADDR, "state": "Delhi"}}])[0]["billing"]["state"] == "Haryana", "place of supply = attendee 1's state")
check(len(core.INDIAN_STATES) == 36, "28 states + 8 union territories")

print("-- group seat prices (every seat in the booking) --")
grp = lambda d, n: core.quote(W, D(d), [{**A, "email": f"g{i}@x.in"} for i in range(n)])[0]
for d, one, two, three in (("2026-12-16", 3500, 3200, 3000), ("2026-12-30", 4500, 4200, 4000), ("2027-01-15", 5500, 5200, 5000), ("2027-01-30", 7500, 7250, 7000)):
    name = core.current_tier(W["tiers"], D(d))["name"]
    check(grp(d, 1)["total"] == one and grp(d, 2)["total"] == 2 * two and grp(d, 3)["total"] == 3 * three and grp(d, 10)["total"] == 10 * three,
          f"{name}: 1 = {one} · 2 = {two} each · 3–10 = {three} each")
g = grp("2026-12-16", 3)
seat = g["attendees"][0]["lines"][0]
check(seat["amount"] == 3000 and seat["saving"] == 500 and "group of 3" in seat["label"] and g["tier"]["seat_price"] == 3000, "seat line says group price and the saving")
check(core.seat_price({"price": 3500, "price2": 0, "price3": 0}, 5) == 3500 and core.seat_price({"price": 3500, "price2": 3200}, 4) == 3200, "no group price set -> plain / 2-attendee price")
check(all("price2" in t and "start" not in t for t in core.public_ladder(W["tiers"], D("2026-12-16"))), "ladder shows group prices, still no dates")
_, why = core.quote(W, D("2026-12-16"), [A, {**A, "name": "Other"}])
check(why and "twice" in why, "each attendee needs their own email")
_, why = core.quote(W, D("2026-12-16"), [{**A, "whatsapp": "12345"}])
check(why and "WhatsApp" in why, "WhatsApp number required and checked")
_, why = core.quote(W, D("2026-12-16"), [A], {"gstin": "BAD"})
check(why and "GSTIN" in why, "GSTIN checked when given")
q, _ = core.quote(W, D("2026-12-16"), [A], {"gstin": "07abcde1234f1z5", "name": "Acme Pvt Ltd"})
check(q["billing"]["gstin"] == "07ABCDE1234F1Z5" and q["billing"]["name"] == "Acme Pvt Ltd", "GSTIN + billing name kept")
check(core.whatsapp("+44 7911 123456") == "+447911123456" and core.whatsapp("09876543210") == "+919876543210" and core.whatsapp("5876543210") is None, "WhatsApp: international ok, Indian must start 6–9")
check(core.parse_codes("AB12-X\nAB12-X\n bad code \nCD34;EF56") == ["AB12-X", "CD34", "EF56"], "codes: one per line, deduped, junk dropped")


async def main():
    SA = {"email": "boss@oakbridge.in", "role": "superadmin"}
    print("-- admin create (hidden) --")
    w = await ws_mod.adm_create(ws_mod.CreateIn(), user=SA)
    wid = w["id"]
    check(w["published"] is False and w["capacity"] == 60 and w["seats_used"] == 0, "created from template, hidden, 60 seats")
    check((await ws_mod.current())["workshop"] is None, "/academy shows nothing until published")
    try:
        await ws_mod.book(ws_mod.BookIn(slug=w["slug"], attendees=[ws_mod.AttendeeIn(**A)], consent=True))
        check(False, "booking refused while hidden")
    except HTTPException as e:
        check(e.status_code == 400 and "open" in str(e.detail), "booking refused while hidden")
    check(w["agenda"] == [] and w["trainers"] == [], "a new workshop starts with no sample speakers or sessions")
    try:
        ws_mod.clean_update({"agenda_live": True}, w)
        check(False, "an empty agenda can't be shown")
    except HTTPException:
        check(True, "an empty agenda can't be shown")
    up = ws_mod.clean_update({"agenda": []}, {**w, "agenda_live": True})
    check(up == {"agenda": [], "agenda_live": False}, "deleting the last session also hides the agenda")
    pv = (await ws_mod.adm_preview(wid))["workshop"]
    check(pv["preview"] and pv["state"] in ("open", "closed") and "code" not in pv["free_ebook"], "admin preview works; free code never public")
    check(all("start" not in t and "end" not in t for t in pv["ladder"]), "public view has no tier dates")
    check([x["key"] for x in pv["layout"]] == list(core.PAGE_SECTIONS), "public view carries the page order")
    check(pv["price_card"]["button"] == "Book my seat at {price}", "public view carries the price card text")
    check(pv["seats_text"] == "Limited to {seats}" and ws_mod.clean_update({"seats_text": "  Only 50 seats  "}, w)["seats_text"] == "Only 50 seats", "Seats line editable (default 'Limited to {seats}')")
    check(pv["agenda_soon"]["title"] == "Agenda coming soon", "public view carries the 'Agenda coming soon' text (old drafts get the default)")
    check(ws_mod.clean_update({"agenda_soon": {"title": "  Soon ", "text": "x" * 900}}, w)["agenda_soon"] == {"title": "Soon", "text": "x" * 400}, "agenda-soon text trimmed and capped")
    lay = ws_mod.clean_update({"layout": [{"key": "register", "on": False}, {"key": "seats", "on": False}]}, w)["layout"]
    check(lay[0] == {"key": "register", "on": True} and lay[1] == {"key": "seats", "on": False} and len(lay) == 6, "admin save: layout cleaned")
    try:
        await ws_mod.quote(ws_mod.BookIn(slug=w["slug"], attendees=[ws_mod.AttendeeIn(**A)]))
        check(False, "public price breakup refused while hidden")
    except HTTPException as e:
        check(e.status_code == 404, "public price breakup refused while hidden")
    q = await ws_mod.adm_quote(wid, ws_mod.BookIn(slug=w["slug"], attendees=[ws_mod.AttendeeIn(**A)]))
    check(q["seats"] == 1 and q["total"] > 0, "admin preview can price a booking")

    print("-- admin edit validation --")
    for bad, label in (({"date": "5 Feb"}, "bad date"), ({"capacity": 0}, "capacity 0"), ({"tax_split": "vat"}, "tax split"),
                       ({"tiers": [{"key": "a", "name": "A", "price": 1, "start": "2027-01-10", "end": "2027-01-01"}]}, "tier end before start"),
                       ({"tiers": [{"key": "a", "name": "A", "price": 3500, "price2": 3600}]}, "group price above the single seat"),
                       ({"tiers": [{"key": "a", "name": "A", "price": 3500, "price2": 3200, "price3": 3300}]}, "3+ price above the 2-attendee price"),
                       ({"addons": {"books": [{"key": "b1", "price": 1}], "ebooks": [{"key": "e1", "for": "b9", "price": 1}]}}, "eBook for a missing book")):
        try:
            ws_mod.clean_update(bad, w)
            check(False, f"rejects {label}")
        except HTTPException as e:
            check(e.status_code == 400, f"rejects {label}")
    ad = ws_mod.clean_update({"addons": {"books": [{"key": "b1", "price": 550, "list_price": "895"}], "ebooks": [{"key": "e1", "for": "b1", "price": 300, "list_price": -5}]}}, w)["addons"]
    check(ad["books"][0]["list_price"] == 895 and ad["ebooks"][0]["list_price"] == 0, "original (struck) prices saved; negative -> none")
    check(pv["addons"]["books"][0]["list_price"] == 895 and pv["addons"]["ebooks"][1]["list_price"] == 1200 and pv["addons"]["ebooks"][0]["list_price"] == 0,
          "public view: MRP 895 / 1595, Treatise eBook 1200, Practical Guide eBook none yet")
    q1 = core.quote(core.DEFAULT_WORKSHOP, D("2026-12-16"), [{**A, "books": ["b1", "b2"], "ebooks": ["e1", "e2"]}])[0]
    check(q1["total"] == 5500, "original prices are display only — never charged")
    out = ws_mod.clean_update({"slug": "DPDP Workshop 2027!", "faqs": [{"q": "Q", "a": "A", "evil": "x"}], "free_ebook": {"title": "T", "code": "FREE-1"}}, w)
    check(out["slug"] == "dpdp-workshop-2027" and out["faqs"] == [{"q": "Q", "a": "A"}] and out["free_ebook"]["code"] == "FREE-1", "slug cleaned, unknown fields dropped")
    try:
        ws_mod.clean_update({"capacity": 3}, {**w, "seats_used": 5})
        check(False, "capacity can't drop below seats taken")
    except HTTPException:
        check(True, "capacity can't drop below seats taken")
    await ws_mod.adm_update(wid, ws_mod.WorkshopIn(free_ebook={"title": "Who Controls Your Mind?", "code": "FREE-WCYM"}, capacity=3), user=SA)

    print("-- publish --")
    r = await ws_mod.adm_publish(wid, ws_mod.PublishIn(on=True), user=SA)
    w = await db.workshops.find_one({"id": wid}, {"_id": 0})
    check(r["published"] and (await ws_mod.current())["workshop"]["id"] == wid, "published -> on /academy")
    w2 = await ws_mod.adm_create(ws_mod.CreateIn(), user=SA)
    try:
        await ws_mod.adm_publish(w2["id"], ws_mod.PublishIn(on=True), user=SA)
        check(False, "only one live workshop at a time")
    except HTTPException:
        check(True, "only one live workshop at a time")
    await ws_mod.adm_delete(w2["id"], user=SA)

    print("-- codes --")
    r = await ws_mod.adm_codes_add(wid, ws_mod.CodesIn(ebook_key="e1", text="E1-AAA\nE1-BBB\nE1-AAA"), user=SA)
    r2 = await ws_mod.adm_codes_add(wid, ws_mod.CodesIn(ebook_key="e1", text="E1-BBB\nE1-CCC"), user=SA)
    check(r == {"added": 2, "duplicates": 0} and r2 == {"added": 1, "duplicates": 1}, "paste codes: repeats in a paste and already-uploaded codes skipped")
    await ws_mod.adm_codes_add(wid, ws_mod.CodesIn(ebook_key="e2", text="E2-AAA"), user=SA)
    try:
        await ws_mod.adm_codes_add(wid, ws_mod.CodesIn(ebook_key="zz", text="X1"), user=SA)
        check(False, "unknown eBook refused")
    except HTTPException:
        check(True, "unknown eBook refused")

    print("-- book: seats held atomically --")
    full = ws_mod.AttendeeIn(**{**A, "books": ["b1", "b2"], "ebooks": ["e1", "e2"]})
    two = ws_mod.AttendeeIn(name="Vik Dhyani", email="vik@x.in", whatsapp="+91 99999 88888", books=["b1"], ebooks=["e1"])
    try:
        await ws_mod.book(ws_mod.BookIn(slug=w["slug"], attendees=[full], consent=False))
        check(False, "T&C consent required")
    except HTTPException as e:
        check("Terms" in str(e.detail), "T&C consent required")
    b1 = await ws_mod.book(ws_mod.BookIn(slug=w["slug"], attendees=[full, two], billing=ws_mod.BillingIn(name="Acme"), consent=True, whatsapp_opt_in=True))
    cur = await db.workshops.find_one({"id": wid}, {"_id": 0})
    tier_price = core.current_tier(cur["tiers"], core.today_ist())["price"]
    tier_now = core.current_tier(cur["tiers"], core.today_ist())
    check(cur["seats_used"] == 2 and b1["amount"] == int((core.seat_price(tier_now, 2) * 2 + 1400 + 600 + 550 + 300) * 100) and core.seat_price(tier_now, 2) < tier_price,
          "2 seats held at the 2-attendee price; Razorpay amount = server total")
    check(ORDERS[-1]["notes"]["kind"] == "workshop" and ORDERS[-1]["notes"]["workshop_booking_id"] == b1["booking_id"], "Razorpay order tagged as a workshop booking")
    try:
        await ws_mod.book(ws_mod.BookIn(slug=w["slug"], attendees=[ws_mod.AttendeeIn(name="X Y", email="x@x.in", whatsapp="9876500000"),
                                                                    ws_mod.AttendeeIn(name="Z Y", email="z@x.in", whatsapp="9876500001")], consent=True))
        check(False, "can't take more seats than are left")
    except HTTPException as e:
        check(e.status_code == 409 and "Only 1 seat left" in str(e.detail), "can't take more seats than are left (409, says how many)")
    b2 = await ws_mod.book(ws_mod.BookIn(slug=w["slug"], attendees=[ws_mod.AttendeeIn(name="Late Comer", email="late@x.in", whatsapp="9876500002", books=["b2"], ebooks=["e2"])], consent=True))
    check((await db.workshops.find_one({"id": wid}, {"_id": 0}))["seats_used"] == 3 and (await ws_mod.current())["workshop"]["state"] == "sold_out", "last seat held -> sold out")

    print("-- pay: signature + settle once --")
    try:
        await ws_mod.verify(ws_mod.VerifyIn(booking_id=b1["booking_id"], razorpay_order_id=b1["rzp_order_id"], razorpay_payment_id="pay_1", razorpay_signature="forged"))
        check(False, "forged signature refused")
    except HTTPException as e:
        check(e.status_code == 400, "forged signature refused")
    RZP["payments"]["pay_1"] = {"status": "captured", "amount": b1["amount"]}
    r = await ws_mod.verify(ws_mod.VerifyIn(booking_id=b1["booking_id"], razorpay_order_id=b1["rzp_order_id"], razorpay_payment_id="pay_1", razorpay_signature="good"))
    bk = await db.workshop_bookings.find_one({"id": b1["booking_id"]}, {"_id": 0})
    check(r["ok"] and bk["status"] == "paid" and bk["invoice_no"].startswith("WS/2026-27/0001"), "paid; invoice number WS/2026-27/0001")
    check(bk["attendees"][0]["codes"] == {"free": "FREE-WCYM", "e1": "E1-AAA", "e2": "E2-AAA"} and bk["attendees"][1]["codes"] == {"free": "FREE-WCYM", "e1": "E1-BBB"},
          "each attendee gets their own codes + the free one")
    att_mails = [m for m in MAILS if m["to"] in ("asha@x.in", "vik@x.in")]
    check(len(att_mails) == 2 and "E1-AAA" in att_mails[0]["html"] and att_mails[0]["att"] and not att_mails[1]["att"], "one email per attendee; invoice PDF to the first")
    check(att_mails[0]["att"][0][1][:4] == b"%PDF", "invoice is a real PDF")
    check("+919999988888" in att_mails[1]["html"] and "WhatsApp" in att_mails[1]["html"], "email says which WhatsApp number we'll add")
    check(any(m["to"] == "team@oakbridge.in" for m in MAILS), "team emailed")
    n = len(MAILS)
    res = await ws_mod.handle_webhook("payment.captured", {"order_id": b1["rzp_order_id"], "id": "pay_1", "amount": b1["amount"]})
    check(res["workshop_booking"] == bk["number"] and len(MAILS) == n, "webhook after the browser: recognised, no second email")
    check(await ws_mod.handle_webhook("payment.captured", {"order_id": "order_shop"}) is None, "a shop order isn't a workshop booking")

    print("-- codes run out --")
    RZP["payments"]["pay_2"] = {"status": "captured", "amount": b2["amount"]}
    await ws_mod.handle_webhook("payment.captured", {"order_id": b2["rzp_order_id"], "id": "pay_2", "amount": b2["amount"]})
    bk2 = await db.workshop_bookings.find_one({"id": b2["booking_id"]}, {"_id": 0})
    team = [m for m in MAILS if m["to"] == "team@oakbridge.in"][-1]
    check(bk2["status"] == "paid" and bk2["attendees"][0]["codes"]["e2"] is None and "code to follow" in MAILS[-2]["html"], "out of codes: paid anyway, 'code to follow'")
    check("ran out" in team["html"], "team alerted to upload more")
    check((await ws_mod.adm_codes(wid))["waiting"] == 1, "admin sees 1 attendee waiting")
    await ws_mod.adm_codes_add(wid, ws_mod.CodesIn(ebook_key="e2", text="E2-BBB"), user=SA)
    r = await ws_mod.adm_codes_send_pending(wid, user=SA)
    bk2 = await db.workshop_bookings.find_one({"id": b2["booking_id"]}, {"_id": 0})
    check(r["sent"] == 1 and bk2["attendees"][0]["codes"]["e2"] == "E2-BBB" and "E2-BBB" in MAILS[-1]["html"], "send pending codes -> emailed")

    print("-- expiry --")
    await ws_mod.adm_update(wid, ws_mod.WorkshopIn(capacity=5), user=SA)
    b3 = await ws_mod.book(ws_mod.BookIn(slug=w["slug"], attendees=[ws_mod.AttendeeIn(name="Slow Payer", email="slow@x.in", whatsapp="9876500003")], consent=True))
    await db.workshop_bookings.update_one({"id": b3["booking_id"]}, {"$set": {"hold_until": (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()}})
    check(await ws_mod.release_expired() == 1 and (await db.workshops.find_one({"id": wid}, {"_id": 0}))["seats_used"] == 3, "unpaid after 20 min -> seat given back")
    check(await ws_mod.release_expired() == 0, "given back once")
    try:
        await ws_mod.pay_again(b3["booking_id"], t="wrong")
        check(False, "resume needs the booking token")
    except HTTPException as e:
        check(e.status_code == 404, "resume needs the booking token")
    r = await ws_mod.pay_again(b3["booking_id"], t=b3["token"])
    check(r["rzp_order_id"] and (await db.workshops.find_one({"id": wid}, {"_id": 0}))["seats_used"] == 4, "resume after expiry re-takes the seat")
    await db.workshop_bookings.update_one({"id": b3["booking_id"]}, {"$set": {"status": "expired"}})
    await db.workshops.update_one({"id": wid}, {"$inc": {"seats_used": -1}})
    await db.workshops.update_one({"id": wid}, {"$set": {"seats_used": 5}})   # someone else took it
    b3doc = await db.workshop_bookings.find_one({"id": b3["booking_id"]}, {"_id": 0})
    await ws_mod.settle(b3doc, "pay_3", b3["amount"], "webhook", "captured")
    after = await db.workshops.find_one({"id": wid}, {"_id": 0})
    team = [m for m in MAILS if m["to"] == "team@oakbridge.in"][-1]
    check(after["seats_used"] == 6 and "hold lapsed" in team["html"], "paid after expiry: honoured over capacity + team alerted")
    r = await ws_mod.settle(b3doc, "pay_x", 1, "webhook", "failed")
    check(r is False, "a non-captured payment never settles")

    print("-- two orders, both paid --")
    await db.workshops.update_one({"id": wid}, {"$set": {"capacity": 30}})
    b5 = await ws_mod.book(ws_mod.BookIn(slug=w["slug"], attendees=[ws_mod.AttendeeIn(name="Two Orders", email="two@x.in", whatsapp="9876500005")], consent=True))
    b5b = await ws_mod.pay_again(b5["booking_id"], t=b5["token"])      # closed the popup, pressed Pay again
    check(b5b["rzp_order_id"] != b5["rzp_order_id"], "Pay again makes a new Razorpay order")
    bk5 = await db.workshop_bookings.find_one({"id": b5["booking_id"]}, {"_id": 0})
    check(set(bk5["rzp_order_ids"]) == {b5["rzp_order_id"], b5b["rzp_order_id"]}, "booking remembers every order")
    n_team = len([m for m in MAILS if m["to"] == "team@oakbridge.in"])
    res = await ws_mod.handle_webhook("payment.captured", {"order_id": b5["rzp_order_id"], "id": "pay_5a", "amount": b5["amount"]})
    check(res and res["workshop_booking"] == bk5["number"] and (await db.workshop_bookings.find_one({"id": b5["booking_id"]}, {"_id": 0}))["status"] == "paid",
          "payment on the FIRST order still confirms the booking")
    await ws_mod.handle_webhook("payment.captured", {"order_id": b5b["rzp_order_id"], "id": "pay_5b", "amount": b5["amount"]})
    team = [m for m in MAILS if m["to"] == "team@oakbridge.in"]
    check(len(team) == n_team + 2 and "paid twice" in team[-1]["subject"], "second capture -> team told to refund one")
    await ws_mod.handle_webhook("payment.captured", {"order_id": b5b["rzp_order_id"], "id": "pay_5b", "amount": b5["amount"]})
    check(len([m for m in MAILS if m["to"] == "team@oakbridge.in"]) == n_team + 2, "...once (webhook retries don't re-alert)")
    try:
        ws_mod.clean_update({"tiers": [{"key": "a", "name": "A", "price": 0}]}, w)
        check(False, "₹0 seat price refused")
    except HTTPException:
        check(True, "₹0 seat price refused")

    print("-- amount mismatch --")
    await db.workshops.update_one({"id": wid}, {"$set": {"capacity": 20}})
    b4 = await ws_mod.book(ws_mod.BookIn(slug=w["slug"], attendees=[ws_mod.AttendeeIn(name="Odd Amount", email="odd@x.in", whatsapp="9876500004")], consent=True))
    await ws_mod.settle(await db.workshop_bookings.find_one({"id": b4["booking_id"]}, {"_id": 0}), "pay_4", 100, "webhook", "captured")
    bk4 = await db.workshop_bookings.find_one({"id": b4["booking_id"]}, {"_id": 0})
    team = [m for m in MAILS if m["to"] == "team@oakbridge.in"][-1]
    check(bk4["amount_mismatch"] and "captured ₹1.00" in team["html"], "captured amount ≠ total -> flagged and alerted")

    print("-- confirmation page --")
    v = await ws_mod.booking_view(b1["booking_id"], t=b1["token"])
    check(v["status"] == "paid" and v["attendees"][0]["codes"]["e1"] == "E1-AAA", "confirmation shows codes once paid")
    try:
        await ws_mod.booking_view(b1["booking_id"], t="")
        check(False, "confirmation needs the token")
    except HTTPException:
        check(True, "confirmation needs the token")

    print("-- admin bookings --")
    r = await ws_mod.adm_bookings(wid, q="vik", status="paid")
    fixb = r["rows"][0]
    i0 = next(i for i, a in enumerate(fixb["attendees"]) if "vik" in (a["name"] + a["email"]).lower())
    a0 = fixb["attendees"][i0]
    E = lambda **k: ws_mod.AttendeeEdit(**{"attendee": i0, "name": a0["name"], "email": a0["email"], "whatsapp": a0["whatsapp"], "org": a0.get("org") or "", **k})  # noqa: E731
    er = await ws_mod.adm_edit_attendee(wid, fixb["id"], E(name=a0["name"] + " K"), user=SA)
    after = (await db.workshop_bookings.find_one({"id": fixb["id"]}, {"_id": 0}))
    check(er["changed"] == ["name"] and after["attendees"][i0]["name"].endswith(" K") and after["attendees"][i0].get("address") == a0.get("address") and after["total"] == fixb["total"]
          and after["billing"] == fixb["billing"], "attendee name corrected; address, billing and price untouched")
    for bad in ({"email": "nope"}, {"whatsapp": "123"}, {"name": ""}):
        try:
            await ws_mod.adm_edit_attendee(wid, fixb["id"], E(**bad), user=SA)
            check(False, f"bad correction refused {bad}")
        except HTTPException as e:
            check(e.status_code == 400, f"bad correction refused {bad}")
    await ws_mod.adm_edit_attendee(wid, fixb["id"], E(), user=SA)   # put it back for the checks below
    # A colleague comes instead (31 Dec 2026)
    keep = __import__("copy").deepcopy(await db.workshop_bookings.find_one({"id": fixb["id"]}, {"_id": 0}))
    for bad, why in (({"name": "New Person"}, "same email"), ({"email": "new@x.in"}, "same name")):
        try:
            await ws_mod.adm_edit_attendee(wid, fixb["id"], E(replace=True, **bad), user=SA)
            check(False, f"a colleague needs their own details ({why})")
        except HTTPException as e:
            check(e.status_code == 400, f"a colleague needs their own details ({why})")
    sr = await ws_mod.adm_edit_attendee(wid, fixb["id"], E(replace=True, name="Meera Iyer", email="meera@x.in", whatsapp="9811112222"), user=SA)
    sb = await db.workshop_bookings.find_one({"id": fixb["id"]}, {"_id": 0})
    sa = sb["attendees"][i0]
    check(sr["emailed"] and sa["name"] == "Meera Iyer" and sa["swapped_from"] == a0["name"] and sb["total"] == fixb["total"] and sb["seats"] == fixb["seats"] and sb["billing"] == fixb["billing"],
          "the seat moves to the colleague; seats, price and invoice untouched; they are emailed")
    check(not ws_mod.wants_whatsapp(sb, sa) and all(r[0] != "Meera Iyer" for r in (await ws_mod.adm_export(wid, "whatsapp", user=SA))["rows"])
          and all(r[0] != "Meera Iyer" for r in (await ws_mod.adm_export(wid, "partners", user=SA))["rows"]), "the colleague ticked nothing: not in the WhatsApp or partners list")
    check("Meera" in ws_mod._attendee_html(cur_ws := await db.workshops.find_one({"id": wid}, {"_id": 0}), sb, sa, i0) and "taking the seat booked for" in ws_mod._attendee_html(cur_ws, sb, sa, i0), "their email says whose seat it is")
    await db.workshop_bookings.update_one({"id": fixb["id"]}, {"$set": {"attendees": keep["attendees"]}})
    cur_ = await db.workshops.find_one({"id": wid}, {"_id": 0})
    try:
        await ws_mod.adm_update(wid, ws_mod.WorkshopIn(trainers=[{"name": "Z"}], base_updated_at="older"), user=SA)
        check(False, "a save over somebody else's change is refused")
    except HTTPException as e:
        check(e.status_code == 409, "a save over somebody else's change is refused")
    await ws_mod.adm_update(wid, ws_mod.WorkshopIn(trainers=[{"name": "Z", "status": "confirmed"}], base_updated_at=cur_.get("updated_at") or ""), user=SA)
    cp = await ws_mod.adm_create(ws_mod.CreateIn(copy_from=wid), user=SA)
    check(cp["id"] != wid and cp["slug"] != cur_["slug"] and cp["published"] is False and cp["seats_used"] == 0 and cp["tiers"] == cur_["tiers"]
          and cp["trainers"][0]["status"] == "tentative" and "created_by" in cp, "a copy: same content, hidden, no bookings, speakers to confirm again")
    await db.workshops.delete_one({"id": cp["id"]})
    check(len(r["rows"]) == 1 and r["summary"]["books"] == {"b1": 2, "b2": 2} and r["summary"]["ebooks"]["e1"] == 2, "search + books to hand over totals")
    await ws_mod.adm_checkin(wid, b1["booking_id"], ws_mod.CheckinIn(attendee=1), user=SA)
    check((await ws_mod.adm_bookings(wid))["summary"]["checked_in"] == 1, "check-in counted")
    csv = await ws_mod.adm_export(wid, "whatsapp", user=SA)
    check(["Vik Dhyani", "+919999988888"] in csv["rows"], "WhatsApp export")
    csv = await ws_mod.adm_export(wid, "attendees", user=SA)
    check(len(csv["rows"]) == 6 and csv["headers"][0] == "Booking", "attendee export: every paid attendee")
    pdf = await ws_mod.adm_invoice(wid, b1["booking_id"])
    check(pdf["content"][:4] == b"%PDF", "invoice download")
    used = (await db.workshops.find_one({"id": wid}, {"_id": 0}))["seats_used"]
    await ws_mod.adm_cancel(wid, b4["booking_id"], ws_mod.CancelIn(reason="duplicate"), user=SA)
    check((await db.workshops.find_one({"id": wid}, {"_id": 0}))["seats_used"] == used - 1, "cancel frees the seat")
    try:
        await ws_mod.pay_again(b4["booking_id"], t=b4["token"])
        check(False, "a cancelled booking can't be paid again")
    except HTTPException:
        check(True, "a cancelled booking can't be paid again")
    try:
        await ws_mod.adm_delete(wid, user=SA)
        check(False, "can't delete with paid bookings")
    except HTTPException:
        check(True, "can't delete with paid bookings")

    lst = (await ws_mod.adm_list())["rows"]
    mine = next(x for x in lst if x["id"] == wid)
    check(mine["paid_bookings"] == 4 and mine["seats_paid"] == 5, "admin list: paid bookings + paid seats (the screen's first call)")

    t = await ws_mod.adm_template()
    t["benefits"].append({"title": "x"})
    check(len(core.DEFAULT_WORKSHOP["benefits"]) == 7 and len((await ws_mod.adm_template())["benefits"]) == 7, "template endpoint: 7 benefits, a copy (the template itself can't be changed)")
    src_w = open(os.path.join(os.path.dirname(HERE), "workshops.py")).read()
    check(src_w.index('"/template/defaults"') < src_w.index('@admin_router.get("/{wid}")'), "template route declared before /{wid}")

    print("-- active email (domain check) --")
    try:
        await ws_mod.book(ws_mod.BookIn(slug=w["slug"], attendees=[ws_mod.AttendeeIn(name="Typo Person", email="t@gmial.com", whatsapp="9876500009")], consent=True))
        check(False, "email domain that can't receive mail refused")
    except HTTPException as e:
        check(e.status_code == 400 and "did you mean @gmail.com" in str(e.detail), "email domain that can't receive mail refused, with a 'did you mean'")
    check(await ws_mod.email_problem(["a@ok.in"]) is None, "a domain that receives mail passes")
    sys.modules["marketing"].domains_mx = None   # lookup breaks
    check(await ws_mod.email_problem(["a@nowhere.invalid"]) is None, "DNS lookup failing never blocks a booking")
    sys.modules["marketing"].domains_mx = _domains_mx

    print("-- preview: test emails --")
    used_before = (await db.workshops.find_one({"id": wid}, {"_id": 0}))["seats_used"]
    nb, nc = await db.workshop_bookings.count_documents({}), await db.workshop_codes.count_documents({"booking_id": {"$ne": None}})
    m0 = len(MAILS)
    r = await ws_mod.adm_test_email(wid, ws_mod.TestIn(to="me@oakbridge.in"), user=SA)
    new = MAILS[m0:]
    check(r["used"] == "sample" and r["sent"] == r["expected"] == 2 and all(m["to"] == "me@oakbridge.in" for m in new), "empty form -> sample attendee; attendee email + team alert, ONLY to the typed address")
    check(new[0]["subject"].startswith("[TEST") and new[0]["att"][0][1][:4] == b"%PDF" and "TEST-E1-CODE" in new[0]["html"], "marked TEST, invoice attached, sample codes")
    check("[TEST — team alert]" in new[1]["subject"] and "Gurugram" in new[1]["html"], "team alert shows the address")
    r = await ws_mod.adm_test_email(wid, ws_mod.TestIn(to="me@oakbridge.in", attendees=[ws_mod.AttendeeIn(**{**A, "books": ["b2"]}),
                                                                                     ws_mod.AttendeeIn(**{**A, "email": "b@x.in", "name": "Bo"})]), user=SA)
    check(r["used"] == "form" and r["expected"] == 3 and r["total"] == core.seat_price(core.current_tier(W["tiers"], core.today_ist()), 2) * 2 + 1000, "filled form -> its attendees and price")
    check((await db.workshops.find_one({"id": wid}, {"_id": 0}))["seats_used"] == used_before and await db.workshop_bookings.count_documents({}) == nb
          and await db.workshop_codes.count_documents({"booking_id": {"$ne": None}}) == nc, "tests take no seats, no codes, no booking")
    try:
        await ws_mod.adm_test_email(wid, ws_mod.TestIn(to="nope"), user=SA)
        check(False, "test needs a valid address")
    except HTTPException:
        check(True, "test needs a valid address")
    pdf = await ws_mod.adm_test_invoice(wid, ws_mod.TestIn())
    check(pdf["content"][:4] == b"%PDF", "test invoice download")
    csv = await ws_mod.adm_export(wid, "attendees", user=SA)
    check(csv["headers"][7:11] == ["Address", "City", "State", "PIN"] and csv["rows"][0][9] == "Haryana", "attendee export has the address")

    print("-- Asterisk: live workshop facts --")
    import workshop_chat as wc
    wsd = await db.workshops.find_one({"id": wid}, {"_id": 0})
    facts, block = await wc.chat_context("what's on this weekend?", "", None, "/books")
    check(wsd["title"] in facts and block == "", "unrelated question: one-line pointer only (saves tokens)")
    facts, block = await wc.chat_context("How much is a seat for 3 of us at the workshop?", "", None, "/")
    tnow = core.current_tier(wsd["tiers"], core.today_ist())
    check(wsd["title"] in block and f"₹{tnow['price']:,}" in block and "3 or more" in block and "[[go:/academy]]" in block, "workshop question: live title, price, group price, booking link")
    check(not any(t.get("end") and t["end"] != wsd["date"] and t["end"] in block for t in wsd["tiers"]) and "seats_used" not in block and "FREE-WCYM" not in block,
          "never tier dates, seat counter or the free-eBook code")
    _, block_page = await wc.chat_context("is lunch included?", "", None, "/academy")
    check("ACADEMY WORKSHOP" in block_page, "asked on /academy: full facts even without workshop words")
    await db.workshops.update_one({"id": wid}, {"$set": {"faqs": [{"q": "Is parking available?", "a": "Yes, free basement parking."}]}})
    _, block = await wc.chat_context("is there parking at the workshop", "", None, "")
    check("free basement parking" in block, "admin edits reach Asterisk on the next question (no retraining)")
    await db.workshops.update_one({"id": wid}, {"$set": {"layout": [{"key": "addons", "on": False}, {"key": "agenda", "on": False}]}})
    _, block = await wc.chat_context("workshop books?", "", None, "")
    check("Print books (optional" not in block and "Agenda: not published yet" in block, "hidden sections stay hidden; hidden agenda = 'coming soon'")
    await db.workshops.update_one({"id": wid}, {"$set": {"layout": None}})
    pv = ws_mod.public_view(await db.workshops.find_one({"id": wid}, {"_id": 0}))
    check("- dress code: Business casual" in wc.format_workshop({**pv, "dress_code": "Business casual"}), "a field added to the page later is passed on automatically")

    print("-- Asterisk: a customer's own booking --")
    bk1 = await db.workshop_bookings.find_one({"id": b1["booking_id"]}, {"_id": 0})
    _, block = await wc.chat_context(f"where are my ebook codes? booking {bk1['number'].lower().replace('-', ' ')}", "my email is VIK@x.in", None, "")
    check(bk1["number"] in block and "Vik Dhyani" in block and "Practical Guide" in block and "issued and emailed" in block, "number + an attendee's email: that booking (book titles, code status)")
    check("E1-AAA" not in block and "+919999988888" not in block and "MG Road" not in block, "never codes, phone numbers or addresses")
    _, block = await wc.chat_context(f"status of {bk1['number']}", "i'm someone@else.in", None, "")
    check("Vik Dhyani" not in block and "ask for the email" in block, "number + wrong email: nothing revealed, asks for the email")
    _, block = await wc.chat_context("my workshop booking?", "", {"email": "asha@x.in", "email_verified": True}, "")
    check(bk1["number"] in block, "signed-in, verified attendee: their bookings")
    _, block = await wc.chat_context("my workshop booking?", "", {"email": "asha@x.in", "email_verified": False}, "")
    check(bk1["number"] not in block, "unverified email: no bookings")
    await db.workshops.update_one({"id": wid}, {"$set": {"published": False}})
    facts, block = await wc.chat_context("tell me about the workshop", "", None, "/academy")
    check(facts == "" and block == "", "hidden workshop: Asterisk knows nothing about it")
    await db.workshops.update_one({"id": wid}, {"$set": {"published": True}})
    fsrc = open(os.path.join(os.path.dirname(HERE), "features.py")).read()
    check("workshop_chat.chat_context(" in fsrc and "+ ws_facts" in fsrc and "+ ws_block" in fsrc, "wired into Asterisk's prompt")

    long_terms = ("1. Clause text. " * 600).strip()
    check(len(ws_mod.clean_update({"terms": long_terms}, w)["terms"]) == len(long_terms) > 9000, "Terms: several pages kept in full (no 4,000-character cut-off)")
    check("Privacy Policy" in ws_mod.public_view({**(await db.workshops.find_one({"id": wid}, {"_id": 0})), "consent_text": ""})["consent_text"], "box 1 never blank (empty -> default wording)")
    print("-- checkout tick boxes --")
    check("Privacy Policy" in pv["consent_text"] and "a colleague can take my seat" in pv["consent_text"] and "WhatsApp support group" in pv["whatsapp_consent_text"]
          and "partners" in pv["partner_consent_text"], "three tick-box texts on the page (editable; defaults = the Academy team's wording)")
    await db.workshops.update_one({"id": wid}, {"$set": {"capacity": 50}})
    bo = await ws_mod.book(ws_mod.BookIn(slug=w["slug"], attendees=[ws_mod.AttendeeIn(name="Opt In", email="optin@x.in", whatsapp="9876500011", org="DPO, Acme")],
                                         consent=True, whatsapp_opt_in=True, partner_opt_in=True))
    bn = await ws_mod.book(ws_mod.BookIn(slug=w["slug"], attendees=[ws_mod.AttendeeIn(name="Opt Out", email="optout@x.in", whatsapp="9876500012")], consent=True))
    for bb, pid in ((bo, "pay_o"), (bn, "pay_n")):
        await ws_mod.handle_webhook("payment.captured", {"order_id": bb["rzp_order_id"], "id": pid, "amount": bb["amount"]})
    rec = await db.workshop_bookings.find_one({"id": bo["booking_id"]}, {"_id": 0})
    check(rec["consents"]["whatsapp"] is True and rec["consents"]["partners"] is True and "WhatsApp" in rec["consents"]["whatsapp_text"] and rec["consents"]["at"],
          "ticks stored with the exact wording and time (proof of consent)")
    recn = await db.workshop_bookings.find_one({"id": bn["booking_id"]}, {"_id": 0})
    check(recn["consents"]["whatsapp"] is False and recn["consents"]["partners"] is False, "optional boxes default to NO")
    wa = await ws_mod.adm_export(wid, "whatsapp", user=SA)
    check(["Opt In", "+919876500011"] in wa["rows"] and not any(r[0] == "Opt Out" for r in wa["rows"]) and ["Vik Dhyani", "+919999988888"] in wa["rows"],
          "WhatsApp export: only those who ticked (older bookings agreed to the old combined text)")
    pe = await ws_mod.adm_export(wid, "partners", user=SA)
    check([r[0] for r in pe["rows"]] == ["Opt In"] and pe["rows"][0][1] == "DPO, Acme", "Partners export: only those who ticked box 3")
    mail_out = [m for m in MAILS if m["to"] == "optout@x.in"][-1]["html"]
    check("WhatsApp support group" not in mail_out and "WhatsApp support group" in [m for m in MAILS if m["to"] == "optin@x.in"][-1]["html"], "confirmation email mentions the group only if ticked")
    check((await ws_mod.booking_view(bn["booking_id"], t=bn["token"]))["whatsapp"] is False, "'You're booked' page knows too")

    print("-- free eBook code set after people booked --")
    await db.workshops.update_one({"id": wid}, {"$set": {"free_ebook": {"title": "Who Controls Your Mind?", "code": ""}, "capacity": 80}})
    bl = await ws_mod.book(ws_mod.BookIn(slug=w["slug"], attendees=[ws_mod.AttendeeIn(name="Early Bird", email="early@x.in", whatsapp="9876500021")], consent=True))
    await ws_mod.handle_webhook("payment.captured", {"order_id": bl["rzp_order_id"], "id": "pay_l", "amount": bl["amount"]})
    rec = await db.workshop_bookings.find_one({"id": bl["booking_id"]}, {"_id": 0})
    check(not (rec["attendees"][0].get("codes") or {}).get("free"), "booked while the free code was empty -> none given")
    await db.workshops.update_one({"id": wid}, {"$set": {"free_ebook": {"title": "Who Controls Your Mind?", "code": "FREE-LATE"}}})
    check((await ws_mod.adm_codes(wid))["waiting"] >= 1, "admin sees them as waiting once the code is set")
    m0 = len(MAILS)
    await ws_mod.adm_codes_send_pending(wid, user=SA)
    rec = await db.workshop_bookings.find_one({"id": bl["booking_id"]}, {"_id": 0})
    check(rec["attendees"][0]["codes"].get("free") == "FREE-LATE" and any(m["to"] == "early@x.in" and "FREE-LATE" in m["html"] for m in MAILS[m0:]),
          "Send pending codes delivers the late free code + emails them")

    print("-- heading above the speakers --")
    check(ws_mod.public_view({**core.DEFAULT_WORKSHOP, "speakers_head": None, "id": "x"})["speakers_head"]["title"] == "Your speakers", "never edited: today's wording")
    up_ = ws_mod.clean_update({"speakers_head": {"title": "  Meet the experts ", "text": "", "junk": 1}}, {})
    check(up_ == {"speakers_head": {"title": "Meet the experts", "text": ""}} and ws_mod.public_view({**core.DEFAULT_WORKSHOP, **up_, "id": "x"})["speakers_head"]["text"] == "", "edited; an emptied line stays empty")
    print("-- RBAC + wiring --")
    src = open(os.path.join(os.path.dirname(HERE), "workshops.py")).read()
    check('async def adm_publish(wid: str, body: PublishIn, user: dict = Depends(require_superadmin))' in src
          and 'async def adm_cancel(wid: str, bid: str, body: CancelIn, user: dict = Depends(require_superadmin))' in src, "publish + cancel are super-admin POSTs")
    rb = open(os.path.join(os.path.dirname(HERE), "rbac.py")).read()
    check('"workshops": {"workshops", "academy-page", "academy-insights"}' in rb, "RBAC section maps /api/admin/workshops")
    pay = open(os.path.join(os.path.dirname(HERE), "payments.py")).read()
    check(pay.index("workshops.handle_webhook") < pay.index('order_doc = await db.orders.find_one({"rzp_order_id": rzp_order_id}'), "webhook checks workshop bookings before shop orders")
    srv = open(os.path.join(os.path.dirname(HERE), "server.py")).read()
    check("app.include_router(workshops_public_router)" in srv and "app.include_router(workshops_admin_router)" in srv, "routers mounted")


asyncio.run(main())
print(f"\n{failed} FAILED" if failed else "\nALL PASSED")
sys.exit(1 if failed else 0)
