"""
Growth tools (Marketing → Growth): where buyers come from, partner links with
personal discount codes, the Google Merchant Center feed, and two automated
emails (abandoned checkout, review request). Pure rules: growth_core.py.

PRIVACY
* Visits are counted with a cookie-free beacon, once per browser session, and
  only once the visitor has behaved like a person (lib/attribution.js):
  channel, partner code and landing path only — no IP, no identifier, no
  referrer path (host only). Nothing about a person is stored, so it needs no
  consent banner (same reasoning as lib/attribution.js).
* The abandoned-checkout email goes ONLY to people with marketing consent (a
  subscribed contact, or the "email me" box ticked on that checkout). The
  review request goes to buyers who have not unsubscribed or bounced. Both
  carry the one-click unsubscribe, and each order gets at most one of each.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel

import growth_core as gc
import jobs as _jobs
import marketing as mk
import marketing_core as core
from audit import audit_log
from extensions import db, get_current_user, require_admin, require_superadmin

log = logging.getLogger(__name__)
SITE = mk.SITE
AUTO_KEY = "mk_automations"
AUTO_DEFAULTS = {"abandoned": {"enabled": False, "delay_hours": 2},
                 "review": {"enabled": False, "days_after_delivery": 10},
                 # Payment reminders for unpaid orders (payment_nudge_core):
                 # off until switched on — see the consent note at nudge_pass.
                 "nudge": {"enabled": False}}
AUTO_CAMPAIGNS = {
    "abandoned": {"id": "auto-abandoned", "name": "Automation: abandoned checkout",
                  "subject": "{{first_name|You}}, your books are waiting"},
    "review": {"id": "auto-review", "name": "Automation: review request",
               "subject": "How are you finding your book, {{first_name|reader}}?"},
    # Sent by hand from Admin → Users → "Ask for feedback" (customer_feedback.py),
    # through the same tracked sender, so it shows in Campaigns like the others.
    "feedback": {"id": "auto-feedback", "name": "Automation: customer feedback",
                 "subject": "{{first_name|Hello}}, how are we doing?"},
    # "May we share your words on our website?" — one email per 4–5★ answer, sent
    # by hand from the Customer feedback panel (customer_feedback.ask_permission).
    # Admin → Academy workshops → Insights → "Send reminder" (academy_insights.remind):
    # one email to someone who started registering but didn't pay — marketing consent only.
    "academy_remind": {"id": "auto-academy-remind", "name": "Automation: Academy registration reminder",
                       "subject": "Your Academy seat is still waiting"},
    "feedback_permission": {"id": "auto-feedback-permission", "name": "Automation: permission to quote feedback",
                            "subject": "{{first_name|Hello}}, may we share your kind words?"},
}

public_router = APIRouter(prefix="/api", tags=["growth-public"])
admin_router = APIRouter(prefix="/api/admin/marketing/growth", tags=["growth-admin"], dependencies=[Depends(require_admin)])


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso() -> str:
    return _now().isoformat()


async def _partner_codes() -> set:
    return {p["code"] async for p in db.partners.find({}, {"_id": 0, "code": 1})}


# -------------------------------------------------------------- visits ---
SETTINGS_KEY = "growth_settings"
# Visit tallies written by the Oct 2026 counting rules carry v=2. Earlier ones
# (substring channel rules, staff and office included) stay in the database
# but are never read for the funnel: the window simply starts at the first v=2
# day, so no inaccurate count is ever mixed in and nothing has to be deleted.
VISIT_V = 2
# Dec 2026: PEOPLE ONLY. The site now sends a visit, a step or an Academy count
# only after the visitor behaved like a person, marked "proven"; those tallies
# carry v=3 (visit_stats, visit_dims, step_stats, academy_stats). The first day
# that has one is `people_since`, and gc.counts() picks ONE rule per day: v=3
# from that day on, whatever was counted before it. Old days are neither
# corrected nor deleted.
#
# Unmarked beacons (a tab still running the site from before) are counted the
# old way until the first proven visit arrives — so nothing is lost if the API
# is deployed before the site — and ignored afterwards: we can't tell a person
# from a scanner in them, so they are neither. On the switch day itself the few
# hours counted the old way are left out, so no day ever mixes the two rules.
PEOPLE_V = 3
VISIT_VS = {"$in": [VISIT_V, PEOPLE_V]}
# Sessions that never behaved like a person go to visit_machines ({day, area,
# n}), a collection of their own, so no reader of visits can add them in by mistake.
#
# How many different landing pages / referring sites one day may hold. Anyone
# can post to /t/visit, and a made-up path is a new row each time: past this,
# they share one row. A real day has far fewer.
DIM_KEYS_PER_DAY = 1000
OTHER_KEY = "(other)"
_PEOPLE: dict = {"since": None}
_SETTINGS_CACHE: dict = {"at": 0.0, "v": None}


async def growth_settings(fresh: bool = False) -> dict:
    """Office networks to leave out of the counts (Admin → Marketing → Growth)."""
    import time
    if not fresh and _SETTINGS_CACHE["v"] is not None and time.monotonic() - _SETTINGS_CACHE["at"] < 60:
        return _SETTINGS_CACHE["v"]
    doc = await db.integrations.find_one({"key": SETTINGS_KEY}, {"_id": 0}) or {}
    v = {"office_ips": gc.clean_nets(doc.get("office_ips") or [])}
    _SETTINGS_CACHE.update(at=time.monotonic(), v=v)
    return v


async def people_since() -> Optional[str]:
    """The IST day counting people began (first proven visit), or None before
    that. It never changes once set, so it is looked up until found, then kept."""
    if _PEOPLE["since"] is None:
        first = await db.visit_stats.find_one({"v": PEOPLE_V}, {"_id": 0, "day": 1}, sort=[("day", 1)])
        _PEOPLE["since"] = (first or {}).get("day")
    return _PEOPLE["since"]


async def machines_between(start_day: str, end_day: str, area: Optional[str] = None) -> int:
    """Sessions left out as machines in these days (0 before people_since)."""
    q = {"day": {"$gte": start_day, "$lte": end_day}, **({"area": area} if area else {})}
    return sum([int(x.get("n") or 0) async for x in db.visit_machines.find(q, {"_id": 0, "n": 1})])


async def is_countable(d: dict) -> bool:
    """Proven, or unmarked while the old rule still applies (see PEOPLE_V)."""
    return bool(d.get("proven")) or await people_since() is None


def rule_of(d: dict) -> dict:
    """The rule a visit_dims / step_stats / academy_stats row is counted under. Rows from before
    Dec 2026 have no v at all, so "no v" is part of the key: an old tab's
    correction can't land on a new row."""
    return {"v": PEOPLE_V if d.get("proven") else {"$exists": False}}


