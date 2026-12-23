"""Which books Asterisk is shown, and what it is told about them (Dec 2026).
Pure rules, no database — called by features._relevant_books.

WHY THIS EXISTS. Our own chat card on every book page offers the question "which
edition is this, and what's new in it?". Asterisk could not answer it: it was
never given an edition, a year or a page count, and it often said "that title
isn't in our catalogue" about the very page the reader was on (20 Dec 2026,
"International Taxation in India", 97 in stock). Two causes: books were read 40
at a time in database order and only THEN ranked, so a common word like "India"
used up the 40 before the right book came; and the page the reader was on was
not looked at.

WHAT IT DOES NOW
* every book is scored, rare words counting more than common ones;
* the book page the chat is open on always comes first;
* "what's the difference?" (no title in it) falls back to what was asked before;
* the other editions of a title come along with it, and THE DIFFERENCES ARE
  WORKED OUT HERE — year, pages, price — not by the model, which is not to be
  trusted with arithmetic or with deciding which edition is newer;
* what changed INSIDE an edition is only ever what our description says. If it
  says nothing, the model is told so in words, because a made-up "new chapter
  on X" would sell somebody the wrong book.
"""
from __future__ import annotations

import html
import math
import re
from typing import Optional

STOP = set("""a an and are as at be by for from in is it its of on or the to with what which who how when where why
book books have has your you does do did about this that these those tell show give summary summarise summarize please there
them they some want need looking search find category list into much many cost price available stock oakbridge recommend
i me my we our can could would should will any all also get buy order between difference differences different differ compare
compared comparison comparisons versus vs better best new newer newest old older oldest latest current previous edition editions
version versions one two three both other whats new changed changes change same or and good right""".split())
_EDITION_Q = re.compile(r"\bedition|\bversion|what.?s new|\blatest\b|\bolder?\b|\bnewer?\b|\d\s*/\s*e\b", re.I)
_COMPARE_Q = re.compile(r"\bcompar|\bdiffer|\bversus\b|\bvs\.?\b|\bbetter\b|\bwhich (one|book|of)\b|\bshould i (buy|get|choose)\b|\bor the\b", re.I)
_PAGE = re.compile(r"^/books/([A-Za-z0-9-]{8,64})/?$")
_ORD = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10}
_ED_IN_TITLE = re.compile(r"\b(\d{1,2})\s*(?:/\s*e\b|(?:st|nd|rd|th)\s+(?:edition|edn?)\b)|\b(" + "|".join(_ORD) + r")\s+edition\b", re.I)


def plain(s) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", str(s or ""))).split())


def _words(s: str) -> list:
    return re.findall(r"[a-z0-9]+", plain(s).lower())


def is_edition_question(message: str) -> bool:
    return bool(_EDITION_Q.search(message or ""))


def is_comparison(message: str) -> bool:
    return bool(_COMPARE_Q.search(message or "")) or is_edition_question(message)


def page_book_id(page: str) -> str:
    m = _PAGE.match((page or "").split("?")[0])
    return m.group(1) if m else ""


def edition_no(b: dict) -> Optional[int]:
    """The book's edition: its own field, else what its title says ("6/e")."""
    m = re.search(r"\d{1,2}", str(b.get("edition") or ""))
    if m:
        return int(m.group(0)) or None
    m = _ED_IN_TITLE.search(b.get("title") or "")
    return (int(m.group(1)) if m.group(1) else _ORD[m.group(2).lower()]) if m else None


def ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def family(b: dict) -> str:
    """The same for every edition of one title: the title without its edition,
    years, brackets or series tail."""
    t = _ED_IN_TITLE.sub(" ", re.sub(r"\([^)]*\)", " ", b.get("title") or ""))
    t = re.sub(r"\b(?:19|20)\d\d(?:\s*[-–]\s*\d{2,4})?\b|\b(?:new|revised|updated)\s+edition\b|\bedition\b", " ", t, flags=re.I)
    return " ".join(_words(t))


def _surnames(b: dict) -> set:
    # "T G Suresh" and "TG Suresh" are one author; initials are dropped.
    return {w for w in _words(b.get("author") or "") if len(w) > 2 and w not in ("and", "prof", "adv", "justice")}


def same_title(a: dict, b: dict) -> bool:
    """Two records of one title. Same words AND a shared author, so two
    different authors' "Contract Law" are never called editions of each other."""
    if a.get("id") == b.get("id") or not family(a) or family(a) != family(b):
        return False
    sa, sb = _surnames(a), _surnames(b)
    return not sa or not sb or bool(sa & sb)


def _same_format_group(a: dict, b: dict) -> bool:
    return bool(a.get("format_group")) and a.get("format_group") == b.get("format_group")


