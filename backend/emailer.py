"""
Transactional email helpers for Oakbridge Publishing (powered by Resend).

Use cases:
- Order-paid receipt (after Razorpay verification)
- Waitlist welcome emails (Digital Solutions / Academy)
- Admin notifications (low stock, new submissions)

Design notes:
- All sends are non-blocking — wrapped in `asyncio.to_thread`
- Failures are logged but never raise — email is best-effort, never blocks a paid order
"""

from __future__ import annotations

import asyncio
import html as _html  # module-level: several renderers escape author-supplied text
import logging
import os
import re
from typing import Optional

import resend

logger = logging.getLogger(__name__)

RESEND_API_KEY = os.environ.get("RESEND_API_KEY")
SENDER_EMAIL = os.environ.get("SENDER_EMAIL", "onboarding@resend.dev")
SENDER_NAME = os.environ.get("SENDER_NAME", "Oakbridge Publishing")

if RESEND_API_KEY:
    resend.api_key = RESEND_API_KEY
else:
    logger.warning("RESEND_API_KEY not configured — emails will be skipped")


def _from_field() -> str:
    return f"{SENDER_NAME} <{SENDER_EMAIL}>" if SENDER_NAME else SENDER_EMAIL


def _recipients(to) -> list:
    """Normalise a recipient into a clean list.

    Accepts a single address, a comma/semicolon-separated string, or a list — so
    env vars like ADMIN_NOTIFY_EMAIL can name several inboxes
    ("info@oakbridge.in,orders@oakbridge.in") with no code change.
    """
    if not to:
        return []
    items = to if isinstance(to, (list, tuple, set)) else re.split(r"[,;]", str(to))
    seen, out = set(), []
    for raw in items:
        addr = str(raw).strip()
        key = addr.lower()
        if addr and key not in seen:
            seen.add(key)
            out.append(addr)
    return out


async def send_email(
    to,
    subject: str,
    html: str,
    reply_to: Optional[str] = None,
    attachments: Optional[list] = None,
    headers: Optional[dict] = None,
    kind: Optional[str] = None,
    ctx: Optional[dict] = None,
) -> bool:
    """Send a transactional email. Returns True on success, False on failure. Never raises.

    `kind` names a CUSTOMER email (email_manager.KINDS). With it, the email goes
    through Admin → Email Manager first: it may be switched off there, its
    subject overridden, the signed personal note added, our links utm-tagged
    and Reply-To pointed at the inbox a person reads. Internal alerts pass no
    kind and are untouched. Any failure in that layer falls back to sending the
    plain email — a settings problem must never cost a customer their receipt.

    `to` may be one address, a comma-separated string, or a list — every
    recipient receives the same message.

    `attachments` is a list of (filename, bytes) tuples; each is base64-encoded
    for Resend.
    """
    em = None
    if kind:
        try:
            import email_manager as em
            cfg = await em.get_config()
            if not em.enabled(kind, cfg):
                await em.log_send(kind, to, subject, "skipped")
                return False
            subject = em.subject_for(kind, subject, ctx or {}, cfg)
            html = em.personalise(html, kind, ctx or {}, cfg)
            if not reply_to and cfg.get("reply_to"):
                reply_to = cfg["reply_to"]
        except Exception:  # noqa: BLE001
            logger.exception("Email Manager layer failed for kind=%s — sending the plain email", kind)
    ok = await _deliver(to, subject, html, reply_to, attachments, headers)
    if em is not None:
        await em.log_send(kind, to, subject, "sent" if ok else "failed")
    return ok


async def _deliver(to, subject: str, html: str, reply_to, attachments, headers) -> bool:
    if not RESEND_API_KEY:
        logger.warning("Skipping email — RESEND_API_KEY not set (to=%s, subject=%r)", to, subject)
        return False

    rcpts = _recipients(to)
    if not rcpts:
        logger.warning("Skipping email — no recipient (subject=%r)", subject)
        return False

    params: dict = {
        "from": _from_field(),
        "to": rcpts,
        "subject": subject,
        "html": html,
    }
    if reply_to:
        params["reply_to"] = reply_to
    if headers:
        # List-Unsubscribe lives here. Gmail and Yahoo require bulk senders to
        # offer one-click unsubscribe, and honouring it protects the reputation
        # that order receipts also depend on.
        params["headers"] = headers
    if attachments:
        import base64

        params["attachments"] = [
            {"filename": fn, "content": base64.b64encode(data).decode("ascii")}
            for fn, data in attachments
            if data
        ]

    try:
        result = await asyncio.to_thread(resend.Emails.send, params)
        logger.info("Email sent to=%s id=%s subject=%r", to, result.get("id"), subject)
        return True
    except Exception as e:  # noqa: BLE001
        logger.exception("Failed to send email to=%s subject=%r: %s", to, subject, e)
        return False


# ====== Templates ======

BRAND_NAVY = "#002B5C"
BRAND_RED = "#CC0033"
BRAND_AMBER = "#F59E0B"
BRAND_GREY = "#4B5563"


def _money(value) -> str:
    try:
        return "₹" + f"{float(value):,.0f}"
    except (TypeError, ValueError):
        return str(value)


def _order_items_rows(items: list) -> str:
    rows = []
    for it in items or []:
        title = (it.get("title") or "Untitled").replace("<", "&lt;").replace(">", "&gt;")
        qty = it.get("quantity", 1)
        line_total = float(it.get("price", 0)) * float(qty)
        rows.append(
            f"""
            <tr>
                <td style="padding:14px 0;border-bottom:1px solid #E5E7EB;color:{BRAND_NAVY};font-size:14px;">
                    {title}
                    <div style="color:{BRAND_GREY};font-size:12px;margin-top:2px;">Qty {qty}</div>
                </td>
                <td style="padding:14px 0;border-bottom:1px solid #E5E7EB;color:{BRAND_NAVY};font-size:14px;text-align:right;white-space:nowrap;">
                    {_money(line_total)}
                </td>
            </tr>
            """
        )
    return "".join(rows)


def _pod_day(s: str) -> str:
    try:
        from datetime import date as _d
        return _d.fromisoformat(str(s)[:10]).strftime("%a %d %b").replace(" 0", " ")
    except ValueError:
        return str(s or "")


def _pod_receipt_note(order: dict) -> str:
    """'What happens next' for an order with a print-on-demand book: printed
    for them, the whole order ships together, dispatch dates (pod_core.py)."""
    if not order.get("pod") or not order.get("dispatch_to"):
        return ""
    import html as _h
    titles = {i.get("book_id"): i.get("title", "") for i in order.get("items") or []}
    names = ", ".join(_h.escape(titles.get(b, "")) for b in order.get("pod_items") or [] if titles.get(b)) or "your book"
    return f"""
      <tr><td style="padding:24px 36px 0;">
        <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="background-color:#FFFBF2;">
          <tr>
            <td width="3" style="width:3px;background-color:{BRAND_AMBER};font-size:0;line-height:0;">&nbsp;</td>
            <td style="padding:18px 20px;">
              <div style="font-family:monospace;text-transform:uppercase;letter-spacing:1.5px;font-size:10px;color:#8A6A12;">Printed on demand for you</div>
              <p style="margin:9px 0 0;font-size:15px;line-height:1.65;color:{BRAND_GREY};">
                <strong style="color:{BRAND_NAVY};">{names}</strong> is being printed specially for this order.
                Since your order includes a print-on-demand book, everything will be shipped and delivered together.
                Expected dispatch: <strong style="color:{BRAND_NAVY};">{_pod_day(order.get('dispatch_from'))} &ndash; {_pod_day(order.get('dispatch_to'))}</strong>
                (5&ndash;7 working days). Your tracking number (AWB) will arrive at this email address once it ships.
              </p>
            </td>
          </tr>
        </table>
      </td></tr>"""


def asterisk_row(order: dict, lead: str = "Questions about this order?") -> str:
    """The "Ask Asterisk about this order" block (Dec 2026) for order emails.

    The button opens the website with Asterisk, our in-house AI assistant,
    already open and THIS order loaded — the link carries a token only this
    email has (chat_log.order_token), so it works without signing in but can't
    be used to look up anyone else's order. Never raises: no block is better
    than a broken receipt."""
    try:
        from chat_log import order_token
        import urllib.parse as _u
        num, oid = order.get("order_number") or "", order.get("id") or ""
        if not (num and oid):
            return ""
        site = (os.environ.get("SITE_URL") or "https://www.oakbridge.in").rstrip("/")
        url = f"{site}/?asterisk=1&order={_u.quote(num)}&ot={order_token(oid)}"
        return f"""
      <tr><td style="padding:24px 36px 0;">
        <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="background-color:#F0F5FF;border:1px solid #D6E4F5;">
          <tr><td style="padding:18px 20px;">
            <div style="font-family:monospace;text-transform:uppercase;letter-spacing:1.5px;font-size:10px;color:#0B4A8B;">&#10033; Asterisk &middot; our AI assistant</div>
            <p style="margin:8px 0 0;font-size:15px;line-height:1.6;color:{BRAND_NAVY};"><strong>{lead}</strong> Ask Asterisk &mdash; built and trained
              in-house for Oakbridge. It can see this order's status and answer straight away, any time of day.</p>
            <a href="{url}" style="display:inline-block;margin-top:12px;background:{BRAND_NAVY};color:#FFFFFF;padding:12px 20px;text-decoration:none;font-size:14px;">Ask Asterisk about this order &rarr;</a>
          </td></tr>
        </table>
      </td></tr>"""
    except Exception:  # noqa: BLE001
        return ""


def render_order_receipt_html(order: dict) -> str:
    """Branded HTML receipt for a paid order. `order` is the dict from db.orders."""
    # The customer's own receipt shows where the parcel is going, not where the
    # invoice is addressed -- on a gift order those differ, and "is it going to
    # the right house?" is the one thing the buyer wants to check.
    _a = shipping_address(order)
    addr_parts = [
        _a["name"] if _a["is_gift"] else "",
        _a["line1"], _a["line2"], _a["city"], _a["state"], _a["pincode"],
    ]
    address = "<br>".join(p for p in addr_parts if p)
    rzp_id = order.get("rzp_payment_id", "—")

    """
    "What happens next" — the note that answers the question before it is asked.

    Most of the "where is my order?" mail arrives in the gap between paying and
    the parcel moving, from people who have no way of knowing that gap is
    normal. Saying plainly that the tracking number is coming, to this address,
    and that nothing is required from them, closes that gap for the majority
    who would otherwise write in.

    IT SUPPRESSES ITSELF ONCE THE ORDER HAS MOVED. The receipt can be re-sent
    by hand from Admin -> Orders at any point in an order's life, including
    after it has shipped, and telling someone their books are "being packed
    now" when they are already tracking the parcel would undo the trust the
    note exists to build. Anything with a tracking number, or a status past
    processing, gets the plain receipt.

    Built as a table with a 3px cell rather than a div with a border-left:
    Outlook renders HTML mail through Word, which drops one and honours the
    other.
    """
    shipped_states = {"shipped", "dispatched", "delivered", "completed", "cancelled"}
    already_moving = bool(order.get("tracking_id")) or str(
        order.get("status") or ""
    ).strip().lower() in shipped_states

    pod_note = _pod_receipt_note(order) if not already_moving else ""
    next_note = (
        pod_note if pod_note or already_moving
        else f"""
      <tr><td style="padding:24px 36px 0;">
        <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="background-color:#FFFBF2;">
          <tr>
            <td width="3" style="width:3px;background-color:{BRAND_AMBER};font-size:0;line-height:0;">&nbsp;</td>
            <td style="padding:18px 20px;">
              <div style="font-family:monospace;text-transform:uppercase;letter-spacing:1.5px;font-size:10px;color:#8A6A12;">What happens next</div>
              <p style="margin:9px 0 0;font-size:15px;line-height:1.65;color:{BRAND_GREY};">
                Your books are being packed now. Once our courier partner collects the parcel, your
                <strong style="color:{BRAND_NAVY};">tracking number (AWB)</strong> will arrive at this
                same email address &mdash; nothing is needed from you in the meantime.
              </p>
            </td>
          </tr>
        </table>
      </td></tr>"""
    )

    return f"""\
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Your Oakbridge order — {order.get('order_number', '')}</title>
</head>
<body style="margin:0;padding:0;background-color:#F5F7FA;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:{BRAND_NAVY};">
<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="background-color:#F5F7FA;padding:40px 16px;">
  <tr><td align="center">
    <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="600" style="max-width:600px;background-color:#FFFFFF;border:1px solid #E5E7EB;">
      <!-- Header -->
      <tr><td style="background-color:{BRAND_NAVY};padding:32px 36px;color:#FFFFFF;">
        <div style="font-family:Georgia,serif;font-size:24px;letter-spacing:0.5px;">Oakbridge <span style="color:{BRAND_AMBER};">Publishing</span></div>
        <div style="font-family:monospace;text-transform:uppercase;letter-spacing:2px;font-size:11px;margin-top:6px;color:rgba(255,255,255,0.6);">Order Receipt</div>
      </td></tr>

      <!-- Greeting -->
      <tr><td style="padding:40px 36px 24px;">
        <h1 style="margin:0;font-family:Georgia,serif;font-weight:normal;font-size:28px;line-height:1.2;color:{BRAND_NAVY};">
          Thank you, {_html.escape((order.get('full_name') or 'reader').split(' ')[0])}.
        </h1>
        <p style="margin:16px 0 0;font-size:15px;line-height:1.6;color:{BRAND_GREY};">
          Your payment has been received and your order is confirmed.
        </p>
      </td></tr>
{next_note}

      <!-- Order meta -->
      <tr><td style="padding:0 36px;">
        <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="border-top:1px solid #E5E7EB;border-bottom:1px solid #E5E7EB;margin-top:8px;">
          <tr>
            <td style="padding:18px 0;width:50%;">
              <div style="font-family:monospace;text-transform:uppercase;letter-spacing:1.5px;font-size:10px;color:{BRAND_GREY};">Order number</div>
              <div style="margin-top:4px;font-family:monospace;font-size:14px;color:{BRAND_NAVY};">{order.get('order_number', '')}</div>
            </td>
            <td style="padding:18px 0;width:50%;text-align:right;">
              <div style="font-family:monospace;text-transform:uppercase;letter-spacing:1.5px;font-size:10px;color:{BRAND_GREY};">Payment ID</div>
              <div style="margin-top:4px;font-family:monospace;font-size:14px;color:{BRAND_NAVY};">{rzp_id}</div>
            </td>
          </tr>
        </table>
      </td></tr>

      <!-- Items -->
      <tr><td style="padding:24px 36px 0;">
        <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%">
          {_order_items_rows(order.get('items', []))}
        </table>
      </td></tr>

      <!-- Totals -->
      <tr><td style="padding:8px 36px 0;">
        <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%">
          <tr><td style="padding:6px 0;color:{BRAND_GREY};font-size:13px;">Subtotal</td>
              <td style="padding:6px 0;text-align:right;color:{BRAND_NAVY};font-size:13px;">{_money(order.get('subtotal', 0))}</td></tr>
          { f'<tr><td style="padding:6px 0;color:{BRAND_GREY};font-size:13px;">{_html.escape(order.get("promo_label") or "")}{"" if order.get("promo_label") else "Discount (" + _html.escape(order.get("coupon_code") or "") + ")"}</td><td style="padding:6px 0;text-align:right;color:{BRAND_RED};font-size:13px;">- {_money(order.get("discount",0))}</td></tr>' if order.get('discount') else '' }
          <tr><td style="padding:6px 0;color:{BRAND_GREY};font-size:13px;">Shipping</td>
              <td style="padding:6px 0;text-align:right;color:{BRAND_NAVY};font-size:13px;">{_money(order.get('shipping', 0))}</td></tr>
          <tr><td style="padding:6px 0;color:{BRAND_GREY};font-size:13px;">Tax</td>
              <td style="padding:6px 0;text-align:right;color:{BRAND_NAVY};font-size:13px;">{_money(order.get('tax', 0))}</td></tr>
          <tr><td style="padding:16px 0 4px;border-top:2px solid {BRAND_NAVY};font-family:Georgia,serif;font-size:18px;color:{BRAND_NAVY};">Total paid</td>
              <td style="padding:16px 0 4px;border-top:2px solid {BRAND_NAVY};text-align:right;font-family:Georgia,serif;font-size:22px;color:{BRAND_NAVY};">{_money(order.get('total', 0))}</td></tr>
        </table>
      </td></tr>

      <!-- Shipping address -->
      <tr><td style="padding:32px 36px 0;">
        <div style="font-family:monospace;text-transform:uppercase;letter-spacing:1.5px;font-size:10px;color:{BRAND_GREY};">Shipping to</div>
        <div style="margin-top:8px;font-size:14px;line-height:1.6;color:{BRAND_NAVY};">
          <strong>{_html.escape(str(order.get('full_name') or ''))}</strong><br>
          {address}
        </div>
      </td></tr>
{asterisk_row(order)}

      <!-- Footer -->
      <tr><td style="padding:40px 36px 36px;">
        <div style="border-top:1px solid #E5E7EB;padding-top:24px;font-size:12px;line-height:1.6;color:{BRAND_GREY};">
          Quickest answer: Asterisk, above. Or reply to this email or write to us at <a href="mailto:info@oakbridge.in" style="color:{BRAND_NAVY};">info@oakbridge.in</a>.<br>
          Oakbridge Publishing Pvt. Ltd. · B3 Tower, Spaze iTech Park, Sector 49, Gurugram, Haryana 122018
        </div>
      </td></tr>
    </table>
  </td></tr>
</table>
</body>
</html>
"""


