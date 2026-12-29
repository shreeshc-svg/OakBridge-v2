"""Workshop eBook codes: issued by the eReader, one per attendee per book (Dec 2026).

    paid ──> process(booking)  a few seconds at most, then the confirmation email
               │ code in hand  -> it is in that email, with its redeem link
               └ eReader down  -> "code to follow"; the sweep keeps trying and
                                  emails the code by itself when it arrives

A BOOKING NEVER WAITS ON THE EREADER. The money is taken and the seat is given
whatever happens here; everything unfinished is a date on the booking
(`ebooks_next`) that marketing.periodic picks up, so a restart loses nothing.

Admin (under /api/admin/workshops/{wid}/ebooks): the list of codes that need a
person, first; issue again; resend; who has redeemed; every attempt; a code for
a guest with no booking; a test code.

Stored per attendee: codes.{key} = the code (as before; the emails, the CSV and
the "You're booked" page read it) and code_info.{key} = how it got there.
Rules: workshop_ebooks_core.py. Env: EREADER_API_KEY (web service AND worker).
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

import requests
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

import jobs as _jobs
import workshop_ebooks_core as ec
import workshops_core as core
from audit import audit_log
from extensions import db, require_admin, require_superadmin

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/admin/workshops", tags=["workshops-admin"], dependencies=[Depends(require_admin)])
NO_KEY = "The eReader key isn't set on this server (EREADER_API_KEY)."
LOCK = 120


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _api_key() -> str:
    return (os.environ.get("EREADER_API_KEY") or "").strip()


def _base() -> str:
    u = (os.environ.get("EREADER_API_URL") or "https://ebooks.oakbridge.in/api/access-codes").strip().rstrip("/")
    return u if u.startswith("https://") else "https://ebooks.oakbridge.in/api/access-codes"


# ---------------------------------------------------------------- the API ---
def _http(method: str, path: str, body: Optional[dict], params: Optional[dict], timeout: float) -> tuple:
    r = requests.request(method, _base() + path, json=body, params=params, timeout=timeout, allow_redirects=False,
                         headers={"X-Api-Key": _api_key(), "Accept": "application/json"})
    try:
        j = r.json()
    except ValueError:
        j = {}
    return r.status_code, j if isinstance(j, dict) else {}


async def _call(method: str, path: str, *, body: Optional[dict] = None, params: Optional[dict] = None, timeout: float = 15) -> tuple:
    """(HTTP status or None, data, message). Never raises, never logs the key."""
    if not _api_key():
        return None, {}, NO_KEY
    try:
        http, j = await asyncio.to_thread(_http, method, path, body, params, timeout)
    except requests.RequestException as e:
        return None, {}, "The eReader didn't answer in time." if isinstance(e, requests.Timeout) else "Couldn't reach the eReader."
    data = j.get("data")
    if 300 <= http < 400:
        return 502, {}, "The eReader sent us to another address."
    return http, data if isinstance(data, dict) else {}, str(j.get("message") or f"HTTP {http}")[:300]


async def _note(wid: str, bid: str, i: int, key: str, ref: str, action: str, http, ok: bool, message: str) -> None:
    await db.workshop_code_log.insert_one({"id": uuid.uuid4().hex, "at": _now().isoformat(), "workshop_id": wid, "booking_id": bid, "attendee": i,
                                           "key": key, "ref": ref, "action": action, "http": http, "ok": ok, "message": message[:300]})


# ------------------------------------------------------------- one eBook ---
async def _cancel(b: dict, i: int, key: str, ref: str, code: str, reason: str, timeout: float) -> tuple:
    """(done | redeemed | retry | stop, message). Takes no book out of anyone's library."""
    if code and await db.workshop_bookings.find_one({"id": {"$ne": b["id"]}, "status": "paid", f"attendees.codes.{key}": code}, {"_id": 0, "id": 1}):
        # The eReader gives one person one code per book, so a second booking by
        # the same person holds this very code. Cancelling would take it from both.
        return "done", "Kept: the same person has it on another paid booking."
    http, _, msg = await _call("POST", "/cancel", body={"order_ref": ref, "reason": reason, "revoke_access": False}, timeout=timeout)
    v = ec.verdict(http)
    out = v if v == "retry" else "done" if v == "ok" or (http == 404 and "no code was issued" in msg.lower()) else "redeemed" if http == 409 else "stop"
    await _note(b["workshop_id"], b["id"], i, key, ref, "cancel", http, out in ("done", "redeemed"), msg)
    return out, msg


