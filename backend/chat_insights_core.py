"""Asterisk chat insights — the rules, no I/O (Dec 2026).

Admin → Inbox → Asterisk chats → Insights: where Asterisk is failing
customers and what to fix. Two kinds of numbers, kept apart on purpose:

* COUNTED (no AI): conversations, 👍/👎, refused / sent-to-email / errors,
  and LINK HEALTH — every link Asterisk gave ([[go:/path]] directives and
  oakbridge.in URLs), checked against the pages that exist. A wrong link is
  a fact, not an opinion, so no model decides it.
* LABELLED BY AI: each settled conversation gets one topic, an outcome
  (resolved / partly / not resolved), a failure reason and a one-line "gap"
  (what was missing). The model only ever picks from the fixed lists below;
  anything else is thrown away (parse_label) and the conversation is simply
  left unlabelled. Every percentage on the screen is then COUNTED from those
  labels by this file — the model never produces a number.

Then one more model call turns the gaps of the failed conversations (not the
chats themselves) into at most six concrete improvements, also validated.

The chats are already masked when saved (chat_log.mask: emails, phones, PIN
codes, order numbers), so no contact details go to the AI provider.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from typing import Iterable, Optional

TOPICS = {
    "order_status": "Order status / tracking",
    "delivery": "Delivery & shipping",
    "returns_refunds": "Returns, refunds, cancellations",
    "payment": "Payment problems",
    "find_book": "Finding a book / recommendations",
    "book_details": "Book details (edition, contents, author)",
    "ebook": "eBooks",
    "publishing": "Publishing with us / submissions",
    "events": "Events (summit, Vidhi Utsav)",
    "bulk_institutional": "Bulk / institutional orders",
    "account": "Account & sign-in",
    "price_discount": "Prices, discounts, coupons",
    "contact": "Contact / speak to a person",
    "other": "Other",
}
OUTCOMES = ("resolved", "partly", "not_resolved")
REASONS = {
    "none": "—",
    "missing_info": "Asterisk didn't have the information",
    "wrong_info": "Wrong or outdated answer",
    "book_not_found": "Couldn't find the book asked for",
    "policy_limit": "Our policy said no",
    "needs_human": "Needed a person",
    "misunderstood": "Misunderstood the question",
    "technical": "Error / technical problem",
}
GAP_MAX = 140

# Pages Asterisk may send people to. MUST match frontend ChatWidget ROUTES
# (test_chat_insights.py compares the two) — a page the widget doesn't know is
# a dead button for the customer, which is exactly what this screen reports.
KNOWN_PATHS = {"/", "/books", "/events", "/academy", "/digital-solutions", "/authors", "/about", "/contact",
               "/submissions", "/cart", "/terms", "/privacy", "/shipping-policy", "/what-we-do"}
GO_RE = re.compile(r"\[\[go:([^\]]*)\]\]", re.I)
URL_RE = re.compile(r"https?://(?:www\.)?oakbridge\.in(/[^\s)\]\"'<>,]*)?", re.I)
BOOK_PATH_RE = re.compile(r"^/books/([A-Za-z0-9\-]{6,64})/?$")


# ------------------------------------------------------------------ links ---
def links_in(answer: str) -> list[dict]:
    """Every link in one answer: {"kind": "go"|"url", "path": "/x"}."""
    out = []
    for m in GO_RE.finditer(answer or ""):
        out.append({"kind": "go", "path": m.group(1).strip()})
    for m in URL_RE.finditer(answer or ""):
        out.append({"kind": "url", "path": (m.group(1) or "/").rstrip(".")})
    return out


def link_problem(link: dict, book_exists) -> Optional[str]:
    """None if the link works, else why it doesn't. `book_exists(id) -> bool`."""
    path = link["path"]
    if not path.startswith("/"):
        return "not a site path"
    base = path.split("?")[0].split("#")[0]
    if link["kind"] == "go":
        # The widget only follows /books(?…) and the fixed pages; anything else
        # is dropped there, so the customer got no button at all.
        if base == "/books" or base in KNOWN_PATHS:
            return None
        return "Asterisk sent a page the chat can't open"
    if base in KNOWN_PATHS or base.rstrip("/") in KNOWN_PATHS:
        return None
    m = BOOK_PATH_RE.match(base)
    if m:
        return None if book_exists(m.group(1)) else "book page doesn't exist"
    if re.match(r"^/(authors|events|legal|feedback|unsubscribe)(/|$)", base):
        return None
    return "unknown page"


