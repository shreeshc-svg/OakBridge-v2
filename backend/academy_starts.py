"""People who filled in step 1 of the workshop registration and then stopped (Dec 2026).

    PUBLIC POST /api/academy/start                 step 1 done (and each later step reached)
    ADMIN  POST /api/admin/academy-insights/starts/{id}/remind     one email, now
           POST /api/admin/academy-insights/starts/remind-all      everyone who agreed, not yet emailed
           POST /api/admin/academy-insights/starts/{id}/whatsapp   "I messaged them" (opened from the browser)
           DELETE /api/admin/academy-insights/starts/{id}          delete their details

WHY: 108 opened the form in December, 2 got past step 1, and a booking (the only
thing that kept a name) is made when they press Pay. Nobody could be helped.

WHAT IS KEPT, AND THE LIMITS (DPDP; Privacy Notice §2.14)
* Attendee 1 only — the person typing. Their colleagues haven't seen the notice.
* Name, email, WhatsApp number, how many seats, how far they got. The form says
  so above the button, before they press it.
* Deleted by the database 30 days after they were last here (TTL index), and at
  once when they pay: from then on they are a booking.
* A REMINDER NEEDS THEIR TICK ("Remind me…", never pre-ticked) or marketing
  consent, is sent once per channel, and only when a person presses the button.
  Anybody can type anybody's address into a form, so nothing here is automatic.
"""
from __future__ import annotations

import html
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response

import academy_insights_core as core
import workshops_core as wcore
from audit import audit_log
from extensions import db, get_current_user_optional, require_admin

log = logging.getLogger(__name__)
public_router = APIRouter(prefix="/api/academy", tags=["academy-starts"])
admin_router = APIRouter(prefix="/api/admin/academy-insights/starts", tags=["academy-starts-admin"], dependencies=[Depends(require_admin)])
KEEP_DAYS = 30
PER_DAY = 300          # new people a day; a script can't fill the database
ALL_MAX = 100          # one press of "Email everyone who agreed"
_ready = False


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _indexes() -> None:
    global _ready
    if _ready:
        return
    try:
        await db.academy_starts.create_index("expires_at", expireAfterSeconds=0)
        await db.academy_starts.create_index([("workshop_id", 1), ("email", 1)], unique=True)
        _ready = True
    except Exception:  # noqa: BLE001
        log.warning("academy starts: indexes not made", exc_info=True)


@public_router.post("/start")
async def start(request: Request):
    """Always 204: the form must never wait for, or fail because of, this."""
    try:
        await _start(request)
    except Exception:  # noqa: BLE001
        log.exception("academy starts: not saved")
    return Response(status_code=204)


async def _start(request: Request) -> None:
    import academy_insights
    import rbac
    d = await academy_insights._beacon_body(request)   # bots, our prerenderer and the office network: dropped
    if not d:
        return
    try:
        user = await get_current_user_optional(request)
    except Exception:  # noqa: BLE001 — a bad token just means a guest
        user = None
    p = core.clean_start(d)
    if not p or core.is_internal(p["email"]) or (user and (user.get("role") in rbac.ADMIN_ROLES or core.is_internal(user.get("email")))):
        return
    ws = await db.workshops.find_one({"slug": str(d.get("slug") or "")[:120], "published": True}, {"_id": 0, "id": 1})
    if not ws:
        return
    await _indexes()
    now, q = _now(), {"workshop_id": ws["id"], "email": p["email"]}
    if await db.workshop_bookings.find_one({"workshop_id": ws["id"], "status": "paid", "attendees.email": p["email"]}, {"_id": 0, "id": 1}):
        return
    cur = await db.academy_starts.find_one(q, {"_id": 0})
    if not cur and await db.academy_starts.count_documents({"at": {"$gte": now.strftime("%Y-%m-%d")}}) >= PER_DAY:
        return
    # The latest answer to "Remind me" is the one that counts, with the words they saw.
    upd = {**p, "step": core.furthest((cur or {}).get("step"), p["step"]), "updated_at": now.isoformat(), "expires_at": now + timedelta(days=KEEP_DAYS),
           "remind_text": core.REMIND_TEXT if p["remind"] else "", "remind_at": now.isoformat() if p["remind"] else None}
    await db.academy_starts.update_one(q, {"$set": upd, "$setOnInsert": {"id": uuid.uuid4().hex, "at": now.isoformat()}}, upsert=True)


