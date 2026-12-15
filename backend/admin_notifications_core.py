"""Admin notification centre — the rules, no I/O (Dec 2026).

The bell in the admin header lists what arrived and what waits for someone:
paid orders, contact messages, manuscript submissions, job applications, book
reviews, customer feedback, warehouse cartons waiting for approval, 👎 on an
Asterisk answer, stock alerts, marketing problems and OOS "more time" requests.

HOW
  Nothing new is written when these things happen. Each source is read from
  the collection it already lives in (SOURCES below: where, which time field,
  which admin section), newest first, the last WINDOW_DAYS. So a feature added
  next month can't forget to "send" a notification — it is one line here.

WHO SEES WHAT
  Each source belongs to one RBAC section; a staff member only gets the
  sources for sections they can open (super admins get all). A source with
  section None is for super admins only. The endpoint enforces this — the
  bell never shows an order to someone without Orders.

READ / UNREAD
  Per person: everything at or before their "seen up to" time is read, plus
  the individual items they opened (kept to READ_IDS_MAX ids).
"""
from __future__ import annotations

from typing import Iterable, Optional

WINDOW_DAYS = 14
PER_SOURCE = 25
LIST_MAX = 60
READ_IDS_MAX = 400


def _inr(v) -> str:
    try:
        return f"₹{float(v):,.0f}"
    except (TypeError, ValueError):
        return ""


def _short(v, n=80) -> str:
    s = " ".join(str(v or "").split())
    return s if len(s) <= n else s[: n - 1] + "…"


# key: (section or None = super admins, label, collection, time field, extra filter, projection fields)
SOURCES = {
    "order": ("orders", "New order", "orders", "paid_at", {"payment_status": "paid"},
              ["id", "order_number", "full_name", "total", "items", "paid_at"]),
    "message": ("messages", "Contact message", "contact_messages", "created_at", {}, ["id", "name", "subject", "created_at"]),
    "submission": ("submissions", "Manuscript submission", "submissions", "created_at", {},
                   ["id", "name", "working_title", "created_at"]),
    "application": ("careers", "Job application", "job_applications", "created_at", {}, ["id", "name", "role", "created_at"]),
    "review": ("books", "Book review", "reviews", "created_at", {}, ["id", "user_name", "rating", "title", "book_id", "created_at"]),
    "feedback": ("users", "Customer feedback", "feedback_requests", "answered_at", {"rating": {"$ne": None}},
                 ["id", "name", "rating", "comment", "answered_at", "publish_choice"]),
    "approval": ("warehouse", "Waiting for approval", "warehouse_docs", "confirmed_at", {"status": "awaiting_approval"},
                 ["id", "doc_number", "party_name", "confirmed_by", "confirmed_at"]),
    "ai_down": ("asterisk-chats", "👎 on Asterisk", "asterisk_chats", "last_at", {"flags": "thumbs_down"},
                ["id", "turns", "last_at"]),
    "mk_alert": ("marketing", "Marketing alert", "mk_alerts", "at", {"resolved": False}, ["id", "kind", "message", "at"]),
    "extension": (None, "More time requested (OOS)", "oos_extensions", "at", {"status": "pending"},
                  ["id", "label", "requested_by_name", "current_due", "new_due", "reason", "at"]),
}


def utc_iso(v) -> Optional[str]:
    """Every source's time as a UTC ISO string, so the list sorts correctly
    (stored as text or as dates, with or without a zone)."""
    from datetime import datetime, timezone
    if not v:
        return None
    try:
        dt = v if isinstance(v, datetime) else datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


def visible_sources(is_superadmin: bool, sections: set) -> list:
    return [k for k, v in SOURCES.items() if is_superadmin or (v[0] is not None and v[0] in sections)]


def item(kind: str, d: dict) -> Optional[dict]:
    """One notification from one record: {id, kind, label, title, sub, at, link}."""
    at = utc_iso(d.get(SOURCES[kind][3]))
    if not at or not d.get("id"):
        return None
    title, sub, link = "", "", "/admin"
    if kind == "order":
        n = len(d.get("items") or [])
        title = f"{d.get('order_number', '')} · {_inr(d.get('total'))}"
        sub = f"{_short(d.get('full_name'), 40)} · {n} item{'s' if n != 1 else ''}"
        link = f"/admin/orders?q={d.get('order_number', '')}"
    elif kind == "message":
        title, sub, link = _short(d.get("subject") or "(no subject)"), f"from {_short(d.get('name'), 40)}", "/admin/messages"
    elif kind == "submission":
        title, sub, link = _short(d.get("working_title") or "Untitled"), f"by {_short(d.get('name'), 40)}", "/admin/submissions"
    elif kind == "application":
        title, sub, link = _short(d.get("role") or "General application"), _short(d.get("name"), 40), "/admin/careers"
    elif kind == "review":
        title = f"{'★' * int(d.get('rating') or 0)} {_short(d.get('title') or '', 60)}".strip()
        sub, link = f"by {_short(d.get('user_name'), 40)}", "/admin/books/reviews"
    elif kind == "feedback":
        title = f"{'★' * int(d.get('rating') or 0)} {_short(d.get('comment') or '', 60)}".strip()
        sub = f"from {_short(d.get('name'), 40)}" + (" · may be quoted" if d.get("publish_choice") in ("named", "anonymous") else "")
        link = "/admin/users"
    elif kind == "approval":
        title = f"Carton {d.get('doc_number') or ''}".strip()
        sub = " · ".join(x for x in (_short(d.get("party_name"), 40), f"packed by {d.get('confirmed_by')}" if d.get("confirmed_by") else "") if x)
        link = "/admin/warehouse?tab=approve"
    elif kind == "ai_down":
        turns = d.get("turns") or []
        q = next((t.get("q") for t in reversed(turns) if t.get("vote") == "down"), None) or (turns[0].get("q") if turns else "")
        title, sub, link = _short(q or "A customer marked an answer unhelpful"), "customer marked the answer unhelpful", "/admin/asterisk-chats"
    elif kind == "mk_alert":
        title, sub, link = _short(d.get("message"), 100), _short(d.get("kind"), 30), "/admin/marketing"
    elif kind == "extension":
        title = _short(d.get("label") or "A task")
        sub = f"{_short(d.get('requested_by_name'), 30)} asks to move {d.get('current_due') or '—'} → {d.get('new_due') or '—'}"
        link = "/oos"
    return {"id": f"{kind}:{d['id']}", "kind": kind, "label": SOURCES[kind][1], "title": title, "sub": sub, "at": at, "link": link}


def merge(items: Iterable[Optional[dict]], seen_at: Optional[str], read_ids: Iterable[str]) -> dict:
    rows = sorted((i for i in items if i), key=lambda i: i["at"], reverse=True)[:LIST_MAX]
    read = set(read_ids or [])
    for r in rows:
        r["unread"] = not ((seen_at and r["at"] <= seen_at) or r["id"] in read)
    return {"items": rows, "unread": sum(1 for r in rows if r["unread"])}


def add_read(read_ids: list, new_id: str) -> list:
    out = [i for i in (read_ids or []) if i != new_id] + [new_id]
    return out[-READ_IDS_MAX:]