_INDEXED = {"done": False}


async def _ensure_indexes() -> None:
    """Every beacon upserts on (day, …); without these each one scans the
    whole tally collection, which grows by a few thousand rows a month."""
    if _INDEXED["done"]:
        return
    try:
        await db.visit_stats.create_index([("day", 1), ("channel", 1), ("ref", 1)])
        await db.visit_stats.create_index([("v", 1), ("day", 1)])   # when did each rule start
        await db.visit_machines.create_index([("day", 1), ("area", 1)])
        await db.visit_dims.create_index([("day", 1), ("dim", 1), ("key", 1)])
        await db.step_stats.create_index([("day", 1), ("channel", 1), ("step", 1)])
    except Exception:  # noqa: BLE001 — counting must never fail on an index
        log.exception("growth: index creation failed")
    _INDEXED["done"] = True


async def _beacon(request: Request) -> Optional[tuple]:
    """Shared by every counter: (body, attribution, channel, user-agent), or
    None when this request must not be counted — a bot, our prerenderer, or a
    browser on the office network. The IP is compared, never stored."""
    ua = request.headers.get("user-agent", "")
    if gc.is_bot(ua):
        return None
    await _ensure_indexes()
    from antispam import client_ip
    if gc.ip_in(client_ip(request), (await growth_settings())["office_ips"]):
        return None
    try:
        raw = (await request.body())[:2000]
        d = json.loads(raw or b"{}")
        if not isinstance(d, dict):
            raise ValueError
    except (ValueError, UnicodeDecodeError):
        return None
    attr = {k: str(d.get(k) or "")[:120] for k in ("utm_source", "utm_medium", "utm_campaign", "ref", "referrer")}
    # In-app browsers (Instagram, Facebook, LinkedIn…) send no referrer; the
    # server reads the app from the user agent rather than trusting the body.
    attr["in_app"] = gc.in_app(ua)
    channel = gc.channel_of(attr, partner_codes=await _partner_codes())
    return d, attr, channel, ua


@public_router.post("/t/visit")
async def track_visit(request: Request):
    """One verdict per browser session (sent by the site with sendBeacon as
    text/plain, so no CORS preflight): {proven: 1, …} once the visitor behaved
    like a person, or {machine: 1, path} when they left without. Bots, our
    prerenderer, signed-in staff (the site never sends it for them) and the
    office network are ignored.

    Besides the channel count it keeps three cookie-free tallies per day:
    landing page, referring site (host only) and device type. Nothing that
    identifies a person is stored."""
    b = await _beacon(request)
    if not b:
        return Response(status_code=204)
    d, attr, channel, ua = b
    path = gc.landing_key(str(d.get("path") or "/"))
    if path.lower() == "/unsubscribe":
        return Response(status_code=204)   # not a visit to the shop, nor a machine
    day = _ist_day()
    if d.get("machine"):
        await db.visit_machines.update_one({"day": day, "area": gc.area_of(path)}, {"$inc": {"n": 1}}, upsert=True)
        return Response(status_code=204)
    if not await is_countable(d):
        return Response(status_code=204)
    key = _visit_key(d, day, channel, attr)
    await db.visit_stats.update_one(key, {"$inc": {"n": 1}, "$setOnInsert": key}, upsert=True)
    for dim, k in _dims(path, attr, ua):
        row = {"day": day, "dim": dim, "key": k, **rule_of(d)}
        r = await db.visit_dims.update_one(row, {"$inc": {"n": 1}})
        if not getattr(r, "matched_count", 0):   # first of the day: is there room for a new row?
            if await db.visit_dims.count_documents({"day": day, "dim": dim}) >= DIM_KEYS_PER_DAY:
                row["key"] = OTHER_KEY
            await db.visit_dims.update_one(row, {"$inc": {"n": 1}}, upsert=True)
    # They had left without proof, were reported as a machine, then came back
    # (back/forward cache, or Forward) and proved it: take that machine back.
    try:
        when = _recent(d.get("machine_at")) if d.get("proven") else None
    except ValueError:   # the usual case: it never was a machine
        when = None
    if when:
        await db.visit_machines.update_one({"day": _ist_day(when), "area": gc.area_of(path), "n": {"$gt": 0}}, {"$inc": {"n": -1}})
    return Response(status_code=204)


def _visit_key(d: dict, day: str, channel: str, attr: dict) -> dict:
    return {"day": day, "channel": channel, "ref": gc.norm_code(attr.get("ref")) if channel == "Partner" else "",
            "v": PEOPLE_V if d.get("proven") else VISIT_V}


def _dims(path: str, attr: dict, ua: str) -> list:
    dims = [("device", gc.device_of(ua)), ("landing", path)]
    host = gc.referrer_host(attr.get("referrer") or "")
    if host and not host.endswith("oakbridge.in"):
        dims.append(("referrer", host[:80]))
    return dims


def _recent(at) -> Optional[datetime]:
    """A browser-sent time as UTC, if it is one a correction may be made for
    (the last two days). Raises ValueError when it isn't a time at all."""
    when = datetime.fromisoformat(str(at).replace("Z", "+00:00"))
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when if _now() - timedelta(days=2) <= when <= _now() + timedelta(minutes=5) else None


