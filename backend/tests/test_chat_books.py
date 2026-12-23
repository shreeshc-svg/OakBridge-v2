"""What Asterisk knows about books: finding the right one, editions, comparisons
(chat_books_core.py). Cases are the real ones: titles, editions, years and pages
as in the live catalogue, questions as customers sent them in Dec 2026.

Run: python backend/tests/test_chat_books.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import chat_books_core as C  # noqa: E402

failed = 0


def check(cond, label):
    global failed
    print(("ok   " if cond else "FAIL ") + label)
    failed += 0 if cond else 1


def bk(i, title, author, ed=None, year=2025, pages=300, price=500, stock=10, desc="A book on law in India.", **k):
    return {"id": i, "title": title, "author": author, "edition": ed, "publication_year": year, "pages": pages, "price": price, "stock": stock,
            "description": desc, "subject": "Law", "category": "law", **k}


filler = [bk(f"filler-{n:03}", f"Indian Law Digest Number {n}", f"Author {n}", "1", desc="Treaties, digital economy and taxation in India.") for n in range(60)]
CGT7 = bk("cgt-seven", "Capital Gains Tax Law and Practice, 7th Edition", "T G Suresh", "7", 2024, 552, 1596, 286,
          "<p>A guide.</p> This seventh edition is thoroughly revised and updated to reflect the amendments introduced by the Finance Act (No. 2), 2024.")
CGT6 = bk("cgt-sixth", "Capital Gains Tax Law and Practice, 6th Edition", "TG Suresh", "6", 2023, 532, 1436, 25)
ENV5 = bk("env-fifth", "Environment and Ecology With Disaster Management 5/e", "Majid Husain", "5", 2025, 562, 600, 114, "For the civil services.")
ENV4 = bk("env-forth", "Environment and Ecology with Disaster Management", "Majid Husain", "4", 2024, 570, 600, 657, "For the civil services.")
ITI = bk("intl-tax-1", "International Taxation in India: Treaties, Anti-Avoidance, and the Digital Economy", "Ashish Khetan", None, 2026, 700, 1516, 97)
ENG = bk("english-06", "Compulsory English for IAS (Mains) Examination 6/e", "A P Bhardwaj", None, 2024)
OTHER = bk("cgt-other", "Capital Gains Tax Law and Practice", "Somebody Else", "1", 2020)
HB = bk("form-hard1", "Mediation Handbook", "R Rao", "2", price=900, format_group="fmt-1", format_label="Hardback")
PB = bk("form-pap01", "Mediation Handbook", "R Rao", "2", price=500, format_group="fmt-1", format_label="Paperback")
ALL = filler + [CGT6, CGT7, ENV4, ENV5, ITI, ENG, OTHER, HB, PB]
ids = lambda r: [b["id"] for b in r]  # noqa: E731
ask = lambda m, h="", p="": C.choose(m, h, p, ALL)  # noqa: E731

print("-- finding the book --")
q = "About “International Taxation in India: Treaties, Anti-Avoidance, and the Digital Economy (Hardba”: which edition is this, and what's new in it?"
check(ids(ask(q))[0] == "intl-tax-1", "the 20 Dec question: found behind 60 books that share its words, title cut short")
check(ids(ask("About “Compulsory English for IAS (Mains) Examination 6/e by A P Bhardwaj”: which edition is this, and what's new in it?"))[0] == "english-06", "…and the 18 Dec one, with the author inside the quotes")
check(ids(ask("which edition is this?", p="/books/english-06"))[0] == "english-06", "no title at all: the page they are on")
check(ask("what are your shipping charges?") == [] and ask("where is my parcel?") == [], "a question about nothing in the catalogue brings no books")
check(ids(ask("do you have mediation handbook"))[0] in ("form-hard1", "form-pap01") and len({"form-hard1", "form-pap01"} & set(ids(ask("mediation handbook")))) == 1, "hardback and paperback are one title, not two")
check(C.choose("mediation handbook", "", "", [{**PB, "enabled": False}]) == [], "a book switched off is never mentioned")

print("-- editions --")
r = ask("difference between new and older edition of capital gains tax book by suresh")
check(ids(r)[:2] == ["cgt-seven", "cgt-sixth"] and not C.same_title(CGT7, OTHER), "both editions, newest first; another author's same-named book is not an edition")
t = C.describe(r, "difference between new and older edition", "", ALL)
check("the 7th edition is the latest we sell" in t and "20 more pages (552 against 532)" in t and "Rs 160 more (Rs 1,596 against Rs 1,436)" in t and "published in 2024, the other in 2023" in t, "the differences are worked out in code")
check("Finance Act (No. 2), 2024" in C.whats_new(CGT7) and "<p>" not in t, "what's new comes from our description, whole sentence")
e = C.describe(ask("environment ecology latest edition"), "what changed in the latest edition", "", ALL)
check("8 fewer pages (562 against 570)" in e and "the same price" in e and "We have no list of what changed" in e, "nothing recorded about changes: the model is told so")
check(C.edition_no(ENG) == 6 and C.edition_no(ITI) is None and "edition number not recorded" in C.describe([ITI], q, "", ALL), "edition read from the title; unknown is said to be unknown")
twin = [bk("twin-aaaa1", "Story of the Clan", "X Rao", "1", 2024), bk("twin-aaaa2", "Story of the Clan", "X Rao", "1", 2024)]
clan = [bk("clan-old01", "Story of the Clan", "X Rao", "1", 2021, 350), bk("clan-new01", "Story of the Clan", "X Rao", "1", 2024, 350)]
check("the 2024 one is the latest we sell" in C.describe(clan, "which edition", "", clan), "both recorded as 1st edition: told apart by year")
check("EDITIONS" not in C.describe(twin, "which edition", "", twin), "two records that look alike: no claim about which is newer")

print("-- follow-ups and comparisons --")
check(ids(ask("what is the difference between them?", h="do you have capital gains tax law and practice by suresh"))[:2] == ["cgt-seven", "cgt-sixth"], "a follow-up uses what was asked before")
c = ask("which is better, capital gains tax law and practice or international taxation in india?")
check({"cgt-seven", "intl-tax-1"} <= set(ids(c)), "two books named: both are there")
d = C.describe(c, "which is better", "/books/intl-tax-1", ALL)
check(d.count("THE PAGE THE CUSTOMER IS ON") == 1 and "MRP" not in d, "the page is marked; no invented MRP")
check("Also sold as: Paperback, Rs 500, in stock" in C.describe([HB], "x", "", ALL), "the other format and its price are named")
check(len(C.describe(ALL[:4], "compare these", "", ALL)) < 6000, "stays short enough for the prompt")
for s, w in (({"stock": 0}, "out of stock"), ({"stock": 0, "pod": True}, "printed on demand"), ({"stock": 5, "coming_soon": True}, "not published yet")):
    check(w in C.describe([{**ITI, **s}], "x"), f"availability: {w}")

print("-- wiring --")
f = open(os.path.join(os.path.dirname(HERE), "features.py"), encoding="utf-8").read()
check("_relevant_books(payload.message, hist_text, payload.page" in f and "(BOOK_RULES if books_ctx else" in f, "the chat passes the page and history, and the rules go with the books")
print("\nALL PASSED" if not failed else f"\n{failed} check(s) failed")
sys.exit(1 if failed else 0)