async def _save(b: dict, i: int, key: str, info: dict, code=..., email: str = "") -> bool:
    upd = {f"attendees.{i}.code_info.{key}": info}
    if code is not ...:
        upd[f"attendees.{i}.codes.{key}"] = code
    # The address is part of the condition: if it was corrected while the eReader
    # was answering, this code is for the wrong person and must not be stored.
    q = {"id": b["id"], **({f"attendees.{i}.email": email} if email else {})}
    return bool((await db.workshop_bookings.update_one(q, {"$set": upd})).modified_count)


def _failed(info: dict, http, msg: str, verdict: str) -> dict:
    tries = int(info.get("tries") or 0) + 1
    nxt = ec.next_try(tries, _now()) if verdict == "retry" else None
    return {**info, "tries": tries, "status": "pending" if nxt else "failed", "next_at": nxt, "error": msg, "http": http, "last_at": _now().isoformat()}


async def _one(b: dict, ws: dict, i: int, key: str, timeout: float) -> Optional[dict]:
    """Get one attendee one code. Returns the info to alert about, or None."""
    a = b["attendees"][i]
    info = dict((a.get("code_info") or {}).get(key) or {})
    old = info.get("cancel")
    if old:   # their email address was corrected: the code made for the old one goes first
        out, msg = await _cancel(b, i, key, old["ref"], old.get("code") or "", "email address corrected", timeout)
        if out == "redeemed":
            info.update(status="issued", ref=old["ref"], rev=old.get("rev", 1), cancel=None, next_at=None, error="", emailed_at=info.get("emailed_at") or _now().isoformat(),
                        note="Already redeemed with the previous email address, so they have the book. No new code was made.")
            await _save(b, i, key, info, old.get("code") or None, a["email"])
            return None
        if out != "done":
            info = _failed(info, None, f"Couldn't cancel the code for the old address: {msg}", out)
            await _save(b, i, key, info, email=a["email"])
            return info
        info["cancel"] = None
    rev = int(info.get("rev") or 1)
    ref = ec.order_ref(b["number"], i, key, rev)
    http, data, msg = await _call("POST", "/issue", body={"email": a["email"], "event_key": ws["ereader_keys"][key], "order_ref": ref, "test": False}, timeout=timeout)
    v, got = ec.verdict(http), None
    if v == "ok":
        got, why = ec.read_issue(data, a["email"])
        if why:
            v, msg = "stop", why
    await _note(b["workshop_id"], b["id"], i, key, ref, "issue", http, bool(got), msg)
    info.update(ref=ref, rev=rev)
    if not got:
        info = _failed(info, http, msg, v)
        await _save(b, i, key, info, email=a["email"])
        return info
    info.update(status="issued", tries=int(info.get("tries") or 0) + 1, next_at=None, error="", http=http, last_at=_now().isoformat(), issued_at=_now().isoformat(),
                url=got["url"], expires_at=got["expires_at"], alerted=False, remote=None)
    await _save(b, i, key, info, got["code"], a["email"])
    return None


# ------------------------------------------------------------ one booking ---
async def process(bid: str, *, force: bool = False, email: bool = True, budget: float = 60, timeout: float = 15) -> bool:
    """Everything outstanding for one booking: old codes to cancel, codes to get,
    codes to email. False = somebody else is doing it right now."""
    now = _now()
    got = await db.workshop_bookings.find_one_and_update(
        {"id": bid, "$or": [{"ebooks_lock": {"$exists": False}}, {"ebooks_lock": {"$lt": now.isoformat()}}]},
        {"$set": {"ebooks_lock": (now + timedelta(seconds=LOCK)).isoformat()}}, projection={"_id": 0, "id": 1})
    if not got:
        return False
    try:
        b = await db.workshop_bookings.find_one({"id": bid}, {"_id": 0})
        ws = await db.workshops.find_one({"id": b["workshop_id"]}, {"_id": 0}) or {}
        end, sem, bad = time.monotonic() + budget, asyncio.Semaphore(5), []

        async def run(i, key, fn):
            async with sem:
                if time.monotonic() < end:
                    info = await fn(i, key)
                    if info and not info.get("alerted") and (info["status"] == "failed" or info["tries"] >= ec.ALERT_AT):
                        bad.append((i, key, info))

        def due(info):
            return force or (info.get("status") != "failed" and (info.get("next_at") or "") <= _now().isoformat())

        work = []
        for i, a in enumerate(b["attendees"]):
            infos = a.get("code_info") or {}
            if b["status"] == "cancelled":
                work += [run(i, k, lambda i_, k_: _drop(b, i_, k_, timeout)) for k, info in infos.items() if info.get("cancel") and due(info)]
            elif b["status"] == "paid":
                work += [run(i, k, lambda i_, k_: _one(b, ws, i_, k_, timeout)) for k in ec.owed(ws, a)
                         if (ws.get("ereader_keys") or {}).get(k) and not (a.get("codes") or {}).get(k) and due(infos.get(k) or {})]
        await asyncio.gather(*work)
        if email and b["status"] == "paid":
            await _email_new(bid, ws)
        if bad:
            await _alert(b, ws, bad)
        await _schedule(bid, ws)
        return True
    finally:
        await db.workshop_bookings.update_one({"id": bid}, {"$unset": {"ebooks_lock": ""}})


