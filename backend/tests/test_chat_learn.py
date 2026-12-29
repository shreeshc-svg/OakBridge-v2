"""Asterisk's Learning tab and the old-log clean-up (chat_learn*.py, log_cleanup.py).

Run: python backend/tests/test_chat_learn.py
"""
import asyncio
import os
import sys
import types
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from _fakedb import DB  # noqa: E402

failed = 0


def check(cond, label):
    global failed
    print(("ok   " if cond else "FAIL ") + label)
    failed += 0 if cond else 1


class HTTPException(Exception):
    def __init__(self, status_code=500, detail=""):
        self.status_code, self.detail = status_code, detail


class _Router:
    def __init__(self, *a, **k):
        pass

    def __getattr__(self, name):
        return lambda *a, **k: (lambda fn: fn)


class BaseModel:
    def __init__(self, **k):
        for kk, v in type(self).__dict__.items():
            if not kk.startswith("_") and not callable(v):
                setattr(self, kk, v)
        self.__dict__.update(k)

    def model_dump(self):
        return dict(self.__dict__)


def mod(name, **a):
    m = types.ModuleType(name)
    m.__dict__.update(a)
    sys.modules[name] = m


db = DB()
JOBS = []


async def _none(*a, **k):
    return None


async def _enq(db_, kind, payload=None, **k):
    JOBS.append((kind, payload))
mod("fastapi", APIRouter=_Router, Depends=lambda *a: None, HTTPException=HTTPException)
mod("pydantic", BaseModel=BaseModel)
mod("extensions", db=db, require_admin=None, require_superadmin=None)
mod("audit", audit_log=_none)
mod("jobs", handler=lambda k: (lambda f: f), enqueue=_enq)
import chat_learn as L  # noqa: E402
import chat_learn_core as C  # noqa: E402

A = {"id": "a1", "q": "Do you give a discount to libraries?", "a": "Yes, write to info@oakbridge.in for library terms.", "alts": ["library discount for colleges"]}
B = {"id": "b1", "q": "Do you ship outside India?", "a": "Not from the website yet.", "alts": []}
print("-- which answer fits --")
for q, want in (("is there any discount for a library", ["a1"]), ("Library discount college", ["a1"]), ("can you ship books outside india", ["b1"]), ("discount on tax books", []), ("hello", []),
                ("what is the price of capital gains tax book", [])):
    check([e["id"] for e in C.pick(q, [A, B])] == want, f"{q!r} -> {want}")
check("TEAM ANSWERS (" in C.block([A]) and C.block([]) == "" and "never override" in C.block([A]), "the model is told they never beat live prices or orders")
print("-- entries --")
check(C.clean({"q": "the?", "a": "x"})[1] and C.clean({"q": "Library terms", "a": "", "status": "approved"})[1], "no real question, or in use without an answer: refused")
check(C.clean({"q": "Library terms", "status": "hacked"})[0]["status"] == "proposed", "an unknown status is never 'in use'")
print("-- what is worth teaching --")
bad = {"outcome": "not_resolved", "reason": "missing_info", "gap": "library terms"}
CV = [{"id": "c1", "ai": bad, "turns": [{"q": "library membership discount available?", "a": "I don't know"}]}, {"id": "c2", "ai": bad, "turns": [{"q": "any library membership discount", "a": "-"}]},
      {"id": "c3", "ai": bad, "turns": [{"q": "where is my order OAK-261224-338CC4 parcel", "a": "-"}]}, {"id": "c4", "ai": bad, "turns": [{"q": "mail me at [email] about price list", "a": "-"}]},
      {"id": "c5", "ai": {"outcome": "resolved", "reason": "none"}, "turns": [{"q": "return policy damaged book", "a": "wrong", "vote": "down"}]},
      {"id": "c6", "ai": {"outcome": "resolved", "reason": "none"}, "turns": [{"q": "all good here friend", "a": "ok"}]},
      {"id": "c7", "ai": bad, "turns": [{"q": "stupid bot library timing", "a": "-"}]}]
