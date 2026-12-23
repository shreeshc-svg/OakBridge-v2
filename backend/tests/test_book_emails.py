"""Email design (hero / duo / event blocks) and the fortnightly book emails by
reader type (book_emails_core.py, book_emails.py, marketing.py), Dec 2026.
Run: python backend/tests/test_book_emails.py"""
import ast
import asyncio
import os
import re
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from _fakedb import DB  # noqa: E402
import book_emails_core as B  # noqa: E402
import marketing_core as M  # noqa: E402

failed = 0


def check(cond, label):
    global failed
    print(("ok   " if cond else "FAIL ") + label)
    failed += 0 if cond else 1


BOOK = {"product_type": "book", "stock": 50, "price": 636, "original_price": 795, "cover_image": "/c.jpg", "enabled": True, "publication_year": 2026}
BOOKS = [
    {**BOOK, "id": "med", "title": "Insights into the Mediation Act, 2023", "author": "Dr K K Khandelwal and Sanjeev Kumar Arora", "category": "law", "new_release": True},
    {**BOOK, "id": "con", "title": "Constructive Counsel Series – Construction Mediation – A Practical Handbook on Strategy", "author": "Mehak Oberoi", "category": "law", "new_release": True,
     "description": "<p>A field guide for mediators. It covers strategy &amp; process. More.</p>"},
    {**BOOK, "id": "cmp", "title": "Insights into the Competition Act, 2002", "author": "Dr K K Khandelwal", "category": "law"},
    {**BOOK, "id": "dp", "title": "Practical Guide to Digital Personal Data Protection Act, 2023 – Law and Compliance", "author": "Puneet Bhasin", "category": "law", "new_release": True},
    {**BOOK, "id": "ih", "title": "In-House Matters", "author": "Pramod Rao", "category": "law"},
    {**BOOK, "id": "tx", "title": "A Treatise on the Income Tax Act", "author": "X", "category": "tax", "stock": 3},
    {**BOOK, "id": "mind", "title": "Who Controls Your Mind? Algorithms, Artificial Intelligence", "author": "Puneet Bhasin", "category": "bgr", "new_release": True},
    {**BOOK, "id": "fw", "title": "The Founder’s War", "author": "Ashish Bhatia", "category": "bgr", "new_release": True},
    {**BOOK, "id": "ac", "title": "Physics Vol 1", "author": "Y", "category": "academic"},
    {**BOOK, "id": "nocover", "title": "No Cover", "author": "Z", "category": "bgr", "cover_image": ""},
]

print("-- who is who --")
for name, want in {"Boutique Law Firms": "law", "Senior Advocates for Humour Pack": "law", "GCs & company secretaries": "business", "CFO and Head registration.": "business",
                   "PSUs DPDP Act": "business", "MSME DPDP act": "business", "Legal tech sponsor": "business", "VIDHI UTSAV Customer Data List": None,
                   "Import 05 Nov 2026 10:34": None, "All customers · 21 Dec 2026": None}.items():
    check(B.guess_type(name) == want, f"list {name!r} -> {want}")
check(B.reader_type(["business", "law"], {}) == "law" and B.reader_type([], {}) == "readers", "lists decide; nobody known is a curious reader")
check(B.reader_type(["law"], {"readers": 3, "law": 1}) == "readers", "what they bought beats the list they came from")
check([B.book_type(b) for b in BOOKS[:9]] == ["law", "law", "law", "business", "business", "business", "readers", "readers", None], "books sorted into readers; textbooks are nobody's main book")

print("-- waves --")
ppl = [{"id": f"new{i}", "created_at": "2026-01", "stats": {}} for i in range(3000)] + [{"id": f"sent{i}", "stats": {"sent": 1}} for i in range(2500)] \
    + [{"id": f"open{i}", "stats": {"sent": 1, "clicked": 1}} for i in range(900)] + [{"id": "buyer", "customer": True}]
