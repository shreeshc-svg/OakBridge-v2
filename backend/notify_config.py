"""Admin → Settings → "Enquiry emails" (Dec 2026).

Who ALSO gets manuscript submissions, contact messages, job applications and
customer feedback replies (emailer.enquiry_recipients) — on top of the
ADMIN_NOTIFY_EMAIL list on Render, which also gets orders and payment alerts.

Super admins only (require_superadmin on both). Kept in db.notify_config, not
db.settings: every settings document is served by the public /api/settings,
and these are staff addresses.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from audit import audit_log
from extensions import db, require_admin, require_superadmin

router = APIRouter(prefix="/api/admin/settings/enquiry-emails", tags=["notify-config"], dependencies=[Depends(require_admin)])
EMAIL_RE = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[A-Za-z]{2,}$")
MAX = 20


class EmailsBody(BaseModel):
    emails: List[str]


@router.get("")
async def get_emails(user: dict = Depends(require_superadmin)):
    from emailer import ADMIN_NOTIFY_EMAIL, _recipients, enquiry_recipients
    return {"emails": await enquiry_recipients(), "admin_list_count": len(_recipients(ADMIN_NOTIFY_EMAIL))}


@router.put("")
async def set_emails(body: EmailsBody, user: dict = Depends(require_superadmin)):
    seen, out = set(), []
    for raw in body.emails:
        e = str(raw or "").strip()
        if not e:
            continue
        if not EMAIL_RE.match(e) or len(e) > 254:
            raise HTTPException(status_code=400, detail=f"Not an email address: {e[:60]}")
        if e.lower() not in seen:
            seen.add(e.lower())
            out.append(e)
    if len(out) > MAX:
        raise HTTPException(status_code=400, detail=f"At most {MAX} addresses.")
    await db.notify_config.update_one({"key": "enquiries"}, {"$set": {"key": "enquiries", "emails": out, "by": user.get("email", ""),
                                                                     "at": datetime.now(timezone.utc).isoformat()}}, upsert=True)
    await audit_log(db, "ENQUIRY_EMAILS_SET", email=user.get("email", ""), role=user.get("role", ""), meta={"emails": out})
    return {"emails": out}
