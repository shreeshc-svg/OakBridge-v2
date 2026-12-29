"""Admin → Reports: the daily sales report and the three monthly ones (Dec 2026).
Rules: reports_core.py. The monthly drafts' text: site_changes.py.

    Website Sales      every working day, 9:30 am, by itself once switched on
    Updates & Upgrade  ┐
    New Initiatives    ├ a draft on the 1st for last month; SENT ONLY BY A PERSON
    Digital Investment ┘

Super admins only, and not a grantable section (like System health): the
Investment report is for the directors.

Nothing is sent to anyone until recipients are saved, and the daily report
starts switched off. A working day is the HRM's: Sundays, 2nd Saturdays and
company holidays are skipped, and the next report covers the days in between.
No customer's name, email or phone is in any report.
"""
from __future__ import annotations

import html as _html
import logging
import os
import re
import time as _time
from datetime import date, datetime, timedelta, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

import jobs as _jobs
import reports_core as core
from audit import audit_log
from extensions import db, require_admin, require_superadmin
from site_changes import CHANGES

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/admin/reports", tags=["reports"], dependencies=[Depends(require_admin), Depends(require_superadmin)])
EMAIL_RE = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[A-Za-z]{2,}$")
ORDER_FIELDS = {"_id": 0, "order_number": 1, "payment_status": 1, "status": 1, "paid_at": 1, "created_at": 1, "total": 1, "items": 1, "state": 1, "attribution": 1}
# Rohan Kapoor (HRM id): hears about drafts until somebody else is saved.
OWNER = "58dc542c-294e-457c-811b-cc232bc319da"
MAX_TRIES = 5


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _ist() -> datetime:
    return _now().astimezone(core.IST)


def _esc(s) -> str:
    return _html.escape(str(s if s is not None else ""))


def _site() -> str:
    return (os.environ.get("SITE_URL") or "https://www.oakbridge.in").rstrip("/")


def _utc(d: date) -> str:
    """The moment that day starts in India, as the UTC text the database holds."""
    return datetime(d.year, d.month, d.day, tzinfo=core.IST).astimezone(timezone.utc).isoformat()


# ----------------------------------------------------------------- people ---
async def _config() -> dict:
    return await db.report_config.find_one({"key": "config"}, {"_id": 0}) or {}


async def _active() -> dict:
    import hrm
    return {i: p for i, p in (await hrm._people()).items() if p.get("status") == "active"}


async def _to(kind: str, cfg: dict) -> list:
    """Work emails of the chosen people still employed here, plus typed addresses."""
    r, people = (cfg.get("recipients") or {}).get(kind) or {}, await _active()
    out = [people[i]["work_email"] for i in r.get("people") or [] if people.get(i, {}).get("work_email")] + list(r.get("emails") or [])
    return list({e.lower(): e for e in out}.values())


async def _owner(cfg: dict) -> str:
    return ((await _active()).get(cfg.get("owner") or OWNER) or {}).get("work_email") or ""


async def _working(d: date) -> bool:
    import hr_core
    import hrm_leave
    off, _, weekly = await hrm_leave._calendar(hr_core.fiscal_year(d))
    return hr_core.is_working_day(d, off, weekly)


# ---------------------------------------------------------------- figures ---
async def _orders(since: date) -> list:
    s = _utc(since)
    return await db.orders.find({"$or": [{"paid_at": {"$gte": s}}, {"created_at": {"$gte": s}}]}, ORDER_FIELDS).to_list(50000)


