"""Workshops (Oakbridge Academy) — the rules, no I/O (Dec 2026).

First event: a one-day DPDP Act workshop on 5 Feb 2027 with 60 seats. Agreed
with the store (16 Dec 2026):

SEAT TYPES — one price at a time, chosen BY DATE (India time), never by the
buyer: Hot Seat ₹3,500 (from publishing to 25 Dec), Early Bird ₹4,500 (26 Dec –
10 Jan), Buzzer Beater ₹5,500 (11 – 22 Jan), Standard ₹7,500 (23 Jan – 5 Feb).
Customers see the prices as a ladder, never the dates. All seat prices include
GST.

ADD-ONS, chosen PER ATTENDEE — print books handed over at the workshop (no
GST), with a price for both together (₹550 + ₹1,000, both ₹1,400); the eBook of a
book only with that print book (GST included; ₹300 / ₹500, both ₹600). Every
paying attendee also gets one free eBook through a shared code.

SEATS — capacity 60, up to 5 attendees per booking. Seats are held while the
buyer pays and released if they don't; the page shows "only N left" only when
N ≤ few_left (and N is always true).

Everything here is pure so prices, tiers and combos are unit-tested; the
server (workshops.py) never trusts a price from the browser — it recomputes
the quote from these rules at the moment of booking.
"""
from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Optional

IST = timezone(timedelta(hours=5, minutes=30))
NAME_MAX, ORG_MAX, EMAIL_MAX = 120, 160, 254
EMAIL_RE = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[A-Za-z]{2,}$")
GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")


def today_ist(now: Optional[datetime] = None) -> date:
    return (now or datetime.now(timezone.utc)).astimezone(IST).date()


def _d(s) -> Optional[date]:
    try:
        return date.fromisoformat(str(s)[:10]) if s else None
    except ValueError:
        return None


# ------------------------------------------------------------------ tiers ---
def current_tier(tiers: list, on: date) -> Optional[dict]:
    """The seat type on sale on this date: the first tier (in order) whose
    window contains it. start/end are inclusive; a missing start means "from
    the beginning", a missing end "until the event"."""
    for t in tiers or []:
        s, e = _d(t.get("start")), _d(t.get("end"))
        if (s is None or s <= on) and (e is None or on <= e):
            return t
    return None


def next_tier(tiers: list, cur: Optional[dict]) -> Optional[dict]:
    if not cur:
        return None
    keys = [t.get("key") for t in tiers or []]
    try:
        i = keys.index(cur.get("key"))
    except ValueError:
        return None
    return tiers[i + 1] if i + 1 < len(tiers) else None


def public_ladder(tiers: list, on: date) -> list:
    """The ladder customers see: names and prices, which one is on now, which
    is next, which are over — NO dates (the store's decision)."""
    cur = current_tier(tiers, on)
    nxt = next_tier(tiers, cur)
    out = []
    for t in tiers or []:
        e = _d(t.get("end"))
        state = "on" if cur is t else "next" if nxt is t else "past" if (e and e < on) else "later"
        out.append({"key": t.get("key"), "name": t.get("name"), "price": t.get("price"), "price2": t.get("price2") or None,
                    "price3": t.get("price3") or None, "blurb": t.get("blurb", ""), "state": state})
    return out


def sales_state(ws: dict, on: date, seats_left: int) -> str:
    """open | not_published | closed (no tier today / after the event) | sold_out"""
    if not ws.get("published"):
        return "not_published"
    ev = _d(ws.get("date"))
    if ev and on > ev:
        return "closed"
    if not current_tier(ws.get("tiers") or [], on):
        return "closed"
    if seats_left <= 0:
        return "sold_out"
    return "open"


def seats_left(ws: dict) -> int:
    return max(0, int(ws.get("capacity") or 0) - int(ws.get("seats_used") or 0))


def few_left_label(ws: dict) -> Optional[int]:
    """Shown only when it's true and small: the real number when ≤ few_left."""
    n = seats_left(ws)
    return n if 0 < n <= int(ws.get("few_left") or 10) else None


# ---------------------------------------------------------------- pricing ---
def gst_split(amount: float, rate: float) -> tuple[float, float]:
    """An amount that INCLUDES GST -> (taxable value, GST)."""
    if not rate:
        return round(amount, 2), 0.0
    taxable = round(amount * 100 / (100 + rate), 2)
    return taxable, round(amount - taxable, 2)


