"""Academy page v2 (Dec 2026) — the rules, no I/O. Routes: academy_page.py.

The /academy page is a list of BLOCKS the admin creates, edits, duplicates,
hides, deletes and drags into order. Each block has a type; SCHEMA below says
which fields that type has, and is ALSO what the admin editor draws its forms
from (GET /api/admin/academy-page/schema) — so adding a field here adds it to
Admin with no frontend change, and the page and Asterisk pick it up too.

Everything the admin types is stored as plain text; React escapes it on the
page. Links are the one place a value becomes behaviour, so they are limited to
our own actions, anchors on the page, site paths and https URLs (clean_link).
"""
from __future__ import annotations

import copy
import re
import uuid
from typing import Optional

# field kinds: text (one line) · area (multi-line) · link · image · bool · select · list (of items)
SCHEMA: dict = {
    "intro": {"label": "Academy intro (top of page)", "single": True, "locked": True, "fields": [
        ("logo", "image", "Academy logo"), ("eyebrow", "text", "Small heading"), ("title", "text", "Headline"),
        ("text", "area", "Intro paragraph"),
        ("cta1_label", "text", "Button 1 text"), ("cta1_link", "link", "Button 1 goes to"),
        ("cta2_label", "text", "Button 2 text"), ("cta2_link", "link", "Button 2 goes to"),
        ("facts", "list", "Quick facts", [("big", "text", "Big word"), ("small", "text", "Small line")]),
        ("banner", "image", "Banner — 1200 × 1500 px, portrait 4:5, JPG/WebP under 400 KB; keep words in the centre 80%"),
        ("banner_alt", "text", "Banner description (for screen readers)"), ("banner_link", "link", "Banner click goes to"),
    ]},
    "carousel": {"label": "Rotating carousel", "fields": [
        ("interval", "select", "Rotate every", ["6", "4", "8", "10", "0"]),
        ("slides", "list", "Slides", [
            ("tab", "text", "Tab name"), ("badge", "select", "Badge", ["none", "live", "soon"]), ("kicker", "text", "Small heading"),
            ("title", "text", "Heading"), ("text", "area", "Text"), ("quote", "bool", "Show the heading as a big quote"),
            ("points", "area", "Points — one per line: Title — description"), ("icon", "text", "Icon (emoji)"), ("image", "image", "Picture (optional)"),
            ("button_label", "text", "Button text"), ("button_link", "link", "Button goes to"),
            ("theme", "select", "Colour", ["indigo", "gradient", "white", "lavender"]),
        ]),
    ]},
    "workshop": {"label": "Live workshop card", "single": True, "fields": [
        ("eyebrow", "text", "Small heading"), ("title", "text", "Heading above the card"), ("details_label", "text", "\"Details\" link text"),
    ]},
    "comparison": {"label": "Comparison (e.g. Why DPDP · why now)", "fields": [
        ("eyebrow", "text", "Small heading"), ("title", "text", "Headline"), ("text", "area", "Text"),
        ("now_title", "text", "Side box heading"),
        ("timeline", "list", "Side box timeline", [("big", "text", "Date / figure"), ("small", "text", "Label"), ("hot", "bool", "Highlight")]),
        ("penalty", "text", "Side box line (bold first words: **like this**)"), ("note", "text", "Side box small print"),
        ("before_label", "text", "Left column heading"), ("before_sub", "text", "Left column small line"),
        ("after_label", "text", "Right column heading"), ("after_sub", "text", "Right column small line"),
        ("rows", "list", "Rows", [("aspect", "text", "Aspect"), ("before", "text", "Left"), ("after", "text", "Right")]),
        ("cta_title", "text", "Bottom box heading"), ("cta_text", "text", "Bottom box text"), ("cta_label", "text", "Button text"), ("cta_link", "link", "Button goes to"),
    ]},
    "list": {"label": "Cards / list (e.g. What you'll learn, Who should join)", "fields": [
        ("eyebrow", "text", "Small heading"), ("title", "text", "Headline"), ("text", "area", "Text"),
        ("style", "select", "Style", ["numbered", "cards", "tiles"]), ("columns", "select", "Columns on desktop", ["3", "2", "4"]),
        ("items", "list", "Items", [("icon", "text", "Icon (emoji)"), ("title", "text", "Title"), ("text", "area", "Text"), ("badge", "text", "Badge (optional)")]),
        ("cta_title", "text", "Bottom box heading"), ("cta_text", "text", "Bottom box text"), ("cta_label", "text", "Button text"), ("cta_link", "link", "Button goes to"),
    ]},
    "benefits": {"label": "What you get (items come from the workshop)", "fields": [
        ("eyebrow", "text", "Small heading"), ("title", "text", "Headline"), ("text", "area", "Text"),
    ]},
    "certificate": {"label": "Certificate", "fields": [
        ("eyebrow", "text", "Small heading"), ("title", "text", "Headline"), ("points", "area", "Points — one per line"),
        ("cert_title", "text", "Certificate title"), ("sample_name", "text", "Sample name shown"),
        ("cert_body", "area", "Certificate wording — {workshop} {date} {venue} are filled in"),
        ("signatories", "list", "Signatures", [("name", "text", "Name"), ("role", "text", "Role")]),
        ("cta_label", "text", "Button text"), ("cta_link", "link", "Button goes to"),
    ]},
    "agenda": {"label": "Agenda & trainers (from the workshop)", "fields": [
        ("eyebrow", "text", "Small heading"), ("title", "text", "Headline"),
        ("soon_title", "text", "Shown while there's no agenda — heading"), ("soon_text", "area", "…and text"),
    ]},
    "faq": {"label": "FAQ", "fields": [
        ("eyebrow", "text", "Small heading"), ("title", "text", "Headline"),
        ("include_workshop", "bool", "Include the workshop's FAQs"), ("show_terms", "bool", "Show the workshop's Terms & Conditions"),
        ("items", "list", "Extra questions", [("q", "text", "Question"), ("a", "area", "Answer")]),
    ]},
    "cta": {"label": "Call to action band", "fields": [
        ("eyebrow", "text", "Small heading"), ("title", "text", "Headline"), ("text", "area", "Text"),
        ("button_label", "text", "Button text"), ("button_link", "link", "Button goes to"), ("theme", "select", "Colour", ["indigo", "white"]),
    ]},
    "waitlist": {"label": "Notify-me sign-up", "fields": [
        ("eyebrow", "text", "Small heading"), ("title", "text", "Headline"), ("text", "area", "Text"), ("button_label", "text", "Button text"),
    ]},
    "text": {"label": "Text", "fields": [("eyebrow", "text", "Small heading"), ("title", "text", "Headline"), ("text", "area", "Text")]},
    "image": {"label": "Image", "fields": [
        ("image", "image", "Image"), ("alt", "text", "Description (for screen readers)"), ("caption", "text", "Caption"),
        ("link", "link", "Click goes to"), ("width", "select", "Width", ["wide", "full", "narrow"]),
    ]},
    "quote": {"label": "Quote", "fields": [("text", "area", "Quote"), ("by", "text", "By")]},
}
MAX = {"text": 200, "area": 1500, "link": 300, "image": 500}
MAX_BLOCKS, MAX_ITEMS = 40, 30
NAV_MAX = 30
_ACTIONS = ("register", "waitlist", "")


