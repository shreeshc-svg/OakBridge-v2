"""Asterisk for Admin — "create a campaign" (Dec 2026). Super admins only.

    GET  /api/admin/assistant/campaign/options?channel=email|whatsapp   lists, segments, templates
    POST /api/admin/assistant/campaign/quote     who it reaches (and why people drop) + the price
    POST /api/admin/assistant/campaign/suggest   the model drafts name / subject / preview line
    POST /api/admin/assistant/campaign/create    a DRAFT in Marketing → Campaigns

What this never does: send, schedule, test-send or pay for anything. Sending
stays in Marketing → Campaigns with its own confirmation.

Who gets it is ticked by the admin from the real lists (ids are checked here
against mk_lists) — the model never chooses an audience. The count and price
are marketing.audience_quote(), the same function the Send screen uses, and
consent / suppression come from marketing.audience_filter(), which nothing can
switch off. The model only sees the admin's own request text (no contact
data) and its draft is cut to size and shown in a form the admin edits.

The /api/admin/assistant path is in no RBAC section, so require_admin already
fails closed for everyone but super admins; require_superadmin says so again.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

import admin_assistant_core as acore
from audit import audit_log
from extensions import db, require_admin, require_superadmin

router = APIRouter(prefix="/api/admin/assistant/campaign", tags=["admin-assistant"], dependencies=[Depends(require_admin)])
MAX_LISTS = 50


def _iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _channel(v: str) -> str:
    if v not in ("email", "whatsapp"):
        raise HTTPException(status_code=400, detail="Choose Email or WhatsApp.")
    return v


@router.get("/options")
async def options(channel: str = "email", user: dict = Depends(require_superadmin)):
    import marketing as mk
    _channel(channel)
    rows = await mk.adm_lists()
    lists = [{"id": x["id"], "name": x.get("name", ""), "kind": "segment" if x.get("kind") == "segment" else "list",
              "count": int(x.get("count") or 0)} for x in rows]
    templates = []
    if channel == "email":
        t = await mk.adm_templates()
        templates = [{"id": x["id"], "name": x.get("name", "")} for x in t.get("templates") or [] if x.get("id")]
    return {"lists": lists, "templates": templates, "statuses": list(mk.core.SELECTABLE)}


class AudienceIn(BaseModel):
    channel: str = "email"
    list_ids: List[str] = []
    exclude_list_ids: List[str] = []
    statuses: List[str] = []


async def _audience(body: AudienceIn) -> dict:
    """The audience dict a campaign stores — ids checked against real lists."""
    import marketing as mk
    _channel(body.channel)
    inc = list(dict.fromkeys(i for i in body.list_ids if isinstance(i, str)))[:MAX_LISTS]
    exc = [i for i in dict.fromkeys(i for i in body.exclude_list_ids if isinstance(i, str)) if i not in inc][:MAX_LISTS]
    if not inc:
        raise HTTPException(status_code=400, detail="Tick at least one list or segment to send to.")
    known = {x["id"] async for x in db.mk_lists.find({"id": {"$in": inc + exc}}, {"_id": 0, "id": 1})}
    if set(inc + exc) - known:
        raise HTTPException(status_code=400, detail="One of the ticked lists no longer exists — reload the list.")
    aud = {"list_ids": inc, "exclude_list_ids": exc, "rules": []}
    if body.channel == "email":
        aud["statuses"] = sorted(mk.core.selected_statuses({"statuses": body.statuses}))
    return aud


async def _count(*parts: dict) -> int:
    parts = [p for p in parts if p]
    return await db.mk_contacts.count_documents({"$and": parts} if len(parts) > 1 else (parts[0] if parts else {}))


async def quote_for(channel: str, aud: dict) -> dict:
    """Why the number is what it is, step by step, then audience_quote()."""
    import marketing as mk
    await mk.heal_proven()
    raw = 0
    for lid in aud["list_ids"]:
        raw += await _count(await mk.audience_core({"list_ids": [lid]}))
    union = await _count(await mk.audience_core({"list_ids": aud["list_ids"]}))
    base_f = await mk.audience_core(aud)
    base = await _count(base_f)
    consent_f = ({"wa_consent.status": "subscribed", "phone": {"$nin": [None, ""]}} if channel == "whatsapp"
                 else {"email_consent.status": "subscribed"})
    consented = await _count(base_f, consent_f)
    clean = consented if channel == "whatsapp" else await _count(base_f, consent_f, {"suppressed": {"$in": [None, ""]}})
    q = await mk.audience_quote({"channel": channel, "kind": "standard", "audience": aud})
    st = await mk.get_settings()
    steps = {"in_lists": raw, "duplicates": raw - union, "left_out": union - base, "no_consent": base - consented,
             "stopped": consented - clean, "not_ticked": max(0, clean - q["total"])}
    out = {"steps": steps, **q, "usd_inr": float(st.get("usd_inr") or 88)}
    if channel == "whatsapp":
        out["wa_rate"] = float(st.get("wa_rate_marketing") or 0)
    else:
        out["per_check_inr"] = (await mk.ses_usage())["per_check_inr"]
    return out


@router.post("/quote")
async def quote(body: AudienceIn, user: dict = Depends(require_superadmin)):
    return await quote_for(body.channel, await _audience(body))


class SuggestIn(BaseModel):
    channel: str = "email"
    topic: str = ""


@router.post("/suggest")
async def suggest(body: SuggestIn, user: dict = Depends(require_superadmin)):
    ch = _channel(body.channel)
    topic = " ".join((body.topic or "").split())[:300]
    text = ""
    try:
        from llm import chat
        text = await chat(acore.SUGGEST, [{"role": "user", "content": f"Channel: {ch}. Request: {topic}"}], temperature=0.4)
    except Exception:  # noqa: BLE001 — the model is optional here: the admin types it instead
        text = ""
    return acore.clean_suggestion(text, topic, ch)


class CreateIn(AudienceIn):
    name: str = ""
    subject: str = ""
    preheader: str = ""
    template_id: Optional[str] = None


@router.post("/create")
async def create(body: CreateIn, user: dict = Depends(require_superadmin)):
    import marketing as mk
    aud = await _audience(body)
    name = " ".join((body.name or "").split())[:120]
    if not name:
        raise HTTPException(status_code=400, detail="Give the campaign a name.")
    blocks: list = []
    tmpl = None
    if body.channel == "email" and body.template_id:
        tmpl = await mk._template(str(body.template_id)[:80])
        blocks = mk._clean_blocks(tmpl.get("blocks") or [])
    subject = " ".join((body.subject or "").split())[:300] if body.channel == "email" else ""
    pre = " ".join((body.preheader or "").split())[:300] if body.channel == "email" else ""
    doc = {"id": str(uuid.uuid4()), "name": name, "channel": body.channel, "kind": "standard", "reconfirm_days": None,
           "subject": subject or (tmpl or {}).get("subject", ""), "preheader": pre or (tmpl or {}).get("preheader", ""),
           "blocks": blocks, "links": mk.core.collect_links(blocks), "audience": aud,
           "wa_template": "", "wa_language": "en", "wa_variables": [], "status": "draft", "created_at": _iso(),
           "created_by": user.get("email", ""), "created_via": "asterisk", "stats": {}}
    await db.mk_campaigns.insert_one(dict(doc))
    q = await mk.audience_quote(doc)
    await audit_log(db, "MARKETING_CAMPAIGN_CREATED", email=user.get("email", ""), role=user.get("role", ""),
                    meta={"campaign": doc["id"], "via": "asterisk", "channel": doc["channel"], "lists": aud["list_ids"],
                          "left_out": aud["exclude_list_ids"], "statuses": aud.get("statuses"), "recipients": q["total"],
                          "template": body.template_id or None})
    return {"id": doc["id"], "name": name, "channel": doc["channel"], "total": q["total"], "estimated_cost_inr": q["estimated_cost_inr"],
            "check_cost_inr": q.get("check_cost_inr", 0)}
