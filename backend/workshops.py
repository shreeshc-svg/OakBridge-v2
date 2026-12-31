"""Workshops — Oakbridge Academy bookings (Dec 2026). Rules: workshops_core.py.

PUBLIC (/api/workshops) — no account needed
    GET  /current                 the published workshop for /academy (none until published)
    POST /quote                   price breakup for the registration form (no side effects)
    POST /book                    hold the seats, create the Razorpay order
    POST /pay/{bid}?t=            resume payment for an unpaid booking (same seats if still held)
    POST /verify                  Razorpay checkout handler -> paid
    GET  /booking/{bid}?t=        the confirmation page

ADMIN (/api/admin/workshops, section "workshops") — create / edit / delete the
workshop and every page section, seat types, add-on prices, eReader code lists,
bookings (search, resend, check-in, cancel, invoice), exports.

SEATS NEVER OVERSELL. `seats_used` on the workshop counts paid seats plus seats
held by unpaid bookings, and is only ever raised by an atomic update that
checks capacity in the same operation — two buyers paying for the last seat at
the same moment can't both get it. A hold lasts hold_minutes (20); an unpaid
booking past that is expired and its seats given back (release_expired). If
Razorpay still captures a payment for an expired booking, the booking is
honoured (the money is taken) and its seats re-added even past capacity, and
the team is alerted — never a paid customer without a seat.

PAYMENTS ARE CONFIRMED BY RAZORPAY, not the browser: the checkout handler's
signature is verified, and the captured amount is fetched and compared. The
Razorpay webhook (payments.razorpay_webhook) hands workshop orders to
handle_webhook, so a buyer who closes the tab after paying is still booked.
"""
from __future__ import annotations

import asyncio
import copy
import hashlib
import hmac
import io
import logging
import os
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

import workshop_ebooks
import workshops_core as core
from audit import audit_log
from extensions import db, require_admin, require_superadmin

log = logging.getLogger(__name__)
public_router = APIRouter(prefix="/api/workshops", tags=["workshops"])
admin_router = APIRouter(prefix="/api/admin/workshops", tags=["workshops-admin"], dependencies=[Depends(require_admin)])


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _secret() -> str:
    return os.environ.get("JWT_SECRET") or "dev-only-not-secret"


def booking_token(bid: str) -> str:
    return hmac.new(_secret().encode(), f"ws:{bid}".encode(), hashlib.sha256).hexdigest()[:32]


def _token_ok(bid: str, t: str) -> bool:
    return bool(t) and hmac.compare_digest(booking_token(bid), str(t))


def _site() -> str:
    return (os.environ.get("SITE_URL") or "https://www.oakbridge.in").rstrip("/")


# ------------------------------------------------------------------ seats ---
async def release_expired(ws_id: Optional[str] = None) -> int:
    """Unpaid bookings past their hold: expired, seats given back. Each booking
    is claimed by a status change first, so its seats are returned once."""
    q = {"status": "pending", "hold_until": {"$lt": _now().isoformat()}}
    if ws_id:
        q["workshop_id"] = ws_id
    n = 0
    async for b in db.workshop_bookings.find(q, {"_id": 0, "id": 1, "workshop_id": 1, "seats": 1}):
        r = await db.workshop_bookings.update_one({"id": b["id"], "status": "pending"},
                                                  {"$set": {"status": "expired", "expired_at": _now().isoformat()}})
        if r.modified_count:
            await db.workshops.update_one({"id": b["workshop_id"]}, {"$inc": {"seats_used": -int(b["seats"])}})
            n += 1
    return n


async def _take_seats(ws_id: str, n: int) -> bool:
    """Atomically take n seats if they're free. The capacity check and the
    increment are ONE update, so two buyers can't both get the last seat."""
    ws = await db.workshops.find_one({"id": ws_id}, {"_id": 0, "capacity": 1})
    if not ws:
        return False
    r = await db.workshops.update_one({"id": ws_id, "seats_used": {"$lte": int(ws["capacity"]) - n}},
                                      {"$inc": {"seats_used": n}})
    return r.modified_count == 1


# ---------------------------------------------------------- public shape ---
def public_view(ws: dict, preview: bool = False, drafts: bool = False) -> dict:
    """drafts: a staff preview — speakers not confirmed yet and an agenda not shown yet are included."""
    on = core.today_ist()
    left = core.seats_left(ws)
    tier = core.current_tier(ws.get("tiers") or [], on)
    nxt = core.next_tier(ws.get("tiers") or [], tier)
    addons = ws.get("addons") or {}
    return {
        "id": ws["id"], "slug": ws.get("slug"), "preview": preview,
        "title": ws.get("title"), "lead": ws.get("lead"), "date": ws.get("date"), "time_text": ws.get("time_text"),
        "venue": ws.get("venue"), "capacity": ws.get("capacity"), "max_per_booking": ws.get("max_per_booking", 10),
        "seats_text": ws.get("seats_text") if ws.get("seats_text") is not None else "Limited to {seats}",
        "state": core.sales_state({**ws, "published": True} if preview else ws, on, left),
        "few_left": core.few_left_label(ws),
        "tier": {"key": tier.get("key"), "name": tier.get("name"), "price": tier.get("price"),
                 "price2": tier.get("price2") or None, "price3": tier.get("price3") or None} if tier else None,
        "next_tier": {"name": nxt.get("name"), "price": nxt.get("price")} if nxt else None,
        "ladder": core.public_ladder(ws.get("tiers") or [], on),
        "addons": {"books": [{k: b.get(k) for k in ("key", "title", "author", "price", "list_price", "book_id")} for b in addons.get("books") or []],
                   "books_bundle_price": addons.get("books_bundle_price"),
                   "ebooks": [{k: e.get(k) for k in ("key", "for", "title", "price", "list_price")} for e in addons.get("ebooks") or []],
                   "ebooks_bundle_price": addons.get("ebooks_bundle_price")},
        "free_ebook": {"title": (ws.get("free_ebook") or {}).get("title")},
        "benefits": ws.get("benefits") or [], "agenda": core.public_agenda(ws, drafts), "trainers": core.real_trainers(ws.get("trainers"), drafts),
        "faqs": ws.get("faqs") or [], "terms": ws.get("terms") or "",
        # Box 1 can't be blank (it's the required agreement): empty in Admin -> the default wording.
        "consent_text": ws.get("consent_text") or core.DEFAULT_WORKSHOP["consent_text"],
        "whatsapp_consent_text": ws.get("whatsapp_consent_text") if ws.get("whatsapp_consent_text") is not None else core.DEFAULT_WORKSHOP["whatsapp_consent_text"],
        "partner_consent_text": ws.get("partner_consent_text") if ws.get("partner_consent_text") is not None else core.DEFAULT_WORKSHOP["partner_consent_text"],
        "seat_gst_rate": ws.get("seat_gst_rate", 18), "ebook_gst_rate": ws.get("ebook_gst_rate", 18),
        "layout": core.normalize_layout(ws.get("layout")),
        "price_card": core.clean_price_card(ws.get("price_card")),
        "agenda_soon": ws.get("agenda_soon") or core.DEFAULT_WORKSHOP["agenda_soon"],
        "speakers_head": ws.get("speakers_head") or core.DEFAULT_WORKSHOP["speakers_head"],
    }


async def _published(slug: str = "") -> Optional[dict]:
    q = {"published": True}
    if slug:
        q["slug"] = slug
    return await db.workshops.find_one(q, {"_id": 0}, sort=[("date", 1)])


@public_router.get("/current")
async def current():
    ws = await _published()
    if not ws:
        return {"workshop": None}
    await release_expired(ws["id"])
    ws = await db.workshops.find_one({"id": ws["id"]}, {"_id": 0})
    return {"workshop": public_view(ws)}


# ----------------------------------------------------------------- booking ---
class AttendeeIn(BaseModel):
    name: str = ""
    email: str = ""
    whatsapp: str = ""
    org: str = ""
    books: List[str] = []
    ebooks: List[str] = []
    address: dict = {}   # {line, city, state, pin} — required (workshops_core.clean_address)


class BillingIn(BaseModel):
    name: str = ""
    gstin: str = ""


class BookIn(BaseModel):
    slug: str
    attendees: List[AttendeeIn]
    billing: BillingIn = BillingIn()
    consent: bool = False          # box 1 — Terms, Privacy, no refunds, non-transferable (required)
    whatsapp_opt_in: bool = False  # box 2 — WhatsApp support group (optional)
    partner_opt_in: bool = False   # box 3 — share details with the workshop's partners (optional)
    preview: bool = False   # admin test from the preview page — never takes payment


def _attendees(body) -> list:
    return [a.model_dump() for a in body.attendees]


async def _workshop_for(slug: str) -> dict:
    ws = await db.workshops.find_one({"slug": slug}, {"_id": 0})
    if not ws:
        raise HTTPException(status_code=404, detail="Workshop not found.")
    return ws


@public_router.post("/quote")
async def quote(body: BookIn):
    ws = await _workshop_for(body.slug)
    if not ws.get("published"):
        # Hidden means hidden: a guessed slug reveals nothing. The admin
        # preview prices through /api/admin/workshops/{id}/quote instead.
        raise HTTPException(status_code=404, detail="Workshop not found.")
    q, why = core.quote(ws, core.today_ist(), _attendees(body), body.billing.model_dump())
    if why:
        raise HTTPException(status_code=400, detail=why)
    return q


def _rzp():
    import payments
    return payments