import chat_manners  # noqa: E402
P = C.proposals(CV, [], chat_manners.is_harsh)
check([(p["chat_id"], p["asked"]) for p in P] == [("c1", 2), ("c5", 1)], f"grouped, most asked first; no order numbers, contact details or abuse ({[(p['chat_id'], p['asked']) for p in P]})")
check(C.proposals(CV, ["library membership discount"], chat_manners.is_harsh)[0]["chat_id"] == "c5", "already known: not proposed again")


async def run():
    for c in CV:
        await db.asterisk_chats.insert_one({**c, "last_at": datetime.now(timezone.utc).isoformat()})
    r = await L.suggest()
    check(r["proposed"] == 2 and (await L.suggest())["proposed"] == 0, "nightly: two proposals, none twice")
    rows = (await L.list_all())["rows"]
    e = next(x for x in rows if x["chat_id"] == "c1")
    check((await L.context("library membership discount?"))[0] == "", "a proposal is never used")
    U = {"email": "a@oakbridge.in"}
    try:
        await L.edit(e["id"], L.ItemIn(q=e["q"], a="", status="approved"), user=U)
        check(False, "can't be switched on empty")
    except HTTPException as x:
        check(x.status_code == 400, "can't be switched on empty")
    await L.edit(e["id"], L.ItemIn(q=e["q"], a="10% for member libraries.", status="approved"), user=U)
    b, ids = await L.context("is a library membership discount available")
    check("10% for member libraries." in b and ids == [e["id"]], "approved: used at once for a similar question")
    await L.on_vote(ids, "down")
    await L.on_vote(ids, "up", "down")
    n = await db.asterisk_answers.find_one({"id": e["id"]}, {"_id": 0})
    check((n["up"], n["down"]) == (1, 0), "a changed rating moves, it doesn't add up")
    for _ in range(3):
        await L.on_vote(ids, "down")
    n = await db.asterisk_answers.find_one({"id": e["id"]}, {"_id": 0})
    check(n["status"] == "proposed" and "not helpful" in n["why"] and (await L.context("library membership discount"))[1] == [], "three 👎: taken out of use, back for review")
    await L.remove(e["id"], user=U)
    check((await L.suggest())["proposed"] == 0, "deleted: not suggested again")

    print("-- old logs --")
    import log_cleanup as G
    now = datetime.now(timezone.utc)
    d = lambda n: (now - timedelta(days=n))  # noqa: E731
    F = {r[0]: G.rule_filter(r, now) for r in G.RULES}
    from _fakedb import _match
    check(_match({"at": d(20).isoformat()}, F["mk_events"]) and not _match({"at": d(5).isoformat()}, F["mk_events"]), "email notices: 14 days kept")
    check(not _match({"at": d(20).isoformat()}, F["wa_events"]) and _match({"at": d(40).isoformat()}, F["wa_events"]), "WhatsApp notices: 30 days kept")
    check(_match({"finished_at": d(3), "status": "done"}, F["jobs"]) and not _match({"finished_at": d(3), "status": "dead"}, F["jobs"]) and not _match({"status": "queued"}, F["jobs"]), "tasks: only finished ones, 2 days kept")
    check({r[0] for r in G.RULES} == {"mk_events", "wa_events", "jobs"}, "nothing else is ever cleared")
    RAN = []

    async def fake():
        RAN.append(1)
    G.clean = fake
    await G._job({})
    check(not RAN, "nightly does nothing until a super admin switches it on")
    try:
        await G.clean_now(G.CleanIn(confirm="yes"), user=U)
        check(False, "needs DELETE typed")
    except HTTPException as x:
        check(x.status_code == 400 and not JOBS, "needs DELETE typed")
    await G.clean_now(G.CleanIn(confirm="DELETE", nightly=True), user=U)
    check(JOBS == [("log_cleanup", {"manual": True})], "confirmed: runs in the background")
    await G._job({})
    await db.integrations.update_one({"key": "log_cleanup"}, {"$set": {"last": {"at": now.isoformat()}}})
    await G._job({})
    check(len(RAN) == 1, "switched on: once a night, not every minute")

asyncio.run(run())
print("\nALL PASSED" if not failed else f"\n{failed} check(s) failed")
sys.exit(1 if failed else 0)