async def _month_figures(m: date) -> dict:
    a, b = core.month_start(m), core.month_end(m)
    lo, hi = _utc(a), _utc(b + timedelta(days=1))
    orders = await _orders(a)
    t = core.tally(orders, a, b)
    traced: dict = {}
    for o in orders:
        src = str((o.get("attribution") or {}).get("utm_source") or "").strip().lower()[:40]
        d = core.paid_day(o)
        if src and d and a <= d <= b and str(o.get("payment_status")).lower() == "paid" and o.get("status") != "cancelled":
            x = traced.setdefault(src, {"orders": 0, "amount": 0.0})
            x["orders"] += 1
            x["amount"] = round(x["amount"] + float(o.get("total") or 0), 2)
    seats = seat_amount = 0
    async for w in db.workshop_bookings.find({"status": "paid", "paid_at": {"$gte": lo, "$lt": hi}}, {"_id": 0, "seats": 1, "total": 1}):
        seats, seat_amount = seats + int(w.get("seats") or 0), seat_amount + float(w.get("total") or 0)
    return {"orders": t["orders"], "amount": t["amount"], "seats": seats, "seat_amount": round(seat_amount, 2), # A list, not a dict: a source can be "google.com", and a dot in a field name is trouble in MongoDB.
            "traced": sorted(({"source": s, **x} for s, x in traced.items()), key=lambda x: -x["amount"]),
            "customers": await db.users.count_documents({"role": "customer", "created_at": {"$gte": lo, "$lt": hi}})}


async def _investment(m: date) -> dict:
    return {"now": await _month_figures(m), "before": await _month_figures(core.prev_month(m))}


# ------------------------------------------------------------------ emails ---
TD = "padding:9px 8px;border-top:1px solid #E5E7EB;"
TH = "padding:0 8px 6px;color:#6B7280;font-size:11px;text-transform:uppercase;letter-spacing:1px;"


def _table(heads: list, rows: list) -> str:
    def cell(x, i, st):
        return f'<td style="{st}{"text-align:right;white-space:nowrap;" if i and heads[i].startswith(">") else ""}">{x}</td>'
    return ('<table cellpadding="0" cellspacing="0" border="0" width="100%" style="font-size:13px;margin:0 0 18px;"><tr>'
            + "".join(cell(_esc(h.lstrip(">")), i, TH) for i, h in enumerate(heads)) + "</tr>"
            + "".join("<tr>" + "".join(cell(x, i, TD) for i, x in enumerate(r)) + "</tr>" for r in rows) + "</table>")


def _h(t: str) -> str:
    return f'<p style="margin:0 0 8px;font-weight:bold;font-size:15px;">{_esc(t)}</p>'


def _p(t: str) -> str:
    return f'<p style="margin:0 0 16px;">{t}</p>'


def _page(kind: str, sub: str, body: str) -> str:
    return f"""\
<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"></head>
<body style="margin:0;padding:16px;background:#FFFFFF;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:#002B5C;">
<table cellpadding="0" cellspacing="0" border="0" width="100%" style="max-width:640px;border:1px solid #E5E7EB;">
  <tr><td style="background:#002B5C;color:#FFFFFF;padding:18px 24px;">
    <div style="font-family:Georgia,serif;font-size:21px;">{_esc(core.KINDS[kind])}</div>
    <div style="font-size:14px;margin-top:4px;color:#F5B841;">{_esc(sub)}</div>
  </td></tr>
  <tr><td style="padding:20px 24px;font-size:14px;line-height:1.55;">{body}</td></tr>
</table></body></html>
"""