async def _rzp_order(booking: dict) -> dict:
    pay = _rzp()
    client = pay._require_client()
    try:
        o = await asyncio.to_thread(client.order.create, {
            "amount": int(round(booking["total"] * 100)), "currency": "INR", "receipt": booking["number"],
            "notes": {"kind": "workshop", "workshop_booking_id": booking["id"], "email": booking["billing"]["email"]}})
    except Exception as e:  # noqa: BLE001
        log.exception("workshop: Razorpay order failed for %s", booking["number"])
        raise HTTPException(status_code=502, detail="Payment gateway error — please try again.") from e
    # rzp_order_ids keeps EVERY order made for this booking: a buyer who closes the
    # popup and presses Pay again gets a new order, but a UPI request on the first
    # one can still be approved on their phone later — that payment must still
    # find its booking (webhook / verify / admin check all look in this list).
    await db.workshop_bookings.update_one({"id": booking["id"]}, {"$set": {"rzp_order_id": o["id"]}, "$addToSet": {"rzp_order_ids": o["id"]}})
    return {"rzp_order_id": o["id"], "key_id": pay.RAZORPAY_KEY_ID, "amount": int(round(booking["total"] * 100)), "currency": "INR"}


async def email_problem(emails: list) -> Optional[str]:
    """"Active email ID": the domain must be able to receive mail (MX lookup, the
    marketing module's cached DNS-over-HTTPS check), with a "did you mean" for
    typos like gmial.com. A lookup that can't be done (None) lets the booking
    through — a DNS hiccup must never block a sale."""
    try:
        import marketing
        import marketing_core
        domains = {e.rsplit("@", 1)[-1].lower() for e in emails}
        mx = await marketing.domains_mx(domains)
    except Exception:  # noqa: BLE001
        log.exception("workshop: email domain check failed — allowing")
        return None
    for e in emails:
        d = e.rsplit("@", 1)[-1].lower()
        if mx.get(d) is False:
            tip = marketing_core.suggest_domain(d)
            return f"{e} can't receive email" + (f" — did you mean @{tip}?" if tip else " — please check the address.")
    return None


@public_router.post("/book")
async def book(body: BookIn):
    ws = await _workshop_for(body.slug)
    if body.preview:
        raise HTTPException(status_code=400, detail="This is a preview — payment is switched off until the workshop is published.")
    await release_expired(ws["id"])
    ws = await db.workshops.find_one({"id": ws["id"]}, {"_id": 0})
    state = core.sales_state(ws, core.today_ist(), core.seats_left(ws))
    if state != "open":
        raise HTTPException(status_code=400, detail={"not_published": "Bookings aren't open yet.", "closed": "Bookings are closed.",
                                                      "sold_out": "Sorry — the workshop is full."}.get(state, "Bookings aren't open."))
    if not body.consent:
        raise HTTPException(status_code=400, detail="Please accept the Terms & Conditions to continue.")
    q, why = core.quote(ws, core.today_ist(), _attendees(body), body.billing.model_dump())
    if why:
        raise HTTPException(status_code=400, detail=why)
    why = await email_problem([a["email"] for a in q["attendees"]])
    if why:
        raise HTTPException(status_code=400, detail=why)
    n = q["seats"]
    if not await _take_seats(ws["id"], n):
        left = core.seats_left(await db.workshops.find_one({"id": ws["id"]}, {"_id": 0}))
        raise HTTPException(status_code=409, detail=f"Only {left} seat{'' if left == 1 else 's'} left — please reduce the attendees." if left
                            else "Sorry — the workshop just filled up.")
    now = _now()
    bid = uuid.uuid4().hex
    booking = {"id": bid, "number": core.booking_number(now, uuid.uuid4().hex), "workshop_id": ws["id"], "status": "pending",
               "seats": n, "tier": q["tier"], "attendees": q["attendees"], "billing": q["billing"], "total": q["total"],
               "gst_included": q["gst_included"], "tax_split": q["tax_split"], "consent": {"text": ws.get("consent_text", ""), "at": now.isoformat()},
               # What was ticked, with the exact wording shown, when (proof of consent).
               "consents": {"at": now.isoformat(), "terms": True,
                            "whatsapp": bool(body.whatsapp_opt_in), "whatsapp_text": ws.get("whatsapp_consent_text") or core.DEFAULT_WORKSHOP["whatsapp_consent_text"],
                            "partners": bool(body.partner_opt_in), "partners_text": ws.get("partner_consent_text") or core.DEFAULT_WORKSHOP["partner_consent_text"]},
               "created_at": now.isoformat(), "hold_until": (now + timedelta(minutes=int(ws.get("hold_minutes") or 20))).isoformat()}
    await db.workshop_bookings.insert_one(dict(booking))
    try:
        pay = await _rzp_order(booking)
    except HTTPException:
        await db.workshop_bookings.update_one({"id": bid, "status": "pending"}, {"$set": {"status": "failed"}})
        await db.workshops.update_one({"id": ws["id"]}, {"$inc": {"seats_used": -n}})
        raise
    return {"booking_id": bid, "number": booking["number"], "token": booking_token(bid), "total": booking["total"],
            "hold_minutes": int(ws.get("hold_minutes") or 20), **pay,
            "prefill": {"name": q["billing"]["name"], "email": q["billing"]["email"], "contact": q["attendees"][0]["whatsapp"]}}


@public_router.post("/pay/{bid}")
async def pay_again(bid: str, t: str = ""):
    """The buyer closed the payment window: pay for the same booking. Seats
    still held -> same seats; hold lapsed -> take them again if still free."""
    if not _token_ok(bid, t):
        raise HTTPException(status_code=404, detail="Booking not found.")
    await release_expired()
    b = await db.workshop_bookings.find_one({"id": bid}, {"_id": 0})
    if not b:
        raise HTTPException(status_code=404, detail="Booking not found.")
    if b["status"] == "paid":
        raise HTTPException(status_code=400, detail="This booking is already paid.")
    if b["status"] == "cancelled":
        raise HTTPException(status_code=400, detail="This booking was cancelled. Please start a new booking.")
    if b["status"] in ("expired", "failed"):
        if not await _take_seats(b["workshop_id"], int(b["seats"])):
            raise HTTPException(status_code=409, detail="Sorry — those seats have gone. Please start a new booking.")
        ws = await db.workshops.find_one({"id": b["workshop_id"]}, {"_id": 0, "hold_minutes": 1})
        until = (_now() + timedelta(minutes=int((ws or {}).get("hold_minutes") or 20))).isoformat()
        r = await db.workshop_bookings.update_one({"id": bid, "status": b["status"]}, {"$set": {"status": "pending", "hold_until": until}})
        if not r.modified_count:
            await db.workshops.update_one({"id": b["workshop_id"]}, {"$inc": {"seats_used": -int(b["seats"])}})
            raise HTTPException(status_code=409, detail="Please try again.")
        b["status"] = "pending"
    else:
        # Still held: restart the hold clock, so paying at minute 19 doesn't expire mid-payment.
        ws = await db.workshops.find_one({"id": b["workshop_id"]}, {"_id": 0, "hold_minutes": 1})
        await db.workshop_bookings.update_one({"id": bid, "status": "pending"}, {"$set": {
            "hold_until": (_now() + timedelta(minutes=int((ws or {}).get("hold_minutes") or 20))).isoformat()}})
    pay = await _rzp_order(b)
    return {"booking_id": bid, "number": b["number"], "token": t, "total": b["total"], **pay,
            "prefill": {"name": b["billing"]["name"], "email": b["billing"]["email"], "contact": b["attendees"][0]["whatsapp"]}}


class VerifyIn(BaseModel):
    booking_id: str
    razorpay_order_id: str
    razorpay_payment_id: str
    razorpay_signature: str


@public_router.post("/verify")
async def verify(body: VerifyIn):
    pay = _rzp()
    client = pay._require_client()
    b = await db.workshop_bookings.find_one({"id": body.booking_id}, {"_id": 0})
    if not b or body.razorpay_order_id not in (b.get("rzp_order_ids") or [b.get("rzp_order_id")]):
        raise HTTPException(status_code=404, detail="Booking not found.")
    try:
        client.utility.verify_payment_signature({"razorpay_order_id": body.razorpay_order_id, "razorpay_payment_id": body.razorpay_payment_id,
                                                 "razorpay_signature": body.razorpay_signature})
    except Exception:  # noqa: BLE001 — a bad signature says something about the caller, not the payment
        log.warning("workshop: signature mismatch for %s", b["number"])
        raise HTTPException(status_code=400, detail="We couldn't confirm this payment. If money left your account, we'll confirm by email shortly.")
    p = await pay._fetch_payment(body.razorpay_payment_id)
    await settle(b, body.razorpay_payment_id, (p or {}).get("amount"), "browser", (p or {}).get("status"))
    return {"ok": True, "booking_id": b["id"], "token": booking_token(b["id"])}


async def handle_webhook(event_type: str, payment: dict) -> Optional[dict]:
    """Called by payments.razorpay_webhook (signature already verified) for any
    Razorpay order. None if it isn't a workshop booking."""
    oid = payment.get("order_id")
    if not oid:
        return None
    b = await db.workshop_bookings.find_one({"$or": [{"rzp_order_id": oid}, {"rzp_order_ids": oid}]}, {"_id": 0})
    if not b:
        return None
    if event_type == "payment.captured":
        await settle(b, payment.get("id"), payment.get("amount"), "webhook", "captured")
        return {"received": True, "workshop_booking": b["number"]}
    if event_type == "payment.failed":
        await db.workshop_bookings.update_one({"id": b["id"], "status": "pending"},
                                              {"$set": {"last_failure": str(payment.get("error_description") or "")[:200]}})
    return {"received": True, "workshop_booking": b["number"], "ignored": event_type}


