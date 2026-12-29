"""Asterisk's approved answers — storage, routes, nightly proposals (30 Dec 2026).
How it learns, and why a person approves: chat_learn_core.py.

    GET    /api/admin/asterisk-chats/learning/list        every entry (search, status) + counts
    POST   /api/admin/asterisk-chats/learning/item        add one
    PUT    /api/admin/asterisk-chats/learning/item/{id}   edit, approve or switch off
    DELETE /api/admin/asterisk-chats/learning/item/{id}   super admins (as every DELETE)
    POST   /api/admin/asterisk-chats/learning/suggest     look through recent chats now

Same section as the chats ("asterisk-chats"). Used by features.chat_endpoint
(context), chat_log.feedback (on_vote) and the nightly chat_insights job (suggest).
"""
from __future__ import annotations

import logging
import re
import time
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

import chat_learn_core as core
from audit import audit_log
from extensions import db, require_admin

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/admin/asterisk-chats/learning", tags=["asterisk-learning"], dependencies=[Depends(require_admin)])
SUGGEST_DAYS = 60
_cache: dict = {"at": float("-inf"), "rows": []}


def _iso() -> str:
    return datetime.now(timezone.utc).isoformat()


async def _approved() -> list:
    if time.monotonic() - _cache["at"] > 60:
        rows = await db.asterisk_answers.find({"status": "approved"}, {"_id": 0, "id": 1, "q": 1, "a": 1, "alts": 1}).to_list(1000)
        _cache.update(at=time.monotonic(), rows=rows)
    return _cache["rows"]


async def context(message: str) -> tuple[str, list]:
    """(prompt block, ids used) for one customer message. Never raises: Asterisk
    answers as before if this fails."""
    try:
        hits = core.pick(message, await _approved())
        if hits:
            await db.asterisk_answers.update_many({"id": {"$in": [e["id"] for e in hits]}}, {"$inc": {"used": 1}, "$set": {"last_used": _iso()}})
        return core.block(hits), [e["id"] for e in hits]
    except Exception:  # noqa: BLE001
        log.exception("asterisk learning: lookup failed")
        return "", []


async def on_vote(ids: list, vote: str, before: str = "") -> None:
    """A customer rated an answer that used these entries. `before` = their
    earlier rating of the same answer, so changing it doesn't count twice."""
    if not ids or vote == before:
        return
    inc = {vote: 1, **({before: -1} if before in ("up", "down") else {})}
    await db.asterisk_answers.update_many({"id": {"$in": ids}}, {"$inc": inc})
    async for e in db.asterisk_answers.find({"id": {"$in": ids}, "status": "approved"}, {"_id": 0, "id": 1, "up": 1, "down": 1}):
        if core.needs_review(int(e.get("up") or 0), int(e.get("down") or 0)):
            await db.asterisk_answers.update_one({"id": e["id"]}, {"$set": {"status": "proposed", "why": "Customers marked this answer as not helpful, so it was taken out of use."}})
            _cache["at"] = float("-inf")


async def suggest() -> dict:
    """New questions from recent chats that went badly -> entries to answer."""
    import chat_manners
    since = (datetime.now(timezone.utc) - timedelta(days=SUGGEST_DAYS)).isoformat()
    convs = await db.asterisk_chats.find({"last_at": {"$gte": since}}, {"_id": 0, "id": 1, "turns": 1, "ai": 1}).to_list(5000)
    known = []
    async for e in db.asterisk_answers.find({}, {"_id": 0, "q": 1, "alts": 1}):
        known += [e.get("q") or "", *(e.get("alts") or [])]
    # Deleted ones too: a question the team threw away must not come back every night.
    known += [d["q"] async for d in db.asterisk_dismissed.find({}, {"_id": 0, "q": 1})]
    new = core.proposals(convs, known, chat_manners.is_harsh)
    for g in new:
        await db.asterisk_answers.insert_one({"id": uuid.uuid4().hex[:12], "q": g["q"], "a": "", "alts": g["alts"], "status": "proposed", "from": "chats", "asked": g["asked"],
                                              "said": g["said"], "why": g["gap"], "chat_id": g["chat_id"], "up": 0, "down": 0, "used": 0, "created_at": _iso()})
    return {"proposed": len(new)}


# ----------------------------------------------------------------- routes ---
@router.get("/list")
async def list_all(q: str = "", status: str = ""):
    flt: dict = {"status": status} if status in core.STATUSES else {}
    if q.strip():
        rx = {"$regex": re.escape(q.strip()[:80]), "$options": "i"}
        flt["$or"] = [{"q": rx}, {"a": rx}, {"alts": rx}]
    rows = await db.asterisk_answers.find(flt, {"_id": 0}).sort("created_at", -1).to_list(1000)
    counts = {s: await db.asterisk_answers.count_documents({"status": s}) for s in core.STATUSES}
    return {"rows": rows, "counts": counts}


class ItemIn(BaseModel):
    q: str = ""
    a: str = ""
    alts: list = []
    status: str = "proposed"


async def _save(body: ItemIn, user: dict, iid: str = "") -> dict:
    d, why = core.clean(body.model_dump())
    if why:
        raise HTTPException(status_code=400, detail=why)
    d.update(updated_at=_iso(), updated_by=user.get("email", ""))
    if iid:
        old = await db.asterisk_answers.find_one({"id": iid}, {"_id": 0})
        if not old:
            raise HTTPException(status_code=404, detail="Not found")
        if d["status"] == "approved" and (old.get("status") != "approved" or old.get("a") != d["a"]):
            d.update(up=0, down=0, why="")   # a new answer is judged afresh
        await db.asterisk_answers.update_one({"id": iid}, {"$set": d})
    else:
        iid = uuid.uuid4().hex[:12]
        await db.asterisk_answers.insert_one({"id": iid, **d, "from": "staff", "up": 0, "down": 0, "used": 0, "created_at": _iso()})
    _cache["at"] = float("-inf")
    await audit_log(db, "ASTERISK_ANSWER_SAVED", email=user.get("email", ""), role=user.get("role", ""), meta={"id": iid, "q": d["q"][:120], "status": d["status"]})
    return await db.asterisk_answers.find_one({"id": iid}, {"_id": 0})


@router.post("/item")
async def add(body: ItemIn, user: dict = Depends(require_admin)):
    return await _save(body, user)


@router.put("/item/{iid}")
async def edit(iid: str, body: ItemIn, user: dict = Depends(require_admin)):
    return await _save(body, user, iid)


@router.delete("/item/{iid}")
async def remove(iid: str, user: dict = Depends(require_admin)):
    old = await db.asterisk_answers.find_one({"id": iid}, {"_id": 0, "q": 1})
    if not old:
        raise HTTPException(status_code=404, detail="Not found")
    await db.asterisk_dismissed.insert_one({"q": old["q"], "at": _iso()})
    await db.asterisk_answers.delete_one({"id": iid})
    _cache["at"] = float("-inf")
    await audit_log(db, "ASTERISK_ANSWER_DELETED", email=user.get("email", ""), role=user.get("role", ""), meta={"id": iid, "q": old["q"][:120]})
    return {"ok": True}


@router.post("/suggest")
async def suggest_now(user: dict = Depends(require_admin)):
    return await suggest()