async def send_order_receipt(order: dict, invoice_pdf: Optional[bytes] = None) -> bool:
    """Send the branded receipt email for a paid order, with the tax invoice
    attached as a PDF when provided."""
    to = order.get("email")
    if not to:
        return False
    html = render_order_receipt_html(order)
    subject = f"Your Oakbridge order — {order.get('order_number','')}"
    attachments = None
    if invoice_pdf:
        inv = order.get("invoice_no") or order.get("order_number", "invoice")
        fname = f"Invoice-{str(inv).replace('/', '-')}.pdf"
        attachments = [(fname, invoice_pdf)]
    import email_manager as em
    return await send_email(to=to, subject=subject, html=html, attachments=attachments, kind="receipt", ctx=em.order_ctx(order))


# ====== Waitlist welcome ======

WAITLIST_PROGRAMS = {
    "digital-solutions-waitlist": {
        "label": "Oakbridge Digital Solutions",
        "lede": "AI-powered research products built on our scholarly catalogue — semantic search, research copilots and licensed APIs.",
    },
    "academy-waitlist": {
        "label": "The Oakbridge Academy",
        "lede": "CPD-accredited certification programmes and in-house workshops, taught by the same practitioner-authors who write our reference titles.",
    },
}


def render_waitlist_welcome_html(program: dict, email: str) -> str:
    return f"""\
<!DOCTYPE html><html><head><meta charset="utf-8"></head>
<body style="margin:0;padding:0;background-color:#F5F7FA;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:{BRAND_NAVY};">
<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="background-color:#F5F7FA;padding:40px 16px;">
  <tr><td align="center">
    <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="600" style="max-width:600px;background-color:#FFFFFF;border:1px solid #E5E7EB;">
      <tr><td style="background-color:{BRAND_NAVY};padding:32px 36px;color:#FFFFFF;">
        <div style="font-family:Georgia,serif;font-size:24px;">Oakbridge <span style="color:{BRAND_AMBER};">Publishing</span></div>
        <div style="font-family:monospace;text-transform:uppercase;letter-spacing:2px;font-size:11px;margin-top:6px;color:rgba(255,255,255,0.6);">Waitlist Confirmation</div>
      </td></tr>
      <tr><td style="padding:40px 36px 24px;">
        <span style="display:inline-block;background:{BRAND_AMBER};color:{BRAND_NAVY};padding:6px 12px;font-family:monospace;font-size:10px;text-transform:uppercase;letter-spacing:2px;">● Coming Soon</span>
        <h1 style="margin:20px 0 0;font-family:Georgia,serif;font-weight:normal;font-size:28px;line-height:1.2;color:{BRAND_NAVY};">You're on the list.</h1>
        <p style="margin:18px 0 0;font-size:15px;line-height:1.6;color:{BRAND_GREY};">
          Thank you for your interest in <strong style="color:{BRAND_NAVY};">{program['label']}</strong>. {program['lede']}
        </p>
        <p style="margin:18px 0 0;font-size:15px;line-height:1.6;color:{BRAND_GREY};">
          We'll write to you the moment early access opens up — typically with launch details, pricing and your invitation code.
        </p>
      </td></tr>
      <tr><td style="padding:8px 36px 0;">
        <div style="border-top:1px solid #E5E7EB;border-bottom:1px solid #E5E7EB;padding:18px 0;">
          <div style="font-family:monospace;text-transform:uppercase;letter-spacing:1.5px;font-size:10px;color:{BRAND_GREY};">Confirmed email</div>
          <div style="margin-top:4px;font-family:monospace;font-size:14px;color:{BRAND_NAVY};">{email}</div>
        </div>
      </td></tr>
      <tr><td style="padding:32px 36px;">
        <a href="https://oakbridge.in/books" style="display:inline-block;background:{BRAND_NAVY};color:#FFFFFF;padding:14px 24px;text-decoration:none;font-size:14px;">Explore the bookstore →</a>
      </td></tr>
      <tr><td style="padding:0 36px 36px;">
        <div style="border-top:1px solid #E5E7EB;padding-top:24px;font-size:12px;line-height:1.6;color:{BRAND_GREY};">
          Questions? Reply to this email or write to <a href="mailto:info@oakbridge.in" style="color:{BRAND_NAVY};">info@oakbridge.in</a>.<br>
          Oakbridge Publishing Pvt. Ltd. · B3 Tower, Spaze iTech Park, Sector 49, Gurugram, Haryana 122018
        </div>
      </td></tr>
    </table>
  </td></tr>
</table>
</body></html>
"""


async def send_waitlist_welcome(email: str, source: str) -> bool:
    """Welcome email after a successful newsletter / waitlist signup."""
    program = WAITLIST_PROGRAMS.get(source)
    if not program:
        # Generic newsletter signup — send a simpler note
        program = {"label": "the Oakbridge mailing list", "lede": "You'll hear from us when there's news worth your time."}
    html = render_waitlist_welcome_html(program, email)
    subject = f"Welcome to {program['label']} — you're on the list"
    return await send_email(to=email, subject=subject, html=html, kind="waitlist_welcome", ctx={})


# ====== Admin internal alerts ======

# Internal inbox(es) notified about orders, failed payments and applications. Accepts SEVERAL addresses, comma-separated, e.g.
#   ADMIN_NOTIFY_EMAIL=info@oakbridge.in,orders@oakbridge.in
# Every listed inbox receives the same notification.
ADMIN_NOTIFY_EMAIL = os.environ.get("ADMIN_NOTIFY_EMAIL")

# ---------------------------------------------------------- enquiry emails ---
# Manuscript submissions, contact messages, job applications and customer
# feedback replies ALSO go to these people (Dec 2026: "submissions, messages etc
# going to bhupendra.y@oakbridge.in" — enquiries only, not the order/payment
# alerts the ADMIN_NOTIFY_EMAIL list gets). Edited by super admins in
# Admin → Settings → Enquiry emails; kept in its own collection, never in
# db.settings (every settings document is served by the public /api/settings).
ENQUIRY_DEFAULT = ["bhupendra.y@oakbridge.in"]


async def enquiry_recipients() -> list:
    try:
        from extensions import db
        d = await db.notify_config.find_one({"key": "enquiries"}, {"_id": 0, "emails": 1})
    except Exception:  # noqa: BLE001 — a settings problem must not stop the alert to the admin list
        logger.warning("enquiry recipients: could not read the setting", exc_info=True)
        d = None
    return list(d["emails"]) if d and isinstance(d.get("emails"), list) else list(ENQUIRY_DEFAULT)


async def _admin_plus_enquiries(fallback: str = "") -> list:
    """The admin list (or a fallback) plus the enquiry people, each once."""
    return _recipients(_recipients(ADMIN_NOTIFY_EMAIL or fallback) + await enquiry_recipients())


def render_admin_paid_order_html(order: dict) -> str:
    items_count = sum(int(i.get("quantity", 0)) for i in order.get("items", []))
    rzp_id = order.get("rzp_payment_id", "—")
    return f"""\
<!DOCTYPE html><html><head><meta charset="utf-8"></head>
<body style="margin:0;padding:24px;background-color:#FFFFFF;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:{BRAND_NAVY};">
<table cellpadding="0" cellspacing="0" border="0" width="100%" style="max-width:560px;border:1px solid #E5E7EB;">
  <tr><td style="background-color:{BRAND_NAVY};color:#FFFFFF;padding:18px 24px;">
    <div style="font-family:monospace;font-size:11px;letter-spacing:2px;text-transform:uppercase;color:{BRAND_AMBER};">{"New paid order · PRINT ON DEMAND" if order.get("pod") else "New paid order"}</div>
    <div style="font-family:Georgia,serif;font-size:22px;margin-top:4px;">{order.get('order_number','')}</div>
  </td></tr>
  <tr><td style="padding:24px;">
    <table cellpadding="0" cellspacing="0" border="0" width="100%" style="font-size:13px;">
      <tr><td style="color:{BRAND_GREY};padding:6px 0;width:140px;">Customer</td>
          <td style="color:{BRAND_NAVY};padding:6px 0;">{order.get('full_name','')} &lt;{order.get('email','')}&gt;</td></tr>
      <tr><td style="color:{BRAND_GREY};padding:6px 0;">Phone</td>
          <td style="color:{BRAND_NAVY};padding:6px 0;font-family:monospace;">{order.get('phone','—')}</td></tr>
      <tr><td style="color:{BRAND_GREY};padding:6px 0;vertical-align:top;">Titles</td>
          <td style="color:{BRAND_NAVY};padding:6px 0;">{_order_titles(order)}</td></tr>
      {_pod_admin_row(order)}
      <tr><td style="color:{BRAND_GREY};padding:6px 0;">Total paid</td>
          <td style="color:{BRAND_NAVY};padding:6px 0;font-family:Georgia,serif;font-size:18px;">{_money(order.get('total',0))}</td></tr>
      <tr><td style="color:{BRAND_GREY};padding:6px 0;">Razorpay payment</td>
          <td style="color:{BRAND_NAVY};padding:6px 0;font-family:monospace;">{rzp_id}</td></tr>
      <tr><td style="color:{BRAND_GREY};padding:6px 0;vertical-align:top;">Ship to</td>
          <td style="color:{BRAND_NAVY};padding:6px 0;">{_ship_to(order)}</td></tr>
    </table>
    <div style="margin-top:18px;padding-top:18px;border-top:1px solid #E5E7EB;font-size:12px;color:{BRAND_GREY};">
      Manage this order in the admin dashboard.
    </div>
  </td></tr>
</table>
</body></html>
"""


def _pod_admin_row(order: dict) -> str:
    """Office email: which books must be sent to the printer, and the date
    promised to the customer."""
    if not order.get("pod"):
        return ""
    import html as _h
    items = {i.get("book_id"): i for i in order.get("items") or []}
    rows = "<br>".join(f"{int(items[b].get('quantity', 1))} × {_h.escape(items[b].get('title', ''))}"
                       for b in order.get("pod_items") or [] if b in items) or "—"
    return (f'<tr><td style="color:#CC0033;padding:6px 0;vertical-align:top;font-weight:600;">Print on demand</td>'
            f'<td style="color:{BRAND_NAVY};padding:6px 0;">{rows}<br><span style="color:{BRAND_GREY};font-size:12px;">'
            f'Send to printing. Promised dispatch {_pod_day(order.get("dispatch_from"))} – {_pod_day(order.get("dispatch_to"))}; '
            f'the whole order ships together.</span></td></tr>')


def _order_titles(order: dict) -> str:
    """Titles + quantities for the internal order alert, so whoever packs the
    order can do it straight from the email without opening the admin."""
    import html as _html

    rows = []
    for it in order.get("items", []) or []:
        qty = it.get("quantity", 1)
        title = _html.escape(str(it.get("title", "")))
        ed = str(it.get("edition") or "").strip()
        if ed and ed not in ("1", "1.0"):
            title += f" ({_html.escape(ed)}/e)"
        meta = " · ".join(
            _html.escape(str(x))
            for x in [
                it.get("author"),
                f"ISBN {it['isbn']}" if it.get("isbn") else None,
                it.get("binding"),
                it.get("size"),
            ]
            if x
        )
        rows.append(
            f"{qty} × {title}"
            + (f'<br><span style="color:{BRAND_GREY};font-size:12px;">{meta}</span>' if meta else "")
        )
    return "<br>".join(rows) or "—"


def shipping_address(order: dict) -> dict:
    """Where the parcel goes — the gift address when there is one, else billing.

    One function, because the alternative is every consumer (this email, the
    invoice, Admin → Orders, the courier export) deciding for itself, and the
    one that forgets posts somebody's Rakhi gift back to the person who bought
    it. Falls through cleanly for the ~every order that has no gift address.
    """
    if order.get("deliver_elsewhere") and (order.get("delivery_address_line1") or "").strip():
        return {
            "name": order.get("delivery_name") or order.get("gift_recipient") or order.get("full_name", ""),
            "phone": order.get("delivery_phone") or order.get("phone", ""),
            "line1": order.get("delivery_address_line1", ""),
            "line2": order.get("delivery_address_line2", ""),
            "city": order.get("delivery_city", ""),
            "state": order.get("delivery_state", ""),
            "pincode": order.get("delivery_pincode", ""),
            "is_gift": True,
        }
    return {
        "name": order.get("full_name", ""),
        "phone": order.get("phone", ""),
        "line1": order.get("address_line1", ""),
        "line2": order.get("address_line2", ""),
        "city": order.get("city", ""),
        "state": order.get("state", ""),
        "pincode": order.get("pincode", ""),
        "is_gift": False,
    }


def _ship_to(order: dict) -> str:
    """Full delivery address (was city/state/pincode only, which is not postable)."""
    import html as _html

    a = shipping_address(order)
    parts = [
        a["name"],
        a["line1"],
        a["line2"],
        ", ".join(x for x in [a["city"], a["state"]] if x),
        a["pincode"],
        f"Tel {a['phone']}" if a["phone"] else "",
    ]
    body = "<br>".join(_html.escape(str(p)) for p in parts if str(p).strip()) or "—"
    if a["is_gift"]:
        # Said loudly on purpose: whoever packs this must not put an invoice in
        # the box, and must not read the buyer's address off the top of the page.
        note = (
            f'<div style="margin-top:8px;padding:8px 10px;border:1px solid {BRAND_RED};'
            f'color:{BRAND_RED};font-size:12px;">GIFT — do not enclose the invoice. '
            f'Billed to {_html.escape(order.get("full_name", ""))}.</div>'
        )
        msg = (order.get("gift_message") or "").strip()
        if msg:
            note += (
                f'<div style="margin-top:6px;padding:8px 10px;background:#FFFBEB;'
                f'border:1px dashed {BRAND_AMBER};font-size:12px;">'
                f'<b>Card message:</b> {_html.escape(msg)}</div>'
            )
        return body + note
    return body


async def send_admin_paid_order(order: dict) -> bool:
    """Notify the internal Oakbridge inbox the moment an order is paid."""
    if not ADMIN_NOTIFY_EMAIL:
        return False
    subject = (("[Print on Demand] " if order.get("pod") else "")
               + f"💸 New paid order — {order.get('order_number','')} · {_money(order.get('total',0))}")
    html = render_admin_paid_order_html(order)
    return await send_email(to=ADMIN_NOTIFY_EMAIL, subject=subject, html=html)


async def send_admin_webhook_alert(reason: str, detail: str = "") -> bool:
    """Tell the internal inbox when a Razorpay webhook is being rejected.

    A rejected webhook is silent by nature: Razorpay sees a non-2xx, the customer
    sees nothing, and the order simply never confirms. That is exactly how this
    went unnoticed before — the code wrote a warning to a log nobody reads and
    carried on processing unsigned events for months.

    Two things bring us here, and both need a person the same day. Either
    RAZORPAY_WEBHOOK_SECRET is missing, in which case confirmations have stopped;
    or a signature did not match, which is a mismatched secret if it is every
    event, and someone forging payments if it is not.
    """
    if not ADMIN_NOTIFY_EMAIL:
        return False
    site = SITE_URL or "https://www.oakbridge.in"
    html = f"""\
<!DOCTYPE html><html><head><meta charset="utf-8"></head>
<body style="margin:0;padding:24px;background-color:#FFFFFF;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:{BRAND_NAVY};">
<table cellpadding="0" cellspacing="0" border="0" width="100%" style="max-width:600px;border:1px solid #E5E7EB;">
  <tr><td style="background-color:{BRAND_NAVY};color:#FFFFFF;padding:18px 24px;">
    <div style="font-family:monospace;font-size:11px;letter-spacing:2px;text-transform:uppercase;color:{BRAND_AMBER};">Payments need attention</div>
    <div style="font-family:Georgia,serif;font-size:20px;margin-top:6px;">Razorpay webhook rejected</div>
  </td></tr>
  <tr><td style="padding:24px;font-size:14px;line-height:1.6;">
    <p style="margin:0 0 12px;color:{BRAND_RED};font-weight:600;">{_html.escape(reason)}</p>
    {f'<p style="margin:0 0 12px;">{_html.escape(detail)}</p>' if detail else ''}
    <p style="margin:0 0 12px;">While this is happening, payments confirmed by Razorpay after the
    customer closes the checkout window will not be recorded. Orders may sit unpaid on the site
    even though the money was taken.</p>
    <p style="margin:0;">Check that the Secret on the webhook in the Razorpay dashboard matches
    <code>RAZORPAY_WEBHOOK_SECRET</code> on the API service exactly, then look at
    Razorpay &rarr; Developers &rarr; Webhook Logs for deliveries returning 200.</p>
    <div style="margin-top:18px;font-size:12px;color:{BRAND_GREY};">{_html.escape(site)}</div>
  </td></tr>
</table>
</body></html>
"""
    return await send_email(to=ADMIN_NOTIFY_EMAIL, subject="⚠️ Oakbridge: Razorpay webhook rejected", html=html)