def seat_price(tier: dict, n: int) -> float:
    """The per-seat price for a booking of n attendees (Dec 2026 group pricing).
    EVERY seat in the booking gets the group price — 2 attendees at the Hot Seat
    pay 3,200 each, 3 to 10 pay 3,000 each. price2 / price3 empty or 0 = no
    group price at that size (the plain price applies)."""
    base = float(tier.get("price") or 0)
    p3, p2 = float(tier.get("price3") or 0), float(tier.get("price2") or 0)
    if n >= 3 and p3:
        return p3
    if n >= 2 and p2:
        return p2
    return base


def attendee_lines(ws: dict, tier: dict, picks: dict, n: int = 1) -> list:
    """One attendee's priced lines. picks = {"books": [keys], "ebooks": [keys]};
    n = attendees in the booking (sets the group seat price).
    Unknown keys are ignored; an eBook without its print book is dropped."""
    books = {b["key"]: b for b in (ws.get("addons") or {}).get("books") or []}
    ebooks = {e["key"]: e for e in (ws.get("addons") or {}).get("ebooks") or []}
    seat_rate = float(ws.get("seat_gst_rate", 18))
    ebook_rate = float(ws.get("ebook_gst_rate", 18))
    seat = seat_price(tier, n)
    group = seat < float(tier.get("price") or 0)
    lines = [{"kind": "seat", "label": f"Seat — {tier.get('name')}" + (f" (group of {n})" if group else ""), "amount": seat, "gst_rate": seat_rate,
              "saving": round(float(tier.get("price") or 0) - seat, 2)}]
    chosen_b = [k for k in books if k in set(picks.get("books") or [])]
    if chosen_b:
        full = sum(float(books[k]["price"]) for k in chosen_b)
        bundle = (ws.get("addons") or {}).get("books_bundle_price")
        amount = float(bundle) if bundle and len(chosen_b) == len(books) and len(books) > 1 else full
        lines.append({"kind": "books", "label": "Print book" + ("s (all)" if len(chosen_b) > 1 else "") + ": "
                      + "; ".join(books[k]["title"] for k in chosen_b),
                      "amount": amount, "gst_rate": 0.0, "keys": chosen_b, "saving": round(full - amount, 2)})
    chosen_e = [k for k in ebooks if k in set(picks.get("ebooks") or []) and ebooks[k].get("for") in chosen_b]
    if chosen_e:
        full = sum(float(ebooks[k]["price"]) for k in chosen_e)
        bundle = (ws.get("addons") or {}).get("ebooks_bundle_price")
        amount = float(bundle) if bundle and len(chosen_e) == len(ebooks) and len(ebooks) > 1 else full
        lines.append({"kind": "ebooks", "label": "eBook" + ("s (all)" if len(chosen_e) > 1 else "") + ": "
                      + "; ".join(ebooks[k]["title"] for k in chosen_e),
                      "amount": amount, "gst_rate": ebook_rate, "keys": chosen_e, "saving": round(full - amount, 2)})
    if (ws.get("free_ebook") or {}).get("title"):
        lines.append({"kind": "free", "label": f"Free eBook: {ws['free_ebook']['title']}", "amount": 0.0, "gst_rate": 0.0})
    for ln in lines:
        ln["taxable"], ln["gst"] = gst_split(ln["amount"], ln["gst_rate"])
    return lines


# State and PIN are required for every attendee (owner, 28 Dec 2026): the state sets the
# invoice's GST split. Street and city were required too and are kept when an older page
# still sends them, but books are handed over at the workshop, so nothing is posted.
# State is a fixed list so it's clean in exports and can set the invoice's GST split.
INDIAN_STATES = (
    "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Goa", "Gujarat", "Haryana", "Himachal Pradesh",
    "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha",
    "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand", "West Bengal",
    "Andaman and Nicobar Islands", "Chandigarh", "Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Jammu and Kashmir",
    "Ladakh", "Lakshadweep", "Puducherry",
)
OUTSIDE_INDIA = "Outside India"
SELLER_STATE = "Haryana"   # invoice.SELLER — same state -> CGST + SGST, otherwise IGST


