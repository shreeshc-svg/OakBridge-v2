"""Admin notification centre — the bell (Dec 2026). Rules: admin_notifications_core.py.

    GET  /api/staff/notifications           {items, unread}
    POST /api/staff/notifications/read      {id}  one item opened
    POST /api/staff/notifications/read-all        everything up to now

Under /api/staff, not /api/admin: every staff member has a bell, and
require_admin would refuse a path that belongs to no section to all but super
admins. Instead this checks the caller is staff (rbac.ADMIN_ROLES) and only
reads the sources for sections they can open (core.visible_sources). Read
state is per person (db.admin_notif_state).
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

import admin_notifications_core as core
import rbac
from extensions import db, get_current_user

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/staff/notifications", tags=["admin-notifications"])


def _staff(user: dict) -> dict:
    if user.get("role") not in rbac.ADMIN_ROLES:
        raise HTTPException(status_code=403, detail="Staff only.")
    return user


async def _state(uid: str) -> dict:
    return await db.admin_notif_state.find_one({"user_id": uid}, {"_id": 0}) or {}


@router.get("")
async def notifications(user: dict = Depends(get_current_user)):
    _staff(user)
    sa = rbac.is_superadmin(user.get("role"))
    kinds = core.visible_sources(sa, rbac.effective_sections(user))
    since = (datetime.now(timezone.utc) - timedelta(days=core.WINDOW_DAYS)).isoformat()
    found = []
    for k in kinds:
        _section, _label, coll, field, extra, fields = core.SOURCES[k]
        proj = {"_id": 0, **{f: 1 for f in fields}}
        try:
            rows = await getattr(db, coll).find({**extra, field: {"$gte": since}}, proj).sort(field, -1).limit(core.PER_SOURCE).to_list(core.PER_SOURCE)
        except Exception:  # noqa: BLE001 — one failing source mustn't empty the bell
            log.warning("notifications: source %s failed", k, exc_info=True)
            rows = []
        found += [core.item(k, r) for r in rows]
    st = await _state(user["id"])
    return core.merge(found, st.get("seen_at"), st.get("read_ids") or [])


class ReadBody(BaseModel):
    id: str


@router.post("/read")
async def read_one(body: ReadBody, user: dict = Depends(get_current_user)):
    _staff(user)
    nid = str(body.id)[:120]
    st = await _state(user["id"])
    await db.admin_notif_state.update_one({"user_id": user["id"]},
                                          {"$set": {"user_id": user["id"], "read_ids": core.add_read(st.get("read_ids") or [], nid)}},
                                          upsert=True)
    return {"ok": True}


@router.post("/read-all")
async def read_all(user: dict = Depends(get_current_user)):
    _staff(user)
    now = datetime.now(timezone.utc).isoformat()
    await db.admin_notif_state.update_one({"user_id": user["id"]}, {"$set": {"user_id": user["id"], "seen_at": now, "read_ids": []}},
                                          upsert=True)
    return {"ok": True, "seen_at": now}
