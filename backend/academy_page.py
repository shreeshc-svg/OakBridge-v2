"""Academy page v2 — routes (Dec 2026). Rules + schema: academy_page_core.py.

PUBLIC   GET  /api/academy/page              the published page + the live workshop (or {"page": null})
ADMIN    GET  /api/admin/academy-page        the draft (the approved default until first saved)
         GET  /api/admin/academy-page/schema section types + fields (the editor builds its forms from this)
         PUT  /api/admin/academy-page        save all sections (order, show/hide, content)
         GET  /api/admin/academy-page/preview  the draft as the page would show it (+ the workshop, even if hidden)
         POST /api/admin/academy-page/publish  super admins: show it on /academy (or hide it again)
         POST /api/admin/academy-page/reset    super admins: back to the approved default

Hidden until published: until then /academy keeps showing what it shows today
(the workshop page if one is published, else the "coming soon" page). RBAC: the
"workshops" section (rbac.SECTION_PATHS has "academy-page").

Stored in its own collection, never in db.settings (that one is public).
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

import academy_page_core as core
from audit import audit_log
from extensions import db, require_admin, require_superadmin

public_router = APIRouter(prefix="/api/academy", tags=["academy"])
admin_router = APIRouter(prefix="/api/admin/academy-page", tags=["academy-admin"], dependencies=[Depends(require_admin)])
DOC_ID = "main"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


async def load() -> dict:
    d = await db.academy_page.find_one({"id": DOC_ID}, {"_id": 0})
    if d:
        return d
    return {"id": DOC_ID, "blocks": core.default_page(), "published": False, "strip_on": True, "unsaved": True}


async def _workshop(preview: bool, wid: str = "") -> Optional[dict]:
    """The workshop the page features: the published one. In a staff preview,
    the workshop being edited (?ws=<id>, from its Preview button) — else the
    published one — else the most recently EDITED one. (Picking the newest
    created one showed an old draft instead of the one being worked on.)"""
    import workshops
    ws = await db.workshops.find_one({"id": wid}, {"_id": 0}) if (preview and wid) else None
    if not ws:
        ws = await db.workshops.find_one({"published": True}, {"_id": 0}, sort=[("date", 1)])
    if not ws and preview:
        ws = (await db.workshops.find_one({"updated_at": {"$exists": True}}, {"_id": 0}, sort=[("updated_at", -1)])
              or await db.workshops.find_one({}, {"_id": 0}, sort=[("created_at", -1)]))
    if not ws:
        return None
    await workshops.release_expired(ws["id"])
    ws = await db.workshops.find_one({"id": ws["id"]}, {"_id": 0})
    return workshops.public_view(ws, preview=preview and not ws.get("published"), drafts=preview)


def _view(d: dict) -> dict:
    return {"blocks": core.public_blocks(d.get("blocks")), "strip_on": d.get("strip_on", True), "updated_at": d.get("updated_at")}


@public_router.get("/page")
async def public_page():
    d = await db.academy_page.find_one({"id": DOC_ID, "published": True}, {"_id": 0})
    if not d:
        return {"page": None}
    return {"page": _view(d), "workshop": await _workshop(False)}


@admin_router.get("")
async def adm_get():
    return await load()


@admin_router.get("/schema")
async def adm_schema():
    def f(x):
        out = {"key": x[0], "kind": x[1], "label": x[2]}
        if x[1] == "select":
            out["options"] = x[3]
        if x[1] == "list":
            out["item"] = [f(y) for y in x[3]]
        return out
    return {"types": {k: {"label": v["label"], "single": bool(v.get("single")), "locked": bool(v.get("locked")),
                          "fields": [f(x) for x in v["fields"]]} for k, v in core.SCHEMA.items()},
            "max_blocks": core.MAX_BLOCKS, "max_items": core.MAX_ITEMS}


@admin_router.get("/template")
async def adm_template():
    """The approved default sections — for "add from template" in the editor."""
    return {"blocks": core.default_page()}


class SaveIn(BaseModel):
    blocks: list
    strip_on: bool = True
    # The updated_at the editor loaded. If the page was saved elsewhere since (another tab,
    # another person), refuse rather than silently write the older copy back over it.
    base_updated_at: Optional[str] = None


@admin_router.put("")
async def adm_save(body: SaveIn, user: dict = Depends(require_admin)):
    blocks, why = core.clean_page(body.blocks)
    if why:
        raise HTTPException(status_code=400, detail=why)
    cur = await load()
    if body.base_updated_at is not None and (cur.get("updated_at") or "") != body.base_updated_at:
        raise HTTPException(status_code=409, detail="This page was changed somewhere else after you opened it (another tab or person). "
                                                    "Reload the editor to get the latest version, then make your change again.")
    await db.academy_page.update_one({"id": DOC_ID}, {"$set": {"id": DOC_ID, "blocks": blocks, "strip_on": bool(body.strip_on),
                                                              "published": bool(cur.get("published")), "updated_at": _now(),
                                                              "updated_by": user.get("email", "")}}, upsert=True)
    await audit_log(db, "ACADEMY_PAGE_SAVED", email=user.get("email", ""), role=user.get("role", ""),
                    meta={"sections": len(blocks), "shown": sum(1 for b in blocks if b["on"])})
    return await load()


@admin_router.get("/preview")
async def adm_preview(ws: str = ""):
    d = await load()
    return {"page": _view(d), "workshop": await _workshop(True, ws[:64]), "preview": True}


class PublishIn(BaseModel):
    on: bool


@admin_router.post("/publish")
async def adm_publish(body: PublishIn, user: dict = Depends(require_superadmin)):
    d = await load()
    if d.get("unsaved"):
        raise HTTPException(status_code=400, detail="Save the page once before publishing it.")
    await db.academy_page.update_one({"id": DOC_ID}, {"$set": {"published": body.on, "published_at": _now() if body.on else None}})
    await audit_log(db, "ACADEMY_PAGE_PUBLISHED" if body.on else "ACADEMY_PAGE_HIDDEN", email=user.get("email", ""), role=user.get("role", ""), meta={})
    return {"published": body.on}


@admin_router.post("/reset")
async def adm_reset(user: dict = Depends(require_superadmin)):
    d = await load()
    await db.academy_page.update_one({"id": DOC_ID}, {"$set": {"id": DOC_ID, "blocks": core.default_page(), "strip_on": True,
                                                              "published": bool(d.get("published")), "updated_at": _now(),
                                                              "updated_by": user.get("email", "")}}, upsert=True)
    await audit_log(db, "ACADEMY_PAGE_RESET", email=user.get("email", ""), role=user.get("role", ""), meta={})
    return await load()
