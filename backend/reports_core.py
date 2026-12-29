"""The four recurring reports — the arithmetic and the words, no I/O (Dec 2026).

DAYS ARE INDIA'S DAYS. Orders are stored in UTC; an order paid at 2 am on the
5th belongs to the 5th, and to the 4th if nobody converts it.

An order counts on the day the MONEY arrived (paid_at), the same rule as the
Dashboard's Revenue tile, so the two can't disagree. The website has no record
of refunds: a paid order that was later cancelled is therefore shown on its own
line, not quietly subtracted.
"""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
from typing import Optional

IST = timezone(timedelta(hours=5, minutes=30))
SEND_AT = time(9, 30)
MAX_CATCH_UP = 10      # days one daily report may cover (a long holiday)
KINDS = {
    "sales": "Website Sales Report",
    "initiatives": "New Initiatives Report",
    "upgrades": "Updates and Upgrade Report",
    "investment": "Digital Investment Report",
}
FIRST_MONTH = "2026-12"   # the reports started here: no drafts for the months before
MONTHLY = ("upgrades", "initiatives", "investment")
CHANGE_KIND = {"initiatives": "new", "upgrades": "upgrade"}
STATUSES = ("Live", "In progress", "Planned")
# Names only: an amount nobody has checked must never look like a figure.
COST_LINES = ("Meta (Facebook / Instagram) ads", "Render (server)", "Vercel (website hosting)", "MongoDB Atlas (database)",
              "AWS (images and bulk email)", "WhatsApp (Interakt plan and messages)", "Order emails (Resend) and SMS", "Domains and mailboxes", "AI tools")


def ist_day(stamp) -> Optional[date]:
    try:
        d = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).astimezone(IST).date()


def month_start(d: date) -> date:
    return d.replace(day=1)


def prev_month(d: date) -> date:
    return month_start(month_start(d) - timedelta(days=1))


def month_end(d: date) -> date:
    return month_start(month_start(d) + timedelta(days=32)) - timedelta(days=1)


def month_name(d: date) -> str:
    return d.strftime("%B %Y")


def day_name(d: date) -> str:
    return f"{d.strftime('%a')} {d.day} {d.strftime('%b %Y')}"


def span_name(a: date, b: date) -> str:
    return day_name(a) if a == b else f"{day_name(a)} to {day_name(b)}"


def daily_window(today: date, last_covered: Optional[date]) -> tuple:
    """(first, last) day this morning's report covers. After a Sunday or a
    holiday it covers those days too, so no day's sales go unreported."""
    end = today - timedelta(days=1)
    start = last_covered + timedelta(days=1) if last_covered else end
    return max(min(start, end), end - timedelta(days=MAX_CATCH_UP - 1)), end


# ------------------------------------------------------------------ sales ---
def paid_day(o: dict) -> Optional[date]:
    return ist_day(o.get("paid_at") or o.get("created_at"))


def tally(orders: list, a: date, b: date) -> dict:
    """Money received between two days (both included)."""
    got = [o for o in orders if str(o.get("payment_status")).lower() == "paid" and (d := paid_day(o)) and a <= d <= b]
    live = [o for o in got if o.get("status") != "cancelled"]
    gone = [o for o in got if o.get("status") == "cancelled"]
    books = Counter()
    for o in live:
        for it in o.get("items") or []:
            books[str(it.get("title") or "Untitled")] += int(it.get("quantity") or 1)
    amount = round(sum(float(o.get("total") or 0) for o in live), 2)
    return {"orders": len(live), "amount": amount, "average": round(amount / len(live), 2) if live else 0, "copies": sum(books.values()),
            "books": books.most_common(10), "cancelled": len(gone), "cancelled_amount": round(sum(float(o.get("total") or 0) for o in gone), 2),
            "list": [{"number": o.get("order_number") or "", "amount": float(o.get("total") or 0), "copies": sum(int(i.get("quantity") or 1) for i in o.get("items") or []),
                      "state": o.get("state") or ""} for o in sorted(live, key=lambda o: str(o.get("paid_at") or o.get("created_at")))]}


def unpaid(orders: list, a: date, b: date) -> int:
    """Checkouts started in the period and still not paid."""
    return sum(1 for o in orders if str(o.get("payment_status")).lower() != "paid" and o.get("status") != "cancelled" and (d := ist_day(o.get("created_at"))) and a <= d <= b)


