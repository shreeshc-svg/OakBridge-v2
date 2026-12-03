"""Event highlights — photos and YouTube videos from an event (Dec 2026).

    Public
      GET    /api/events/{event}/highlights                 switched-on items, in order
    Admin (Website → Event highlights; the Pages permission via "event-highlights")
      GET    /api/admin/event-highlights?event=…            every item (on and off)
      POST   /api/admin/event-highlights/{event}/photos     one photo per request
      POST   /api/admin/event-highlights/{event}/videos     {url, caption} — a YouTube link
      PATCH  /api/admin/event-highlights/items/{id}         {caption?, enabled?}
      PUT    /api/admin/event-highlights/{event}/order      {ids: [...]} — the full new order
      DELETE /api/admin/event-highlights/items/{id}         super admin (require_admin's DELETE rule)

Why YouTube links and not uploaded video files: the API runs on a 512 MB
Render box. An event video is hundreds of MB; receiving it, storing it and
then serving it from our own bandwidth to every phone would be slow for the
uploader and expensive for us, and we would still serve one fixed quality.
YouTube streams it, picks the quality for the viewer's connection, and costs
nothing. We store only the 11-character video ID — never the pasted URL — so
the page can only ever embed youtube-nocookie.com/embed/<id>, whatever was
pasted into the box.

Photos are re-encoded on upload (largest side 2000 px + a 640 px thumbnail,
JPEG). That makes a 12 MB phone photo ~400 KB, and re-encoding drops the EXIF
block — phone photos carry GPS coordinates of where they were taken, which
should not be published with the picture.

Events are a fixed list (EVENTS) rather than free text, so a typo in Admin
can't create an orphan gallery that no page shows.
"""
from __future__ import annotations

import asyncio
import io
import logging
import re
import uuid
from datetime import datetime, timezone
from typing import List, Optional
from urllib.parse import parse_qs, urlparse

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

import uploads_guard
from audit import audit_log
from extensions import db, require_admin
from features import APP_NAME, delete_object, put_object

log = logging.getLogger(__name__)
public_router = APIRouter(prefix="/api/events", tags=["event-highlights"])
admin_router = APIRouter(prefix="/api/admin/event-highlights", tags=["event-highlights-admin"], dependencies=[Depends(require_admin)])

