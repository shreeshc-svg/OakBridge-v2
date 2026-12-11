"""Low / out-of-stock emails to named employees — the rules, no I/O (Dec 2026).

WHAT THE STORE ASKED FOR
  "Whenever the inventory hits low or a book goes out of stock" these people
  get an email: Bhupendra, Shreesh, Vikesh, Renu, Rohan (11 Dec 2026).

HOW (stock_alerts.py runs it every 10 minutes in the worker)
  Stock changes in many places — paid orders, warehouse movements, admin
  edits, the sheet sync, refunds. Hooking each one would miss the next path
  someone adds. Instead a sweep compares every book's level now with the level
  it last emailed about, and mails only the CHANGES FOR THE WORSE:
      ok  -> low, ok -> out, low -> out      email
      anything -> ok (restocked)            no email; the book can alert again
      low -> low, out -> out                silent (no repeat every 10 minutes)
  One email per sweep lists every book that changed, out-of-stock first.

WHICH NUMBER
  The website stock (`stock`) — what a customer can buy. The warehouse shelf
  count is shown beside it for context. "Low" uses the same threshold as
  Admin → Inventory (setting low_stock_threshold, default 10): 1..threshold
  is low, 0 or less is out.

WHICH BOOKS
  Ordinary titles only. Hampers and packs have no stock of their own; a
  pre-order (launching later) and print-on-demand have no copies BY DESIGN.
  A pre-order whose launch passed with no copies ("launched_empty" — the
  storefront shows it out of stock) IS included: that one needs a person.
  Disabled books are skipped.

FIRST RUN
  With no saved levels, the sweep records today's levels WITHOUT emailing, so
  switching this on doesn't send a list of every book that was already low.
  From then on, every change is mailed.
"""
from __future__ import annotations

from typing import Iterable

OK, LOW, OUT = "ok", "low", "out"
RANK = {OK: 0, LOW: 1, OUT: 2}
SKIP_TYPES = ("hamper", "pack")
ALERT_KINDS = ("book", "launched_empty")   # warehouse_core.inventory_kind values that are watched


def level(stock, threshold: int) -> str:
    try:
        n = int(stock or 0)
    except (TypeError, ValueError):
        n = 0
    if n <= 0:
        return OUT
    return LOW if n <= max(0, int(threshold)) else OK


def watched(book: dict, kind: str) -> bool:
    return (book.get("enabled") is not False and (book.get("product_type") or "book") not in SKIP_TYPES
            and kind in ALERT_KINDS)


def sweep(books: Iterable[tuple[dict, str]], prev: dict, threshold: int, first_run: bool) -> tuple[list, dict]:
    """books: (book, inventory_kind) pairs. prev: {book_id: level} from the
    last sweep. Returns (changes to email, new {book_id: level}).

    A book no longer watched (disabled, became a pre-order, deleted) drops out
    of the saved levels, so if it comes back it is judged afresh."""
    changes, now = [], {}
    for b, kind in books:
        bid = b.get("id")
        if not bid or not watched(b, kind):
            continue
        lv = level(b.get("stock"), threshold)
        now[bid] = lv
        before = prev.get(bid, OK)
        if not first_run and RANK[lv] > RANK[before]:
            changes.append({"id": bid, "title": str(b.get("title") or "")[:160], "isbn": str(b.get("isbn") or ""),
                            "stock": int(b.get("stock") or 0),
                            "wh_stock": None if b.get("wh_stock") is None else int(b["wh_stock"]),
                            "level": lv, "was": before})
    changes.sort(key=lambda c: (-RANK[c["level"]], c["stock"], c["title"].lower()))
    return changes, now


def subject(changes: list) -> str:
    out = sum(1 for c in changes if c["level"] == OUT)
    low = len(changes) - out
    bits = ([f"{out} out of stock"] if out else []) + ([f"{low} running low"] if low else [])
    if len(changes) == 1:
        c = changes[0]
        state = "out of stock" if c["level"] == OUT else "only %d left" % c["stock"]
        return f"Stock alert: {c['title'][:70]} — {state}"
    return "Stock alert: " + ", ".join(bits)