# ------------------------------------------------------------- choosing ---
def _query(text: str) -> list:
    return [w for w in dict.fromkeys(_words(text)) if w not in STOP and (len(w) > 2 or w.isdigit())]


def rank(text: str, books: list) -> list:
    """[(score, book)] best first; books with no match left out."""
    q = _query(text)
    if not q:
        return []
    fields = [(set(_words(b.get("title"))), set(_words(b.get("author"))), set(_words(b.get("subject"))), set(_words(b.get("description")))) for b in books]
    n = len(books) or 1

    def hit(w, ws):   # "contract" finds "contracts", "tax" does not find "taxonomy"
        return w in ws or (len(w) > 3 and (w + "s" in ws or (w.endswith("s") and w[:-1] in ws)))
    idf = {w: math.log(1 + n / (1 + sum(1 for f in fields if any(hit(w, x) for x in f)))) for w in q}
    # The card's question carries the title in quotes, sometimes cut short.
    quoted = [" ".join(_words(x)) for x in re.findall(r"[“\"]([^”\"]{6,})[”\"]", plain(text))]
    out = []
    for b, (t, a, s, d) in zip(books, fields):
        sc = sum(idf[w] * (4 * hit(w, t) + 3 * hit(w, a) + 2 * hit(w, s) + hit(w, d)) for w in q)
        title = " ".join(_words(b.get("title")))
        for x in quoted:
            # Whole words only up to the last, which may be cut in the middle.
            if title and (title.startswith(x) or (len(title) > 8 and x.startswith(title))):
                sc += 100
        if sc > 0:
            out.append((sc, b))
    return sorted(out, key=lambda r: (-r[0], -(int(r[1].get("publication_year") or 0)), str(r[1].get("title"))))


def choose(message: str, history: str, page: str, books: list, limit: int = 5) -> list:
    """The books to show, best first, each followed by its other editions."""
    books = [b for b in books if b.get("enabled", True) is not False]
    pid = page_book_id(page)
    here = next((b for b in books if b.get("id") == pid), None) if pid else None
    r = rank(message, books)
    # Nothing to go on in the message itself ("and the older one?"): use what
    # the customer asked before, and the page they are on.
    if not r and (is_comparison(message) or here):
        r = rank(history, books) if is_comparison(message) else []
    if r:   # drop the tail: one shared word is not a match worth showing
        r = [x for x in r if x[0] >= r[0][0] * 0.25]
    if is_comparison(message):
        limit = min(limit, 4)
    # First the book on the page and the best matches, then room for editions.
    picked, seen = [], set()

    def add(b):
        if b["id"] in seen or any(_same_format_group(b, x) for x in picked):
            return
        seen.add(b["id"])
        picked.append(b)
    for b in ([here] if here else []) + [b for _, b in r]:
        if len(picked) >= limit:
            break
        if b is here:
            add(b)
        # Its editions always come along, newest first, even past the limit.
        for o in sorted([b] + [o for o in books if same_title(b, o)], key=lambda o: (edition_no(o) or 0, int(o.get("publication_year") or 0)), reverse=True):
            add(o)
    return picked


# ------------------------------------------------------------- telling ---
def _availability(b: dict) -> str:
    if b.get("coming_soon"):
        return "not published yet (coming soon / pre-order)"
    if int(b.get("stock") or 0) > 0:
        return "in stock"
    return "printed on demand, can be ordered" if b.get("pod") else "out of stock"


def _pages(b: dict) -> int:
    if b.get("is_volume_set") and b.get("volumes"):
        return sum(int(v.get("pages") or 0) for v in b["volumes"] if isinstance(v, dict))
    return int(b.get("pages") or 0)


def _rs(v) -> str:
    return f"Rs {float(v or 0):,.0f}"


_ED_SENTENCE = re.compile(r"\bedition\b|\bupdated\b|\brevised\b|\bnewly added\b|\bincorporat", re.I)


def whats_new(b: dict) -> str:
    """Our description's own sentences about the edition, or ""."""
    # A dot after a short abbreviation ("No.", "Dr.") is not a sentence's end.
    parts = re.split(r"(?<=[.!?])(?<!\bNo\.)(?<!\bDr\.)(?<!\bvs\.)\s+", plain(b.get("description")))
    return " ".join(p for p in parts if _ED_SENTENCE.search(p))[:500]