w = B.assign_waves(ppl)
check(sum(v == 1 for v in w.values()) == 1000 and sum(v <= 2 for v in w.values()) == 2500 and sum(v <= 3 for v in w.values()) == 5000 and max(w.values()) == 4, "1,000 -> 2,500 -> 5,000 -> everyone")
check(w["open0"] == 1 and w["buyer"] == 1 and w["new2999"] == 4 and all(w[f"sent{i}"] <= 3 for i in range(2500)), "readers first, never-mailed imports last")
check(B.wave_order({"stats": {"sent": 1, "opened": 5}})[0] == 1 and B.wave_order({"stats": {"clicked": 1}})[0] == 0, "an open alone doesn't move anyone up: scanners load every picture")
check(B.next_wave(None)[0] == 1 and B.next_wave({"wave": 1, "sent": 1000, "bounced": 5})[0] == 2, "grows after a clean round")
check(B.next_wave({"wave": 2, "sent": 1000, "bounced": 20})[0] == 2 and B.next_wave({"wave": 2, "sent": 0, "bounced": 0})[0] == 2, "2% bounced, or not sent: same size")
check(B.next_wave({"wave": 4, "sent": 9000, "bounced": 10})[0] == 4, "stops at everyone")
check(B.due_day("2026-12-22T09:00:00+00:00") == "2027-01-05" and B.due_day(None) is None, "due 14 days after the last send")

print("-- picking and wording --")
media = lambda u: f"https://api.x{u}"  # noqa: E731
hero, extras = B.pick_books("law", BOOKS, set())
check(hero["id"] == "med" and {b["id"] for b in extras} == {"con", "cmp"}, "law: the approved book leads, two others follow")
hero2, _ = B.pick_books("law", BOOKS, {"med"})
check(hero2["id"] == "con", "a main book is never repeated")
check(B.pick_books("readers", [BOOKS[9], {**BOOKS[6], "stock": 4}], set())[0] is None, "no cover or too few copies: not featured")
e = B.book_email("law", hero, extras, site="https://www.oakbridge.in", media=media, free_delivery=True)
f = B.book_email("law", BOOKS[1], [], site="https://www.oakbridge.in", media=media, free_delivery=False)
check(f["blocks"][0]["title"] == "Construction Mediation" and f["blocks"][0]["note"] == "" and "field guide for mediators" in f["blocks"][1]["text"] and "<p>" not in f["blocks"][1]["text"],
      "any other book: short title, its own description, no free-delivery claim when it isn't free")
check(M.unknown_variables(*M.campaign_texts(e), *M.campaign_texts(f)) == [], "only known {{variables}}")
check(B.short_title(BOOKS[3]["title"]) == "Practical Guide to Digital Personal Data Protection Act, 2023", "long titles cut at the dash, not mid-word")

print("-- the look --")
links = M.collect_links(e["blocks"])
check(links == [f"https://www.oakbridge.in/books/{i}" for i in ("med", "con", "cmp")] or set(links) == {f"https://www.oakbridge.in/books/{i}" for i in ("med", "con", "cmp")}, "every book link is tracked")
H, T = M.render_email(e["blocks"], brand={"logo": "https://www.oakbridge.in/logo.jpg", "footer": "Addr"}, contact={"name": "Asha Verma"},
                      link_for=lambda u: f"T{links.index(u)}", unsubscribe_url="UN")
check(set(re.findall(r'href="(T\d)"', H)) == {"T0", "T1", "T2"} and "https://www.oakbridge.in/books" not in H, "…and nothing links out untracked")
check('bgcolor="#ffffff" style="background:#ffffff;padding:5px"><img' in H, "white frame around the main cover")
pos = [H.index(x) for x in ("NEW IN LAW", "law and practice in one place", 'width="118"', "Insights into the Mediation Act, 2023</td>", "Dr K K Khandelwal and Sanjeev Kumar Arora", "₹636", "See the book")]
check(pos == sorted(pos), "headline, cover, title, author, price, button — in that order, all in the first band")
check(H.count("border-radius:8px\"><a") == 1, "one red button")
check("For law professionals" in H and "logo.jpg" in H and "Insights into the Mediation Act, 2023 — Dr K K" in T and "Unsubscribe: UN" in T, "header, plain-text part, unsubscribe")
evil, _ = M.render_email([{"type": "hero", "tone": "x", "text": "<script>", "title": '"><img src=x>', "author": "<b>", "price": "<i>", "cover": 'https://x/"onerror=1', "url": 'https://x/"><script>'}],
                         brand={}, contact={}, link_for=lambda u: u)
check("<script>" not in evil and "<img src=x>" not in evil and '"onerror' not in evil, "everything typed in is escaped")