class UnvisitBody(BaseModel):
    at: str
    utm_source: Optional[str] = ""
    utm_medium: Optional[str] = ""
    utm_campaign: Optional[str] = ""
    ref: Optional[str] = ""
    referrer: Optional[str] = ""
    path: Optional[str] = "/"
    steps: Optional[list] = None
    proven: Optional[int] = 0


@public_router.post("/t/unvisit")
async def untrack_visit(body: UnvisitBody, request: Request, user: dict = Depends(get_current_user)):
    """Take back this session's visit (and any shopping steps) when the person
    turns out to be staff — they signed in during a visit that was already
    counted. Only a signed-in STAFF account can call it, so it cannot be used
    to pull numbers down; and it only subtracts what is there (never below 0)."""
    import rbac
    if user.get("role") not in rbac.ADMIN_ROLES:
        raise HTTPException(status_code=403, detail="Staff only")
    try:
        when = _recent(body.at)
    except ValueError:
        raise HTTPException(status_code=400, detail="Bad time")
    if not when:
        return {"ok": True, "undone": 0}
    day = _ist_day(when)
    ua = request.headers.get("user-agent", "")
    attr = {k: str(getattr(body, k) or "")[:120] for k in ("utm_source", "utm_medium", "utm_campaign", "ref", "referrer")}
    attr["in_app"] = gc.in_app(ua)
    channel = gc.channel_of(attr, partner_codes=await _partner_codes())
    rule = {"proven": body.proven}   # take it back from where it was counted
    key = _visit_key(rule, day, channel, attr)
    undone = 0
    r = await db.visit_stats.update_one({**key, "n": {"$gt": 0}}, {"$inc": {"n": -1}})
    undone += getattr(r, "modified_count", 0) or 0
    for dim, k in _dims(gc.landing_key(body.path or "/"), attr, ua):
        await db.visit_dims.update_one({"day": day, "dim": dim, "key": k, **rule_of(rule), "n": {"$gt": 0}}, {"$inc": {"n": -1}})
    for step in (body.steps or [])[:len(gc.STEPS)]:
        if step in gc.STEPS:
            await db.step_stats.update_one({"day": day, "channel": channel, "step": step, **rule_of(rule), "n": {"$gt": 0}}, {"$inc": {"n": -1}})
    return {"ok": True, "undone": undone}


@public_router.post("/t/step")
async def track_step(request: Request):
    """One count per session per shopping step (viewed a book, added to cart,
    opened checkout, opened payment), per channel — so the funnel shows WHERE
    buyers drop out, still without cookies."""
    b = await _beacon(request)
    if not b:
        return Response(status_code=204)
    d, _attr, channel, _ua = b
    step = str(d.get("step") or "")
    if step not in gc.STEPS or not await is_countable(d):
        return Response(status_code=204)
    await db.step_stats.update_one({"day": _ist_day(), "channel": channel, "step": step, **rule_of(d)}, {"$inc": {"n": 1}}, upsert=True)
    return Response(status_code=204)


# --------------------------------------------------------------- funnel ---
IST = timezone(timedelta(hours=5, minutes=30))


def _ist_day(dt: Optional[datetime] = None) -> str:
    """The calendar day in India. Tallies are kept per IST day so "this month"
    and "yesterday" mean what the team means — a UTC day would put the first
    5½ hours of every Indian day into the day before."""
    return (dt or _now()).astimezone(IST).strftime("%Y-%m-%d")


def _day(s: Optional[str]) -> Optional[datetime]:
    try:
        return datetime.strptime(str(s or ""), "%Y-%m-%d").replace(tzinfo=IST)
    except ValueError:
        return None


async def _window(days: int = 30, start: Optional[str] = None, end: Optional[str] = None) -> dict:
    """The period to report, as IST calendar days (inclusive) and the matching
    UTC instants for orders. Either `start`/`end` (YYYY-MM-DD, from the
    This month / Last month / Custom pickers) or the last `days` days.

    Visits only exist from the day counting began, so the period starts no
    earlier than that — otherwise 30 days of orders are divided by 4 days of
    visits and every rate is inflated (the live funnel showed Search at 9.7%
    this way, Oct 2026). A period entirely before that is reported as empty
    rather than silently moved."""
    today = _day(_ist_day())
    a, b = _day(start), _day(end)
    if a is None:
        days = max(1, min(int(days or 30), 365))
        a, b = today - timedelta(days=days - 1), today
    else:
        b = b or today
        if a > b:
            a, b = b, a
        b = min(b, today)
        a = max(a, b - timedelta(days=400))
    want = a.strftime("%Y-%m-%d")
    first = await db.visit_stats.find_one({"v": VISIT_VS}, {"_id": 0, "day": 1}, sort=[("day", 1)])
    first_day = first.get("day") if first else None
    start_day = max(want, first_day) if first_day else want
    end_day = b.strftime("%Y-%m-%d")
    lo = _day(start_day)
    return {
        "start_day": start_day, "end_day": end_day,
        "from_iso": lo.astimezone(timezone.utc).isoformat(),
        "to_iso": (b + timedelta(days=1)).astimezone(timezone.utc).isoformat(),   # exclusive
        "clamped": start_day != want, "empty": start_day > end_day, "requested": want,
    }


async def _staff() -> tuple:
    """Staff user ids and emails: their own orders (tests, demos) stay out of the funnel."""
    import rbac
    ids, emails = set(), set()
    async for u in db.users.find({"role": {"$in": list(rbac.ADMIN_ROLES)}}, {"_id": 0, "id": 1, "email": 1}):
        if u.get("id"):
            ids.add(u["id"])
        if u.get("email"):
            emails.add(str(u["email"]).lower())
    return ids, emails


async def _funnel_orders(w: dict) -> list:
    if w["empty"]:
        return []
    codes = await _partner_codes()
    ids, emails = await _staff()
    out = []
    async for o in db.orders.find({"created_at": {"$gte": w["from_iso"], "$lt": w["to_iso"]}},
                                  {"_id": 0, "attribution": 1, "coupon_code": 1, "payment_status": 1, "total": 1,
                                   "user_id": 1, "email": 1, "created_at": 1}):
        if o.get("user_id") in ids or str(o.get("email") or "").lower() in emails:
            continue
        out.append({"channel": gc.channel_of(o.get("attribution"), o.get("coupon_code") or "", codes),
                    "paid": o.get("payment_status") == "paid", "total": o.get("total"),
                    "day": _order_day(o.get("created_at"))})
    return out