async def settle(b: dict, payment_id: Optional[str], amount_paise, source: str, rzp_status: Optional[str] = None) -> bool:
    """Mark paid exactly once; give out codes; send the emails."""
    if rzp_status and rzp_status not in ("captured", "authorized"):
        log.warning("workshop: %s payment %s is %s — not settling", b["number"], payment_id, rzp_status)
        return False
    expected = int(round(float(b["total"]) * 100))
    prev = b.get("status")
    r = await db.workshop_bookings.update_one(
        {"id": b["id"], "status": {"$in": ["pending", "expired", "failed"]}},
        {"$set": {"status": "paid", "paid_at": _now().isoformat(), "rzp_payment_id": payment_id, "paid_via": source,
                  "amount_paid_paise": amount_paise, "amount_mismatch": bool(amount_paise and int(amount_paise) != expected)}})
    if not r.modified_count:
        # Already paid — normally the browser and the webhook both arriving. But a
        # DIFFERENT payment id means the buyer paid twice (e.g. two orders, both
        # approved): the money is taken, so the team must refund one by hand.
        cur = await db.workshop_bookings.find_one({"id": b["id"]}, {"_id": 0, "status": 1, "rzp_payment_id": 1, "extra_payments": 1})
        if payment_id and cur and cur.get("rzp_payment_id") and payment_id != cur["rzp_payment_id"] and payment_id not in (cur.get("extra_payments") or []):
            await db.workshop_bookings.update_one({"id": b["id"]}, {"$addToSet": {"extra_payments": payment_id}})
            log.warning("workshop: second payment %s on %s (%s)", payment_id, b["number"], cur.get("status"))
            try:
                from emailer import ADMIN_NOTIFY_EMAIL, send_email
                if ADMIN_NOTIFY_EMAIL:
                    await send_email(to=ADMIN_NOTIFY_EMAIL, subject=f"⚠ Workshop booking {b['number']} paid twice — refund one",
                                     html=f"<p>Razorpay captured a second payment <b>{_esc(payment_id)}</b> (₹{int(amount_paise or 0) / 100:,.2f}) "
                                          f"for booking <b>{_esc(b['number'])}</b>, which is already {_esc(cur.get('status'))} with payment "
                                          f"{_esc(cur.get('rzp_payment_id'))}. Refund the duplicate in the Razorpay dashboard.</p>")
            except Exception:  # noqa: BLE001
                log.exception("workshop: duplicate-payment alert failed for %s", b["number"])
        return False
    try:
        import academy_starts
        await academy_starts.paid(b["workshop_id"], [(b.get("billing") or {}).get("email")] + [a.get("email") for a in b.get("attendees") or []])
    except Exception:  # noqa: BLE001 — a clean-up never holds up a paid booking
        log.exception("workshop: started-registration not cleared for %s", b["number"])
    alerts = []
    if prev in ("expired", "failed"):
        # Their hold had lapsed and the seats were given back: honour the booking anyway.
        await db.workshops.update_one({"id": b["workshop_id"]}, {"$inc": {"seats_used": int(b["seats"])}})
        ws = await db.workshops.find_one({"id": b["workshop_id"]}, {"_id": 0, "capacity": 1, "seats_used": 1})
        if ws and ws["seats_used"] > ws["capacity"]:
            alerts.append(f"Paid after the seat hold lapsed — the workshop is now at {ws['seats_used']} of {ws['capacity']} seats.")
    if amount_paise and int(amount_paise) != expected:
        alerts.append(f"Razorpay captured ₹{int(amount_paise) / 100:,.2f} but the booking total is ₹{expected / 100:,.2f}.")
    await _assign_codes(b["id"])
    try:
        await workshop_ebooks.on_paid(b["id"])
    except Exception:  # noqa: BLE001 — the sweep gets them; the booking must go on
        log.exception("workshop: eBook codes failed for %s", b["number"])
    await _invoice_no(b["id"])
    await audit_log(db, "WORKSHOP_BOOKING_PAID", email=b["billing"]["email"], role="customer",
                    meta={"booking": b["number"], "seats": b["seats"], "total": b["total"], "via": source})
    try:
        await send_confirmations(b["id"])
    except Exception:  # noqa: BLE001 — never lose a paid booking over an email
        log.exception("workshop: confirmation emails failed for %s", b["number"])
    try:
        await workshop_ebooks.after_confirmation(b["id"])
    except Exception:  # noqa: BLE001
        log.exception("workshop: eBook follow-up not set for %s", b["number"])
    try:
        await _notify_team(b["id"], alerts)
    except Exception:  # noqa: BLE001
        log.exception("workshop: team email failed for %s", b["number"])
    return True


# -------------------------------------------------------------- codes ---
async def _assign_codes(bid: str) -> None:
    """Give each attendee one code per paid eBook from the uploaded lists. A
    code is claimed atomically, so two bookings can never get the same one. If a
    list runs out, the attendee is marked 'code to follow' and the team alerted."""
    b = await db.workshop_bookings.find_one({"id": bid}, {"_id": 0})
    ws = await db.workshops.find_one({"id": b["workshop_id"]}, {"_id": 0, "free_ebook": 1, "ereader_keys": 1}) or {}
    free, auto = ws.get("free_ebook") or {}, ws.get("ereader_keys") or {}
    upd = {}
    for i, a in enumerate(b["attendees"]):
        codes = dict(a.get("codes") or {})
        if free.get("code") and "free" not in codes and not auto.get("free"):
            codes["free"] = free["code"]
        for key in a.get("ebooks") or []:
            if codes.get(key) or auto.get(key):   # auto: the eReader makes this one (workshop_ebooks.py)
                continue
            c = await db.workshop_codes.find_one_and_update(
                {"workshop_id": b["workshop_id"], "ebook_key": key, "booking_id": None},
                {"$set": {"booking_id": bid, "booking_number": b["number"], "attendee": i, "email": a["email"], "assigned_at": _now().isoformat()}},
                projection={"_id": 0, "code": 1})
            codes[key] = c["code"] if c else None
        # Only what changed: writing every attendee back could undo an edit, or a
        # code the eReader delivered, made since `b` was read.
        upd.update({f"attendees.{i}.codes.{k}": v for k, v in codes.items() if k not in (a.get("codes") or {}) or a["codes"][k] != v})
    if upd:
        await db.workshop_bookings.update_one({"id": bid}, {"$set": upd})


async def _invoice_no(bid: str) -> str:
    b = await db.workshop_bookings.find_one({"id": bid}, {"_id": 0, "invoice_no": 1, "paid_at": 1})
    if b.get("invoice_no"):
        return b["invoice_no"]
    paid = datetime.fromisoformat(b["paid_at"])
    fy = paid.year if paid.month >= 4 else paid.year - 1
    key = f"ws-invoice-{fy}"
    c = await db.workshop_counters.find_one_and_update({"key": key}, {"$inc": {"n": 1}}, upsert=True, return_document=True,
                                                       projection={"_id": 0, "n": 1})
    no = f"WS/{fy}-{str(fy + 1)[-2:]}/{int((c or {}).get('n') or 1):04d}"
    await db.workshop_bookings.update_one({"id": bid, "invoice_no": {"$in": [None, ""]}}, {"$set": {"invoice_no": no}})
    return (await db.workshop_bookings.find_one({"id": bid}, {"_id": 0, "invoice_no": 1}))["invoice_no"]


# -------------------------------------------------------------- emails ---
def _esc(s) -> str:
    import html
    return html.escape(str(s or ""))