print("-- festive offer --")
import promotions_core as pc  # noqa: E402
import marketing_core as mc  # noqa: E402
xp, errs = pc.clean({"label": "Christmas Offer", "kind": "percent", "value": 10, "starts_at": "2026-12-23T00:00", "ends_at": "2027-01-01T23:59", "theme": "christmas"})
fe = B.festive_email(pc.public_view({**xp, "id": "x"}), site="https://www.oakbridge.in")
hero_ = fe["blocks"][0]
check(not errs and hero_["tone"] == "christmas" and hero_["text"] == "Additional 10% off every book" and "till 1 January" in hero_["note"] and [b["type"] for b in fe["blocks"]].count("for_you") == 1, f"filled from the promotion: {hero_['text']} / {hero_['note']}")
h_, t_ = mc.render_email(fe["blocks"], brand={}, contact={"first_name": "Asha", "_picks": []}, link_for=lambda u: u)
check("#0F3D2E" in h_ and "Our gift to you: an additional 10% off every book, over the savings" in t_ and " —  " not in t_ and "Choose your books: https://www.oakbridge.in/books" in t_, "renders with no book on the band, plain text too")
check("you get whichever saves you more" in t_ and B.festive_email(None, site="") is None, "the conditions are said; no offer, no design")

print("-- workshop --")
WS = {"state": "open", "title": "DPDP Readiness Lab", "lead": "Half-day", "date": "2027-02-05", "time_text": "4:00 PM Onwards", "venue": "Constitution Club of India, New Delhi",
      "tier": {"name": "Hot Seat", "price": 3500, "price2": 3200}, "next_tier": {"name": "Early Bird", "price": 4500}, "ladder": [{"price": 3500}, {"price": 7500}], "benefits": [{"title": "Networking Dinner"}]}
we = B.workshop_email(WS, site="https://www.oakbridge.in")
wh, wt = M.render_email(we["blocks"], brand={"academy_logo": "https://a/l.png"}, contact={"name": "Asha V"}, link_for=lambda u: u)
check("Fri, 5 February 2027, 4:00 PM Onwards" in wh and "next price ₹4,500" in wh and "₹7,500" in wh and "a/l.png" in wh, "date, price, next price from the live workshop; Academy logo")
check(wh.index("Book my seat") < wh.index("What you get") and wh.count("/academy/register") == 2 and wh.count("<img") == 1, "button before the details; an empty banner block isn't sent")
check(B.workshop_email({**WS, "state": "sold_out"}, site="s") is None and B.workshop_email(None, site="s") is None, "no design when nothing is on sale")

# ------------------------------------------------ routes on the fake DB ---
db, ALERTS = DB(), []


class HTTPException(Exception):
    def __init__(self, status_code=500, detail=""):
        super().__init__(str(detail))
        self.status_code, self.detail = status_code, detail


class _Router:
    def __init__(self, *a, **k):
        pass

    def __getattr__(self, name):
        return lambda *a, **k: (lambda fn: fn)


class BaseModel:
    def __init__(self, **k):
        self.__dict__.update(k)


def _mod(name, **attrs):
    m = types.ModuleType(name)
    m.__dict__.update(attrs)
    sys.modules[name] = m
    return m


async def _noop(*a, **k):
    return None


async def _alert(kind, msg, **k):
    ALERTS.append(msg)


async def _settings():
    return {"free_ship_threshold": 0}


async def _bulk(coll, pairs, **k):
    for i, upd in pairs:
        await coll.update_one({"id": i}, {"$set": upd})

_mod("fastapi", APIRouter=_Router, HTTPException=HTTPException, Depends=lambda *a, **k: None)
_mod("pydantic", BaseModel=BaseModel)
_mod("audit", audit_log=_noop)
_mod("extensions", db=db, require_admin=None)
_mod("features", get_settings=_settings)
import dbutil  # noqa: E402
dbutil.bulk_set = _bulk
src = open(os.path.join(os.path.dirname(HERE), "marketing.py"), encoding="utf-8").read()
want = {"_rule_parts", "_clean_blocks", "_web_only"}
nodes = [n for n in ast.parse(src).body if (isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in want)
         or (isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "_BLOCK_KEYS")]
mk = _mod("marketing", SITE="https://www.oakbridge.in", _abs_media=media, raise_alert=_alert, core=M, re=re, _rule_emails=_noop, Optional=None)
exec(compile(ast.Module(body=nodes, type_ignores=[]), "<marketing>", "exec"), mk.__dict__)
import book_emails as R  # noqa: E402