def _order_day(created_at) -> str:
    try:
        return _ist_day(datetime.fromisoformat(str(created_at).replace("Z", "+00:00")))
    except ValueError:
        return str(created_at or "")[:10]


def _days_q(w: dict) -> dict:
    return {"$gte": w["start_day"], "$lte": w["end_day"]}


@admin_router.get("/funnel")
async def adm_funnel(days: int = 30, start: Optional[str] = None, end: Optional[str] = None):
    """Visits → viewed a book → cart → checkout → payment → paid, per channel."""
    w = await _window(days, start, end)
    ps = await people_since()
    visits: dict = {}
    async for v in db.visit_stats.find({"day": _days_q(w), "v": VISIT_VS}, {"_id": 0, "day": 1, "v": 1, "channel": 1, "n": 1}):
        if gc.counts(v, ps):
            visits[v["channel"]] = visits.get(v["channel"], 0) + int(v.get("n") or 0)
    steps: dict = {}
    async for x in db.step_stats.find({"day": _days_q(w)}, {"_id": 0, "day": 1, "v": 1, "channel": 1, "step": 1, "n": 1}):
        if not gc.counts(x, ps):
            continue
        steps.setdefault(x["channel"], {}).setdefault(x["step"], 0)
        steps[x["channel"]][x["step"]] += int(x.get("n") or 0)
    orders = await _funnel_orders(w)
    rows = gc.funnel_rows(visits, orders)
    for r in rows:
        r["steps"] = {k: steps.get(r["channel"], {}).get(k, 0) for k in gc.STEPS}
    tot = {k: sum(r[k] for r in rows) for k in ("visits", "checkouts", "paid", "revenue")}
    tot["visit_to_paid"] = round(tot["paid"] / tot["visits"], 4) if tot["visits"] else None
    tot["steps"] = {k: sum(r["steps"][k] for r in rows) for k in gc.STEPS}
    return {"days": days, "since": w["start_day"], "until": w["end_day"], "clamped": w["clamped"], "empty": w["empty"],
            "requested": w["requested"], "rows": rows, "total": tot,
            "people_since": ps, "machines": await machines_between(w["start_day"], w["end_day"]),
            "step_labels": gc.STEP_LABELS, "steps_since": await _first_day(db.step_stats)}


async def _first_day(coll) -> Optional[str]:
    d = await coll.find_one({}, {"_id": 0, "day": 1}, sort=[("day", 1)])
    return d.get("day") if d else None


@admin_router.get("/insights")
async def adm_insights(days: int = 30, start: Optional[str] = None, end: Optional[str] = None):
    """Top landing pages and referring sites, device split, and a daily
    visits / paid-orders trend — same window as the funnel."""
    w = await _window(days, start, end)
    ps = await people_since()
    dims: dict = {"landing": {}, "referrer": {}, "device": {}}
    async for x in db.visit_dims.find({"day": _days_q(w)}, {"_id": 0, "day": 1, "v": 1, "dim": 1, "key": 1, "n": 1}):
        if x.get("dim") in dims and gc.counts(x, ps):
            dims[x["dim"]][x["key"]] = dims[x["dim"]].get(x["key"], 0) + int(x.get("n") or 0)
    top = lambda d, n: [{"key": k, "n": v} for k, v in sorted(d.items(), key=lambda kv: -kv[1])[:n]]  # noqa: E731
    daily: dict = {}
    async for v in db.visit_stats.find({"day": _days_q(w), "v": VISIT_VS}, {"_id": 0, "day": 1, "v": 1, "n": 1}):
        if gc.counts(v, ps):
            daily.setdefault(v["day"], {"visits": 0, "paid": 0})["visits"] += int(v.get("n") or 0)
    for o in await _funnel_orders(w):
        if o["paid"] and o["day"]:
            daily.setdefault(o["day"], {"visits": 0, "paid": 0})["paid"] += 1
    # Every day of the period, oldest first, so the chart's x-axis is the
    # chosen period (e.g. last month) and not "the N days up to today".
    dates = []
    if not w["empty"]:
        d = _day(w["start_day"])
        while d.strftime("%Y-%m-%d") <= w["end_day"]:
            dates.append(d.strftime("%Y-%m-%d"))
            d += timedelta(days=1)
    return {"since": w["start_day"], "until": w["end_day"], "clamped": w["clamped"], "empty": w["empty"], "dates": dates,
            "landing": top(dims["landing"], 12), "referrer": top(dims["referrer"], 12),
            "device": dims["device"], "daily": daily, "people_since": ps, "machines": await machines_between(w["start_day"], w["end_day"]), "dims_since": await _first_day(db.visit_dims)}


class GrowthSettingsBody(BaseModel):
    office_ips: Optional[list] = None


@admin_router.get("/settings")
async def adm_growth_settings():
    return await growth_settings(fresh=True)


@admin_router.put("/settings")
async def adm_save_growth_settings(body: GrowthSettingsBody, user: dict = Depends(require_admin)):
    nets = gc.clean_nets(body.office_ips or [])
    await db.integrations.update_one({"key": SETTINGS_KEY}, {"$set": {"key": SETTINGS_KEY, "office_ips": nets}}, upsert=True)
    _SETTINGS_CACHE.update(at=0.0, v=None)
    await audit_log(db, "GROWTH_SETTINGS_SAVED", email=user.get("email", ""), role=user.get("role", ""), meta={"office_ips": len(nets)})
    return {"office_ips": nets}


@admin_router.get("/my-ip")
async def adm_my_ip(request: Request):
    """The address this admin is browsing from, to add as the office network."""
    from antispam import client_ip
    return {"ip": client_ip(request)}