def clean_link(v) -> str:
    """register · waitlist · #anchor · /site-path · https://… — anything else is
    dropped (a javascript: or data: link must never reach the page)."""
    s = str(v or "").strip()[: MAX["link"]]
    if s in _ACTIONS:
        return s
    if re.fullmatch(r"#[A-Za-z0-9_-]{1,60}", s):
        return s
    if re.fullmatch(r"/(?!/)[A-Za-z0-9/_\-.?=&%#]*", s):
        return s
    if re.fullmatch(r"https://[A-Za-z0-9.-]+(/[^\s<>\"']*)?", s):
        return s
    return ""


def clean_image(v) -> str:
    """Our own uploads (/api/files/…) or an https URL; nothing else."""
    s = str(v or "").strip()[: MAX["image"]]
    if re.fullmatch(r"/api/files/[A-Za-z0-9/_\-.]+", s) or re.fullmatch(r"https://[A-Za-z0-9.-]+/[^\s<>\"']*", s):
        return s
    return ""


def _clean_value(kind: str, v, extra=None):
    if kind == "text":
        return " ".join(str(v or "").split())[: MAX["text"]]
    if kind == "area":
        lines = [" ".join(x.split()) for x in str(v or "").replace("\r", "").split("\n")]
        return "\n".join(lines).strip()[: MAX["area"]]
    if kind == "link":
        return clean_link(v)
    if kind == "image":
        return clean_image(v)
    if kind == "bool":
        return bool(v)
    if kind == "select":
        s = str(v if v is not None else "")
        return s if s in extra else extra[0]
    if kind == "list":
        items = v if isinstance(v, list) else []
        return [clean_fields(extra, x) for x in items[:MAX_ITEMS] if isinstance(x, dict)]
    return None


