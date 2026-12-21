"""What's new at Oakbridge — homepage cards above the hero (Dec 2026).
Rules: whats_new_core.py.

PUBLIC  GET /api/whats-new          {"heading", "items": [...]} — what the homepage shows now
ADMIN   GET /api/admin/whats-new    every entry, for the editor
        PUT /api/admin/whats-new    save all (order = the order sent); 409 if changed elsewhere

Until first saved, the default (one entry linked to the live workshop) is what
the homepage shows — the workshop being live is the news this was built for.
RBAC: the "pages" section (rbac.SECTION_PATHS has "whats-new").
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

import whats_new_core as core
from audit import audit_log
from extensions import db, require_admin

public_router = APIRouter(prefix="/api/whats-new", tags=["whats-new"])
admin_router = APIRouter(prefix="/api/admin/whats-new", tags=["whats-new-admin"], dependencies=[Depends(require_admin)])
DOC_ID = "main"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


async def load() -> dict:
    d = await db.whats_new.find_one({"id": DOC_ID}, {"_id": 0})
    if d:
        return d
    return {**core.default_doc(), "updated_at": "", "unsaved": True}


async def _workshop_card() -> Optional[dict]:
    import workshops  # late: workshops imports payments etc.
    ws = await workshops._published()
    if not ws:
        return None
    await workshops.release_expired(ws["id"])
    ws = await db.workshops.find_one({"id": ws["id"]}, {"_id": 0})
    return core.workshop_card(workshops.public_view(ws)) if ws else None


@public_router.get("")
async def public_get():
    d = await load()
    needs_ws = any(it.get("workshop") and it.get("on") for it in d.get("items") or [])
    card = await _workshop_card() if needs_ws else None
    import workshops_core
    return {"heading": d.get("heading") or core.DEFAULT_HEADING,
            "items": core.public_items(d, workshops_core.today_ist(), card)}


@admin_router.get("")
async def adm_get():
    d = await load()
    return {**d, "limits": core.LIMITS, "max_items": core.MAX_ITEMS, "show_max": core.SHOW_MAX}


class SaveIn(BaseModel):
    heading: str = ""
    show: int = 1
    on: bool = True
    items: list = []
    # The updated_at the editor loaded: a save from an older tab is refused, never written over newer work.
    base_updated_at: Optional[str] = None


@admin_router.put("")
async def adm_save(body: SaveIn, user: dict = Depends(require_admin)):
    doc, why = core.clean_doc(body.model_dump())
    if why:
        raise HTTPException(status_code=400, detail=why)
    cur = await load()
    if body.base_updated_at is not None and (cur.get("updated_at") or "") != body.base_updated_at:
        raise HTTPException(status_code=409, detail="What's new was changed somewhere else after you opened it (another tab or person). "
                                                    "Reload to get the latest version, then make your change again.")
    await db.whats_new.update_one({"id": DOC_ID}, {"$set": {"id": DOC_ID, **doc, "updated_at": _now(),
                                                           "updated_by": user.get("email", "")}}, upsert=True)
    await audit_log(db, "WHATS_NEW_SAVED", email=user.get("email", ""), role=user.get("role", ""),
                    meta={"entries": len(doc["items"]), "on": sum(1 for i in doc["items"] if i["on"]), "show": doc["show"]})
    return await adm_get()
