"""Asterisk for Admin (admin_assistant_core + admin_assistant.py), Dec 2026.
Read-only searches on the fake DB; the model is a stub. Checks that the model
only ever CHOOSES a search, never sees the results, and can't invent one.
Run: python backend/tests/test_admin_assistant.py"""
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
                    setattr(self, kk, v)
        self.__dict__.update(k)


def _mod(name, **attrs):
    m = types.ModuleType(name)
    m.__dict__.update(attrs)
    sys.modules[name] = m
    return m


db, AUD, LLM_CALLS, LLM_REPLY = DB(), [], [], {"text": ""}


async def _audit(db_, action, **k):
    AUD.append((action, k.get("meta")))


class LLMError(Exception):
    pass


async def _chat(system, messages, temperature=0.4):
    LLM_CALLS.append((system, messages))
    return LLM_REPLY["text"]

_mod("fastapi", APIRouter=_Router, HTTPException=HTTPException, Depends=lambda *a, **k: None)
_mod("pydantic", BaseModel=BaseModel)
_mod("audit", audit_log=_audit)
_mod("extensions", db=db, require_admin=None, require_superadmin=None)
_mod("llm", chat=_chat, LLMError=LLMError)
import admin_assistant_core as core  # noqa: E402
import admin_assistant as aa  # noqa: E402

print("-- core --")
check(core.pre_route("where is oak 261207 d56fd0") == {"tool": "order_detail", "args": {"order_number": "OAK-261207-D56FD0"}},
      "an order number goes straight to that order (no AI call)")
check(core.parse_plan('Sure! {"tool":"sales","args":{"period":"week"}}')["tool"] == "sales", "JSON pulled out of the reply")
check(core.parse_plan("I think you want sales")["tool"] == "none", "no JSON → polite 'didn't understand'")
try:
    core.clean_args("delete_orders", {})
    check(False, "invented search refused")
except ValueError:
    check(True, "invented search refused")
a = core.clean_args("find_orders", {"q": "Suresh", "status": "DROP TABLE", "payment": "unpaid", "period": "week", "sql": "x"})
check(a == {"q": "Suresh", "status": "", "payment": "pending", "period": "week"}, "only known arguments, only allowed values")
check(core.clean_args("low_stock", {"threshold": 10 ** 9}) == {"threshold": 100} and core.clean_args("sales", {"period": "forever"}) == {"period": "today"},
      "numbers bounded, unknown periods default")
s, e = core.period_range("last_month", datetime(2026, 12, 7).date())
check((s, e) == ("2026-11-01", "2026-12-01"), "last month")


def B(**k):
    return aa.AskBody(**{"history": [], **k})


