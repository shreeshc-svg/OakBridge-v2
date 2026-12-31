"""Asterisk ⇄ Academy workshop (Dec 2026).

Asterisk is not trained on the workshop. On every chat turn it is handed the
LIVE published workshop — the exact data /academy renders (workshops.public_view)
— so whatever the admin adds or edits is in the very next answer: new FAQs,
benefits, prices, sections, even fields added to the page later (anything in
public_view that this file doesn't format by name is passed on generically,
see _other_details). Nothing is cached, nothing needs retraining.

Rules this file enforces in CODE, not by asking the model nicely:
  * Hidden means hidden: no published workshop -> nothing about it reaches the
    model. Sections switched off in Page layout are left out (Agenda becomes its
    "coming soon" text, exactly like the page).
  * Same disclosures as the page: tier NAMES and prices, never tier dates; the
    seat count only when the page shows "Only N left".
  * A booking is described only to its own people: a signed-in, email-verified
    user whose email is on the booking, or someone who typed the booking number
    AND an email on it. eBook codes, phone numbers, addresses and other
    attendees' emails are never put in the context at all.
"""
from __future__ import annotations

import json
import re
from typing import Optional

from extensions import db

# Asked about the workshop? (the full block costs prompt tokens, so it is sent
# when the conversation or the page is about it; a one-line pointer always goes).
_TOPIC_RE = re.compile(
    r"\b(workshops?|academy|dpdp|data protection|seats?|tickets?|hot ?seat|early ?bird|buzzer|standard seat|attendees?|"
    r"delegates?|register|registration|book(ing)? (a|my|the) seat|certificate|networking|dinner|delegate kit|venue|agenda|"
    r"trainers?|speakers?|whatsapp (group|channel|support)|group price|bhasin|khandelwal|oak[\s-]*ws)\b", re.I)
_WS_NO_RE = re.compile(r"OAK[\s\-_]*WS[\s\-_]*\d{6}[\s\-_]*[0-9A-Z]{4}", re.I)
_EMAIL_IN_TEXT = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

# public_view keys formatted by name below; anything else is new -> _other_details.
_KNOWN = {"id", "slug", "preview", "seats_text", "title", "lead", "date", "time_text", "venue", "capacity", "max_per_booking", "state", "few_left",
          "tier", "next_tier", "ladder", "addons", "free_ebook", "benefits", "agenda", "trainers", "faqs", "terms", "consent_text",
          "seat_gst_rate", "ebook_gst_rate", "layout", "price_card", "agenda_soon", "speakers_head"}


def _inr(v) -> str:
    try:
        return f"₹{float(v):,.0f}"
    except (TypeError, ValueError):
        return "—"


def _norm_no(s: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper())


def _clip(s, n=600) -> str:
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[: n - 1] + "…"


def _other_details(pv: dict) -> list:
    """Fields added to the page after this file was written: passed on as-is
    (compactly) so Asterisk can use them without a code change."""
    out = []
    for k, v in pv.items():
        if k in _KNOWN or v in (None, "", [], {}):
            continue
        val = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, default=str)
        out.append(f"- {k.replace('_', ' ')}: {_clip(val)}")
    return out