def clean_address(a, name: str) -> tuple[Optional[dict], Optional[str]]:
    a = a if isinstance(a, dict) else {}
    line = " ".join(str(a.get("line") or "").split())[:300]
    city = " ".join(str(a.get("city") or "").split())[:80]
    state = str(a.get("state") or "").strip()
    pin = re.sub(r"\s", "", str(a.get("pin") or ""))[:10]
    if state not in INDIAN_STATES and state != OUTSIDE_INDIA:
        return None, f"Choose the state for {name}."
    if state == OUTSIDE_INDIA:
        if not re.fullmatch(r"[A-Za-z0-9-]{3,10}", pin):
            return None, f"Enter the postal code for {name}."
    elif not re.fullmatch(r"[1-9]\d{5}", pin):
        return None, f"Enter a 6-digit PIN code for {name}."
    return {"line": line, "city": city, "state": state, "pin": pin.upper()}, None


def tax_split_for(ws: dict, state: str) -> str:
    """igst | cgst_sgst. Setting "auto" (default): the buyer's (attendee 1's) state —
    Haryana, where Oakbridge is registered, is CGST + SGST; anywhere else IGST.
    The admin can force either. Confirm the place-of-supply rule with the accountant."""
    s = ws.get("tax_split") or "auto"
    if s in ("igst", "cgst_sgst"):
        return s
    return "cgst_sgst" if state == SELLER_STATE else "igst"


def clean_attendee(a: dict) -> tuple[Optional[dict], Optional[str]]:
    name = " ".join(str(a.get("name") or "").split())[:NAME_MAX]
    email = str(a.get("email") or "").strip()[:EMAIL_MAX]
    org = " ".join(str(a.get("org") or "").split())[:ORG_MAX]
    if len(name) < 2:
        return None, "Enter each attendee's full name."
    if not EMAIL_RE.match(email):
        return None, f"Check the email for {name}."
    wa = whatsapp(a.get("whatsapp"))
    if not wa:
        return None, f"Enter a WhatsApp number for {name} (10-digit Indian mobile, or with + country code)."
    addr, why = clean_address(a.get("address"), name)
    if why:
        return None, why
    return {"name": name, "email": email, "whatsapp": wa, "org": org, "address": addr,
            "books": [str(k) for k in (a.get("books") or [])][:10], "ebooks": [str(k) for k in (a.get("ebooks") or [])][:10]}, None


def whatsapp(v) -> Optional[str]:
    """+91XXXXXXXXXX for an Indian mobile (6–9 start), or + and 8–15 digits."""
    s = re.sub(r"[\s\-()]", "", str(v or ""))
    if s.startswith("00"):
        s = "+" + s[2:]
    digits = re.sub(r"\D", "", s)
    if not s.startswith("+"):
        if len(digits) == 12 and digits.startswith("91"):
            digits = digits[2:]
        if len(digits) == 11 and digits.startswith("0"):
            digits = digits[1:]
        return f"+91{digits}" if re.fullmatch(r"[6-9]\d{9}", digits) else None
    if digits.startswith("91"):
        return f"+{digits}" if re.fullmatch(r"91[6-9]\d{9}", digits) else None
    return f"+{digits}" if 8 <= len(digits) <= 15 else None


def quote(ws: dict, on: date, attendees: list, billing: Optional[dict] = None) -> tuple[Optional[dict], Optional[str]]:
    """The whole booking priced, or (None, why). Never trusts a client price."""
    tier = current_tier(ws.get("tiers") or [], on)
    if not tier:
        return None, "Bookings aren't open right now."
    n = len(attendees or [])
    if n < 1:
        return None, "Add at least one attendee."
    if n > int(ws.get("max_per_booking") or 10):
        return None, f"Up to {int(ws.get('max_per_booking') or 10)} attendees per booking."
    clean, seen = [], set()
    for a in attendees:
        c, why = clean_attendee(a if isinstance(a, dict) else {})
        if why:
            return None, why
        if c["email"].lower() in seen:
            return None, f"{c['email']} is listed twice — each attendee needs their own email."
        seen.add(c["email"].lower())
        c["lines"] = attendee_lines(ws, tier, c, n)
        c["books"] = next((ln["keys"] for ln in c["lines"] if ln["kind"] == "books"), [])
        c["ebooks"] = next((ln["keys"] for ln in c["lines"] if ln["kind"] == "ebooks"), [])
        c["subtotal"] = round(sum(ln["amount"] for ln in c["lines"]), 2)
        clean.append(c)
    b = billing if isinstance(billing, dict) else {}
    gstin = str(b.get("gstin") or "").strip().upper()
    if gstin and not GSTIN_RE.match(gstin):
        return None, "That GSTIN doesn't look right (15 characters, e.g. 07ABCDE1234F1Z5)."
    total = round(sum(a["subtotal"] for a in clean), 2)
    gst = round(sum(ln["gst"] for a in clean for ln in a["lines"]), 2)
    return {"tier": {"key": tier.get("key"), "name": tier.get("name"), "price": tier.get("price"), "seat_price": seat_price(tier, n)},
            "attendees": clean, "seats": n, "total": total, "gst_included": gst,
            "tax_split": tax_split_for(ws, clean[0]["address"]["state"]),
            "billing": {"name": " ".join(str(b.get("name") or clean[0]["name"]).split())[:NAME_MAX], "gstin": gstin,
                        "email": clean[0]["email"], "state": clean[0]["address"]["state"]}}, None


