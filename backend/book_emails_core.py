"""Book emails by reader type, and the ready-made designs (Dec 2026). Pure
rules, no database — routes and jobs: book_emails.py. Look: marketing_core
(hero / duo / event blocks). Approved mockup: docs/mockups/growth-plan-dec-2026.html.

THE PLAN (owner, 22 Dec 2026)
* one good book email every two weeks: ONE main book, ONE red button;
* three reader types — law professionals, business & compliance, curious
  readers — each with its own book and voice; one person is exactly one type,
  so nobody ever gets two;
* it grows: about 1,000 people, then 2,500, 5,000, then everyone subscribed,
  moving up only while bounces stay under 2% (sending pauses itself at 4%);
* every email waits as a DRAFT for a person to read and send. Nothing here sends.
"""
from __future__ import annotations

import html
import re
from datetime import date, datetime
from typing import Optional

EVERY_DAYS = 14
WAVES = (1000, 2500, 5000)          # total people up to and including wave 1, 2, 3; wave 4 = everyone
LAST_WAVE = len(WAVES) + 1
GROW_MAX_BOUNCE = 0.02

TYPES = {
    "law": {"label": "Law professionals", "kicker_new": "NEW IN LAW", "kicker": "FROM OUR LAW SHELF", "more": "Also in law",
            "headline": "One for your law shelf"},
    "business": {"label": "Business & compliance", "kicker_new": "NEW FOR YOUR DESK", "kicker": "FOR YOUR DESK", "more": "Also useful at work",
                 "headline": "One to keep on your desk"},
    "readers": {"label": "Curious readers", "kicker_new": "JUST OUT", "kicker": "A GOOD READ", "more": "More good reads",
                "headline": "Your next good read"},
}

# ------------------------------------------------------------ who is who ---
# From the list's name, as the team writes them. An admin can set any list by
# hand (mk_lists.book_type); that always wins over this guess.
_LAW_LIST = re.compile(r"\blaw firms?\b|\badvocates?\b|\blawyers?\b|\bpast law\b|\bjudges?\b", re.I)
_BUSINESS_LIST = re.compile(r"\bGCs?\b|general counsel|\bCFOs?\b|compan(y|ies)|compliance|cyber|\bMSMEs?\b|\bPSUs?\b|\bDPDP\b|secretar|"
                            r"sponsor|exhibitor|legal tech|\bcorporate\b", re.I)


def guess_type(list_name: str) -> Optional[str]:
    """None = the name says nothing (e.g. "Import 05 Nov") -> its people fall
    to their other lists, else to curious readers."""
    n = list_name or ""
    if _LAW_LIST.search(n):
        return "law"
    if _BUSINESS_LIST.search(n):
        return "business"
    return None


# Law titles that a company's legal / compliance desk would buy.
_BUSINESS_BOOK = re.compile(r"data protection|commercial contract|in-?house|general counsel|corporate|compan(y|ies) act|compliance|insolvency|"
                            r"\bGST\b|labour|employment|sexual harassment|\bPOSH\b", re.I)


def book_type(b: dict) -> Optional[str]:
    """Which readers a book is for. Academic textbooks are nobody's main
    book: they sell to courses, not to a general mailing."""
    cat = (b.get("category") or "").strip().lower()
    if cat in ("bgr", "coffee-table"):
        return "readers"
    if cat == "tax":
        return "business"
    if cat == "law":
        return "business" if _BUSINESS_BOOK.search(b.get("title") or "") else "law"
    return None


def reader_type(list_types: list, bought: dict) -> str:
    """One type per person. What they BOUGHT says more than which sheet they
    came from, so it decides first ({type: copies}); then their lists, the more
    specific first; everyone else is a curious reader."""
    best = max(bought.items(), key=lambda kv: kv[1])[0] if bought else None
    if best in TYPES:
        return best
    for t in ("law", "business"):
        if t in list_types:
            return t
    return "readers"


# ----------------------------------------------------------------- waves ---
def wave_order(c: dict) -> tuple:
    """Safest first: people who bought or clicked before, then
    addresses our mail already reached, then addresses never mailed — a freshly
    imported list is where bounces come from (2.8% on the DPDP company lists
    against 0.1% on the 15 December book email), so it joins last.

    Opens don't count: company mail scanners load every picture, so the first
    round (22 Dec 2026) went to 710 business addresses and only 92 law ones."""
    st = c.get("stats") or {}
    engaged = bool(st.get("clicked") or c.get("customer"))
    reached = bool(st.get("sent"))
    return (0 if engaged else 1 if reached else 2, c.get("created_at") or "", c.get("id") or "")