def _attendee_html(ws: dict, b: dict, a: dict, idx: int) -> str:
    books = {x["key"]: x["title"] for x in (ws.get("addons") or {}).get("books") or []}
    ebooks = {x["key"]: x["title"] for x in (ws.get("addons") or {}).get("ebooks") or []}
    code_rows, infos, auto = [], a.get("code_info") or {}, ws.get("ereader_keys") or {}
    free_title = (ws.get("free_ebook") or {}).get("title")
    for k, title in ([("free", f"Free eBook: {free_title or ''}")] if (a.get("codes") or {}).get("free") or (free_title and auto.get("free")) else []) + \
            [(k, ebooks.get(k, k)) for k in a.get("ebooks") or []]:
        c = (a.get("codes") or {}).get(k)
        code_rows.append(f'<tr><td style="padding:6px 0;">{_esc(title)}</td><td style="padding:6px 0;font-family:monospace;font-size:14px;">'
                         f'{_esc(c) if c else "<i>code to follow by email</i>"}{workshop_ebooks.code_line(infos.get(k) or {}) if c else ""}</td></tr>')
    # Only eReader-made codes are tied to an address; pasted lists and the shared code aren't.
    same = (f'<p style="margin:10px 0 0;">{workshop_ebooks.SAME_EMAIL.format(e=_esc(a["email"]))}</p>'
            if any((infos.get(k) or {}).get("url") for k in (a.get("codes") or {})) else "")
    take = "".join(f"<li>{_esc(books.get(k, k))}</li>" for k in a.get("books") or [])
    # Only for bookings that ticked the WhatsApp box (or agreed to the old combined text).
    wa_line = ('<p style="margin:16px 0 0;color:#15803D;">✓ We\'ll add ' + _esc(a["whatsapp"]) +
               " to the workshop's WhatsApp support group — 30 days of expert support after the workshop.</p>") if wants_whatsapp(b, a) else ""
    if a.get("swapped_at"):
        wa_line = f'<p style="margin:16px 0 0;">You are taking the seat booked for {_esc(a.get("swapped_from") or "a colleague")}. To join the workshop\'s WhatsApp support group, reply to this email.</p>'
    return f"""\
<!DOCTYPE html><html><head><meta charset="utf-8"></head>
<body style="margin:0;padding:24px;background:#FFFFFF;font-family:-apple-system,Segoe UI,Roboto,sans-serif;color:#002B5C;">
<table cellpadding="0" cellspacing="0" border="0" width="100%" style="max-width:600px;border:1px solid #E5E7EB;">
  <tr><td style="background:#2A2163;color:#FFFFFF;padding:20px 24px;">
    <img src="{_site()}/academy-logo.png" width="64" height="64" alt="Oakbridge Academy" style="display:block;background:#FFFFFF;border-radius:4px;padding:3px;margin-bottom:12px;">
    <div style="font-family:monospace;font-size:11px;letter-spacing:2px;text-transform:uppercase;color:#D9D5F8;">You're booked · {_esc(b['number'])}</div>
    <div style="font-family:Georgia,serif;font-size:22px;margin-top:6px;">{_esc(ws.get('title'))}</div>
    <div style="margin-top:6px;font-size:14px;">{_esc(core._d(ws.get('date')).strftime('%a, %d %B %Y') if core._d(ws.get('date')) else '')} · {_esc(ws.get('time_text'))}</div>
    <div style="font-size:14px;">{_esc(ws.get('venue'))}</div>
  </td></tr>
  <tr><td style="padding:22px 24px;font-size:14px;line-height:1.6;">
    <p style="margin:0 0 12px;">Hi {_esc(a['name'].split(' ')[0])}, your seat is confirmed (seat {idx + 1} of {b['seats']} in this booking · {_esc(b['tier']['name'])}).</p>
    {f'<p style="margin:0 0 4px;"><b>Collect at the workshop:</b></p><ul style="margin:0 0 12px;">{take}</ul>' if take else ''}
    {f'<p style="margin:12px 0 4px;"><b>Your eBook codes</b> (redeem on the Oakbridge eReader):</p><table cellpadding="0" cellspacing="0" style="width:100%;font-size:13px;">{"".join(code_rows)}</table>{same}' if code_rows else ''}
    {wa_line}
    <p style="margin:16px 0 0;color:#6B7280;font-size:12px;">{core.SWAP_TEXT} Bookings are final — no refunds once paid. Questions? Reply to this email.</p>
  </td></tr>
</table></body></html>
"""


async def send_confirmations(bid: str, only: Optional[int] = None) -> int:
    from emailer import send_email
    b = await db.workshop_bookings.find_one({"id": bid}, {"_id": 0})
    ws = await db.workshops.find_one({"id": b["workshop_id"]}, {"_id": 0})
    sent = 0
    pdf = None
    try:
        pdf = build_invoice_pdf(ws, b)
    except Exception:  # noqa: BLE001
        log.exception("workshop: invoice PDF failed for %s", b["number"])
    for i, a in enumerate(b["attendees"]):
        if only is not None and i != only:
            continue
        # The invoice went to the person who paid; a colleague who took their seat doesn't need it.
        att = [(f"Invoice-{str(b.get('invoice_no') or b['number']).replace('/', '-')}.pdf", pdf)] if (i == 0 and pdf and not a.get("swapped_at")) else None
        if await send_email(to=a["email"], subject=f"You're booked: {ws.get('title')} — {b['number']}", html=_attendee_html(ws, b, a, i),
                            attachments=att):
            sent += 1
            await workshop_ebooks.mark_emailed(bid, i, a)
    await db.workshop_bookings.update_one({"id": bid}, {"$set": {"emails_sent_at": _now().isoformat()}})
    return sent


async def _notify_team(bid: str, alerts: list) -> None:
    from emailer import ADMIN_NOTIFY_EMAIL, send_email
    if not ADMIN_NOTIFY_EMAIL:
        return
    b = await db.workshop_bookings.find_one({"id": bid}, {"_id": 0})
    subject, html = _team_email(b, alerts)
    await send_email(to=ADMIN_NOTIFY_EMAIL, subject=subject, html=html)


def _addr_text(a: dict) -> str:
    ad = a.get("address") or {}
    return ", ".join(x for x in (ad.get("line"), ad.get("city"), ad.get("state"), ad.get("pin")) if x)


def _team_email(b: dict, alerts: list) -> tuple:
    rows = "".join(f"<li>{_esc(a['name'])} — {_esc(a['email'])} — {_esc(a['whatsapp'])}<br><small>{_esc(_addr_text(a))}</small></li>" for a in b["attendees"])
    warn = "".join(f'<p style="color:#CC0033;"><b>⚠ {_esc(x)}</b></p>' for x in alerts)
    missing = [a["name"] for a in b["attendees"] if any(v is None for v in (a.get("codes") or {}).values())]
    if missing:
        warn += f'<p style="color:#CC0033;"><b>⚠ eBook codes ran out for: {_esc(", ".join(missing))}. Upload more in Admin → Academy workshops → eBook codes, then "Send pending codes".</b></p>'
    return (f"Workshop booking {b['number']} — {b['seats']} seat(s), ₹{b['total']:,.0f}",
            f"<div style='font-family:sans-serif;color:#002B5C;'>{warn}<p><b>{b['number']}</b> · {_esc(b['tier']['name'])} · "
            f"₹{b['total']:,.2f}</p><ul>{rows}</ul><p><a href='{_site()}/admin/workshops'>Open in Admin</a></p></div>")