def sales_email(f: dict) -> tuple:
    a, b = date.fromisoformat(f["from"]), date.fromisoformat(f["to"])
    p, m, ls, lf, span = f["period"], f["month"], f["last_same"], f["last_full"], core.span_name(a, b)
    head = f"{p['orders']} order{'' if p['orders'] == 1 else 's'}, {core.rupees(p['amount'])}" if p["orders"] else "No paid orders"
    body = f'<p style="margin:0 0 4px;font-size:26px;font-family:Georgia,serif;">{head}</p>' + _p(
        (f"{p['copies']} cop{'y' if p['copies'] == 1 else 'ies'} sold. Average order {core.rupees(p['average'])}. " if p["orders"] else "")
        + (f"{f['unpaid']} checkout{' was' if f['unpaid'] == 1 else 's were'} started but not paid." if f["unpaid"] else ""))
    if p["cancelled"]:
        body += _p(f"<b>{p['cancelled']} paid order{'' if p['cancelled'] == 1 else 's'} later cancelled</b> ({core.rupees(p['cancelled_amount'])}), not counted above.")
    if p["list"]:
        body += _h("Orders") + _table(["Order", "State", ">Copies", ">Amount"], [[_esc(o["number"]), _esc(o["state"]), o["copies"], core.rupees(o["amount"])] for o in p["list"][:40]])
        if len(p["list"]) > 40:
            body += _p(f"And {len(p['list']) - 40} more in Admin → Orders.")
        body += _h("Books sold") + _table(["Book", ">Copies"], [[_esc(t), n] for t, n in p["books"]])
    vs = core.change(m["amount"], ls["amount"])
    to = date.fromisoformat(f["last_same_to"])
    body += _h(f"{f['month_name']} so far") + _table(["", ">Orders", ">Sales"], [
        [_esc(f"{f['month_name']}, up to {b.day} {b.strftime('%b')}"), m["orders"], core.rupees(m["amount"])],
        [_esc(f"{f['last_name']}, up to {to.day} {to.strftime('%b')}"), ls["orders"], core.rupees(ls["amount"])],
        [_esc(f"{f['last_name']}, whole month"), lf["orders"], core.rupees(lf["amount"])]])
    if vs:
        body += _p(f"Sales are <b>{vs}</b>{' as' if vs == 'the same' else ' against'} the same days last month.")
    body += '<p style="margin:0;color:#6B7280;font-size:12px;">oakbridge.in shop orders only, counted on the day they were paid, delivery charges included. Workshop bookings, Amazon and Flipkart are not included. The website doesn\'t record refunds.</p>'
    return f"Website sales, {span}: {head[0].lower() + head[1:] if not p['orders'] else head}", _page("sales", span, body)


def monthly_email(r: dict) -> tuple:
    kind, m = r["kind"], date.fromisoformat(r["month"] + "-01")
    body = _p(_esc(r["note"]).replace("\n", "<br>")) if r.get("note") else ""
    if kind == "investment":
        body += _costs_html(r, m)
    else:
        n = len(r["items"])
        body += _p(f"{n} new initiative{'' if n == 1 else 's'} this month." if kind == "initiatives" else f"{n} improvement{'' if n == 1 else 's'} this month.")
        areas: dict = {}
        for x in r["items"]:
            areas.setdefault(x["area"] or "Other", []).append(x)
        for area, xs in areas.items():
            body += _h(area) + '<table cellpadding="0" cellspacing="0" border="0" width="100%" style="margin:0 0 18px;font-size:14px;">' + "".join(
                f'<tr><td style="{TD}"><b>{_esc(x["title"])}</b>' + (f' <span style="font-size:11px;background:#FEF3C7;color:#92400E;padding:1px 6px;">{_esc(x["status"])}</span>' if x["status"] != "Live" else "")
                + (f'<br><span style="color:#374151;">{_esc(x["text"]).replace(chr(10), "<br>")}</span>' if x["text"] else "") + "</td></tr>" for x in xs) + "</table>"
        body += _p("Questions or problems with any of these? Reply to this email.")
    return f"{'Corrected: ' if r.get('corrected') else ''}{core.KINDS[kind]}, {core.month_name(m)}", _page(kind, core.month_name(m), body)


def _costs_html(r: dict, m: date) -> str:
    f, costs = r["figures"], sorted(r["costs"], key=lambda c: -(c.get("amount") or 0))
    now, was = f["now"], f["before"]
    spend, prev = sum(c.get("amount") or 0 for c in costs), r.get("last_spend")
    earned = now["amount"] + now["seat_amount"]
    pm = core.month_name(core.prev_month(m))
    out = f'<p style="margin:0 0 4px;font-size:26px;font-family:Georgia,serif;">{core.rupees(spend)} spent</p>' + _p(
        f"{core.rupees(earned)} received through the website in the same month." + (f" Spending is {core.change(spend, prev)} on {pm}." if prev and core.change(spend, prev) not in ("", "the same") else ""))
    out += _h("What we spent") + _table(["", ">Amount"], [[_esc(c["name"]), core.rupees(c["amount"]) if c.get("amount") is not None else "not entered"] for c in costs] + [["<b>Total</b>", f"<b>{core.rupees(spend)}</b>"]])

    def row(label, a, b, money=False):
        return [_esc(label), core.rupees(a) if money else a, core.rupees(b) if money else b]
    out += _h("What came in") + _table(["", ">" + core.month_name(m), ">" + pm], [
        row("Website orders", now["orders"], was["orders"]), row("Website sales", now["amount"], was["amount"], True),
        row("Workshop seats", now["seats"], was["seats"]), row("Workshop bookings", now["seat_amount"], was["seat_amount"], True),
        row("New customer accounts", now["customers"], was["customers"])])
    if now["traced"]:
        out += _h("Orders we can trace to a link") + _table(["Source", ">Orders", ">Sales"], [[_esc(x["source"]), x["orders"], core.rupees(x["amount"])] for x in now["traced"]])
    return out + '<p style="margin:0;color:#6B7280;font-size:12px;">Costs are the bills entered for the month. Sales in the same month are not proof that the spending caused them. An order is traced only when the customer came through a tagged link.</p>'