# ------------------------------------------------------------- partners ---
class PartnerBody(BaseModel):
    name: Optional[str] = None
    kind: Optional[str] = None
    email: Optional[str] = None
    code: Optional[str] = None
    discount_percent: Optional[float] = None
    active: Optional[bool] = None
    author_id: Optional[str] = None


def _share_link(p: dict) -> str:
    base = f"{SITE}/authors/{p['author_id']}" if p.get("author_id") else f"{SITE}/"
    return f"{base}?ref={p['code']}"


@admin_router.get("/partners")
async def adm_partners(days: int = 90):
    """Each partner with their link and what it produced (visits, paid orders,
    revenue, copies) in the last N days."""
    since = (_now() - timedelta(days=max(1, min(days, 365)))).isoformat()
    since_day = since[:10]
    ps = await people_since()
    out = []
    for p in await db.partners.find({}, {"_id": 0}).sort("created_at", -1).to_list(1000):
        code = p["code"]
        v = sum([int(x.get("n") or 0) async for x in db.visit_stats.find({"ref": code, "day": {"$gte": since_day}}, {"_id": 0, "day": 1, "v": 1, "n": 1})
                 if gc.counts(x, ps)])
        paid = await db.orders.find({"created_at": {"$gte": since}, "payment_status": "paid",
                                     "$or": [{"coupon_code": code}, {"attribution.ref": code}]},
                                    {"_id": 0, "total": 1, "items": 1}).to_list(5000)
        out.append({**p, "link": _share_link(p), "visits": v, "orders": len(paid),
                    "revenue": round(sum(float(o.get("total") or 0) for o in paid), 2),
                    "copies": sum(int(i.get("quantity") or 0) for o in paid for i in o.get("items") or [])})
    return {"partners": out, "kinds": gc.PARTNER_KINDS}


@admin_router.post("/partners")
async def adm_new_partner(body: PartnerBody, user: dict = Depends(require_admin)):
    """A partner = a share link + a personal discount code (a normal coupon,
    so checkout and invoices need nothing new)."""
    name = (body.name or "").strip()[:120]
    code = gc.norm_code(body.code or "")
    if not name or not gc.CODE_RE.match(code):
        raise HTTPException(status_code=400, detail="Give a name and a code of 3–24 letters or numbers (e.g. KANNAN10).")
    kind = body.kind if body.kind in gc.PARTNER_KINDS else "other"
    pct = float(body.discount_percent if body.discount_percent is not None else 10)
    if not 0 <= pct <= 50:
        raise HTTPException(status_code=400, detail="Discount must be between 0 and 50%.")
    if await db.partners.find_one({"code": code}) or await db.coupons.find_one({"code": code}):
        raise HTTPException(status_code=409, detail=f"The code {code} is already used.")
    now = _iso()
    if pct > 0:
        await db.coupons.insert_one({"id": str(uuid.uuid4()), "code": code, "kind": "percent", "value": pct, "min_order": 0,
                                     "max_uses": 0, "used_count": 0, "active": True, "expires_at": None,
                                     "description": f"Partner: {name}", "created_at": now, "partner": True})
    p = {"id": str(uuid.uuid4()), "name": name, "kind": kind, "email": (body.email or "").strip()[:200], "code": code,
         "discount_percent": pct, "active": True, "author_id": (body.author_id or "").strip() or None,
         "created_at": now, "created_by": user.get("email", "")}
    await db.partners.insert_one(dict(p))
    await audit_log(db, "GROWTH_PARTNER_CREATED", email=user.get("email", ""), role=user.get("role", ""),
                    meta={"partner": p["id"], "code": code, "kind": kind, "discount": pct})
    return {**p, "link": _share_link(p)}


@admin_router.patch("/partners/{pid}")
async def adm_save_partner(pid: str, body: PartnerBody, user: dict = Depends(require_admin)):
    p = await db.partners.find_one({"id": pid}, {"_id": 0})
    if not p:
        raise HTTPException(status_code=404, detail="Partner not found")
    upd = {}
    if body.name is not None and body.name.strip():
        upd["name"] = body.name.strip()[:120]
    if body.kind in gc.PARTNER_KINDS:
        upd["kind"] = body.kind
    if body.email is not None:
        upd["email"] = body.email.strip()[:200]
    if body.active is not None:
        upd["active"] = bool(body.active)
        # Switching a partner off also stops their discount code.
        await db.coupons.update_one({"code": p["code"]}, {"$set": {"active": bool(body.active)}})
    if body.discount_percent is not None:
        pct = float(body.discount_percent)
        if not 0 <= pct <= 50:
            raise HTTPException(status_code=400, detail="Discount must be between 0 and 50%.")
        upd["discount_percent"] = pct
        await db.coupons.update_one({"code": p["code"]}, {"$set": {"value": pct}})
    if upd:
        await db.partners.update_one({"id": pid}, {"$set": upd})
    p = await db.partners.find_one({"id": pid}, {"_id": 0})
    return {**p, "link": _share_link(p)}


# --------------------------------------------------------- merchant feed ---
@public_router.get("/feeds/google-merchant.xml")
async def merchant_feed():
    """Google Merchant Center product feed (free listings). Add this URL once
    in Merchant Center → Products → Feeds → Scheduled fetch (daily)."""
    from emailer import media_url
    items = []
    async for b in db.books.find({"enabled": {"$ne": False}}, {"_id": 0}):
        it = gc.merchant_item(b, site=SITE, image_url=media_url(b.get("cover_image") or ""))
        if it:
            items.append(it)
    return Response(content=gc.feed_xml(items, site=SITE), media_type="application/xml; charset=utf-8",
                    headers={"Cache-Control": "public, max-age=3600"})


# ----------------------------------------------------------- automations ---
async def get_automations() -> dict:
    doc = await db.integrations.find_one({"key": AUTO_KEY}, {"_id": 0}) or {}
    out = {}
    for k, d in AUTO_DEFAULTS.items():
        out[k] = {**d, **(doc.get(k) or {})}
    return out


class AutomationsBody(BaseModel):
    abandoned: Optional[dict] = None
    review: Optional[dict] = None
    nudge: Optional[dict] = None