async def paid(workshop_id: str, emails: list) -> None:
    """They booked: the booking holds their details now."""
    await db.academy_starts.delete_many({"workshop_id": workshop_id, "email": {"$in": [str(e).lower() for e in emails if e]}})


async def rows(since_iso: str, paid_emails: set) -> list:
    out = []
    async for s in db.academy_starts.find({"updated_at": {"$gte": since_iso}}, {"_id": 0, "expires_at": 0, "remind_text": 0}).sort("updated_at", -1):
        if s["email"] not in paid_emails and not core.is_internal(s["email"]):
            out.append(s)
    return out


# ----------------------------------------------------------------- admin ---
async def _ready_to_remind(s: dict) -> Optional[str]:
    """Why this person can't be emailed, or None."""
    import academy_insights
    if s.get("emailed_at"):
        return "They have already had their reminder."
    if await db.workshop_bookings.find_one({"workshop_id": s["workshop_id"], "status": "paid", "$or": [{"billing.email": s["email"]}, {"attendees.email": s["email"]}]}, {"_id": 0, "id": 1}):
        return "They have booked since."
    return None if core.can_remind(s, (await academy_insights._contacts_by_email([s["email"]])).get(s["email"])) else "They didn't agree to a reminder."


def _mail(s: dict, ws: dict, site: str) -> tuple:
    e = html.escape
    when = " · ".join(x for x in (core.long_date(ws.get("date")), ws.get("time_text")) if x)
    link = f"{site}/academy/register?utm_source=email&utm_medium=reminder&utm_campaign=academy-start"
    return f"Your seat for {ws.get('title')} isn't booked yet", f"""\
<!DOCTYPE html><html><head><meta charset="utf-8"></head>
<body style="margin:0;padding:24px;background:#FFFFFF;font-family:-apple-system,Segoe UI,Roboto,sans-serif;color:#2A2163;">
<table cellpadding="0" cellspacing="0" border="0" width="100%" style="max-width:560px;border:1px solid #E5E7EB;"><tr><td style="background:#2A2163;color:#FFFFFF;padding:20px 24px;">
<img src="{site}/academy-logo.png" width="56" height="56" alt="Oakbridge Academy" style="display:block;background:#FFFFFF;border-radius:4px;padding:3px;margin-bottom:12px;">
<div style="font-family:Georgia,serif;font-size:22px;">{e(ws.get('title') or '')}</div><div style="font-size:14px;margin-top:6px;">{e(when)}</div><div style="font-size:14px;">{e(ws.get('venue') or '')}</div></td></tr>
<tr><td style="padding:22px 24px;font-size:15px;line-height:1.6;"><p style="margin:0 0 14px;">Hello,</p>
<p style="margin:0 0 18px;">You started registering but your seat isn't booked yet. It takes about two minutes to finish.</p>
<p style="margin:0 0 18px;"><a href="{e(link)}" style="display:inline-block;background:#F59E0B;color:#2A2163;font-weight:bold;padding:13px 22px;text-decoration:none;">Book my seat</a></p>
<p style="margin:0 0 14px;">Is something unclear, or do you need an invoice for your company first? Reply to this email and we'll help.</p>
<p style="margin:18px 0 0;color:#6B7280;font-size:12px;">{'You asked us to remind you if you did not finish.' if s.get('remind') else 'You agreed to receive marketing email from Oakbridge.'} This is the only reminder we'll send. We delete these details 30 days after your visit; reply "delete" and we'll do it now.</p></td></tr></table></body></html>
"""