# ------------------------------------------------------------------- daily ---
async def _daily_figures(today: date) -> dict:
    last = await db.reports.find_one({"kind": "sales", "status": "sent"}, {"_id": 0, "to_day": 1}, sort=[("to_day", -1)])
    a, b = core.daily_window(today, date.fromisoformat(last["to_day"]) if last else None)
    return core.sales_figures(await _orders(min(a, core.prev_month(b))), a, b)


async def _daily_due(cfg: dict) -> bool:
    n = _ist()
    if not cfg.get("daily_on") or n.time() < core.SEND_AT or n.date().isoformat() < (cfg.get("daily_from") or ""):
        return False
    r = await db.reports.find_one({"id": f"sales-{n.date().isoformat()}"}, {"_id": 0, "status": 1, "tries": 1, "next_at": 1})
    if r and (r["status"] == "sent" or r.get("tries", 0) >= MAX_TRIES or (r.get("next_at") or "") > _now().isoformat()):
        return False
    return await _working(n.date())


async def _send_daily(cfg: dict) -> None:
    from emailer import send_email
    today = _ist().date()
    rid = f"sales-{today.isoformat()}"
    old = await db.reports.find_one({"id": rid}, {"_id": 0}) or {}
    tries = int(old.get("tries") or 0) + 1
    f = await _daily_figures(today)
    # Written before the email goes: a crash between the two must not send it twice in a minute.
    doc = {"id": rid, "kind": "sales", "status": "sending", "from_day": f["from"], "to_day": f["to"], "figures": f, "tries": tries,
           "next_at": (_now() + timedelta(minutes=15)).isoformat(), "created_at": old.get("created_at") or _now().isoformat()}
    await db.reports.update_one({"id": rid}, {"$set": doc}, upsert=True)
    to = await _to("sales", cfg)
    subject, html = sales_email(f)
    ok = bool(to) and bool(await send_email(to=to, subject=subject, html=html))
    await db.reports.update_one({"id": rid}, {"$set": {"status": "sent" if ok else "failed", "to": to, "sent_at": _now().isoformat() if ok else None,
                                                       "error": "" if ok else "The email could not be sent." if to else "Nobody is chosen to receive it."}})
    if not ok and tries >= MAX_TRIES and await _owner(cfg):
        await send_email(to=await _owner(cfg), subject="⚠ Today's website sales report was not sent",
                         html=f"<p>It was tried {MAX_TRIES} times. The next working day's report will cover today's too. <a href='{_site()}/admin/reports'>Open Admin → Reports</a></p>")


# ----------------------------------------------------------------- monthly ---
async def _make(kind: str, month: date, by: str = "") -> dict:
    rid = f"{kind}-{month.isoformat()[:7]}"
    if await db.reports.find_one({"id": rid}, {"_id": 0, "id": 1}):
        return await _get(rid)
    r = {"id": rid, "kind": kind, "month": month.isoformat()[:7], "status": "draft", "note": "", "created_at": _now().isoformat(), "created_by": by, "updated_at": _now().isoformat()}
    if kind == "investment":
        last = await db.reports.find_one({"id": f"investment-{core.prev_month(month).isoformat()[:7]}"}, {"_id": 0, "costs": 1}) or {}
        r.update(costs=core.start_costs(last.get("costs")), figures=await _investment(month),
                 last_spend=sum(c.get("amount") or 0 for c in last.get("costs") or []) or None)
    else:
        r["items"] = core.draft_items(kind, month, CHANGES, [])
        r["offered"] = [x["id"] for x in r["items"]]
    await db.reports.update_one({"id": rid}, {"$setOnInsert": r}, upsert=True)
    return await _get(rid)