@admin_router.get("/automations")
async def adm_automations():
    cfg = await get_automations()
    stats = {}
    for k, c in AUTO_CAMPAIGNS.items():
        stats[k] = {"sent": await db.mk_sends.count_documents({"campaign_id": c["id"], "status": {"$in": ["sent", "bounced", "complained"]}}),
                    "campaign_id": c["id"]}
    # Payment reminders go as order emails (Email Manager "payment_reminder"),
    # not campaign sends: counted from the orders they were sent for, with how
    # many of those orders were paid afterwards — the number that matters.
    sent = {"$or": [{"payment_nudge1_at": {"$regex": "^\\d"}}, {"payment_nudge2_at": {"$regex": "^\\d"}}]}
    stats["nudge"] = {"sent": await db.orders.count_documents(sent),
                      "paid_after": await db.orders.count_documents({**sent, "payment_status": "paid"})}
    return {"config": cfg, "stats": stats}


@admin_router.put("/automations")
async def adm_save_automations(body: AutomationsBody, user: dict = Depends(require_superadmin)):
    cur = await get_automations()
    if body.abandoned is not None:
        a = body.abandoned
        cur["abandoned"] = {"enabled": bool(a.get("enabled", cur["abandoned"]["enabled"])),
                            "delay_hours": max(1, min(int(a.get("delay_hours", cur["abandoned"]["delay_hours"]) or 2), 24))}
    if body.nudge is not None:
        cur["nudge"] = {"enabled": bool(body.nudge.get("enabled", cur["nudge"]["enabled"]))}
    if body.review is not None:
        r = body.review
        cur["review"] = {"enabled": bool(r.get("enabled", cur["review"]["enabled"])),
                         "days_after_delivery": max(3, min(int(r.get("days_after_delivery", cur["review"]["days_after_delivery"]) or 10), 30))}
    await db.integrations.update_one({"key": AUTO_KEY}, {"$set": {"key": AUTO_KEY, **cur}}, upsert=True)
    await audit_log(db, "GROWTH_AUTOMATIONS_SAVED", email=user.get("email", ""), role=user.get("role", ""), meta=cur)
    return {"config": cur}


async def _auto_campaign(kind: str) -> dict:
    """The campaign record an automation's sends belong to, so opens, clicks,
    unsubscribes and orders show in Campaigns like any other email."""
    c = AUTO_CAMPAIGNS[kind]
    await db.mk_campaigns.update_one(
        {"id": c["id"]},
        {"$setOnInsert": {"id": c["id"], "name": c["name"], "channel": "email", "kind": "automation",
                          "status": "automation", "subject": c["subject"], "preheader": "", "blocks": [], "links": [],
                          "audience": {}, "created_at": _iso(), "created_by": "system", "stats": {}}},
        upsert=True)
    return c


def _book_block(item: dict, book: dict) -> dict:
    from emailer import media_url
    return {"type": "book", "title": book.get("title") or item.get("title", ""), "author": book.get("author", ""),
            "cover": media_url(book.get("cover_image") or item.get("cover_image") or ""),
            "price": f"₹{float(book.get('price') or item.get('price') or 0):.0f}", "url": f"{SITE}/books/{book.get('id') or item.get('book_id')}"}


async def _send_auto(kind: str, contact: dict, order: dict, subject: str, blocks: list, occasion: Optional[str] = None) -> bool:
    """One automated email through SES, tracked like a campaign email (its own
    links kept on the send, so each recipient's book links are tracked).

    `occasion` = what this email is for (the order, the feedback request), so
    the same automation can reach the same person again for a NEW occasion —
    see marketing.ensure_send_indexes. Never raises on a duplicate: returns
    False (it used to crash the request — "Network Error", 16 Dec 2026)."""
    st = await mk.get_settings()
    camp = await _auto_campaign(kind)
    links = core.collect_links(blocks)
    sid = str(uuid.uuid4())
    ensure = getattr(mk, "ensure_send_indexes", None)
    if ensure:
        await ensure()
    try:
        await db.mk_sends.insert_one({"id": sid, "campaign_id": camp["id"], "contact_id": contact["id"], "to": contact["email"],
                                      "status": "queued", "queued_at": _iso(), "priority": 1, "links": links,
                                      "order_id": order.get("id"), "automation": kind,
                                      "occasion": str(occasion or order.get("id") or sid)})
    except Exception as e:  # noqa: BLE001
        if "duplicate key" in str(e).lower() or "E11000" in str(e):
            log.warning("growth: %s email already sent for this occasion (%s)", kind, occasion or order.get("id"))
            return False
        raise
    L = mk._links(sid)
    html_doc, text_doc = core.render_email(
        blocks, brand=mk.email_brand(st),
        contact=contact, link_for=lambda u: L["click"](links.index(u)) if u in links else u,
        open_pixel=L["open"], unsubscribe_url=L["unsub_page"])
    raw = mk.build_mime(st=st, to=contact["email"], subject=core.personalise(subject, contact),
                        html_doc=html_doc, text_doc=text_doc, unsub_post=L["unsub_post"])
    try:
        mid = await asyncio.to_thread(mk._send_raw, raw)
    except Exception as e:  # noqa: BLE001
        await db.mk_sends.update_one({"id": sid}, {"$set": {"status": "failed", "error": str(e)[:300]}})
        log.warning("growth: %s email failed for order %s: %s", kind, order.get("order_number"), e)
        return False
    await db.mk_sends.update_one({"id": sid}, {"$set": {"status": "sent", "message_id": mid, "sent_at": _iso()}})
    await db.mk_contacts.update_one({"id": contact["id"]}, {"$inc": {"stats.sent": 1}, "$set": {"last_sent_at": _iso()}})
    return True


def _mailable(c: Optional[dict], *, need_consent: bool) -> bool:
    if not c or c.get("suppressed") or c.get("email_status") in ("invalid", "suppressed"):
        return False
    cs = (c.get("email_consent") or {}).get("status")
    if cs in ("unsubscribed", "complained", "lapsed"):
        return False
    return cs == "subscribed" if need_consent else True


