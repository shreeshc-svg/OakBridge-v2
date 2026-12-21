"""Undo "lapsed" for contacts who were subscribed and only didn't click a
re-confirm email (marketing.adm_undo_lapse, 21 Dec 2026). Never for people who
never opted in, unsubscribed or complained. Run: python backend/tests/test_undo_lapse.py"""
import ast
import asyncio
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from _fakedb import DB  # noqa: E402

failed = 0


def check(cond, label):
    global failed
    print(("ok   " if cond else "FAIL ") + label)
    failed += 0 if cond else 1


src = open(os.path.join(os.path.dirname(HERE), "marketing.py"), encoding="utf-8").read()
tree = ast.parse(src)
fn = [n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "adm_undo_lapse"]
const = [n for n in tree.body if isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "LAPSE_RECONFIRM_SOURCE" for t in n.targets)]
check(len(fn) == 1 and len(const) == 1, "found")
fn[0].decorator_list = []
AUD = []


async def _audit(db_, action, **k):
    AUD.append((action, k.get("meta")))

db = DB()
ns = {"db": db, "re": re, "audit_log": _audit, "Depends": lambda *a: None, "require_superadmin": None,
      "UndoLapseBody": None, "_consent": lambda st, so, by="": {"status": st, "source": so, "by": by}}
exec(compile(ast.Module(body=const + fn, type_ignores=[]), "<m>", "exec"), ns)
undo = ns["adm_undo_lapse"]


class B:
    def __init__(self, dry_run):
        self.dry_run = dry_run


async def run():
    for i, (st, so) in enumerate([("lapsed", "no reply to re-confirm “Permission request — All customers”"),
                                  ("lapsed", "no reply to re-confirm “X”"),
                                  ("lapsed", "no reply to permission email “Y”"),
                                  ("unsubscribed", "link"), ("complained", "ses"), ("subscribed", "web")]):
        await db.mk_contacts.insert_one({"id": f"c{i}", "email_consent": {"status": st, "source": so}})
    r = await undo(B(True), user={"email": "boss@oakbridge.in"})
    check(r == {"would_restore": 2, "left_never_opted_in": 1}, f"dry run only counts ({r})")
    check((await db.mk_contacts.find_one({"id": "c0"}, {"_id": 0}))["email_consent"]["status"] == "lapsed", "dry run changes nothing")
    r = await undo(B(False), user={"email": "boss@oakbridge.in"})
    check(r["restored"] == 2, f"restored ({r})")
    got = {d["id"]: d["email_consent"]["status"] for d in await db.mk_contacts.find({}, {"_id": 0}).to_list(10)}
    check(got == {"c0": "subscribed", "c1": "subscribed", "c2": "lapsed", "c3": "unsubscribed", "c4": "complained", "c5": "subscribed"},
          f"only re-confirm lapses undone; never-opted-in, unsubscribed, complained untouched ({got})")
    c0 = await db.mk_contacts.find_one({"id": "c0"}, {"_id": 0})
    check("boss@oakbridge.in" in c0["email_consent"]["source"] and c0["email_consent"]["by"] == "boss@oakbridge.in", "who did it is recorded")
    check(AUD and AUD[-1][0] == "MARKETING_LAPSE_UNDONE", "audit-logged")
    r = await undo(B(False), user={"email": "boss@oakbridge.in"})
    check(r["restored"] == 0, "running again does nothing")

asyncio.run(run())
print()
if failed:
    print(f"{failed} check(s) failed")
    sys.exit(1)
print("ALL PASSED")
