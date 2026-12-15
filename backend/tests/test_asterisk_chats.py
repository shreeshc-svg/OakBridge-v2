"""Asterisk conversations (chat_log.py) and order help for guests
(features._guest_order_context), Dec 2026. Fake DB; FastAPI stubbed.
Run: python backend/tests/test_asterisk_chats.py"""
import asyncio
import os
import re
import sys
import types
from datetime import datetime, timedelta, timezone
from typing import Optional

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
    return m


db, AUD = DB(), []


async def _audit(db_, action, **k):
    AUD.append((action, k.get("meta")))

_mod("fastapi", APIRouter=_Router, HTTPException=HTTPException, Depends=lambda *a, **k: None)
_mod("pydantic", BaseModel=BaseModel)
_mod("audit", audit_log=_audit)
SENT = []


async def _send_email(to, subject, html, **k):
    SENT.append({"to": to, "subject": subject, "html": html})
    return True

_mod("extensions", db=db, require_admin=None, require_superadmin=None)
_mod("emailer", send_email=_send_email)
os.environ["JWT_SECRET"] = "test-secret"
import chat_log as cl  # noqa: E402

print("-- masking --")
m = cl.mask("I'm ravi@gmail.com, call +91 98765 43210, pin 122018, card 4111 1111 1111 1111, order OAK-261207-D56FD0")
check("[email]" in m and "ravi@" not in m, "email masked")
check("98765" not in m and "4111" not in m and m.count("[number]") == 2, "phone and card numbers masked")
check("[pincode]" in m and "122018" not in m, "PIN code masked")
check("OAK-261207-D56FD0" in m, "order number kept (support needs it)")
check(cl.mask("Price is Rs 1756 for 3 books") == "Price is Rs 1756 for 3 books", "ordinary numbers untouched")
check(cl.mask("Your order OAK\u2011261202\u201108720F has shipped") == "Your order OAK\u2011261202\u201108720F has shipped",
      "order number written with non-breaking hyphens is kept (seen live: it was masked as a PIN)")
check(cl.mask("email us at info@oakbridge.in") == "email us at info@oakbridge.in", "our own email address isn't masked")

print("-- flags and order token --")
check(cl.flags_for("I'm the Oakbridge website assistant — I can only help with our books") == ["refused"], "refusal flagged")
check(cl.flags_for("Please email info@oakbridge.in for that.") == ["sent_to_email"], "sent-to-email flagged")
check(cl.flags_for("x", error=True) == ["error"] and cl.flags_for("Your order shipped.") == [], "error / fine")
t = cl.order_token("ord-1")
check(cl.token_ok("ord-1", t) and not cl.token_ok("ord-2", t) and not cl.token_ok("ord-1", "") and len(t) == 24, "order token only fits its own order")