async def _drop(b: dict, i: int, key: str, timeout: float) -> Optional[dict]:
    """A cancelled booking: switch its code off, unless the book is already theirs."""
    info = dict(b["attendees"][i]["code_info"][key])
    out, msg = await _cancel(b, i, key, info["cancel"]["ref"], info["cancel"].get("code") or "", "booking cancelled", timeout)
    if out in ("done", "redeemed"):
        info.update(cancel=None, next_at=None, error="", status="cancelled", note="Already redeemed — the book stays in their library." if out == "redeemed" else msg)
        await _save(b, i, key, info)
        return None
    info = _failed(info, None, f"Couldn't cancel the code: {msg}", out)
    await _save(b, i, key, info)
    return info


async def _schedule(bid: str, ws: dict) -> None:
    b = await db.workshop_bookings.find_one({"id": bid}, {"_id": 0})
    nxt = ec.booking_next(ws, b, _now())
    await db.workshop_bookings.update_one({"id": bid}, {"$set": {"ebooks_next": nxt}})


# ------------------------------------------------------------------ email ---
def code_line(info: dict) -> str:
    """Under a code in an email: the link, the date, and the sentence that stops
    the commonest failure (booked with work mail, signed up with a personal one)."""
    if not info.get("url"):
        return ""
    from workshops import _esc
    d = core._d(info.get("expires_at"))
    by = f" by {d.strftime('%d %B %Y').lstrip('0')}" if d else ""
    return f'<br><a href="{_esc(info["url"])}" style="color:#2A2163;font-family:sans-serif;font-size:13px;"><b>Get your eBook</b></a><span style="font-family:sans-serif;font-size:12px;color:#6B7280;">{by}</span>'


SAME_EMAIL = ("Open the link, then sign in or create an account <b>with this same email address ({e})</b> — the code only works for it. "
              "The book then stays in your library.")


def _codes_html(ws: dict, b: dict, a: dict, rows: list) -> str:
    from workshops import _esc, _site
    body = "".join(f'<tr><td style="padding:10px 0;border-top:1px solid #E5E7EB;"><b>{_esc(t)}</b><br><span style="font-family:monospace;font-size:16px;">{_esc(c)}</span>{code_line(info)}</td></tr>'
                   for t, c, info in rows)
    return f"""\
<!DOCTYPE html><html><head><meta charset="utf-8"></head>
<body style="margin:0;padding:24px;background:#FFFFFF;font-family:-apple-system,Segoe UI,Roboto,sans-serif;color:#002B5C;">
<table cellpadding="0" cellspacing="0" border="0" width="100%" style="max-width:600px;border:1px solid #E5E7EB;">
  <tr><td style="background:#2A2163;color:#FFFFFF;padding:20px 24px;">
    <img src="{_site()}/academy-logo.png" width="64" height="64" alt="Oakbridge Academy" style="display:block;background:#FFFFFF;border-radius:4px;padding:3px;margin-bottom:12px;">
    <div style="font-family:Georgia,serif;font-size:22px;">Your eBook code{'s' if len(rows) > 1 else ''}</div>
    <div style="margin-top:6px;font-size:14px;">{_esc(ws.get('title'))}{f" · {_esc(b['number'])}" if b.get('number') else ''}</div>
  </td></tr>
  <tr><td style="padding:22px 24px;font-size:14px;line-height:1.6;">
    <p style="margin:0 0 12px;">Hi {_esc((a.get('name') or 'there').split(' ')[0])}, here {'are your eBook codes' if len(rows) > 1 else 'is your eBook code'} for the Oakbridge eReader.</p>
    <table cellpadding="0" cellspacing="0" style="width:100%;">{body}</table>
    <p style="margin:14px 0 0;">{SAME_EMAIL.format(e=_esc(a['email']))}</p>
    <p style="margin:16px 0 0;color:#6B7280;font-size:12px;">Please don't share the code. Questions? Reply to this email.</p>
  </td></tr>
</table></body></html>
"""