def assign_waves(contacts: list) -> dict:
    """{contact id: wave 1–4}. Contacts already sorted or not; cumulative caps."""
    out = {}
    for i, c in enumerate(sorted(contacts, key=wave_order)):
        out[c["id"]] = next((w + 1 for w, cap in enumerate(WAVES) if i < cap), LAST_WAVE)
    return out


def next_wave(last: Optional[dict]) -> tuple:
    """(wave, why) for the next round. `last` = {"wave", "sent", "bounced"} of
    the previous round, None for the first."""
    if not last:
        return 1, "First round: about 1,000 people, those who bought or clicked before first."
    w, sent, bounced = int(last.get("wave") or 1), int(last.get("sent") or 0), int(last.get("bounced") or 0)
    if not sent:
        return w, "The last round wasn't sent, so the size stays the same."
    rate = bounced / sent
    if rate >= GROW_MAX_BOUNCE:
        return w, f"{rate:.1%} of the last round bounced (the limit to grow is {GROW_MAX_BOUNCE:.0%}), so the size stays the same."
    if w >= LAST_WAVE:
        return LAST_WAVE, "Everyone subscribed."
    return w + 1, f"Only {rate:.1%} of the last round bounced, so it can grow."


def due_day(last_sent_iso: Optional[str]) -> Optional[str]:
    """The IST-agnostic calendar day the next round is due (YYYY-MM-DD)."""
    if not last_sent_iso:
        return None
    try:
        return date.fromordinal(datetime.fromisoformat(last_sent_iso).date().toordinal() + EVERY_DAYS).isoformat()
    except ValueError:
        return None


# ----------------------------------------------------------------- books ---
def _buyable(b: dict, least: int) -> bool:
    return b.get("product_type") in (None, "", "book") and not b.get("is_volume_set") and b.get("enabled", True) is not False \
        and bool(b.get("cover_image")) and float(b.get("price") or 0) > 0 and int(b.get("stock") or 0) >= least


HERO_STOCK = 10   # the main book of a mailing to thousands: never one with 3 copies left


def pick_books(kind: str, books: list, used: set) -> tuple:
    """(main book or None, [two smaller ones]) for one reader type. The main
    book is never one already used as a main book; books with their own wording
    (COPY) come first, then new releases, then the newest titles."""
    mine = [b for b in books if book_type(b) == kind]
    order = lambda b: (copy_rank(b, kind), not b.get("new_release"), b.get("release_rank") if isinstance(b.get("release_rank"), (int, float)) else 9999,  # noqa: E731
                       -int(b.get("publication_year") or 0), str(b.get("title") or ""))
    mine.sort(key=order)
    hero = next((b for b in mine if b["id"] not in used and _buyable(b, HERO_STOCK)), None)
    if not hero:
        return None, []
    rest = [b for b in mine if b["id"] != hero["id"] and _buyable(b, 1)]
    rest.sort(key=lambda b: b["id"] in used)      # stable: unused ones first
    return hero, rest[:2]


# ------------------------------------------------------------------ copy ---
# The approved wording for the first round. Any other book gets the plain
# wording below, built only from its own record — nothing is claimed about a
# book that its record or cover doesn't say. The team edits every draft anyway.
COPY = [
    {"kind": "law", "rx": r"insights into the mediation act", "kicker": "NEW IN LAW", "headline": "The Mediation Act, 2023: law and practice in one place",
     "subject": "{{first_name|Reader}}, the Mediation Act in one book", "preheader": "Law and practice together, by Dr K K Khandelwal",
     "body": "Hi {{first_name|there}}, a comprehensive guide to the law and practice of mediation in India, with a foreword by Justice Kalpesh Satyendra Jhaveri.",
     "label": "See the book"},
    {"kind": "business", "rx": r"practical guide to digital personal data protection", "kicker": "DATA PROTECTION", "headline": "DPDP questions landing on your desk?",
     "subject": "DPDP: what your team needs to know", "preheader": "A practical guide to the law and compliance",
     "body": "Hi {{first_name|there}}, this guide takes you through the Act and what compliance means in practice.", "label": "See the book"},
    {"kind": "readers", "rx": r"who controls your mind", "kicker": "NOT IN YOUR FEED", "headline": "You pick the reel. Or does the reel pick you?",
     "subject": "Your algorithm knows you a little too well", "preheader": "Who is choosing what you see, read and buy?",
     "body": "Hi {{first_name|there}}, a book on algorithms, artificial intelligence and the battle for human autonomy. Best read with your phone in another room.",
     "label": "Take back control"},
]