async def run():
    print("-- recording --")
    sid = "abc12345XYZ"
    n0 = await cl.record(sid, {"id": "u1"}, "where is my order, my email is a@b.co", "It shipped.", order_number="OAK-261207-D56FD0")
    n1 = await cl.record(sid, {"id": "u1"}, "thanks", "Please email info@oakbridge.in")
    c = await db.asterisk_chats.find_one({"id": sid})
    check(n0 == 0 and n1 == 1 and c["n"] == 2 and c["user_id"] == "u1", "two turns, linked to the account")
    check("a@b.co" not in str(c["turns"]) and "[email]" in c["turns"][0]["q"], "stored masked")
    check(c["orders"] == ["OAK-261207-D56FD0"] and "sent_to_email" in c["flags"], "order and flags kept for filtering")
    await cl.record("norm1234567", None, "q", "a", order_number="OAK26120208720F")
    check((await db.asterisk_chats.find_one({"id": "norm1234567"}))["orders"] == ["OAK-261202-08720F"], "order number stored in its usual form")
    await db.asterisk_chats.delete_one({"id": "norm1234567"})
    exp = c["expires_at"]
    check(timedelta(days=364) < exp - datetime.now(timezone.utc) <= timedelta(days=365), "erased one year after the last message")
    check(await cl.record("bad id!", None, "q", "a") is None and await cl.record(None, None, "q", "a") is None, "no / bad session id: not recorded")

    print("-- feedback --")
    await cl.feedback(cl.FeedbackBody(session_id=sid, turn=1, vote="down"))
    c = await db.asterisk_chats.find_one({"id": sid})
    check(c["turns"][1]["vote"] == "down" and "thumbs_down" in c["flags"], "👎 saved on that answer")
    for body, code in [(cl.FeedbackBody(session_id=sid, turn=9, vote="up"), 404), (cl.FeedbackBody(session_id=sid, turn=0, vote="meh"), 400)]:
        try:
            await cl.feedback(body)
            check(False, "bad feedback refused")
        except HTTPException as e:
            check(e.status_code == code, f"bad feedback refused ({code})")

    print("-- admin --")
    await db.users.insert_one({"id": "u1", "name": "Ravi", "email": "ravi@x"})
    await cl.record("guest123456", None, "Do you ship to Pune?", "Yes, free.")
    lst = await cl.adm_list(q="", flag="", page=1, per=30)
    check(lst["total"] == 2 and any(r["customer"] == {"name": "Ravi", "email": "ravi@x"} for r in lst["rows"]), "list shows who (looked up, not copied)")
    check((await cl.adm_list(q="", flag="thumbs_down", page=1, per=30))["total"] == 1, "filter: not helpful")
    check((await cl.adm_list(q="Pune", flag="", page=1, per=30))["total"] == 1, "search")
    st = await cl.adm_stats(30)
    check(st["conversations"] == 2 and st["messages"] == 3 and st["thumbs_down"] == 1 and st["answered_in_chat_pct"] == 67, "stats")
    got = await cl.adm_get(sid, {"email": "boss@x", "role": "superadmin"})
    check(got["customer"]["name"] == "Ravi" and "expires_at" not in got and AUD[-1][0] == "ASTERISK_CHAT_VIEWED", "opening a chat is audited")
    await db.asterisk_chats.update_one({"id": "guest123456"}, {"$set": {"expires_at": datetime.now(timezone.utc) - timedelta(days=1)}})
    check(await cl.purge_expired() == 1, "expired chats erased")
    await cl.adm_delete(sid, {"email": "boss@x", "role": "superadmin"})
    check(await db.asterisk_chats.find_one({"id": sid}) is None and AUD[-1][0] == "ASTERISK_CHAT_ERASED", "erasure on request")

    print("-- manage: notes, status, email, bulk delete --")
    SA = {"email": "boss@oakbridge.in", "role": "superadmin", "name": "Boss"}
    for i in range(5):
        await cl.record(f"bulk{i:08d}", None, f"question {i} about Pune", "answer")
    await db.asterisk_chats.update_one({"id": "bulk00000000"}, {"$set": {"last_at": (datetime.now(timezone.utc) - timedelta(days=120)).isoformat()}})
    r = await cl.adm_note("bulk00000001", cl.NoteBody(text="  Customer called back, sorted  "), SA)
    c = await db.asterisk_chats.find_one({"id": "bulk00000001"})
    check(c["notes"][0]["text"] == "Customer called back, sorted" and c["notes"][0]["by"] == "boss@oakbridge.in"
          and c["turns"][0]["q"] == "question 1 about Pune", "internal note added; the conversation itself untouched")
    await cl.adm_status("bulk00000001", cl.StatusBody(status="follow_up"), SA)
    lst = await cl.adm_list(q="", flag="", status="follow_up", page=1, per=30)
    check(lst["total"] == 1 and lst["rows"][0]["status"] == "follow_up" and lst["rows"][0]["notes"] == 1, "status + filter by it; note count on the row")
    check((await cl.adm_list(q="", flag="", status="new", page=1, per=30))["total"] == 4, "'new' = never given a status")
    try:
        await cl.adm_status("bulk00000001", cl.StatusBody(status="closed"), SA)
        check(False, "bad status")
    except HTTPException as e:
        check(e.status_code == 400, "unknown status refused")
    for bad in ("not an email", "a@b.com, c@d.com", "x@y"):
        try:
            await cl.adm_email("bulk00000001", cl.EmailBody(to=bad), SA)
            check(False, "bad address refused")
        except HTTPException as e:
            check(e.status_code == 400, f"bad address refused ({bad})")
    await cl.record("bulk00000001", None, "<script>alert(1)</script>", "ok")
    await cl.adm_email("bulk00000001", cl.EmailBody(to="colleague@oakbridge.in"), SA)
    m = SENT[-1]
    check(m["to"] == "colleague@oakbridge.in" and "question 1 about Pune" in m["html"] and "Customer called back" in m["html"]
          and "<script>" not in m["html"] and AUD[-1][0] == "ASTERISK_CHAT_EMAILED" and AUD[-1][1]["to"] == "colleague@oakbridge.in",
          "transcript + notes emailed, escaped, logged with the address")
    n = (await cl.adm_bulk_delete(cl.BulkDeleteBody(older_than_days=90, dry_run=True), SA))["count"]
    check(n == 1 and await db.asterisk_chats.find_one({"id": "bulk00000000"}), "dry run counts, deletes nothing")
    check((await cl.adm_bulk_delete(cl.BulkDeleteBody(older_than_days=90), SA))["deleted"] == 1, "older than 90 days")
    check((await cl.adm_bulk_delete(cl.BulkDeleteBody(ids=["bulk00000002", "bad id!"]), SA))["deleted"] == 1, "ticked ones (bad ids ignored)")
    n = (await cl.adm_bulk_delete(cl.BulkDeleteBody(all_shown=True, q="Pune", status="new", dry_run=True), SA))["count"]
    check(n == 2, f"'all shown' uses the list's own filters ({n})")
    check((await cl.adm_bulk_delete(cl.BulkDeleteBody(all_shown=True, q="Pune", status="new"), SA))["deleted"] == 2
          and await db.asterisk_chats.find_one({"id": "bulk00000001"}), "...and deletes exactly those (the follow-up one stays)")
    check(AUD[-1][0] == "ASTERISK_CHATS_BULK_ERASED" and AUD[-1][1]["deleted"] == 2, "bulk deletes audited")
    try:
        await cl.adm_bulk_delete(cl.BulkDeleteBody(), SA)
        check(False, "nothing chosen")
    except HTTPException as e:
        check(e.status_code == 400, "nothing chosen -> refused")
    src = open(os.path.join(os.path.dirname(HERE), "chat_log.py"), encoding="utf-8").read()
    check("async def adm_bulk_delete(body: BulkDeleteBody, user: dict = Depends(require_superadmin)):" in src, "bulk delete: super admins only")

    print("-- guest order help --")
    src = open(os.path.join(os.path.dirname(HERE), "features.py"), encoding="utf-8").read()
    chunk = src[src.index('_ORDER_NO_RE = re.compile'):src.index("async def _user_orders_context")]
    chunk += src[src.index("def _one_order_line"):src.index('"""The reply given to anything that is not a question about Oakbridge.')]
    ns = {"re": re, "db": db, "Optional": Optional, "ChatRequest": object}
    exec(compile(chunk, "features.py", "exec"), ns)
    await db.orders.insert_one({"id": "o1", "order_number": "OAK-261207-D56FD0", "email": "Guest@Mail.com", "status": "shipped",
                                "payment_status": "paid", "total": 716, "items": [{"title": "Drafting", "quantity": 1}],
                                "tracking_id": "Z5002759387", "courier": "DTDC", "address": "SECRET STREET", "phone": "9999999999",
                                "created_at": "2026-12-07T10:00:00"})
    P = lambda **k: types.SimpleNamespace(**{"message": "", "order_ref": None, "order_token": None, **k})
    ctx, seen = await ns["_guest_order_context"](P(message="where is oak 261207 d56fd0? guest@mail.com"))
    check(seen == "OAK-261207-D56FD0" and "status=shipped" in ctx and "Z5002759387" in ctx, "number + matching email: status and tracking")
    check("SECRET" not in ctx and "9999999999" not in ctx, "address and phone never given to the model")
    ctx, seen = await ns["_guest_order_context"](P(message="OAK-261207-D56FD0 other@mail.com"))
    check(seen is None and "status=" not in ctx and "don't match" in ctx, "wrong email: nothing shown")
    ctx, seen = await ns["_guest_order_context"](P(message="where is OAK-261207-D56FD0"))
    check(seen is None and "status=" not in ctx and "email address" in ctx, "number only: asks for the email")
    ctx, seen = await ns["_guest_order_context"](P(message="hi", order_ref="OAK-261207-D56FD0", order_token=cl.order_token("o1")))
    check(seen == "OAK-261207-D56FD0" and "status=shipped" in ctx, "from the order email link: shown")
    ctx, seen = await ns["_guest_order_context"](P(message="hi", order_ref="OAK-261207-D56FD0", order_token="forged" * 4))
    check(seen is None and "status=" not in ctx, "forged link token: nothing shown")


asyncio.run(run())
print(f"\n{failed} FAILED" if failed else "\nALL PASSED")
sys.exit(1 if failed else 0)