async def _send(ws: dict, b: dict, a: dict, rows: list) -> bool:
    from emailer import send_email
    return bool(await send_email(to=a["email"], subject=f"Your eBook code{'s' if len(rows) > 1 else ''}: {ws.get('title')}", html=_codes_html(ws, b, a, rows)))


async def mark_emailed(bid: str, i: int, a: dict) -> None:
    """The codes in `a` have just been emailed to that attendee."""
    upd = {f"attendees.{i}.code_info.{k}.emailed_at": _now().isoformat() for k, info in (a.get("code_info") or {}).items() if info.get("ref") and (a.get("codes") or {}).get(k)}
    if upd:
        await db.workshop_bookings.update_one({"id": bid, f"attendees.{i}.email": a["email"]}, {"$set": upd})


async def _email_new(bid: str, ws: dict) -> None:
    """Codes that arrived after the confirmation email, one email per attendee."""
    b, names = await db.workshop_bookings.find_one({"id": bid}, {"_id": 0}), ec.titles(ws)
    for i, a in enumerate(b["attendees"]):
        infos, codes = a.get("code_info") or {}, a.get("codes") or {}
        new = [k for k in ec.owed(ws, a) if codes.get(k) and (infos.get(k) or {}).get("ref") and not infos[k].get("emailed_at") and int(infos[k].get("mail_tries") or 0) < ec.MAX_MAILS]
        if not new:
            continue
        ok = False
        try:
            ok = await _send(ws, b, a, [(names.get(k, k), codes[k], infos[k]) for k in new])
        except Exception:  # noqa: BLE001 — the code is safe; the sweep tries the email again
            log.exception("workshop ebooks: email failed for %s", b["number"])
        await db.workshop_bookings.update_one({"id": bid}, {"$set": {
            f"attendees.{i}.code_info.{k}.{'emailed_at' if ok else 'mail_tries'}": _now().isoformat() if ok else int(infos[k].get("mail_tries") or 0) + 1 for k in new}})


async def _alert(b: dict, ws: dict, bad: list) -> None:
    """Tell the team once per code, not once per retry."""
    try:
        from emailer import ADMIN_NOTIFY_EMAIL, send_email
        from workshops import _esc, _site
        for i, key, info in bad:
            await db.workshop_bookings.update_one({"id": b["id"]}, {"$set": {f"attendees.{i}.code_info.{key}.alerted": True}})
        # A wrong key fails every booking for the same reason: one email per reason per 10 minutes.
        why, cut = bad[0][2]["error"], (_now() - timedelta(minutes=10)).isoformat()
        last = await db.integrations.find_one({"key": "workshop_ebooks_alert"}, {"_id": 0}) or {}
        if not ADMIN_NOTIFY_EMAIL or (last.get("why") == why and (last.get("at") or "") > cut):
            return
        await db.integrations.update_one({"key": "workshop_ebooks_alert"}, {"$set": {"key": "workshop_ebooks_alert", "why": why, "at": _now().isoformat()}}, upsert=True)
        names = ec.titles(ws)
        rows = "".join(f"<li>{_esc(b['attendees'][i]['name'])} ({_esc(b['attendees'][i]['email'])}) — {_esc(names.get(k, k))}: {_esc(info['error'])}"
                       f"{' <b>Stopped — needs you.</b>' if info['status'] == 'failed' else ' Still trying.'}</li>" for i, k, info in bad)
        await send_email(to=ADMIN_NOTIFY_EMAIL, subject=f"⚠ eBook code not issued — workshop booking {b['number']}",
                         html=f"<div style='font-family:sans-serif;color:#002B5C;'><p>The booking is safe. These eBook codes could not be issued or cancelled:</p><ul>{rows}</ul>"
                              f"<p>Other bookings may be affected too. <a href='{_site()}/admin/workshops'>Admin → Academy workshops → eBook codes</a> lists them all, with an “Issue now” button.</p></div>")
    except Exception:  # noqa: BLE001
        log.exception("workshop ebooks: team alert failed for %s", b.get("number"))


