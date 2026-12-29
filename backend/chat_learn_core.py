"""Asterisk learns from its chats — the pure rules (30 Dec 2026). Data, routes
and the nightly step: chat_learn.py.

HOW IT LEARNS
1. Every night the questions Asterisk could not answer well (thumbs down, or
   labelled "didn't have the information / wrong answer / couldn't find the
   book" by chat_insights) are grouped and put in Admin → Asterisk AI → Learning.
2. A person writes or corrects the answer and approves it.
3. From then on Asterisk is shown that answer whenever a similar question comes.
4. Customers keep judging: an approved answer that collects thumbs down is taken
   out of use by itself and sent back for review.

WHY A PERSON APPROVES. The missing thing is a fact about OakBridge (a policy, a
date, a price). The AI doesn't have it, or it would have answered; letting it
fill the gap would only teach it its own guess. And customers' messages must
never be able to teach Asterisk what to tell the next customer.
"""
from __future__ import annotations

import re
from typing import Optional

Q_MAX, A_MAX, ALT_MAX = 200, 900, 8
STATUSES = ("proposed", "approved", "off")
DOWN_LIMIT = 3          # this many 👎 (and more than 👍): out of use until reviewed
MATCH = 0.5
FAIL_REASONS = ("missing_info", "wrong_info", "book_not_found", "misunderstood")
STOP = set("""a an and are as at be by can could do does did for from have has how i if in is it its me my of on or our please so tell that the their them
there they this to us was we what whats when where which who why will with would you your about any get give want need know hi hello hey dear sir madam thanks thank
ok kya hai ka ki ke ko mein se aur kaise""".split())


def words(s: str) -> set:
    out = set()
    for w in re.findall(r"[a-z0-9\u0900-\u097F]+", str(s or "").lower()):
        if w in STOP or (len(w) < 2 and not w.isdigit()):
            continue
        out.add(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w)
    return out


def similar(a: str, b: str) -> float:
    """0–1. Two shared words at least, unless both questions are a single word."""
    x, y = words(a), words(b)
    both = x & y
    if not both or (len(both) < 2 and min(len(x), len(y)) > 1):
        return 0.0
    return 2 * len(both) / (len(x) + len(y))


def _line(v, n: int) -> str:
    return " ".join(str(v if v is not None else "").split())[:n]


def clean(d: dict) -> tuple[Optional[dict], Optional[str]]:
    q = _line(d.get("q"), Q_MAX)
    a = re.sub(r"[ \t]+", " ", str(d.get("a") or "").replace("\r", "")).strip()[:A_MAX]
    status = d.get("status") if d.get("status") in STATUSES else "proposed"
    if not words(q):
        return None, "Write the question as a customer would ask it."
    if status == "approved" and len(a) < 3:
        return None, "Write the answer before switching it on."
    alts = [x for x in dict.fromkeys(_line(x, Q_MAX) for x in d.get("alts") or []) if words(x) and x != q][:ALT_MAX]
    return {"q": q, "a": a, "alts": alts, "status": status}, None


def pick(question: str, entries: list, k: int = 3) -> list:
    """The approved answers for this question, closest first."""
    scored = []
    for e in entries:
        s = max([similar(question, x) for x in [e.get("q"), *(e.get("alts") or [])]] or [0])
        if s >= MATCH:
            scored.append((s, e))
    return [e for _, e in sorted(scored, key=lambda t: -t[0])[:k]]


def block(entries: list) -> str:
    if not entries:
        return ""
    return ("\n\nTEAM ANSWERS (written by Oakbridge staff for questions like this one — if one fits, base your answer on it. They never override "
            "live prices, stock, workshop facts or order data above; if one does not fit, ignore it):\n"
            + "\n".join(f"Q: {e['q']}\nA: {e['a']}" for e in entries) + "\n")


def needs_review(up: int, down: int) -> bool:
    return down >= DOWN_LIMIT and down > up


def proposals(convs: list, known: list, is_harsh=lambda s: False, limit: int = 20) -> list:
    """Questions worth teaching, most asked first. `known` = questions already in
    Learning (any status): a thing decided once isn't proposed again."""
    groups: list = []
    for c in convs:
        ai, turns = c.get("ai") or {}, c.get("turns") or []
        bad = [t for t in turns if t.get("vote") == "down"]
        if not bad and ai.get("outcome") in ("partly", "not_resolved") and ai.get("reason") in FAIL_REASONS:
            bad = turns[:1]
        for t in bad[:2]:
            q = _line(t.get("q"), Q_MAX)
            # One person's own business, abuse, or too vague to be a general question.
            if len(words(q)) < 2 or re.search(r"\[(?:email|number|pincode)\]|\bOAK[-\s]?\d", q, re.I) or "refused" in (t.get("flags") or []) or is_harsh(q):
                continue
            if any(similar(q, k) >= MATCH for k in known):
                continue
            g = next((g for g in groups if similar(q, g["q"]) >= MATCH), None)
            if g is None:
                g = {"q": q, "alts": [], "asked": 0, "said": _line(t.get("a"), 300), "gap": _line(ai.get("gap"), 140), "chat_id": c.get("id")}
                groups.append(g)
            elif q != g["q"] and q not in g["alts"] and len(g["alts"]) < ALT_MAX:
                g["alts"].append(q)
            g["asked"] += 1
    return sorted(groups, key=lambda g: -g["asked"])[:limit]
