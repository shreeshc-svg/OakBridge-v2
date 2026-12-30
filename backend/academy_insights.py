"""Academy insights — visits, clicks, registration funnel and leads (Dec 2026).
Rules + privacy notes: academy_insights_core.py.

PUBLIC  POST /api/academy/t                      {kind: visit|click|step, key}
        Sent by the Academy page and the registration page. Anonymous visitors:
        sendBeacon (no auth) -> daily tallies only. Signed-in customers: the
        same call with their token -> tallies + their own lead record. Staff are
        never counted (the site doesn't send for them; the server drops them too).
        Only sent once the visitor behaved like a person; that rule, its start
        day and how unmarked calls are treated: growth.PEOPLE_V.

ADMIN   GET  /api/admin/academy-insights?days=30   numbers, clicks, funnel, leads, unfinished bookings
        POST /api/admin/academy-insights/to-list   add leads to a Marketing list — ONLY those with marketing consent
        POST /api/admin/academy-insights/remind/{booking_id}
                                                   one "complete your booking" email — only with marketing consent, once
RBAC: the "workshops" section (rbac.SECTION_PATHS has "academy-insights").
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel

import academy_insights_core as core
from audit import audit_log
from extensions import db, get_current_user_optional, require_admin

log = logging.getLogger(__name__)
public_router = APIRouter(prefix="/api/academy", tags=["academy-insights"])
admin_router = APIRouter(prefix="/api/admin/academy-insights", tags=["academy-insights-admin"], dependencies=[Depends(require_admin)])
IST = timezone(timedelta(hours=5, minutes=30))


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _day(dt: Optional[datetime] = None) -> str:
    return (dt or _now()).astimezone(IST).strftime("%Y-%m-%d")


def _site() -> str:
    import os
    return (os.environ.get("SITE_URL") or "https://www.oakbridge.in").rstrip("/")


async def _beacon_body(request: Request) -> Optional[dict]:
    """The growth counters' filter (bots, prerenderer, office network, and
    anything not proven to be a person) + JSON body."""
    import growth
    b = await growth._beacon(request)
    return b[0] if b and await growth.is_countable(b[0]) else None


async def _tally(d: dict, day: str, kind: str, key: str) -> None:
    """+1 on one anonymous daily counter. A click label is whatever the browser
    says it is and anyone can post here, so one day holds a limited number of
    different ones; the rest share a row. (Visits and steps come from a fixed list.)"""
    import growth
    row = {"day": day, "kind": kind, "key": key, **growth.rule_of(d)}
    if kind == "click" and not await db.academy_stats.find_one(row, {"_id": 0, "n": 1}) \
            and await db.academy_stats.count_documents({"day": day, "kind": "click"}) >= core.CLICK_KEYS_PER_DAY:
        row["key"] = growth.OTHER_KEY
    await db.academy_stats.update_one(row, {"$inc": {"n": 1}}, upsert=True)


@public_router.post("/t")
async def track(request: Request):
    d = await _beacon_body(request)
    if not d:
        return Response(status_code=204)
    kind = str(d.get("kind") or "")
    key = core.clean_key(kind, d.get("key"))
    if not key:
        return Response(status_code=204)
    user = None
    try:
        user = await get_current_user_optional(request)
    except Exception:  # noqa: BLE001 — a bad token just means anonymous
        user = None
    import rbac
    if user and (user.get("role") in rbac.ADMIN_ROLES or core.is_internal(user.get("email"))):
        return Response(status_code=204)   # staff / company addresses: never counted
    day = _day()
    await _tally(d, day, kind, key)
    if kind == "visit" and str(d.get("utm_source") or "") == "email":
        # Arrived from one of our emails (the click redirect adds utm_source=email).
        await _tally(d, day, "from_email", key)
    if user and user.get("id") and not user.get("academy_optout"):   # withdrew consent (Forget): anonymous counts only
        now = _now().isoformat()
        cur = await db.academy_leads.find_one({"user_id": user["id"]}, {"_id": 0, "furthest": 1}) or {}
        upd = {"$set": {"user_id": user["id"], "email": user.get("email", ""), "name": user.get("name", ""), "last_seen": now},
               "$setOnInsert": {"first_seen": now}}
        if kind == "visit" and key == "page":
            upd["$inc"] = {"visits": 1}
        elif kind == "click":   # one row per person per button (no user text in field names)
            await db.academy_lead_clicks.update_one({"user_id": user["id"], "key": key}, {"$inc": {"n": 1}}, upsert=True)
        if kind in ("visit", "step"):
            upd["$set"]["furthest"] = core.furthest(cur.get("furthest"), key)
        await db.academy_leads.update_one({"user_id": user["id"]}, upd, upsert=True)
    return Response(status_code=204)


# ================================================================ admin ===
async def _contacts_by_email(emails: list) -> dict:
    import marketing_core as mc
    norms = {e: mc.normalise_email(e) for e in emails if e}
    out = {}
    async for c in db.mk_contacts.find({"email_norm": {"$in": list(set(norms.values()))}}, {"_id": 0}):
        out[c["email_norm"]] = c
    return {e: out.get(n) for e, n in norms.items()}


@admin_router.get("")
async def summary(days: int = 30):
    import growth
    import growth_core as gc
    days = max(1, min(int(days or 30), 365))
    since_day = _day(_now() - timedelta(days=days - 1))
    since_iso = (_now() - timedelta(days=days)).isoformat()
    daily, clicks, steps, from_email = {}, {}, {}, 0
    people_since = await growth.people_since()
    async for r in db.academy_stats.find({"day": {"$gte": since_day}}, {"_id": 0}):
        if not gc.counts(r, people_since):
            continue
        if r["kind"] == "visit":
            daily.setdefault(r["day"], {"day": r["day"], "visits": 0, "register": 0})
            daily[r["day"]]["visits" if r["key"] == "page" else "register"] += r["n"]
            steps[r["key"]] = steps.get(r["key"], 0) + r["n"]
        elif r["kind"] == "step":
            steps[r["key"]] = steps.get(r["key"], 0) + r["n"]
        elif r["kind"] == "click":
            clicks[r["key"]] = clicks.get(r["key"], 0) + r["n"]
        elif r["kind"] == "from_email":
            from_email += r["n"]
    # People who clicked an Academy link in one of our email campaigns. Clicks
    # by mail-security scanners never set clicked_at (marketing.track_click),
    # so this is people. Their visit is counted above only if the page then
    # loaded in a browser that runs our tracking (most do; some corporate
    # browsers block it) — so this number can be higher than "Opened registration".
    camp_ids = [c["id"] async for c in db.mk_campaigns.find({"links": {"$regex": r"oakbridge\.in/academy"}}, {"_id": 0, "id": 1})]
    email_clicks = await db.mk_sends.count_documents({"campaign_id": {"$in": camp_ids}, "clicked_at": {"$gte": since_iso}}) if camp_ids else 0
    scanner_clicks = 0
    if camp_ids:
        async for x in db.mk_sends.find({"campaign_id": {"$in": camp_ids}, "bot_clicks": {"$gt": 0}, "sent_at": {"$gte": since_iso}},
                                        {"_id": 0, "clicked_at": 1}):
            scanner_clicks += 0 if x.get("clicked_at") else 1
    paid_rows = []
    async for b in db.workshop_bookings.find({"status": "paid", "paid_at": {"$gte": since_iso}},
                                             {"_id": 0, "number": 1, "billing": 1, "seats": 1, "total": 1, "paid_at": 1}).sort("paid_at", -1):
        if not core.is_internal((b.get("billing") or {}).get("email")):
            paid_rows.append({"number": b.get("number"), "name": (b.get("billing") or {}).get("name", ""), "email": (b.get("billing") or {}).get("email", ""),
                              "seats": b.get("seats"), "total": b.get("total"), "at": b.get("paid_at")})
    paid = len(paid_rows)
    leads = [x for x in await db.academy_leads.find({"last_seen": {"$gte": since_iso}}, {"_id": 0}).sort("last_seen", -1).to_list(2000)
             if not core.is_internal(x.get("email"))]
    # Unfinished registrations: the person typed their email, then didn't pay (and hasn't paid since).
    paid_emails = {(b.get("billing") or {}).get("email", "").lower()
                   async for b in db.workshop_bookings.find({"status": "paid"}, {"_id": 0, "billing": 1})}
    unfinished = []
    async for b in db.workshop_bookings.find({"status": {"$in": ["pending", "expired", "failed"]}, "created_at": {"$gte": since_iso}},
                                             {"_id": 0}).sort("created_at", -1):
        em = ((b.get("billing") or {}).get("email") or "").lower()
        if (not em or em in paid_emails or b.get("insight_hidden") or core.is_internal(em)
                or any(u["email"].lower() == em for u in unfinished)):
            continue
        unfinished.append({"booking_id": b["id"], "number": b["number"], "email": em, "name": (b.get("billing") or {}).get("name", ""),
                           "seats": b.get("seats"), "total": b.get("total"), "at": b.get("created_at"), "reminded_at": b.get("reminded_at")})
    # + people who only got as far as filling in step 1 (academy_starts.py). Someone
    # in both lists is one row: the booking, with what the form told us.
    import academy_starts
    starts = {s["email"]: s for s in await academy_starts.rows(since_iso, paid_emails)}
    for x in unfinished:
        s = starts.pop(x["email"], None) or {}
        x.update(step="pay", whatsapp=s.get("whatsapp", ""), start_id=s.get("id"), remind=bool(s.get("remind")), emailed_at=s.get("emailed_at"), wa_at=s.get("wa_at"))
    unfinished += [{"booking_id": None, "number": "", "email": s["email"], "name": s["name"], "seats": s["seats"], "total": None, "at": s["updated_at"], "reminded_at": None,
                    "step": s["step"], "whatsapp": s["whatsapp"], "start_id": s["id"], "remind": bool(s.get("remind")), "emailed_at": s.get("emailed_at"), "wa_at": s.get("wa_at")}
                   for s in starts.values()]
    unfinished.sort(key=lambda x: x["at"] or "", reverse=True)
    cmap = await _contacts_by_email([x["email"] for x in leads] + [x["email"] for x in unfinished])
    paid_users = paid_emails
    lead_clicks: dict = {}
    ids = [x["user_id"] for x in leads]
    async for r in db.academy_lead_clicks.find({"user_id": {"$in": ids}}, {"_id": 0}):
        lead_clicks.setdefault(r["user_id"], {})[r["key"]] = r["n"]
    for x in leads:
        x["clicks"] = lead_clicks.get(x["user_id"], {})
        c = cmap.get(x["email"])
        x["consent"] = core.consent_label(c)
        x["can_market"] = core.can_market(c)
        x["booked"] = x["email"].lower() in paid_users
        x["top_clicks"] = sorted((x.get("clicks") or {}).items(), key=lambda kv: -kv[1])[:3]
    for x in unfinished:
        c = cmap.get(x["email"])
        x["consent"] = core.consent_label(c)
        x["can_market"] = core.can_market(c)
        x["can_remind"] = core.can_remind(x, c)
    return {"days": days, "since": since_day, "until": _day(),
            "people_since": people_since, "machines": await growth.machines_between(since_day, _day(), area="academy"),
            "totals": {"visits": steps.get("page", 0), "register_opened": steps.get("register", 0), "paid": paid,
                       "email_clicks": email_clicks, "from_email": from_email, "scanner_only": scanner_clicks,
                       "leads": len(leads), "leads_with_consent": sum(1 for x in leads if x["can_market"])},
            "daily": [daily[k] for k in sorted(daily)],
            "clicks": [{"key": k, "n": v} for k, v in sorted(clicks.items(), key=lambda kv: -kv[1])[:30]],
            "funnel": core.funnel_notes(core.funnel(steps, paid)),
            "leads": leads, "unfinished": unfinished, "paid": paid_rows}


class ToListIn(BaseModel):
    emails: List[str] = []
    name: str = ""


@admin_router.post("/to-list")
async def to_list(body: ToListIn, user: dict = Depends(require_admin)):
    """A new Marketing list with the chosen leads — ONLY those with marketing
    consent go in; the rest are counted and left out (never emailed)."""
    emails = list(dict.fromkeys(e.strip().lower() for e in body.emails if e and "@" in e))[:5000]
    if not emails:
        raise HTTPException(status_code=400, detail="Choose at least one lead.")
    cmap = await _contacts_by_email(emails)
    ok = [cmap[e] for e in emails if core.can_market(cmap.get(e))]
    if not ok:
        raise HTTPException(status_code=400, detail="None of these people have agreed to marketing emails, so they can't be added to a campaign list.")
    name = " ".join((body.name or "").split())[:80] or f"Academy leads {_day()}"
    lid = str(uuid.uuid4())
    await db.mk_lists.insert_one({"id": lid, "name": name, "kind": "static", "rules": [], "created_at": _now().isoformat(),
                                  "created_by": user.get("email", ""), "source": "academy-insights"})
    for c in ok:
        await db.mk_contacts.update_one({"id": c["id"]}, {"$addToSet": {"lists": lid}})
    await audit_log(db, "ACADEMY_LEADS_TO_LIST", email=user.get("email", ""), role=user.get("role", ""),
                    meta={"list": name, "added": len(ok), "left_out_no_consent": len(emails) - len(ok)})
    return {"list_id": lid, "name": name, "added": len(ok), "left_out": len(emails) - len(ok)}


@admin_router.post("/hide/{booking_id}")
async def hide(booking_id: str, user: dict = Depends(require_admin)):
    """Take an unfinished registration off the Insights list (a test, a duplicate,
    someone who booked another way). The booking record itself is kept."""
    r = await db.workshop_bookings.update_one({"id": booking_id, "status": {"$in": ["pending", "expired", "failed"]}},
                                              {"$set": {"insight_hidden": True, "insight_hidden_by": user.get("email", ""), "insight_hidden_at": _now().isoformat()}})
    if not getattr(r, "matched_count", 0) and not getattr(r, "modified_count", 0):
        raise HTTPException(status_code=404, detail="Unfinished registration not found.")
    await audit_log(db, "ACADEMY_UNFINISHED_HIDDEN", email=user.get("email", ""), role=user.get("role", ""), meta={"booking_id": booking_id})
    return {"ok": True}


@admin_router.post("/forget/{user_id}")
async def forget(user_id: str, user: dict = Depends(require_admin)):
    """Privacy Notice §2.13 — someone withdrew consent: delete their Academy
    activity record and stop recording it for their account (anonymous counts
    still happen, as for anyone not signed in)."""
    lead = await db.academy_leads.find_one({"user_id": user_id}, {"_id": 0, "email": 1})
    await db.academy_leads.delete_one({"user_id": user_id})
    await db.academy_lead_clicks.delete_many({"user_id": user_id})
    await db.users.update_one({"id": user_id}, {"$set": {"academy_optout": True, "academy_optout_at": _now().isoformat()}})
    await audit_log(db, "ACADEMY_LEAD_FORGOTTEN", email=user.get("email", ""), role=user.get("role", ""), meta={"user_id": user_id, "email": (lead or {}).get("email", "")})
    return {"ok": True}


@admin_router.post("/remind/{booking_id}")
async def remind(booking_id: str, user: dict = Depends(require_admin)):
    """One "complete your booking" email to someone who started registering
    but didn't pay — only with marketing consent, only once per booking."""
    import growth
    b = await db.workshop_bookings.find_one({"id": booking_id}, {"_id": 0})
    if not b or b.get("status") not in ("pending", "expired", "failed"):
        raise HTTPException(status_code=404, detail="Unfinished registration not found.")
    if b.get("reminded_at"):
        raise HTTPException(status_code=400, detail="A reminder was already sent for this registration.")
    em = ((b.get("billing") or {}).get("email") or "").lower()
    c = (await _contacts_by_email([em])).get(em)
    if not core.can_market(c):
        raise HTTPException(status_code=400, detail="This person hasn't agreed to marketing emails, so no reminder can be sent.")
    ws = await db.workshops.find_one({"id": b["workshop_id"]}, {"_id": 0, "title": 1, "published": 1})
    if not (ws or {}).get("published"):
        raise HTTPException(status_code=400, detail="Registration for this workshop isn't open.")
    blocks = [{"type": "heading", "text": "Your seat is still waiting, {{first_name|there}}"},
              {"type": "text", "text": f"You started registering for {ws.get('title')} but didn't finish. Seats are limited — "
                                       "pick up where you left off whenever you're ready."},
              {"type": "button", "label": "Complete my registration", "url": f"{_site()}/academy/register?utm_source=email&utm_campaign=academy-reminder"}]
    ok = await growth._send_auto("academy_remind", c, {"id": b["id"], "order_number": b["number"]}, "Your Academy seat is still waiting",
                                 blocks, occasion=f"academy-remind:{b['id']}")
    if not ok:
        raise HTTPException(status_code=502, detail="The email couldn't be sent — try again later.")
    await db.workshop_bookings.update_one({"id": b["id"]}, {"$set": {"reminded_at": _now().isoformat(), "reminded_by": user.get("email", "")}})
    await audit_log(db, "ACADEMY_REMINDER_SENT", email=user.get("email", ""), role=user.get("role", ""), meta={"booking": b["number"]})
    return {"sent": True}