# --------------------------------------------------- called by workshops.py ---
async def on_paid(bid: str) -> None:
    """Before the confirmation email: a few seconds to get the codes into it. The
    date is set FIRST, so a restart halfway still leaves the sweep something to find."""
    b = await db.workshop_bookings.find_one({"id": bid}, {"_id": 0, "workshop_id": 1})
    ws = await db.workshops.find_one({"id": b["workshop_id"]}, {"_id": 0, "ereader_keys": 1}) or {}
    if not ws.get("ereader_keys"):
        return
    await db.workshop_bookings.update_one({"id": bid}, {"$set": {"ebooks_next": (_now() + timedelta(minutes=2)).isoformat()}})
    # Razorpay's webhook and the buyer's browser are both waiting on us here.
    await process(bid, email=False, budget=3, timeout=4)


async def after_confirmation(bid: str) -> None:
    b = await db.workshop_bookings.find_one({"id": bid}, {"_id": 0, "workshop_id": 1})
    ws = await db.workshops.find_one({"id": b["workshop_id"]}, {"_id": 0}) or {}
    if ws.get("ereader_keys"):
        await _schedule(bid, ws)


async def on_email_changed(bid: str, i: int, old: dict) -> bool:
    """Their code only works for the address it was made for: drop it, make another."""
    b = await db.workshop_bookings.find_one({"id": bid}, {"_id": 0})
    ws = await db.workshops.find_one({"id": b["workshop_id"]}, {"_id": 0}) or {}
    a, moved = b["attendees"][i], False
    for k in ec.owed(ws, a):
        info = dict((a.get("code_info") or {}).get(k) or {})
        code = (a.get("codes") or {}).get(k)
        if not (ws.get("ereader_keys") or {}).get(k) or (code and not info.get("ref")):
            continue   # a code from a pasted list isn't tied to an address
        rev = int(info.get("rev") or 1)
        # Changed twice before the first change went through: the code to cancel is still the first one.
        cancel = info.get("cancel") or ({"ref": info["ref"], "code": code or "", "rev": rev} if info.get("ref") else None)
        await _save(b, i, k, {"rev": rev + 1, "status": "pending", "cancel": cancel, "tries": 0}, None)
        moved = True
    if moved:
        await db.workshop_bookings.update_one({"id": bid}, {"$set": {"ebooks_next": _now().isoformat()}})
        await process(bid, budget=10, timeout=8)
    return moved


async def on_booking_cancelled(bid: str) -> None:
    b = await db.workshop_bookings.find_one({"id": bid}, {"_id": 0})
    any_ = False
    for i, a in enumerate(b["attendees"]):
        for k, info in (a.get("code_info") or {}).items():
            if info.get("ref"):
                await _save(b, i, k, {**info, "status": "pending", "tries": 0, "next_at": None, "cancel": info.get("cancel") or {"ref": info["ref"], "code": (a.get("codes") or {}).get(k) or ""}})
                any_ = True
    if any_:
        await db.workshop_bookings.update_one({"id": bid}, {"$set": {"ebooks_next": _now().isoformat()}})
        await process(bid, budget=8, timeout=8)


# ------------------------------------------------------------------ sweep ---
async def due() -> bool:
    """Asked every minute (marketing.periodic), so it is one small lookup — and no
    background task is created unless something is waiting."""
    try:
        return bool(await db.workshop_bookings.find_one({"ebooks_next": {"$gt": "", "$lte": _now().isoformat()}}, {"_id": 0, "id": 1}))
    except Exception:  # noqa: BLE001 — other scheduled work is started after this check
        log.exception("workshop ebooks: due check failed")
        return False


@_jobs.handler("ws_ebooks")
async def _sweep(p: dict) -> None:
    ids = [b["id"] async for b in db.workshop_bookings.find({"ebooks_next": {"$gt": "", "$lte": _now().isoformat()}}, {"_id": 0, "id": 1}).limit(40)]
    for bid in ids:
        # Move the date on first: a booking that always crashes must not be picked up every minute.
        await db.workshop_bookings.update_one({"id": bid}, {"$set": {"ebooks_next": (_now() + timedelta(minutes=30)).isoformat()}})
        try:
            await process(bid)
        except Exception:  # noqa: BLE001
            log.exception("workshop ebooks: %s failed", bid)