async def _have(month: date) -> dict:
    return {r["kind"]: r async for r in db.reports.find({"month": month.isoformat()[:7]}, {"_id": 0, "kind": 1, "status": 1, "reminded": 1})}


async def _monthly(cfg: dict) -> None:
    from emailer import send_email
    today, month = _ist().date(), core.prev_month(_ist().date())
    missing, late = core.monthly_todo(today, await _have(month))
    for k in missing:
        await _make(k, month, "auto")
    for k in late:
        await db.reports.update_one({"id": f"{k}-{month.isoformat()[:7]}"}, {"$set": {"reminded": True}})
    to = await _owner(cfg)
    if to and (missing or late):
        names = "".join(f"<li>{_esc(core.KINDS[k])}</li>" for k in missing or late)
        await send_email(to=to, subject=f"{'Reports to check' if missing else 'Reminder: reports not sent yet'}, {core.month_name(month)}",
                         html=f"<div style='font-family:sans-serif;color:#002B5C;'><p>{'These drafts are ready. Nothing goes out until you press Send.' if missing else 'These reports are still drafts:'}</p>"
                              f"<ul>{names}</ul><p><a href='{_site()}/admin/reports'>Open Admin → Reports</a></p></div>")


_checked = 0.0


async def due() -> bool:
    """Asked every minute (marketing.periodic). Looks properly only every 5
    minutes, and makes no background task unless there is something to do."""
    global _checked
    if _time.monotonic() - _checked < 290:
        return False
    _checked = _time.monotonic()
    try:
        if await _daily_due(await _config()):
            return True
        today = _ist().date()
        return any(core.monthly_todo(today, await _have(core.prev_month(today))))
    except Exception:  # noqa: BLE001 — other scheduled work is started after this check
        log.exception("reports: due check failed")
        return False


@_jobs.handler("reports")
async def _job(_p: dict) -> None:
    cfg = await _config()
    try:
        await _monthly(cfg)
    except Exception:  # noqa: BLE001 — a monthly draft must never hold up the daily report
        log.exception("reports: monthly drafts failed")
    if await _daily_due(cfg):
        await _send_daily(cfg)


# ------------------------------------------------------------------- admin ---
async def _get(rid: str) -> dict:
    r = await db.reports.find_one({"id": rid}, {"_id": 0})
    if not r:
        raise HTTPException(status_code=404, detail="Report not found.")
    return r


@router.get("")
async def overview():
    cfg, people = await _config(), await _active()
    this = core.month_start(_ist().date())
    rows = await db.reports.find({}, {"_id": 0, "figures": 0, "items": 0, "costs": 0, "offered": 0}).sort("created_at", -1).to_list(400)
    saved = cfg.get("recipients") or {}

    def named(*firsts):   # a suggestion to tick, never used for sending until it is saved
        return [i for n in firsts for i in [[i for i, p in people.items() if str(p.get("name") or "").lower().split(" ")[0] == n]] if len(i) == 1 for i in i]
    guess = {"sales": named("riya"), "initiatives": named("renu", "riya"), "upgrades": named("renu", "riya"), "investment": []}
    return {"kinds": core.KINDS, "rows": rows, "daily_on": bool(cfg.get("daily_on")), "saved": bool(saved), "owner": cfg.get("owner") or OWNER,
            "recipients": {k: saved.get(k) or {"people": [] if saved else guess[k], "emails": []} for k in core.KINDS}, "to": {k: await _to(k, cfg) for k in core.KINDS},
            "people": sorted(({"id": i, "name": p.get("name") or "", "email": p.get("work_email") or ""} for i, p in people.items()), key=lambda p: p["name"].lower()),
            "months": [core.prev_month(this).isoformat()[:7], this.isoformat()[:7]]}


class Who(BaseModel):
    people: List[str] = []
    emails: List[str] = []


class ConfigIn(BaseModel):
    recipients: dict = {}
    owner: str = ""
    daily_on: bool = False


