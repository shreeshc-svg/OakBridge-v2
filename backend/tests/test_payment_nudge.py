"""Payment reminders for unpaid orders (payment_nudge_core + emailer +
growth.nudge_pass), Nov 2026. Rules and copy run for real; the hourly pass
runs on the fake DB with the sender captured.
Run: python backend/tests/test_payment_nudge.py"""
import ast
import asyncio
import os
import re
import sys
import types
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
BACK = os.path.dirname(HERE)
sys.path.insert(0, BACK)
sys.path.insert(0, HERE)
import payment_nudge_core as pn  # noqa: E402
from _fakedb import DB  # noqa: E402

failed = 0


def check(cond, label):
    global failed
    print(("ok   " if cond else "FAIL ") + label)
    failed += 0 if cond else 1


# Friday 27 Nov 2026, 10:00 IST (04:30 UTC)
NOW = datetime(2026, 11, 27, 4, 30, tzinfo=timezone.utc)
ago = lambda **k: (NOW - timedelta(**k)).isoformat()  # noqa: E731

print("-- when each reminder is due --")
base = {"email": "a@x.in", "payment_status": "pending", "status": "pending"}
check(pn.nudge_step({**base, "created_at": ago(minutes=40)}, NOW) is None, "not before 1 hour")
check(pn.nudge_step({**base, "created_at": ago(minutes=70)}, NOW) == 1, "#1 after an hour")
check(pn.nudge_step({**base, "created_at": ago(minutes=70), "failed_emails_sent": True}, NOW) is None,
      "a FAILED payment already got its email at the time: no #1")
check(pn.nudge_step({**base, "created_at": ago(hours=25), "failed_emails_sent": True}, NOW) == 2, "…they get #2 at 24 h")
check(pn.nudge_step({**base, "created_at": ago(hours=25), "payment_nudge1_at": ago(hours=24)}, NOW) == 2, "#2 at 24 h")
check(pn.nudge_step({**base, "created_at": ago(hours=25), "payment_nudge1_at": ago(hours=24), "payment_link_sent_at": ago(hours=3)}, NOW) is None,
      "a payment link sent by hand 3 h ago: wait (12 h between emails)")
check(pn.nudge_step({**base, "created_at": ago(hours=30), "payment_nudge1_at": ago(hours=29), "payment_nudge2_at": ago(hours=5)}, NOW) is None,
      "never a third")
check(pn.nudge_step({**base, "created_at": ago(hours=80)}, NOW) is None, "older than 3 days: left alone")
check(pn.nudge_step({**base, "created_at": ago(hours=2), "payment_status": "paid"}, NOW) is None, "paid: nothing")
check(pn.nudge_step({**base, "created_at": ago(hours=2), "status": "written_off"}, NOW) is None, "written off: nothing")

print("-- only true urgency --")
order = {"order_number": "OB-1", "full_name": "Asha Rao", "total": 1200, "items": [
    {"book_id": "low", "title": "Insights into the Mediation Act, 2023", "quantity": 1, "price": 716},
    {"book_id": "plenty", "title": "Compulsory English", "quantity": 1, "price": 484},
    {"book_id": "gone", "title": "Sold Out Book", "quantity": 1, "price": 300}]}
books = {"low": {"stock": 3}, "plenty": {"stock": 120}, "gone": {"stock": 0}}
f = pn.nudge_facts(order, books, {"plenty": 14, "low": 1}, "4–7 business days", NOW, 7)
by = {i["book_id"]: i for i in f["items"]}
check(by["low"]["low"] == 3 and by["plenty"]["low"] is None, "“only N left” only when stock really is 1–5")
check(by["plenty"]["popular"] == 14 and by["low"]["popular"] is None, "“N readers bought this” only from ≥ 3 real paid copies")
check(by["gone"]["available"] is False and f["any_available"], "a sold-out book is flagged, the rest still sendable")
check(f["delivered_by"] == "Sat, 5 Dec", f"delivered-by = the last day of the 4–7 day promise, no Sundays, from a Friday-morning order ({f['delivered_by']})")
check(f["link_until"] == "Fri, 4 Dec", "the link's real expiry (7 days)")
check(pn.nudge_facts(order, {"low": {"stock": 0}, "plenty": {"stock": 0}, "gone": {"stock": 0}}, {}, "", NOW, 7)["any_available"] is False,
      "everything sold out -> nothing to send")
check(pn.nudge_facts({"items": [{"book_id": "p"}]}, {"p": {"stock": 2, "pod": True}}, {}, "", NOW, 7)["items"][0]["low"] is None,
      "print-on-demand is never “only N left”")
s1 = pn.nudge_subject(1, f, "Asha", "OB-1")
check(s1 == "Asha, only 3 left of Insights into the Mediation Act, 2023 — your order is one step away", s1)
s2 = pn.nudge_subject(2, f, "Asha", "OB-1")
check(s2.startswith("Going fast: only 3 left of"), s2)
calm = pn.nudge_facts({"items": [{"book_id": "x", "title": "A Book"}]}, {"x": {"stock": 50}}, {}, "", NOW, 7)
check(pn.nudge_subject(1, calm, "", "OB-9") == "Reader, your order OB-9 is one step from done"
      and pn.nudge_subject(2, calm, "Ravi", "OB-9") == "Still want A Book, Ravi? Your order is ready to finish",
      "no real urgency -> no urgency claimed")

print("-- the email --")
for m in ("jobs", "marketing", "marketing_core", "audit", "extensions", "growth_core", "email_manager", "payments"):
    sys.modules.setdefault(m, types.ModuleType(m))