def clean_fields(fields: list, data: dict) -> dict:
    data = data if isinstance(data, dict) else {}
    out = {}
    for f in fields:
        key, kind = f[0], f[1]
        extra = f[3] if len(f) > 3 else None
        out[key] = _clean_value(kind, data.get(key), extra)
    return out


def new_id() -> str:
    return "b" + uuid.uuid4().hex[:8]


def clean_block(b: dict) -> Optional[dict]:
    t = (b or {}).get("type")
    if t not in SCHEMA:
        return None
    bid = str(b.get("id") or "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{2,40}", bid):
        bid = new_id()
    out = {"id": bid, "type": t, "on": True if SCHEMA[t].get("locked") else bool(b.get("on", True)),
           "nav": " ".join(str(b.get("nav") or "").split())[:NAV_MAX]}
    out.update(clean_fields(SCHEMA[t]["fields"], b.get("data") if isinstance(b.get("data"), dict) else b))
    return out


def clean_page(blocks) -> tuple[Optional[list], Optional[str]]:
    """The saved block list, or (None, why). The intro stays first and can't be
    removed; single-use types (intro, workshop card) appear at most once; ids
    are unique so anchors and the sticky menu can't collide."""
    if not isinstance(blocks, list):
        return None, "Blocks must be a list."
    if len(blocks) > MAX_BLOCKS:
        return None, f"Up to {MAX_BLOCKS} sections."
    out, seen_ids, seen_single = [], set(), set()
    for b in blocks:
        c = clean_block(b if isinstance(b, dict) else {})
        if not c:
            return None, "Unknown section type."
        if SCHEMA[c["type"]].get("single"):
            if c["type"] in seen_single:
                return None, f"Only one \"{SCHEMA[c['type']]['label']}\" section is allowed."
            seen_single.add(c["type"])
        while c["id"] in seen_ids:
            c["id"] = new_id()
        seen_ids.add(c["id"])
        out.append(c)
    intro = [b for b in out if b["type"] == "intro"]
    if not intro:
        return None, "The Academy intro section can't be removed."
    out = intro + [b for b in out if b["type"] != "intro"]
    return out, None


def public_blocks(blocks: list) -> list:
    """What the page shows: switched-on blocks only."""
    return [b for b in blocks or [] if b.get("on", True)]


def page_text(blocks: list, limit: int = 3500) -> str:
    """Every word on the page, flattened, for Asterisk — any field added to the
    schema later is included automatically (strings in any block / item)."""
    out = []

    def walk(v):
        if isinstance(v, str):
            if v and not v.startswith(("/api/files/", "https://", "#")) and v not in ("register", "waitlist", "none", "live", "soon"):
                out.append(v)
        elif isinstance(v, list):
            for x in v:
                walk(x)
        elif isinstance(v, dict):
            for k, x in v.items():
                if k not in ("id", "type", "on", "theme", "style", "columns", "interval", "width", "icon", "logo", "banner", "image"):
                    walk(x)
    for b in public_blocks(blocks):
        walk({k: v for k, v in b.items()})
    text = " | ".join(out)
    return text if len(text) <= limit else text[: limit - 1] + "…"


# ---------------------------------------------------------------- default ---
def _b(t, nav="", **data):
    return {"id": new_id(), "type": t, "on": True, "nav": nav, **data}