async def run_automations(dry_run: bool = False, force: bool = False) -> dict:
    """Hourly (job "mk_auto"). Each order gets at most one of each email.
    dry_run counts what would go out (nothing sent or marked); force runs the
    count even for an automation that is switched off (the preview)."""
    cfg = await get_automations()
    now = _now()
    out = {"abandoned": {"sent": 0, "skipped": {}}, "review": {"sent": 0, "skipped": {}}, "nudge": {"sent": 0, "skipped": {}}}

    def skip(kind, why):
        out[kind]["skipped"][why] = out[kind]["skipped"].get(why, 0) + 1

    if cfg["nudge"]["enabled"] or force:
        await nudge_pass(now, out, skip, dry_run=dry_run)

    if cfg["abandoned"]["enabled"] or force:
        since = (now - timedelta(hours=48)).isoformat()
        async for o in db.orders.find({"created_at": {"$gte": since}, "payment_status": {"$ne": "paid"},
                                       "abandoned_email_at": {"$exists": False}}, {"_id": 0}):
            if not gc.abandoned_due(o, now, cfg["abandoned"]["delay_hours"]):
                continue
            if cfg["nudge"]["enabled"]:
                # The payment reminders cover this order (with its one-click
                # pay link); a third email about the same order is too many.
                skip("abandoned", "covered by payment reminders")
                continue
            email = (o.get("email") or "").strip().lower()
            # Bought since (a second attempt that worked)? Then nothing to remind.
            if await db.orders.find_one({"email": {"$regex": f"^{re.escape(email)}$", "$options": "i"},
                                         "payment_status": "paid", "created_at": {"$gte": o["created_at"]}}, {"_id": 1}):
                if not dry_run:
                    await db.orders.update_one({"id": o["id"]}, {"$set": {"abandoned_email_at": "skipped: paid later"}})
                skip("abandoned", "paid later")
                continue
            if dry_run:
                ex = await db.mk_contacts.find_one({"email_norm": core.normalise_email(email)}, {"_id": 0})
                if o.get("email_marketing_optin") and not (ex and (ex.get("suppressed") or (ex.get("email_consent") or {}).get("status") in ("unsubscribed", "complained"))):
                    out["abandoned"]["sent"] += 1
                elif _mailable(ex, need_consent=True):
                    out["abandoned"]["sent"] += 1
                else:
                    skip("abandoned", "no marketing consent")
                continue
            c = await mk.upsert_contact(email, name=o.get("full_name", ""), phone=o.get("phone", ""), source="checkout",
                                        email_consent="subscribed" if o.get("email_marketing_optin") else None)
            c = await db.mk_contacts.find_one({"id": (c or {}).get("id")}, {"_id": 0}) if c else None
            if not _mailable(c, need_consent=True):
                await db.orders.update_one({"id": o["id"]}, {"$set": {"abandoned_email_at": "skipped: no marketing consent"}})
                skip("abandoned", "no marketing consent")
                continue
            recent = await db.mk_sends.find_one({"campaign_id": AUTO_CAMPAIGNS["abandoned"]["id"], "contact_id": c["id"],
                                                 "sent_at": {"$gte": (now - timedelta(days=7)).isoformat()}}, {"_id": 1})
            if recent:
                await db.orders.update_one({"id": o["id"]}, {"$set": {"abandoned_email_at": "skipped: reminded this week"}})
                skip("abandoned", "already reminded this week")
                continue
            books = []
            for it in (o.get("items") or [])[:6]:
                b = await db.books.find_one({"id": it.get("book_id")}, {"_id": 0}) or {}
                books.append(_book_block(it, {**b, "id": it.get("book_id")}))
            blocks = [{"type": "heading", "text": "Your order isn't finished yet"},
                      {"type": "text", "text": "Hi {{first_name}}, you were checking out but the payment didn't go through. "
                                               "Your books are still available — it takes a minute to finish."},
                      *books,
                      {"type": "button", "label": "Complete my order", "url": f"{SITE}/cart"},
                      {"type": "text", "text": "Questions about the order or payment? Just reply to this email."}]
            # Claimed first, so a second worker can never send it twice.
            claim = await db.orders.update_one({"id": o["id"], "abandoned_email_at": {"$exists": False}},
                                               {"$set": {"abandoned_email_at": _iso()}})
            if claim.modified_count != 1:
                continue
            if await _send_auto("abandoned", c, o, AUTO_CAMPAIGNS["abandoned"]["subject"], blocks):
                out["abandoned"]["sent"] += 1

    if cfg["review"]["enabled"] or force:
        days = cfg["review"]["days_after_delivery"]
        async for o in db.orders.find({"payment_status": "paid", "status": "delivered", "review_email_at": {"$exists": False}},
                                      {"_id": 0}):
            if not gc.review_due(o, now, days):
                continue
            ids = [it.get("book_id") for it in o.get("items") or [] if it.get("book_id")]
            done = {r["book_id"] async for r in db.reviews.find({"user_id": o.get("user_id"), "book_id": {"$in": ids}},
                                                                 {"_id": 0, "book_id": 1})} if o.get("user_id") else set()
            todo = [i for i in ids if i not in done][:4]
            if not todo:
                if not dry_run:
                    await db.orders.update_one({"id": o["id"]}, {"$set": {"review_email_at": "skipped: already reviewed"}})
                skip("review", "already reviewed")
                continue
            if dry_run:
                ex = await db.mk_contacts.find_one({"email_norm": core.normalise_email(o.get("email", ""))}, {"_id": 0})
                if ex is None or _mailable(ex, need_consent=False):
                    out["review"]["sent"] += 1
                else:
                    skip("review", "unsubscribed or bounced")
                continue
            c = await mk.upsert_contact(o.get("email", ""), name=o.get("full_name", ""), source="order")
            c = await db.mk_contacts.find_one({"id": (c or {}).get("id")}, {"_id": 0}) if c else None
            if not _mailable(c, need_consent=False):
                await db.orders.update_one({"id": o["id"]}, {"$set": {"review_email_at": "skipped: unsubscribed or bounced"}})
                skip("review", "unsubscribed or bounced")
                continue
            blocks = [{"type": "heading", "text": "How are you finding it?"},
                      {"type": "text", "text": "Hi {{first_name}}, your order arrived a little while ago. A short review helps other "
                                               "readers choose — and tells our authors what worked. It takes a minute."}]
            for bid in todo:
                b = await db.books.find_one({"id": bid}, {"_id": 0}) or {"id": bid}
                blk = _book_block({"book_id": bid}, b)
                blk["url"] = f"{SITE}/books/{bid}#reviews"
                blocks.append(blk)
            blocks.append({"type": "text", "text": "Sign in with this email address to post your review."})
            claim = await db.orders.update_one({"id": o["id"], "review_email_at": {"$exists": False}},
                                               {"$set": {"review_email_at": _iso()}})
            if claim.modified_count != 1:
                continue
            if await _send_auto("review", c, o, AUTO_CAMPAIGNS["review"]["subject"], blocks):
                out["review"]["sent"] += 1
    return out


