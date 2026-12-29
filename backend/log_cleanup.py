"""Old technical logs — how much there is, and clearing it (30 Dec 2026).

    GET  /api/admin/system-health/logs         what would go, per log (deletes nothing)
    POST /api/admin/system-health/logs/clean   {confirm: "DELETE", nightly: bool}

The database plan holds 512 MB; at the limit it refuses writes, ORDERS included.
On 29 Dec 2026 it was 72% full, and 310 of 370 MB were three technical logs:

  mk_events  Amazon's raw delivery notices, one per email. Read once on arrival;
             what they say (delivered, bounced, complained) is kept on each
             campaign's own records, which this never touches.
  wa_events  Interakt's raw WhatsApp notices, the same way. Messages, replies and
             costs live elsewhere and stay.
  jobs       finished background tasks, ~20,000 a day.

They also hold customers' addresses and phone numbers nobody needs any more
(DPDP: don't keep personal data longer than its purpose).

NOTHING IS DELETED UNTIL A SUPER ADMIN SAYS SO, having seen the numbers. The
nightly tidy-up runs only if they switched it on in the same step.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

import jobs as _jobs
from audit import audit_log
from extensions import db, require_superadmin

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/admin/system-health/logs", tags=["system-health"], dependencies=[Depends(require_superadmin)])
# collection, date field, is the date an ISO string?, days kept, extra filter, label, what stays
RULES = (
    ("mk_events", "at", True, 14, {}, "Raw email delivery notices", "Campaign results, opens, clicks, bounces and unsubscribes stay."),
    ("wa_events", "at", True, 30, {}, "Raw WhatsApp notices", "WhatsApp messages, replies and costs stay."),
    ("jobs", "finished_at", False, 2, {"status": "done"}, "Finished background tasks", "Waiting and failed tasks stay."),
)
KEY = "log_cleanup"
BATCH = 2000


def _now() -> datetime:
    return datetime.now(timezone.utc)


def rule_filter(rule: tuple, now: datetime) -> dict:
    _, field, iso, days, extra, *_ = rule
    cut = now - timedelta(days=days)
    return {**extra, field: {"$lt": cut.isoformat() if iso else cut}}


async def _state() -> dict:
    return await db.integrations.find_one({"key": KEY}, {"_id": 0}) or {}


async def _avg(name: str) -> float:
    try:
        return float((await db.command("collStats", name)).get("avgObjSize") or 0)
    except Exception:  # noqa: BLE001 — size is only for information
        return 0.0


@router.get("")
async def overview():
    now, rows = _now(), []
    for r in RULES:
        n = await db[r[0]].count_documents(rule_filter(r, now))
        rows.append({"name": r[0], "label": r[5], "stays": r[6], "days": r[3], "total": await db[r[0]].count_documents({}), "old": n,
                     "mb": round(n * await _avg(r[0]) / 1048576, 1)})
    st = await _state()
    return {"rows": rows, "nightly": bool(st.get("nightly")), "last": st.get("last"), "running": bool(st.get("running"))}


async def clean() -> dict:
    now, out = _now(), {}
    await db.integrations.update_one({"key": KEY}, {"$set": {"key": KEY, "running": True}}, upsert=True)
    try:
        for r in RULES:
            flt, gone = rule_filter(r, now), 0
            while True:   # in small steps: one huge delete would hold up orders on the small plan
                ids = [d["_id"] async for d in db[r[0]].find(flt, {"_id": 1}).limit(BATCH)]
                if not ids:
                    break
                gone += (await db[r[0]].delete_many({"_id": {"$in": ids}})).deleted_count
            out[r[0]] = gone
    finally:
        await db.integrations.update_one({"key": KEY}, {"$set": {"running": False, "last": {"at": now.isoformat(), "deleted": out}}})
    log.info("log clean-up: %s", out)
    return out


@_jobs.handler("log_cleanup")
async def _job(p: dict) -> None:
    st = await _state()
    if not (p or {}).get("manual"):
        # marketing.periodic offers this many times a night; once is enough.
        last = (st.get("last") or {}).get("at") or ""
        if not st.get("nightly") or last > (_now() - timedelta(hours=20)).isoformat():
            return
    await clean()


class CleanIn(BaseModel):
    confirm: str = ""
    nightly: bool = False


@router.post("/clean")
async def clean_now(body: CleanIn, user: dict = Depends(require_superadmin)):
    if body.confirm != "DELETE":
        raise HTTPException(status_code=400, detail="Type DELETE to confirm.")
    await db.integrations.update_one({"key": KEY}, {"$set": {"key": KEY, "nightly": bool(body.nightly), "running": True}}, upsert=True)
    await _jobs.enqueue(db, "log_cleanup", {"manual": True}, dedupe="manual")
    await audit_log(db, "LOG_CLEANUP", email=user.get("email", ""), role=user.get("role", ""), meta={"nightly": bool(body.nightly)})
    return {"started": True}
