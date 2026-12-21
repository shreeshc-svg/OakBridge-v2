"""What's new at Oakbridge — homepage cards (Dec 2026). Pure rules, no database.

Routes: whats_new.py. Shown above the hero on the homepage; edited in
Admin → Pages → Homepage → What's new.

One document holds every entry, in the order admin dragged them into; the page
shows the first `show` (1–3) that are switched on and inside their dates. An
entry can be linked to the live workshop: its date, current price (with the
standard price struck through) and "only N seats left" then come from the
workshop itself, its buttons go to /academy and /academy/register, and it
disappears on its own once the workshop is no longer on sale.
"""
from __future__ import annotations

import re
import uuid
from datetime import date
from typing import Optional

MAX_ITEMS = 20
SHOW_MIN, SHOW_MAX = 1, 3
LIMITS = {"badge": 30, "title": 120, "text": 400, "image_alt": 160, "cta_label": 40, "cta2_label": 40, "heading": 80}

DEFAULT_HEADING = "What's new at Oakbridge"
# The first entry, so the homepage has something true to say the day this ships.
# Badge: "{tier}" is the price on now ("Hot Seat | Offer", then "Early Bird |
# Offer" …) — replaced "Live now" (Dec 2026, owner's wording).
WORKSHOP_DEFAULTS = {"badge": "{tier} | Offer", "cta_label": "Register now", "link": "/academy/register",
                     "cta2_label": "About the workshop", "link2": "/academy"}


def default_doc() -> dict:
    return {"heading": DEFAULT_HEADING, "show": 1, "on": True, "items": [{
        "id": str(uuid.uuid4()), "on": True, "workshop": True,
        # Title and text blank: the workshop's own title and lead line show
        # until admin writes something (public_items fills them in).
        "title": "", "text": "",
        "image": "", "image_mobile": "", "image_alt": "", "show_from": "", "show_until": "",
        **WORKSHOP_DEFAULTS}]}


def clean_link(v) -> str:
    """A path on this site ("/academy") or an https:// address. Anything else
    — javascript:, data:, protocol-relative "//evil.com", http:// — is dropped,
    so a typo or a pasted script can never become a link on the homepage."""
    s = str(v or "").strip()[:300]
    if re.match(r"^/(?!/)[^\s]*$", s):
        return s
    if re.match(r"^https://[^\s/]+\.[^\s]+$", s, re.I):
        return s
    return ""


def _day(v) -> str:
    s = str(v or "").strip()[:10]
    try:
        date.fromisoformat(s)
        return s
    except ValueError:
        return ""


def clean_item(it: dict) -> Optional[dict]:
    if not isinstance(it, dict):
        return None
    out = {"id": str(it.get("id") or uuid.uuid4())[:64], "on": bool(it.get("on", True)), "workshop": bool(it.get("workshop"))}
    for k in ("badge", "title", "text", "image_alt", "cta_label", "cta2_label"):
        out[k] = str(it.get(k) or "").strip()[:LIMITS[k]]
    for k in ("image", "image_mobile"):
        out[k] = str(it.get(k) or "").strip()[:500]
    out["link"] = clean_link(it.get("link"))
    out["link2"] = clean_link(it.get("link2"))
    out["show_from"] = _day(it.get("show_from"))
    out["show_until"] = _day(it.get("show_until"))
    return out


def clean_doc(d: dict) -> tuple:
    """-> (clean doc, problem or None)."""
    d = d if isinstance(d, dict) else {}
    raw = d.get("items") if isinstance(d.get("items"), list) else []
    if len(raw) > MAX_ITEMS:
        return None, f"At most {MAX_ITEMS} entries — delete old ones first."
    items = [x for x in (clean_item(i) for i in raw) if x]
    for i, it in enumerate(items, 1):
        if it["on"] and not it["workshop"] and not it["title"]:
            return None, f"Entry {i} needs a title (or switch it off)."
        if it["show_from"] and it["show_until"] and it["show_until"] < it["show_from"]:
            return None, f"Entry {i}: “show until” is before “show from”."
        if it["cta_label"] and not it["link"] and not it["workshop"]:
            return None, f"Entry {i}: the button needs a link — a page on this site (/academy) or an https:// address."
    ids = [it["id"] for it in items]
    if len(set(ids)) != len(ids):
        return None, "Two entries have the same id — reload the editor."
    try:
        show = int(d.get("show") or 1)
    except (TypeError, ValueError):
        show = 1
    return {"heading": str(d.get("heading") or "").strip()[:LIMITS["heading"]] or DEFAULT_HEADING,
            "show": max(SHOW_MIN, min(SHOW_MAX, show)), "on": bool(d.get("on", True)), "items": items}, None


def in_dates(it: dict, today: date) -> bool:
    t = today.isoformat()
    return (not it.get("show_from") or it["show_from"] <= t) and (not it.get("show_until") or t <= it["show_until"])


def workshop_card(ws: Optional[dict]) -> Optional[dict]:
    """The live details a linked entry shows, from workshops.public_view().
    None = not on sale (unpublished, closed, past) -> the entry hides itself.
    Sold out still shows (it says so) — it is still the latest news."""
    if not ws or ws.get("state") not in ("open", "sold_out"):
        return None
    tier = ws.get("tier") or {}
    prices = [t.get("price") for t in ws.get("ladder") or [] if isinstance(t.get("price"), (int, float))]
    was = max(prices) if prices else None
    price = tier.get("price")
    return {"title": ws.get("title") or "", "lead": ws.get("lead") or "", "date": ws.get("date") or "", "time_text": ws.get("time_text") or "",
            "venue": ws.get("venue") or "", "state": ws.get("state"), "tier_name": tier.get("name") or "",
            "price": price, "was": was if (was and price and was > price) else None, "few_left": ws.get("few_left")}


def public_items(doc: dict, today: date, ws_card: Optional[dict]) -> list:
    """The entries the homepage shows, in admin's order, at most doc.show."""
    if not doc.get("on", True):
        return []
    out = []
    for it in doc.get("items") or []:
        if not it.get("on") or not in_dates(it, today):
            continue
        if it.get("workshop"):
            if not ws_card:
                continue
            it = {**it, "live": ws_card, "title": it.get("title") or ws_card["title"], "text": it.get("text") or ws_card["lead"]}
            for k, v in WORKSHOP_DEFAULTS.items():
                if not it.get(k):
                    it[k] = v
            tier = ws_card.get("tier_name") or ""
            it["badge"] = (it["badge"].replace("{tier}", tier) if tier else re.sub(r"\{tier\}\s*\|?\s*", "", it["badge"])).strip()
        out.append({k: it.get(k) for k in ("id", "badge", "title", "text", "image", "image_mobile", "image_alt",
                                           "cta_label", "link", "cta2_label", "link2", "live")})
        if len(out) >= int(doc.get("show") or 1):
            break
    return out