def default_page() -> list:
    """The approved v2 design (Dec 2026) as editable blocks. Placeholder wording
    is marked for the team to rewrite in Admin."""
    blocks = [
        _b("intro", logo="", eyebrow="Oakbridge Academy", title="Learn the law from the people who wrote the book.",
           text="Oakbridge Academy is the training arm of Oakbridge Publishing — live workshops, certification tracks and online courses, taught by our authors and leading practitioners, so you can apply the law at work, not just read it.",
           cta1_label="See the live workshop", cta1_link="#workshop", cta2_label="What we offer", cta2_link="#offer",
           facts=[{"big": "Authors", "small": "who wrote the books"}, {"big": "Practical", "small": "cases, templates, checklists"},
                  {"big": "Current", "small": "built on the newest law"}],
           banner="", banner_alt="", banner_link="#workshop"),
        _b("carousel", interval="6", slides=[
            {"tab": "Our mission", "badge": "none", "kicker": "Our mission", "quote": True, "theme": "indigo", "icon": "",
             "title": "To turn the knowledge in our books into skills professionals use at work — taught by the people who wrote them.", "text": "",
             "points": "Taught by our authors — not summaries of their books, the authors themselves.\nPractical, not theoretical — real cases, templates and checklists.\nAlways current — built around the newest Acts, Rules and judgments.",
             "image": "", "button_label": "", "button_link": ""},
            {"tab": "Live workshops", "badge": "live", "kicker": "What we offer · 1", "quote": False, "theme": "gradient", "icon": "🎓",
             "title": "Live workshops", "text": "One-day, in-person sessions with the authors — hands-on, built around your questions. First up: the DPDP Act, 2023 — 5 February 2027.",
             "points": "", "image": "", "button_label": "Register now", "button_link": "register"},
            {"tab": "Certification tracks", "badge": "soon", "kicker": "What we offer · 2", "quote": False, "theme": "white", "icon": "📜",
             "title": "Certification tracks", "text": "Multi-week programmes in Tax, Corporate Law, GST and Governance — taught by practitioners and our authors.",
             "points": "", "image": "", "button_label": "Notify me when it opens", "button_link": "waitlist"},
            {"tab": "Online courses", "badge": "soon", "kicker": "What we offer · 3", "quote": False, "theme": "lavender", "icon": "💻",
             "title": "Self-paced e-learning", "text": "Structured online modules you can work through on your own schedule.",
             "points": "", "image": "", "button_label": "Notify me when it opens", "button_link": "waitlist"},
            {"tab": "Why learn with us", "badge": "none", "kicker": "Why learn with us", "quote": False, "theme": "white", "icon": "",
             "title": "More than a lecture.", "text": "Every programme comes with something to take back to work.",
             "points": "The books behind the course — workshop-only prices on the authors' titles.\nSupport after the day — a WhatsApp channel with the faculty for 30 days.\nCertificates — in your name, signed by the faculty.",
             "image": "", "button_label": "", "button_link": ""},
        ]),
        _b("workshop", eyebrow="Now enrolling", title="Our first live workshop", details_label="Read the full details"),
        _b("comparison", nav="Why DPDP", eyebrow="Why DPDP · why now", title="India has a data protection law now. The clock is running.",
           text="The DPDP Act, 2023 and its Rules replace a patchwork of older provisions with clear duties, real rights for individuals — and a regulator that can levy heavy penalties.",
           now_title="Why now",
           timeline=[{"big": "Aug 2023", "small": "Act passed", "hot": False}, {"big": "Nov 2025", "small": "Rules notified", "hot": False},
                     {"big": "May 2027", "small": "Main duties apply", "hot": True}],
           penalty="**Up to ₹250 crore** penalty for failing to protect personal data.",
           note="Deadline to confirm — a shorter timeline was proposed in 2026.",
           before_label="Before", before_sub="IT Act 2000 §43A + SPDI Rules 2011", after_label="After", after_sub="DPDP Act 2023 + Rules 2025",
           rows=[{"aspect": "Whose data", "before": "Only a narrow list of \"sensitive\" data", "after": "All digital personal data — customers, staff, vendors"},
                 {"aspect": "Consent", "before": "Thin rules; long, vague privacy policies", "after": "Itemised notice; specific, withdrawable consent"},
                 {"aspect": "Breaches", "before": "No duty to tell the people affected", "after": "Report to the Board and every affected person"},
                 {"aspect": "Your rights", "before": "Limited — little right to correct or erase", "after": "Access, correction, erasure, grievance, nomination"},
                 {"aspect": "Regulator", "before": "None dedicated", "after": "Data Protection Board; penalties up to ₹250 crore"}],
           cta_title="The rules are here. The deadline is close.", cta_text="Spend one day getting it right — with the authors of the two leading books on the Act.",
           cta_label="Register now", cta_link="register"),
        _b("list", nav="What you'll learn", eyebrow="What you'll learn", title="Six things you'll be able to do by 5 pm.", text="", style="numbered", columns="3",
           items=[{"icon": "", "badge": "", "title": t, "text": x} for t, x in (
               ("Read the Act and Rules with confidence", "What applies to your organisation — and what doesn't."),
               ("Map personal data and its lawful basis", "Consent and \"legitimate uses\", purpose by purpose."),
               ("Write notices and consent that comply", "Plain-language, itemised, easy to withdraw."),
               ("Handle rights requests and grievances", "Access, correction, erasure, nomination — on time."),
               ("Respond to a data breach", "Who to tell, what to say, and by when."),
               ("Plan your next 90 days", "A roadmap and checklist to take back to work."))],
           cta_title="", cta_text="", cta_label="", cta_link=""),
        _b("list", nav="Who should join", eyebrow="Who should join", title="Built for the people who will make compliance happen.",
           text="If personal data passes through your work, this day is for you.", style="cards", columns="3",
           items=[{"icon": i, "badge": "", "title": t, "text": x} for i, t, x in (
               ("⚖️", "Lawyers & in-house counsel", "Advise clients and your business."), ("🛡️", "Compliance officers & DPOs", "Build and run the programme."),
               ("🔐", "CISOs, CIOs & IT security", "Turn duties into processes."), ("🏢", "Founders & business heads", "Know the risk and what to ask."),
               ("👥", "HR, marketing & customer teams", "Handle people's data right."), ("🎓", "Students & academics", "A practitioner's view of the law."))],
           cta_title="Bringing your team?", cta_text="Every seat drops to the group price when you book 2 or more together — one GST invoice.",
           cta_label="Book for my team", cta_link="register"),
        _b("benefits", nav="What you get", eyebrow="What you get", title="More than a day in the room.", text="Every paying participant gets these — whatever the seat price."),
        _b("certificate", nav="Certificate", eyebrow="Your certificate", title="Proof of what you've learned.",
           points="Printed certificate of completion, handed over on the day\nCompliance certificate recording your DPDP training\nIn your name, signed by the faculty, with your booking number",
           cert_title="Certificate of Completion", sample_name="Asha Rao",
           cert_body="has successfully completed the one-day workshop {workshop} held on {date} at {venue}.",
           signatories=[{"name": "Puneet Bhasin", "role": "Faculty"}, {"name": "Dr K K Khandelwal", "role": "Faculty"}, {"name": "", "role": "For Oakbridge Academy"}],
           cta_label="Earn your certificate — register", cta_link="register"),
        _b("agenda", nav="Agenda", eyebrow="Agenda", title="The day", soon_title="Agenda coming soon",
           soon_text="We're finalising the sessions and speaker line-up — the full agenda will be published here shortly."),
        _b("faq", nav="FAQ", eyebrow="Questions", title="Good to know", include_workshop=True, show_terms=True, items=[]),
        _b("cta", eyebrow="Limited seats", title="Be the person in the room who knows what to do.",
           text="Register now — the price goes up as the workshop gets closer.", button_label="Register now", button_link="register", theme="indigo"),
        _b("waitlist", eyebrow="Coming next from the Academy", title="Certification tracks and online courses.",
           text="Be first to hear when enrolment opens.", button_label="Notify me"),
    ]
    # anchors used by the default buttons
    for b in blocks:
        if b["type"] == "workshop":
            b["id"] = "workshop"
        if b["type"] == "carousel":
            b["id"] = "offer"
    page, why = clean_page(copy.deepcopy(blocks))
    assert not why, why
    return page