async def nudge_pass(now: datetime, out: dict, skip, *, dry_run: bool = False) -> None:
    """Payment reminders #1 (~1 h) and #2 (~24 h) for unpaid orders — rules
    and the true-urgency facts in payment_nudge_core, email in emailer.

    CONSENT: these are about the person's OWN order — no recommendations, no
    offers — and go as order emails (Email Manager, where they can also be
    switched off), so they don't wait for the marketing tick the
    abandoned-checkout email needs. That reading of the DPDP Act should be
    confirmed by counsel before the automation is switched on; it ships OFF.
    Somebody who unsubscribed, complained or bounced is still never emailed.
    Hourly job, so #1 lands 1–2 h after the order."""
    import payment_nudge_core as pn
    if not dry_run:
        # Only when sending: payments pulls in the Razorpay client, which the
        # preview ("how many would go out?") has no need for.
        import emailer
        from payments import PAYMENT_LINK_TTL_DAYS, make_payment_token
    since = (now - pn.WINDOW).isoformat()
    orders = await db.orders.find({"created_at": {"$gte": since}, "payment_status": {"$nin": ["paid", "refunded"]},
                                   "payment_nudge2_at": {"$exists": False}}, {"_id": 0}).to_list(500)
    if not orders:
        return
    ids = {i.get("book_id") for o in orders for i in (o.get("items") or []) if i.get("book_id")}
    books = {b["id"]: b async for b in db.books.find({"id": {"$in": list(ids)}}, {"_id": 0, "id": 1, "title": 1, "author": 1, "stock": 1,
                                                                                    "coming_soon": 1, "pod": 1, "cover_image": 1})}
    sold30 = {}
    async for a in db.orders.aggregate([
            {"$match": {"payment_status": "paid", "created_at": {"$gte": (now - timedelta(days=30)).isoformat()}}},
            {"$unwind": "$items"}, {"$match": {"items.book_id": {"$in": list(ids)}}},
            {"$group": {"_id": "$items.book_id", "n": {"$sum": "$items.quantity"}}}]):
        sold30[a["_id"]] = a.get("n") or 0
    st = await db.settings.find_one({"key": "pdp_delivery"}, {"_id": 0, "value": 1}) or {}
    delivery = st.get("value") or "4–7 business days"
    for o in orders:
        step = pn.nudge_step(o, now)
        if not step:
            continue
        flag = f"payment_nudge{step}_at"
        email = (o.get("email") or "").strip().lower()
        # Paid since with a second order? Then this one needs no chasing.
        if await db.orders.find_one({"email": {"$regex": f"^{re.escape(email)}$", "$options": "i"}, "payment_status": "paid",
                                     "created_at": {"$gt": o.get("created_at") or ""}}, {"_id": 1}):
            if not dry_run:
                await db.orders.update_one({"id": o["id"]}, {"$set": {"payment_nudge1_at": "skipped: paid later",
                                                                      "payment_nudge2_at": "skipped: paid later"}})
            skip("nudge", "paid with a later order")
            continue
        c = await db.mk_contacts.find_one({"email_norm": core.normalise_email(email)}, {"_id": 0})
        if c and not _mailable(c, need_consent=False):
            if not dry_run:
                await db.orders.update_one({"id": o["id"]}, {"$set": {flag: "skipped: unsubscribed or bounced"}})
            skip("nudge", "unsubscribed or bounced")
            continue
        facts = pn.nudge_facts(o, books, sold30, delivery, now, 0 if dry_run else PAYMENT_LINK_TTL_DAYS)
        if not facts["any_available"]:
            if not dry_run:
                await db.orders.update_one({"id": o["id"]}, {"$set": {flag: "skipped: sold out"}})
            skip("nudge", "every book sold out")
            continue
        if dry_run:
            out["nudge"]["sent"] += 1
            continue
        # Claimed first, so a second worker can never send it twice.
        claim = await db.orders.update_one({"id": o["id"], flag: {"$exists": False}}, {"$set": {flag: _iso()}})
        if claim.modified_count != 1:
            continue
        url = f"{SITE}/pay/{o['id']}?t={make_payment_token(o['id'])}"
        subject = pn.nudge_subject(step, facts, (o.get("full_name") or "").split(" ")[0], o.get("order_number") or "")
        if await emailer.send_payment_nudge(o, url, facts, step, subject):
            out["nudge"]["sent"] += 1
        else:
            await db.orders.update_one({"id": o["id"]}, {"$set": {flag: "skipped: send failed"}})
            skip("nudge", "send failed")


@_jobs.handler("mk_auto")
async def _job_auto(p: dict) -> None:
    r = await run_automations()
    if r["abandoned"]["sent"] or r["review"]["sent"] or r["nudge"]["sent"]:
        log.info("growth automations: %s", r)


@admin_router.post("/automations/preview")
async def adm_automations_preview():
    """How many emails would go out right now (nothing is sent or marked)."""
    return await run_automations(dry_run=True, force=True)
