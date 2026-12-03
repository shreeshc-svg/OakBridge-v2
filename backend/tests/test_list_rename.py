"""Rename a marketing list / segment / import (marketing.py adm_rename_list,
adm_rename_import), Dec 2026. The three functions are lifted out of
marketing.py and run on the fake DB (the module itself needs the whole app).
Run: python backend/tests/test_list_rename.py"""
import asyncio
import os
import re
import sys
from typing import Optional

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from _fakedb import DB  # noqa: E402

failed = 0


def check(cond, label):
    global failed
    print(("ok   " if cond else "FAIL ") + label)
    failed += 0 if cond else 1


class HTTPException(Exception):
    def __init__(self, status_code=500, detail=""):
        super().__init__(str(detail))
        self.status_code, self.detail = status_code, detail


class _Router:
    def __getattr__(self, name):
        return lambda *a, **k: (lambda fn: fn)


class BaseModel:
    def __init__(self, **k):
        self.__dict__.update(k)


db, AUD = DB(), []


async def audit_log(db_, action, **k):
    AUD.append((action, k.get("meta")))


src = open(os.path.join(os.path.dirname(HERE), "marketing.py"), encoding="utf-8").read()
chunk = src[src.index("class ListRenameBody(BaseModel):"):src.index('@admin_router.delete("/lists/{lid}")')]
ns = {"BaseModel": BaseModel, "HTTPException": HTTPException, "admin_router": _Router(), "Depends": lambda *a: None,
      "require_admin": None, "db": db, "re": re, "Optional": Optional, "audit_log": audit_log, "_iso": lambda: "2026-12-04T10:00:00"}
exec(compile(chunk, "marketing.py", "exec"), ns)
U = {"email": "ops@x", "role": "manager"}


async def expect(coro, code, label):
    try:
        await coro
        check(False, label)
    except HTTPException as e:
        check(e.status_code == code, f"{label} ({e.status_code})")


async def run():
    await db.mk_lists.insert_one({"id": "l1", "name": "UPSC buyers"})
    await db.mk_lists.insert_one({"id": "l2", "name": "Law firms"})
    await db.mk_imports.insert_one({"id": "i1", "status": "approved", "list_id": "l1", "list_name": "UPSC buyers"})
    await db.mk_imports.insert_one({"id": "i2", "status": "pending", "list_name": "nlu xlsx"})
    R = ns["ListRenameBody"]
    r = await ns["adm_rename_list"]("l1", R(name="  UPSC   buyers 2026 "), U)
    l1 = await db.mk_lists.find_one({"id": "l1"})
    check(r["name"] == "UPSC buyers 2026" and l1["name"] == "UPSC buyers 2026", "list renamed, spaces tidied")
    check(l1["name_history"][0] == {"from": "UPSC buyers", "to": "UPSC buyers 2026", "at": "2026-12-04T10:00:00", "by": "ops@x"}, "old name kept in history")
    check((await db.mk_imports.find_one({"id": "i1"}))["list_name"] == "UPSC buyers 2026", "the import that made it follows")
    check(AUD[-1][0] == "MARKETING_LIST_RENAMED", "audited")
    await expect(ns["adm_rename_list"]("l1", R(name="law FIRMS"), U), 409, "name another list has (any case) refused")
    await expect(ns["adm_rename_list"]("l1", R(name=" x "), U), 400, "too short refused")
    await expect(ns["adm_rename_list"]("nope", R(name="Fine name"), U), 404, "unknown list 404")
    r = await ns["adm_rename_import"]("i2", R(name="NLU Delhi faculty"), U)
    check((await db.mk_imports.find_one({"id": "i2"}))["list_name"] == "NLU Delhi faculty", "pending import renamed (its list will get the name)")
    await expect(ns["adm_rename_import"]("i2", R(name="Law firms"), U), 409, "pending import can't take an existing list's name")
    r = await ns["adm_rename_import"]("i1", R(name="UPSC 2026 buyers"), U)
    check((await db.mk_lists.find_one({"id": "l1"}))["name"] == "UPSC 2026 buyers", "approved import: renames its list")
    await db.mk_imports.update_one({"id": "i2"}, {"$set": {"status": "approving"}})
    await expect(ns["adm_rename_import"]("i2", R(name="Other"), U), 409, "not while it's being approved")
    await db.mk_lists.insert_one({"id": "l3", "name": "a+b (c)"})
    await ns["adm_rename_list"]("l2", R(name="a+b"), U)
    check((await db.mk_lists.find_one({"id": "l2"}))["name"] == "a+b", "regex characters in names are matched literally")


asyncio.run(run())
print(f"\n{failed} FAILED" if failed else "\nALL PASSED")
sys.exit(1 if failed else 0)