SRC = open(os.path.join(BACK, "emailer.py"), encoding="utf-8").read()
ns = {"_html": __import__("html"), "BRAND_NAVY": "#002B5C", "BRAND_RED": "#CC0033", "BRAND_AMBER": "#F59E0B", "BRAND_GREY": "#4B5563",
      "media_url": lambda u: u}
for node in ast.parse(SRC).body:
    if isinstance(node, ast.FunctionDef) and node.name == "render_payment_nudge_html":
        exec(compile(ast.Module([node], []), "emailer.py", "exec"), ns)
html = ns["render_payment_nudge_html"]({**order, "full_name": "Asha <b>Rao</b>"}, "https://www.oakbridge.in/pay/o1?t=x", f, 1)
check(html.count('href="https://www.oakbridge.in/pay/o1?t=x"') == 2, "two buttons, both the one-click pay link")
check("Only 3 left in stock" in html and "14 readers bought this in the last 30 days" in html and "Just sold out" in html,
      "the true urgency lines are shown")
check("Sat, 5 Dec" in html and "Fri, 4 Dec" in html and "Nothing has been charged" in html, "delivery date, link expiry, nothing charged")
check("<b>Rao</b>" not in html, "names are escaped")
check(not re.search(r"held for you|reserved for you|countdown", html, re.I), "never claims copies are held")

print("-- the hourly pass (fake DB) --")
db = DB()
SENT = []


async def _send(o, url, facts, step, subject):
    SENT.append((o["id"], step, subject, url))
    return True

emailer = types.ModuleType("emailer")
emailer.send_payment_nudge = _send
sys.modules["emailer"] = emailer
pay = types.ModuleType("payments")
pay.PAYMENT_LINK_TTL_DAYS = 7
pay.make_payment_token = lambda oid: "tok"
sys.modules["payments"] = pay
core = types.SimpleNamespace(normalise_email=lambda e: (e or "").strip().lower())
GSRC = open(os.path.join(BACK, "growth.py"), encoding="utf-8").read()
gns = {"db": db, "core": core, "re": re, "timedelta": timedelta, "datetime": datetime, "SITE": "https://www.oakbridge.in",
       "_iso": lambda: NOW.isoformat(), "Optional": __import__("typing").Optional}
for node in ast.parse(GSRC).body:
    if getattr(node, "name", "") in ("nudge_pass", "_mailable"):
        exec(compile(ast.Module([node], []), "growth.py", "exec"), gns)


async def main():
    await db.books.insert_one({"id": "low", "title": "Mediation", "stock": 3})
    await db.books.insert_one({"id": "gone", "title": "Gone", "stock": 0})
    await db.orders.insert_one({"id": "o1", "order_number": "OB-1", "email": "asha@x.in", "full_name": "Asha Rao",
                                "payment_status": "pending", "created_at": ago(minutes=90), "items": [{"book_id": "low", "title": "Mediation", "quantity": 1}]})
    await db.orders.insert_one({"id": "o2", "order_number": "OB-2", "email": "ravi@x.in", "payment_status": "pending",
                                "created_at": ago(minutes=90), "items": [{"book_id": "gone", "title": "Gone", "quantity": 1}]})
    await db.orders.insert_one({"id": "o3", "order_number": "OB-3", "email": "unsub@x.in", "payment_status": "pending",
                                "created_at": ago(minutes=90), "items": [{"book_id": "low", "quantity": 1}]})
    await db.mk_contacts.insert_one({"id": "c3", "email_norm": "unsub@x.in", "email_consent": {"status": "unsubscribed"}})
    await db.orders.insert_one({"id": "o4", "order_number": "OB-4", "email": "Paid@x.in", "payment_status": "pending",
                                "created_at": ago(minutes=90), "items": [{"book_id": "low", "quantity": 1}]})
    await db.orders.insert_one({"id": "o5", "order_number": "OB-5", "email": "paid@x.in", "payment_status": "paid",
                                "created_at": ago(minutes=30), "items": [{"book_id": "low", "quantity": 1}]})
    out = {"nudge": {"sent": 0, "skipped": {}}}

    def skip(kind, why):
        out[kind]["skipped"][why] = out[kind]["skipped"].get(why, 0) + 1

    await gns["nudge_pass"](NOW, out, skip, dry_run=True)
    check(out["nudge"]["sent"] == 1 and not SENT, f"preview counts, sends nothing ({out})")
    out["nudge"] = {"sent": 0, "skipped": {}}
    await gns["nudge_pass"](NOW, out, skip)
    check([s[:2] for s in SENT] == [("o1", 1)] and SENT[0][3] == "https://www.oakbridge.in/pay/o1?t=tok", "only Asha gets #1, with her pay link")
    check(SENT[0][2].startswith("Asha, only 3 left of Mediation"), SENT[0][2])
    sk = out["nudge"]["skipped"]
    check(sk == {"every book sold out": 1, "unsubscribed or bounced": 1, "paid with a later order": 1}, f"the rest skipped, each with its reason ({sk})")
    o1 = await db.orders.find_one({"id": "o1"})
    check(re.match(r"^\d", o1["payment_nudge1_at"]), "the order is marked, so the next hour doesn't send it again")
    await gns["nudge_pass"](NOW, {"nudge": {"sent": 0, "skipped": {}}}, lambda *a: None)
    check(len(SENT) == 1, "running again: no second #1")

asyncio.run(main())
G = re.sub(r'"""[\s\S]*?"""', "", GSRC)
check('"nudge": {"enabled": False}' in G, "ships switched OFF")
check('skip("abandoned", "covered by payment reminders")' in G, "while on, the abandoned-checkout email doesn't also go")
print("\n" + ("ALL PASSED" if not failed else f"{failed} FAILED"))
sys.exit(1 if failed else 0)
