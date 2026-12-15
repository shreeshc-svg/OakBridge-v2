"""Asterisk chat insights (chat_insights_core + chat_insights.py), Dec 2026.
Fake DB; the AI is a stub. Run: python backend/tests/test_chat_insights.py"""
import asyncio
import os
import re
import sys
import types
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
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
        super().__init__(str(detail))
        self.status_code, self.detail = status_code, detail


class _Router:
    def __init__(self, *a, **k):
        pass

    def __getattr__(self, name):
        return lambda *a, **k: (lambda fn: fn)


def _mod(name, **attrs):
    m = types.ModuleType(name)
    m.__dict__.update(attrs)
    sys.modules[name] = m
    return m


class LLMError(Exception):
    pass


db, CALLS, REPLIES = DB(), [], []


async def _chat(system, messages, temperature=0.4):
    CALLS.append((system, messages))
    r = REPLIES.pop(0) if REPLIES else '{"topic": "other", "outcome": "resolved", "reason": "none", "gap": ""}'
    if r == "DOWN":
        raise LLMError("down")
    return r


async def _audit(db_, action, **k):
    pass


_handlers = {}
_mod("jobs", handler=lambda kind: (lambda fn: _handlers.setdefault(kind, fn)),
     enqueue=lambda *a, **k: asyncio.sleep(0, result="job"))
_mod("fastapi", APIRouter=_Router, HTTPException=HTTPException, Depends=lambda *a, **k: None)
_mod("audit", audit_log=_audit)
_mod("extensions", db=db, require_admin=None)
_mod("llm", chat=_chat, LLMError=LLMError)
import chat_insights_core as core  # noqa: E402
import chat_insights as ci  # noqa: E402

print("-- links --")
L = core.links_in("Visit our page. [[go:/submissions]] or https://www.oakbridge.in/books/abc123def. Also https://oakbridge.in/nope.")
check([(x["kind"], x["path"]) for x in L] == [("go", "/submissions"), ("url", "/books/abc123def"), ("url", "/nope")], "finds directives and site URLs")
exists = lambda b: b == "abc123def"  # noqa: E731
check(core.link_problem({"kind": "go", "path": "/submissions"}, exists) is None, "[[go:/submissions]] is a working link (the chat shows a button)")
check(core.link_problem({"kind": "go", "path": "/books?search=tax%20law"}, exists) is None, "search links work")
check(core.link_problem({"kind": "go", "path": "/careers"}, exists) == "Asterisk sent a page the chat can't open", "unknown go page = broken")
check(core.link_problem({"kind": "url", "path": "/books/abc123def"}, exists) is None
      and core.link_problem({"kind": "url", "path": "/books/zzzzzzzz"}, exists) == "book page doesn't exist", "book URLs checked against real books")
check(core.link_problem({"kind": "url", "path": "/nope"}, exists) == "unknown page", "unknown page")
widget = open(os.path.join(ROOT, "frontend", "src", "lib", "chatRoutes.js"), encoding="utf-8").read()
block = widget[widget.index("export const ROUTES = {"):widget.index("};", widget.index("export const ROUTES = {"))]
check(set(re.findall(r'"(/[^"]*)":', block)) == core.KNOWN_PATHS, "KNOWN_PATHS matches the chat widget's ROUTES")

print("-- AI labels are never trusted --")
check(core.parse_label('{"topic": "order_status", "outcome": "not_resolved", "reason": "missing_info", "gap": "Wanted courier name"}')
      == {"topic": "order_status", "outcome": "not_resolved", "reason": "missing_info", "gap": "Wanted courier name"}, "valid label kept")
check(core.parse_label('{"topic": "weather", "outcome": "resolved", "reason": "none"}') is None, "topic outside the list -> dropped")
check(core.parse_label('{"topic": "payment", "outcome": "great", "reason": "none"}') is None, "outcome outside the list -> dropped")
check(core.parse_label("sure! here you go") is None, "not JSON -> dropped")
check(core.parse_label('{"topic": "payment", "outcome": "resolved", "reason": "wrong_info", "gap": "x"}')["reason"] == "none",
      "resolved always has reason none and no gap")
check(len(core.parse_label('{"topic": "payment", "outcome": "partly", "reason": "none", "gap": "' + "a" * 500 + '"}')["gap"]) == core.GAP_MAX,
      "gap trimmed; partly with reason none -> missing_info")
check(core.parse_suggestions('[{"title": "Add courier names", "why": "8 order chats", "fix": "Feed tracking data"}, {"title": ""}, 5]')
      == [{"title": "Add courier names", "why": "8 order chats", "fix": "Feed tracking data"}], "suggestions validated")
check(core.parse_suggestions("nope") == [], "bad suggestions -> none")


