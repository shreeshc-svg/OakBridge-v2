"""Customer feedback requests (customer_feedback_core + customer_feedback.py), Dec 2026.
Fake DB; the marketing sender is a stub.
Run: python backend/tests/test_customer_feedback.py"""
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
        for c in reversed(type(self).__mro__):
            for kk, v in c.__dict__.items():
                if not kk.startswith("_") and not callable(v):
                    setattr(self, kk, v if not isinstance(v, list) else list(v))
        self.__dict__.update(k)


def _mod(name, **attrs):
    m = types.ModuleType(name)
    m.__dict__.update(attrs)
    sys.modules[name] = m
    return m


db, SENT, AUD, QUEUED = DB(), [], [], []
STATE = {"send_ok": True}
CONTACTS = {}


async def _upsert_contact(email, **k):
    c = CONTACTS.setdefault(email.lower(), {"id": "c-" + email, "email": email, "email_consent": {"status": "transactional"}})
    await db.mk_contacts.update_one({"id": c["id"]}, {"$set": c}, upsert=True)
    return c


def _mailable(c, need_consent=False):
    return bool(c) and (c.get("email_consent") or {}).get("status") not in ("unsubscribed", "complained") and not c.get("suppressed")


async def _send_auto(kind, contact, order, subject, blocks, occasion=None):
    SENT.append({"kind": kind, "to": contact["email"], "subject": subject, "blocks": blocks, "occasion": occasion})
    if STATE.get("raise"):
        raise Exception("E11000 duplicate key")
    return STATE["send_ok"]


async def _enqueue(db_, kind, payload=None, *, dedupe=None, **k):
    QUEUED.append((kind, payload, dedupe))
    return "job"


async def _audit(db_, action, **k):
    AUD.append((action, k.get("meta")))


_handlers = {}
_mod("jobs", handler=lambda kind: (lambda fn: _handlers.setdefault(kind, fn)), enqueue=_enqueue)
_mod("fastapi", APIRouter=_Router, HTTPException=HTTPException, Depends=lambda *a, **k: None)
_mod("pydantic", BaseModel=BaseModel)
_mod("audit", audit_log=_audit)
_mod("extensions", db=db, require_admin=None)
_mod("rbac", is_superadmin=lambda r: r == "superadmin")
_mod("marketing", upsert_contact=_upsert_contact)
_mod("growth", _mailable=_mailable, _send_auto=_send_auto,
     AUTO_CAMPAIGNS={"feedback": {"id": "auto-feedback", "subject": "{{first_name|Hello}}, how are we doing?"},
                     "feedback_permission": {"id": "auto-feedback-permission", "subject": "may we share?"}})
os.environ["JWT_SECRET"] = "test-secret"
os.environ["SITE_URL"] = "https://www.oakbridge.in"
import customer_feedback_core as core  # noqa: E402
import customer_feedback as cf  # noqa: E402

print("-- core --")
t = core.token("s", "r1")
check(len(t) == 32 and core.token_ok("s", "r1", t) and not core.token_ok("s", "r2", t) and not core.token_ok("x", "r1", t)
      and not core.token_ok("s", "r1", ""), "token bound to the request and the secret")
check(core.clean_rating("5") == 5 and core.clean_rating(0) is None and core.clean_rating(6) is None and core.clean_rating("x") is None, "rating 1–5 only")
check(len(core.clean_comment("a" * 5000)) == core.COMMENT_MAX and core.clean_comment("  hi\r\nthere ") == "hi\nthere", "comment trimmed and capped")
now = datetime(2026, 12, 14, tzinfo=timezone.utc)
check(core.asked_recently((now - timedelta(days=89)).isoformat(), now) and not core.asked_recently((now - timedelta(days=91)).isoformat(), now)
      and not core.asked_recently(None, now), "90-day cool-down")
check(core.first_name("Asha Rao") == "Asha" and core.first_name("") == "there", "first name")
s = core.stats([{"rating": 5}, {"rating": 4}, {"rating": None}, {"rating": None}])
check(s["asked"] == 4 and s["answered"] == 2 and s["average"] == 4.5 and s["response_rate"] == 50 and s["distribution"]["5"] == 1, "stats")