async def send_admin_inventory_alert(summary: dict, error: str = "") -> bool:
    """Tell the internal inbox when a scheduled stock sync needs a human.

    ONLY ON PROBLEMS. A cron that reports success twice a day trains everyone to
    filter it, and then the one that matters goes unread too. A clean run stays
    silent; the "Last sync" panel in Admin -> Inventory is there for anyone who
    wants to look.

    Unmatched ISBNs are deliberately NOT a problem. The stock sheet tracks the
    full 251-title master while the site sells 194 on purpose, so a large
    unmatched count is the expected steady state — alerting on it would mean
    alerting on every single run.
    """
    if not ADMIN_NOTIFY_EMAIL:
        return False

    import html as _html

    if error:
        kicker = "Sync failed"
        subject = "⚠️ Oakbridge stock sync FAILED"
        body = (
            f'<p style="margin:0 0 12px;color:{BRAND_RED};font-weight:600;">'
            "The scheduled stock sync did not run.</p>"
            f'<p style="margin:0 0 12px;">{_html.escape(str(error))}</p>'
            '<p style="margin:0;">Stock levels on the site are unchanged since the last '
            "successful sync. Usual causes: the sheet is no longer published to the web, it "
            "was renamed or moved, or the API could not reach Google.</p>"
        )
    else:
        invalid = int(summary.get("invalid_rows") or 0)
        kicker = "Needs a look"
        subject = f"⚠️ Oakbridge stock sync — {invalid} unreadable row{'' if invalid == 1 else 's'}"
        body = (
            f'<p style="margin:0 0 12px;">The sync ran, but <strong>{invalid}</strong> row'
            f"{'' if invalid == 1 else 's'} in the sheet had a stock value it could not read "
            "— blank, a dash, or text where a number was expected.</p>"
            f'<p style="margin:0 0 12px;"><strong>Those titles kept their previous stock '
            "level</strong>, so the site may still be selling something the sheet considers "
            "finished.</p>"
            f'<p style="margin:0;color:{BRAND_GREY};font-size:12px;">'
            f"Updated {summary.get('updated', 0)} · restocked {summary.get('restocked', 0)} · "
            f"unmatched {summary.get('unmatched_count', 0)}. Unmatched is expected — the sheet "
            "tracks more titles than the site sells.</p>"
        )

    html = f"""\
<!DOCTYPE html><html><head><meta charset="utf-8"></head>
<body style="margin:0;padding:24px;background-color:#FFFFFF;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:{BRAND_NAVY};">
<table cellpadding="0" cellspacing="0" border="0" width="100%" style="max-width:600px;border:1px solid #E5E7EB;">
  <tr><td style="background-color:{BRAND_NAVY};color:#FFFFFF;padding:18px 24px;">
    <div style="font-family:monospace;font-size:11px;letter-spacing:2px;text-transform:uppercase;color:{BRAND_AMBER};">{kicker}</div>
    <div style="font-family:Georgia,serif;font-size:20px;margin-top:4px;">Inventory sync</div>
  </td></tr>
  <tr><td style="padding:24px;font-size:14px;line-height:1.6;">{body}</td></tr>
</table>
</body></html>
"""
    return await send_email(to=ADMIN_NOTIFY_EMAIL, subject=subject, html=html)


def render_admin_failed_order_html(order: dict, reason: str = "") -> str:
    reason_row = (
        f'<tr><td style="color:{BRAND_GREY};padding:6px 0;">Reason</td>'
        f'<td style="color:{BRAND_RED};padding:6px 0;">{reason}</td></tr>'
        if reason else ""
    )
    return f"""\
<!DOCTYPE html><html><head><meta charset="utf-8"></head>
<body style="margin:0;padding:24px;background-color:#FFFFFF;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:{BRAND_NAVY};">
<table cellpadding="0" cellspacing="0" border="0" width="100%" style="max-width:560px;border:1px solid #E5E7EB;">
  <tr><td style="background-color:{BRAND_RED};color:#FFFFFF;padding:18px 24px;">
    <div style="font-family:monospace;font-size:11px;letter-spacing:2px;text-transform:uppercase;">Payment failed — follow up</div>
    <div style="font-family:Georgia,serif;font-size:22px;margin-top:4px;">{order.get('order_number','')}</div>
  </td></tr>
  <tr><td style="padding:24px;">
    <table cellpadding="0" cellspacing="0" border="0" width="100%" style="font-size:13px;">
      <tr><td style="color:{BRAND_GREY};padding:6px 0;width:140px;">Customer</td>
          <td style="color:{BRAND_NAVY};padding:6px 0;">{order.get('full_name','')} &lt;{order.get('email','')}&gt;</td></tr>
      <tr><td style="color:{BRAND_GREY};padding:6px 0;">Phone</td>
          <td style="color:{BRAND_NAVY};padding:6px 0;">{order.get('phone','—')}</td></tr>
      <tr><td style="color:{BRAND_GREY};padding:6px 0;">Order value</td>
          <td style="color:{BRAND_NAVY};padding:6px 0;font-family:Georgia,serif;font-size:18px;">{_money(order.get('total',0))}</td></tr>
      {reason_row}
    </table>
    <div style="margin-top:18px;padding-top:18px;border-top:1px solid #E5E7EB;font-size:12px;color:{BRAND_GREY};">
      A customer tried to pay but the transaction didn't complete. Consider reaching out to help them finish.
    </div>
  </td></tr>
</table>
</body></html>
"""


async def send_admin_failed_order(order: dict, reason: str = "") -> bool:
    """Alert the internal inbox when a customer's payment fails, so the team can follow up."""
    if not ADMIN_NOTIFY_EMAIL:
        return False
    subject = f"⚠️ Payment failed — {order.get('order_number','')} · {_money(order.get('total',0))}"
    html = render_admin_failed_order_html(order, reason or "")
    return await send_email(to=ADMIN_NOTIFY_EMAIL, subject=subject, html=html)


# ====== Back-in-stock notifications ======

SITE_URL = os.environ.get("SITE_URL", "").rstrip("/")

# Where uploaded media is actually reachable from outside.
#
# Covers are stored as "/api/files/…", which the browser resolves against the
# site it is already on. An email has no such context: a relative src is not a
# URL at all to a mail client, and every cover renders as a broken-image icon.
#
# It has to be the API host, not SITE_URL. Vercel rewrites everything except
# /sitemap.xml to the SPA shell, so https://www.oakbridge.in/api/files/x.jpg
# returns HTML, not a JPEG — which would look identical to this bug and be
# harder to spot.
PUBLIC_API_URL = (
    os.environ.get("PUBLIC_API_URL") or "https://api.oakbridge.in"
).rstrip("/")


PUBLIC_MEDIA_URL = (os.environ.get("PUBLIC_MEDIA_URL") or "").rstrip("/")
_PUBLIC_MEDIA_RE = re.compile(r"^/api/files/oakbridge/(covers|media|authors|previews|docs|events)/")


def media_url(u: str) -> str:
    """Absolute URL for an image about to be put in an email.

    Leaves anything already absolute alone — several covers are Unsplash URLs,
    and the seed data is full of them.
    """
    u = (u or "").strip()
    if not u:
        return ""
    if u.startswith("http://") or u.startswith("https://"):
        return u
    # Public folders load from CloudFront when PUBLIC_MEDIA_URL is set — same
    # allowlist as mediaUrl() in frontend/src/lib/api.js. cv/ and ebooks/ never
    # match, so they stay behind the API.
    if PUBLIC_MEDIA_URL and _PUBLIC_MEDIA_RE.match(u):
        return f"{PUBLIC_MEDIA_URL}{u[len('/api/files'):]}"
    if u.startswith("/"):
        return f"{PUBLIC_API_URL}{u}"
    # A bare filename is not something we can resolve, and a guess would just
    # be a different broken image.
    return ""


def render_back_in_stock_html(book: dict) -> str:
    title = (book.get("title") or "A title you wanted").replace("<", "&lt;").replace(">", "&gt;")
    author = (book.get("author") or "").replace("<", "&lt;").replace(">", "&gt;")
    price = _money(book.get("price", 0))
    cover = media_url(book.get("cover_image"))
    book_url = f"{SITE_URL}/books/{book.get('id','')}" if SITE_URL else "#"
    cover_cell = (
        f'<img src="{cover}" alt="{title}" width="96" style="width:96px;border:1px solid #E5E7EB;display:block;">'
        if cover else ""
    )
    return f"""\
<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"></head>
<body style="margin:0;padding:0;background-color:#F5F7FA;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:{BRAND_NAVY};">
<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="background-color:#F5F7FA;padding:40px 16px;">
  <tr><td align="center">
    <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="600" style="max-width:600px;background-color:#FFFFFF;border:1px solid #E5E7EB;">
      <tr><td style="background-color:{BRAND_NAVY};padding:28px 36px;color:#FFFFFF;">
        <div style="font-family:Georgia,serif;font-size:22px;">Oakbridge <span style="color:{BRAND_AMBER};">Publishing</span></div>
        <div style="font-family:monospace;text-transform:uppercase;letter-spacing:2px;font-size:11px;margin-top:6px;color:rgba(255,255,255,0.6);">Back in stock</div>
      </td></tr>
      <tr><td style="padding:36px 36px 8px;">
        <h1 style="margin:0;font-family:Georgia,serif;font-weight:normal;font-size:26px;line-height:1.25;color:{BRAND_NAVY};">
          It's back — grab it before it's gone.
        </h1>
        <p style="margin:14px 0 0;font-size:15px;line-height:1.6;color:{BRAND_GREY};">
          A title you asked us to watch has just been restocked. Stock can move quickly, so we'd order soon.
        </p>
      </td></tr>
      <tr><td style="padding:20px 36px 0;">
        <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%">
          <tr>
            <td valign="top" style="width:112px;padding-right:16px;">{cover_cell}</td>
            <td valign="top">
              <div style="font-family:Georgia,serif;font-size:18px;color:{BRAND_NAVY};line-height:1.3;">{title}</div>
              <div style="font-size:13px;color:{BRAND_GREY};margin-top:4px;">{author}</div>
              <div style="font-family:Georgia,serif;font-size:20px;color:{BRAND_NAVY};margin-top:10px;">{price}</div>
            </td>
          </tr>
        </table>
      </td></tr>
      <tr><td style="padding:28px 36px 40px;">
        <a href="{book_url}" style="display:inline-block;background-color:{BRAND_NAVY};color:#FFFFFF;text-decoration:none;font-size:14px;font-weight:600;padding:14px 28px;">View & buy now</a>
      </td></tr>
      <!--OB:PERSONAL-->
    </table>
    <div style="max-width:600px;margin-top:16px;font-family:monospace;font-size:11px;color:{BRAND_GREY};">
      You're receiving this because you asked to be notified when this title returned to stock.
    </div>
  </td></tr>
</table>
</body></html>
"""


async def send_back_in_stock(to: str, book: dict) -> bool:
    """Notify a waiting customer that an out-of-stock title is available again."""
    subject = f"Back in stock — {book.get('title','your title')}"
    html = render_back_in_stock_html(book)
    return await send_email(to=to, subject=subject, html=html, kind="back_in_stock", ctx={"books": book.get("title") or ""})


def render_stock_signup_html(book: dict) -> str:
    title = _html.escape(str(book.get("title") or "this title"))
    author = _html.escape(str(book.get("author") or ""))
    book_url = f"{SITE_URL}/books/{book.get('id','')}" if SITE_URL else "#"
    return f"""\
<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"></head>
<body style="margin:0;padding:0;background-color:#F5F7FA;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:{BRAND_NAVY};">
<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="background-color:#F5F7FA;padding:40px 16px;">
  <tr><td align="center">
    <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="560" style="max-width:560px;background-color:#FFFFFF;border:1px solid #E5E7EB;">
      <tr><td style="background-color:{BRAND_NAVY};padding:28px 36px;color:#FFFFFF;">
        <div style="font-family:Georgia,serif;font-size:22px;">Oakbridge <span style="color:{BRAND_AMBER};">Publishing</span></div>
        <div style="font-family:monospace;text-transform:uppercase;letter-spacing:2px;font-size:11px;margin-top:6px;color:rgba(255,255,255,0.6);">You're on the list</div>
      </td></tr>
      <tr><td style="padding:36px 36px 8px;">
        <h1 style="margin:0;font-family:Georgia,serif;font-weight:normal;font-size:24px;line-height:1.3;color:{BRAND_NAVY};">We'll let you know the moment it's back.</h1>
        <p style="margin:14px 0 0;font-size:15px;line-height:1.6;color:{BRAND_GREY};">
          Thanks — we've added you to the waiting list for <strong>{title}</strong>{f' by {author}' if author else ''}.
          As soon as it's restocked, you'll be the first to hear, at this email address.
        </p>
      </td></tr>
      <tr><td style="padding:22px 36px 40px;">
        <a href="{book_url}" style="display:inline-block;background-color:{BRAND_NAVY};color:#FFFFFF;text-decoration:none;font-size:14px;font-weight:600;padding:14px 28px;">View the title</a>
      </td></tr>
      <!--OB:PERSONAL-->
    </table>
    <div style="max-width:560px;margin-top:16px;font-family:monospace;font-size:11px;color:{BRAND_GREY};">
      You're receiving this because you asked to be notified when this title returns to stock.
    </div>
  </td></tr>
</table>
</body></html>
"""


async def send_stock_signup(to: str, book: dict) -> bool:
    """Confirm that a customer has been added to a title's back-in-stock waitlist."""
    subject = f"You're on the list — {book.get('title','your title')}"
    html = render_stock_signup_html(book)
    return await send_email(to=to, subject=subject, html=html, kind="stock_signup", ctx={"books": book.get("title") or ""})


# ====== Signup email verification (OTP) ======

def render_verification_otp_html(name: str, code: str) -> str:
    who = _html.escape((name or "there").split(" ")[0])
    return f"""\
<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"></head>
<body style="margin:0;padding:0;background-color:#F5F7FA;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:{BRAND_NAVY};">
<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="background-color:#F5F7FA;padding:40px 16px;">
  <tr><td align="center">
    <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="560" style="max-width:560px;background-color:#FFFFFF;border:1px solid #E5E7EB;">
      <tr><td style="background-color:{BRAND_NAVY};padding:28px 36px;color:#FFFFFF;">
        <div style="font-family:Georgia,serif;font-size:22px;">Oakbridge <span style="color:{BRAND_AMBER};">Publishing</span></div>
        <div style="font-family:monospace;text-transform:uppercase;letter-spacing:2px;font-size:11px;margin-top:6px;color:rgba(255,255,255,0.6);">Verify your email</div>
      </td></tr>
      <tr><td style="padding:36px 36px 8px;">
        <h1 style="margin:0;font-family:Georgia,serif;font-weight:normal;font-size:24px;color:{BRAND_NAVY};">Hi {who},</h1>
        <p style="margin:14px 0 0;font-size:15px;line-height:1.6;color:{BRAND_GREY};">Use the code below to verify your Oakbridge account. It expires in 10 minutes.</p>
      </td></tr>
      <tr><td style="padding:8px 36px 36px;">
        <div style="font-family:monospace;font-size:40px;letter-spacing:12px;font-weight:700;color:{BRAND_NAVY};background:#F5F7FA;border:1px solid #E5E7EB;text-align:center;padding:20px 0;">{code}</div>
        <p style="margin:16px 0 0;font-size:12px;color:{BRAND_GREY};">If you didn't create an account, you can safely ignore this email.</p>
      </td></tr>
    </table>
  </td></tr>
</table>
</body></html>
"""


async def send_verification_otp(to: str, name: str, code: str) -> bool:
    """Email a 6-digit signup verification code."""
    return await send_email(to=to, subject="Your Oakbridge verification code", html=render_verification_otp_html(name, code), kind="otp", ctx={})


# ====== Order payment failed ======

_FAILURE_REASONS = [
    "The card was declined by your bank, or there were insufficient funds.",
    "Card details (number, expiry or CVV) were entered incorrectly.",
    "The bank OTP / 3-D Secure verification wasn't completed or timed out.",
    "Online, international or high-value transactions are disabled on the card, or a daily limit was reached.",
    "A UPI request expired or was declined in your payments app.",
    "The payment window was closed, or the internet connection dropped before it finished.",
]