async def main():
    now = datetime.now(timezone.utc)
    old = (now - timedelta(hours=2)).isoformat()
    fresh = (now - timedelta(minutes=5)).isoformat()
    await db.books.insert_one({"id": "abc123def"})
    await db.asterisk_chats.insert_one({"id": "c1", "n": 1, "last_at": old, "turns": [
        {"q": "where is my order", "a": "I can't see couriers. Email us at info@oakbridge.in", "at": old, "flags": ["sent_to_email"], "vote": "down"}]})
    await db.asterisk_chats.insert_one({"id": "c2", "n": 1, "last_at": old, "turns": [
        {"q": "i want my work to be published", "a": "Visit submissions. [[go:/submissions]]", "at": old, "flags": [], "vote": "up"}]})
    await db.asterisk_chats.insert_one({"id": "c3", "n": 1, "last_at": old, "turns": [
        {"q": "careers?", "a": "See [[go:/careers]] and https://www.oakbridge.in/books/zzzzzzzz", "at": old, "flags": []}]})
    await db.asterisk_chats.insert_one({"id": "c4", "n": 1, "last_at": fresh, "turns": [{"q": "hi", "a": "Hello", "at": fresh}]})

    print("-- labelling run --")
    REPLIES.extend(['{"topic": "order_status", "outcome": "not_resolved", "reason": "missing_info", "gap": "Wanted courier and AWB"}',
                    '{"topic": "publishing", "outcome": "resolved", "reason": "none", "gap": ""}',
                    "garbage",
                    '[{"title": "Show courier + AWB in chat", "why": "order_status: 1 not resolved", "fix": "Give Asterisk the tracking fields"}]'])
    res = await ci._job({"manual": True})
    check(res == {"labelled": 2, "invalid": 1, "suggestions": 1}, f"labels settled chats only; bad answer skipped ({res})")
    c4 = await db.asterisk_chats.find_one({"id": "c4"}, {"_id": 0})
    check("ai" not in c4, "a conversation still going (5 min ago) isn't labelled yet")
    c3 = await db.asterisk_chats.find_one({"id": "c3"}, {"_id": 0})
    check(c3["ai"].get("invalid") and not c3["ai"].get("topic"), "invalid label remembered, not retried every run")
    sent = " ".join(m["content"] for _, ms in CALLS for m in ms)
    check("info@oakbridge.in" in sent and "AWB" not in CALLS[-1][1][0]["content"].split("##")[0], "labelling sees the (already masked) chat text")
    check("where is my order" not in CALLS[-1][1][0]["content"], "suggestions get the gaps, not the chats")
    n = len(CALLS)
    r2 = await ci._job({})
    check(r2 == {"skipped": "ran recently"} and len(CALLS) == n, "daily run guards itself (periodic offers it every minute)")

    print("-- summary --")
    s = await ci.summary(30)
    check(s["conversations"] == 4 and s["labelled"] == 2 and s["resolved_pct"] == 50.0 and s["not_resolved_pct"] == 50.0, "counted outcomes")
    check(s["topics"][0]["topic"] == "order_status" and s["topics"][0]["top_reason"] == "Asterisk didn't have the information", "worst topic first")
    check(s["thumbs_up"] == 1 and s["thumbs_down"] == 1 and s["sent_to_email"] == 1, "votes and flags counted")
    check(s["links"] == 3 and s["broken_links"] == 2 and {b["path"] for b in s["broken"]} == {"/careers", "/books/zzzzzzzz"},
          "link health: /submissions fine; /careers and a missing book broken")
    check(s["failures"][0]["gap"] == "Wanted courier and AWB" and s["suggestions"]["items"][0]["title"] == "Show courier + AWB in chat",
          "failure list + suggestions")
    try:
        await ci.summary(5)
        check(False, "bad window")
    except HTTPException as e:
        check(e.status_code == 400, "window 7 / 30 / 90 only")

    print("-- AI down --")
    await db.asterisk_chats.update_one({"id": "c4"}, {"$set": {"last_at": old}})
    REPLIES.extend(["DOWN"])
    res = await ci.run_labels()
    check(res == {"labelled": 0, "invalid": 0}, "AI down: run stops, nothing written")
    check("ai" not in await db.asterisk_chats.find_one({"id": "c4"}, {"_id": 0}), "...and the chat is tried again next time")

    src = open(os.path.join(os.path.dirname(HERE), "chat_insights.py"), encoding="utf-8").read()
    check('prefix="/api/admin/asterisk-chats/insights"' in src, "same RBAC section as the chats (asterisk-chats)")
    sl = open(os.path.join(os.path.dirname(HERE), "search_learning.py"), encoding="utf-8").read()
    check('"kind": "search_learn", "status": "done"' in sl, "search learning also runs once a day now (was every minute)")

asyncio.run(main())
print(f"\n{'ALL OK' if not failed else f'{failed} FAILED'}")
sys.exit(1 if failed else 0)