@router.put("/config")
async def put_config(body: ConfigIn, user: dict = Depends(require_superadmin)):
    people, rec, cur = await _active(), {}, await _config()
    for k in core.KINDS:
        w = body.recipients.get(k) or {}
        ids = list(dict.fromkeys(str(i) for i in w.get("people") or []))
        if any(i not in people for i in ids):
            raise HTTPException(status_code=400, detail="Pick active employees only. Reload the page and try again.")
        mails = list({e.lower(): e for e in (str(x).strip() for x in w.get("emails") or []) if e}.values())
        bad = next((e for e in mails if not EMAIL_RE.match(e) or len(e) > 254), None)
        if bad:
            raise HTTPException(status_code=400, detail=f"Not an email address: {bad[:60]}")
        if len(ids) + len(mails) > 25:
            raise HTTPException(status_code=400, detail="At most 25 people per report.")
        rec[k] = {"people": ids, "emails": mails}
    if body.daily_on and not await _to("sales", {"recipients": rec}):
        raise HTTPException(status_code=400, detail="Choose who gets the Website Sales Report before switching it on.")
    if body.owner and body.owner not in people:
        raise HTTPException(status_code=400, detail="Choose an active employee to check the drafts.")
    upd = {"key": "config", "recipients": rec, "owner": body.owner or OWNER, "daily_on": body.daily_on, "by": user.get("email", ""), "at": _now().isoformat()}
    if body.daily_on and not cur.get("daily_on"):   # switched on in the afternoon: the first one goes the next working morning, not this minute
        n = _ist()
        upd["daily_from"] = (n.date() + timedelta(days=1 if n.time() >= core.SEND_AT else 0)).isoformat()
    await db.report_config.update_one({"key": "config"}, {"$set": upd}, upsert=True)
    await audit_log(db, "REPORTS_CONFIG", email=user.get("email", ""), role=user.get("role", ""), meta={"daily_on": body.daily_on, "to": {k: len(v["people"]) + len(v["emails"]) for k, v in rec.items()}})
    return {"ok": True, "daily_from": upd.get("daily_from")}


@router.get("/daily/preview")
async def daily_preview():
    subject, html = sales_email(await _daily_figures(_ist().date()))
    return {"subject": subject, "html": html, "to": await _to("sales", await _config())}


class TestIn(BaseModel):
    id: str = "sales"


@router.post("/test")
async def send_test(body: TestIn, user: dict = Depends(require_superadmin)):
    """To the person pressing the button, nobody else."""
    from emailer import send_email
    subject, html = sales_email(await _daily_figures(_ist().date())) if body.id == "sales" else await _render(await _get(body.id))
    if not await send_email(to=user["email"], subject=f"[TEST] {subject}", html=html):
        raise HTTPException(status_code=502, detail="The email could not be sent. Try again.")
    return {"to": user["email"]}


async def _render(r: dict) -> tuple:
    return sales_email(r["figures"]) if r["kind"] == "sales" else monthly_email(r)


class MakeIn(BaseModel):
    kind: str
    month: str


@router.post("/make")
async def make(body: MakeIn, user: dict = Depends(require_superadmin)):
    try:
        m = date.fromisoformat(body.month + "-01")
    except ValueError:
        raise HTTPException(status_code=400, detail="Choose a month.")
    if body.kind not in core.MONTHLY or m > _ist().date():
        raise HTTPException(status_code=400, detail="Choose a monthly report and a month that has started.")
    return await _make(body.kind, m, user.get("email", ""))


@router.get("/{rid}")
async def get_one(rid: str):
    r = await _get(rid)
    subject, html = await _render(r)
    new = len(core.draft_items(r["kind"], date.fromisoformat(r["month"] + "-01"), CHANGES, r.get("offered"))) if r["kind"] in core.CHANGE_KIND and r["status"] == "draft" else 0
    return {"report": r, "subject": subject, "html": html, "to": r.get("to") if r["status"] == "sent" else await _to(r["kind"], await _config()), "new_items": new,
            "not_ready": core.why_not_ready(r) if r["kind"] != "sales" and r["status"] == "draft" else None, "statuses": core.STATUSES}