def render_order_failed_html(order: dict, reason: str = "") -> str:
    who = _html.escape((order.get("full_name") or "there").split(" ")[0])
    order_no = order.get("order_number", "")
    retry_url = f"{SITE_URL}/cart" if SITE_URL else "#"
    reason_block = (
        f'<tr><td style="padding:0 36px 8px;"><div style="background:#FFF5F5;border:1px solid #F3C6CE;'
        f'padding:12px 14px;font-size:13px;color:{BRAND_NAVY};"><strong>Reason reported by the bank:</strong> '
        f'{reason}</div></td></tr>'
        if reason else ""
    )
    reasons_li = "".join(
        f'<li style="margin:6px 0;">{r}</li>' for r in _FAILURE_REASONS
    )
    return f"""\
<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"></head>
<body style="margin:0;padding:0;background-color:#F5F7FA;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:{BRAND_NAVY};">
<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="background-color:#F5F7FA;padding:40px 16px;">
  <tr><td align="center">
    <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="600" style="max-width:600px;background-color:#FFFFFF;border:1px solid #E5E7EB;">
      <tr><td style="background-color:{BRAND_NAVY};padding:28px 36px;color:#FFFFFF;">
        <div style="font-family:Georgia,serif;font-size:22px;">Oakbridge <span style="color:{BRAND_AMBER};">Publishing</span></div>
        <div style="font-family:monospace;text-transform:uppercase;letter-spacing:2px;font-size:11px;margin-top:6px;color:{BRAND_AMBER};">Payment unsuccessful</div>
      </td></tr>
      <tr><td style="padding:36px 36px 8px;">
        <h1 style="margin:0;font-family:Georgia,serif;font-weight:normal;font-size:24px;color:{BRAND_NAVY};">Hi {who},</h1>
        <p style="margin:14px 0 0;font-size:15px;line-height:1.6;color:{BRAND_GREY};">
          Your recent order <strong style="color:{BRAND_NAVY};">{order_no}</strong> couldn't be completed because the payment didn't go through.
          <strong>You haven't been charged.</strong> If any amount was debited, your bank will reverse it automatically within 5-7 working days.
        </p>
      </td></tr>
      {reason_block}
      <tr><td style="padding:12px 36px 0;">
        <div style="font-family:monospace;text-transform:uppercase;letter-spacing:1.5px;font-size:10px;color:{BRAND_GREY};">What could have gone wrong</div>
        <ul style="margin:10px 0 0;padding-left:18px;font-size:14px;line-height:1.6;color:{BRAND_GREY};">
          {reasons_li}
        </ul>
      </td></tr>
      <tr><td style="padding:24px 36px 8px;">
        <p style="margin:0 0 16px;font-size:14px;color:{BRAND_GREY};">Your items are still saved - you can pick up right where you left off:</p>
        <a href="{retry_url}" style="display:inline-block;background-color:{BRAND_NAVY};color:#FFFFFF;text-decoration:none;font-size:14px;font-weight:600;padding:14px 28px;">Complete your order</a>
      </td></tr>
      <tr><td style="padding:32px 36px 36px;">
        <div style="border-top:1px solid #E5E7EB;padding-top:20px;font-size:12px;line-height:1.6;color:{BRAND_GREY};">
          Need a hand? Reply to this email or write to <a href="mailto:info@oakbridge.in" style="color:{BRAND_NAVY};">info@oakbridge.in</a> and we'll help you complete your order.
        </div>
      </td></tr>
    </table>
  </td></tr>
</table>
</body></html>
"""


async def send_order_failed(order: dict, reason: str = "") -> bool:
    """Tell the customer their payment didn't go through, with likely causes and a retry link."""
    to = order.get("email")
    if not to:
        return False
    subject = f"Your Oakbridge order couldn't be completed - {order.get('order_number','')}"
    import email_manager as em
    return await send_email(to=to, subject=subject, html=render_order_failed_html(order, reason or ""), kind="payment_failed", ctx=em.order_ctx(order))


# ====== Abandoned-cart reminders ======

# Professional, not pushy (Oct 2026): no invented scarcity or "last chance".
# A publisher's reader comes back because we were helpful, not because we
# chased them; the personal note under the button offers that help.
_CART_COPY = {
    "12h": ("Your books are saved", "We've kept the books below in your cart, exactly as you left them. When you're ready, it takes a minute to finish \u2014 and if something held you back, we're here to help."),
    "1w": ("Still thinking it over", "Your selection is still in your cart. If you were waiting on a detail \u2014 delivery time, the right edition, a bulk quantity \u2014 reply to this email and we'll answer it."),
    "eom": ("A gentle reminder", "Your cart still holds the books below. This is the last reminder we'll send about it \u2014 your cart stays saved whenever you come back."),
}


def render_cart_reminder_html(name: str, items: list, stage: str) -> str:
    who = _html.escape((name or "there").split(" ")[0])
    heading, sub = _CART_COPY.get(stage, _CART_COPY["12h"])
    rows = []
    for it in (items or [])[:6]:
        title = (it.get("title") or "A title").replace("<", "&lt;").replace(">", "&gt;")
        qty = it.get("quantity", 1)
        cover = media_url(it.get("cover_image"))
        # alt carries the title: images are blocked by default in Outlook and in
        # Gmail for unknown senders, and "" would leave a nameless grey box
        # where the book should be.
        cell = (
            f'<img src="{cover}" alt="{title}" width="60" '
            f'style="width:60px;border:1px solid #E5E7EB;display:block;">'
            if cover
            else ""
        )
        rows.append(
            f'<tr>'
            f'<td style="padding:12px 0;width:76px;">{cell}</td>'
            f'<td style="padding:12px 0;color:{BRAND_NAVY};font-size:14px;">{title}'
            f'<div style="color:{BRAND_GREY};font-size:12px;margin-top:2px;">Qty {qty}</div></td>'
            f'<td style="padding:12px 0;text-align:right;color:{BRAND_NAVY};font-size:14px;white-space:nowrap;">{_money(it.get("price", 0))}</td>'
            f'</tr>'
        )
    cta = f"{SITE_URL}/cart" if SITE_URL else "#"
    return f"""\
<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"></head>
<body style="margin:0;padding:0;background-color:#F5F7FA;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:{BRAND_NAVY};">
<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="background-color:#F5F7FA;padding:40px 16px;">
  <tr><td align="center">
    <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="600" style="max-width:600px;background-color:#FFFFFF;border:1px solid #E5E7EB;">
      <tr><td style="background-color:{BRAND_NAVY};padding:28px 36px;color:#FFFFFF;">
        <div style="font-family:Georgia,serif;font-size:22px;">Oakbridge <span style="color:{BRAND_AMBER};">Publishing</span></div>
        <div style="font-family:monospace;text-transform:uppercase;letter-spacing:2px;font-size:11px;margin-top:6px;color:rgba(255,255,255,0.6);">Your cart</div>
      </td></tr>
      <tr><td style="padding:36px 36px 6px;">
        <h1 style="margin:0;font-family:Georgia,serif;font-weight:normal;font-size:26px;color:{BRAND_NAVY};">{heading}, {who}.</h1>
        <p style="margin:14px 0 0;font-size:15px;line-height:1.6;color:{BRAND_GREY};">{sub}</p>
      </td></tr>
      <tr><td style="padding:16px 36px 0;">
        <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%">{''.join(rows)}</table>
      </td></tr>
      <tr><td style="padding:28px 36px 40px;">
        <a href="{cta}" style="display:inline-block;background-color:{BRAND_NAVY};color:#FFFFFF;text-decoration:none;font-size:14px;font-weight:600;padding:14px 30px;">Complete your order</a>
      </td></tr>
      <!--OB:PERSONAL-->
    </table>
  </td></tr>
</table>
</body></html>
"""


async def send_cart_reminder(to: str, name: str, items: list, stage: str) -> bool:
    subjects = {
        "12h": "Your books are saved in your cart",
        "1w": "Still deciding? We can help",
        "eom": "Your Oakbridge cart \u2014 a gentle reminder",
    }
    import email_manager as em
    ctx = {"first_name": em.first_name(name), "books": em.books_phrase(items)}
    return await send_email(to=to, subject=subjects.get(stage, subjects["12h"]), html=render_cart_reminder_html(name, items, stage),
                            kind="cart_reminder", ctx=ctx)


# ====== Contact / enquiry form ======

def render_contact_admin_html(msg: dict) -> str:
    body = (msg.get("message") or "").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br>")
    return f"""\
<!DOCTYPE html><html><head><meta charset="utf-8"></head>
<body style="margin:0;padding:24px;background-color:#FFFFFF;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:{BRAND_NAVY};">
<table cellpadding="0" cellspacing="0" border="0" width="100%" style="max-width:600px;border:1px solid #E5E7EB;">
  <tr><td style="background-color:{BRAND_NAVY};color:#FFFFFF;padding:18px 24px;">
    <div style="font-family:monospace;font-size:11px;letter-spacing:2px;text-transform:uppercase;color:{BRAND_AMBER};">New enquiry</div>
    <div style="font-family:Georgia,serif;font-size:20px;margin-top:4px;">{msg.get('subject','General Inquiry')}</div>
  </td></tr>
  <tr><td style="padding:24px;">
    <table cellpadding="0" cellspacing="0" border="0" width="100%" style="font-size:13px;">
      <tr><td style="color:{BRAND_GREY};padding:6px 0;width:90px;">From</td>
          <td style="color:{BRAND_NAVY};padding:6px 0;">{msg.get('name','')}</td></tr>
      <tr><td style="color:{BRAND_GREY};padding:6px 0;">Email</td>
          <td style="padding:6px 0;"><a href="mailto:{msg.get('email','')}" style="color:{BRAND_NAVY};">{msg.get('email','')}</a></td></tr>
    </table>
    <div style="margin-top:16px;padding-top:16px;border-top:1px solid #E5E7EB;font-size:14px;line-height:1.6;color:{BRAND_NAVY};">{body}</div>
    <div style="margin-top:18px;font-size:12px;color:{BRAND_GREY};">Reply directly to this email to respond to {msg.get('name','the sender')}.</div>
  </td></tr>
</table>
</body></html>
"""


async def send_job_application_admin(app: dict) -> bool:
    """Notify the hiring inbox of a new job application, with a link to the CV."""
    to = await _admin_plus_enquiries("info@oakbridge.in")
    # The admin SCREEN, not the file.
    #
    # This used to link straight at /api/files/<uuid>.pdf, which was
    # unauthenticated — so the CV of everyone who ever applied was one forwarded
    # email away from being public, permanently, with no way to withdraw it.
    # That path is now closed (see _PRIVATE_SEGMENTS in features.py) and the
    # download runs through an admin session instead.
    cv_link = f"{SITE_URL}/admin/careers" if SITE_URL else "/admin/careers"
    role = app.get("role", "General application")
    html = f"""\
<!DOCTYPE html><html><head><meta charset="utf-8"></head>
<body style="margin:0;padding:24px;background-color:#FFFFFF;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:{BRAND_NAVY};">
<table cellpadding="0" cellspacing="0" border="0" width="100%" style="max-width:600px;border:1px solid #E5E7EB;">
  <tr><td style="background-color:{BRAND_NAVY};color:#FFFFFF;padding:18px 24px;">
    <div style="font-family:monospace;font-size:11px;letter-spacing:2px;text-transform:uppercase;color:{BRAND_AMBER};">New job application</div>
    <div style="font-family:Georgia,serif;font-size:20px;margin-top:4px;">{role}</div>
  </td></tr>
  <tr><td style="padding:24px;">
    <table cellpadding="0" cellspacing="0" border="0" width="100%" style="font-size:13px;">
      <tr><td style="color:{BRAND_GREY};padding:6px 0;width:90px;">Name</td><td style="padding:6px 0;">{app.get('name','')}</td></tr>
      <tr><td style="color:{BRAND_GREY};padding:6px 0;">Email</td><td style="padding:6px 0;"><a href="mailto:{app.get('email','')}" style="color:{BRAND_NAVY};">{app.get('email','')}</a></td></tr>
      <tr><td style="color:{BRAND_GREY};padding:6px 0;">Phone</td><td style="padding:6px 0;">{app.get('phone','')}</td></tr>
    </table>
    <div style="margin-top:20px;">
      <a href="{cv_link}" style="display:inline-block;background-color:{BRAND_NAVY};color:#FFFFFF;text-decoration:none;font-size:14px;font-weight:600;padding:12px 24px;">Open in Admin &rarr; Careers</a>
      <div style="margin-top:10px;font-size:12px;color:{BRAND_GREY};">The CV downloads from there. It is no longer a public link, so forwarding this email does not forward the applicant's personal data.</div>
    </div>
  </td></tr>
</table>
</body></html>
"""
    return await send_email(
        to=to,
        subject=f"New job application — {role} (from {app.get('name','')})",
        html=html,
        reply_to=app.get("email"),
    )


async def send_contact_admin_alert(msg: dict) -> bool:
    """Notify the internal inbox (+ the enquiry people) of a new contact-form enquiry; reply-to is the sender."""
    to = await _admin_plus_enquiries()
    if not to:
        return False
    subject = f"New enquiry — {msg.get('subject','General Inquiry')} (from {msg.get('name','')})"
    return await send_email(
        to=to,
        subject=subject,
        html=render_contact_admin_html(msg),
        reply_to=msg.get("email"),
    )


def render_contact_ack_html(msg: dict) -> str:
    """The visitor's own message is deliberately NOT echoed back.

    The contact form takes any email address, so an acknowledgement that
    repeats the message would let anyone use our domain to deliver text of
    their choosing to a stranger's inbox (a known contact-form relay abuse).
    The name is cut to one short word for the same reason.
    """
    who = _html.escape((msg.get("name") or "there").split(" ")[0][:40])
    return f"""\
<!DOCTYPE html><html><head><meta charset="utf-8"></head>
<body style="margin:0;padding:0;background-color:#F5F7FA;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:{BRAND_NAVY};">
<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="background-color:#F5F7FA;padding:40px 16px;">
  <tr><td align="center">
    <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="560" style="max-width:560px;background-color:#FFFFFF;border:1px solid #E5E7EB;">
      <tr><td style="background-color:{BRAND_NAVY};padding:28px 36px;color:#FFFFFF;">
        <div style="font-family:Georgia,serif;font-size:22px;">Oakbridge <span style="color:{BRAND_AMBER};">Publishing</span></div>
        <div style="font-family:monospace;text-transform:uppercase;letter-spacing:2px;font-size:11px;margin-top:6px;color:rgba(255,255,255,0.6);">We've received your message</div>
      </td></tr>
      <tr><td style="padding:36px 36px 8px;">
        <h1 style="margin:0;font-family:Georgia,serif;font-weight:normal;font-size:24px;color:{BRAND_NAVY};">Hi {who},</h1>
        <p style="margin:14px 0 0;font-size:15px;line-height:1.6;color:{BRAND_GREY};">
          Thanks for reaching out to Oakbridge Publishing. We've received your message and a
          member of our team will get back to you shortly.
        </p>
      </td></tr>
      <tr><td style="padding:24px 36px 36px;">
        <div style="border-top:1px solid #E5E7EB;padding-top:20px;font-size:12px;line-height:1.6;color:{BRAND_GREY};">
          To add anything to your message, simply reply to this email.
        </div>
      </td></tr>
    </table>
  </td></tr>
</table>
</body></html>
"""


async def send_contact_ack(msg: dict) -> bool:
    """Send a short 'we got your message' acknowledgment to the person who wrote in."""
    to = msg.get("email")
    if not to:
        return False
    import email_manager as em
    return await send_email(
        to=to,
        subject="We've received your message — Oakbridge Publishing",
        html=render_contact_ack_html(msg),
        kind="contact_ack",
        ctx={"first_name": em.first_name(msg.get("name"))},
    )


# ====== Unpaid order: the link that reopens it ======

