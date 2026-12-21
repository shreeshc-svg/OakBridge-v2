"""Asterisk for Admin — POST /api/admin/assistant (Dec 2026).

Super admins only (require_superadmin, and the /api/admin/assistant path is in
no section, so require_admin fails closed for everyone else too). Read-only —
except "create a campaign", which makes a DRAFT (assistant_campaign.py) and
never sends.
Conversations are NOT saved; each search is written to the audit log (who
looked up what — it's access to customers' personal data).

The model only chooses a search (admin_assistant_core.TOOLS); this file runs
it. Results go straight to the screen and are never sent to the model — so a
customer's phone, email or address never leaves our server for the AI
provider, and every number shown is the database's.
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, time, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

import admin_assistant_core as core
from audit import audit_log
from extensions import db, require_admin, require_superadmin

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/admin/assistant", tags=["admin-assistant"], dependencies=[Depends(require_admin)])
IST = timezone(timedelta(hours=5, minutes=30))
LIST_MAX = 15


def _today() -> date:
    return datetime.now(IST).date()


def _utc(d: Optional[str]) -> Optional[str]:
    """India-time midnight of an ISO date, as the UTC ISO string orders are stored in."""
    if not d:
        return None
    return datetime.combine(date.fromisoformat(d), time(0, 0), IST).astimezone(timezone.utc).isoformat()


def _rx(q: str) -> dict:
    return {"$regex": re.escape(q), "$options": "i"}


ORDER_LIST = {"_id": 0, "id": 1, "order_number": 1, "created_at": 1, "full_name": 1, "email": 1, "phone": 1, "status": 1,
              "payment_status": 1, "total": 1, "items": 1, "tracking_id": 1, "courier": 1, "pod": 1}


def _order_row(o: dict) -> dict:
    return {**{k: o.get(k) for k in ("id", "order_number", "created_at", "full_name", "email", "phone", "status", "payment_status",
                                     "total", "tracking_id", "courier", "pod")},
            "items": [{"title": i.get("title", ""), "qty": i.get("quantity", 1)} for i in (o.get("items") or [])[:6]]}


# ------------------------------------------------------------------- searches ---
async def find_orders(a: dict) -> dict:
    q: dict = {}
    clauses = []
    if a["q"]:
        digits = re.sub(r"\D", "", a["q"])
        ors = [{"order_number": _rx(a["q"])}, {"full_name": _rx(a["q"])}, {"email": _rx(a["q"])}, {"items.title": _rx(a["q"])}]
        if len(digits) >= 6:
            ors.append({"phone": {"$regex": digits[-10:]}})
        clauses.append({"$or": ors})
    if a["status"] == "unshipped":
        q["status"] = {"$in": ["pending", "confirmed", "processing"]}
        q["payment_status"] = "paid"
    elif a["status"]:
        q["status"] = a["status"]
    if a["payment"]:
        q["payment_status"] = a["payment"]
    if a["period"]:
        start, end = core.period_range(a["period"], _today())
        q["created_at"] = {"$gte": _utc(start), "$lt": _utc(end)}
    if clauses:
        q["$and"] = clauses
    q["archived"] = {"$ne": True}
    total = await db.orders.count_documents(q)
    rows = await db.orders.find(q, ORDER_LIST).sort("created_at", -1).limit(LIST_MAX).to_list(LIST_MAX)
    return {"kind": "orders", "total": total, "rows": [_order_row(o) for o in rows]}


async def order_detail(a: dict) -> dict:
    o = await db.orders.find_one({"order_number": a["order_number"]}, {"_id": 0, "rzp_order_id": 0, "rzp_payment_id": 0, "attribution": 0})
    if not o:
        return {"kind": "order", "order": None}
    keep = ("id", "order_number", "created_at", "paid_at", "full_name", "email", "phone", "address_line1", "address_line2", "city",
            "state", "pincode", "status", "payment_status", "subtotal", "shipping", "discount", "coupon_code", "total", "tracking_id",
            "courier", "pod", "dispatch_from", "dispatch_to", "deliver_elsewhere", "delivery_name", "delivery_city", "gift_recipient", "notes")
    out = {k: o.get(k) for k in keep}
    out["items"] = [{"title": i.get("title", ""), "qty": i.get("quantity", 1), "price": i.get("price")} for i in o.get("items") or []]
    return {"kind": "order", "order": out}


BOOK_FIELDS = {"_id": 0, "id": 1, "title": 1, "isbn": 1, "author": 1, "stock": 1, "wh_stock": 1, "price": 1, "original_price": 1,
               "enabled": 1, "product_type": 1, "coming_soon": 1, "pod": 1, "binding": 1}


async def book_stock(a: dict) -> dict:
    q = a["q"]
    ors = [{"title": _rx(q)}, {"author": _rx(q)}, {"isbn": _rx(q)}]
    digits = re.sub(r"[^0-9X]", "", q.upper())
    if len(digits) >= 10:
        ors.append({"isbn": {"$regex": "[^0-9Xx]*".join(re.escape(ch) for ch in digits)}})
    rows = await db.books.find({"$or": ors, "product_type": {"$ne": "hamper"}}, BOOK_FIELDS).limit(8).to_list(8)
    return {"kind": "books", "rows": rows}


async def low_stock(a: dict) -> dict:
    rows = await db.books.find({"wh_stock": {"$ne": None, "$lte": a["threshold"]}, "coming_soon": {"$ne": True}, "pod": {"$ne": True},
                                "product_type": {"$nin": ["hamper", "pack"]}, "enabled": {"$ne": False}}, BOOK_FIELDS) \
        .sort("wh_stock", 1).limit(40).to_list(40)
    return {"kind": "books", "rows": rows}


async def customer(a: dict) -> dict:
    q = a["q"]
    digits = re.sub(r"\D", "", q)
    uq = [{"name": _rx(q)}, {"email": _rx(q)}]
    oq = [{"full_name": _rx(q)}, {"email": _rx(q)}]
    if len(digits) >= 6:
        uq.append({"phone": {"$regex": digits[-10:]}})
        oq.append({"phone": {"$regex": digits[-10:]}})
    people: dict = {}
    async for u in db.users.find({"$or": uq}, {"_id": 0, "id": 1, "name": 1, "email": 1, "phone": 1, "created_at": 1}).limit(10):
        if u.get("email"):
            people[u["email"].lower()] = {"name": u.get("name", ""), "email": u["email"], "phone": u.get("phone", ""), "account": True,
                                          "since": u.get("created_at")}
    async for o in db.orders.find({"$or": oq}, {"_id": 0, "full_name": 1, "email": 1, "phone": 1}).limit(50):
        e = (o.get("email") or "").lower()
        if e and e not in people:
            people[e] = {"name": o.get("full_name", ""), "email": o["email"], "phone": o.get("phone", ""), "account": False, "since": None}
    rows = []
    for e, p in list(people.items())[:5]:
        orders = await db.orders.find({"email": {"$regex": f"^{re.escape(e)}$", "$options": "i"}}, ORDER_LIST).sort("created_at", -1).to_list(50)
        paid = [o for o in orders if o.get("payment_status") == "paid"]
        mk = await db.mk_contacts.find_one({"email_norm": e}, {"_id": 0, "email_consent.status": 1, "email_consent": 1})
        rows.append({**p, "orders": len(paid), "unpaid": len(orders) - len(paid), "spent": round(sum(float(o.get("total") or 0) for o in paid), 2),
                     "last_order": orders[0]["created_at"] if orders else None,
                     "marketing": ((mk or {}).get("email_consent") or {}).get("status") or "—",
                     "recent": [_order_row(o) for o in orders[:5]]})
    rows.sort(key=lambda r: -r["orders"])
    return {"kind": "customers", "rows": rows}


async def sales(a: dict) -> dict:
    start, end = core.period_range(a["period"], _today())
    orders = await db.orders.find({"payment_status": "paid", "created_at": {"$gte": _utc(start), "$lt": _utc(end)}},
                                  {"_id": 0, "total": 1, "items": 1}).to_list(5000)
    revenue = round(sum(float(o.get("total") or 0) for o in orders), 2)
    books: dict = {}
    for o in orders:
        for i in o.get("items") or []:
            t = i.get("title") or "?"
            books[t] = books.get(t, 0) + int(i.get("quantity") or 1)
    top = [{"title": t, "qty": n} for t, n in sorted(books.items(), key=lambda x: -x[1])[:8]]
    return {"kind": "sales", "sales": {"orders": len(orders), "revenue": revenue, "average": round(revenue / len(orders), 2) if orders else 0,
                                       "from": start, "to": end, "top": top}, "rows": top}


async def oos_late(a: dict) -> dict:
    """Everyone's late and due-today OOS work (stages, tasks, dispatch) — the
    same rows the 10 am mail is built from."""
    try:
        import hrm
        import oos
        everyone = type("Everyone", (), {})()
        everyone.people, everyone.me, everyone.sa, everyone.access = await hrm._people(), None, True, None
        everyone.settings = await oos._settings()
        everyone.can = lambda *x, **k: True
        rows = [r for r in (await oos._task_rows(everyone, "all"))["tasks"] if r["urgency"] in ("overdue", "today")]
        return {"kind": "tasks", "rows": [{k: r.get(k) for k in ("kind", "id", "title", "stage_label", "assignee", "due", "urgency", "late_days")}
                                          for r in rows][:40]}
    except Exception:  # noqa: BLE001
        log.exception("admin assistant: OOS lookup failed")
        return {"kind": "tasks", "rows": []}


RUN = {"find_orders": find_orders, "order_detail": order_detail, "book_stock": book_stock, "low_stock": low_stock,
       "customer": customer, "sales": sales, "oos_late": oos_late}


# ------------------------------------------------------------------- endpoint ---
class Turn(BaseModel):
    role: str
    content: str


class AskBody(BaseModel):
    message: str
    history: List[Turn] = []


async def _plan(message: str, history: list) -> dict:
    hit = core.pre_route(message)
    if hit:
        return hit
    from llm import LLMError, chat
    system = core.PLANNER.replace("{today}", _today().isoformat())
    msgs = [{"role": t.role if t.role in ("user", "assistant") else "user", "content": t.content[:500]} for t in history[-4:]]
    try:
        text = await chat(system, msgs + [{"role": "user", "content": message}], temperature=0)
    except LLMError:
        raise HTTPException(status_code=503, detail="Asterisk is unavailable right now — try again in a minute.")
    return core.parse_plan(text)


@router.post("")
async def ask(body: AskBody, user: dict = Depends(require_superadmin)):
    message = " ".join((body.message or "").split())[:500]
    if not message:
        raise HTTPException(status_code=400, detail="Ask something.")
    if core.wants_campaign(message):
        # "Create a campaign …": the steps run in the panel (assistant_campaign.py) —
        # pick channel, tick lists, see the price, create a draft. No model here.
        return {"reply": "Sure. Email or WhatsApp?", "tool": "campaign", "result": {"kind": "campaign_start", "topic": message}}
    plan = await _plan(message, body.history or [])
    tool = plan.get("tool")
    if tool == "none" or tool not in core.TOOLS:
        say = core._text(plan.get("say"), 300) if tool == "none" else "Sorry, I can't do that — I can only look things up."
        return {"reply": say or "I can look up orders, customers, stock, sales and OOS tasks.", "tool": None, "result": None}
    try:
        args = core.clean_args(tool, plan.get("args"))
    except ValueError as e:
        return {"reply": str(e), "tool": None, "result": None}
    result = await RUN[tool](args)
    await audit_log(db, "ADMIN_ASSISTANT_SEARCH", email=user.get("email", ""), role=user.get("role", ""), meta={"tool": tool, "args": args})
    return {"reply": core.summary(tool, args, result), "tool": tool, "args": args, "result": result}