# ----------------------------------------------------------------- admin ---
async def _ws(wid: str) -> dict:
    ws = await db.workshops.find_one({"id": wid}, {"_id": 0})
    if not ws:
        raise HTTPException(status_code=404, detail="Workshop not found.")
    return ws


async def attention(wid: str, ws: dict) -> int:
    """How many codes need a person — the number on the tab."""
    n = 0
    async for b in db.workshop_bookings.find({"workshop_id": wid, "status": "paid"}, {"_id": 0, "attendees": 1}):
        n += sum(1 for a in b["attendees"] for k in ec.owed(ws, a) if ec.state(ws, a, k) not in ("issued", "redeemed"))
    return n


@router.get("/{wid}/ebooks")
async def overview(wid: str):
    ws = await _ws(wid)
    names, keys = ec.titles(ws), ws.get("ereader_keys") or {}
    rows, seats = [], 0
    async for b in db.workshop_bookings.find({"workshop_id": wid, "status": {"$in": ["paid", "cancelled"]}}, {"_id": 0}).sort("paid_at", 1):
        for i, a in enumerate(b["attendees"]):
            infos = a.get("code_info") or {}
            if b["status"] == "cancelled":
                todo = [k for k, x in infos.items() if x.get("cancel")]   # only what still has to be switched off
            else:
                todo, seats = ec.owed(ws, a), seats + 1
            for k in todo:
                x = infos.get(k) or {}
                # A code from a pasted list went out in the confirmation email.
                mailed = x.get("emailed_at") or (None if x.get("ref") or not (a.get("codes") or {}).get(k) else b.get("emails_sent_at"))
                st = ec.state(ws, a, k) if b["status"] == "paid" else ("failed" if x.get("status") == "failed" else "pending")
                rows.append({"booking_id": b["id"], "number": b["number"], "attendee": i, "name": a["name"], "email": a["email"], "key": k, "title": names.get(k, k),
                             "code": (a.get("codes") or {}).get(k) or "", "state": st, "cancelled": b["status"] == "cancelled", "auto": bool(keys.get(k)), "tries": x.get("tries") or 0,
                             "error": f"The eReader says this code is {x['remote']}." if st == "failed" and x.get("remote") else x.get("error") or "", "note": x.get("note") or "", "emailed_at": mailed,
                             "last_at": x.get("last_at"), "next_at": x.get("next_at"), "redeemed_at": x.get("redeemed_at")})
    live = [r for r in rows if not r["cancelled"]]
    guests = await db.workshop_guest_codes.find({"workshop_id": wid}, {"_id": 0}).sort("at", -1).to_list(200)
    return {"connected": bool(_api_key()), "books": [{"key": k, "title": t, "event_key": keys.get(k, "")} for k, t in names.items()],
            "totals": {"seats": seats, "owed": len(live), "issued": sum(r["state"] in ("issued", "redeemed") for r in live), "redeemed": sum(r["state"] == "redeemed" for r in live),
                       "failed": sum(r["state"] == "failed" for r in live)},
            "rows": rows, "guests": guests, "synced_at": ws.get("ereader_synced_at")}


class KeysIn(BaseModel):
    keys: dict = {}


@router.post("/{wid}/ebooks/keys")
async def set_keys(wid: str, body: KeysIn, user: dict = Depends(require_superadmin)):
    """Which eReader book each eBook is. Super admins: a wrong one gives every buyer the wrong book."""
    keys, why = ec.clean_keys(body.keys, await _ws(wid))
    if why:
        raise HTTPException(status_code=400, detail=why)
    await db.workshops.update_one({"id": wid}, {"$set": {"ereader_keys": keys}})
    await audit_log(db, "WORKSHOP_EBOOK_KEYS", email=user.get("email", ""), role=user.get("role", ""), meta={"id": wid, "keys": keys})
    return {"keys": keys}


class IssueIn(BaseModel):
    booking_id: str = ""