# key -> label. The key is also the flagship event id used on /events.
EVENTS = {"law-ai-tech-summit": "India Law, AI & Tech Summit", "vidhi-utsav": "Vidhi Utsav"}
MAX_ITEMS = 200
MAX_PHOTO = 25 * 1024 * 1024          # a phone's full-resolution photo, before we shrink it
MAX_PIXELS = 60_000_000               # ~ a 60 MP camera; beyond that it's a decompression bomb, not a photo
FULL_SIDE, THUMB_SIDE = 2000, 640
CAPTION_MAX = 160
YT_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
YT_HOSTS = {"youtube.com", "youtube-nocookie.com", "music.youtube.com"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _event(event: str) -> str:
    if event not in EVENTS:
        raise HTTPException(status_code=404, detail="Unknown event")
    return event


def youtube_id(url: str) -> Optional[str]:
    """The 11-character video ID from any normal YouTube link, else None.

    Accepts watch?v=, youtu.be/, /shorts/, /live/, /embed/ (with or without
    https:// and www./m.), or a bare ID. Anything else — a playlist, a
    channel, another site — is None, and the caller refuses it.
    """
    u = (url or "").strip()
    if YT_ID.match(u):
        return u
    p = urlparse(u if "://" in u else "https://" + u)
    if p.scheme not in ("http", "https"):
        return None
    host = (p.hostname or "").lower()
    for pre in ("www.", "m."):
        host = host[len(pre):] if host.startswith(pre) else host
    cand = ""
    if host == "youtu.be":
        cand = p.path.strip("/").split("/")[0]
    elif host in YT_HOSTS:
        if p.path.rstrip("/") == "/watch":
            cand = (parse_qs(p.query).get("v") or [""])[0]
        else:
            parts = p.path.strip("/").split("/")
            cand = parts[1] if len(parts) >= 2 and parts[0] in ("embed", "shorts", "live", "v") else ""
    return cand if YT_ID.match(cand) else None


def shrink(data: bytes) -> tuple[bytes, bytes, int, int]:
    """(full JPEG, thumbnail JPEG, width, height). Raises ValueError for a
    file Pillow can't read or one too large to decode safely."""
    from PIL import Image, ImageOps

    im = Image.open(io.BytesIO(data))
    w, h = im.size
    if w * h > MAX_PIXELS:
        raise ValueError("too many pixels")
    # JPEG can decode at 1/2, 1/4, 1/8 scale directly — far less memory than
    # decoding a 48 MP photo whole and then shrinking it.
    im.draft("RGB", (FULL_SIDE, FULL_SIDE))
    im = ImageOps.exif_transpose(im)          # phone photos are stored sideways + a rotate flag
    if im.mode not in ("RGB", "L"):
        bg = Image.new("RGB", im.size, (255, 255, 255))
        rgba = im.convert("RGBA")
        bg.paste(rgba, mask=rgba.split()[-1])
        im = bg
    elif im.mode == "L":
        im = im.convert("RGB")
    full = im.copy()
    full.thumbnail((FULL_SIDE, FULL_SIDE), Image.LANCZOS)
    thumb = im.copy()
    thumb.thumbnail((THUMB_SIDE, THUMB_SIDE), Image.LANCZOS)
    out_full, out_thumb = io.BytesIO(), io.BytesIO()
    # No exif= argument: the saved file carries no EXIF (no GPS, no camera serial).
    full.save(out_full, "JPEG", quality=82, optimize=True, progressive=True)
    thumb.save(out_thumb, "JPEG", quality=78, optimize=True, progressive=True)
    return out_full.getvalue(), out_thumb.getvalue(), full.width, full.height


def public_item(d: dict) -> dict:
    return {k: d.get(k) for k in ("id", "kind", "src", "thumb", "youtube_id", "caption", "w", "h")}


async def _next_order(event: str) -> int:
    n = await db.event_highlights.count_documents({"event": event, "deleted": {"$ne": True}})
    if n >= MAX_ITEMS:
        raise HTTPException(status_code=400, detail=f"At most {MAX_ITEMS} highlights per event — delete some first.")
    last = await db.event_highlights.find({"event": event, "deleted": {"$ne": True}}, {"_id": 0, "order": 1}).sort("order", -1).to_list(1)
    return (int(last[0].get("order") or 0) + 1) if last else 0


def _caption(s: Optional[str]) -> str:
    return " ".join((s or "").split())[:CAPTION_MAX]


@public_router.get("/{event}/highlights")
async def highlights(event: str):
    _event(event)
    rows = await db.event_highlights.find({"event": event, "enabled": True, "deleted": {"$ne": True}}, {"_id": 0}).sort("order", 1).to_list(MAX_ITEMS)
    return {"event": event, "label": EVENTS[event], "items": [public_item(r) for r in rows]}


@admin_router.get("")
async def adm_list(event: str = "law-ai-tech-summit"):
    _event(event)
    rows = await db.event_highlights.find({"event": event, "deleted": {"$ne": True}}, {"_id": 0}).sort("order", 1).to_list(MAX_ITEMS)
    return {"events": [{"key": k, "label": v} for k, v in EVENTS.items()], "event": event, "rows": rows}


@admin_router.post("/{event}/photos")
async def adm_photo(event: str, file: UploadFile = File(...), caption: str = Form(""), user: dict = Depends(require_admin)):
    _event(event)
    data = await uploads_guard.read_limited(file, MAX_PHOTO, "Photo")
    if uploads_guard.sniff_image(data) not in ("jpg", "png", "webp"):
        raise HTTPException(status_code=400, detail="Send a JPG, PNG or WebP photo. (iPhone HEIC: share it as JPG, or set Camera → Formats → Most Compatible.)")
    order = await _next_order(event)
    try:
        full, thumb, w, h = await asyncio.to_thread(shrink, data)
    except Exception as e:  # noqa: BLE001 — a corrupt or oversized file; say so, keep nothing
        log.info("event highlight photo refused: %s", e)
        raise HTTPException(status_code=400, detail="This photo couldn't be read — try exporting it again as JPG.")
    hid = uuid.uuid4().hex
    base = f"{APP_NAME}/events/highlights/{event}/{hid}"
    await asyncio.to_thread(put_object, f"{base}.jpg", full, "image/jpeg")
    await asyncio.to_thread(put_object, f"{base}-t.jpg", thumb, "image/jpeg")
    doc = {"id": hid, "event": event, "kind": "photo", "src": f"/api/files/{base}.jpg", "thumb": f"/api/files/{base}-t.jpg",
           "path": f"{base}.jpg", "thumb_path": f"{base}-t.jpg", "youtube_id": None, "caption": _caption(caption),
           "w": w, "h": h, "enabled": True, "order": order, "created_at": _now(), "created_by": user.get("email", ""), "deleted": False}
    await db.event_highlights.insert_one(dict(doc))
    await audit_log(db, "EVENT_HIGHLIGHT_ADDED", email=user.get("email", ""), role=user.get("role", ""), meta={"event": event, "id": hid, "kind": "photo"})
    return {"ok": True, "item": doc}


class VideoBody(BaseModel):
    url: str
    caption: Optional[str] = ""


@admin_router.post("/{event}/videos")
async def adm_video(event: str, body: VideoBody, user: dict = Depends(require_admin)):
    _event(event)
    vid = youtube_id(body.url)
    if not vid:
        raise HTTPException(status_code=400, detail="Paste a YouTube video link (youtube.com/watch?v=…, youtu.be/…, or a Shorts link).")
    if await db.event_highlights.find_one({"event": event, "youtube_id": vid, "deleted": {"$ne": True}}, {"_id": 0, "id": 1}):
        raise HTTPException(status_code=409, detail="This video is already in the highlights.")
    order = await _next_order(event)
    hid = uuid.uuid4().hex
    doc = {"id": hid, "event": event, "kind": "video", "src": None,
           # YouTube's own still for the tile; the video itself only loads when tapped.
           "thumb": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg", "path": None, "thumb_path": None, "youtube_id": vid,
           "caption": _caption(body.caption), "w": 16, "h": 9, "enabled": True, "order": order,
           "created_at": _now(), "created_by": user.get("email", ""), "deleted": False}
    await db.event_highlights.insert_one(dict(doc))
    await audit_log(db, "EVENT_HIGHLIGHT_ADDED", email=user.get("email", ""), role=user.get("role", ""), meta={"event": event, "id": hid, "kind": "video", "youtube_id": vid})
    return {"ok": True, "item": doc}


class ItemPatch(BaseModel):
    caption: Optional[str] = None
    enabled: Optional[bool] = None


@admin_router.patch("/items/{item_id}")
async def adm_patch(item_id: str, body: ItemPatch, user: dict = Depends(require_admin)):
    upd: dict = {}
    if body.caption is not None:
        upd["caption"] = _caption(body.caption)
    if body.enabled is not None:
        upd["enabled"] = bool(body.enabled)
    if not upd:
        raise HTTPException(status_code=400, detail="Nothing to change.")
    upd["updated_at"], upd["updated_by"] = _now(), user.get("email", "")
    res = await db.event_highlights.update_one({"id": item_id, "deleted": {"$ne": True}}, {"$set": upd})
    if not res.matched_count:
        raise HTTPException(status_code=404, detail="Highlight not found")
    return {"ok": True}


class OrderBody(BaseModel):
    ids: List[str]


@admin_router.put("/{event}/order")
async def adm_order(event: str, body: OrderBody, user: dict = Depends(require_admin)):
    _event(event)
    have = [r["id"] async for r in db.event_highlights.find({"event": event, "deleted": {"$ne": True}}, {"_id": 0, "id": 1})]
    # The whole list or nothing: a partial order (another admin added a photo
    # meanwhile) would leave two items on the same position.
    if sorted(body.ids) != sorted(have) or len(set(body.ids)) != len(body.ids):
        raise HTTPException(status_code=409, detail="The highlights changed while you were arranging them — refresh and try again.")
    for i, hid in enumerate(body.ids):
        await db.event_highlights.update_one({"id": hid, "event": event}, {"$set": {"order": i}})
    await audit_log(db, "EVENT_HIGHLIGHTS_REORDERED", email=user.get("email", ""), role=user.get("role", ""), meta={"event": event, "n": len(body.ids)})
    return {"ok": True}


@admin_router.delete("/items/{item_id}")
async def adm_delete(item_id: str, user: dict = Depends(require_admin)):
    # require_admin refuses DELETE to anyone below super admin.
    doc = await db.event_highlights.find_one({"id": item_id, "deleted": {"$ne": True}}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Highlight not found")
    await db.event_highlights.update_one({"id": item_id}, {"$set": {"deleted": True, "enabled": False, "deleted_at": _now(), "deleted_by": user.get("email", "")}})
    # The row is kept for the audit trail; the files are not — a deleted photo
    # must stop resolving at its URL (delete_object never raises).
    for p in (doc.get("path"), doc.get("thumb_path")):
        if p:
            await asyncio.to_thread(delete_object, p)
    await audit_log(db, "EVENT_HIGHLIGHT_DELETED", email=user.get("email", ""), role=user.get("role", ""), meta={"event": doc.get("event"), "id": item_id, "kind": doc.get("kind")})
    return {"ok": True}