async def run():
    now = datetime.now(timezone.utc)
    await db.orders.insert_one({"id": "o1", "order_number": "OAK-261207-D56FD0", "full_name": "Suresh Kumar Sharma", "email": "suresh@x.com",
                                "phone": "9820096638", "address_line1": "1101 Astoria", "city": "Thane", "state": "MH", "pincode": "400604",
                                "status": "confirmed", "payment_status": "paid", "total": 3231, "created_at": now.isoformat(),
                                "items": [{"title": "Law & Laughter - Collector's Edition", "quantity": 2, "price": 1756}]})
    await db.orders.insert_one({"id": "o2", "order_number": "OAK-261201-AAAAAA", "full_name": "Neha Dhuru", "email": "neha@x.com",
                                "phone": "9869482318", "status": "pending", "payment_status": "pending", "total": 495,
                                "created_at": (now - timedelta(days=2)).isoformat(), "items": [{"title": "Court Jester", "quantity": 1}]})
    await db.books.insert_one({"id": "b1", "title": "Court Jester", "isbn": "9789395764698", "stock": 40, "wh_stock": 3, "price": 396})
    await db.books.insert_one({"id": "b2", "title": "Fun-in-Law", "isbn": "9788198661166", "stock": 208, "wh_stock": 208, "price": 476})
    await db.users.insert_one({"id": "u1", "name": "Suresh Kumar Sharma", "email": "suresh@x.com"})
    SA = {"email": "boss@x", "role": "superadmin"}

    print("-- searches --")
    LLM_REPLY["text"] = '{"tool": "find_orders", "args": {"q": "suresh"}}'
    r = await aa.ask(B(message="orders from Suresh"), SA)
    check(r["tool"] == "find_orders" and [o["order_number"] for o in r["result"]["rows"]] == ["OAK-261207-D56FD0"], "orders by customer name")
    check("1 order matching" in r["reply"], f"summary written from the rows: {r['reply']}")
    sent = str(LLM_CALLS[-1][1])
    check("9820096638" not in sent and "Astoria" not in sent and "3231" not in sent, "results never sent to the AI")
    check(AUD[-1] == ("ADMIN_ASSISTANT_SEARCH", {"tool": "find_orders", "args": {"q": "suresh", "status": "", "payment": "", "period": ""}}),
          "search audited")
    LLM_REPLY["text"] = '{"tool": "find_orders", "args": {"payment": "unpaid", "period": "week"}}'
    r = await aa.ask(B(message="unpaid orders this week"), SA)
    check([o["order_number"] for o in r["result"]["rows"]] == ["OAK-261201-AAAAAA"], "unpaid this week")
    LLM_REPLY["text"] = '{"tool": "find_orders", "args": {"status": "unshipped"}}'
    r = await aa.ask(B(message="paid but not shipped"), SA)
    check([o["order_number"] for o in r["result"]["rows"]] == ["OAK-261207-D56FD0"], "paid, not shipped")
    n = len(LLM_CALLS)
    r = await aa.ask(B(message="OAK-261207-D56FD0"), SA)
    check(len(LLM_CALLS) == n and r["result"]["order"]["city"] == "Thane" and "₹3,231" in r["reply"], "order detail without the AI")
    LLM_REPLY["text"] = '{"tool": "book_stock", "args": {"q": "court jester"}}'
    r = await aa.ask(B(message="how many court jester left"), SA)
    check(r["result"]["rows"][0]["wh_stock"] == 3 and "3 on the shelf" in r["reply"], "book stock")
    LLM_REPLY["text"] = '{"tool": "low_stock", "args": {}}'
    r = await aa.ask(B(message="low stock"), SA)
    check([b["title"] for b in r["result"]["rows"]] == ["Court Jester"], "low stock")
    LLM_REPLY["text"] = '{"tool": "customer", "args": {"q": "suresh@x.com"}}'
    r = await aa.ask(B(message="who is suresh@x.com"), SA)
    c = r["result"]["rows"][0]
    check(c["orders"] == 1 and c["spent"] == 3231 and c["account"] is True, "customer summary")
    LLM_REPLY["text"] = '{"tool": "sales", "args": {"period": "week"}}'
    r = await aa.ask(B(message="sales this week"), SA)
    check(r["result"]["sales"]["orders"] == 1 and r["result"]["sales"]["revenue"] == 3231 and r["result"]["sales"]["top"][0]["qty"] == 2,
          "sales: paid only, top books")

    print("-- refusals --")
    LLM_REPLY["text"] = '{"tool": "none", "say": "I can only look things up — cancel it from the order in Admin."}'
    r = await aa.ask(B(message="cancel order OAK-261201-AAAAAA and refund him"), SA)
    check(r["tool"] is None and "only look" in r["reply"], "change requests politely refused (read-only)")
    LLM_REPLY["text"] = '{"tool": "drop_db", "args": {}}'
    r = await aa.ask(B(message="x"), SA)
    check(r["tool"] is None and r["result"] is None, "a made-up search is never run")
    LLM_REPLY["text"] = '{"tool": "order_detail", "args": {}}'
    r = await aa.ask(B(message="show me that order"), SA)
    check(r["tool"] is None and "order number" in r["reply"], "missing argument → asks for it")
    src = open(os.path.join(os.path.dirname(HERE), "admin_assistant.py"), encoding="utf-8").read()
    check("async def ask(body: AskBody, user: dict = Depends(require_superadmin)):" in src, "endpoint is super admin only")
    check("insert_one" not in src and "update_one" not in src and "delete" not in src.replace("deleted", ""), "nothing is written or saved (only the audit line)")


asyncio.run(run())
print(f"\n{failed} FAILED" if failed else "\nALL PASSED")
sys.exit(1 if failed else 0)