async def _draft(rid: str) -> dict:
    r = await _get(rid)
    if r["kind"] == "sales" or r["status"] != "draft":
        raise HTTPException(status_code=409, detail="This report has been sent. Press “Correct and send again” to change it.")
    return r


class EditIn(BaseModel):
    note: str = ""
    items: list = []
    costs: list = []
    base: str = ""   # updated_at when it was opened


@router.put("/{rid}")
async def edit(rid: str, body: EditIn, user: dict = Depends(require_superadmin)):
    r = await _draft(rid)
    if body.base != r["updated_at"]:
        raise HTTPException(status_code=409, detail="Someone else changed this draft after you opened it. Reload, then make your change again.")
    out, why = core.clean_costs(body.costs) if r["kind"] == "investment" else core.clean_items(body.items)
    if why:
        raise HTTPException(status_code=400, detail=why)
    await db.reports.update_one({"id": rid}, {"$set": {"note": body.note.strip()[:3000], "costs" if r["kind"] == "investment" else "items": out, "updated_at": _now().isoformat(), "updated_by": user.get("email", "")}})
    return await get_one(rid)


@router.post("/{rid}/refresh")
async def refresh(rid: str, user: dict = Depends(require_superadmin)):
    """Bring in what happened since the draft was made; nothing already edited changes."""
    r = await _draft(rid)
    m = date.fromisoformat(r["month"] + "-01")
    if r["kind"] == "investment":
        upd = {"figures": await _investment(m)}
    else:
        new = core.draft_items(r["kind"], m, CHANGES, r.get("offered"))
        upd = {"items": r["items"] + new, "offered": (r.get("offered") or []) + [x["id"] for x in new]}
    await db.reports.update_one({"id": rid}, {"$set": {**upd, "updated_at": _now().isoformat()}})
    return await get_one(rid)


@router.post("/{rid}/send")
async def send(rid: str, user: dict = Depends(require_superadmin)):
    from emailer import send_email
    r = await _draft(rid)
    if r["month"] >= _ist().date().isoformat()[:7]:
        raise HTTPException(status_code=400, detail=f"{core.month_name(date.fromisoformat(r['month'] + '-01'))} isn't over yet. Send it from the 1st.")
    why = core.why_not_ready(r)
    if why:
        raise HTTPException(status_code=400, detail=why)
    to = await _to(r["kind"], await _config())
    if not to:
        raise HTTPException(status_code=400, detail="Choose who gets this report first (Recipients tab).")
    if r["kind"] == "investment":
        r["figures"] = await _investment(date.fromisoformat(r["month"] + "-01"))
    # Claimed first, so a double click sends one email.
    got = await db.reports.update_one({"id": rid, "status": "draft"}, {"$set": {"status": "sending", **({"figures": r["figures"]} if r.get("figures") else {})}})
    if not got.modified_count:
        raise HTTPException(status_code=409, detail="This report is already being sent.")
    ok = False
    try:
        subject, html = monthly_email(r)
        ok = bool(await send_email(to=to, subject=subject, html=html, reply_to=user.get("email") or None))
    finally:
        await db.reports.update_one({"id": rid}, {"$set": {"status": "sent", "sent_at": _now().isoformat(), "sent_by": user.get("email", ""), "to": to} if ok else {"status": "draft"}})
    if not ok:
        raise HTTPException(status_code=502, detail="The email could not be sent. The draft is safe; try again.")
    await audit_log(db, "REPORT_SENT", email=user.get("email", ""), role=user.get("role", ""), meta={"report": rid, "to": len(to)})
    return await get_one(rid)


@router.post("/{rid}/reopen")
async def reopen(rid: str, user: dict = Depends(require_superadmin)):
    r = await _get(rid)
    if r["kind"] == "sales" or r["status"] not in ("sent", "sending"):
        raise HTTPException(status_code=400, detail="Only a monthly report that was sent can be corrected.")
    await db.reports.update_one({"id": rid}, {"$set": {"status": "draft", "corrected": r["status"] == "sent" or bool(r.get("corrected")), "reminded": True, "updated_at": _now().isoformat()}})
    await audit_log(db, "REPORT_REOPENED", email=user.get("email", ""), role=user.get("role", ""), meta={"report": rid})
    return await get_one(rid)