def render_payment_link_html(order: dict, url: str) -> str:
    """Ask a customer to finish an order they started but did not pay for.

    Written to be ignorable. No countdown, no invented scarcity, no "last
    chance" — the order was abandoned, which is a thing people are allowed to
    do, and a publisher chasing a book sale like a debt collector reads badly.
    It says what happened, what it costs, how to finish, and that ignoring it
    is fine. That last line is what keeps it out of the spam folder and out of
    a complaint.

    It is also honest about stock: nothing is reserved by an unpaid order, and
    promising otherwise would be a promise the warehouse never agreed to.
    """
    esc = lambda v: _html.escape(str(v or ""))
    who = esc((order.get("full_name") or "there").split(" ")[0])
    rows = "".join(
        f'<tr><td style="padding:7px 0;font-size:14px;color:{BRAND_NAVY};">'
        f'<span style="font-family:monospace;color:{BRAND_GREY};">{int(it.get("quantity") or 1)}&times;</span> '
        f'{esc(it.get("title"))}'
        + (f'<div style="font-size:12px;color:{BRAND_GREY};">{esc(it.get("author"))}</div>' if it.get("author") else "")
        + "</td></tr>"
        for it in (order.get("items") or [])
    )
    total = f"{float(order.get('total') or 0):,.0f}"
    # One email for every unpaid order (declined, bounced or abandoned): the
    # customer wanted the books and the payment did not complete. Retrying the
    # same card usually fails the same way, so it names the other ways to pay,
    # and says plainly that a debit for an unsuccessful attempt comes back on
    # its own — the question that otherwise arrives as a support email.
    headline = f"Hi {who}, your payment didn&#8217;t go through."
    intro = ("Your order is with us but the payment was not completed, so we have not processed it yet. "
             "If one way of paying didn&#8217;t work, another usually does.")
    methods = (
        f'<tr><td style="padding:20px 36px 0;">'
        f'<div style="border:1px solid #E5E7EB;background:#F5F7FA;padding:14px 18px;font-size:14px;line-height:1.7;color:{BRAND_NAVY};">'
        f'<b>Try a different way to pay</b><br>'
        f'UPI (GPay, PhonePe, Paytm) &middot; another debit or credit card &middot; net banking &middot; wallet'
        f'</div></td></tr>'
    )
    refund = ("If money left your account for an unsuccessful attempt, your bank reverses it automatically, "
              "normally within 5&ndash;7 working days.<br>")
    return f"""\
<!DOCTYPE html><html><head><meta charset="utf-8"></head>
<body style="margin:0;padding:0;background-color:#F5F7FA;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:{BRAND_NAVY};">
<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="background-color:#F5F7FA;padding:40px 16px;">
  <tr><td align="center">
    <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="560" style="max-width:560px;background-color:#FFFFFF;border:1px solid #E5E7EB;">
      <tr><td style="background-color:{BRAND_NAVY};padding:28px 36px;color:#FFFFFF;">
        <div style="font-family:Georgia,serif;font-size:22px;">Oakbridge <span style="color:{BRAND_AMBER};">Publishing</span></div>
        <div style="font-family:monospace;text-transform:uppercase;letter-spacing:2px;font-size:11px;margin-top:6px;color:rgba(255,255,255,0.6);">Order {esc(order.get('order_number'))}</div>
      </td></tr>
      <tr><td style="padding:34px 36px 8px;">
        <h1 style="margin:0;font-family:Georgia,serif;font-weight:normal;font-size:23px;">{headline}</h1>
        <p style="margin:14px 0 0;font-size:15px;line-height:1.6;color:{BRAND_GREY};">
          {intro}
        </p>
      </td></tr>
      {methods}
      <tr><td style="padding:18px 36px 0;">
        <table cellpadding="0" cellspacing="0" border="0" width="100%" style="border-top:1px solid #E5E7EB;">{rows}</table>
        <div style="border-top:1px solid #E5E7EB;margin-top:10px;padding-top:12px;font-family:Georgia,serif;font-size:20px;">Total &#8377;{total}</div>
      </td></tr>
      <tr><td style="padding:26px 36px 0;">
        <a href="{url}" style="display:inline-block;background-color:{BRAND_NAVY};color:#FFFFFF;text-decoration:none;font-size:15px;font-weight:600;padding:14px 30px;">Pay another way</a>
      </td></tr>
      <tr><td style="padding:24px 36px 36px;">
        <div style="border-top:1px solid #E5E7EB;padding-top:20px;font-size:12px;line-height:1.7;color:{BRAND_GREY};">
          {refund}If you would rather not go ahead, ignore this &mdash; nothing has been charged and the
          order will simply lapse.<br>
          We have not reserved stock, so if a title sells out before you pay we will let you know.<br>
          This link works for 7 days. Any questions, just reply to this email.
        </div>
      </td></tr>
    </table>
  </td></tr>
</table>
</body></html>
"""


def render_last_chance_html(order: dict, url: str, days: int = 7) -> str:
    """Sent when an unpaid (bounced) order is written off: one last, warm nudge.

    It leans on what the reader stands to lose — and every one of those things
    is TRUE, which is the line this email must not cross: nothing is reserved
    for an unpaid order (so the copies really do go back on sale), the link
    really does expire in `days` (payments.PAYMENT_LINK_TTL_DAYS), and the order really is
    closing. No invented countdown, no fake "only 2 left": a made-up scarcity
    claim is a consumer-protection problem and the fastest way to the spam
    folder, and an Oakbridge reader who catches one stops trusting the rest.
    """
    esc = lambda v: _html.escape(str(v or ""))
    who = esc((order.get("full_name") or "there").split(" ")[0])
    items = order.get("items") or []
    rows = "".join(
        f'<tr><td style="padding:7px 0;font-size:14px;color:{BRAND_NAVY};">'
        f'<span style="font-family:monospace;color:{BRAND_GREY};">{int(it.get("quantity") or 1)}&times;</span> '
        f'{esc(it.get("title"))}'
        + (f'<div style="font-size:12px;color:{BRAND_GREY};">{esc(it.get("author"))}</div>' if it.get("author") else "")
        + "</td></tr>"
        for it in items
    )
    total = f"{float(order.get('total') or 0):,.0f}"
    books = "these books" if len(items) != 1 else "this book"
    bullet = lambda t: (f'<tr><td style="padding:6px 0;font-size:14px;line-height:1.6;color:{BRAND_NAVY};">'
                        f'<span style="color:{BRAND_AMBER};">&#9679;</span>&nbsp; {t}</td></tr>')
    return f"""\
<!DOCTYPE html><html><head><meta charset="utf-8"></head>
<body style="margin:0;padding:0;background-color:#F5F7FA;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:{BRAND_NAVY};">
<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="background-color:#F5F7FA;padding:40px 16px;">
  <tr><td align="center">
    <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="560" style="max-width:560px;background-color:#FFFFFF;border:1px solid #E5E7EB;">
      <tr><td style="background-color:{BRAND_NAVY};padding:28px 36px;color:#FFFFFF;">
        <div style="font-family:Georgia,serif;font-size:22px;">Oakbridge <span style="color:{BRAND_AMBER};">Publishing</span></div>
        <div style="font-family:monospace;text-transform:uppercase;letter-spacing:2px;font-size:11px;margin-top:6px;color:rgba(255,255,255,0.6);">Order {esc(order.get('order_number'))} &middot; Last chance</div>
      </td></tr>
      <tr><td style="padding:34px 36px 8px;">
        <h1 style="margin:0;font-family:Georgia,serif;font-weight:normal;font-size:23px;">Hi {who}, don&#8217;t let {books} slip away.</h1>
        <p style="margin:14px 0 0;font-size:15px;line-height:1.6;color:{BRAND_GREY};">
          Your order never completed payment, so we are closing it. Before we do, here is one last link &mdash;
          it reopens your order exactly as you left it, with your books and address already filled in.
        </p>
      </td></tr>
      <tr><td style="padding:18px 36px 0;">
        <table cellpadding="0" cellspacing="0" border="0" width="100%" style="border-top:1px solid #E5E7EB;">{rows}</table>
        <div style="border-top:1px solid #E5E7EB;margin-top:10px;padding-top:12px;font-family:Georgia,serif;font-size:20px;">Total &#8377;{total}</div>
      </td></tr>
      <tr><td style="padding:22px 36px 0;">
        <div style="font-family:monospace;text-transform:uppercase;letter-spacing:1.6px;font-size:10px;color:{BRAND_GREY};margin-bottom:6px;">What you&#8217;d be missing</div>
        <table cellpadding="0" cellspacing="0" border="0" width="100%">
          {bullet("<b>Your copies go back on sale.</b> Nothing is held for an unpaid order, and popular titles and new editions do sell through.")}
          {bullet("<b>Straight from the publisher.</b> Genuine Oakbridge copies, packed by our own team &mdash; not a reseller&#8217;s stock.")}
          {bullet("<b>Real people behind your order.</b> A question about delivery, a GST invoice or a bulk quantity? Reply and we answer it ourselves.")}
          {bullet(f"<b>This link closes in {int(days)} days.</b> After that the order is gone and you would start again from scratch.")}
        </table>
      </td></tr>
      <tr><td style="padding:26px 36px 0;">
        <a href="{url}" style="display:inline-block;background-color:{BRAND_NAVY};color:#FFFFFF;text-decoration:none;font-size:15px;font-weight:600;padding:14px 30px;">Complete my order</a>
        <div style="font-size:13px;color:{BRAND_GREY};margin-top:10px;">Pay by UPI, card, net banking or wallet &mdash; if one didn&#8217;t work before, another usually does.</div>
      </td></tr>
      <tr><td style="padding:24px 36px 36px;">
        <div style="border-top:1px solid #E5E7EB;padding-top:20px;font-size:12px;line-height:1.7;color:{BRAND_GREY};">
          If money left your account for an unsuccessful attempt, your bank reverses it automatically, normally within 5&ndash;7 working days.<br>
          Changed your mind? No need to do anything &mdash; nothing has been charged.<br>
          Any questions, just reply to this email.
        </div>
      </td></tr>
    </table>
  </td></tr>
</table>
</body></html>
"""


async def send_last_chance(order: dict, url: str, days: int = 7) -> bool:
    """Write-off of an unpaid order (Admin → Orders): render_last_chance_html."""
    to = order.get("email")
    if not to:
        return False
    import email_manager as em
    items = order.get("items") or []
    what = "your books" if len(items) != 1 else "your book"
    return await send_email(
        to=to,
        subject=f"Last chance: {what} are waiting \u2014 {order.get('order_number','')}" if len(items) != 1
        else f"Last chance: {what} is waiting \u2014 {order.get('order_number','')}",
        html=render_last_chance_html(order, url, days),
        kind="order_last_chance",
        ctx=em.order_ctx(order),
    )


async def send_payment_link(order: dict, url: str) -> bool:
    """Email the reopened order's payment link (render_payment_link_html)."""
    to = order.get("email")
    if not to:
        return False
    import email_manager as em
    return await send_email(
        to=to,
        subject=f"Your payment didn\u2019t go through \u2014 try another way \u2014 {order.get('order_number','')}",
        html=render_payment_link_html(order, url),
        kind="payment_link",
        ctx=em.order_ctx(order),
    )


def render_payment_nudge_html(order: dict, url: str, facts: dict, step: int = 1) -> str:
    """Automated reminder to finish an unpaid order (growth.run_automations,
    rules in payment_nudge_core). Built to pull the reader back to the order —
    urgency, the books, a one-click button — with ONLY true urgency: every
    "only N left", "N readers bought this", delivery date and link expiry is
    read from our data at send time (payment_nudge_core.nudge_facts). Nothing
    is reserved by an unpaid order, so it never says "held for you"."""
    esc = lambda v: _html.escape(str(v or ""))
    who = esc((order.get("full_name") or "there").split(" ")[0])
    items = facts.get("items") or []
    one = len(items) == 1
    if step == 1:
        headline = f"{who}, your order is one step from done."
        intro = ("You were checking out a moment ago and the payment didn&#8217;t complete, so nothing has been charged. "
                 f"{'Your book is' if one else 'Your books are'} one click away &mdash; your details are already filled in.")
        cta = "Finish my order"
    else:
        headline = f"Still want {'it' if one else 'them'}, {who}?"
        intro = ("Your order is still open, but we don&#8217;t hold copies for unpaid orders &mdash; once they sell, "
                 "they&#8217;re gone until the next print run. Finish in one click while they&#8217;re in stock.")
        cta = "Complete my order now"
    rows = []
    for it in items:
        badges = []
        if not it.get("available"):
            badges.append(f'<span style="color:{BRAND_RED};font-weight:700;">Just sold out &mdash; reply and we&#8217;ll tell you when it&#8217;s back</span>')
        if it.get("low"):
            badges.append(f'<span style="color:{BRAND_RED};font-weight:700;">&#9888; Only {int(it["low"])} left in stock</span>')
        if it.get("popular"):
            badges.append(f'<span style="color:#B45309;font-weight:700;">&#128293; {int(it["popular"])} readers bought this in the last 30 days</span>')
        cover = media_url(it.get("cover") or "")
        img = (f'<img src="{esc(cover)}" alt="" width="64" style="display:block;width:64px;height:auto;border:0;">' if cover else "")
        price = f"&#8377;{float(it.get('price') or 0):,.0f}" if it.get("price") else ""
        rows.append(
            f'<tr><td width="76" valign="top" style="padding:12px 0;">{img}</td>'
            f'<td valign="top" style="padding:12px 0 12px 12px;font-size:15px;color:{BRAND_NAVY};">'
            f'<div style="font-family:Georgia,serif;font-size:17px;line-height:1.3;">{esc(it.get("title"))}</div>'
            + (f'<div style="font-size:12px;color:{BRAND_GREY};padding-top:2px;">{esc(it.get("author"))}</div>' if it.get("author") else "")
            + f'<div style="font-size:13px;padding-top:4px;">{int(it.get("quantity") or 1)} &times; {price}</div>'
            + "".join(f'<div style="font-size:13px;padding-top:4px;">{b}</div>' for b in badges)
            + "</td></tr>")
    total = f"{float(order.get('total') or 0):,.0f}"
    perks = [f"&#10003; <b>Free delivery</b>" + (f" &mdash; arrives by <b>{esc(facts['delivered_by'])}</b> if you order today" if facts.get("delivered_by") else ""),
             "&#10003; Pay by UPI, card or net banking &mdash; secured by Razorpay",
             "&#10003; Nothing has been charged yet"]
    return f"""\
<!DOCTYPE html><html><head><meta charset="utf-8"></head>
<body style="margin:0;padding:0;background-color:#F5F7FA;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:{BRAND_NAVY};">
<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="background-color:#F5F7FA;padding:40px 16px;">
  <tr><td align="center">
    <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="560" style="max-width:560px;background-color:#FFFFFF;border:1px solid #E5E7EB;">
      <tr><td style="background-color:{BRAND_NAVY};padding:24px 36px;color:#FFFFFF;">
        <div style="font-family:Georgia,serif;font-size:22px;">Oakbridge <span style="color:{BRAND_AMBER};">Publishing</span></div>
        <div style="font-family:monospace;text-transform:uppercase;letter-spacing:2px;font-size:11px;margin-top:6px;color:rgba(255,255,255,0.6);">Order {esc(order.get('order_number'))} &middot; awaiting payment</div>
      </td></tr>
      <tr><td style="padding:32px 36px 4px;">
        <h1 style="margin:0;font-family:Georgia,serif;font-weight:normal;font-size:25px;line-height:1.25;">{headline}</h1>
        <p style="margin:12px 0 0;font-size:15px;line-height:1.6;color:{BRAND_GREY};">{intro}</p>
      </td></tr>
      <tr><td style="padding:22px 36px 0;">
        <a href="{url}" style="display:inline-block;background-color:{BRAND_RED};color:#FFFFFF;text-decoration:none;font-size:16px;font-weight:700;padding:15px 34px;">{cta} &rarr;</a>
      </td></tr>
      <tr><td style="padding:18px 36px 0;">
        <table cellpadding="0" cellspacing="0" border="0" width="100%" style="border-top:1px solid #E5E7EB;">{''.join(rows)}</table>
        <div style="border-top:1px solid #E5E7EB;padding-top:12px;font-family:Georgia,serif;font-size:20px;">Total &#8377;{total}</div>
      </td></tr>
      <tr><td style="padding:18px 36px 0;">
        <div style="background:#F5F7FA;border:1px solid #E5E7EB;padding:14px 18px;font-size:14px;line-height:1.9;">{'<br>'.join(perks)}</div>
      </td></tr>
      <tr><td style="padding:22px 36px 0;" align="center">
        <a href="{url}" style="display:inline-block;background-color:{BRAND_NAVY};color:#FFFFFF;text-decoration:none;font-size:15px;font-weight:600;padding:13px 30px;">{cta}</a>
      </td></tr>
      <tr><td style="padding:22px 36px 32px;">
        <div style="border-top:1px solid #E5E7EB;padding-top:18px;font-size:12px;line-height:1.7;color:{BRAND_GREY};">
          This link opens your order on any device and works until {esc(facts.get('link_until'))}.
          If a payment method failed, another usually works &mdash; UPI, a different card or net banking.<br>
          Changed your mind? Ignore this &mdash; nothing is charged and the order simply lapses. Questions? Just reply.
        </div>
      </td></tr>
    </table>
  </td></tr>
</table>
</body></html>
"""


async def send_payment_nudge(order: dict, url: str, facts: dict, step: int, subject: str) -> bool:
    """Automated unpaid-order reminder #1 / #2 (growth.run_automations)."""
    to = order.get("email")
    if not to:
        return False
    import email_manager as em
    return await send_email(to=to, subject=subject, html=render_payment_nudge_html(order, url, facts, step),
                            kind="payment_reminder", ctx=em.order_ctx(order))