async def run():
    for b in BOOKS:
        await db.books.insert_one(dict(b))
    for i, (nm, k) in enumerate([("Boutique Law Firms", "static"), ("CFO and Head", "static"), ("VIDHI UTSAV", "static")]):
        await db.mk_lists.insert_one({"id": f"L{i}", "name": nm, "kind": k})
    ok = {"email_consent": {"status": "subscribed"}, "suppressed": "", "email_status": "verified"}
    for i, lists in enumerate([["L0"], ["L1"], ["L2"], ["L0", "L1"], []]):
        await db.mk_contacts.insert_one({"id": f"c{i}", "email_norm": f"c{i}@x.in", "lists": lists, **ok})
    await db.mk_contacts.insert_one({"id": "no", "email_norm": "no@x.in", "lists": ["L0"], **{**ok, "email_consent": {"status": "none"}}})
    await db.orders.insert_one({"payment_status": "paid", "email": "c1@x.in", "items": [{"book_id": "mind", "quantity": 1}]})
    print("-- making a round --")
    r = await R.make_round("boss@oakbridge.in")
    camps = {c["id"]: c for c in await db.mk_campaigns.find({}, {"_id": 0}).to_list(9)}
    check(len(camps) == 3 and all(c["status"] == "draft" for c in camps.values()) and r["wave"] == 1, "three drafts, nothing sent")
    seen = {}
    for c in camps.values():
        parts = await mk._rule_parts(c["audience"]["rules"])
        ids = sorted(x["id"] for x in await db.mk_contacts.find({"$and": parts}, {"_id": 0, "id": 1}).to_list(20))
        seen[c["audience"]["rules"][0]["kind"]] = ids
    check(seen == {"law": ["c0", "c3"], "business": [], "readers": ["c1", "c2", "c4"]}, f"each person in exactly one type; a buyer by what they bought; no consent, not in ({seen})")
    check(all(c["blocks"][0]["type"] == "hero" and c["links"] for c in camps.values()), "drafts carry the design and its links")
    check(await mk._rule_parts([{"type": "book_round", "kind": "everyone", "wave": 4}]) == [{"book_type": "none"}], "an unknown type matches nobody, never everybody")
    try:
        await R.make_round("x")
        check(False, "second round refused while drafts wait")
    except HTTPException as ex:
        check(ex.status_code == 409, "second round refused while drafts wait")
    check((await R.run_due())["made"] == 0, "the job makes nothing while drafts wait")
    for cid in camps:
        await db.mk_campaigns.update_one({"id": cid}, {"$set": {"status": "sent", "finished_at": "2026-12-01T10:00:00+00:00", "stats": {"sent": 300, "bounced": 1}}})
    d = await R.run_due()
    last = await R._last_round()
    check(d["made"] >= 1 and last["no"] == 2 and last["wave"] == 2 and ALERTS and "ready to check" in ALERTS[-1], f"14 days on: next drafts made, one step bigger, team alerted ({d}, {ALERTS})")
    n2 = [c for c in await db.mk_campaigns.find({}, {"_id": 0}).to_list(20) if c["id"] not in camps]
    check(all(c["status"] == "draft" for c in n2) and not {c["blocks"][0]["book_id"] for c in n2} & {c["blocks"][0]["book_id"] for c in camps.values()}, "new main books each time")
    for c in n2:   # cancelled after some went out, then archived: still a round that happened
        await db.mk_campaigns.update_one({"id": c["id"]}, {"$set": {"status": "cancelled", "deleted": True, "started_at": "2026-12-02T10:00:00+00:00", "stats": {"sent": 100, "bounced": 0}}})
    lr = await R._last_round()
    check(not lr["open"] and lr["sent"] == 100 * len(n2) and lr["last_sent"], "a part-sent, archived round still counts, so the plan carries on")
    await R.set_list_type("L2", types.SimpleNamespace(type="law"), {"email": "a"})
    await R.classify(write=True)
    check((await db.mk_contacts.find_one({"id": "c2"}, {"_id": 0}))["book_type"] == "law", "a list set by hand wins over its name")
    print("-- cleaning blocks --")
    c = mk._clean_blocks([{"type": "duo", "text": "x", "books": [{"title": "A", "url": "javascript:1", "cover": "https://c", "evil": "1"}, "junk", {"title": "B", "url": "https://b"}, {"title": "C"}]},
                          {"type": "hero", "tone": "pink", "url": "ftp://x", "mrp": "₹9"}, {"type": "script"}])
    check(c == [{"type": "duo", "text": "x", "books": [{"title": "A", "cover": "https://c"}]}, {"type": "hero", "tone": "law", "mrp": "₹9"}], f"only known fields and web links kept ({c})")

asyncio.run(run())
print("\nALL PASSED" if not failed else f"\n{failed} check(s) failed")
sys.exit(1 if failed else 0)
