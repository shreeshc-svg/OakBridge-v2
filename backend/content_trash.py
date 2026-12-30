"""Recently deleted — page content removed in Admin, kept 30 days (Dec 2026).

    GET    /api/admin/collections/deleted?prefix=home_      newest first
    POST   /api/admin/collections/deleted/{id}/restore      puts it back at the end of its list

Every repeating list on the site (cards, banners, testimonials, speakers …) is
one saved document, written whole: pressing Save without a card erased it for
ever. features.set_collection now hands both versions to remember() first.
The database empties this by itself (TTL index).
"""
from __future__ import annotations

import json
import logging
import re
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException

from audit import audit_log
from extensions import db, require_admin

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/admin/collections/deleted", tags=["content-trash"], dependencies=[Depends(require_admin)])
KEEP_DAYS = 30
PER_SAVE = 50
_ready = False


def _same(x) -> str:
    return json.dumps(x, sort_keys=True, default=str)


def removed(old: list, new: list) -> list:
    """The items of `old` that are gone from `new`. With an id: its id is missing
    (an edited item is not a deleted one). Without: only when the list got
    shorter, and then whatever has no exact twin — an item edited in the same
    save may be kept too, which costs nothing; losing one would."""
    old, new = [x for x in old or [] if isinstance(x, dict)], [x for x in new or [] if isinstance(x, dict)]
    ids = {str(x["id"]) for x in new if x.get("id")}
    twins = {_same(x) for x in new}
    shorter = len(new) < len(old)
    out = [x for x in old if (str(x["id"]) not in ids if x.get("id") else shorter and _same(x) not in twins)]
    return [x for x in out if any(v for k, v in x.items() if k not in ("id", "enabled"))]   # an empty new row isn't worth keeping


def name_of(item: dict) -> str:
    for k in ("name", "title", "heading", "label", "value", "quote", "alt", "text"):
        if str(item.get(k) or "").strip():
            return " ".join(re.sub(r"<[^>]+>|\*", "", str(item[k])).split())[:90]
    return "Untitled"


async def remember(key: str, old: list, new: list, by: str) -> int:
    """Never stops a save: the worst case is that this one can't be undone."""
    global _ready
    try:
        gone = removed(old, new)[:PER_SAVE]
        if not gone:
            return 0
        if not _ready:
            await db.content_deleted.create_index("expires_at", expireAfterSeconds=0)
            _ready = True
        now = datetime.now(timezone.utc)
        await db.content_deleted.insert_many([{"id": uuid.uuid4().hex, "key": key, "name": name_of(x), "item": x, "by": by, "at": now.isoformat(),
                                               "expires_at": now + timedelta(days=KEEP_DAYS)} for x in gone])
        return len(gone)
    except Exception:  # noqa: BLE001
        log.exception("content trash: could not keep what was deleted from %s", key)
        return 0


@router.get("")
async def listing(prefix: str = ""):
    q = {"key": {"$regex": "^" + re.escape(prefix[:60])}} if prefix else {}
    rows = await db.content_deleted.find(q, {"_id": 0, "item": 0, "expires_at": 0}).sort("at", -1).to_list(200)
    return {"rows": rows, "keep_days": KEEP_DAYS}


async def _get(did: str) -> dict:
    d = await db.content_deleted.find_one({"id": did}, {"_id": 0})
    if not d:
        raise HTTPException(status_code=404, detail="Not found. It may have been restored already, or its 30 days are over.")
    return d


@router.post("/{did}/restore")
async def restore(did: str, user: dict = Depends(require_admin)):
    d = await _get(did)
    doc = await db.content_collections.find_one({"key": d["key"]}, {"_id": 0}) or {}
    items = [x for x in doc.get("items") or [] if isinstance(x, dict)]
    if d["item"].get("id") and any(str(x.get("id")) == str(d["item"]["id"]) for x in items):
        raise HTTPException(status_code=409, detail="It is already back on the list.")
    await db.content_collections.update_one({"key": d["key"]}, {"$set": {"key": d["key"], "items": items + [d["item"]]}}, upsert=True)
    await db.content_deleted.delete_one({"id": did})
    await audit_log(db, "CONTENT_RESTORED", email=user.get("email", ""), role=user.get("role", ""), meta={"list": d["key"], "name": d["name"]})
    return {"ok": True, "key": d["key"], "item": d["item"]}