@router.post("/{wid}/ebooks/issue")
async def issue_now(wid: str, body: IssueIn, user: dict = Depends(require_admin)):
    """One booking now, or every paid booking still owed a code (in the background).
    Safe to press again and again: the same reference returns the same code."""
    ws = await _ws(wid)
    if not _api_key():
        raise HTTPException(status_code=400, detail=NO_KEY)
    if body.booking_id:
        if not await db.workshop_bookings.find_one({"id": body.booking_id, "workshop_id": wid, "status": {"$in": ["paid", "cancelled"]}}, {"_id": 0, "id": 1}):
            raise HTTPException(status_code=404, detail="Paid booking not found.")
        b = await db.workshop_bookings.find_one({"id": body.booking_id}, {"_id": 0})
        for i, a in enumerate(b["attendees"]):
            for k, info in (a.get("code_info") or {}).items():
                # Switched off by hand on the eReader: its reference is spent, so the next code needs a new one.
                if b["status"] == "paid" and info.get("remote") == "cancelled" and not info.get("redeemed_at"):
                    await _save(b, i, k, {"rev": int(info.get("rev") or 1) + 1, "status": "pending", "tries": 0}, None)
        if not await process(body.booking_id, force=True, budget=20, timeout=10):
            raise HTTPException(status_code=409, detail="This booking's codes are being issued right now. Refresh in a minute.")
        n = 1
    else:
        ids = []
        async for b in db.workshop_bookings.find({"workshop_id": wid, "status": "paid"}, {"_id": 0}):
            stuck = [(i, k) for i, a in enumerate(b["attendees"]) for k in ec.owed(ws, a) if (ws.get("ereader_keys") or {}).get(k) and not (a.get("codes") or {}).get(k)]
            if not stuck:
                continue
            upd = {}
            for i, k in stuck:   # a stopped one starts again from the first try
                info = (b["attendees"][i].get("code_info") or {}).get(k)
                if info:
                    upd[f"attendees.{i}.code_info.{k}"] = {**info, "status": "pending", "tries": 0, "next_at": None, "alerted": False}
            await db.workshop_bookings.update_one({"id": b["id"]}, {"$set": {**upd, "ebooks_next": _now().isoformat()}})
            ids.append(b["id"])
        n = len(ids)
        if n:
            import marketing
            marketing.dispatch("ws_ebooks", dedupe="now")
    await audit_log(db, "WORKSHOP_EBOOKS_ISSUE", email=user.get("email", ""), role=user.get("role", ""), meta={"id": wid, "bookings": n, "one": body.booking_id or None})
    return {"bookings": n, "background": not body.booking_id}


class ResendIn(BaseModel):
    booking_id: str
    attendee: int = 0


@router.post("/{wid}/ebooks/resend")
async def resend(wid: str, body: ResendIn, user: dict = Depends(require_admin)):
    ws = await _ws(wid)
    b = await db.workshop_bookings.find_one({"id": body.booking_id, "workshop_id": wid, "status": "paid"}, {"_id": 0})
    if not b or not 0 <= body.attendee < len(b["attendees"]):
        raise HTTPException(status_code=404, detail="Attendee not found.")
    a, names = b["attendees"][body.attendee], ec.titles(ws)
    rows = [(names.get(k, k), a["codes"][k], (a.get("code_info") or {}).get(k) or {}) for k in ec.owed(ws, a) if (a.get("codes") or {}).get(k)]
    if not rows:
        raise HTTPException(status_code=400, detail="They have no code yet. Press “Issue now” first.")
    if not await _send(ws, b, a, rows):
        raise HTTPException(status_code=502, detail="The email could not be sent. Try again.")
    await mark_emailed(b["id"], body.attendee, a)
    await audit_log(db, "WORKSHOP_EBOOKS_RESENT", email=user.get("email", ""), role=user.get("role", ""), meta={"booking": b["number"], "attendee": body.attendee + 1})
    return {"sent": len(rows)}