# ------------------------------------------------------------- AI labels ---
LABEL_SYSTEM = (
    "You review one conversation between a customer and Asterisk, the assistant on the Oakbridge Publishing "
    "website (law, tax and academic books, India). Reply with JSON only, no other text:\n"
    '{"topic": "<one of: ' + ", ".join(TOPICS) + '>", '
    '"outcome": "<resolved | partly | not_resolved>", '
    '"reason": "<one of: ' + ", ".join(REASONS) + '>", '
    '"gap": "<max 20 words: what the customer needed that Asterisk did not give; empty if resolved>"}\n'
    "resolved = the customer got what they asked for in the chat. partly = some of it, or only a pointer "
    "(e.g. 'email us'). not_resolved = they didn't. Use reason none only when resolved. Judge only from "
    "the conversation; never invent facts."
)


def label_prompt(turns: list) -> str:
    lines = []
    for t in (turns or [])[:8]:
        lines.append("CUSTOMER: " + " ".join(str(t.get("q") or "").split())[:400])
        lines.append("ASTERISK: " + " ".join(str(t.get("a") or "").split())[:600])
        if t.get("vote") in ("up", "down"):
            lines.append(f"(customer rated this answer {'👍' if t['vote'] == 'up' else '👎'})")
    return "\n".join(lines)