# -------------------------------------------------------------- invoice ---
def build_invoice_pdf(ws: dict, b: dict) -> bytes:
    """A GST invoice for one booking: each attendee's seat (GST included), print
    books (no GST) and eBooks (GST included), with taxable value and GST per
    line. IGST or CGST+SGST per the workshop's tax_split setting — set it with
    your accountant (place of supply)."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    import invoice as inv
    navy = colors.HexColor("#002B5C")
    p = ParagraphStyle("p", fontName="Helvetica", fontSize=8.5, leading=11, textColor=navy)
    pb = ParagraphStyle("pb", parent=p, fontName="Helvetica-Bold")
    title = ParagraphStyle("t", fontName="Helvetica-Bold", fontSize=15, leading=18, textColor=navy, alignment=1)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=12 * mm, rightMargin=12 * mm, topMargin=12 * mm, bottomMargin=12 * mm,
                            title=f"Invoice {b.get('invoice_no') or b['number']}")
    s = inv.SELLER
    addr = (b["attendees"][0].get("address") or {}) if b.get("attendees") else {}
    story = []
    # The Academy logo (backend/academy-logo.png — a PNG of frontend/public/academy-logo.svg).
    logo = os.path.join(os.path.dirname(os.path.abspath(__file__)), "academy-logo.png")
    if os.path.exists(logo):
        from reportlab.platypus import Image as RLImage
        story.append(RLImage(logo, width=22 * mm, height=22 * mm))
    story += [Paragraph("TAX INVOICE" if not b.get("test") else "TAX INVOICE — TEST (not a real invoice)", title), Spacer(1, 6)]
    head = Table([[
        [Paragraph(s["name"], pb)] + [Paragraph(x, p) for x in s["address"]] + [Paragraph(f"GSTIN: {s['gstin']}", p)],
        [Paragraph(f"Invoice no: <b>{_esc(b.get('invoice_no') or '—')}</b>", p), Paragraph(f"Booking: {_esc(b['number'])}", p),
         Paragraph(f"Date: {_esc(str(b.get('paid_at') or '')[:10])}", p),
         Paragraph(f"Bill to: <b>{_esc(b['billing']['name'])}</b>", p),
         Paragraph(f"GSTIN: {_esc(b['billing'].get('gstin') or '—')}", p), Paragraph(_esc(b['billing']['email']), p),
         *([Paragraph(_esc(", ".join(x for x in (addr.get("line"), addr.get("city"), addr.get("state"), addr.get("pin")) if x)), p)] if addr else []),
         Paragraph(f"Place of supply: {_esc(b['billing'].get('state') or '—')}", p)],
    ]], colWidths=[doc.width * 0.55, doc.width * 0.45])
    head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#C9CFD8")),
                              ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#C9CFD8"))]))
    story += [head, Spacer(1, 8), Paragraph(f"{_esc(ws.get('title'))} · {_esc(ws.get('date'))} · {_esc(ws.get('venue'))}", p), Spacer(1, 6)]
    # Fixed when the booking was made (from attendee 1's state, or the admin's forced
    # setting); bookings from before Dec 2026 fall back to the workshop setting.
    split = b.get("tax_split") or core.tax_split_for(ws, (b["billing"] or {}).get("state", ""))
    rows = [[Paragraph(x, pb) for x in ("Description", "Rate", "Taxable value", "GST" if split == "igst" else "CGST + SGST", "Amount")]]
    taxable = gst = 0.0
    for a in b["attendees"]:
        for ln in a["lines"]:
            if not ln["amount"]:
                continue
            taxable += ln["taxable"]
            gst += ln["gst"]
            g = inv._money(ln["gst"]) if split == "igst" else f"{inv._money(ln['gst'] / 2)} + {inv._money(ln['gst'] / 2)}"
            rows.append([Paragraph(f"{_esc(ln['label'])}<br/><font size=7>{_esc(a['name'])}</font>", p), Paragraph(f"{ln['gst_rate']:g}%", p),
                         Paragraph(inv._money(ln["taxable"]), p), Paragraph(g, p), Paragraph(inv._money(ln["amount"]), p)])
    rows.append([Paragraph("Total", pb), "", Paragraph(inv._money(taxable), pb), Paragraph(inv._money(gst), pb), Paragraph(inv._money(b["total"]), pb)])
    t = Table(rows, colWidths=[doc.width * w for w in (0.46, 0.08, 0.15, 0.16, 0.15)])
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#C9CFD8")), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F5F7FA")),
                           ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story += [t, Spacer(1, 6), Paragraph(f"Amount in words: {_esc(inv.amount_in_words(b['total']))}", p),
              Paragraph("Seat and eBook prices include GST; printed books are exempt. Bookings are final — no refunds once paid.", p)]
    doc.build(story)
    return buf.getvalue()


# ---------------------------------------------------------- confirmation ---
@public_router.get("/booking/{bid}")
async def booking_view(bid: str, t: str = ""):
    if not _token_ok(bid, t):
        raise HTTPException(status_code=404, detail="Booking not found.")
    b = await db.workshop_bookings.find_one({"id": bid}, {"_id": 0})
    if not b:
        raise HTTPException(status_code=404, detail="Booking not found.")
    ws = await db.workshops.find_one({"id": b["workshop_id"]}, {"_id": 0})
    books = {x["key"]: x["title"] for x in (ws.get("addons") or {}).get("books") or []}
    paid, auto = b["status"] == "paid", ws.get("ereader_keys") or {}
    return {"number": b["number"], "status": b["status"], "seats": b["seats"], "tier": b["tier"]["name"], "total": b["total"], "whatsapp": wants_whatsapp(b),
            "workshop": {"title": ws.get("title"), "date": ws.get("date"), "time_text": ws.get("time_text"), "venue": ws.get("venue"),
                         "slug": ws.get("slug")},
            "attendees": [{"name": a["name"], "books": [books.get(k, k) for k in a.get("books") or []],
                           "codes": ({**({"free": None} if auto.get("free") and (ws.get("free_ebook") or {}).get("title") else {}), **{k: None for k in a.get("ebooks") or []},
                                      **(a.get("codes") or {})}) if paid else {},
                           "links": {k: x["url"] for k, x in (a.get("code_info") or {}).items() if paid and x.get("url") and (a.get("codes") or {}).get(k)}, "ebooks": a.get("ebooks") or []} for a in b["attendees"]]}


# ================================================================ admin ===
class WorkshopIn(BaseModel):
    slug: Optional[str] = None
    title: Optional[str] = None
    lead: Optional[str] = None
    date: Optional[str] = None
    time_text: Optional[str] = None
    venue: Optional[str] = None
    seats_text: Optional[str] = None
    capacity: Optional[int] = None
    max_per_booking: Optional[int] = None
    few_left: Optional[int] = None
    hold_minutes: Optional[int] = None
    seat_gst_rate: Optional[float] = None
    ebook_gst_rate: Optional[float] = None
    tax_split: Optional[str] = None
    tiers: Optional[list] = None
    addons: Optional[dict] = None
    free_ebook: Optional[dict] = None
    benefits: Optional[list] = None
    agenda: Optional[list] = None
    trainers: Optional[list] = None
    agenda_live: Optional[bool] = None
    # The updated_at the screen loaded: refused if somebody saved since (Speakers and Agenda tabs).
    base_updated_at: Optional[str] = None
    faqs: Optional[list] = None
    terms: Optional[str] = None
    consent_text: Optional[str] = None
    whatsapp_consent_text: Optional[str] = None
    partner_consent_text: Optional[str] = None
    layout: Optional[list] = None
    price_card: Optional[dict] = None
    agenda_soon: Optional[dict] = None
    speakers_head: Optional[dict] = None


def _txt(v, n=400) -> str:
    return str(v or "").strip()[:n]


def clean_update(body: dict, cur: dict) -> dict:
    """Validated fields for an admin save (raises 400 with a plain message)."""
    out: dict = {}
    for k, n in (("title", 200), ("lead", 600), ("time_text", 80), ("venue", 200), ("seats_text", 80), ("terms", 20000), ("consent_text", 600),
                 ("whatsapp_consent_text", 400), ("partner_consent_text", 400)):
        if body.get(k) is not None:
            out[k] = _txt(body[k], n)
    if body.get("slug") is not None:
        s = re.sub(r"[^a-z0-9-]+", "-", str(body["slug"]).lower()).strip("-")[:60]
        if not s:
            raise HTTPException(status_code=400, detail="Slug can't be empty.")
        out["slug"] = s
    if body.get("date") is not None:
        if not core._d(body["date"]):
            raise HTTPException(status_code=400, detail="Date as YYYY-MM-DD.")
        out["date"] = str(body["date"])[:10]
    for k, lo, hi in (("capacity", 1, 5000), ("max_per_booking", 1, 20), ("few_left", 0, 1000), ("hold_minutes", 5, 120)):
        if body.get(k) is not None:
            v = int(body[k])
            if not lo <= v <= hi:
                raise HTTPException(status_code=400, detail=f"{k.replace('_', ' ')} must be {lo}–{hi}.")
            out[k] = v
    if "capacity" in out and out["capacity"] < int(cur.get("seats_used") or 0):
        raise HTTPException(status_code=400, detail=f"{cur.get('seats_used')} seats are already booked or held — capacity can't go below that.")
    for k in ("seat_gst_rate", "ebook_gst_rate"):
        if body.get(k) is not None:
            out[k] = max(0.0, min(float(body[k]), 28.0))
    if body.get("tax_split") is not None:
        if body["tax_split"] not in ("auto", "igst", "cgst_sgst"):
            raise HTTPException(status_code=400, detail="Tax split: auto, igst or cgst_sgst.")
        out["tax_split"] = body["tax_split"]
    if body.get("tiers") is not None:
        tiers, keys = [], set()
        for t in body["tiers"][:10]:
            key = re.sub(r"[^a-z0-9_-]", "", str(t.get("key") or t.get("name") or "").lower())[:20] or uuid.uuid4().hex[:6]
            if key in keys:
                raise HTTPException(status_code=400, detail="Two seat types have the same key.")
            keys.add(key)
            s, e = t.get("start") or None, t.get("end") or None
            if (s and not core._d(s)) or (e and not core._d(e)) or (s and e and core._d(s) > core._d(e)):
                raise HTTPException(status_code=400, detail=f"Check the dates of {t.get('name')}.")
            price = int(t.get("price") or 0)
            p2, p3 = int(t.get("price2") or 0), int(t.get("price3") or 0)
            if min(price, p2, p3) < 0:
                raise HTTPException(status_code=400, detail="Prices can't be negative.")
            if price < 1:
                raise HTTPException(status_code=400, detail=f"{t.get('name') or 'Each seat type'} needs a price (Razorpay can't take ₹0).")
            # Group prices (per seat, every seat in the booking): 2 attendees -> price2,
            # 3 or more -> price3. 0 = none. Never above the single-seat price.
            if (p2 and p2 > price) or (p3 and p3 > (p2 or price)):
                raise HTTPException(status_code=400, detail=f"{t.get('name')}: group prices must go down — 1 seat ≥ 2 attendees ≥ 3+.")
            tiers.append({"key": key, "name": _txt(t.get("name"), 60) or key, "price": price, "price2": p2, "price3": p3,
                          "start": s, "end": e, "blurb": _txt(t.get("blurb"), 120)})
        out["tiers"] = tiers
    if body.get("addons") is not None:
        a = body["addons"]
        books = [{"key": _txt(x.get("key"), 10) or f"b{i + 1}", "book_id": _txt(x.get("book_id"), 64), "title": _txt(x.get("title"), 200),
                  "author": _txt(x.get("author"), 160), "price": max(0, int(x.get("price") or 0)),
                  # The struck "original" price (MRP). Display only — never charged; 0 = no strike.
                  "list_price": max(0, int(x.get("list_price") or 0))} for i, x in enumerate((a.get("books") or [])[:6])]
        bkeys = {x["key"] for x in books}
        ebooks = [{"key": _txt(x.get("key"), 10) or f"e{i + 1}", "for": _txt(x.get("for"), 10), "title": _txt(x.get("title"), 200),
                   "price": max(0, int(x.get("price") or 0)), "list_price": max(0, int(x.get("list_price") or 0))} for i, x in enumerate((a.get("ebooks") or [])[:6])]
        if any(e["for"] not in bkeys for e in ebooks):
            raise HTTPException(status_code=400, detail="Each eBook must belong to one of the print books.")
        out["addons"] = {"books": books, "ebooks": ebooks,
                         "books_bundle_price": int(a["books_bundle_price"]) if a.get("books_bundle_price") not in (None, "") else None,
                         "ebooks_bundle_price": int(a["ebooks_bundle_price"]) if a.get("ebooks_bundle_price") not in (None, "") else None}
    if body.get("speakers_head") is not None:
        out["speakers_head"] = {"title": _txt(body["speakers_head"].get("title"), 80), "text": _txt(body["speakers_head"].get("text"), 160)}
    if body.get("agenda_soon") is not None:
        out["agenda_soon"] = {"title": _txt(body["agenda_soon"].get("title"), 120), "text": _txt(body["agenda_soon"].get("text"), 400)}
    if body.get("price_card") is not None:
        out["price_card"] = core.clean_price_card(body["price_card"])
    if body.get("layout") is not None:
        out["layout"] = core.normalize_layout(body["layout"])
    if body.get("free_ebook") is not None:
        out["free_ebook"] = {"title": _txt(body["free_ebook"].get("title"), 200), "code": _txt(body["free_ebook"].get("code"), 64)}
    people = cur.get("trainers")
    if body.get("trainers") is not None:
        people, why = core.clean_speakers(body["trainers"])
        if why:
            raise HTTPException(status_code=400, detail=why)
        out["trainers"] = people
    if body.get("agenda") is not None:
        out["agenda"], why = core.clean_agenda(body["agenda"], people)
        if why:
            raise HTTPException(status_code=400, detail=why)
    if body.get("agenda_live") is not None:
        out["agenda_live"] = bool(body["agenda_live"])
        if out["agenda_live"] and not core.real_agenda(out.get("agenda", cur.get("agenda"))):
            raise HTTPException(status_code=400, detail="Add at least one session before showing the agenda.")
    elif "agenda" in out and not out["agenda"]:
        out["agenda_live"] = False   # the last session was removed
    shapes = {"benefits": ("title", "text", "badge"), "faqs": ("q", "a")}
    for k, fields in shapes.items():
        if body.get(k) is not None:
            out[k] = [{f: _txt(x.get(f), 1500 if f in ("text", "a") else 400) for f in fields} for x in body[k][:30] if isinstance(x, dict)]
    return out


async def _get(wid: str) -> dict:
    ws = await db.workshops.find_one({"id": wid}, {"_id": 0})
    if not ws:
        raise HTTPException(status_code=404, detail="Workshop not found.")
    return ws


@admin_router.get("")
async def adm_list():
    await release_expired()
    rows = await db.workshops.find({}, {"_id": 0}).sort("date", -1).to_list(200)
    for w in rows:
        w["paid_bookings"] = await db.workshop_bookings.count_documents({"workshop_id": w["id"], "status": "paid"})
        # A list comprehension, not sum(... async for ...): that would be an async
        # generator, which sum() can't iterate (TypeError -> 500 -> "Network Error").
        w["seats_paid"] = sum([int(b["seats"]) async for b in db.workshop_bookings.find({"workshop_id": w["id"], "status": "paid"}, {"_id": 0, "seats": 1})])
        w["ebooks_waiting"] = await workshop_ebooks.attention(w["id"], w) if w["paid_bookings"] else 0
    return {"rows": rows}


class CreateIn(BaseModel):
    from_template: bool = True
    copy_from: str = ""   # another workshop's id: its content, none of its bookings or codes


@admin_router.post("")
async def adm_create(body: CreateIn, user: dict = Depends(require_admin)):
    # The template's sample speakers and sessions are not copied: they have tabs of their own.
    base = {**copy.deepcopy(core.DEFAULT_WORKSHOP), "agenda": [], "trainers": []} if body.from_template else {"title": "New workshop", "tiers": [], "addons": {"books": [], "ebooks": []}}
    if body.copy_from:
        src = await _get(body.copy_from)
        base = {k: copy.deepcopy(v) for k, v in src.items() if k in WorkshopIn.__annotations__ and k != "base_updated_at"}
        # Last time's people and timings are kept to edit, but nobody has said yes to the new date.
        base.update(title=f"{src.get('title')} (copy)"[:200], agenda_live=False, trainers=[{**p, "status": "tentative"} for p in base.get("trainers") or []])
    slug = base.get("slug") or "workshop"
    while await db.workshops.find_one({"slug": slug}, {"_id": 1}):
        slug = f"{base.get('slug') or 'workshop'}-{uuid.uuid4().hex[:4]}"
    doc = {**base, "id": uuid.uuid4().hex, "slug": slug, "published": False, "seats_used": 0, "created_at": _now().isoformat(),
           "created_by": user.get("email", "")}
    await db.workshops.insert_one(dict(doc))
    await audit_log(db, "WORKSHOP_CREATED", email=user.get("email", ""), role=user.get("role", ""), meta={"id": doc["id"], "slug": slug})
    return doc


@admin_router.get("/template/defaults")
async def adm_template():
    """The template's current text, so an existing draft can pull in copy written
    after it was created (Details → "Use template text"). Two path segments, so
    it never collides with GET /{wid}."""
    return copy.deepcopy(core.DEFAULT_WORKSHOP)


@admin_router.get("/{wid}")
async def adm_get(wid: str):
    await release_expired(wid)
    return await _get(wid)


@admin_router.put("/{wid}")
async def adm_update(wid: str, body: WorkshopIn, user: dict = Depends(require_admin)):
    cur = await _get(wid)
    if body.base_updated_at is not None and (cur.get("updated_at") or "") != body.base_updated_at:
        raise HTTPException(status_code=409, detail="This workshop was changed by someone else after you opened it. Press Reload, then make your change again.")
    upd = clean_update(body.model_dump(exclude_none=True), cur)
    if "slug" in upd and await db.workshops.find_one({"slug": upd["slug"], "id": {"$ne": wid}}, {"_id": 1}):
        raise HTTPException(status_code=400, detail="Another workshop already uses that slug.")
    upd["updated_at"] = _now().isoformat()
    await db.workshops.update_one({"id": wid}, {"$set": upd})
    await audit_log(db, "WORKSHOP_UPDATED", email=user.get("email", ""), role=user.get("role", ""), meta={"id": wid, "fields": sorted(upd)})
    return await _get(wid)


class PublishIn(BaseModel):
    on: bool


@admin_router.post("/{wid}/publish")
async def adm_publish(wid: str, body: PublishIn, user: dict = Depends(require_superadmin)):
    """Super admins only: making it visible starts real sales."""
    ws = await _get(wid)
    if body.on:
        if not ws.get("tiers"):
            raise HTTPException(status_code=400, detail="Add at least one seat type first.")
        if await db.workshops.find_one({"published": True, "id": {"$ne": wid}}, {"_id": 1}):
            raise HTTPException(status_code=400, detail="Another workshop is already live on /academy — hide it first.")
    await db.workshops.update_one({"id": wid}, {"$set": {"published": body.on, "published_at": _now().isoformat() if body.on else None}})
    await audit_log(db, "WORKSHOP_PUBLISHED" if body.on else "WORKSHOP_HIDDEN", email=user.get("email", ""), role=user.get("role", ""), meta={"id": wid})
    return {"published": body.on}


@admin_router.delete("/{wid}")
async def adm_delete(wid: str, user: dict = Depends(require_admin)):
    ws = await _get(wid)
    if await db.workshop_bookings.count_documents({"workshop_id": wid, "status": "paid"}):
        raise HTTPException(status_code=400, detail="This workshop has paid bookings — hide it instead of deleting.")
    if ws.get("published"):
        raise HTTPException(status_code=400, detail="Hide it first.")
    await db.workshops.delete_one({"id": wid})
    await db.workshop_codes.delete_many({"workshop_id": wid, "booking_id": None})
    await audit_log(db, "WORKSHOP_DELETED", email=user.get("email", ""), role=user.get("role", ""), meta={"id": wid, "title": ws.get("title")})
    return {"ok": True}


@admin_router.get("/{wid}/preview")
async def adm_preview(wid: str):
    await release_expired(wid)
    return {"workshop": public_view(await _get(wid), preview=True, drafts=True)}


@admin_router.post("/{wid}/quote")
async def adm_quote(wid: str, body: BookIn):
    """The preview page's price breakup (works while hidden; never books)."""
    ws = await _get(wid)
    q, why = core.quote(ws, core.today_ist(), _attendees(body), body.billing.model_dump())
    if why:
        raise HTTPException(status_code=400, detail=why)
    return q