def render_new_edition_html(new: dict, old: dict, url: str) -> str:
    """The one-time "new edition is out" alert (wishlist.adm_send_edition_alerts)."""
    esc = lambda v: _html.escape(str(v or ""))  # noqa: E731
    cover = media_url(new.get("cover_image") or "")
    img = f'<img src="{esc(cover)}" alt="" width="120" style="display:block;width:120px;height:auto;border:0;">' if cover else ""
    price = f"&#8377;{float(new.get('price') or 0):,.0f}" if new.get("price") else ""
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"></head>
<body style="margin:0;background:#F5F7FA;font-family:-apple-system,Segoe UI,Roboto,sans-serif;color:{BRAND_NAVY};">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="padding:36px 16px;"><tr><td align="center">
<table role="presentation" width="560" cellpadding="0" cellspacing="0" style="max-width:560px;background:#fff;border:1px solid #E5E7EB;">
<tr><td style="background:{BRAND_NAVY};padding:24px 32px;color:#fff;font-family:Georgia,serif;font-size:22px;">Oakbridge <span style="color:{BRAND_AMBER};">Publishing</span></td></tr>
<tr><td style="padding:30px 32px 6px;"><h1 style="margin:0;font-family:Georgia,serif;font-weight:normal;font-size:24px;">The new edition is out</h1>
<p style="margin:10px 0 0;font-size:15px;line-height:1.6;color:{BRAND_GREY};">You asked us to tell you when a new edition of <b>{esc(old.get("title"))}</b> was published. Here it is:</p></td></tr>
<tr><td style="padding:18px 32px;"><table role="presentation" cellpadding="0" cellspacing="0"><tr><td width="130" valign="top">{img}</td>
<td valign="top" style="padding-left:16px;"><div style="font-family:Georgia,serif;font-size:19px;line-height:1.3;">{esc(new.get("title"))}</div>
<div style="font-size:13px;color:{BRAND_GREY};padding-top:4px;">{esc(new.get("author"))}</div>
<div style="font-size:17px;font-weight:700;padding-top:8px;">{price}</div></td></tr></table></td></tr>
<tr><td style="padding:4px 32px 30px;"><a href="{esc(url)}" style="display:inline-block;background:#CC0033;color:#fff;text-decoration:none;font-weight:700;padding:14px 30px;">See the new edition &rarr;</a>
<p style="margin:22px 0 0;font-size:12px;line-height:1.7;color:{BRAND_GREY};">Free delivery on every order. This was a one-time alert — you won't get another about this book.</p></td></tr>
</table></td></tr></table></body></html>"""


# ====== Dispatch: the courier has it ======
#
# Couriers change their URL schemes without warning, so a wrong link is worse
# than none — it sends a customer to a 404 while holding a number that works
# perfectly well pasted into the courier's own site. Only patterns worth
# trusting are listed; everything else shows the number and names the courier.
_TRACK_URLS = {
    "bluedart": "https://www.bluedart.com/tracking?trackFor=0&trackNo={id}",
    "delhivery": "https://www.delhivery.com/track/package/{id}",
    "dtdc": "https://www.dtdc.in/tracking/tracking_results.asp?strCnno={id}",
    "india post": "https://www.indiapost.gov.in/_layouts/15/dop.portal.tracking/trackconsignment.aspx",
    "xpressbees": "https://www.xpressbees.com/track?awb={id}",
}


def tracking_url(courier: str, tracking_id: str) -> str:
    key = str(courier or "").strip().lower()
    tid = str(tracking_id or "").strip()
    tpl = _TRACK_URLS.get(key)
    return tpl.format(id=tid) if tpl and tid else ""


def render_order_dispatched_html(order: dict, note: str = "") -> str:
    """Tell the customer the courier has collected their order.

    Separate from the generic status email because this one carries the single
    fact the customer actually wants — the consignment number — and burying that
    in a paragraph is how support tickets get created. It leads with the number,
    at a size you can read on a phone and select with a long press.
    """
    esc = lambda v: _html.escape(str(v or ""))
    who = esc((order.get("full_name") or "there").split(" ")[0])
    # A gift order says whose door it is going to — the buyer's real question.
    _ship = shipping_address(order)
    headline = (
        f"Hi {who}, your gift to {esc(_ship['name'].split(' ')[0])} is on its way."
        if _ship.get("is_gift") and _ship.get("name")
        else f"Hi {who}, your order is on its way."
    )
    courier = str(order.get("courier") or "").strip()
    tid = str(order.get("tracking_id") or "").strip()
    url = tracking_url(courier, tid)
    num = esc(order.get("order_number"))

    link_row = (
        f'<tr><td style="padding:18px 36px 0;">'
        f'<a href="{url}" style="display:inline-block;background-color:{BRAND_NAVY};color:#FFFFFF;'
        f'text-decoration:none;font-size:14px;font-weight:600;padding:12px 26px;">Track this shipment</a>'
        f"</td></tr>"
        if url else ""
    )
    note_row = (
        f'<tr><td style="padding:18px 36px 0;font-size:14px;line-height:1.6;color:{BRAND_GREY};">'
        f'{esc(note).replace(chr(10), "<br>")}</td></tr>'
        if str(note or "").strip() else ""
    )

    return f"""\
<!DOCTYPE html><html><head><meta charset="utf-8"></head>
<body style="margin:0;padding:0;background-color:#F5F7FA;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:{BRAND_NAVY};">
<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="background-color:#F5F7FA;padding:40px 16px;">
  <tr><td align="center">
    <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="560" style="max-width:560px;background-color:#FFFFFF;border:1px solid #E5E7EB;">
      <tr><td style="background-color:{BRAND_NAVY};padding:28px 36px;color:#FFFFFF;">
        <div style="font-family:Georgia,serif;font-size:22px;">Oakbridge <span style="color:{BRAND_AMBER};">Publishing</span></div>
        <div style="font-family:monospace;text-transform:uppercase;letter-spacing:2px;font-size:11px;margin-top:6px;color:rgba(255,255,255,0.6);">Order {num} &middot; Dispatched</div>
      </td></tr>
      <tr><td style="padding:34px 36px 0;">
        <h1 style="margin:0;font-family:Georgia,serif;font-weight:normal;font-size:23px;">{headline}</h1>
        <p style="margin:14px 0 0;font-size:15px;line-height:1.6;color:{BRAND_GREY};">
          {esc(courier) or "The courier"} has collected your order from us.
        </p>
      </td></tr>
      <tr><td style="padding:20px 36px 0;">
        <div style="border:1px solid #E5E7EB;background:#F5F7FA;padding:16px 18px;">
          <div style="font-family:monospace;text-transform:uppercase;letter-spacing:1.6px;font-size:10px;color:{BRAND_GREY};">Tracking number</div>
          <div style="font-family:monospace;font-size:22px;letter-spacing:1px;color:{BRAND_NAVY};margin-top:6px;word-break:break-all;">{esc(tid)}</div>
          {f'<div style="font-size:12px;color:{BRAND_GREY};margin-top:8px;">Courier: {esc(courier)}</div>' if courier else ""}
        </div>
      </td></tr>
      {link_row}
      {note_row}
      {asterisk_row(order, "Where is it now?")}
      <tr><td style="padding:26px 36px 36px;">
        <div style="border-top:1px solid #E5E7EB;padding-top:20px;font-size:12px;line-height:1.7;color:{BRAND_GREY};">
          Tracking can take a few hours to show movement after collection.<br>
          Anything unexpected, reply to this email with your order number and we will chase it.
        </div>
      </td></tr>
    </table>
  </td></tr>
</table>
</body></html>
"""


async def send_order_dispatched(order: dict, note: str = "") -> bool:
    """Email the dispatch notice (render_order_dispatched_html)."""
    to = order.get("email")
    if not to:
        return False
    import email_manager as em
    return await send_email(
        to=to,
        subject=f"Your Oakbridge order has been dispatched \u2014 {order.get('order_number','')}",
        html=render_order_dispatched_html(order, note),
        kind="dispatched",
        ctx=em.order_ctx(order),
    )


# ====== Manuscript submissions ======
#
# Until now a submission was written to the database and nothing else happened:
# no internal alert, and no acknowledgement to the author. A prospective author
# is the most valuable lead this site receives, and one could sit unread for as
# long as it took someone to remember to open Admin → Submissions.

# Stored as slugs; spelled out for humans reading the email.
_SUBMISSION_CATEGORIES = {
    "school": "School",
    "higher-ed": "Higher Education",
    "professional": "Professional",
    "test-prep": "Test Preparation",
    "children": "Children's",
    "other": "Other",
}


def _category_label(slug: str) -> str:
    key = str(slug or "").strip().lower()
    return _SUBMISSION_CATEGORIES.get(key, (slug or "—").replace("-", " ").title())


def render_submission_admin_html(sub: dict) -> str:
    esc = lambda v: _html.escape(str(v or ""))
    para = lambda v: esc(v).replace("\n", "<br>") or "—"
    words = int(sub.get("word_count") or 0)
    rows = [
        ("Author", esc(sub.get("name"))),
        ("Email", f'<a href="mailto:{esc(sub.get("email"))}" style="color:{BRAND_NAVY};">{esc(sub.get("email"))}</a>'),
        ("Phone", esc(sub.get("phone")) or "—"),
        ("Affiliation", esc(sub.get("affiliation")) or "—"),
        ("Category", esc(_category_label(sub.get("category")))),
        ("Length", f"{words:,} words" if words else "—"),
    ]
    rows_html = "".join(
        f'<tr><td style="color:{BRAND_GREY};padding:6px 0;width:100px;vertical-align:top;">{k}</td>'
        f'<td style="padding:6px 0;">{v}</td></tr>'
        for k, v in rows
    )
    bio = para(sub.get("bio"))
    bio_block = (
        f'<div style="margin-top:18px;"><div style="font-family:monospace;text-transform:uppercase;'
        f'letter-spacing:1.5px;font-size:10px;color:{BRAND_GREY};">About the author</div>'
        f'<div style="margin-top:8px;font-size:13px;line-height:1.6;color:{BRAND_NAVY};">{bio}</div></div>'
        if bio != "—" else ""
    )
    # SITE_URL is dashboard-set (sync: false) and absent from backend/.env, so it
    # can legitimately be empty. A root-relative href in an email is dead — clients
    # resolve it against the webmail origin — so the button is omitted rather than
    # shipped broken. Every other renderer here guards the same way.
    cta = (
        f'<div style="margin-top:22px;"><a href="{SITE_URL}/admin/submissions" '
        f'style="display:inline-block;background-color:{BRAND_NAVY};color:#FFFFFF;text-decoration:none;'
        f'font-size:14px;font-weight:600;padding:12px 24px;">Open in admin</a></div>'
        if SITE_URL else ""
    )
    return f"""\
<!DOCTYPE html><html><head><meta charset="utf-8"></head>
<body style="margin:0;padding:24px;background-color:#FFFFFF;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:{BRAND_NAVY};">
<table cellpadding="0" cellspacing="0" border="0" width="100%" style="max-width:600px;border:1px solid #E5E7EB;">
  <tr><td style="background-color:{BRAND_NAVY};color:#FFFFFF;padding:18px 24px;">
    <div style="font-family:monospace;font-size:11px;letter-spacing:2px;text-transform:uppercase;color:{BRAND_AMBER};">New manuscript submission</div>
    <div style="font-family:Georgia,serif;font-size:20px;margin-top:6px;">{esc(sub.get('working_title'))}</div>
  </td></tr>
  <tr><td style="padding:24px;">
    <table cellpadding="0" cellspacing="0" border="0" width="100%" style="font-size:13px;">{rows_html}</table>
    <div style="margin-top:20px;">
      <div style="font-family:monospace;text-transform:uppercase;letter-spacing:1.5px;font-size:10px;color:{BRAND_GREY};">Synopsis</div>
      <div style="margin-top:8px;padding:14px 16px;background:#F5F7FA;border:1px solid #E5E7EB;font-size:13px;line-height:1.6;color:{BRAND_NAVY};">{para(sub.get('synopsis'))}</div>
    </div>
    {bio_block}
    {cta}
    <div style="margin-top:18px;font-size:12px;color:{BRAND_GREY};">Reply directly to this email to respond to {esc(sub.get('name')) or 'the author'}.</div>
  </td></tr>
</table>
</body></html>
"""


async def send_submission_admin(sub: dict) -> bool:
    """Notify the internal inbox(es) (+ the enquiry people) of a new manuscript; reply-to is the author."""
    to = await _admin_plus_enquiries()
    if not to:
        return False
    return await send_email(
        to=to,
        subject=f"New manuscript — {sub.get('working_title','Untitled')} (from {sub.get('name','')})",
        html=render_submission_admin_html(sub),
        reply_to=sub.get("email"),
    )


def render_submission_ack_html(sub: dict) -> str:
    esc = lambda v: _html.escape(str(v or ""))
    who = esc((sub.get("name") or "there").split(" ")[0])
    return f"""\
<!DOCTYPE html><html><head><meta charset="utf-8"></head>
<body style="margin:0;padding:0;background-color:#F5F7FA;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:{BRAND_NAVY};">
<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="background-color:#F5F7FA;padding:40px 16px;">
  <tr><td align="center">
    <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="560" style="max-width:560px;background-color:#FFFFFF;border:1px solid #E5E7EB;">
      <tr><td style="background-color:{BRAND_NAVY};padding:28px 36px;color:#FFFFFF;">
        <div style="font-family:Georgia,serif;font-size:22px;">Oakbridge <span style="color:{BRAND_AMBER};">Publishing</span></div>
        <div style="font-family:monospace;text-transform:uppercase;letter-spacing:2px;font-size:11px;margin-top:6px;color:rgba(255,255,255,0.6);">Your manuscript has reached us</div>
      </td></tr>
      <tr><td style="padding:36px 36px 8px;">
        <h1 style="margin:0;font-family:Georgia,serif;font-weight:normal;font-size:24px;color:{BRAND_NAVY};">Thank you, {who}.</h1>
        <p style="margin:14px 0 0;font-size:15px;line-height:1.6;color:{BRAND_GREY};">
          Your proposal has been received and passed to our editorial team. Every manuscript is
          read properly rather than screened, so a considered reply takes a little time — but you
          will hear from us either way.
        </p>
      </td></tr>
      <tr><td style="padding:16px 36px 8px;">
        <div style="font-family:monospace;text-transform:uppercase;letter-spacing:1.5px;font-size:10px;color:{BRAND_GREY};">Submitted</div>
        <div style="margin-top:8px;padding:14px 16px;background:#F5F7FA;border:1px solid #E5E7EB;">
          <div style="font-family:Georgia,serif;font-size:17px;color:{BRAND_NAVY};">{esc(sub.get('working_title'))}</div>
          <div style="font-size:13px;color:{BRAND_GREY};margin-top:4px;">{esc(_category_label(sub.get('category')))}</div>
        </div>
      </td></tr>
      <tr><td style="padding:24px 36px 36px;">
        <div style="border-top:1px solid #E5E7EB;padding-top:20px;font-size:12px;line-height:1.6;color:{BRAND_GREY};">
          To add to your submission or correct anything, simply reply to this email.
        </div>
      </td></tr>
    </table>
  </td></tr>
</table>
</body></html>
"""


async def send_submission_ack(sub: dict) -> bool:
    """Confirm to the author that their manuscript arrived."""
    to = sub.get("email")
    if not to:
        return False
    # Not sent anywhere today: submissions get the proposal-form reply instead
    # (features.py). Kept for an admin "resend" if one is ever wanted.
    return await send_email(
        to=to,
        subject="We've received your manuscript — Oakbridge Publishing",
        html=render_submission_ack_html(sub),
    )


# ====== Publishing enquiry: reply with the Book Proposal Form ======

PUBLISHING_ENQUIRY_SUBJECT = "Thank You for Your Publishing Enquiry"
PROPOSAL_FORM_PATH = os.path.join(os.path.dirname(__file__), "assets", "Book_Proposal_Form.docx")
PROPOSAL_FORM_NAME = "OakBridge Book Proposal Form.docx"

# The editorial team's wording, verbatim. Kept as data rather than inlined in the
# HTML so the plain text and the rendered email cannot drift apart.
PUBLISHING_ENQUIRY_PARAGRAPHS = (
    "Thank you for your interest in publishing your book with OakBridge Publishing.",
    "To help us evaluate your proposal and manuscript, we request you to kindly share the following:",
)
PUBLISHING_ENQUIRY_ITEMS = (
    ("Duly filled Book Proposal Form", " – attached with this email."),
    ("Sample Chapter", " of the proposed book for our editorial review."),
)
PUBLISHING_ENQUIRY_CLOSING = (
    "Once we receive the completed proposal form and sample chapter, our editorial team will "
    "review the submission and get back to you with the next steps.",
    "We appreciate your interest in working with OakBridge Publishing and look forward to "
    "receiving your submission.",
)


def render_publishing_enquiry_html() -> str:
    p = lambda s: (  # noqa: E731
        f'<p style="margin:0 0 14px;font-size:15px;line-height:1.6;color:{BRAND_GREY};">{s}</p>'
    )
    items = "".join(
        f'<li style="margin:0 0 6px;"><strong style="color:{BRAND_NAVY};">{a}</strong>{b}</li>'
        for a, b in PUBLISHING_ENQUIRY_ITEMS
    )
    return f"""\
