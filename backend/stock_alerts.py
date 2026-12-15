"""Low / out-of-stock emails to named employees (Dec 2026). Rules and why:
stock_alerts_core.py.

* Job "stock_alerts", queued every 10 minutes by marketing.periodic and run by
  the worker: one sweep, at most one email.
* Recipients are HRM employees (by id), so the email follows their work email
  in the HRM and stops by itself when someone leaves. Kept in this module's
  own collection, NOT in db.settings — every settings document is served by
  the public GET /api/settings.
* Admin → Inventory → "Stock alert emails" (super admins) chooses who.
* If the email fails to send, the changed books keep their old level, so the
  next sweep tries again instead of the alert being lost.
"""
from __future__ import annotations

import html as _html
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

import jobs as _jobs
import stock_alerts_core as core
from audit import audit_log
from extensions import db, require_admin, require_superadmin

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/admin/stock-alerts", tags=["stock-alerts"], dependencies=[Depends(require_admin)])

# Asked for on 11 Dec 2026: Bhupendra Yadav, Shreesh Chandra, Vikesh Dhyani,
# Renu Rawat, Rohan Kapoor (HRM employee ids). Used until a super admin saves
# a list in Admin → Inventory.
DEFAULT_PEOPLE = [
    "9e00e22d-4d1d-4f92-b37f-bc6a9cb88b59",
    "20a3738e-3112-45f2-9c50-d6c9a7553375",
    "013b0940-2425-4c2f-8020-bf0fb2b81ae7",
    "15753ca7-44ae-46d9-b889-e4697139375d",
    "58dc542c-294e-457c-811b-cc232bc319da",
]
FIELDS = {"_id": 0, "id": 1, "title": 1, "isbn": 1, "stock": 1, "wh_stock": 1, "enabled": 1, "product_type": 1,
          "coming_soon": 1, "launch_at": 1, "pod": 1}


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _people_ids() -> list:
    d = await db.stock_alerts.find_one({"key": "config"}, {"_id": 0, "people": 1})
    return list(d["people"]) if d and isinstance(d.get("people"), list) else list(DEFAULT_PEOPLE)


async def _recipients() -> list:
    import hrm
    people = await hrm._people()
    out = []
    for pid in await _people_ids():
        p = people.get(pid)
        if p and p.get("status") == "active" and p.get("work_email"):
            out.append(p["work_email"])
    return out


def _site() -> str:
    return (os.environ.get("SITE_URL") or "https://www.oakbridge.in").rstrip("/")


def render(changes: list, threshold: int) -> str:
    site = _site()
    rows = []
    for c in changes:
        out = c["level"] == core.OUT
        badge = (f'<span style="color:#FFFFFF;background:#CC0033;padding:2px 6px;font-size:11px;">OUT OF STOCK</span>' if out
                 else f'<span style="color:#7A4B00;background:#FDE68A;padding:2px 6px;font-size:11px;">LOW — {c["stock"]} left</span>')
        shelf = "not counted" if c["wh_stock"] is None else str(c["wh_stock"])
        rows.append(
            '<tr>'
            f'<td style="padding:10px 8px;border-top:1px solid #E5E7EB;"><a href="{site}/books/{_html.escape(c["id"])}" '
            f'style="color:#002B5C;text-decoration:none;">{_html.escape(c["title"])}</a>'
            f'<div style="color:#6B7280;font-size:11px;font-family:monospace;">ISBN {_html.escape(c["isbn"] or "—")}</div></td>'
            f'<td style="padding:10px 8px;border-top:1px solid #E5E7EB;white-space:nowrap;">{badge}</td>'
            f'<td style="padding:10px 8px;border-top:1px solid #E5E7EB;text-align:right;">{c["stock"]}</td>'
            f'<td style="padding:10px 8px;border-top:1px solid #E5E7EB;text-align:right;color:#6B7280;">{shelf}</td>'
            '</tr>')
    return f"""\
<!DOCTYPE html><html><head><meta charset="utf-8"></head>
<body style="margin:0;padding:24px;background:#FFFFFF;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:#002B5C;">
<table cellpadding="0" cellspacing="0" border="0" width="100%" style="max-width:640px;border:1px solid #E5E7EB;">
  <tr><td style="background:#002B5C;color:#FFFFFF;padding:18px 24px;">
    <div style="font-family:monospace;font-size:11px;letter-spacing:2px;text-transform:uppercase;color:#F5B841;">Stock alert</div>
    <div style="font-family:Georgia,serif;font-size:20px;margin-top:4px;">{len(changes)} book{'' if len(changes) == 1 else 's'} need{'s' if len(changes) == 1 else ''} restocking</div>
  </td></tr>
  <tr><td style="padding:20px 24px;font-size:14px;line-height:1.5;">
    <table cellpadding="0" cellspacing="0" border="0" width="100%" style="font-size:13px;">
      <tr style="color:#6B7280;font-size:11px;text-transform:uppercase;letter-spacing:1px;">
        <td style="padding:0 8px 6px;">Book</td><td style="padding:0 8px 6px;">Status</td>
        <td style="padding:0 8px 6px;text-align:right;">Website</td><td style="padding:0 8px 6px;text-align:right;">Shelf</td></tr>
      {''.join(rows)}
    </table>
    <p style="margin:18px 0 0;"><a href="{site}/admin/inventory" style="display:inline-block;background:#002B5C;color:#FFFFFF;padding:10px 16px;text-decoration:none;font-size:13px;">Open Admin → Inventory</a></p>
    <p style="margin:16px 0 0;color:#6B7280;font-size:12px;">"Low" means {threshold} or fewer copies available on the website (Admin → Inventory threshold).
    You'll hear about each book once when it runs low and once when it runs out — not again until it has been restocked.</p>
  </td></tr>
</table>
</body></html>
"""