# ------------------------------------------------------- preview test tools ---
# From the preview page (/academy?preview=<id>): see exactly what a booking sends,
# without a payment and without touching seats, codes, invoice numbers or the
# bookings list. Everything goes ONLY to the address the admin types, marked TEST.
def wants_whatsapp(b: dict, a: Optional[dict] = None) -> bool:
    """Did this booking tick the WhatsApp box? Bookings made before the three
    boxes (Dec 2026) agreed to one combined text that included the group.
    `a`: an attendee who took over a colleague's seat ticked nothing."""
    if a and a.get("swapped_at"):
        return False
    c = b.get("consents")
    return True if c is None else bool(c.get("whatsapp"))


class TestIn(BaseModel):
    to: str = ""
    attendees: List[AttendeeIn] = []
    billing: BillingIn = BillingIn()


def _test_booking(ws: dict, body) -> tuple:
    """A paid-looking booking built from the preview form — or, if the form isn't
    filled in, one sample attendee with every book and eBook ticked."""
    q, why = core.quote(ws, core.today_ist(), _attendees(body), body.billing.model_dump()) if body.attendees else (None, "empty")
    used = "form"
    if why:
        addons = ws.get("addons") or {}
        sample = {"name": "Test Attendee", "email": body.to, "whatsapp": "+919999999999", "org": "Oakbridge (test)",
                  "address": {"line": "934, Tower B3, Spaze iTech Park, Sector 49", "city": "Gurugram", "state": "Haryana", "pin": "122018"},
                  "books": [x["key"] for x in addons.get("books") or []], "ebooks": [x["key"] for x in addons.get("ebooks") or []]}
        q, why2 = core.quote(ws, core.today_ist(), [sample], {})
        if why2:
            raise HTTPException(status_code=400, detail=why2)
        used = "sample"
    free = (ws.get("free_ebook") or {}).get("title")
    for a in q["attendees"]:
        a["codes"] = {**({"free": "TEST-FREE-CODE"} if free else {}), **{k: f"TEST-{k.upper()}-CODE" for k in a.get("ebooks") or []}}
    now = _now()
    b = {"id": "test", "number": f"TEST-{core.booking_number(now, uuid.uuid4().hex)}", "status": "paid", "test": True, "seats": q["seats"],
         "tier": q["tier"], "attendees": q["attendees"], "billing": q["billing"], "total": q["total"], "tax_split": q["tax_split"],
         "invoice_no": "TEST", "paid_at": now.isoformat()}
    return b, used