<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"></head>
<body style="margin:0;padding:0;background-color:#F5F7FA;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:{BRAND_NAVY};">
<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="background-color:#F5F7FA;padding:40px 16px;">
  <tr><td align="center">
    <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="560" style="max-width:560px;background-color:#FFFFFF;border:1px solid #E5E7EB;">
      <tr><td style="background-color:{BRAND_NAVY};padding:28px 36px;color:#FFFFFF;">
        <div style="font-family:Georgia,serif;font-size:22px;">Oakbridge <span style="color:{BRAND_AMBER};">Publishing</span></div>
        <div style="font-family:monospace;text-transform:uppercase;letter-spacing:2px;font-size:11px;margin-top:6px;color:rgba(255,255,255,0.6);">Publishing enquiry</div>
      </td></tr>
      <tr><td style="padding:36px 36px 8px;">
        {p("Dear Author,")}
        {"".join(p(s) for s in PUBLISHING_ENQUIRY_PARAGRAPHS)}
        <ol style="margin:0 0 16px;padding-left:22px;font-size:15px;line-height:1.6;color:{BRAND_GREY};">{items}</ol>
        {"".join(p(s) for s in PUBLISHING_ENQUIRY_CLOSING)}
        <p style="margin:22px 0 0;font-size:15px;line-height:1.6;color:{BRAND_GREY};">Warm regards,<br>
        <strong style="color:{BRAND_NAVY};">Editorial Team</strong><br>OakBridge Publishing Pvt. Ltd.</p>
      </td></tr>
      <tr><td style="padding:24px 36px 36px;">
        <p style="margin:0;font-size:12px;color:{BRAND_GREY};">Reply to this email with your completed form and sample chapter, or write to <a href="mailto:info@oakbridge.in" style="color:{BRAND_NAVY};">info@oakbridge.in</a>.</p>
      </td></tr>
    </table>
  </td></tr>
</table>
</body></html>
"""


async def send_publishing_enquiry_reply(to: str) -> bool:
    """Auto-reply to a publishing enquiry, with the Book Proposal Form attached.

    Sent for every manuscript submission, and for contact messages whose subject
    is "Manuscript Submission" — NOT for every contact message: the same form is
    used for orders, support and press, and "Dear Author … your publishing
    enquiry" is the wrong reply to someone asking where their parcel is.

    If the form file is missing from the deploy the email still goes, without
    the attachment, and the failure is logged — an acknowledgement with a
    missing attachment is recoverable, silence is not.
    """
    if not to:
        return False
    attachments = None
    try:
        with open(PROPOSAL_FORM_PATH, "rb") as fh:
            attachments = [(PROPOSAL_FORM_NAME, fh.read())]
    except OSError:
        logger.error("Book proposal form missing at %s — sending without it", PROPOSAL_FORM_PATH)
    return await send_email(
        to=to,
        subject=PUBLISHING_ENQUIRY_SUBJECT,
        html=render_publishing_enquiry_html(),
        reply_to=os.environ.get("EDITORIAL_REPLY_TO") or "info@oakbridge.in",
        attachments=attachments,
        kind="publishing_enquiry",
        ctx={},
    )


# ====== Account welcome (on signup) ======

def render_account_welcome_html(name: str) -> str:
    who = _html.escape((name or "there").split(" ")[0])
    site = os.environ.get("SITE_URL", "https://oakbridge.in").rstrip("/")
    return f"""\
<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"></head>
<body style="margin:0;padding:0;background-color:#F5F7FA;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:{BRAND_NAVY};">
<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="background-color:#F5F7FA;padding:40px 16px;">
  <tr><td align="center">
    <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="560" style="max-width:560px;background-color:#FFFFFF;border:1px solid #E5E7EB;">
      <tr><td style="background-color:{BRAND_NAVY};padding:28px 36px;color:#FFFFFF;">
        <div style="font-family:Georgia,serif;font-size:22px;">Oakbridge <span style="color:{BRAND_AMBER};">Publishing</span></div>
        <div style="font-family:monospace;text-transform:uppercase;letter-spacing:2px;font-size:11px;margin-top:6px;color:rgba(255,255,255,0.6);">Welcome</div>
      </td></tr>
      <tr><td style="padding:36px 36px 8px;">
        <h1 style="margin:0;font-family:Georgia,serif;font-weight:normal;font-size:26px;color:{BRAND_NAVY};">Welcome, {who}.</h1>
        <p style="margin:16px 0 0;font-size:15px;line-height:1.6;color:{BRAND_GREY};">Your Oakbridge account is ready — welcome to a library built for the intellectually curious. Here's what you can do from here:</p>
        <table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin:16px 0 4px;">
          <tr><td style="color:{BRAND_AMBER};font-size:16px;vertical-align:top;padding:0 10px 8px 0;line-height:1.5;">&#10003;</td><td style="font-size:15px;line-height:1.5;color:{BRAND_GREY};padding-bottom:8px;"><strong style="color:{BRAND_NAVY};">Order</strong> your favourite law, tax, academic &amp; reference titles</td></tr>
          <tr><td style="color:{BRAND_AMBER};font-size:16px;vertical-align:top;padding:0 10px 8px 0;line-height:1.5;">&#10003;</td><td style="font-size:15px;line-height:1.5;color:{BRAND_GREY};padding-bottom:8px;"><strong style="color:{BRAND_NAVY};">Rate &amp; review</strong> the books you read — and guide fellow readers</td></tr>
          <tr><td style="color:{BRAND_AMBER};font-size:16px;vertical-align:top;padding:0 10px 0 0;line-height:1.5;">&#10003;</td><td style="font-size:15px;line-height:1.5;color:{BRAND_GREY};"><strong style="color:{BRAND_NAVY};">Track &amp; reorder</strong> — follow every order and restock your shelf in one click</td></tr>
        </table>
        <p style="margin:18px 0 0;font-size:15px;line-height:1.6;color:{BRAND_GREY};">Your next great read is a click away.</p>
      </td></tr>
      <tr><td style="padding:20px 36px 8px;">
        <a href="{site}/books" style="display:inline-block;background-color:{BRAND_NAVY};color:#FFFFFF;text-decoration:none;font-size:14px;font-weight:600;padding:14px 28px;">Browse the bookstore</a>
      </td></tr>
      <tr><td style="padding:24px 36px 36px;">
        <p style="margin:0;font-size:12px;color:{BRAND_GREY};">Questions? Reach us at <a href="mailto:info@oakbridge.in" style="color:{BRAND_NAVY};">info@oakbridge.in</a>. Oakbridge Publishing, B3 Tower, Spaze i-Tech Park, Sector 49, Gurugram, Haryana 122018.</p>
      </td></tr>
    </table>
  </td></tr>
</table>
</body></html>
"""


async def send_account_welcome(to: str, name: str) -> bool:
    """Welcome email sent right after signup. Best-effort."""
    if not to:
        return False
    import email_manager as em
    return await send_email(to=to, subject="Welcome to Oakbridge Publishing", html=render_account_welcome_html(name),
                            kind="welcome", ctx={"first_name": em.first_name(name)})


# ====== Order status update (admin changes order status) ======

_STATUS_COPY = {
    "confirmed": ("Order confirmed", "Your order is confirmed and will be prepared for dispatch shortly."),
    "processing": ("Your order is being prepared", "We're packing your books — they'll be on their way soon."),
    "shipped": ("Your order has shipped", "Your books are on their way. You'll receive them shortly."),
    "delivered": ("Your books have arrived", "your order has been delivered. Thank you for reading with Oakbridge \u2014 we hope these become well-used books on your shelf."),
    "cancelled": ("Order cancelled", "Your order has been cancelled. If this wasn't expected, please contact us and we'll help."),
}


def render_order_status_update_html(order: dict, note: str = "") -> str:
    """Per-status copy, plus whatever the person changing the status wanted to add.

    The note is the point of this email for a dispatch team. "Your books are on
    their way" without a tracking number is a sentence, not information.
    """
    who = _html.escape((order.get("full_name") or "reader").split(" ")[0])
    status = (order.get("status") or "").lower()
    headline, message = _STATUS_COPY.get(status, ("Order update", f"Your order status is now: {status or 'updated'}."))
    num = order.get("order_number", "")
    note_block = (
        f'<tr><td style="padding:4px 36px 0;"><div style="padding:14px 16px;background:#F5F7FA;'
        f'border:1px solid #E5E7EB;font-size:14px;line-height:1.6;color:{BRAND_NAVY};">'
        f'{_html.escape(str(note)).replace(chr(10), "<br>")}</div></td></tr>'
        if str(note or "").strip() else ""
    )
    return f"""\
<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"></head>
<body style="margin:0;padding:0;background-color:#F5F7FA;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:{BRAND_NAVY};">
<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="background-color:#F5F7FA;padding:40px 16px;">
  <tr><td align="center">
    <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="560" style="max-width:560px;background-color:#FFFFFF;border:1px solid #E5E7EB;">
      <tr><td style="background-color:{BRAND_NAVY};padding:28px 36px;color:#FFFFFF;">
        <div style="font-family:Georgia,serif;font-size:22px;">Oakbridge <span style="color:{BRAND_AMBER};">Publishing</span></div>
        <div style="font-family:monospace;text-transform:uppercase;letter-spacing:2px;font-size:11px;margin-top:6px;color:rgba(255,255,255,0.6);">Order {num}</div>
      </td></tr>
      <tr><td style="padding:36px 36px 8px;">
        <h1 style="margin:0;font-family:Georgia,serif;font-weight:normal;font-size:24px;color:{BRAND_NAVY};">{headline}</h1>
        <p style="margin:14px 0 0;font-size:15px;line-height:1.6;color:{BRAND_GREY};">Hi {who}, {message}</p>
      </td></tr>
      {note_block}
      <tr><td style="padding:20px 36px 36px;">
        <p style="margin:0;font-size:12px;color:{BRAND_GREY};">Order reference: <strong style="color:{BRAND_NAVY};">{num}</strong>. Questions? <a href="mailto:info@oakbridge.in" style="color:{BRAND_NAVY};">info@oakbridge.in</a></p>
      </td></tr>
    </table>
  </td></tr>
</table>
</body></html>
"""


async def send_order_status_update(order: dict, note: str = "") -> bool:
    """Email the customer when their order status changes. Best-effort."""
    to = order.get("email")
    if not to:
        return False
    num = order.get("order_number", "")
    status = (order.get("status") or "updated").lower()
    subject = f"Your Oakbridge order {num} — {status}"
    import email_manager as em
    ctx = em.order_ctx(order)
    kind = "status_update"
    if status == "delivered":
        # Its own Email Manager entry: a thank-you, a review ask in the note, and
        # three in-stock titles from the same subjects — the email most likely
        # to bring a reader back.
        kind = "delivered"
        subject = f"Your Oakbridge order {num} has arrived"
        ctx["extra_html"] = await em.recommendations_html(order)
    return await send_email(to=to, subject=subject, html=render_order_status_update_html(order, note), kind=kind, ctx=ctx)


# ====== Password reset ======

def render_password_reset_html(name: str, reset_url: str) -> str:
    who = _html.escape((name or "there").split(" ")[0])
    return f"""\
<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"></head>
<body style="margin:0;padding:0;background-color:#F5F7FA;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:{BRAND_NAVY};">
<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="background-color:#F5F7FA;padding:40px 16px;">
  <tr><td align="center">
    <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="560" style="max-width:560px;background-color:#FFFFFF;border:1px solid #E5E7EB;">
      <tr><td style="background-color:{BRAND_NAVY};padding:28px 36px;color:#FFFFFF;">
        <div style="font-family:Georgia,serif;font-size:22px;">Oakbridge <span style="color:{BRAND_AMBER};">Publishing</span></div>
        <div style="font-family:monospace;text-transform:uppercase;letter-spacing:2px;font-size:11px;margin-top:6px;color:rgba(255,255,255,0.6);">Password reset</div>
      </td></tr>
      <tr><td style="padding:36px 36px 8px;">
        <h1 style="margin:0;font-family:Georgia,serif;font-weight:normal;font-size:24px;color:{BRAND_NAVY};">Hi {who},</h1>
        <p style="margin:14px 0 0;font-size:15px;line-height:1.6;color:{BRAND_GREY};">We received a request to reset your Oakbridge password. Click below to choose a new one. This link expires in 30 minutes.</p>
      </td></tr>
      <tr><td style="padding:20px 36px 8px;">
        <a href="{reset_url}" style="display:inline-block;background-color:{BRAND_NAVY};color:#FFFFFF;text-decoration:none;font-size:14px;font-weight:600;padding:14px 28px;">Reset password</a>
      </td></tr>
      <tr><td style="padding:24px 36px 36px;">
        <p style="margin:0;font-size:12px;color:{BRAND_GREY};">If you didn't request this, you can safely ignore this email — your password won't change. If the button doesn't work, paste this link into your browser:<br><span style="color:{BRAND_NAVY};word-break:break-all;">{reset_url}</span></p>
      </td></tr>
    </table>
  </td></tr>
</table>
</body></html>
"""


def render_hrm_invite_html(name: str, set_url: str, hrm_url: str, days: int) -> str:
    """HRM login for a colleague (hrm.hrm_invite). set_url empty = they already
    have an Oakbridge account and just sign in with it."""
    esc = lambda v: _html.escape(str(v or ""))
    who = esc((name or "there").split(" ")[0])
    step = (f'<a href="{esc(set_url)}" style="display:inline-block;background-color:{BRAND_NAVY};color:#FFFFFF;text-decoration:none;'
            f'font-size:15px;font-weight:600;padding:14px 30px;">Set your password</a>'
            f'<div style="font-size:12px;color:{BRAND_GREY};margin-top:10px;">This link works for {int(days)} days. '
            f'Then sign in at <a href="{esc(hrm_url)}">{esc(hrm_url)}</a> with this email address.</div>'
            if set_url else
            f'<a href="{esc(hrm_url)}" style="display:inline-block;background-color:{BRAND_NAVY};color:#FFFFFF;text-decoration:none;'
            f'font-size:15px;font-weight:600;padding:14px 30px;">Open the HRM</a>'
            f'<div style="font-size:12px;color:{BRAND_GREY};margin-top:10px;">Sign in with your existing Oakbridge account (this email address).</div>')
    return f"""\
<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"></head>
<body style="margin:0;padding:0;background-color:#F5F7FA;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:{BRAND_NAVY};">
<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="background-color:#F5F7FA;padding:40px 16px;">
  <tr><td align="center">
    <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="560" style="max-width:560px;background-color:#FFFFFF;border:1px solid #E5E7EB;">
      <tr><td style="background-color:{BRAND_NAVY};padding:28px 36px;color:#FFFFFF;">
        <div style="font-family:Georgia,serif;font-size:22px;">Oakbridge <span style="color:{BRAND_AMBER};">Publishing</span></div>
        <div style="font-family:monospace;text-transform:uppercase;letter-spacing:2px;font-size:11px;margin-top:6px;color:rgba(255,255,255,0.6);">HRM &middot; your login</div>
      </td></tr>
      <tr><td style="padding:34px 36px 8px;">
        <h1 style="margin:0;font-family:Georgia,serif;font-weight:normal;font-size:23px;">Hi {who}, welcome to the Oakbridge HRM.</h1>
        <p style="margin:14px 0 0;font-size:15px;line-height:1.6;color:{BRAND_GREY};">
          This is where you will apply for leave, see your balance, your goals and the holiday calendar.
        </p>
      </td></tr>
      <tr><td style="padding:22px 36px 36px;">{step}</td></tr>
    </table>
  </td></tr>
</table>
</body></html>
"""


async def send_hrm_invite(to: str, name: str, set_url: str, hrm_url: str, days: int) -> bool:
    if not to:
        return False
    return await send_email(to=to, subject="Your Oakbridge HRM login", html=render_hrm_invite_html(name, set_url, hrm_url, days))


async def send_password_reset(to: str, name: str, reset_url: str) -> bool:
    """Email a password-reset link. Best-effort."""
    if not to:
        return False
    return await send_email(to=to, subject="Reset your Oakbridge password", html=render_password_reset_html(name, reset_url),
                            kind="password_reset", ctx={})


# ====== Review submitted (thank-you to reviewer) ======

def render_review_submitted_html(name: str, book_title: str, rating: int) -> str:
    who = _html.escape((name or "there").split(" ")[0])
    stars = "★" * int(rating or 0) + "☆" * (5 - int(rating or 0))
    return f"""\
<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"></head>
<body style="margin:0;padding:0;background-color:#F5F7FA;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:{BRAND_NAVY};">
<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="background-color:#F5F7FA;padding:40px 16px;">
  <tr><td align="center">
    <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="560" style="max-width:560px;background-color:#FFFFFF;border:1px solid #E5E7EB;">
      <tr><td style="background-color:{BRAND_NAVY};padding:28px 36px;color:#FFFFFF;">
        <div style="font-family:Georgia,serif;font-size:22px;">Oakbridge <span style="color:{BRAND_AMBER};">Publishing</span></div>
        <div style="font-family:monospace;text-transform:uppercase;letter-spacing:2px;font-size:11px;margin-top:6px;color:rgba(255,255,255,0.6);">Review received</div>
      </td></tr>
      <tr><td style="padding:36px 36px 8px;">
        <h1 style="margin:0;font-family:Georgia,serif;font-weight:normal;font-size:24px;color:{BRAND_NAVY};">Thank you, {who}.</h1>
        <p style="margin:14px 0 0;font-size:15px;line-height:1.6;color:{BRAND_GREY};">We've received your review of <strong style="color:{BRAND_NAVY};">{book_title}</strong>. Your rating:</p>
        <div style="font-size:22px;color:{BRAND_AMBER};letter-spacing:3px;margin-top:10px;">{stars}</div>
        <p style="margin:16px 0 0;font-size:13px;color:{BRAND_GREY};">Reviews help other readers choose with confidence — we appreciate you taking the time.</p>
      </td></tr>
      <tr><td style="padding:24px 36px 36px;">
        <p style="margin:0;font-size:12px;color:{BRAND_GREY};">Questions? Reach us at <a href="mailto:info@oakbridge.in" style="color:{BRAND_NAVY};">info@oakbridge.in</a>.</p>
      </td></tr>
    </table>
  </td></tr>