async def run_sweep() -> dict:
    from emailer import send_email
    from features import _low_stock_threshold
    from warehouse_core import inventory_kind
    threshold = await _low_stock_threshold()
    saved = await db.stock_alerts.find_one({"key": "levels"}, {"_id": 0})
    first = saved is None
    prev = (saved or {}).get("levels") or {}
    now = _now()
    books = [(b, inventory_kind(b, now)) async for b in db.books.find({}, FIELDS)]
    changes, levels = core.sweep(books, prev, threshold, first)
    sent = None
    if changes:
        to = await _recipients()
        if not to:
            log.warning("stock alerts: %d change(s) but no active recipients", len(changes))
            sent = False
        else:
            sent = await send_email(to=to, subject=core.subject(changes), html=render(changes, threshold))
        if not sent:
            # Keep the old level for these books so the next sweep tries again.
            for c in changes:
                if c["id"] in prev:
                    levels[c["id"]] = prev[c["id"]]
                else:
                    levels.pop(c["id"], None)
    await db.stock_alerts.update_one({"key": "levels"}, {"$set": {"key": "levels", "levels": levels, "at": now.isoformat(),
                                                                  "threshold": threshold}}, upsert=True)
    if changes and sent:
        await db.stock_alerts.update_one({"key": "last_email"}, {"$set": {
            "key": "last_email", "at": now.isoformat(), "count": len(changes),
            "books": [{"title": c["title"], "level": c["level"], "stock": c["stock"]} for c in changes[:20]]}}, upsert=True)
    return {"first_run": first, "changes": len(changes), "sent": sent}


@_jobs.handler("stock_alerts")
async def _job(_payload: dict):
    # marketing.periodic offers this every minute (its dedupe key only blocks a
    # second copy while one is queued or running): keep to one sweep per ~10 min.
    lv = await db.stock_alerts.find_one({"key": "levels"}, {"_id": 0, "at": 1})
    if lv and lv.get("at") and _now() - datetime.fromisoformat(lv["at"]) < timedelta(minutes=9):
        return {"skipped": "swept recently"}
    return await run_sweep()


# ------------------------------------------------------------- admin screen ---
class PeopleBody(BaseModel):
    people: List[str]


@router.get("")
async def get_config(user: dict = Depends(require_superadmin)):
    import hrm
    people = await hrm._people()
    chosen = await _people_ids()
    active = sorted((p for p in people.values() if p.get("status") == "active"), key=lambda p: (p.get("name") or "").lower())
    last = await db.stock_alerts.find_one({"key": "last_email"}, {"_id": 0, "key": 0})
    lv = await db.stock_alerts.find_one({"key": "levels"}, {"_id": 0, "at": 1})
    return {"people": [{"id": p["id"], "name": p.get("name", ""), "email": p.get("work_email", ""), "selected": p["id"] in chosen}
                       for p in active],
            "missing": [pid for pid in chosen if pid not in people or people[pid].get("status") != "active"],
            "last_email": last, "last_sweep": (lv or {}).get("at")}


@router.put("")
async def set_config(body: PeopleBody, user: dict = Depends(require_superadmin)):
    import hrm
    people = await hrm._people()
    ids = list(dict.fromkeys(i for i in body.people if i in people and people[i].get("status") == "active"))
    if len(ids) != len(set(body.people)):
        raise HTTPException(status_code=400, detail="Pick active employees only.")
    if len(ids) > 25:
        raise HTTPException(status_code=400, detail="At most 25 people.")
    await db.stock_alerts.update_one({"key": "config"}, {"$set": {"key": "config", "people": ids, "by": user.get("email", ""),
                                                                  "at": _now().isoformat()}}, upsert=True)
    await audit_log(db, "STOCK_ALERT_RECIPIENTS_SET", email=user.get("email", ""), role=user.get("role", ""),
                    meta={"people": [people[i].get("name", "") for i in ids]})
    return {"ok": True, "people": ids}