async def main():
    ADM = {"email": "m@oakbridge.in", "role": "manager"}
    SA = {"email": "boss@oakbridge.in", "role": "superadmin"}
    for i, (name, role) in enumerate([("Asha Rao", "customer"), ("Vik", "customer"), ("Staff Person", "editor"), ("Gone", "customer")]):
        await db.users.insert_one({"id": f"u{i}", "name": name, "email": f"u{i}@x.in", "role": role})
    CONTACTS["u3@x.in"] = {"id": "c-u3", "email": "u3@x.in", "email_consent": {"status": "unsubscribed"}}

    print("-- one customer --")
    r = await cf.ask(cf.AskBody(user_ids=["u0"]), user=ADM)
    check(r == {"result": "sent"} and len(SENT) == 1 and SENT[0]["kind"] == "feedback", "row button sends one")
    btn = next(b for b in SENT[0]["blocks"] if b["type"] == "button")
    rid = (await db.feedback_requests.find_one({"user_id": "u0"}, {"_id": 0}))["id"]
    check(btn["url"] == f"https://www.oakbridge.in/feedback/{rid}?t={core.token('test-secret', rid)}", "button = personal signed link")
    r = await cf.ask(cf.AskBody(user_ids=["u0"]), user=ADM)
    check(r["result"] == "skipped: asked in the last 90 days" and len(SENT) == 1, "asked again within 90 days -> skipped")
    r = await cf.ask(cf.AskBody(user_ids=["u0"], force=True), user=ADM)
    check(r["result"] == "sent" and len(SENT) == 2, "...unless the admin confirms (force)")
    r = await cf.ask(cf.AskBody(user_ids=["u2"]), user=ADM)
    check(r["result"] == "skipped: not a customer", "staff never asked")
    r = await cf.ask(cf.AskBody(user_ids=["u3"]), user=ADM)
    check(r["result"] == "skipped: unsubscribed or bounced" and not await db.feedback_requests.find_one({"user_id": "u3"}), "unsubscribed never asked")
    STATE["send_ok"] = False
    r = await cf.ask(cf.AskBody(user_ids=["u1"]), user=ADM)
    check(r["result"] == "failed" and not await db.feedback_requests.find_one({"user_id": "u1"}), "failed send doesn't start the 90 days")
    STATE["send_ok"] = True
    check(SENT[0]["occasion"].startswith("feedback:"), "each request is its own occasion (so a re-ask isn't a 'duplicate')")
    STATE["raise"] = True
    r = await cf.ask(cf.AskBody(user_ids=["u0"], force=True), user=ADM)
    STATE["raise"] = False
    n_req = await db.feedback_requests.count_documents({"user_id": "u0"})
    check(r["result"] == "failed" and n_req == 2, "a crash while sending -> 'failed' (no 500 / Network Error), no leftover request")

    print("-- ticked / all --")
    r = await cf.ask(cf.AskBody(user_ids=["u0", "u1", "u2", "u3"]), user=ADM)
    check(r["sent"] == 1 and r["skipped"] == {"asked in the last 90 days": 1, "unsubscribed or bounced": 1}, f"ticked: only eligible customers ({r})")
    try:
        await cf.ask(cf.AskBody(all=True), user=ADM)
        check(False, "ask all: super admins only")
    except HTTPException as e:
        check(e.status_code == 403, "ask all: super admins only")
    r = await cf.ask(cf.AskBody(all=True), user=SA)
    check(r == {"queued": 3} and QUEUED[-1][0] == "feedback_ask" and QUEUED[-1][2] == "all", "ask all -> background job, one at a time")
    try:
        await cf.ask(cf.AskBody(user_ids=[]), user=ADM)
        check(False, "empty refused")
    except HTTPException as e:
        check(e.status_code == 400, "empty selection refused")

    print("-- the customer's link --")
    tok = core.token("test-secret", rid)
    for bad in ("", "0" * 32):
        try:
            await cf.view(rid, bad)
            check(False, "bad token refused")
        except HTTPException as e:
            check(e.status_code == 404, f"bad token refused ({bad[:4] or 'empty'})")
    v = await cf.view(rid, tok)
    check(v["first_name"] == "Asha" and v["answered"] is False and "email" not in v, "page shows first name only; opening records nothing")
    try:
        await cf.answer(rid, cf.AnswerBody(t=tok, rating=9))
        check(False, "bad rating")
    except HTTPException as e:
        check(e.status_code == 400, "rating outside 1–5 refused")
    await cf.answer(rid, cf.AnswerBody(t=tok, rating=4, comment="Fast delivery, nice packing"))
    await cf.answer(rid, cf.AnswerBody(t=tok, rating=5, comment="Changed my mind: great"))
    d = await db.feedback_requests.find_one({"id": rid}, {"_id": 0})
    check(d["rating"] == 5 and d["comment"] == "Changed my mind: great" and d["first_answered_at"], "answer saved; can be changed")
    await db.feedback_requests.update_one({"id": rid}, {"$set": {"first_answered_at": (datetime.now(timezone.utc) - timedelta(days=31)).isoformat()}})
    try:
        await cf.answer(rid, cf.AnswerBody(t=tok, rating=1))
        check(False, "locked after 30 days")
    except HTTPException as e:
        check(e.status_code == 409, "locked 30 days after the first answer")

    print("-- website carousel --")
    check(core.display_name("Asha Rao") == "Asha R." and core.display_name("Vik") == "Vik" and core.display_name("") == "An Oakbridge reader",
          "shown as first name + surname initial only")
    # rid is locked (31 days); use a fresh request for u1.
    await db.feedback_requests.insert_one({"id": "w1", "user_id": "u1", "name": "Vik Sharma", "email": "u1@x.in", "sent_at": "2026-12-01T00:00:00+00:00"})
    t1 = core.token("test-secret", "w1")
    await cf.answer("w1", cf.AnswerBody(t=t1, rating=5, comment="Great books, call me on 98765 43210", publish_ok=True))
    try:
        await cf.publish(rid, cf.PublishBody(on=True), user=ADM)
        check(False, "no consent refused")
    except HTTPException as e:
        check(e.status_code == 400 and "private" in e.detail, "can't publish without the customer's consent (old page, no tick = private)")
    w = await cf.wall()
    check(w["items"] == [], "nothing on the website until an admin approves")
    r = await cf.publish("w1", cf.PublishBody(on=True, quote="Great books"), user=ADM)
    check(r["published"] and r["display_name"] == "Vik S.", "admin approves, with a trimmed quote")
    w = await cf.wall()
    check(w["items"] == [{"quote": "Great books", "name": "Vik S.", "rating": 5, "month": w["items"][0]["month"]}]
          and "98765" not in str(w) and "u1@x.in" not in str(w), "website gets quote, short name, stars, month — no email, phone or ids")
    await cf.answer("w1", cf.AnswerBody(t=t1, rating=3, comment="Actually meh", publish_ok=True))
    d = await db.feedback_requests.find_one({"id": "w1"}, {"_id": 0})
    check(d["published"] is False and d["publish_ok"] is False and (await cf.wall())["items"] == [],
          "customer changes their answer -> off the website (and 3★ can't consent)")
    try:
        await cf.publish("w1", cf.PublishBody(on=True), user=ADM)
        check(False, "3 star refused")
    except HTTPException as e:
        check(e.status_code == 400 and "4 and 5" in e.detail, "3★ can't be published")
    print("-- book pages --")
    await db.orders.insert_one({"id": "o1", "user_id": "u0", "email": "u0@x.in", "payment_status": "paid", "items": [{"book_id": "bk-law"}]})
    await db.orders.insert_one({"id": "o2", "user_id": "u0", "email": "u0@x.in", "payment_status": "pending", "items": [{"book_id": "bk-unpaid"}]})
    await db.feedback_requests.insert_one({"id": "w2", "user_id": "u0", "name": "Asha Rao", "email": "u0@x.in", "sent_at": "2026-12-02T00:00:00+00:00"})
    t2 = core.token("test-secret", "w2")
    await cf.answer("w2", cf.AnswerBody(t=t2, rating=5, comment="Best law books", publish_ok=True))
    r = await cf.publish("w2", cf.PublishBody(on=True), user=ADM)
    check(r["book_ids"] == ["bk-law"], "approving links the answer to the books they PAID for")
    w = await cf.wall(book="bk-law")
    check(w["scope"] == "book" and w["items"][0]["bought_this"] is True and w["items"][0]["name"] == "Asha R.", "on that book's page: 'Bought this book'")
    w = await cf.wall(book="bk-other")
    check(w["scope"] == "store" and len(w["items"]) == 1 and "bought_this" not in w["items"][0], "other books: store-wide feedback instead")
    w = await cf.wall(book="bk-unpaid")
    check(w["scope"] == "store", "an unpaid order doesn't count as buying the book")
    await db.feedback_requests.update_one({"id": "w2"}, {"$unset": {"book_ids": ""}})
    w = await cf.wall(book="bk-law")
    d = await db.feedback_requests.find_one({"id": "w2"}, {"_id": 0})
    check(w["scope"] == "book" and "book_ids" not in d, "approved before book links: worked out on read, nothing written (cached handler stays read-only)")
    check(len((await cf.wall())["items"]) == 1, "homepage: every approved answer")

    print("-- sharing choice (anonymous by default, mention optional) --")
    check(core.display_name("NIVAS GOPAL SALIAN") == "Nivas S." and core.display_name("Asha Rao", "anonymous") == "Verified reader",
          "names: 'Nivas S.' (not shouting caps) / anonymous 'Verified reader'")
    await db.feedback_requests.insert_one({"id": "w3", "user_id": "u1", "name": "Ravi Kumar", "email": "u1@x.in", "sent_at": "2026-12-03T00:00:00+00:00"})
    t3 = core.token("test-secret", "w3")
    await cf.answer("w3", cf.AnswerBody(t=t3, rating=5, comment="Lovely", share="anonymous"))
    r = await cf.publish("w3", cf.PublishBody(on=True), user=ADM)
    check(r["display_name"] == "Verified reader", "anonymous choice -> shown as 'Verified reader'")
    await cf.answer("w3", cf.AnswerBody(t=t3, rating=2, comment="Bad", share="named"))
    d = await db.feedback_requests.find_one({"id": "w3"}, {"_id": 0})
    check(d["publish_choice"] == "private" and not d["published"], "1–3★ is always private, whatever was sent")

    print("-- permission email (answered before the question existed) --")
    await db.feedback_requests.insert_one({"id": "w4", "user_id": "u0", "name": "NIVAS GOPAL SALIAN", "email": "u0@x.in",
                                           "sent_at": "2026-12-04T00:00:00+00:00", "rating": 5, "comment": "Emotional yet inspiring",
                                           "answered_at": "2026-12-15T00:00:00+00:00", "first_answered_at": "2026-12-15T00:00:00+00:00"})
    a4 = next(x for x in (await cf.answers())["answers"] if x["id"] == "w4")
    check(a4["share"] is None and a4["can_ask"] is True, "no choice yet -> admin may ask")
    n = len(SENT)
    await cf.ask_permission("w4", user=ADM)
    m = SENT[-1]
    check(len(SENT) == n + 1 and m["kind"] == "feedback_permission" and "Nivas S." in str(m["blocks"]) and "&ask=share" in str(m["blocks"]),
          "one email: quotes their words, offers 'Nivas S.' / anonymous / private")
    try:
        await cf.ask_permission("w4", user=ADM)
        check(False, "asked twice")
    except HTTPException as e:
        check(e.status_code == 400 and "Already asked" in e.detail, "never asked twice")
    t4 = core.token("test-secret", "w4")
    try:
        await cf.share("w4", cf.ShareBody(t=t4, share="everyone"))
        check(False, "bad choice")
    except HTTPException as e:
        check(e.status_code == 400, "unknown choice refused")
    await cf.share("w4", cf.ShareBody(t=t4, share="named"))
    r = await cf.publish("w4", cf.PublishBody(on=True), user=ADM)
    check(r["display_name"] == "Nivas S.", "after his yes (even past the 30-day edit window) -> 'Show on website' works")
    await cf.share("w4", cf.ShareBody(t=t4, share="private"))
    d = await db.feedback_requests.find_one({"id": "w4"}, {"_id": 0})
    check(d["published"] is False and d["publish_choice"] == "private", "changing his mind takes it straight off")

    print("-- added reviews (typed in by the team) --")
    await db.books.insert_one({"id": "bk-ias", "title": "Compulsory English for IAS"})
    await db.books.insert_one({"id": "bk-ugc", "title": "UGC NET Paper 1"})
    ok, why = core.clean_added({"book_id": "bk-ias", "rating": 9, "text": "x", "reviewed_on": "2026-09-01"})
    check(ok is None and "stars" in why, "rating must be 1–5")
    ok, why = core.clean_added({"book_id": "bk-ias", "rating": 5, "text": "Good", "reviewed_on": "1 Sep"})
    check(ok is None and "YYYY" in why, "date must be YYYY-MM-DD")
    try:
        await cf.added_create(cf.AddedBody(book_id="nope", rating=5, text="Good", reviewed_on="2026-09-01"), user=ADM)
        check(False, "unknown book refused")
    except HTTPException as e:
        check(e.status_code == 400, "unknown book refused")
    a1 = await cf.added_create(cf.AddedBody(book_id="bk-ias", rating=5, text="Book is really helpful.", verified_purchase=True,
                                            reviewed_on="2026-09-01", source="Amazon.in"), user=ADM)
    a2 = await cf.added_create(cf.AddedBody(book_id="bk-ugc", rating=5, text="Sure shot book for UGC Paper-1",
                                            verified_purchase=False, reviewed_on="2026-04-18", source="Amazon.in"), user=ADM)
    a3 = await cf.added_create(cf.AddedBody(book_id="bk-ias", rating=3, text="Okay", verified_purchase=True, reviewed_on="2026-10-01"), user=ADM)
    w = await cf.wall(book="bk-ias")
    check(w["scope"] == "book" and [i["quote"] for i in w["items"]] == ["Book is really helpful."], "IAS page: its own added review; 3★ never shown")
    it = w["items"][0]
    check(it["name"] == "Verified reader" and it["verified_purchase"] is True and it["month"] == "2026-09" and "source" not in it
          and "Samrat" not in str(it), "verified: 'Verified reader' + verified-purchase badge, no name")
    w = await cf.wall(book="bk-ugc")
    check(w["items"][0]["name"] == "Reader" and w["items"][0]["verified_purchase"] is False, "not verified: 'Reader', no badge")
    w = await cf.wall(book="bk-other")
    check(not any(i.get("added") for i in w["items"]), "another book's page never shows these (they're about specific books)")
    w = await cf.wall()
    check(sum(1 for i in w["items"] if i.get("added")) == 2, "homepage: both 4–5★ added reviews")
    check({i["book"]["title"] for i in w["items"] if i.get("added")} == {"Compulsory English for IAS", "UGC NET Paper 1"},
          "each card names its book (title + id for the link)")
    await cf.added_update(a1["id"], cf.AddedBody(book_id="bk-ias", rating=5, text="Book is really helpful.", verified_purchase=True,
                                                 reviewed_on="2026-09-01", enabled=False), user=ADM)
    check(not any(i["quote"] == "Book is really helpful." for i in (await cf.wall())["items"]), "hidden from Admin -> off the site")
    await cf.added_delete(a3["id"], user=ADM)
    rows = (await cf.added_list())["rows"]
    check(len(rows) == 2 and {r["book_title"] for r in rows} == {"Compulsory English for IAS", "UGC NET Paper 1"} and all(r["source"] == "Amazon.in" for r in rows),
          "admin list: book titles + where each came from (kept for the team, not wiped by an edit)")

    import cache as _cache
    check(_cache.cache_ttl("/api/reader-feedback") and _cache.should_bump("POST", "/api/feedback/abc", 200),
          "carousel cached briefly; a customer's change clears the cache")

    print("-- admin answers --")
    a = await cf.answers()
    check(a["stats"]["answered"] == 5 and any(x["comment"] == "Changed my mind: great" for x in a["answers"]), "answers + score")
    check(a["by_user"]["u0"]["asked_at"] and "u3" not in a["by_user"], "per-customer status for the rows")
    check("feedback_ask" in _handlers, "background job registered")
    src = open(os.path.join(os.path.dirname(HERE), "customer_feedback.py"), encoding="utf-8").read()
    check('prefix="/api/admin/users/feedback"' in src, "admin routes under /api/admin/users (Users section)")

asyncio.run(main())
print(f"\n{'ALL OK' if not failed else f'{failed} FAILED'}")
sys.exit(1 if failed else 0)
