"""Book emails by reader type — routes and the fortnightly draft job (Dec 2026).
Rules, wording and the plan: book_emails_core.py.

    GET  /api/admin/marketing/book-emails             where the plan stands (people per type, this round, what's due)
    POST /api/admin/marketing/book-emails/drafts      make the next round's drafts (one per reader type)
    PUT  /api/admin/marketing/book-emails/auto        {on} prepare the next round by itself when it is due
    PUT  /api/admin/marketing/book-emails/lists/{id}  {type} which readers a list is ("" = back to the guess from its name)

Nothing here sends. A round is three ordinary draft campaigns; a person opens,
edits, tests and sends each one in Campaigns, with the usual confirmation,
consent rules, address checks and bounce auto-pause.

WHO GETS IT: classify() writes two fields on each contact, book_type and
book_wave, and the drafts carry the audience rule {"type": "book_round",
"kind", "wave"} (marketing._rule_parts). So the count on the Send screen is the
real one, and one person can only ever match one of the three.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

import book_emails_core as core
import dbutil
from audit import audit_log
from extensions import db, require_admin

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/admin/marketing/book-emails", tags=["marketing-admin"], dependencies=[Depends(require_admin)])
STATE = "main"
OPEN = ("draft", "scheduled", "preparing", "sending", "paused")


def _iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ------------------------------------------------------------- who is who ---
async def _lists() -> list:
    out = []
    async for x in db.mk_lists.find({"kind": {"$ne": "segment"}}, {"_id": 0, "id": 1, "name": 1, "book_type": 1}):
        guess = core.guess_type(x.get("name") or "")
        out.append({"id": x["id"], "name": x.get("name") or "", "set": x.get("book_type") or "", "guess": guess or "", "type": x.get("book_type") or guess or ""})
    return out


async def _bought() -> dict:
    """{email_norm: {type: copies}} from paid orders."""
    import marketing_core as mc
    types = {b["id"]: core.book_type(b) async for b in db.books.find({}, {"_id": 0, "id": 1, "title": 1, "category": 1})}
    out: dict = {}
    async for o in db.orders.find({"payment_status": "paid"}, {"_id": 0, "email": 1, "items": 1}):
        n = mc.normalise_email(o.get("email") or "")
        for it in o.get("items") or []:
            t = types.get(it.get("book_id"))
            if n and t:
                d = out.setdefault(n, {})
                d[t] = d.get(t, 0) + int(it.get("quantity") or 1)
    return out


async def classify(write: bool) -> dict:
    """Every mailable contact -> one reader type and a wave. Returns
    {type: [people in wave 1, up to 2, up to 3, all]}. Contacts who can't be
    mailed (no consent, suppressed, bad address) are left out of the waves, so
    "about 1,000 people" is 1,000 people who will actually get it."""
    lists = {x["id"]: x["type"] for x in await _lists()}
    bought = await _bought()
    people = []
    async for page in dbutil.batches(db.mk_contacts, {"email_consent.status": "subscribed", "suppressed": {"$in": [None, ""]},
                                                      "email_status": {"$nin": ["invalid", "suppressed"]}},
                                     {"_id": 0, "id": 1, "email_norm": 1, "lists": 1, "stats": 1, "customer": 1, "created_at": 1,
                                      "book_type": 1, "book_wave": 1}, size=1000):
        for c in page:
            c["_t"] = core.reader_type([lists.get(i) for i in c.get("lists") or []], bought.get(c.get("email_norm") or "", {}))
            people.append(c)
    waves = core.assign_waves(people)
    counts = {k: [0] * core.LAST_WAVE for k in core.TYPES}
    todo = []
    for c in people:
        w = waves[c["id"]]
        for i in range(w - 1, core.LAST_WAVE):
            counts[c["_t"]][i] += 1
        if write and (c.get("book_type") != c["_t"] or c.get("book_wave") != w):
            todo.append((c["id"], {"book_type": c["_t"], "book_wave": w}))
    for i in range(0, len(todo), 500):
        await dbutil.bulk_set(db.mk_contacts, todo[i:i + 500])
    return counts


# ----------------------------------------------------------------- rounds ---
async def _round_view(r: Optional[dict]) -> Optional[dict]:
    """A round with its campaigns as they are NOW. A draft the team deleted is
    gone from it; a campaign that reached people still counts after it was
    cancelled half-way or archived — otherwise the plan would think nothing had
    gone out, never grow, and never prepare the next round."""
    if not r:
        return None
    camps = {c["id"]: c async for c in db.mk_campaigns.find({"id": {"$in": r.get("campaign_ids") or []}, "$or": [{"deleted": {"$ne": True}}, {"stats.sent": {"$gt": 0}}]},
                                                            {"_id": 0, "id": 1, "name": 1, "subject": 1, "status": 1, "stats": 1, "finished_at": 1, "started_at": 1})}
    rows = [camps[i] for i in r.get("campaign_ids") or [] if i in camps]
    ends = [c.get("finished_at") or c.get("started_at") for c in rows if c["status"] == "sent" or int((c.get("stats") or {}).get("sent") or 0) > 0]
    return {"no": r["no"], "wave": r["wave"], "at": r["at"], "why": r.get("why", ""), "campaigns": [
                {"id": c["id"], "name": c["name"], "subject": c.get("subject", ""), "status": c["status"], "sent": int((c.get("stats") or {}).get("sent") or 0)} for c in rows],
            "open": any(c["status"] in OPEN for c in rows), "sent": sum(int((c.get("stats") or {}).get("sent") or 0) for c in rows),
            "bounced": sum(int((c.get("stats") or {}).get("bounced") or 0) for c in rows), "last_sent": max([e for e in ends if e] or [""]) or None}


async def _last_round() -> Optional[dict]:
    return await _round_view(await db.mk_book_rounds.find_one({}, {"_id": 0}, sort=[("no", -1)]))


async def _state() -> dict:
    return await db.mk_book_state.find_one({"id": STATE}, {"_id": 0}) or {"auto": True}


async def _books_for_round() -> dict:
    """{type: (main book, [extras])}; main books of earlier rounds are never repeated."""
    used = set()
    async for r in db.mk_book_rounds.find({}, {"_id": 0, "hero_ids": 1}):
        used |= set(r.get("hero_ids") or [])
    # One record per title (book_formats.LISTED, as the shop lists them): with the
    # hardback and paperback both in, one could sit under the other as "Also in
    # law", or lead the next round as if it were a new book.
    from book_formats import LISTED
    books = await db.books.find({"enabled": {"$ne": False}, **LISTED}, {
        "_id": 0, "id": 1, "title": 1, "author": 1, "description": 1, "category": 1, "price": 1, "original_price": 1, "cover_image": 1, "stock": 1,
        "new_release": 1, "release_rank": 1, "publication_year": 1, "product_type": 1, "is_volume_set": 1, "enabled": 1}).to_list(5000)
    return {k: core.pick_books(k, books, used) for k in core.TYPES}


async def _free_delivery() -> bool:
    """Only say "Free delivery" while every order ships free (the same setting
    checkout uses)."""
    from features import get_settings
    v = (await get_settings() or {}).get("free_ship_threshold", 0)
    return isinstance(v, (int, float)) and v == 0


async def designs() -> list:
    """The ready-made designs for the Templates tab, filled with today's books
    and today's workshop. Never raises: Templates must open even if one can't
    be built."""
    import marketing as mk
    out = []
    try:
        free = await _free_delivery()
        for k, (hero, extras) in (await _books_for_round()).items():
            if hero:
                e = core.book_email(k, hero, extras, site=mk.SITE, media=mk._abs_media, free_delivery=free)
                out.append({**e, "id": f"starter:book-{k}", "name": f"Book email — {core.TYPES[k]['label']}",
                            "description": "One main book, one button, two smaller ones. Filled with a book you haven't featured yet; change anything."})
        import workshops
        ws = await workshops._published()
        w = core.workshop_email(workshops.public_view(ws), site=mk.SITE) if ws else None
        if w:
            out.insert(0, {**w, "id": "starter:academy-workshop", "name": "Academy workshop — date, price and button first",
                           "description": "Filled from the workshop that is on sale: date, venue, today's price, benefits. Add the banner picture."})
        # The festive offer that is running, else the next one to start.
        import promotions
        f = core.festive_email(await promotions.current_or_next(), site=mk.SITE)
        if f:
            out.insert(0, {**f, "id": "starter:festive-offer", "name": f"Festive offer — {f['name']}",
                           "description": "Filled from Coupons & Promotions: the amount, conditions and last day are what checkout does. Three books picked for each reader."})
    except Exception:  # noqa: BLE001
        log.exception("book emails: a design could not be built")
    return [{"starter": True, "fields": [], **t} for t in out]


async def make_round(by: str) -> dict:
    """Three drafts for the next round. Refused while the last round still has
    an unsent draft: two rounds side by side would mail people twice."""
    import marketing as mk
    import marketing_core as mc
    last = await _last_round()
    if last and last["open"]:
        raise HTTPException(status_code=409, detail="The last round still has emails that aren't sent. Send or delete them first.")
    wave, why = core.next_wave(last)
    picks = await _books_for_round()
    missing = [core.TYPES[k]["label"] for k, (h, _) in picks.items() if not h]
    if len(missing) == len(picks):
        raise HTTPException(status_code=409, detail="No book is ready to feature: each needs a cover, a price and at least 10 copies in stock.")
    counts = await classify(write=True)
    free = await _free_delivery()
    no = int((last or {}).get("no") or 0) + 1
    ids, heroes, docs = [], [], []
    for k, (hero, extras) in picks.items():
        if not hero:
            continue
        e = core.book_email(k, hero, extras, site=mk.SITE, media=mk._abs_media, free_delivery=free)
        blocks = mk._clean_blocks(e["blocks"])
        doc = {"id": str(uuid.uuid4()), "name": f"Book email {no} · {e['name']}"[:120], "channel": "email", "kind": "standard", "reconfirm_days": None,
               "subject": e["subject"], "preheader": e["preheader"], "blocks": blocks, "links": mc.collect_links(blocks),
               "audience": {"list_ids": [], "rules": [{"type": "book_round", "kind": k, "wave": wave}]},
               "wa_template": "", "wa_language": "en", "wa_variables": [], "status": "draft", "created_at": _iso(), "created_by": by,
               "created_via": "book_emails", "stats": {}}
        docs.append(doc)
        ids.append(doc["id"])
        heroes.append(hero["id"])
    # The unique round number is the lock: two admins (or the job) pressing at
    # once can't make two sets of drafts.
    await db.mk_book_rounds.create_index([("no", 1)], unique=True)
    try:
        await db.mk_book_rounds.insert_one({"id": str(uuid.uuid4()), "no": no, "wave": wave, "why": why, "at": _iso(), "by": by, "campaign_ids": ids, "hero_ids": heroes})
    except Exception as e:  # noqa: BLE001
        if "E11000" in str(e) or "duplicate" in str(e).lower():
            raise HTTPException(status_code=409, detail="Someone just made this round's drafts — refresh to see them.")
        raise
    for d in docs:
        await db.mk_campaigns.insert_one(dict(d))
    return {"no": no, "wave": wave, "why": why, "campaigns": [{"id": d["id"], "name": d["name"]} for d in docs], "missing": missing,
            "people": sum(v[wave - 1] for v in counts.values())}


async def run_due() -> dict:
    """The daily job: once a round has gone out, prepare the next one's drafts
    14 days later and tell the team. The first round is always started by a
    person, and nothing is ever sent from here."""
    last = await _last_round()
    if not (await _state()).get("auto", True) or not last or last["open"] or not last["last_sent"]:
        return {"made": 0}
    due = core.due_day(last["last_sent"])
    if not due or due > datetime.now(timezone.utc).date().isoformat():
        return {"made": 0}
    import marketing as mk
    try:
        r = await make_round("system")
    except HTTPException as e:
        await mk.raise_alert("book_emails", f"The next book emails could not be prepared: {e.detail}", key="book_emails")
        return {"made": 0}
    await mk.raise_alert("book_emails", f"Book email {r['no']}: {len(r['campaigns'])} drafts are ready to check and send (about {r['people']} people). Marketing → Campaigns.", key="book_emails")
    await audit_log(db, "BOOK_EMAILS_DRAFTED", email="system", role="system", meta={"round": r["no"], "wave": r["wave"]})
    return {"made": len(r["campaigns"])}


# ----------------------------------------------------------------- routes ---
@router.get("")
async def overview():
    last = await _last_round()
    wave, why = core.next_wave(last if last else None)
    counts = await classify(write=False)
    picks = await _books_for_round()
    return {"types": [{"key": k, "label": T["label"], "people": counts[k],
                       "next_book": (picks[k][0] or {}).get("title", "")} for k, T in core.TYPES.items()],
            "next": {"wave": wave, "why": why, "people": sum(v[wave - 1] for v in counts.values()), "due": core.due_day((last or {}).get("last_sent"))},
            "last": last, "last_wave": core.LAST_WAVE, "every_days": core.EVERY_DAYS, "auto": (await _state()).get("auto", True), "lists": await _lists()}


@router.post("/drafts")
async def drafts(user: dict = Depends(require_admin)):
    r = await make_round(user.get("email", ""))
    await audit_log(db, "BOOK_EMAILS_DRAFTED", email=user.get("email", ""), role=user.get("role", ""), meta={"round": r["no"], "wave": r["wave"]})
    return r


class AutoIn(BaseModel):
    on: bool


@router.put("/auto")
async def set_auto(body: AutoIn, user: dict = Depends(require_admin)):
    await db.mk_book_state.update_one({"id": STATE}, {"$set": {"id": STATE, "auto": bool(body.on), "by": user.get("email", ""), "at": _iso()}}, upsert=True)
    return {"auto": bool(body.on)}


class ListTypeIn(BaseModel):
    type: str = ""


@router.put("/lists/{lid}")
async def set_list_type(lid: str, body: ListTypeIn, user: dict = Depends(require_admin)):
    if body.type and body.type not in core.TYPES:
        raise HTTPException(status_code=400, detail="Choose law professionals, business & compliance, or curious readers.")
    r = await db.mk_lists.update_one({"id": lid}, {"$set": {"book_type": body.type}})
    if r.matched_count != 1:
        raise HTTPException(status_code=404, detail="List not found")
    await audit_log(db, "BOOK_EMAILS_LIST_TYPE", email=user.get("email", ""), role=user.get("role", ""), meta={"list": lid, "type": body.type or "from its name"})
    return {"lists": await _lists()}