def _json(text: str):
    m = re.search(r"\{.*\}|\[.*\]", text or "", re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except ValueError:
        return None


def parse_label(text: str) -> Optional[dict]:
    """The model's label, or None. Never trusted: every field must be one of
    the fixed values (the gap is trimmed text, shown to staff only)."""
    d = _json(text)
    if not isinstance(d, dict):
        return None
    topic, outcome, reason = d.get("topic"), d.get("outcome"), d.get("reason")
    if topic not in TOPICS or outcome not in OUTCOMES or reason not in REASONS:
        return None
    if outcome == "resolved":
        reason = "none"
    elif reason == "none":
        reason = "missing_info"
    gap = " ".join(str(d.get("gap") or "").split())[:GAP_MAX] if outcome != "resolved" else ""
    return {"topic": topic, "outcome": outcome, "reason": reason, "gap": gap}


SUGGEST_SYSTEM = (
    "You help improve Asterisk, the customer assistant on the Oakbridge Publishing website. Below are short "
    "notes on conversations where customers did NOT get what they needed, grouped by topic with counts. "
    "Reply with JSON only: a list of at most 6 improvements, most impactful first: "
    '[{"title": "<max 8 words>", "why": "<max 25 words, cite the topic and count>", '
    '"fix": "<max 30 words: a concrete change — information to add to Asterisk, a page, a policy line, or a '
    'website change>"}]. Only use what the notes say; do not invent numbers.'
)


def suggest_prompt(failures: list) -> str:
    by: dict = {}
    for f in failures:
        by.setdefault(f["topic"], []).append(f)
    lines = []
    for topic, rows in sorted(by.items(), key=lambda kv: -len(kv[1])):
        lines.append(f"## {TOPICS.get(topic, topic)} — {len(rows)} conversation(s) not fully resolved")
        for r in rows[:15]:
            lines.append(f"- [{REASONS.get(r['reason'], r['reason'])}] {r.get('gap') or '(no note)'}")
    return "\n".join(lines)


def parse_suggestions(text: str) -> list:
    d = _json(text)
    if not isinstance(d, list):
        return []
    out = []
    for s in d[:6]:
        if not isinstance(s, dict):
            continue
        title = " ".join(str(s.get("title") or "").split())[:80]
        why = " ".join(str(s.get("why") or "").split())[:220]
        fix = " ".join(str(s.get("fix") or "").split())[:260]
        if title and fix:
            out.append({"title": title, "why": why, "fix": fix})
    return out


def settled(conv: dict, now_iso: str, quiet_minutes: int = 30) -> bool:
    """Only label a conversation once it has gone quiet, and again only if it
    grew since it was labelled."""
    from datetime import datetime, timedelta
    try:
        last = datetime.fromisoformat(str(conv.get("last_at")).replace("Z", "+00:00"))
        now = datetime.fromisoformat(now_iso.replace("Z", "+00:00"))
    except ValueError:
        return False
    if now - last < timedelta(minutes=quiet_minutes):
        return False
    ai = conv.get("ai") or {}
    return ai.get("n") != conv.get("n")


# ------------------------------------------------------------------- KPIs ---
def pct(a: int, b: int) -> Optional[float]:
    return round(100.0 * a / b, 1) if b else None


def kpis(convs: Iterable[dict], book_exists) -> dict:
    convs = list(convs)
    n = len(convs)
    turns = [t for c in convs for t in (c.get("turns") or [])]
    labelled = [c for c in convs if (c.get("ai") or {}).get("topic")]
    out_c = Counter(c["ai"]["outcome"] for c in labelled)
    topics: dict = {}
    for c in labelled:
        a = c["ai"]
        t = topics.setdefault(a["topic"], {"topic": a["topic"], "label": TOPICS[a["topic"]], "conversations": 0,
                                           "resolved": 0, "partly": 0, "not_resolved": 0, "reasons": Counter()})
        t["conversations"] += 1
        t[a["outcome"]] += 1
        if a["outcome"] != "resolved":
            t["reasons"][a["reason"]] += 1
    topic_rows = []
    for t in topics.values():
        t["resolved_pct"] = pct(t["resolved"], t["conversations"])
        t["top_reason"] = REASONS.get(t["reasons"].most_common(1)[0][0]) if t["reasons"] else None
        t["reasons"] = dict(t["reasons"])
        topic_rows.append(t)
    # Worst first: most unresolved conversations, then lowest resolution rate.
    topic_rows.sort(key=lambda t: (-(t["not_resolved"] + t["partly"]), t["resolved_pct"] or 0))
    reasons = Counter(c["ai"]["reason"] for c in labelled if c["ai"]["outcome"] != "resolved")

    broken, link_total = [], 0
    for c in convs:
        for t in c.get("turns") or []:
            for lk in links_in(t.get("a") or ""):
                link_total += 1
                why = link_problem(lk, book_exists)
                if why:
                    broken.append({"chat_id": c.get("id"), "at": t.get("at"), "path": lk["path"][:200], "kind": lk["kind"], "why": why,
                                   "question": str(t.get("q") or "")[:160]})
    votes_up = sum(1 for t in turns if t.get("vote") == "up")
    votes_down = sum(1 for t in turns if t.get("vote") == "down")
    flags = Counter(f for t in turns for f in (t.get("flags") or []))
    return {
        "conversations": n, "messages": len(turns),
        "labelled": len(labelled), "labelled_pct": pct(len(labelled), n),
        "resolved_pct": pct(out_c["resolved"], len(labelled)),
        "partly_pct": pct(out_c["partly"], len(labelled)),
        "not_resolved_pct": pct(out_c["not_resolved"], len(labelled)),
        "thumbs_up": votes_up, "thumbs_down": votes_down,
        "refused": flags.get("refused", 0), "sent_to_email": flags.get("sent_to_email", 0), "errors": flags.get("error", 0),
        "links": link_total, "broken_links": len(broken), "broken_pct": pct(len(broken), link_total),
        "broken": sorted(broken, key=lambda b: b.get("at") or "", reverse=True)[:50],
        "topics": topic_rows,
        "reasons": [{"reason": r, "label": REASONS[r], "count": k} for r, k in reasons.most_common()],
        "failures": [{"chat_id": c.get("id"), "topic": c["ai"]["topic"], "topic_label": TOPICS[c["ai"]["topic"]],
                      "outcome": c["ai"]["outcome"], "reason": c["ai"]["reason"], "reason_label": REASONS[c["ai"]["reason"]],
                      "gap": c["ai"].get("gap", ""), "first_q": str(((c.get("turns") or [{}])[0]).get("q") or "")[:160],
                      "last_at": c.get("last_at")}
                     for c in sorted(labelled, key=lambda c: c.get("last_at") or "", reverse=True)
                     if c["ai"]["outcome"] != "resolved"][:60],
    }
