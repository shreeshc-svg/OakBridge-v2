"""Asterisk chat insights — Admin → Inbox → Asterisk chats → Insights (Dec 2026).

    GET  /api/admin/asterisk-chats/insights/summary?days=30   KPIs, failing topics, broken links, suggestions
    POST /api/admin/asterisk-chats/insights/run               label new conversations now (background job)

Rules and why: chat_insights_core.py. Same section as the chats themselves
("asterisk-chats": super admins and people granted it). The two-segment paths
keep clear of chat_log's /{chat_id}.

The job "chat_insights" runs once a day (marketing.periodic) and on the Run
button: it labels up to LABEL_PER_RUN settled conversations, one model call
each, then asks for improvement suggestions from the failed ones. Labels are
saved on the conversation (field "ai"), so each one costs a single call; a
conversation that grows later is labelled again.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException

import chat_insights_core as core
import jobs as _jobs
from audit import audit_log
from extensions import db, require_admin

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/admin/asterisk-chats/insights", tags=["asterisk-insights"], dependencies=[Depends(require_admin)])
LABEL_PER_RUN = 150
LABEL_WINDOW_DAYS = 90
SUGGEST_DAYS = 30


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _book_ids() -> set:
    return {b["id"] async for b in db.books.find({}, {"_id": 0, "id": 1}) if b.get("id")}


async def run_labels() -> dict:
    from llm import LLMError, chat
    now = _now()
    since = (now - timedelta(days=LABEL_WINDOW_DAYS)).isoformat()
    done = failed = 0
    async for c in db.asterisk_chats.find({"last_at": {"$gte": since}}, {"_id": 0}).sort("last_at", -1):
        if done + failed >= LABEL_PER_RUN:
            break
        if not c.get("turns") or not core.settled(c, now.isoformat()):
            continue
        try:
            text = await chat(core.LABEL_SYSTEM, [{"role": "user", "content": core.label_prompt(c["turns"])}], temperature=0)
        except LLMError:
            log.warning("chat insights: AI unavailable — stopping this run")
            break
        label = core.parse_label(text)
        if not label:
            failed += 1
            # Remember the attempt for this length so a bad answer isn't retried every run.
            await db.asterisk_chats.update_one({"id": c["id"]}, {"$set": {"ai": {"n": c.get("n"), "invalid": True, "at": now.isoformat()}}})
            continue
        await db.asterisk_chats.update_one({"id": c["id"]}, {"$set": {"ai": {**label, "n": c.get("n"), "at": now.isoformat()}}})
        done += 1
    return {"labelled": done, "invalid": failed}


async def run_suggestions() -> dict:
    from llm import LLMError, chat
    since = (_now() - timedelta(days=SUGGEST_DAYS)).isoformat()
    fails = [{"topic": c["ai"]["topic"], "reason": c["ai"]["reason"], "gap": c["ai"].get("gap", "")}
             async for c in db.asterisk_chats.find({"last_at": {"$gte": since}, "ai.outcome": {"$in": ["partly", "not_resolved"]}},
                                                   {"_id": 0, "ai": 1})
             if (c.get("ai") or {}).get("topic")]
    if not fails:
        items = []
    else:
        try:
            items = core.parse_suggestions(await chat(core.SUGGEST_SYSTEM, [{"role": "user", "content": core.suggest_prompt(fails)}],
                                                      temperature=0.2))
        except LLMError:
            return {"suggestions": None}
    await db.chat_insights.update_one({"key": "suggestions"}, {"$set": {"key": "suggestions", "items": items, "at": _now().isoformat(),
                                                                         "based_on": len(fails), "days": SUGGEST_DAYS}}, upsert=True)
    return {"suggestions": len(items)}


@_jobs.handler("chat_insights")
async def _job(payload: dict):
    # marketing.periodic offers this job every minute (its dedupe key only
    # stops a second copy while one is queued or running), so the daily run
    # guards itself: once per 20 hours unless started from the Run button.
    if not (payload or {}).get("manual"):
        last = await db.chat_insights.find_one({"key": "last_run"}, {"_id": 0, "at": 1})
        if last and last.get("at") and _now() - datetime.fromisoformat(last["at"]) < timedelta(hours=20):
            return {"skipped": "ran recently"}
    res = await run_labels()
    res.update(await run_suggestions())
    try:   # the questions that went badly -> Learning, for someone to answer
        import chat_learn
        res.update(await chat_learn.suggest())
    except Exception:  # noqa: BLE001 — never costs the labelling above
        log.exception("chat insights: learning step failed")
    await db.chat_insights.update_one({"key": "last_run"}, {"$set": {"key": "last_run", "at": _now().isoformat(), **res}}, upsert=True)
    return res


@router.post("/run")
async def run_now(user: dict = Depends(require_admin)):
    jid = await _jobs.enqueue(db, "chat_insights", {"manual": True}, dedupe="manual")
    await audit_log(db, "ASTERISK_INSIGHTS_RUN", email=user.get("email", ""), role=user.get("role", ""), meta={})
    return {"queued": bool(jid)}


@router.get("/summary")
async def summary(days: int = 30):
    if days not in (7, 30, 90):
        raise HTTPException(status_code=400, detail="days must be 7, 30 or 90")
    since = (_now() - timedelta(days=days)).isoformat()
    convs = await db.asterisk_chats.find({"last_at": {"$gte": since}},
                                         {"_id": 0, "id": 1, "turns": 1, "ai": 1, "last_at": 1, "n": 1}).to_list(20000)
    ids = await _book_ids()
    out = core.kpis(convs, lambda b: b in ids)
    sug = await db.chat_insights.find_one({"key": "suggestions"}, {"_id": 0, "key": 0})
    last = await db.chat_insights.find_one({"key": "last_run"}, {"_id": 0, "key": 0})
    return {**out, "days": days, "suggestions": sug, "last_run": last}
