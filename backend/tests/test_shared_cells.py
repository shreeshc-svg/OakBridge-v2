"""Several addresses in one spreadsheet cell (21 Dec 2026).

Before: the importer kept the first address and named the rest in a note
("2 addresses in one cell — kept the first; also there: …"), so 82 addresses
across 7 imports never reached Contacts. Now:

* core.split_cell turns such a cell into one address each, and the importer
  copies the row for each (marketing._split_shared_cells) — same name, phone,
  custom fields; the list and consent come from the import, so they match;
* core.recover_shared_cell reads the dropped ones back out of the old note,
  refusing a possibly cut-off last address (the note was cut at 80 chars);
* marketing._recovery_plan / _approve_recovery stage them for a second
  person's approval and add each to the lists of the contact whose cell it
  shared, with that contact's consent.

Run: python backend/tests/test_shared_cells.py
"""
import ast
import asyncio
import os
import re
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import marketing_core as core  # noqa: E402
from _fakedb import DB  # noqa: E402

failed = 0


def check(cond, label):
    global failed
    print(("ok   " if cond else "FAIL ") + label)
    if not cond:
        failed += 1


print("-- split_cell --")
check(core.split_cell("a@x.com") == ["a@x.com"], "one address: unchanged")
check(core.split_cell("") == [""], "empty cell: unchanged")
check(core.split_cell(None) == [""], "missing cell: empty string")
check(core.split_cell("advsumitkansal@gmail.com, casumitkansal@gmail.com") == ["advsumitkansal@gmail.com", "casumitkansal@gmail.com"],
      "comma-separated: both")
check(core.split_cell("a@x.com / b@y.in; c@z.org") == ["a@x.com", "b@y.in", "c@z.org"], "slash and semicolon")
check(core.split_cell("a@x.com\nb@y.in") == ["a@x.com", "b@y.in"], "one per line inside the cell")
check(core.split_cell("a@x.com (b@y.in)") == ["a@x.com", "b@y.in"], "brackets stripped (the live '(' case)")
check(core.split_cell("Ann <a@x.com>, Bob <b@y.in>") == ["a@x.com", "b@y.in"], "Name <address> pairs")
check(core.split_cell("a@x.com, A@X.com") == ["a@x.com"], "the same address twice: once")
check(core.split_cell("a@@x.com") == ["a@@x.com"], "a broken address is not split — the checker judges it")
check(core.split_cell("john smith@x.com") == ["john smith@x.com"], "one address with a space: not split")
check(core.split_cell("a@x.com, b@y") == ["a@x.com, b@y"], "a part without a dotted domain: not split, left to the checker")

print("-- clean_raw still keeps the first (single-address paths) --")
e, notes = core.clean_raw("a@x.com (b@y.in)")
check(e == "a@x.com", f"first kept ({e})")
check(any("also there: b@y.in" in n for n in notes), f"note names the other without '(' ({notes})")

print("-- recover_shared_cell --")
good, cut = core.recover_shared_cell(["fixed: 2 addresses in one cell — kept the first; also there: casumitkansal@gmail.com", "x"])
check(good == ["casumitkansal@gmail.com"] and cut == [], f"one dropped address read back ({good}, {cut})")
good, cut = core.recover_shared_cell(["fixed: 3 addresses in one cell — kept the first; also there: (b@y.in, c@z.org; removed a doubled dot"])
check(good == ["b@y.in", "c@z.org"], f"several, with a stray '(' and a following fix ({good})")
long_tail = ", ".join(f"person{i}@example.com" for i in range(5))[:80]
good, cut = core.recover_shared_cell([f"fixed: 6 addresses in one cell — kept the first; also there: {long_tail}"])
check(len(long_tail) == 80 and cut and cut[-1] == long_tail.split(", ")[-1], f"cut-off last address refused ({cut})")
check(all(g.endswith("@example.com") for g in good) and len(good) == 3, f"the complete ones kept ({good})")
check(core.recover_shared_cell(["no mx record"]) == ([], []), "no note: nothing")
check(core.recover_shared_cell(None) == ([], []), "no reasons: nothing")

# ---- marketing.py functions, pulled out with ast (it needs the whole app) ----
src = open(os.path.join(os.path.dirname(HERE), "marketing.py"), encoding="utf-8").read()
want = {"_split_shared_cells", "_recovery_plan", "_approve_recovery"}
tree = ast.parse(src)
fns = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in want]
check({f.name for f in fns} == want, "functions found")

calls = []


async def upsert_contact(email, *, name="", phone="", source="", lists=None, email_consent=None, wa_consent=None, **kw):
    calls.append({"email": email, "lists": lists, "email_consent": email_consent, "wa_consent": wa_consent, "source": source})
    norm = email.lower()
    cur = await ns["db"].mk_contacts.find_one({"email_norm": norm}, {"_id": 0})
    if not cur:
        cur = {"id": f"id-{norm}", "email": email, "email_norm": norm, "lists": [], "email_consent": {"status": "none"}}
        await ns["db"].mk_contacts.insert_one(dict(cur))
    upd = {"$addToSet": {"lists": {"$each": lists or []}}}
    if email_consent:
        upd["$set"] = {"email_consent": {"status": email_consent}}
    await ns["db"].mk_contacts.update_one({"id": cur["id"]}, upd)
    return cur


async def verify_emails(raw, **kw):
    return [{"email": r, "input": r, "status": "invalid" if "bad" in r else "valid", "reasons": [], "email_norm": r.lower()} for r in raw]


async def _noop(*a, **k):
    return None

ns = {"core": core, "re": re, "_iso": lambda: "2026-12-21T00:00:00", "upsert_contact": upsert_contact,
      "verify_emails": verify_emails, "audit_log": _noop, "kick_validation": lambda: None, "Optional": __import__("typing").Optional}