def sales_figures(orders: list, a: date, b: date) -> dict:
    m, pm = month_start(b), prev_month(b)
    same = min(pm + timedelta(days=b.day - 1), month_end(pm))
    return {"from": a.isoformat(), "to": b.isoformat(), "period": tally(orders, a, b), "unpaid": unpaid(orders, a, b),
            "month": tally(orders, m, b), "last_same": tally(orders, pm, same), "last_full": tally(orders, pm, month_end(pm)),
            "month_name": month_name(m), "last_name": month_name(pm), "last_same_to": same.isoformat()}


def change(now: float, before: float) -> str:
    """"up 20%" — or nothing when there is nothing to compare with."""
    if not before:
        return ""
    pct = round((now - before) / before * 100)
    return "the same" if pct == 0 else f"{'up' if pct > 0 else 'down'} {abs(pct)}%"


def rupees(n) -> str:
    n = round(float(n or 0))
    s, neg = str(abs(n)), n < 0
    head, tail = s[:-3], s[-3:]
    while len(head) > 2:
        tail, head = head[-2:] + "," + tail, head[:-2]
    return ("-" if neg else "") + "₹" + (f"{head},{tail}" if head else tail)


# ---------------------------------------------------------------- monthly ---
def draft_items(kind: str, month: date, changes, offered) -> list:
    """Site changes of that month this draft hasn't been offered yet."""
    seen = set(offered or [])
    return [{"id": i, "area": area, "title": title, "text": text, "status": "Live"} for i, d, k, area, title, text in changes
            if k == CHANGE_KIND[kind] and d[:7] == month.isoformat()[:7] and i not in seen]


def clean_items(raw) -> tuple:
    out = []
    for n, x in enumerate((raw or [])[:80]):
        t = " ".join(str(x.get("title") or "").split())[:160]
        if not t:
            return None, f"Item {n + 1} has no title."
        out.append({"id": str(x.get("id") or "")[:40], "area": " ".join(str(x.get("area") or "").split())[:40], "title": t,
                    "text": str(x.get("text") or "").strip()[:1200], "status": x.get("status") if x.get("status") in STATUSES else "Live"})
    return out, None


def start_costs(last) -> list:
    """Last month's bills to correct, or the usual names with no amounts.
    A carried-over amount is marked until somebody confirms it."""
    if last:
        return [{"name": c["name"], "amount": c.get("amount"), "carried": c.get("amount") is not None} for c in last]
    return [{"name": n, "amount": None, "carried": False} for n in COST_LINES]


def clean_costs(raw) -> tuple:
    out = []
    for n, x in enumerate((raw or [])[:60]):
        name = " ".join(str(x.get("name") or "").split())[:120]
        if not name:
            return None, f"Cost {n + 1} has no name."
        amt = x.get("amount")
        if amt in (None, ""):
            amt = None
        else:
            try:
                amt = round(float(amt), 2)
            except (TypeError, ValueError):
                return None, f"“{name}”: enter a number."
            if not 0 <= amt <= 1e9:   # also refuses NaN
                return None, f"“{name}”: enter an amount of 0 or more."
        out.append({"name": name, "amount": amt, "carried": bool(x.get("carried")) and amt is not None})
    return out, None


def why_not_ready(r: dict) -> Optional[str]:
    """What still stops this monthly report from going out."""
    if r["kind"] == "investment":
        costs = r.get("costs") or []
        blank = [c["name"] for c in costs if c.get("amount") is None]
        if blank:
            return f"Enter an amount (0 is fine) or remove: {', '.join(blank)}."
        old = [c["name"] for c in costs if c.get("carried")]
        if old:
            return f"Check last month's amount for: {', '.join(old)}."
        return None if costs else "Add at least one cost."
    return None if r.get("items") else "Add at least one item."


def monthly_todo(today: date, have: dict) -> tuple:
    """(kinds whose draft for last month is missing, kinds to remind about)."""
    missing = [k for k in MONTHLY if k not in have] if prev_month(today).isoformat()[:7] >= FIRST_MONTH else []
    late = [k for k in MONTHLY if k in have and have[k].get("status") == "draft" and today.day >= 5 and not have[k].get("reminded")]
    return missing, late