@admin_router.post("/{wid}/test-email")
async def adm_test_email(wid: str, body: TestIn, user: dict = Depends(require_admin)):
    from emailer import send_email
    to = body.to.strip()
    if not core.EMAIL_RE.match(to):
        raise HTTPException(status_code=400, detail="Enter the email address to send the test to.")
    ws = await _get(wid)
    b, used = _test_booking(ws, body)
    pdf = build_invoice_pdf(ws, b)
    sent = 0
    for i, a in enumerate(b["attendees"]):
        att = [("Invoice-TEST.pdf", pdf)] if i == 0 else None
        sent += bool(await send_email(to=to, subject=f"[TEST — attendee {i + 1}: {a['name']}] You're booked: {ws.get('title')}",
                                      html=_attendee_html(ws, b, a, i), attachments=att))
    subject, html = _team_email(b, [])
    sent += bool(await send_email(to=to, subject=f"[TEST — team alert] {subject}", html=html))
    await audit_log(db, "WORKSHOP_TEST_EMAIL", email=user.get("email", ""), role=user.get("role", ""), meta={"id": wid, "to": to, "used": used})
    return {"sent": sent, "expected": len(b["attendees"]) + 1, "used": used, "total": b["total"], "tax_split": b["tax_split"]}


@admin_router.post("/{wid}/test-invoice")
async def adm_test_invoice(wid: str, body: TestIn):
    ws = await _get(wid)
    if not body.to:
        body.to = "test@oakbridge.in"
    b, _ = _test_booking(ws, body)
    return Response(content=build_invoice_pdf(ws, b), media_type="application/pdf",
                    headers={"Content-Disposition": 'inline; filename="Invoice-TEST.pdf"'})


# ------------------------------------------------------------- codes (admin) ---
class CodesIn(BaseModel):
    ebook_key: str
    text: str


@admin_router.get("/{wid}/codes")
async def adm_codes(wid: str):
    ws = await _get(wid)
    out = []
    for e in (ws.get("addons") or {}).get("ebooks") or []:
        rows = await db.workshop_codes.find({"workshop_id": wid, "ebook_key": e["key"]}, {"_id": 0}).sort("added_at", 1).to_list(5000)
        out.append({"ebook_key": e["key"], "title": e["title"], "auto": bool((ws.get("ereader_keys") or {}).get(e["key"])), "total": len(rows), "left": sum(1 for r in rows if not r.get("booking_id")),
                    "codes": rows})
    waiting = 0
    async for b in db.workshop_bookings.find({"workshop_id": wid, "status": "paid"}, {"_id": 0, "attendees": 1}):
        waiting += sum(1 for a in b["attendees"] if _code_waiting(a, None if (ws.get("ereader_keys") or {}).get("free") else (ws.get("free_ebook") or {}).get("code")))
    return {"lists": out, "free_code": (ws.get("free_ebook") or {}).get("code") or "", "waiting": waiting}


@admin_router.post("/{wid}/codes")
async def adm_codes_add(wid: str, body: CodesIn, user: dict = Depends(require_admin)):
    ws = await _get(wid)
    if body.ebook_key not in {e["key"] for e in (ws.get("addons") or {}).get("ebooks") or []}:
        raise HTTPException(status_code=400, detail="Unknown eBook.")
    codes = core.parse_codes(body.text)
    if not codes:
        raise HTTPException(status_code=400, detail="No codes found — paste one code per line.")
    existing = {r["code"] async for r in db.workshop_codes.find({"workshop_id": wid, "code": {"$in": codes}}, {"_id": 0, "code": 1})}
    new = [c for c in codes if c not in existing]
    now = _now().isoformat()
    for c in new:
        await db.workshop_codes.insert_one({"id": uuid.uuid4().hex, "workshop_id": wid, "ebook_key": body.ebook_key, "code": c,
                                            "booking_id": None, "added_at": now, "added_by": user.get("email", "")})
    await audit_log(db, "WORKSHOP_CODES_ADDED", email=user.get("email", ""), role=user.get("role", ""),
                    meta={"id": wid, "ebook": body.ebook_key, "added": len(new), "duplicates": len(codes) - len(new)})
    return {"added": len(new), "duplicates": len(codes) - len(new)}


@admin_router.delete("/{wid}/codes/{cid}")
async def adm_codes_delete(wid: str, cid: str, user: dict = Depends(require_admin)):
    r = await db.workshop_codes.delete_one({"id": cid, "workshop_id": wid, "booking_id": None})
    if not r.deleted_count:
        raise HTTPException(status_code=400, detail="Only an unused code can be removed.")
    return {"ok": True}


@admin_router.post("/{wid}/codes/send-pending")
async def adm_codes_send_pending(wid: str, user: dict = Depends(require_admin)):
    """After uploading more codes: give them to paid attendees still waiting,
    and email just those attendees."""
    fixed = 0
    ws = await _get(wid)
    free_code = None if (ws.get("ereader_keys") or {}).get("free") else (ws.get("free_ebook") or {}).get("code")
    async for b in db.workshop_bookings.find({"workshop_id": wid, "status": "paid"}, {"_id": 0, "id": 1, "attendees": 1}):
        waiting = [i for i, a in enumerate(b["attendees"]) if _code_waiting(a, free_code)]
        if not waiting:
            continue
        await _assign_codes(b["id"])
        nb = await db.workshop_bookings.find_one({"id": b["id"]}, {"_id": 0, "attendees": 1})
        for i in waiting:
            if all(v for v in (nb["attendees"][i].get("codes") or {}).values()):
                await send_confirmations(b["id"], only=i)
                fixed += 1
    await audit_log(db, "WORKSHOP_CODES_SENT", email=user.get("email", ""), role=user.get("role", ""), meta={"id": wid, "attendees": fixed})
    return {"sent": fixed}


def _code_waiting(a: dict, free_code) -> bool:
    """A paid attendee still owed a code: a paid-eBook list ran out, or the free
    eBook's shared code was set only after they booked (Dec 2026 — that one used
    to be missed for good)."""
    codes = a.get("codes") or {}
    return any(v is None for v in codes.values()) or bool(free_code and not codes.get("free"))


# ---------------------------------------------------------- bookings (admin) ---
@admin_router.get("/{wid}/bookings")
async def adm_bookings(wid: str, q: str = "", status: str = "paid"):
    await release_expired(wid)
    flt: dict = {"workshop_id": wid}
    if status in ("paid", "pending", "expired", "failed", "cancelled"):
        flt["status"] = status
    if q.strip():
        rx = {"$regex": re.escape(q.strip()[:80]), "$options": "i"}
        flt["$or"] = [{"number": rx}, {"attendees.name": rx}, {"attendees.email": rx}, {"attendees.whatsapp": rx}, {"billing.name": rx}]
    rows = await db.workshop_bookings.find(flt, {"_id": 0}).sort("created_at", -1).to_list(1000)
    ws = await _get(wid)
    paid = [r async for r in db.workshop_bookings.find({"workshop_id": wid, "status": "paid"}, {"_id": 0, "seats": 1, "total": 1, "tier": 1, "attendees": 1})]
    return {"rows": rows, "summary": {
        "seats_paid": sum(int(r["seats"]) for r in paid), "revenue": round(sum(float(r["total"]) for r in paid), 2),
        "seats_used": ws.get("seats_used", 0), "capacity": ws.get("capacity"),
        "by_tier": {t: sum(int(r["seats"]) for r in paid if r["tier"]["key"] == t) for t in {r["tier"]["key"] for r in paid}},
        "books": {k: sum(1 for r in paid for a in r["attendees"] if k in (a.get("books") or [])) for k in
                  [b["key"] for b in (ws.get("addons") or {}).get("books") or []]},
        "ebooks": {k: sum(1 for r in paid for a in r["attendees"] if k in (a.get("ebooks") or [])) for k in
                   [e["key"] for e in (ws.get("addons") or {}).get("ebooks") or []]},
        "checked_in": sum(1 for r in paid for a in r["attendees"] if a.get("checked_in_at"))}}


@admin_router.post("/{wid}/bookings/{bid}/resend")
async def adm_resend(wid: str, bid: str, user: dict = Depends(require_admin)):
    b = await db.workshop_bookings.find_one({"id": bid, "workshop_id": wid, "status": "paid"}, {"_id": 0, "number": 1})
    if not b:
        raise HTTPException(status_code=404, detail="Paid booking not found.")
    n = await send_confirmations(bid)
    await audit_log(db, "WORKSHOP_BOOKING_RESENT", email=user.get("email", ""), role=user.get("role", ""), meta={"booking": b["number"]})
    return {"sent": n}


class AttendeeEdit(BaseModel):
    attendee: int
    name: str = ""
    email: str = ""
    whatsapp: str = ""
    org: str = ""
    replace: bool = False   # not a correction: a colleague comes instead


