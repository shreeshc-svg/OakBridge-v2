"""Lists & segments → View: add a person, edit their details, remove from the
list (marketing.py adm_list_add_member, adm_list_remove_members,
adm_patch_contact), Dec 2026. The functions are lifted out of marketing.py
and run on the fake DB. Run: python backend/tests/test_list_members.py"""
import asyncio
import os
import re
import sys
from typing import Optional

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from _fakedb import DB  # noqa: E402
import marketing_core as core  # noqa: E402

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
        for c in reversed(type(self).__mro__):
            for kk, v in c.__dict__.items():
                if not kk.startswith("_") and not callable(v):
                    setattr(self, kk, v)
        self.__dict__.update(k)


db, AUD, KICKS = DB(), [], []
ERASED = {"gone@x.com"}


async def audit_log(db_, action, **k):
    AUD.append((action, k.get("meta")))


async def upsert_contact(email, *, name="", phone="", source="", lists=None, by="", **k):
    if email in ERASED:
        return None
    doc = {"id": "c-" + email, "email": email, "email_norm": core.normalise_email(email), "name": name, "phone": phone,
           "lists": list(lists or []), "source": source, "email_consent": {"status": "none"}}
    await db.mk_contacts.insert_one(dict(doc))
    return doc


def _consent(status, source, by=""):
    return {"status": status, "source": source, "by": by}


src = open(os.path.join(os.path.dirname(HERE), "marketing.py"), encoding="utf-8").read()
ns = {"BaseModel": BaseModel, "HTTPException": HTTPException, "admin_router": _Router(), "Depends": lambda *a: None, "require_admin": None,
      "db": db, "re": re, "Optional": Optional, "audit_log": audit_log, "_iso": lambda: "2026-12-04T10:00:00", "core": core,
      "upsert_contact": upsert_contact, "kick_validation": lambda *a, **k: KICKS.append(1), "_consent": _consent}
for a, b in (("class ContactPatch(BaseModel):", '@admin_router.delete("/contacts/{cid}")'),
             ("class ListAddBody(BaseModel):", '@admin_router.get("/lists/{lid}/export")')):
    exec(compile(src[src.index(a):src.index(b)], "marketing.py", "exec"), ns)
U = {"email": "ops@x", "role": "manager"}


async def expect(coro, code, label):
    try:
        await coro
        check(False, label)
    except HTTPException as e:
        check(e.status_code == code, f"{label} ({e.status_code})")


async def run():
    await db.mk_lists.insert_one({"id": "L", "name": "Sellers and Distributors", "kind": "static"})
    await db.mk_lists.insert_one({"id": "S", "name": "Paying customers", "kind": "segment"})
    await db.mk_contacts.insert_one({"id": "k1", "email": "known@x.com", "email_norm": "known@x.com", "name": "", "phone": "",
                                     "lists": [], "email_consent": {"status": "unsubscribed"}})
    Add, Rm, Patch = ns["ListAddBody"], ns["ListRemoveBody"], ns["ContactPatch"]

    r = await ns["adm_list_add_member"]("L", Add(email=" Known@X.com ", name="Ravi", phone="+91 98 (765)"), U)
    k1 = await db.mk_contacts.find_one({"id": "k1"})
    check(not r["new"] and "L" in k1["lists"] and k1["name"] == "Ravi", "existing contact added to the list, empty name filled")
    check(k1["email_consent"]["status"] == "unsubscribed" and r["consent"] == "unsubscribed", "their unsubscribe is untouched")
    r = await ns["adm_list_add_member"]("L", Add(email="new@shop.in", name="New Shop"), U)
    n = await db.mk_contacts.find_one({"email_norm": "new@shop.in"})
    check(r["new"] and n["permission_pending"] is True and n["permission_list"] == "L", "new address: permission email only, no consent")
    check("admin: added to Sellers and Distributors by ops@x" in n["source"] and KICKS, "source says who added them; address check queued")
    await expect(ns["adm_list_add_member"]("L", Add(email="gone@x.com"), U), 409, "erased / removed address can't be re-added by hand")
    await expect(ns["adm_list_add_member"]("L", Add(email="not-an-email"), U), 400, "bad address refused")
    await expect(ns["adm_list_add_member"]("S", Add(email="a@b.com"), U), 400, "can't add to a segment")
    await expect(ns["adm_list_add_member"]("nope", Add(email="a@b.com"), U), 404, "unknown list")

    c = await ns["adm_patch_contact"]("k1", Patch(name="  Ravi Kumar ", phone="+91 98765-43210 x"), U)
    check(c["name"] == "Ravi Kumar" and c["phone"] == "+91 9876543210", "edit name / phone (phone cleaned)")
    check(AUD[-1][0] == "MARKETING_CONTACT_EDITED" and AUD[-1][1]["fields"] == ["name", "phone"], "edits are audited")
    await expect(ns["adm_patch_contact"]("k1", Patch(add_list="S"), U), 400, "can't add someone to a segment via edit either")

    r = await ns["adm_list_remove_members"]("L", Rm(ids=["k1", "c-new@shop.in", "zzz"]), U)
    check(r["removed"] == 2 and "L" not in (await db.mk_contacts.find_one({"id": "k1"}))["lists"], "removed from the list")
    check(await db.mk_contacts.find_one({"id": "k1"}) is not None, "…but still in Contacts")
    check(AUD[-1] == ("MARKETING_LIST_MEMBERS_REMOVED", {"list": "L", "count": 2}), "removal audited")
    await expect(ns["adm_list_remove_members"]("S", Rm(ids=["k1"]), U), 400, "segment members come from rules")
    await expect(ns["adm_list_remove_members"]("L", Rm(ids=[]), U), 400, "nobody selected")


asyncio.run(run())
print(f"\n{failed} FAILED" if failed else "\nALL PASSED")
sys.exit(1 if failed else 0)