def format_workshop(pv: dict) -> str:
    """The published page as plain facts, in the page's own section order."""
    on = {x["key"]: x.get("on", True) for x in pv.get("layout") or []}
    t, nt = pv.get("tier"), pv.get("next_tier")
    state = {"open": "bookings OPEN", "sold_out": "SOLD OUT", "closed": "bookings CLOSED"}.get(pv.get("state"), "bookings not open")
    L = [f"Title: {pv.get('title')}", f"About: {_clip(pv.get('lead'), 400)}" if pv.get("lead") else "",
         f"Date: {pv.get('date')}" + (f", {pv.get('time_text')}" if pv.get("time_text") else ""),
         f"Venue: {pv.get('venue')}" if pv.get("venue") else "",
         f"Status: {state}." + (f" Seats: {pv['seats_text'].replace('{seats}', str(pv.get('capacity')))}." if pv.get("seats_text") else "")
         + (f" Only {pv['few_left']} seats left." if pv.get("few_left") else ""),
         f"Up to {pv.get('max_per_booking')} attendees per booking; no account needed. Every attendee must give full name, an active email, "
         "a WhatsApp number, their state and PIN code. Billing name and GSTIN (optional) go on one GST invoice for the booking."]
    if t:
        g = []
        if t.get("price2"):
            g.append(f"2 attendees {_inr(t['price2'])} each")
        if t.get("price3"):
            g.append(f"3 or more {_inr(t['price3'])} each")
        L.append(f"Seat on sale NOW: {t.get('name')} — {_inr(t.get('price'))} per seat incl. {pv.get('seat_gst_rate', 18):g}% GST"
                 + (f"; group price (applies to EVERY seat in the booking): {', '.join(g)}" if g else "") + ".")
    if nt:
        L.append(f"Next price: {_inr(nt.get('price'))} ({nt.get('name')}) — the price goes up soon (no date is published; never give one).")
    if pv.get("ladder") and on.get("seats", True):
        L.append("Seat types in order (names and prices only — never dates): " + "; ".join(
            f"{x.get('name')} {_inr(x.get('price'))}" + (f" (2: {_inr(x['price2'])} each, 3+: {_inr(x['price3'])} each)" if x.get("price2") and x.get("price3") else "")
            + {"on": " [on now]", "next": " [next]"}.get(x.get("state"), "") for x in pv["ladder"] if x.get("state") != "past") + ". Every seat is the same seat.")
    pc = pv.get("price_card") or {}
    if pc.get("perks"):
        L.append("Highlights: " + "; ".join(pc["perks"]) + ".")
    ad = pv.get("addons") or {}
    if (ad.get("books") or []) and on.get("addons", True):
        L.append("Print books (optional, per attendee, handed over AT the workshop, no GST): " + "; ".join(
            f"{b.get('title')} by {b.get('author')} {_inr(b.get('price'))}" + (f" (MRP {_inr(b['list_price'])})" if (b.get("list_price") or 0) > (b.get("price") or 0) else "")
            for b in ad["books"]) + (f". All books together: {_inr(ad['books_bundle_price'])}." if ad.get("books_bundle_price") else "."))
        if ad.get("ebooks"):
            L.append("eBooks on the Oakbridge eReader (optional; ONLY with the matching print book; incl. GST; access code emailed to that attendee): " + "; ".join(
                f"{e.get('title')} {_inr(e.get('price'))}" for e in ad["ebooks"]) + (f". All eBooks together: {_inr(ad['ebooks_bundle_price'])}." if ad.get("ebooks_bundle_price") else "."))
    if (pv.get("free_ebook") or {}).get("title"):
        L.append(f"Free for every paying attendee: eBook \"{pv['free_ebook']['title']}\" on the Oakbridge eReader — code emailed with the booking confirmation.")
    if pv.get("benefits") and on.get("benefits", True):
        L.append("What every attendee gets: " + " | ".join(f"{b.get('title')}: {_clip(b.get('text'), 200)}" for b in pv["benefits"]))
    if pv.get("trainers"):   # shown on the page wherever the agenda is
        L.append("Speakers: " + "; ".join(f"{p.get('name')}" + (f" — {', '.join(x for x in (p.get('role'), p.get('org')) if x)}" if p.get("role") or p.get("org") else "")
                                      + (f" (covers: {p['topic']})" if p.get("topic") else "") for p in pv["trainers"]))
    else:
        L.append("Speakers: not announced yet (never name or guess any).")
    if on.get("agenda", True) and pv.get("agenda"):
        L.append("Agenda: " + " | ".join(f"{a.get('time')} {a.get('title')}" + (f" ({a['speaker']})" if a.get("speaker") else "") for a in pv["agenda"]))
    elif (pv.get("agenda_soon") or {}).get("title"):
        L.append(f"Agenda: not published yet — {pv['agenda_soon'].get('text') or pv['agenda_soon']['title']} (don't guess sessions or speakers).")
    if on.get("faq", True):
        for f in pv.get("faqs") or []:
            L.append(f"FAQ — Q: {f.get('q')} A: {_clip(f.get('a'), 500)}")
        if pv.get("terms"):
            L.append(f"Terms & Conditions: {_clip(pv['terms'], 900)}")
    L += _other_details(pv)
    return "\n".join(x for x in L if x)


async def _academy_page_text() -> str:
    """The published Academy page (academy_page.py), flattened — every section's
    words, including ones added later. Empty while the page is hidden."""
    d = await db.academy_page.find_one({"id": "main", "published": True}, {"_id": 0, "blocks": 1})
    if not d:
        return ""
    import academy_page_core
    return academy_page_core.page_text(d.get("blocks") or [])


async def _published() -> Optional[dict]:
    import workshops
    ws = await db.workshops.find_one({"published": True}, {"_id": 0}, sort=[("date", 1)])
    return workshops.public_view(ws) if ws else None


def _booking_line(b: dict, ws_title: str, book_titles: dict) -> str:
    att = []
    for a in b.get("attendees") or []:
        codes = a.get("codes") or {}
        code_state = ("eBook access codes: issued and emailed to this attendee" if codes and all(codes.values())
                      else "some eBook codes are still to follow by email" if codes else "no eBook codes")
        books = ", ".join(book_titles.get(k, k) for k in a.get("books") or []) or "none"
        att.append(f"{a.get('name')} (books to collect at the workshop: {books}; {code_state}"
                   + ("; checked in" if a.get("checked_in_at") else "") + ")")
    status = {"paid": f"PAID on {str(b.get('paid_at') or '')[:10]}", "pending": "payment NOT confirmed yet",
              "expired": "NOT paid — the seat hold lapsed, seats released", "cancelled": "CANCELLED", "failed": "NOT paid"}.get(b.get("status"), b.get("status"))
    return (f"Booking {b.get('number')} for {ws_title}: {status}; {b.get('seats')} seat(s), {b.get('tier', {}).get('name')}; "
            f"total {_inr(b.get('total'))}; GST invoice emailed to the booker. Attendees: " + "; ".join(att))