def _copy_for(b: dict, kind: str) -> Optional[dict]:
    return next((c for c in COPY if c["kind"] == kind and re.search(c["rx"], b.get("title") or "", re.I)), None)


def copy_rank(b: dict, kind: str) -> int:
    return 0 if _copy_for(b, kind) else 1


def short_title(title: str) -> str:
    """"Constructive Counsel Series – Construction Mediation – A Practical…" is
    too long for a subject line or a small card: cut at the first long dash or
    colon that leaves something meaningful, else at a word."""
    t = " ".join((title or "").split())
    for part in re.split(r"\s[–—-]\s|:\s|(?<=\?)\s", t):
        if len(part) >= 8 and not re.search(r"\bseries$", part, re.I):
            t = part
            break
    if len(t) > 66:
        t = t[:64].rsplit(" ", 1)[0] + "…"
    return t


def _plain(s: str) -> str:
    s = re.sub(r"<(br|/p|/div|/li)[^>]*>", " ", s or "", flags=re.I)
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", s)).split())


def first_sentences(s: str, cap: int = 220) -> str:
    """The opening of a description, whole sentences only, up to `cap`."""
    out = ""
    for x in re.split(r"(?<=[.!?])\s+", _plain(s)):
        if out and len(out) + len(x) + 1 > cap:
            break
        out = f"{out} {x}".strip()
        if len(out) >= cap * 0.6:
            break
    return out if len(out) <= cap else out[:cap - 1].rsplit(" ", 1)[0] + "…"


def rupees(v) -> str:
    try:
        n = float(v or 0)
    except (TypeError, ValueError):
        return ""
    return f"₹{n:,.0f}" if n > 0 else ""


def _book_fields(b: dict, site: str, media) -> dict:
    price, mrp = rupees(b.get("price")), rupees(b.get("original_price"))
    return {"book_id": b["id"], "author": " ".join((b.get("author") or "").split())[:90], "price": price,
            "mrp": mrp if float(b.get("original_price") or 0) > float(b.get("price") or 0) else "",
            "cover": media(b.get("cover_image") or ""), "url": f"{site}/books/{b['id']}"}


def book_email(kind: str, hero: dict, extras: list, *, site: str, media, free_delivery: bool) -> dict:
    """{name, subject, preheader, blocks} — the ready draft for one reader type."""
    T, c = TYPES[kind], _copy_for(hero, kind) or {}
    short = short_title(hero.get("title") or "")
    body = c.get("body") or first_sentences(hero.get("description") or "")
    blocks = [{"type": "hero", "tone": kind, "kicker": c.get("kicker") or (T["kicker_new"] if hero.get("new_release") else T["kicker"]),
               "text": c.get("headline") or T["headline"], "title": short if len(hero.get("title") or "") > 70 else hero.get("title") or "",
               "note": "Free delivery" if free_delivery else "", "label": c.get("label") or "See the book", **_book_fields(hero, site, media)}]
    if body:
        blocks.append({"type": "text", "text": body})
    if extras:
        blocks.append({"type": "duo", "text": T["more"], "books": [{"title": short_title(b.get("title") or ""), **_book_fields(b, site, media)} for b in extras]})
    return {"name": f"{T['label']} — {short}", "subject": c.get("subject") or f"{{{{first_name|Reader}}}}, meet “{short}”",
            "preheader": c.get("preheader") or (f"By {hero['author']}" if hero.get("author") else T["headline"]), "blocks": blocks}


# -------------------------------------------------------------- workshop ---
def long_day(iso: str) -> str:
    """"Fri, 5 February 2027" — spelled out by hand: %-d is not portable."""
    try:
        d = date.fromisoformat(str(iso)[:10])
    except ValueError:
        return ""
    return f"{d:%a}, {d.day} {d:%B %Y}"