# ------------------------------------------------------------------ codes ---
def parse_codes(text: str) -> list:
    """Pasted eReader codes: one per line (commas/semicolons also split),
    trimmed, de-duplicated, sensible length only."""
    out, seen = [], set()
    for raw in re.split(r"[\r\n,;]+", str(text or "")):
        c = raw.strip()
        if 3 <= len(c) <= 64 and re.fullmatch(r"[A-Za-z0-9\-_.]+", c) and c not in seen:
            seen.add(c)
            out.append(c)
    return out


# ----------------------------------------------------------------- layout ---
# The /academy page below the fixed top banner (title, facts, price card), in the
# order the admin drags them to (Dec 2026). "agenda" is Agenda + Trainers side by
# side, moved as one block. Register can be moved but never hidden: without it
# the page can't take a booking.
def real_agenda(rows) -> list:
    """The agenda customers may see. The template's sample ("Speaker name", a
    10:00 start) had been left in a live 4 PM workshop: the page hid it, but
    Asterisk read it out to customers (28 Dec 2026). A sample row = no agenda yet."""
    rows = [r for r in rows or [] if isinstance(r, dict)]
    return [] if any(str(r.get("speaker") or "").strip().lower() == "speaker name" for r in rows) else rows


# ------------------------------------------------------------- speakers ---
# Admin → Academy workshops → Speakers. A speaker is entered while still being
# asked ("tentative") and reaches customers only once marked "confirmed": people
# pay because of these names, and tickets aren't refundable. No status = not
# confirmed, so nothing is ever published by accident.
SPEAKER_TEXT = (("name", 120), ("role", 160), ("org", 160), ("topic", 200), ("bio", 600), ("photo", 500), ("link", 300))
SPEAKER_PRIVATE = (("contact", 200), ("note", 500))   # staff only: never in public_view
_PLACEHOLDER = re.compile(r"(speaker|faculty|trainer) name", re.I)


def _t(v, n: int) -> str:
    return " ".join(str(v if v is not None else "").split())[:n]


def _row_id(r: dict, seen: set) -> str:
    i = re.sub(r"[^a-zA-Z0-9_-]", "", str(r.get("id") or ""))[:40]
    if not i or i in seen:
        i = uuid.uuid4().hex[:12]
    seen.add(i)
    return i


def clean_speakers(rows) -> tuple[list, Optional[str]]:
    """(rows, None) or ([], why). Order is the order on the page."""
    out, seen = [], set()
    for r in [x for x in rows or [] if isinstance(x, dict)][:30]:
        d = {k: _t(r.get(k), n) for k, n in SPEAKER_TEXT + SPEAKER_PRIVATE}
        if not d["name"]:
            return [], "Every speaker needs a name."
        if d["link"] and not re.match(r"^https://[^\s\"'<>]+$", d["link"], re.I):
            return [], f"{d['name']}: the profile link must start with https://"
        if d["photo"] and not re.match(r"^(/api/files/|https://)[^\s\"'<>]+$", d["photo"], re.I):
            return [], f"{d['name']}: upload the photo, or use an https:// address."
        out.append({"id": _row_id(r, seen), **d, "status": "confirmed" if r.get("status") == "confirmed" else "tentative", "signs": bool(r.get("signs"))})
    return out, None