@admin_router.put("/{wid}/bookings/{bid}/attendee")
async def adm_edit_attendee(wid: str, bid: str, body: AttendeeEdit, user: dict = Depends(require_admin)):
    """Correct an attendee's name (it goes on the certificate), email, WhatsApp or
    organisation. Not the state, billing name, GSTIN or price: those are on a GST
    invoice that has already been issued.

    replace (31 Dec 2026): somebody else takes the seat, free, as the terms allow.
    They get their own confirmation. They never ticked the optional boxes, so the
    WhatsApp group and the partners' list no longer include this seat."""
    b = await db.workshop_bookings.find_one({"id": bid, "workshop_id": wid, "status": "paid"}, {"_id": 0, "attendees": 1, "number": 1})
    if not b or not 0 <= body.attendee < len(b["attendees"]):
        raise HTTPException(status_code=404, detail="Attendee not found.")
    old = b["attendees"][body.attendee]
    c, why = core.clean_attendee({"name": body.name, "email": body.email, "whatsapp": body.whatsapp, "org": body.org, "address": {"state": "Delhi", "pin": "110001"}})
    if why:
        raise HTTPException(status_code=400, detail=why)
    if any(i != body.attendee and str(a.get("email") or "").lower() == c["email"].lower() for i, a in enumerate(b["attendees"])):
        raise HTTPException(status_code=400, detail="Another attendee in this booking already has that email.")
    if body.replace:
        if old.get("checked_in_at"):
            raise HTTPException(status_code=400, detail="This attendee is already checked in, so the seat can't pass to somebody else.")
        if c["email"].lower() == str(old.get("email") or "").lower() or c["name"].lower() == str(old.get("name") or "").lower():
            raise HTTPException(status_code=400, detail="Enter the colleague's own name and email. To correct the same person's details, untick “A colleague is coming instead”.")
    new = {k: c[k] for k in ("name", "email", "whatsapp", "org")}
    changed = [k for k, v in new.items() if v != (old.get(k) or "")]
    if changed:
        upd = {k: new[k] for k in changed}
        if body.replace:
            upd.update(swapped_at=_now().isoformat(), swapped_from=old.get("name") or "", swapped_by=user.get("email", ""))
        await db.workshop_bookings.update_one({"id": bid}, {"$set": {f"attendees.{body.attendee}.{k}": v for k, v in upd.items()}})
        await audit_log(db, "WORKSHOP_ATTENDEE_REPLACED" if body.replace else "WORKSHOP_ATTENDEE_EDITED", email=user.get("email", ""), role=user.get("role", ""),
                        meta={"booking": b["number"], "attendee": body.attendee + 1, "fields": ", ".join(changed)})
    new_codes = False
    if "email" in changed and str(old.get("email") or "").lower() != new["email"].lower():
        try:   # their eBook codes only work for the old address
            new_codes = await workshop_ebooks.on_email_changed(bid, body.attendee, old)
        except Exception:  # noqa: BLE001 — the correction itself is saved
            log.exception("workshop: eBook codes not moved for %s", b["number"])
    emailed = False
    if body.replace:
        try:
            emailed = bool(await send_confirmations(bid, only=body.attendee))
        except Exception:  # noqa: BLE001 — the seat has moved; "Resend confirmation" is there
            log.exception("workshop: confirmation to the replacement failed for %s", b["number"])
    return {"ok": True, "changed": changed, "new_codes": new_codes, "emailed": emailed}


class CheckinIn(BaseModel):
    attendee: int
    on: bool = True


@admin_router.post("/{wid}/bookings/{bid}/checkin")
async def adm_checkin(wid: str, bid: str, body: CheckinIn, user: dict = Depends(require_admin)):
    b = await db.workshop_bookings.find_one({"id": bid, "workshop_id": wid, "status": "paid"}, {"_id": 0, "attendees": 1})
    if not b or not 0 <= body.attendee < len(b["attendees"]):
        raise HTTPException(status_code=404, detail="Attendee not found.")
    await db.workshop_bookings.update_one({"id": bid}, {"$set": {f"attendees.{body.attendee}.checked_in_at": _now().isoformat() if body.on else None,
                                                                 f"attendees.{body.attendee}.checked_in_by": user.get("email", "") if body.on else None}})
    return {"ok": True}


class CancelIn(BaseModel):
    reason: str = ""


@admin_router.post("/{wid}/bookings/{bid}/cancel")
async def adm_cancel(wid: str, bid: str, body: CancelIn, user: dict = Depends(require_superadmin)):
    """Super admins only. Frees the seats. Does NOT refund — that's done in
    Razorpay, by hand, if ever (the policy is no refunds)."""
    b = await db.workshop_bookings.find_one({"id": bid, "workshop_id": wid}, {"_id": 0})
    if not b:
        raise HTTPException(status_code=404, detail="Booking not found.")
    r = await db.workshop_bookings.update_one({"id": bid, "status": {"$in": ["paid", "pending"]}},
                                              {"$set": {"status": "cancelled", "cancelled_at": _now().isoformat(), "cancelled_by": user.get("email", ""),
                                                        "cancel_reason": _txt(body.reason, 300), "was": b["status"]}})
    if not r.modified_count:
        raise HTTPException(status_code=400, detail="Only a paid or pending booking can be cancelled.")
    await db.workshops.update_one({"id": wid}, {"$inc": {"seats_used": -int(b["seats"])}})
    await audit_log(db, "WORKSHOP_BOOKING_CANCELLED", email=user.get("email", ""), role=user.get("role", ""),
                    meta={"booking": b["number"], "was": b["status"], "reason": _txt(body.reason, 300)})
    try:
        await workshop_ebooks.on_booking_cancelled(bid)
    except Exception:  # noqa: BLE001
        log.exception("workshop: eBook codes not cancelled for %s", b["number"])
    return {"ok": True}


@admin_router.post("/{wid}/bookings/{bid}/check-payment")
async def adm_check_payment(wid: str, bid: str, user: dict = Depends(require_admin)):
    """Ask Razorpay directly (if a webhook was missed)."""
    b = await db.workshop_bookings.find_one({"id": bid, "workshop_id": wid}, {"_id": 0})
    if not b or not b.get("rzp_order_id"):
        raise HTTPException(status_code=404, detail="No payment started for this booking.")
    items = []
    for oid in b.get("rzp_order_ids") or [b["rzp_order_id"]]:
        got = await _rzp()._fetch_order_payments(oid)
        if got is None:
            raise HTTPException(status_code=502, detail="Couldn't reach Razorpay — try again.")
        items += got
    cap = next((p for p in items if p.get("status") == "captured"), None)
    if not cap:
        return {"paid": False, "attempts": len(items)}
    await settle(b, cap.get("id"), cap.get("amount"), "admin-check", "captured")
    return {"paid": True}


@admin_router.get("/{wid}/bookings/{bid}/invoice.pdf")
async def adm_invoice(wid: str, bid: str):
    b = await db.workshop_bookings.find_one({"id": bid, "workshop_id": wid, "status": "paid"}, {"_id": 0})
    if not b:
        raise HTTPException(status_code=404, detail="Paid booking not found.")
    pdf = build_invoice_pdf(await _get(wid), b)
    return Response(content=pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="Invoice-{str(b.get("invoice_no") or b["number"]).replace("/", "-")}.pdf"'})


@admin_router.get("/{wid}/export/{kind}.csv")
async def adm_export(wid: str, kind: str, user: dict = Depends(require_admin)):
    from csv_export import csv_response
    ws = await _get(wid)
    books = {b["key"]: b["title"] for b in (ws.get("addons") or {}).get("books") or []}
    ebooks = {e["key"]: e["title"] for e in (ws.get("addons") or {}).get("ebooks") or []}
    rows = []
    async for b in db.workshop_bookings.find({"workshop_id": wid, "status": "paid"}, {"_id": 0}).sort("paid_at", 1):
        for a in b["attendees"]:
            if kind == "whatsapp":
                if wants_whatsapp(b, a):   # only people who ticked the WhatsApp box
                    rows.append([a["name"], a["whatsapp"]])
            elif kind == "partners":
                if (b.get("consents") or {}).get("partners") and not a.get("swapped_at"):   # only people who ticked "share with partners"
                    rows.append([a["name"], a.get("org") or "", a["email"], str((b.get("consents") or {}).get("at") or "")[:16]])
            elif kind == "handover":
                if a.get("books"):
                    rows.append([b["number"], a["name"], "; ".join(books.get(k, k) for k in a["books"]), "yes" if a.get("checked_in_at") else ""])
            else:
                ad = a.get("address") or {}
                rows.append([b["number"], b.get("invoice_no") or "", b["tier"]["name"], a["name"], a["email"], a["whatsapp"], a.get("org") or "",
                             ad.get("line", ""), ad.get("city", ""), ad.get("state", ""), ad.get("pin", ""),
                             "; ".join(books.get(k, k) for k in a.get("books") or []), "; ".join(ebooks.get(k, k) for k in a.get("ebooks") or []),
                             "; ".join(f"{k}={v}" for k, v in (a.get("codes") or {}).items() if v), b["billing"]["name"], b["billing"].get("gstin") or "",
                             str(b.get("paid_at") or "")[:16], "yes" if a.get("checked_in_at") else "",
                             "yes" if wants_whatsapp(b, a) else "no", "yes" if (b.get("consents") or {}).get("partners") and not a.get("swapped_at") else "no"])
    heads = {"whatsapp": ["Name", "WhatsApp"], "handover": ["Booking", "Attendee", "Books to hand over", "Checked in"],
             "partners": ["Name", "Designation / organisation", "Email", "Consent given at"]}.get(
        kind, ["Booking", "Invoice", "Seat type", "Name", "Email", "WhatsApp", "Organisation", "Address", "City", "State", "PIN", "Books", "eBooks", "Codes", "Billed to", "GSTIN",
               "Paid at", "Checked in", "WhatsApp group", "Share with partners"])
    await audit_log(db, "WORKSHOP_EXPORT", email=user.get("email", ""), role=user.get("role", ""), meta={"id": wid, "kind": kind, "rows": len(rows)})
    return csv_response(f"workshop-{ws.get('slug')}-{kind}.csv", heads, rows)
