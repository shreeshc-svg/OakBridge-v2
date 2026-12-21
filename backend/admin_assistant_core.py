"""Asterisk for Admin — the rules, no database (Dec 2026).

Read-only, super admins only, nothing saved. The model's ONLY job is to pick
one search from TOOLS and fill in its arguments as JSON. It never sees the
database and never runs anything: the server checks the tool name against this
list, cleans every argument here (clean_args), runs the search itself, and
writes the answer from the rows with a fixed template (summary) — so an amount,
a stock figure or an order number on screen always comes from the database,
never from the model. (CLAUDE.md G6: the LLM is untrusted; deterministic code
enforces the rules.)
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta
from typing import Optional

ORDER_STATUSES = ("pending", "confirmed", "processing", "shipped", "delivered", "cancelled", "bounced")
PAYMENT = ("paid", "pending", "failed")
PERIODS = ("today", "yesterday", "week", "month", "last_month", "year")

TOOLS = {
    "find_orders": {"about": "Search orders. q = order number, customer name, email, phone or book title (any part). "
                             "Filters: status, payment, period. Use for 'orders from X', 'unpaid orders this week', 'orders not shipped'.",
                    "args": {"q": "text, optional", "status": f"one of {', '.join(ORDER_STATUSES)}, or 'unshipped', optional",
                             "payment": f"one of {', '.join(PAYMENT)}, optional", "period": f"one of {', '.join(PERIODS)}, optional"}},
    "order_detail": {"about": "One order in full: items, payment, status, tracking, address. Needs the order number.",
                     "args": {"order_number": "like OAK-261207-D56FD0"}},
    "book_stock": {"about": "Stock of a book: website stock and warehouse shelf count, price. q = title, author or ISBN.",
                   "args": {"q": "text"}},
    "low_stock": {"about": "Books running out: shelf count at or below a threshold (default 5), and below zero.",
                  "args": {"threshold": "number, optional"}},
    "customer": {"about": "A customer: their orders, total spent, last order, marketing consent. q = name, email or phone.",
                 "args": {"q": "text"}},
    "sales": {"about": "Sales for a period: paid orders, revenue, average order, top books.",
              "args": {"period": f"one of {', '.join(PERIODS)} (default today)"}},
    "oos_late": {"about": "OOS (operations): late and due-today tasks and book stages, with who has them.", "args": {}},
}

PLANNER = (
    "You are Asterisk for Admin, the Oakbridge Publishing back-office assistant for super admins. "
    "You can ONLY look things up, never change anything. Pick exactly ONE search from this list and reply with JSON only, "
    'no other text: {"tool": "<name>", "args": {...}}. If nothing fits (a greeting, a request to change, refund, cancel or '
    'delete something, or anything not about Oakbridge operations), reply {"tool": "none", "say": "<one short sentence>"} — '
    "for changes, say they're done from the Open link on the order/book in Admin.\n\nSEARCHES:\n"
    + "\n".join(f"- {k}: {v['about']} Args: {json.dumps(v['args'])}" for k, v in TOOLS.items())
    + "\n\nToday is {today}. Order numbers look like OAK-261207-D56FD0."
)

ORDER_NO_RE = re.compile(r"\bOAK[\s\-_]*\d{6}[\s\-_]*[0-9A-Z]{6}\b", re.I)


def order_number(s: str) -> Optional[str]:
    m = ORDER_NO_RE.search(s or "")
    if not m:
        return None
    n = re.sub(r"[^A-Z0-9]", "", m.group(0).upper())
    return f"{n[:3]}-{n[3:9]}-{n[9:]}"


_CHANGE_WORDS = re.compile(r"\b(cancel|refund|delete|remove|change|update|edit|mark|ship|send|resend|email|approve|set)\b", re.I)


def pre_route(message: str) -> Optional[dict]:
    """Obvious requests answered without the model at all: a bare order
    number shows that order. Not when the message asks for a change — that
    goes to the model, which explains changes are made in Admin."""
    n = order_number(message)
    if n and len((message or "").split()) <= 8 and not _CHANGE_WORDS.search(message or ""):
        return {"tool": "order_detail", "args": {"order_number": n}}
    return None


def parse_plan(text: str) -> dict:
    """The model's JSON, or a polite "didn't understand". Never trusted:
    clean_args runs next."""
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return {"tool": "none", "say": "Sorry, I didn't understand — try e.g. “unpaid orders this week” or “stock of Court Jester”."}
    try:
        plan = json.loads(m.group(0))
    except ValueError:
        return {"tool": "none", "say": "Sorry, I didn't understand — try rephrasing."}
    if not isinstance(plan, dict):
        return {"tool": "none", "say": "Sorry, I didn't understand — try rephrasing."}
    return plan


def _text(v, n=80) -> str:
    return " ".join(str(v or "").split())[:n]


def clean_args(tool: str, args) -> dict:
    """Only known arguments, of the right kind; anything else is dropped.
    Raises ValueError for an unknown tool or a missing required value."""
    if tool not in TOOLS:
        raise ValueError("unknown search")
    a = args if isinstance(args, dict) else {}
    if tool == "find_orders":
        out = {"q": _text(a.get("q"))}
        st = str(a.get("status") or "").lower()
        out["status"] = st if st in ORDER_STATUSES or st == "unshipped" else ""
        pay = str(a.get("payment") or "").lower()
        out["payment"] = {"unpaid": "pending"}.get(pay, pay) if pay in PAYMENT + ("unpaid",) else ""
        per = str(a.get("period") or "").lower()
        out["period"] = per if per in PERIODS else ""
        return out
    if tool == "order_detail":
        n = order_number(str(a.get("order_number") or ""))
        if not n:
            raise ValueError("Which order? Give the order number (OAK-…).")
        return {"order_number": n}
    if tool in ("book_stock", "customer"):
        q = _text(a.get("q"))
        if len(q) < 2:
            raise ValueError("Search for what? Give a name, title, email or number.")
        return {"q": q}
    if tool == "low_stock":
        try:
            t = int(a.get("threshold") or 5)
        except (TypeError, ValueError):
            t = 5
        return {"threshold": max(0, min(t, 100))}
    if tool == "sales":
        per = str(a.get("period") or "today").lower()
        return {"period": per if per in PERIODS else "today"}
    return {}


def period_range(period: str, today: date) -> tuple[Optional[str], Optional[str]]:
    """[start, end) as ISO dates for a period, India time."""
    if period == "today":
        return today.isoformat(), (today + timedelta(days=1)).isoformat()
    if period == "yesterday":
        return (today - timedelta(days=1)).isoformat(), today.isoformat()
    if period == "week":
        return (today - timedelta(days=6)).isoformat(), (today + timedelta(days=1)).isoformat()
    if period == "month":
        return today.replace(day=1).isoformat(), (today + timedelta(days=1)).isoformat()
    if period == "last_month":
        first = today.replace(day=1)
        prev = (first - timedelta(days=1)).replace(day=1)
        return prev.isoformat(), first.isoformat()
    if period == "year":
        return today.replace(month=1, day=1).isoformat(), (today + timedelta(days=1)).isoformat()
    return None, None


PERIOD_LABEL = {"today": "today", "yesterday": "yesterday", "week": "in the last 7 days", "month": "this month",
                "last_month": "last month", "year": "this year", "": ""}


def inr(v) -> str:
    try:
        return f"₹{float(v):,.0f}"
    except (TypeError, ValueError):
        return "₹0"


def summary(tool: str, args: dict, result: dict) -> str:
    """The sentence above the results — written from the rows, not by the model."""
    rows = result.get("rows") or []
    if tool == "find_orders":
        bits = [b for b in (args.get("status"), {"pending": "unpaid"}.get(args.get("payment"), args.get("payment")),
                            PERIOD_LABEL.get(args.get("period") or "")) if b]
        what = f"{result.get('total', len(rows))} order{'s' if result.get('total', len(rows)) != 1 else ''}"
        return f"{what}{' matching “' + args['q'] + '”' if args.get('q') else ''}{' — ' + ', '.join(bits) if bits else ''}." + \
            (f" Showing the latest {len(rows)}." if result.get("total", 0) > len(rows) else "")
    if tool == "order_detail":
        o = result.get("order")
        if not o:
            return f"No order {args['order_number']}."
        return (f"{o['order_number']}: {o.get('status')}, payment {o.get('payment_status')}, {inr(o.get('total'))}"
                + (f", {o.get('courier') or 'courier'} AWB {o['tracking_id']}" if o.get("tracking_id") else "") + ".")
    if tool == "book_stock":
        if not rows:
            return f"No book matching “{args['q']}”."
        b = rows[0]
        shelf = "not counted" if b.get("wh_stock") is None else f"{b['wh_stock']} on the shelf"
        more = f" (+{len(rows) - 1} more match{'es' if len(rows) > 2 else ''})" if len(rows) > 1 else ""
        return f"{b['title']}: {shelf}, {b.get('stock', 0)} available online{more}."
    if tool == "low_stock":
        neg = sum(1 for r in rows if (r.get("wh_stock") or 0) < 0)
        return f"{len(rows)} book{'s' if len(rows) != 1 else ''} at or below {args['threshold']} on the shelf" + (f", {neg} below zero" if neg else "") + "."
    if tool == "customer":
        if not rows:
            return f"No customer matching “{args['q']}”."
        c = rows[0]
        return f"{c.get('name') or c.get('email')}: {c['orders']} order{'s' if c['orders'] != 1 else ''}, {inr(c['spent'])} spent" + \
            (f", last on {c['last_order'][:10]}" if c.get("last_order") else "") + (f" (+{len(rows) - 1} more matches)" if len(rows) > 1 else "") + "."
    if tool == "sales":
        s = result.get("sales") or {}
        return (f"{PERIOD_LABEL.get(args['period'], args['period']).capitalize()}: {s.get('orders', 0)} paid order"
                f"{'s' if s.get('orders', 0) != 1 else ''}, {inr(s.get('revenue'))} revenue"
                + (f", average {inr(s.get('average'))}" if s.get("orders") else "") + ".")
    if tool == "oos_late":
        late = sum(1 for r in rows if r.get("urgency") == "overdue")
        return f"{late} late and {len(rows) - late} due today in OOS." if rows else "Nothing late or due today in OOS."
    return ""


# ------------------------------------------------- create a campaign (Dec 2026) ---
# "Create a campaign …" opens the campaign steps in the panel (assistant_campaign.py):
# deterministic, no model — the admin then ticks the lists, sees the price and
# creates a DRAFT. The model only ever drafts the name / subject / preview line.
_CAMPAIGN_ASK = re.compile(
    r"\b(create|make|new|start|draft|set\s*up|build|prepare|write)\b[^.?!]{0,60}\bcampaign\b", re.I)


def wants_campaign(message: str) -> bool:
    return bool(_CAMPAIGN_ASK.search(message or ""))


SUGGEST = (
    "You write marketing email copy for Oakbridge Publishing, an Indian publisher of law, tax and academic books "
    "that also runs Oakbridge Academy workshops. From the admin's request, draft a campaign. Reply with JSON only: "
    '{"name": "<internal campaign name, max 80 chars>", "subject": "<email subject, max 90 chars>", '
    '"preheader": "<preview line shown after the subject, max 110 chars>"}. '
    "Plain, specific, no emojis, no ALL CAPS, no invented facts, prices or dates — only what the request says. "
    "For WhatsApp, subject and preheader are empty strings."
)


def clean_suggestion(text: str, topic: str, channel: str) -> dict:
    """The model's draft, cut to size; anything missing falls back to the
    admin's own words. Never trusted beyond being text in a form they edit."""
    out = {"name": "", "subject": "", "preheader": ""}
    m = re.search(r"\{.*\}", text or "", re.S)
    if m:
        try:
            d = json.loads(m.group(0))
            if isinstance(d, dict):
                out = {"name": _text(d.get("name"), 80), "subject": _text(d.get("subject"), 90), "preheader": _text(d.get("preheader"), 110)}
        except ValueError:
            pass
    if not out["name"]:
        t = re.sub(_CAMPAIGN_ASK, "", topic or "").strip(" .,:-")
        t = re.sub(r"^(for|about|on)\s+(the\s+)?", "", t, flags=re.I) or "New campaign"
        out["name"] = _text(t[:1].upper() + t[1:], 80)
    if channel != "email":
        out["subject"] = out["preheader"] = ""
    return out