def real_trainers(rows, drafts: bool = False) -> list:
    """What customers may see: confirmed people, public fields only. drafts=True
    (staff preview) adds the ones not confirmed yet, marked."""
    out = []
    for r in [x for x in rows or [] if isinstance(x, dict)]:
        name = _t(r.get("name"), 120)
        ok = r.get("status") == "confirmed"
        if not name or _PLACEHOLDER.fullmatch(name) or not (ok or drafts):
            continue
        d = {k: _t(r.get(k), n) for k, n in SPEAKER_TEXT}
        if "one-line bio" in d["role"]:
            d["role"] = ""
        out.append({**d, "name": name, "signs": bool(r.get("signs")), **({} if ok else {"tentative": True})})
    return out


# --------------------------------------------------------------- agenda ---
_HM = re.compile(r"([01]\d|2[0-3]):[0-5]\d")


def clean_agenda(rows, speakers=None) -> tuple[list, Optional[str]]:
    ids, out, seen = {s.get("id") for s in speakers or []}, [], set()
    for r in [x for x in rows or [] if isinstance(x, dict)][:40]:
        title = _t(r.get("title"), 200)
        if not title:
            return [], "Every session needs a title."
        start, end = (v if _HM.fullmatch(v) else "" for v in (str(r.get("start") or ""), str(r.get("end") or "")))
        if start and end and end <= start:
            return [], f"“{title}” ends before it starts."
        sid = str(r.get("speaker_id") or "")
        out.append({"id": _row_id(r, seen), "start": start, "end": end, "time": _t(r.get("time"), 60), "title": title, "text": _t(r.get("text"), 500),
                    "speaker_id": sid if sid in ids else "", "speaker": _t(r.get("speaker"), 120)})
    return out, None


def _clock(hm: str) -> str:
    h, m = int(hm[:2]), hm[3:]
    return f"{h % 12 or 12}:{m} {'AM' if h < 12 else 'PM'}"


def public_agenda(ws: dict, drafts: bool = False) -> list:
    """The sessions, once "Show the agenda to customers" is on (agenda_live). A
    session names its speaker only when that speaker is confirmed."""
    if not (ws.get("agenda_live") or drafts):
        return []
    names = {s.get("id"): _t(s.get("name"), 120) for s in ws.get("trainers") or [] if isinstance(s, dict) and (s.get("status") == "confirmed" or drafts)}
    out = []
    for r in real_agenda(ws.get("agenda")):
        when = f"{_clock(r['start'])}{' – ' + _clock(r['end']) if r.get('end') else ''}" if r.get("start") else r.get("time") or ""
        out.append({"time": when, "title": r.get("title") or "", "text": r.get("text") or "",
                    "speaker": (names.get(r["speaker_id"]) or "") if r.get("speaker_id") else r.get("speaker") or ""})
    return out


PAGE_SECTIONS = ("seats", "benefits", "addons", "agenda", "register", "faq")
ALWAYS_ON = frozenset({"register"})


def normalize_layout(layout) -> list:
    """[{key, on}] in the saved order: unknown keys and repeats dropped, any
    section missing from it (added later, or an old draft) appended, switched on."""
    out, seen = [], set()
    for x in layout if isinstance(layout, list) else []:
        k = x.get("key") if isinstance(x, dict) else None
        if k in PAGE_SECTIONS and k not in seen:
            seen.add(k)
            out.append({"key": k, "on": True if k in ALWAYS_ON else bool(x.get("on", True))})
    return out + [{"key": k, "on": True} for k in PAGE_SECTIONS if k not in seen]


# ------------------------------------------------------------- price card ---
# Every word on the banner's price card is the admin's (Dec 2026). Prices stay
# live from the seat types, through placeholders the page fills in:
#   {tier} {price} {standard} {saving} {next_tier} {next_price} {price2} {price3}
# A line whose placeholder has no value (no next tier, no group price, no saving)
# is left out rather than shown half-empty.
# One rule in one place: the ticket email, the assistant and the default card say it.
SWAP_TEXT = "Can't come? A colleague can take your seat, free of charge: tell us at least 2 days before the workshop."
PRICE_CARD_DEFAULT = {
    "swap_text": "Can't come? A colleague can take your seat, free.",
    "badge": "{tier} | Offer",   # was "{tier} · ON NOW" (Dec 2026, owner's wording)
    "show_strike": True,
    "save_text": "You save {saving} vs the standard seat · incl. GST",
    "group_text": "👥 Book together, pay less: 2 attendees {price2} each · 3 or more {price3} each",
    "soon_title": "⏳ The price goes up soon.",
    "soon_text": "Next price: {next_price} ({next_tier}) — book now to lock in {price}.",
    "button": "Book my seat at {price}",
    "perks": ["Free eBook “Who Controls Your Mind?”", "30-day WhatsApp expert support", "Networking dinner"],
    "sold_out": "Sold out",
    "closed": "Bookings closed",
}
_PC_TEXT = {"badge": 80, "save_text": 200, "group_text": 200, "soon_title": 120, "soon_text": 240, "button": 80, "swap_text": 160, "sold_out": 80, "closed": 80}