@router.post("/{wid}/ebooks/sync")
async def sync(wid: str):
    """Ask the eReader who has redeemed. Matched on the CODE: one person with two
    bookings has one code, listed there under the first booking's reference."""
    ws, seen, problems = await _ws(wid), {}, []
    keys, names = ws.get("ereader_keys") or {}, ec.titles(ws)
    for k, ev in keys.items():
        http, data, msg = await _call("GET", "/status", params={"event_key": ev})
        if ec.verdict(http) != "ok" or not isinstance(data.get("codes"), list):
            # One book the eReader doesn't know yet must not hide who redeemed the
            # others (29 Dec 2026: the Practical Guide's key blocked all three).
            problems.append(f"{names.get(k, k)}: {msg}")
            continue
        seen.update({str(c.get("code")): c for c in data["codes"] if isinstance(c, dict) and c.get("code")})
    if problems and len(problems) == len(keys):
        raise HTTPException(status_code=502, detail=f"Couldn't check with the eReader. {problems[0]}")
    async for b in db.workshop_bookings.find({"workshop_id": wid, "status": "paid"}, {"_id": 0}):
        upd = {}
        for i, a in enumerate(b["attendees"]):
            for k, info in (a.get("code_info") or {}).items():
                c = seen.get((a.get("codes") or {}).get(k) or "")
                if c and info.get("ref"):
                    new = (str(c.get("redeemed_at") or "")[:40] or None, str(c.get("status") or "")[:20])
                    if new != (info.get("redeemed_at"), info.get("remote")):
                        upd[f"attendees.{i}.code_info.{k}.redeemed_at"], upd[f"attendees.{i}.code_info.{k}.remote"] = new
        if upd:
            await db.workshop_bookings.update_one({"id": b["id"]}, {"$set": upd})
    async for g in db.workshop_guest_codes.find({"workshop_id": wid}, {"_id": 0}):
        c = seen.get(g.get("code") or "")
        if c:
            await db.workshop_guest_codes.update_one({"id": g["id"]}, {"$set": {"redeemed_at": str(c.get("redeemed_at") or "")[:40] or None}})
    await db.workshops.update_one({"id": wid}, {"$set": {"ereader_synced_at": _now().isoformat()}})
    return {"codes": len(seen), "problems": problems}


@router.get("/{wid}/ebooks/log")
async def attempts(wid: str, booking_id: str = "", attendee: int = 0, key: str = ""):
    return {"rows": await db.workshop_code_log.find({"workshop_id": wid, "booking_id": booking_id, "attendee": attendee, "key": key}, {"_id": 0}).sort("at", -1).to_list(50)}


class GuestIn(BaseModel):
    key: str = ""
    name: str = ""
    email: str = ""
    test: bool = False


@router.post("/{wid}/ebooks/guest")
async def guest(wid: str, body: GuestIn, user: dict = Depends(require_superadmin)):
    """A code for someone with no booking here (a speaker, a walk-in, a free seat),
    or a TEST code for yourself. Super admins: it gives away a book."""
    ws, email, name = await _ws(wid), body.email.strip().lower(), " ".join(body.name.split())[:80]
    ev = (ws.get("ereader_keys") or {}).get(body.key)
    if not ev:
        raise HTTPException(status_code=400, detail="Set this eBook's event key first.")
    if not core.EMAIL_RE.match(email):
        raise HTTPException(status_code=400, detail="Enter a valid email address.")
    if not body.test and not name:
        raise HTTPException(status_code=400, detail="Enter their name.")
    q = {"workshop_id": wid, "key": body.key, "email": email, "test": body.test}
    g = await db.workshop_guest_codes.find_one(q, {"_id": 0})
    if not g:   # the reference is saved before the call: a retry after a timeout must send the same one
        g = {**q, "id": uuid.uuid4().hex, "name": name or "Test", "ref": f"{'TEST' if body.test else 'GUEST'}-{uuid.uuid4().hex[:12].upper()}-{body.key}",
             "at": _now().isoformat(), "by": user.get("email", ""), "code": "", "error": ""}
        await db.workshop_guest_codes.insert_one(dict(g))
    http, data, msg = await _call("POST", "/issue", body={"email": email, "event_key": ev, "order_ref": g["ref"], "test": body.test})
    got, why = ec.read_issue(data, email) if ec.verdict(http) == "ok" else (None, msg)
    await _note(wid, "", 0, body.key, g["ref"], "test" if body.test else "guest", http, bool(got), why or msg)
    if not got:
        await db.workshop_guest_codes.update_one({"id": g["id"]}, {"$set": {"error": why, "last_at": _now().isoformat()}})
        raise HTTPException(status_code=502, detail=f"No code: {why}")
    info = {"url": got["url"], "expires_at": got["expires_at"]}
    sent = await _send(ws, {}, {"name": g["name"], "email": email}, [(ec.titles(ws).get(body.key, body.key), got["code"], info)])
    await db.workshop_guest_codes.update_one({"id": g["id"]}, {"$set": {"code": got["code"], "error": "" if sent else "Email not sent — try again.", "last_at": _now().isoformat(),
                                                                       **info, **({"emailed_at": _now().isoformat()} if sent else {})}})
    await audit_log(db, "WORKSHOP_EBOOK_TEST" if body.test else "WORKSHOP_EBOOK_GUEST", email=user.get("email", ""), role=user.get("role", ""), meta={"id": wid, "to": email, "ebook": body.key})
    return {"code": got["code"], "url": got["url"], "book_title": got["book_title"], "emailed": sent}