</table>
</body></html>
"""


async def send_review_submitted(to: str, name: str, book_title: str, rating: int) -> bool:
    """Thank-you email when a customer submits a review. Best-effort."""
    if not to:
        return False
    import email_manager as em
    return await send_email(to=to, subject="Thanks for your review", html=render_review_submitted_html(name, book_title, rating),
                            kind="review_thanks", ctx={"first_name": em.first_name(name), "books": book_title or ""})


# ====== Order cancelled (with reason) ======

def render_order_cancelled_html(order: dict, reason: str = "") -> str:
    who = _html.escape((order.get("full_name") or "reader").split(" ")[0])
    num = order.get("order_number", "")
    reason_line = (
        f"<p style=\"margin:14px 0 0;font-size:14px;line-height:1.6;color:{BRAND_GREY};\">Reason: <strong style=\"color:{BRAND_NAVY};\">{_html.escape(str(reason)).replace(chr(10), '<br>')}</strong></p>"
        if reason else ""
    )
    return f"""\
<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"></head>
<body style="margin:0;padding:0;background-color:#F5F7FA;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:{BRAND_NAVY};">
<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="background-color:#F5F7FA;padding:40px 16px;">
  <tr><td align="center">
    <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="560" style="max-width:560px;background-color:#FFFFFF;border:1px solid #E5E7EB;">
      <tr><td style="background-color:{BRAND_NAVY};padding:28px 36px;color:#FFFFFF;">
        <div style="font-family:Georgia,serif;font-size:22px;">Oakbridge <span style="color:{BRAND_AMBER};">Publishing</span></div>
        <div style="font-family:monospace;text-transform:uppercase;letter-spacing:2px;font-size:11px;margin-top:6px;color:rgba(255,255,255,0.6);">Order {num} · Cancelled</div>
      </td></tr>
      <tr><td style="padding:36px 36px 8px;">
        <h1 style="margin:0;font-family:Georgia,serif;font-weight:normal;font-size:24px;color:{BRAND_NAVY};">Your order has been cancelled</h1>
        <p style="margin:14px 0 0;font-size:15px;line-height:1.6;color:{BRAND_GREY};">Hi {who}, your order <strong style="color:{BRAND_NAVY};">{num}</strong> has been cancelled.</p>
        {reason_line}
        <p style="margin:16px 0 0;font-size:14px;line-height:1.6;color:{BRAND_GREY};">If you were charged, any eligible refund is processed to your original payment method, typically within 5–7 business days. If this was unexpected, please contact us and we'll help.</p>
      </td></tr>
      <tr><td style="padding:24px 36px 36px;">
        <p style="margin:0;font-size:12px;color:{BRAND_GREY};">Questions? Email <a href="mailto:info@oakbridge.in" style="color:{BRAND_NAVY};">info@oakbridge.in</a> with your order number.</p>
      </td></tr>
    </table>
  </td></tr>
</table>
</body></html>
"""


async def send_order_cancelled(order: dict, reason: str = "") -> bool:
    """Email the customer when their order is cancelled, with an optional reason."""
    to = order.get("email")
    if not to:
        return False
    num = order.get("order_number", "")
    import email_manager as em
    return await send_email(to=to, subject=f"Your Oakbridge order {num} was cancelled", html=render_order_cancelled_html(order, reason),
                            kind="cancelled", ctx=em.order_ctx(order))


# ============================================================================
# Product email: opt-out, and the first-order nudge
#
# Everything above this line is transactional — a receipt, a code, a dispatch
# note. A person who buys a book is asking for those. The nudge below is the
# first email Oakbridge sends that nobody asked for, and that difference is not
# cosmetic:
#
#   * Gmail and Yahoo require bulk senders to honour one-click unsubscribe.
#     Ignoring it gets mail filed as spam at the domain level — which would take
#     order receipts and password resets down with it. The unsubscribe is not
#     politeness, it is what protects the transactional mail.
#   * The DPDP Act expects a way to withdraw consent.
#
# So opting out is honoured here, in the sender, not left to the caller to
# remember. And it suppresses product mail ONLY: someone who unsubscribes still
# gets told where their order is.
# ============================================================================

_UNSUB_MAILTO = os.environ.get("UNSUBSCRIBE_MAILTO", "info@oakbridge.in")


def _unsub_secret() -> str:
    return os.environ.get("JWT_SECRET", "")


def unsubscribe_token(email: str) -> str:
    """Stateless opt-out token for `email`, signed with the app secret.

    Stateless on purpose. A stored token would have to be issued before the
    send, kept forever, and reissued on every campaign; this one is derived, so
    a link in a two-year-old email still works and nothing extra is persisted.
    Signed so the query string cannot be edited into somebody else's address.
    """
    import base64
    import hashlib
    import hmac

    secret = _unsub_secret()
    addr = (email or "").strip().lower()
    if not secret or not addr:
        return ""
    body = base64.urlsafe_b64encode(addr.encode()).decode().rstrip("=")
    sig = hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()[:32]
    return f"{body}.{sig}"


def email_from_unsubscribe_token(token: str) -> str:
    """The address a token belongs to, or "" if it is forged, stale or malformed."""
    import base64
    import binascii
    import hashlib
    import hmac

    secret = _unsub_secret()
    if not secret or not token or "." not in token:
        return ""
    body, _, sig = token.rpartition(".")
    expect = hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()[:32]
    # compare_digest, not ==, so a wrong signature cannot be recovered one
    # character at a time from how long the comparison took.
    if not hmac.compare_digest(sig, expect):
        return ""
    try:
        pad = "=" * (-len(body) % 4)
        return base64.urlsafe_b64decode(body + pad).decode().strip().lower()
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return ""


def unsubscribe_url(email: str) -> str:
    token = unsubscribe_token(email)
    return f"{PUBLIC_API_URL}/api/email/unsubscribe?token={token}" if token else ""


def _unsub_headers(email: str) -> dict:
    """List-Unsubscribe headers, so the mail client shows its own opt-out button.

    People who cannot find an unsubscribe link press "report spam" instead, and
    that is the outcome this exists to avoid.
    """
    url = unsubscribe_url(email)
    if not url:
        return {}
    return {
        "List-Unsubscribe": f"<{url}>, <mailto:{_UNSUB_MAILTO}?subject=unsubscribe>",
        "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
    }


_NUDGE_SUBJECT = "Your Oakbridge shelf is still empty"
_NUDGE_PREHEADER = "New titles from our press — and your account is ready to check out."


def _nudge_book_row(book: dict) -> str:
    """One title in the nudge. Covers are the whole point of this block."""
    title = _html.escape(book.get("title") or "A new title")
    author = _html.escape(book.get("author") or "")
    bid = _html.escape(str(book.get("id") or ""))
    # /books/, not /book/. The route is `/books/:id`; the singular form renders
    # the 404 page, and it would have done so on every title in every copy of
    # this email. Nothing else in this file gets it wrong — see the back-in-stock
    # and stock-signup templates above.
    link = f"{SITE_URL or 'https://www.oakbridge.in'}/books/{bid}?utm_source=email&utm_medium=nudge&utm_campaign=first_order"
    cover = media_url(book.get("cover_image"))

    # Every attribute here is load-bearing:
    #   width as an ATTRIBUTE, not only CSS  -- Outlook ignores the style
    #   border="0"                           -- Outlook draws a blue frame on a linked image
    #   display:block                        -- kills the descender gap under the image
    #   alt = the title                      -- images are off by default in Outlook and for
    #                                           unknown senders in Gmail, so the alt text IS
    #                                           the email for a good share of readers
    # And when there is no cover at all we render a titled placeholder rather
    # than an <img> with an empty src, which every client shows as a torn page.
    if cover:
        art = (
            f'<a href="{link}"><img src="{_html.escape(cover, quote=True)}" alt="{title}" '
            f'width="72" border="0" style="width:72px;height:auto;border:1px solid #E5E7EB;'
            f'display:block;outline:none;text-decoration:none;-ms-interpolation-mode:bicubic;"></a>'
        )
    else:
        art = (
            f'<a href="{link}" style="display:block;width:72px;height:96px;background-color:'
            f'{BRAND_NAVY};color:#FFFFFF;text-decoration:none;font-family:Georgia,serif;'
            f'font-size:10px;line-height:1.3;padding:8px;box-sizing:border-box;">{title[:44]}</a>'
        )

    price = _money(book.get("price", 0))
    was = book.get("original_price") or 0
    off = ""
    if was and float(was) > float(book.get("price", 0) or 0):
        pct = round((1 - float(book["price"]) / float(was)) * 100)
        off = (
            f'<span style="color:{BRAND_GREY};font-size:12px;text-decoration:line-through;">{_money(was)}</span> '
            f'<span style="color:{BRAND_RED};font-size:12px;font-weight:600;">{pct}% off</span>'
        )
    return f"""
          <tr>
            <td width="88" valign="top" style="padding:14px 0;">{art}</td>
            <td valign="top" style="padding:14px 0;">
              <a href="{link}" style="color:{BRAND_NAVY};font-size:15px;font-weight:600;text-decoration:none;font-family:Georgia,serif;">{title}</a>
              <div style="color:{BRAND_GREY};font-size:12px;margin-top:3px;">{author}</div>
              <div style="margin-top:7px;color:{BRAND_NAVY};font-size:15px;font-weight:600;">{price} <span style="font-weight:400;">{off}</span></div>
            </td>
          </tr>"""


def render_purchase_nudge_html(name: str, books: list, coupon: Optional[dict] = None,
                               unsub: str = "") -> str:
    who = _html.escape((name or "there").split(" ")[0])
    site = SITE_URL or "https://www.oakbridge.in"
    rows = "".join(_nudge_book_row(b) for b in (books or [])[:3])

    coupon_block = ""
    if coupon and coupon.get("code"):
        coupon_block = f"""
      <tr><td style="padding:4px 36px 0;">
        <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="border:1px dashed {BRAND_AMBER};background-color:#FFFBEB;">
          <tr><td style="padding:16px 20px;text-align:center;">
            <div style="font-family:monospace;text-transform:uppercase;letter-spacing:2px;font-size:10px;color:{BRAND_GREY};">Your first order</div>
            <div style="font-family:monospace;font-size:20px;font-weight:700;color:{BRAND_NAVY};margin-top:6px;letter-spacing:2px;">{_html.escape(coupon['code'])}</div>
            <div style="font-size:12px;color:{BRAND_GREY};margin-top:6px;">{_html.escape(coupon.get('description') or '')}</div>
          </td></tr>
        </table>
      </td></tr>"""

    unsub_line = (
        f'<a href="{_html.escape(unsub, quote=True)}" style="color:#6B7280;text-decoration:underline;">Unsubscribe from product emails</a>'
        f'&nbsp;·&nbsp; You will still get order and delivery updates.'
        if unsub else ""
    )

    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"></head>
<body style="margin:0;padding:0;background-color:#F5F7FA;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:{BRAND_NAVY};">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;">{_NUDGE_PREHEADER}</div>
<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="background-color:#F5F7FA;padding:40px 16px;">
  <tr><td align="center">
    <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="600" style="max-width:600px;background-color:#FFFFFF;border:1px solid #E5E7EB;">

      <tr><td style="background-color:{BRAND_NAVY};padding:28px 36px;color:#FFFFFF;">
        <div style="font-family:Georgia,serif;font-size:22px;">Oakbridge <span style="color:{BRAND_AMBER};">Publishing</span></div>
        <div style="font-family:monospace;text-transform:uppercase;letter-spacing:2px;font-size:11px;margin-top:6px;color:rgba(255,255,255,0.6);">New from our press</div>
      </td></tr>

      <tr><td style="padding:36px 36px 0;">
        <h1 style="margin:0;font-family:Georgia,serif;font-weight:normal;font-size:26px;line-height:1.3;color:{BRAND_NAVY};">Your shelf is still empty, {who}.</h1>
        <p style="margin:14px 0 0;font-size:15px;line-height:1.65;color:{BRAND_GREY};">
          You made an Oakbridge account, and we never showed you what came off the press since.
          Here are three of our newest titles — your details are already saved, so an order
          takes about a minute.
        </p>
      </td></tr>

      <tr><td style="padding:18px 36px 0;">
        <div style="border-top:2px solid {BRAND_NAVY};"></div>
        <table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%">{rows}</table>
        <div style="border-top:1px solid #E5E7EB;"></div>
      </td></tr>
{coupon_block}
      <tr><td style="padding:26px 36px 6px;">
        <a href="{site}/bookstore?utm_source=email&utm_medium=nudge&utm_campaign=first_order" style="display:inline-block;background-color:{BRAND_NAVY};color:#FFFFFF;text-decoration:none;font-size:14px;font-weight:600;padding:14px 30px;">Browse the full catalogue</a>
      </td></tr>

      <tr><td style="padding:18px 36px 34px;">
        <p style="margin:0;font-size:13px;line-height:1.6;color:{BRAND_GREY};">
          Questions about a title, or a bulk order for your firm?
          Reply to this email — it reaches a person.
        </p>
      </td></tr>

      <tr><td style="background-color:#F9FAFB;border-top:1px solid #E5E7EB;padding:22px 36px;">
        <p style="margin:0;font-size:11px;line-height:1.6;color:#6B7280;">
          You are receiving this because you created an account at oakbridge.in.<br>
          {unsub_line}<br><br>
          Oakbridge Publishing &nbsp;·&nbsp; New Delhi, India
        </p>
      </td></tr>

    </table>
  </td></tr>
</table>
</body></html>"""


async def send_purchase_nudge(to: str, name: str, books: list,
                              coupon: Optional[dict] = None) -> bool:
    """The first-order nudge. Refuses to send without a working opt-out link.

    That refusal is deliberate. If JWT_SECRET is missing the token cannot be
    signed, and mail with no unsubscribe is what gets a sending domain blocked —
    which would silently take the order receipts with it. Better to send nothing.
    """
    if not to:
        return False
    unsub = unsubscribe_url(to)
    if not unsub:
        logger.error("Refusing to send product email to %s — no unsubscribe link could be signed", to)
        return False
    return await send_email(
        to=to,
        subject=_NUDGE_SUBJECT,
        html=render_purchase_nudge_html(name, books, coupon, unsub),
        headers=_unsub_headers(to),
        kind="purchase_nudge",
        ctx={"first_name": (name or "").split(" ")[0][:40] if name and name != "there" else ""},
    )


async def send_feedback_admin(fb: dict) -> bool:
    """A customer answered "How are we doing?" — to the enquiry people only
    (customer_feedback.py). Their own words; contact details as the customer
    gave them to us (they're our customer, the team may follow up)."""
    import html as _h
    to = await enquiry_recipients()
    if not to:
        return False
    stars = "★" * int(fb.get("rating") or 0) + "☆" * (5 - int(fb.get("rating") or 0))
    share = {"named": "may be quoted with their name", "anonymous": "may be quoted anonymously",
             "private": "keep private"}.get(fb.get("publish_choice") or "", "")
    link = f"{SITE_URL or 'https://www.oakbridge.in'}/admin/users"
    html = f"""\
<!DOCTYPE html><html><head><meta charset="utf-8"></head>
<body style="margin:0;padding:24px;background:#FFFFFF;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:{BRAND_NAVY};">
<table cellpadding="0" cellspacing="0" border="0" width="100%" style="max-width:600px;border:1px solid #E5E7EB;">
  <tr><td style="background:{BRAND_NAVY};color:#FFFFFF;padding:18px 24px;">
    <div style="font-family:monospace;font-size:11px;letter-spacing:2px;text-transform:uppercase;color:{BRAND_AMBER};">Customer feedback</div>
    <div style="font-family:Georgia,serif;font-size:22px;margin-top:4px;color:#F5B841;">{stars}</div>
  </td></tr>
  <tr><td style="padding:22px 24px;font-size:14px;line-height:1.6;">
    <p style="margin:0 0 6px;"><b>{_h.escape(fb.get('name') or 'A customer')}</b> &lt;{_h.escape(fb.get('email') or '')}&gt;</p>
    <p style="margin:0 0 14px;white-space:pre-line;">{_h.escape(fb.get('comment') or '(no comment)')}</p>
    {f'<p style="margin:0 0 14px;color:{BRAND_GREY};font-size:12px;">Website: {share}</p>' if share else ''}
    <a href="{link}" style="display:inline-block;background:{BRAND_NAVY};color:#FFFFFF;padding:10px 16px;text-decoration:none;font-size:13px;">Open Customer feedback</a>
  </td></tr>
</table>
</body></html>
"""
    return await send_email(to=to, subject=f"Customer feedback {stars} from {fb.get('name') or 'a customer'}", html=html,
                            reply_to=fb.get("email") or None)