def clean_price_card(pc) -> dict:
    """The saved card, every key present (missing ones from the default, so an
    old draft still renders); text trimmed and capped."""
    pc = pc if isinstance(pc, dict) else {}
    out = {}
    for k, n in _PC_TEXT.items():
        v = pc.get(k)
        out[k] = " ".join(str(v).split())[:n] if v is not None else PRICE_CARD_DEFAULT[k]
    out["show_strike"] = bool(pc.get("show_strike", True))
    perks = pc.get("perks")
    out["perks"] = ([" ".join(str(x).split())[:120] for x in perks if str(x or "").strip()][:8]
                    if isinstance(perks, list) else list(PRICE_CARD_DEFAULT["perks"]))
    return out


def booking_number(now: datetime, rand: str) -> str:
    return f"OAK-WS-{now.astimezone(IST).strftime('%y%m%d')}-{rand[:4].upper()}"


DEFAULT_WORKSHOP = {
    "slug": "dpdp-workshop-2027",
    "published": False,
    "title": "Mastering the DPDP Act, 2023 — From Law to Compliance",
    "lead": "A one-day, practitioner-led workshop on India's Digital Personal Data Protection Act and Rules — with the authors of the two leading books on the law.",
    "date": "2027-02-05",
    "time_text": "10:00 am – 5:00 pm",
    "venue": "Venue name, New Delhi",
    # The "Seats" line on the page — {seats} is replaced by the capacity. Empty = line not shown.
    "seats_text": "Limited to {seats}",
    "capacity": 60,
    "max_per_booking": 10,
    "layout": [{"key": k, "on": True} for k in PAGE_SECTIONS],
    "price_card": dict(PRICE_CARD_DEFAULT),
    # Shown in place of Agenda & trainers while that section is hidden in Page layout.
    # The words above the speaker cards (Admin → Speakers). An empty line is not shown.
    "speakers_head": {"title": "Your speakers", "text": "Learn from people who work with the DPDP Act"},
    "agenda_soon": {"title": "Agenda coming soon", "text": "We're finalising the sessions and speaker line-up — the full agenda will be published here shortly."},
    "few_left": 10,
    "hold_minutes": 20,
    "seat_gst_rate": 18,
    "ebook_gst_rate": 18,
    "tax_split": "auto",
    "tiers": [
        {"key": "hot", "name": "Hot Seat", "price": 3500, "price2": 3200, "price3": 3000, "start": None, "end": "2026-12-25", "blurb": "Our lowest price — for the first to book"},
        {"key": "early", "name": "Early Bird", "price": 4500, "price2": 4200, "price3": 4000, "start": "2026-12-26", "end": "2027-01-10", "blurb": "Coming up"},
        {"key": "buzzer", "name": "Buzzer Beater", "price": 5500, "price2": 5200, "price3": 5000, "start": "2027-01-11", "end": "2027-01-22", "blurb": "Closer to the day"},
        {"key": "standard", "name": "Standard", "price": 7500, "price2": 7250, "price3": 7000, "start": "2027-01-23", "end": "2027-02-05", "blurb": "Final price"},
    ],
    "addons": {
        "books": [
            {"key": "b1", "book_id": "c3e3e8a8-9f73-4198-ac8f-6ddfa6f58e88", "price": 550, "list_price": 895,
             "title": "Practical Guide to Digital Personal Data Protection Act, 2023 – Law and Compliance", "author": "Puneet Bhasin"},
            {"key": "b2", "book_id": "bb185564e7ae48b09ce48fa92169b8e3", "price": 1000, "list_price": 1595,
             "title": "A Treatise and Commentary on Digital Personal Data Protection Act, 2023", "author": "Dr K K Khandelwal & Apoorva Kumar Singh"},
        ],
        "books_bundle_price": 1400,
        "ebooks": [
            {"key": "e1", "for": "b1", "price": 300, "list_price": 0, "title": "eBook — Practical Guide (Puneet Bhasin)"},
            {"key": "e2", "for": "b2", "price": 500, "list_price": 1200, "title": "eBook — Treatise & Commentary (K K Khandelwal)"},
        ],
        "ebooks_bundle_price": 600,
    },
    "free_ebook": {"title": "Who Controls Your Mind?", "code": ""},
    # What every delegate gets, whatever the seat price (Dec 2026, the store's list).
    # A badge turns the card green — kept for the two "free" items so they stand out.
    "benefits": [
        {"title": "A full day with the experts", "text": "Focused sessions, real-world case studies and open Q&A with the authors and practitioners who know the DPDP Act best.", "badge": ""},
        {"title": "Networking dinner", "text": "Wind down over dinner with fellow delegates, speakers and faculty — the conversations that carry on long after the last session.", "badge": ""},
        {"title": "Delegate kit", "text": "Everything you need for the day, ready and waiting for you at registration.", "badge": ""},
        {"title": "Compliance certificate", "text": "A certificate recording your DPDP compliance training — something to show your team, your clients or your employer.", "badge": ""},
        {"title": "Printed certificate of completion", "text": "A physical certificate of completion, handed to you at the close of the workshop.", "badge": ""},
        {"title": "30 days of expert WhatsApp support", "text": "Your private workshop WhatsApp channel stays open for 30 days — bring the questions that come up at work, and Puneet Bhasin, Dr K K Khandelwal and faculty will answer them.", "badge": "Free for every delegate"},
        {"title": "eBook: Who Controls Your Mind?", "text": "Yours to keep on the Oakbridge eReader — the access code arrives with your booking confirmation.", "badge": "Free · worth ₹520"},
    ],
    "agenda": [
        {"time": "10:00", "title": "Welcome & the DPDP Act at a glance", "speaker": "Speaker name"},
        {"time": "11:00", "title": "Consent, notices and data principal rights", "speaker": "Speaker name"},
        {"time": "13:00", "title": "Lunch & networking", "speaker": ""},
        {"time": "14:00", "title": "Building a compliance programme — case studies", "speaker": "Speaker name"},
        {"time": "16:30", "title": "Open Q&A, certificates", "speaker": ""},
    ],
    "trainers": [
        {"name": "Puneet Bhasin", "role": "Designation · one-line bio", "photo": ""},
        {"name": "Dr K K Khandelwal", "role": "Designation · one-line bio", "photo": ""},
    ],
    "faqs": [
        {"q": "Can I get a refund?", "a": "No — bookings are final once paid. If you can't come, a colleague can take your seat free of charge: write to us at least 2 days before the workshop. You agree to this when you tick the Terms & Conditions before paying."},
        {"q": "When do I get the books and eBooks?", "a": "Print books are handed to you at the workshop. eBook access codes for the Oakbridge eReader are emailed to each attendee with the booking confirmation."},
        {"q": "How does the WhatsApp support work?", "a": "We add every attendee's WhatsApp number to a private support channel. For 30 days after the workshop, Puneet Bhasin, Dr K K Khandelwal and faculty answer your questions there."},
        {"q": "Can I book for my colleagues?", "a": "Yes — up to 10 attendees in one booking, each with their own books and eBooks, on one GST invoice. Book 2 or more together and every seat gets the group price."},
    ],
    "terms": "Bookings are final: no refunds or cancellations once paid. If you can't attend, a colleague can take your seat free of charge if you write to us at least 2 days before the workshop; tickets may not be resold. Print books are handed over at the workshop only. eBook codes are for the attendee's personal use on the Oakbridge eReader. By booking you agree to be added to the workshop's WhatsApp support group for 30 days after the event.",
    # The three tick boxes at checkout (Dec 2026, wording from the Academy team). Only the
    # first is required; the other two are optional and unticked (DPDP: consent must be free).
    "consent_text": "I have read and agree to the Terms and Conditions and the Privacy Policy. I understand that bookings are final once paid, and that if I can’t attend, a colleague can take my seat.",
    "whatsapp_consent_text": "Add me to the OakBridge Academy WhatsApp support group for 30 days after the workshop. Members cannot see each other’s numbers, and I can leave at any time.",
    "partner_consent_text": "Share my name, designation, organisation and email with the workshop’s partners so they can contact me. I can withdraw this at any time by writing to bhupendra.yadav@oakbridge.in.",
}