def workshop_email(ws: Optional[dict], *, site: str) -> Optional[dict]:
    """The Academy workshop invitation, filled from the live workshop
    (workshops.public_view), so date, venue and today's price are right on the
    day it is used. None when no workshop is on sale."""
    if not ws or ws.get("state") != "open" or not ws.get("tier"):
        return None
    tier, nxt = ws["tier"], ws.get("next_tier") or {}
    top = max([float(t.get("price") or 0) for t in ws.get("ladder") or []] or [0])
    price = float(tier.get("price") or 0)
    dpdp = bool(re.search(r"\bDPDP\b|data protection", f"{ws.get('title')} {ws.get('lead')}", re.I))
    when = ", ".join(x for x in (long_day(ws.get("date") or ""), (ws.get("time_text") or "").strip()) if x)
    note = " · ".join(x for x in (tier.get("name") or "", f"next price {rupees(nxt.get('price'))}" if float(nxt.get("price") or 0) > price else "") if x)
    benefits = [_plain(b.get("title") or "") for b in ws.get("benefits") or [] if b.get("title")][:5]
    group = rupees(tier.get("price2")) if tier.get("price2") and float(tier["price2"]) < price else ""
    url = f"{site}/academy/register"
    blocks = [
        {"type": "event", "text": "Is your company ready for the DPDP Act?" if dpdp else ws.get("title") or "", "when": when, "where": ws.get("venue") or "",
         "body": "Hi {{first_name|there}}, " + (f"join the {ws.get('title')}: half a day with the experts." if dpdp else (ws.get("lead") or "join us at our next workshop.")),
         "price": rupees(price), "mrp": rupees(top) if top > price else "", "note": note, "label": "Book my seat", "url": url},
        # Empty until the team drops a banner in; an image block without a picture isn't sent.
        {"type": "image", "alt": ws.get("title") or "", "url": url},
    ]
    if benefits:
        blocks.append({"type": "text", "text": "**What you get**\n" + "\n".join(f"✓ {b}" for b in benefits)})
    blocks.append({"type": "button", "label": "Book my seat", "url": url})
    blocks.append({"type": "text", "text": (f"Coming as a team? Every seat is {group} from 2 people. " if group else "") + "Questions? Call 88003 37299 or reply to this email."})
    return {"name": f"Academy workshop — {ws.get('title')}", "subject": "Is your company ready for the DPDP Act?" if dpdp else f"You're invited: {ws.get('title')}",
            "preheader": " · ".join(x for x in (long_day(ws.get("date") or ""), ws.get("venue") or "", f"{rupees(price)} {tier.get('name') or ''}".strip()) if x), "blocks": blocks}


# --------------------------------------------------------- festive offer ---
def festive_email(promo: Optional[dict], *, site: str) -> Optional[dict]:
    """The email for a store-wide offer (promotions_core.public_view), so the
    amount, conditions and last day are always what checkout really does. Below
    the offer: three books picked for each reader ("for_you")."""
    if not promo or not promo.get("offer"):
        return None
    xmas = promo.get("theme") == "christmas"
    pct = f"{promo['value']:g}% off" if promo.get("kind") == "percent" else f"{rupees(promo['value'])} off"
    last = ""
    try:
        d = datetime.fromisoformat(promo["ends_at"]).date()   # public_view gives it in India time
        last = f"{d.day} {d:%B}"
    except (KeyError, TypeError, ValueError):
        pass
    offer, url = promo["offer"], f"{site}/books"
    blocks = [
        {"type": "hero", "tone": "christmas" if xmas else "readers", "kicker": "MERRY CHRISTMAS FROM OAKBRIDGE" if xmas else promo["label"].upper(),
         "text": f"{offer}", "note": "No code needed" + (f" · till {last}" if last else ""), "label": "Choose your books", "url": url},
        {"type": "text", "text": "Hi {{first_name|there}}, " + ("wishing you a happy Christmas and a new year full of good reading. " if xmas else "")
            + f"Our gift to you: {'an ' + offer[0].lower() + offer[1:] if offer.startswith('Additional') else offer}, over the savings already marked on the site. It comes off by itself at checkout."},
        {"type": "for_you", "text": "Picked for you", "count": 3},
        {"type": "button", "label": "See all books", "url": url},
        {"type": "text", "text": "Gift hampers and pre-orders are not part of the offer. If you also have a coupon, you get whichever saves you more."},
    ]
    return {"name": f"{promo['label']} — {pct}", "subject": f"{{{{first_name|Reader}}}}, a Christmas gift: {pct} your books" if xmas else f"{promo['label']}: {offer}",
            "preheader": " · ".join(x for x in ("No code needed", f"till {last}" if last else "", "it comes off at checkout") if x), "blocks": blocks}