def differences(new: dict, old: dict) -> str:
    """The measurable differences between two editions, worked out here."""
    bits = []
    y1, y0 = int(new.get("publication_year") or 0), int(old.get("publication_year") or 0)
    if y1 and y0 and y1 != y0:
        bits.append(f"published in {y1}, the other in {y0}")
    p1, p0 = _pages(new), _pages(old)
    if p1 and p0 and p1 != p0:
        bits.append(f"{abs(p1 - p0)} {'more' if p1 > p0 else 'fewer'} pages ({p1} against {p0})")
    c1, c0 = float(new.get("price") or 0), float(old.get("price") or 0)
    if c1 and c0:
        bits.append("the same price" if c1 == c0 else f"{_rs(abs(c1 - c0))} {'more' if c1 > c0 else 'less'} ({_rs(c1)} against {_rs(c0)})")
    return "; ".join(bits)


def _name(b: dict, by_year: bool = False) -> str:
    """by_year: two printings both recorded as "1st edition" are told apart by year."""
    n = None if by_year else edition_no(b)
    return f"the {ordinal(n)} edition" if n else f"the {b['publication_year']} one" if b.get("publication_year") else "this one"


def describe(books: list, message: str, page: str = "", all_books: Optional[list] = None) -> str:
    """The text block the model answers from."""
    if not books:
        return ""
    deep = is_comparison(message)
    pid, lines = page_book_id(page), []
    for b in books:
        desc = plain(b.get("description"))
        cap = 700 if deep else 260
        if len(desc) > cap:
            desc = desc[:cap].rsplit(" ", 1)[0] + "…"
        n = edition_no(b)
        facts = [f"{ordinal(n)} edition" if n else "edition number not recorded",
                 f"published {b['publication_year']}" if b.get("publication_year") else "", f"{_pages(b)} pages" if _pages(b) else "",
                 plain(b.get("binding")), f"for {plain(b.get('grade'))}" if b.get("grade") else "",
                 f"{_rs(b.get('price'))}" + (f" (MRP {_rs(b['original_price'])})" if float(b.get("original_price") or 0) > float(b.get("price") or 0) else ""),
                 _availability(b)]
        lines.append(f"- {b.get('title', '')} by {b.get('author', '')} [{b.get('subject', '')} / {b.get('category', '')}]"
                     + (" <- THE PAGE THE CUSTOMER IS ON" if b.get("id") == pid else "") + "\n  " + " · ".join(x for x in facts if x))
        also = [o for o in (all_books or []) if o.get("id") != b.get("id") and _same_format_group(o, b)]
        if also:
            lines.append("  Also sold as: " + "; ".join(f"{o.get('format_label') or o.get('binding') or 'another format'}, {_rs(o.get('price'))}, {_availability(o)}" for o in also))
        lines.append(f"  {desc}")
        if deep:
            new = whats_new(b)
            lines.append("  What our description says about this edition: " + (new if new else "nothing. We have no list of what changed."))
    # Editions of one title, side by side.
    done = set()
    for b in books:
        fam = sorted([b] + [o for o in books if same_title(b, o)], key=lambda x: (edition_no(x) or 0, int(x.get("publication_year") or 0)), reverse=True)
        key = frozenset(x["id"] for x in fam)
        if len(fam) < 2 or key in done:
            continue
        done.add(key)
        newest = fam[0]
        if (edition_no(newest), newest.get("publication_year")) == (edition_no(fam[1]), fam[1].get("publication_year")):
            continue   # two records we can't tell apart: claim nothing
        yr = len({edition_no(x) for x in fam}) < len(fam)
        lines.append(f"EDITIONS of \"{newest.get('title')}\": {_name(newest, yr)} is the latest we sell.")
        lines += [f"  {_name(newest, yr)} compared with {_name(o, yr)}: {differences(newest, o) or 'no recorded difference'}." for o in fam[1:]]
    return "\n".join(lines)


RULES = (
    "- BOOK FACTS: if a book is listed under RELEVANT BOOKS, we sell it. Never say it is not in our catalogue. \"This book\" means the one marked "
    "THE PAGE THE CUSTOMER IS ON.\n"
    "- EDITIONS: say which edition is the latest and give only the differences written in the data (year, pages, price, what our description says is "
    "new). If the data has no list of changes, say so plainly and offer info@oakbridge.in; never guess at new chapters or updated law. For exams or "
    "current law you may add that the latest edition is usually the safer choice. If an edition number is not recorded, say that and give the year.\n"
    "- COMPARING BOOKS: compare only books listed in the data, two or three at most. One short line per book (who it suits, what it covers, pages, "
    "price), then one line saying which suits whom. If you don't know what the customer needs, ask one short question. For a book that is not ours, "
    "say you only have details of Oakbridge books; never run another publisher or author down.\n"
    "- FORMAT: plain text only. The chat window shows no Markdown: no **, #, tables or links. Start a new line for each book.\n"
)