async def _remind(s: dict, user: dict) -> bool:
    import academy_insights
    from emailer import send_email
    ws = await db.workshops.find_one({"id": s["workshop_id"]}, {"_id": 0}) or {}
    if not ws.get("published") or wcore.sales_state(ws, wcore.today_ist(), wcore.seats_left(ws)) != "open":
        raise HTTPException(status_code=400, detail="Registration for this workshop isn't open.")
    # Claimed first: a double click, or two people pressing, sends one email.
    got = await db.academy_starts.update_one({"id": s["id"], "emailed_at": {"$in": [None]}}, {"$set": {"emailed_at": _now().isoformat(), "emailed_by": user.get("email", "")}})
    if not got.modified_count:
        return False
    subject, body = _mail(s, ws, academy_insights._site())
    ok = False
    try:
        ok = bool(await send_email(to=s["email"], subject=subject, html=body))
    finally:
        if not ok:
            await db.academy_starts.update_one({"id": s["id"]}, {"$set": {"emailed_at": None}})
    return ok


async def _get(sid: str) -> dict:
    s = await db.academy_starts.find_one({"id": sid}, {"_id": 0})
    if not s:
        raise HTTPException(status_code=404, detail="Not found. Their details may have been deleted, or they have booked.")
    return s


@admin_router.post("/remind-all")
async def remind_all(user: dict = Depends(require_admin)):
    sent = failed = 0
    for s in await db.academy_starts.find({"emailed_at": {"$in": [None]}}, {"_id": 0}).sort("updated_at", -1).to_list(1000):
        if sent + failed >= ALL_MAX:
            break
        # Still filling in the form? Not a reminder's business yet.
        if s["updated_at"] > (_now() - timedelta(hours=1)).isoformat() or core.is_internal(s["email"]) or await _ready_to_remind(s):
            continue
        if await _remind(s, user):
            sent += 1
        else:
            failed += 1
    await audit_log(db, "ACADEMY_STARTS_REMINDED", email=user.get("email", ""), role=user.get("role", ""), meta={"sent": sent, "failed": failed})
    return {"sent": sent, "failed": failed}


@admin_router.post("/{sid}/remind")
async def remind(sid: str, user: dict = Depends(require_admin)):
    s = await _get(sid)
    why = await _ready_to_remind(s)
    if why:
        raise HTTPException(status_code=400, detail=why)
    if not await _remind(s, user):
        raise HTTPException(status_code=502, detail="The email couldn't be sent. Try again.")
    await audit_log(db, "ACADEMY_REMINDER_SENT", email=user.get("email", ""), role=user.get("role", ""), meta={"start": sid})
    return {"sent": True}


@admin_router.post("/{sid}/whatsapp")
async def whatsapp(sid: str, user: dict = Depends(require_admin)):
    """The message itself is sent by a person from the company's WhatsApp; this
    checks they may, and records it so that nobody messages twice."""
    s = await _get(sid)
    if not s.get("remind"):
        raise HTTPException(status_code=400, detail="They didn't agree to a reminder.")
    if s.get("wa_at"):
        raise HTTPException(status_code=400, detail="They have already been messaged.")
    ws = await db.workshops.find_one({"id": s["workshop_id"]}, {"_id": 0, "title": 1, "date": 1}) or {}
    import academy_insights
    await db.academy_starts.update_one({"id": sid}, {"$set": {"wa_at": _now().isoformat(), "wa_by": user.get("email", "")}})
    await audit_log(db, "ACADEMY_START_WHATSAPP", email=user.get("email", ""), role=user.get("role", ""), meta={"start": sid})
    return {"phone": "".join(c for c in s["whatsapp"] if c.isdigit()),
            "text": f"Hello from Oakbridge Academy. You started registering for {ws.get('title')} ({core.long_date(ws.get('date'))}) but your seat isn't booked yet. "
                    f"You can finish here: {academy_insights._site()}/academy/register\nIs there anything we can help you with?"}


@admin_router.delete("/{sid}")
async def delete(sid: str, user: dict = Depends(require_admin)):
    await _get(sid)
    await db.academy_starts.delete_one({"id": sid})
    await audit_log(db, "ACADEMY_START_DELETED", email=user.get("email", ""), role=user.get("role", ""), meta={"start": sid})
    return {"ok": True}
