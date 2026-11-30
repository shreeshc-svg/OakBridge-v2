"""Payment reminders for unpaid orders — the pure rules (Nov 2026).

growth.run_automations sends them; emailer.render_payment_nudge_html draws
them. Two reminders per unpaid order, both with the order's own one-click
payment link (/pay/<id>?t=…, payments.make_payment_token):

    #1  ~1 h after the order was placed   "your order is one step from done"
    #2  ~24 h after                       "still want it?"

Somebody whose payment FAILED already got the "payment didn't go through"
email at that moment (payments webhook, `failed_emails_sent`), so for them
#1 is skipped and only #2 goes.

URGENCY, BUT ONLY TRUE URGENCY
The store asked for emails that create FOMO. Every pressure line here is a
fact read from our own data at send time, or it is not said:
  * "Only 3 left in stock"          stock really is 1–5 (and nothing is
                                    reserved by an unpaid order, so it can
                                    really go)
  * "14 readers bought this in the last 30 days"   paid orders, ≥ 3
  * "Order today, delivered by Fri, 4 Dec"         the site's own delivery
                                    promise (settings.pdp_delivery)
  * "This link works until 7 Dec"   the token's real expiry
No invented countdowns, no "held for you" (nothing is held), no fake
"only 2 left". A made-up scarcity claim is a consumer-protection problem in
India and the quickest way to the spam folder — and a reader who catches one
stops believing the true ones.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Optional

STEP1_AFTER = timedelta(hours=1)
STEP2_AFTER = timedelta(hours=24)
WINDOW = timedelta(hours=72)          # older unpaid orders are left alone
MIN_GAP = timedelta(hours=12)         # between any two emails about one order
LOW_STOCK = 5
POPULAR_MIN = 3
IST = timedelta(hours=5, minutes=30)
CUTOFF_HOUR = 14                       # same rule as the book page (lib/delivery.js)
CLOSED_STATUSES = {"cancelled", "written_off", "refunded", "returned"}


def _dt(v) -> Optional[datetime]:
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def nudge_step(order: dict, now: datetime) -> Optional[int]:
    """1 or 2 when that reminder is due for this order now, else None."""
    if not order.get("email") or order.get("payment_status") in ("paid", "refunded"):
        return None
    if str(order.get("status") or "").lower() in CLOSED_STATUSES or order.get("written_off"):
        return None
    created = _dt(order.get("created_at"))
    if not created:
        return None
    age = now - created
    if age < STEP1_AFTER or age > WINDOW:
        return None
    # The last email about this order — our reminder #1, or a payment link
    # sent by hand from Admin → Orders. (A "skipped: …" marker isn't a date.)
    stamps = [d for d in (_dt(order.get("payment_nudge1_at")), _dt(order.get("payment_link_sent_at"))) if d]
    last = max(stamps) if stamps else None
    if not order.get("payment_nudge1_at") and not order.get("failed_emails_sent") and age < STEP2_AFTER:
        return 1
    if age >= STEP2_AFTER and not order.get("payment_nudge2_at"):
        if last and now - last < MIN_GAP:
            return None
        return 2
    return None


def parse_days(text: str) -> Optional[tuple]:
    m = re.search(r"(\d{1,2})\s*(?:[–—-]|to)\s*(\d{1,2})", str(text or ""), re.I) or re.search(r"(\d{1,2})", str(text or ""))
    if not m:
        return None
    a, b = int(m.group(1)), int(m.group(2) if m.lastindex and m.lastindex > 1 else m.group(1))
    return (a, b) if 0 < a <= b <= 30 else None


def delivered_by(text: str, now: datetime) -> Optional[datetime]:
    """The latest day of the site's delivery promise for an order paid now —
    the same rule as the book page: IST, no Sunday deliveries, after 2 pm
    counts from tomorrow. A calendar date (midnight UTC)."""
    days = parse_days(text)
    if not days:
        return None
    ist = now.astimezone(timezone.utc) + IST
    d = datetime(ist.year, ist.month, ist.day, tzinfo=timezone.utc)

    def add(x, n):
        while n > 0:
            x += timedelta(days=1)
            if x.weekday() != 6:
                n -= 1
        return x
    if ist.hour >= CUTOFF_HOUR or d.weekday() == 6:
        d = add(d, 1)
    return add(d, days[1])


def fmt_day(d: datetime) -> str:
    return d.strftime("%a, ") + str(d.day) + d.strftime(" %b")


def buyable(b: dict) -> bool:
    return (isinstance(b.get("stock"), (int, float)) and b["stock"] > 0) or bool(b.get("coming_soon")) or bool(b.get("pod"))


def nudge_facts(order: dict, books: dict, sold30: dict, delivery_text: str, now: datetime, link_days: int) -> dict:
    """Everything the email may claim, each one checked. `books` maps book id
    -> the live book (stock, coming_soon, pod); `sold30` maps book id -> copies
    sold in paid orders in the last 30 days."""
    items = []
    for it in order.get("items") or []:
        b = books.get(it.get("book_id")) or {}
        stock = b.get("stock") if isinstance(b.get("stock"), (int, float)) else None
        f = {"title": it.get("title") or b.get("title") or "", "author": it.get("author") or b.get("author") or "",
             "quantity": int(it.get("quantity") or 1), "price": it.get("price"), "book_id": it.get("book_id"),
             "cover": b.get("cover_image") or it.get("cover_image") or "",
             "available": buyable(b) if b else False, "low": None, "popular": None}
        if f["available"] and stock is not None and 0 < stock <= LOW_STOCK and not b.get("pod"):
            f["low"] = int(stock)
        n = int(sold30.get(it.get("book_id")) or 0)
        if n >= POPULAR_MIN:
            f["popular"] = n
        items.append(f)
    by = delivered_by(delivery_text, now)
    return {
        "items": items,
        "any_available": any(i["available"] for i in items),
        "low": min((i for i in items if i["low"]), key=lambda i: i["low"], default=None),
        "popular": max((i for i in items if i["popular"]), key=lambda i: i["popular"], default=None),
        "delivered_by": fmt_day(by) if by else "",
        "link_until": fmt_day(now + timedelta(days=link_days)),
    }


def _short(t: str, n: int = 48) -> str:
    t = " ".join(str(t or "").split())
    return t if len(t) <= n else t[: n - 1].rsplit(" ", 1)[0] + "…"


def nudge_subject(step: int, facts: dict, first_name: str, order_number: str) -> str:
    """The strongest TRUE line leads. Every branch names something real."""
    who = (first_name or "").strip() or "Reader"
    low, pop = facts.get("low"), facts.get("popular")
    first = next((i for i in facts.get("items") or [] if i["available"]), None)
    title = _short(first["title"]) if first else "your books"
    if step == 1:
        if low:
            return f"{who}, only {low['low']} left of {_short(low['title'])} — your order is one step away"
        if pop:
            return f"{who}, {pop['popular']} readers bought {_short(pop['title'])} this month — finish your order"
        return f"{who}, your order {order_number} is one step from done"
    if low:
        return f"Going fast: only {low['low']} left of {_short(low['title'])}, {who}"
    return f"Still want {title}, {who}? Your order is ready to finish"