exec(compile(ast.Module(body=fns, type_ignores=[]), "<marketing>", "exec"), ns)

print("-- importer: one row per address --")
rows = [{"Email": "a@x.com, b@y.in", "Name": "Ann", "City": "Delhi"}, {"Email": "c@z.org", "Name": "Cy"}]
out, extra = ns["_split_shared_cells"](rows, "Email")
check(extra == 1 and [r["Email"] for r in out] == ["a@x.com", "b@y.in", "c@z.org"], f"split into rows ({out})")
check(out[1]["Name"] == "Ann" and out[1]["City"] == "Delhi", "the extra row keeps name and custom fields")
check(rows[0]["Email"] == "a@x.com, b@y.in", "the original row is not changed")

NOTE = "fixed: 2 addresses in one cell — kept the first; also there: "


async def recovery():
    db = DB()
    ns["db"] = db
    await db.mk_lists.insert_one({"id": "L1", "name": "Boutique Law Firms"})
    await db.mk_lists.insert_one({"id": "L2", "name": "MSME"})
    await db.mk_contacts.insert_one({"id": "s1", "email": "adv@gmail.com", "email_norm": "adv@gmail.com", "name": "Sumit", "phone": "98",
                                     "lists": ["L1", "GONE"], "email_consent": {"status": "subscribed"}, "wa_consent": {"status": "none"},
                                     "reasons": [NOTE + "ca@gmail.com"]})
    await db.mk_contacts.insert_one({"id": "s2", "email": "m@firm.in", "email_norm": "m@firm.in", "lists": ["L2"],
                                     "email_consent": {"status": "none"}, "permission_pending": True, "permission_list": "L2",
                                     "reasons": [NOTE + "n@firm.in, bad@firm.in"]})
    await db.mk_contacts.insert_one({"id": "s3", "email": "q@co.in", "email_norm": "q@co.in", "lists": ["L2"],
                                     "email_consent": {"status": "unsubscribed"}, "reasons": [NOTE + "r@co.in"]})
    await db.mk_list_fields.insert_one({"list_id": "L1", "contact_id": "s1", "fields": {"firm": "Kansal & Co"}})
    p = await ns["_recovery_plan"]()
    by = {x["email"]: x for x in p["plan"]}
    check(sorted(by) == ["bad@firm.in", "ca@gmail.com", "n@firm.in", "r@co.in"], f"every dropped address found ({sorted(by)})")
    check(by["ca@gmail.com"]["lists"] == ["L1"], "joins the first address's lists (deleted lists left out)")
    check(by["ca@gmail.com"]["consent"] == "subscribed" and by["ca@gmail.com"]["name"] == "Sumit", "same consent, same name")
    check(by["n@firm.in"]["consent"] is None and by["n@firm.in"]["perm_list"] == "L2", "permission-pending stays permission-pending")
    check(by["r@co.in"]["consent"] is None and by["r@co.in"]["perm_list"] is None,
          "an unsubscribed first address gives the other no consent at all")

    # Stage like the endpoint does (valid only), then approve.
    staged = [{"import_id": "I", "i": i, "email": x["email"], "name": x["name"], "phone": x["phone"], "lists": x["lists"],
               "sibling_id": x["sibling_id"], "sibling_email": x["sibling_email"], "consent": x["consent"],
               "perm_list": x["perm_list"], "wa": x["wa"], "v": {"status": "valid", "reasons": []}}
              for i, x in enumerate(p["plan"]) if "bad" not in x["email"]]
    await db.mk_import_rows.insert_many(staged)
    await db.mk_imports.insert_one({"id": "I", "kind": "recover", "status": "approving", "by": "a@oakbridge.in"})
    r = await ns["_approve_recovery"]({"id": "I", "kind": "recover", "by": "a@oakbridge.in"}, "I", {"email": "b@oakbridge.in"})
    check(r["saved"] == 3 and r["list_id"] is None, f"saved, no new list ({r})")
    ca = await db.mk_contacts.find_one({"email_norm": "ca@gmail.com"}, {"_id": 0})
    check(ca["lists"] == ["L1"] and ca["email_consent"]["status"] == "subscribed", f"in Boutique Law Firms, subscribed ({ca})")
    f = await db.mk_list_fields.find_one({"list_id": "L1", "contact_id": ca["id"]}, {"_id": 0})
    check(f and f["fields"] == {"firm": "Kansal & Co"}, "the list's {{fields}} copied from the first address")
    n = await db.mk_contacts.find_one({"email_norm": "n@firm.in"}, {"_id": 0})
    check(n.get("permission_pending") is True and n.get("permission_list") == "L2", "permission email first, like its cell-mate")
    rr = await db.mk_contacts.find_one({"email_norm": "r@co.in"}, {"_id": 0})
    check(not rr.get("permission_pending") and rr["email_consent"]["status"] == "none", "no consent, not pending: never mailed")
    check(all("shared a cell with" in c["source"] and "b@oakbridge.in" in c["source"] for c in calls), "source names the cell-mate and approver")
    check((await db.mk_imports.find_one({"id": "I"}, {"_id": 0}))["status"] == "approved", "import marked approved")
    check(await db.mk_import_rows.find_one({"import_id": "I"}, {"_id": 0}) is None, "staged rows removed")

    p2 = await ns["_recovery_plan"]()
    check(sorted(x["email"] for x in p2["plan"]) == ["bad@firm.in"] and p2["already"] == 3,
          f"running it again finds only what was not saved ({[x['email'] for x in p2['plan']]}, already {p2['already']})")

asyncio.run(recovery())

print()
if failed:
    print(f"{failed} assertion(s) failed")
    sys.exit(1)
print("all assertions passed")