async def _bookings_for(user: Optional[dict], text: str) -> tuple:
    """(lines, note). Only bookings this person has shown are theirs."""
    metas = {}

    async def line(b):
        wid = b["workshop_id"]
        if wid not in metas:
            w = await db.workshops.find_one({"id": wid}, {"_id": 0, "title": 1, "addons": 1}) or {}
            metas[wid] = (w.get("title", "the workshop"), {x.get("key"): x.get("title") for x in (w.get("addons") or {}).get("books") or []})
        return _booking_line(b, *metas[wid])

    # Whole attendee records are read, but _booking_line copies out only name,
    # book titles, code STATUS and check-in — never codes, phones or addresses.
    proj = {"_id": 0, "number": 1, "status": 1, "paid_at": 1, "seats": 1, "tier": 1, "total": 1, "workshop_id": 1, "billing": 1, "attendees": 1}
    lines, seen = [], set()
    if user and user.get("email") and user.get("email_verified"):
        em = user["email"].lower()
        async for b in db.workshop_bookings.find({"$or": [{"billing.email": em}, {"attendees.email": em}], "status": {"$in": ["paid", "pending"]}}, proj).limit(3):
            seen.add(b["number"])
            lines.append(await line(b))
    nums = {_norm_no(m.group(0)) for m in _WS_NO_RE.finditer(text)}
    emails = {e.lower() for e in _EMAIL_IN_TEXT.findall(text)}
    note = ""
    if nums:
        matched = False
        # OAKWS261216ABCD -> OAK-WS-261216-ABCD (the stored form, workshops_core.booking_number)
        wanted = [f"OAK-WS-{n[5:11]}-{n[11:15]}" for n in nums if len(n) == 15]
        async for b in db.workshop_bookings.find({"number": {"$in": wanted}}, proj):
            if b["number"] in seen:
                continue
            owners = {(b.get("billing") or {}).get("email", "").lower()} | {(a.get("email") or "").lower() for a in b.get("attendees") or []}
            if emails & owners:
                matched = True
                lines.append(await line(b))
        if not matched and not lines:
            note = ("The customer gave a workshop booking number but no email that is on that booking. To protect their privacy, ask for "
                    "the email address of the booker or of one of its attendees — never confirm whether the booking exists before that.")
    return lines, note


async def chat_context(message: str, history_text: str = "", user: Optional[dict] = None, page: str = "") -> tuple:
    """(facts_line, block) for the Asterisk system prompt. facts_line always goes
    when a workshop is live (so Asterisk knows it exists); block only when the
    chat is about it — or it's opened on /academy — or a booking is in play."""
    pv = await _published()
    text = f"{history_text}\n{message}"
    lines, note = await _bookings_for(user, text) if (_WS_NO_RE.search(text) or (user and _TOPIC_RE.search(text))) else ([], "")
    page_txt = await _academy_page_text()
    if not pv and not lines and not note and not page_txt:
        return "", ""
    facts = f"- Oakbridge Academy is running a workshop: \"{pv['title']}\" on {pv['date']} — details and booking on /academy.\n" if pv else ""
    about = bool(_TOPIC_RE.search(text)) or (page or "").startswith("/academy") or bool(lines) or bool(note)
    if not about:
        return facts, ""
    block = ""
    if page_txt:
        block += ("\n\nACADEMY PAGE (live wording of /academy — use it for questions about the Academy, its mission and programmes; "
                  "anything marked coming soon is not open yet):\n" + page_txt + "\n")
    if pv:
        block += ("\n\nACADEMY WORKSHOP (live from the /academy page — the ONLY source for workshop answers):\n" + format_workshop(pv) + "\n"
                  "WORKSHOP RULES:\n"
                  "- Answer workshop questions only from the facts above. If something isn't there (parking, dress code, exact room…), "
                  "say it isn't published yet and give info@oakbridge.in.\n"
                  "- Quote prices exactly as above. Never give the dates on which prices change, and never give a seat count unless "
                  "'Only N seats left' appears above.\n"
                  "- Bookings are final — no refunds if the customer can't come, but a colleague can take the seat free of charge: they write to "
                  "info@oakbridge.in with the booking number and the colleague's name, email and WhatsApp number at least 2 days before the workshop. If OakBridge itself cancels or postpones, follow the FAQ and terms above.\n"
                  "- To book: send them to the page with [[go:/academy]] (the form is under 'Register').\n")
    if lines:
        block += ("\nWORKSHOP BOOKINGS OF THIS CUSTOMER (theirs — share only these; never reveal eBook codes, phone numbers or "
                  "addresses; to resend a confirmation or codes, or to change an attendee, ask them to email info@oakbridge.in with the "
                  "booking number):\n" + "\n".join(lines) + "\n")
    elif note:
        block += "\n" + note + "\n"
    return facts, block
