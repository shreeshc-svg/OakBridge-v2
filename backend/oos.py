"""OakBridge Operations System (OOS) API — release 1 (Dec 2026).

Everything is under /api/oos. Like the HRM, OOS is for EMPLOYEES (their HRM
records), not the admin panel's roles: who may open it and what they may do is
decided here, per request, from
  * the visibility mode (hidden / trial / live) a super admin sets,
  * the person's employee record (must be active), and
  * their OOS access: per area none / view / update (oos_access).
Site super admins always get everything. Nothing the browser sends about
access is trusted; hiding a button in the app is convenience only.

    GET  /me  /meta  /people  /books?q=
    GET  /tasks?scope=mine|team|all
    GET/POST /titles · GET/DELETE /titles/{id}
    PATCH /titles/{id}/stages/{key}        assignee, due, checklist, details
    POST  /titles/{id}/stages/{key}/done   only when the gate is clear
    POST  /titles/{id}/stages/{key}/skip   optional stages only (new edition's agreement)
    POST/GET /titles/{id}/agreement        signed PDF — contracts access only
    POST  /titles/{id}/updates             timeline note
    POST  /titles/{id}/stop | /resume      management
    GET/POST /dispatch · PATCH/DELETE /dispatch/{id}
    GET/POST /reprints · POST /reprints/{id}/close · DELETE /reprints/{id}
    GET/PUT /settings · POST /go-live · GET /access · PUT /access/{employee_id}   super admin

Delete is super admin only, everywhere, and is a soft delete (kept, hidden,
audited). Collections: oos_titles, oos_events, oos_dispatch, oos_reprints,
oos_access; integrations key oos_settings.
"""
from __future__ import annotations

import asyncio
import html
import logging
import re
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

import hr_core
import oos_core as core
import rbac
from audit import audit_log
from extensions import db, get_current_user

log = logging.getLogger("oakbridge.oos")
router = APIRouter(prefix="/api/oos", tags=["oos"])
SETTINGS_KEY = "oos_settings"
AGREEMENT_MAX = 20 * 1024 * 1024
SITE = "https://www.oakbridge.in"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _today() -> date:
    return (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).date()


# ------------------------------------------------------------------ context ---
class Ctx:
    def __init__(self, user, people, me, sa, access, settings, has_tasks=False):
        self.user, self.people, self.me, self.sa, self.access, self.settings = user, people, me, sa, access, settings
        self.has_tasks = has_tasks
        # Opening OOS: every active employee (Trial / Live). What they see is
        # per section. Emails still follow core.member (testers in Trial).
        self.member = core.can_open(settings["mode"], sa, me)

    def can(self, area: str, need: str = "update") -> bool:
        return core.can(self.access, area, need, self.sa)

    @property
    def name(self) -> str:
        return (self.me or {}).get("name") or self.user.get("name") or self.user.get("email", "")

    @property
    def trial(self) -> bool:
        return self.settings["mode"] != "live"


async def _settings() -> dict:
    d = await db.integrations.find_one({"key": SETTINGS_KEY}, {"_id": 0}) or {}
    return {"mode": d.get("mode") if d.get("mode") in core.MODES else "hidden", "testers": d.get("testers") or [],
            "stages": d.get("stages") or {}, "went_live_at": d.get("went_live_at"),
            # R3: the 10 am email and escalation (on unless switched off).
            "digest": d.get("digest", True) is not False, "escalate": d.get("escalate", True) is not False,
            "escalate_after": d.get("escalate_after") if isinstance(d.get("escalate_after"), int) and 1 <= d["escalate_after"] <= 30 else 3,
            "last_daily": d.get("last_daily"),
            # Deadlines (Dec 2026): count working days from the HRM calendar;
            # escalate once, then remind every N days (0 = once only).
            "working_days": d.get("working_days", True) is not False,
            "escalate_repeat": d.get("escalate_repeat") if isinstance(d.get("escalate_repeat"), int) and 0 <= d["escalate_repeat"] <= 30 else 3,
            # Emails about assignments / tasks / access to each person (Dec 2026).
            "notify": d.get("notify", True) is not False}


async def _calendar(st: Optional[dict] = None):
    """The company calendar from the HRM (national holidays + the company's
    weekly off) when Settings → "Count working days" is on, else None
    (calendar days). Never raises: no calendar = calendar days."""
    st = st or await _settings()
    if not st.get("working_days", True):
        return None
    try:
        hs = await db.integrations.find_one({"key": "hr_settings"}, {"_id": 0, "weekly_off": 1}) or {}
        weekly = hr_core.clean_weekly_off(hs.get("weekly_off"))
        holidays: set = set()
        async for doc in db.hr_holidays.find({}, {"_id": 0, "rows": 1}):
            holidays |= {r["date"] for r in doc.get("rows") or [] if r.get("kind") == "national" and r.get("date")}
        return (holidays, weekly)
    except Exception:  # noqa: BLE001
        log.exception("oos: calendar unavailable — using calendar days")
        return None


async def _ctx(user: dict) -> Ctx:
    import hrm  # late: hrm imports a lot, and tests stub it
    people = await hrm._people()
    me = await hrm._me(user, people)
    access = await db.oos_access.find_one({"employee_id": me["id"]}, {"_id": 0}) if me else None
    has_tasks = bool(me and (await db.oos_todos.find_one({"assignee_id": me["id"], "deleted": {"$ne": True}}, {"_id": 1})
                             or await db.oos_extensions.find_one({"approvers": me["id"], "status": "pending"}, {"_id": 1})))
    return Ctx(user, people, me, rbac.is_superadmin(user.get("role")), access, await _settings(), has_tasks)


async def member_ctx(user: dict = Depends(get_current_user)) -> Ctx:
    c = await _ctx(user)
    if not c.member:
        raise HTTPException(status_code=403, detail="OOS isn't open yet — it's being set up.")
    return c


def _need(ok: bool, what: str = "You don't have update access to this part of OOS.") -> None:
    if not ok:
        raise HTTPException(status_code=403, detail=what)


async def _audit(c: Ctx, action: str, meta: dict) -> None:
    await audit_log(db, action, email=c.user.get("email", ""), role=c.user.get("role", ""), meta=meta)


async def _event(title_id: str, c, text: str, kind: str = "system", stage: Optional[str] = None) -> None:
    """A timeline line. `stage` tags it, so people for whom that stage is
    Hidden don't see its details on the timeline either."""
    await db.oos_events.insert_one({"id": uuid.uuid4().hex, "title_id": title_id, "at": _now(), "by": c.name, "kind": kind,
                                    "text": text[:1000], "stage": stage})


def _active_emp(c: Ctx, emp_id: Optional[str]) -> Optional[dict]:
    p = c.people.get(emp_id or "")
    return p if p and p.get("status") == "active" else None


async def _access_map() -> dict:
    return {a["employee_id"]: a async for a in db.oos_access.find({}, {"_id": 0})}


async def _assignee_ok(emp_id: Optional[str], section: str, c: Ctx) -> None:
    """A task may only go to an active employee who can update that section —
    otherwise it would sit on someone who can't act on it."""
    if not emp_id:
        return
    _need(bool(_active_emp(c, emp_id)), "That person isn't an active employee.")
    acc = await db.oos_access.find_one({"employee_id": emp_id}, {"_id": 0})
    if not core.can(acc, section, "update"):
        raise HTTPException(status_code=400, detail=f"{c.people[emp_id].get('name', 'They')} doesn't have update access to "
                                                    f"{core.SECTIONS.get(section, section)} — give it in Settings first.")


def _sees(c: Ctx, section: str) -> bool:
    return c.can(section, "view")


def _sees_pipeline(c: Ctx) -> bool:
    """Can see at least one stage. Someone in OOS only because they were given
    a task sees no book pipeline at all."""
    return c.sa or any(_sees(c, s["key"]) for s in core.STAGES)


# --------------------------------------------------------------- notifications ---
NOTIFY_WHEN = ("now", "digest", "none")


async def _sa_user_ids() -> set:
    """Login ids of super admins — an employee whose login is a super admin
    gets OOS emails even with no OOS access of their own (they can open
    everything), e.g. "task done" for a task they created."""
    return {u["id"] async for u in db.users.find({"role": {"$in": list(rbac.SUPERADMIN_ROLES)}}, {"_id": 0, "id": 1})}


def _can_receive(st: dict, p: dict, acc: Optional[dict], sa_ids: set, has_tasks: bool = False) -> bool:
    if not p.get("work_email") or p.get("status") != "active":
        return False
    return (p.get("user_id") in sa_ids) or core.member(st["mode"], False, p, acc, st.get("testers") or [], has_tasks)


async def _task_holders() -> set:
    """Employees who have been given a task (they may open OOS for it)."""
    return {d["assignee_id"] async for d in db.oos_todos.find({"deleted": {"$ne": True}}, {"_id": 0, "assignee_id": 1})}


async def _notify(c, emp_id: Optional[str], subject: str, text: str, link: str, when: str = "digest") -> None:
    """Tell one employee by email (Dec 2026): "now" sends straight away,
    "digest" waits for the 10 am email, "none" doesn't email. The person who
    acts chooses (a pop-up in OOS); nobody is emailed about their own action.
    Nothing goes out while OOS is Hidden, to people who can't open OOS, or
    when Settings → Emails is off. Never raises."""
    try:
        if when not in ("now", "digest") or not emp_id:
            return
        if getattr(c, "me", None) and c.me and c.me.get("id") == emp_id:
            return
        st = c.settings
        p = (c.people or {}).get(emp_id) or {}
        acc = await db.oos_access.find_one({"employee_id": emp_id}, {"_id": 0})
        holds = bool(await db.oos_todos.find_one({"assignee_id": emp_id, "deleted": {"$ne": True}}, {"_id": 1}))
        if not st.get("notify", True) or st["mode"] == "hidden" or not _can_receive(st, p, acc, await _sa_user_ids(), holds):
            return
        doc = {"id": uuid.uuid4().hex, "to": emp_id, "subject": subject[:160], "text": text[:1000], "link": link, "when": when,
               "at": _now(), "by": c.name, "sent_at": None}
        await db.oos_notices.insert_one(dict(doc))
        if when == "now":
            from emailer import send_email
            body = (f"<p>{html.escape(text)}</p><p><a href='{SITE}{link}'>Open in OOS</a></p>"
                    f"<p style='color:#6B7280'>From {html.escape(c.name)} via OakBridge OOS</p>")
            if await send_email(p["work_email"], subject, body):
                await db.oos_notices.update_one({"id": doc["id"]}, {"$set": {"sent_at": _now()}})
    except Exception:  # noqa: BLE001 — an email problem must not undo the change
        log.exception("oos: notify failed")


# ---------------------------------------------------------------- me / meta ---
@router.get("/me")
async def oos_me(user: dict = Depends(get_current_user)):
    c = await _ctx(user)
    if not c.member:
        raise HTTPException(status_code=403, detail="OOS isn't open yet — it's being set up.")
    mine = await _task_rows(c, "mine")
    return {"name": c.name, "employee_id": (c.me or {}).get("id"), "superadmin": c.sa, "mode": c.settings["mode"],
            "sections": {k: core.level(c.access, k, c.sa) for k in core.SECTIONS},
            "team": bool(c.me and hr_core.reports_of(c.people, c.me["id"])),
            "counts": core.counts(mine["tasks"])}


@router.get("/meta")
async def oos_meta(c: Ctx = Depends(member_ctx)):
    st = core.stage_settings(c.settings["stages"])
    return {"stages": [{**s, **st[s["key"]]} for s in core.STAGES], "sections": core.SECTIONS, "task_categories": core.TASK_CATEGORIES,
            "types": {k: {"label": v["label"], "skip": sorted(v["skip"]), "optional": sorted(v["optional"])} for k, v in core.TYPES.items()},
            "channels": core.DISPATCH_CHANNELS, "flow": core.DISPATCH_FLOW}


@router.get("/people")
async def oos_people(c: Ctx = Depends(member_ctx)):
    """Active employees, for assignee pickers (and Settings). Members see who
    can UPDATE which area — needed to pick an assignee — not the full matrix."""
    acc = await _access_map()
    rows = []
    for p in c.people.values():
        if p.get("status") != "active":
            continue
        a = acc.get(p["id"])
        row = {"id": p["id"], "name": p.get("name", ""), "designation": p.get("designation", ""), "department": p.get("department", ""),
               "can_update": [k for k in core.SECTIONS if core.can(a, k, "update")],
               "member": core.has_any(a)}
        if c.sa:
            row["sections"] = {k: v for k, v in core.sections_of(a).items() if v != "none"}
            row["tester"] = p["id"] in c.settings["testers"]
        rows.append(row)
    return sorted(rows, key=lambda r: r["name"].lower())


@router.get("/books")
async def oos_books(q: str = "", c: Ctx = Depends(member_ctx)):
    q = (q or "").strip()[:60]
    if len(q) < 2:
        return []
    rx = {"$regex": re.escape(q), "$options": "i"}
    return await db.books.find({"$or": [{"title": rx}, {"isbn": rx}, {"author": rx}]},
                               {"_id": 0, "id": 1, "title": 1, "author": 1, "isbn": 1, "price": 1, "original_price": 1,
                                "stock": 1, "enabled": 1, "cover_image": 1}).limit(10).to_list(10)


# -------------------------------------------------------------------- tasks ---
async def _task_rows(c: Ctx, scope: str) -> dict:
    await sync_all()
    today = _today()
    titles = await db.oos_titles.find({"status": "active", "deleted": {"$ne": True}}, {"_id": 0, "id": 1, "title": 1, "type": 1, "status": 1,
                                                                                    "current": 1, "stages": 1}).to_list(2000)
    rows = core.tasks_from(titles, today)
    # Amazon / Flipkart requests are records only — no task for anyone.
    async for d in db.oos_dispatch.find({"status": {"$in": ["requested", "approved", "packed", "dispatched"]}, "deleted": {"$ne": True},
                                         "record_only": {"$ne": True}}, {"_id": 0}):
        nxt = core.DISPATCH_FLOW[core.DISPATCH_FLOW.index(d["status"]) + 1]
        rows.append({"kind": "dispatch", "id": d["id"], "title": d.get("customer") or core.DISPATCH_CHANNELS.get(d["channel"], ""),
                     "stage": nxt, "stage_label": f"Dispatch → {nxt}", "area": core.DISPATCH_AREA[nxt], "channel": d["channel"],
                     "assignee_id": d.get("assignee_id"), "due": d.get("needed_by"), "urgency": core.urgency(d.get("needed_by"), today)})
    # Tasks made by a person (Dec 2026).
    async for d in db.oos_todos.find({"status": "open", "deleted": {"$ne": True}}, {"_id": 0}):
        cat = core.TASK_CATEGORIES.get(d.get("category") or "other", "Other")
        rows.append({"kind": "todo", "id": d["id"], "title": d["what"], "stage": "todo", "area": "create_tasks", "category": d.get("category") or "other",
                     "stage_label": ("Urgent task" if d.get("priority") == "urgent" else "Task") + f" · {cat}", "priority": d.get("priority", "normal"),
                     "assignee_id": d.get("assignee_id"), "created_by_id": d.get("created_by_id"), "due": d.get("due"),
                     "urgency": core.urgency(d.get("due"), today), "title_id": d.get("title_id")})
    me = (c.me or {}).get("id")

    def visible(r: dict) -> bool:
        if r["kind"] == "stage":
            return _sees(c, r["stage"])
        if r["kind"] == "dispatch":
            return any(_sees(c, k) for k in ("sales", "fulfilment", "management"))
        return c.sa or r.get("assignee_id") == me or r.get("created_by_id") == me or _sees(c, "management")
    rows = [r for r in rows if visible(r)]
    cal = await _calendar(c.settings)
    for r in rows:
        r["assignee"] = (c.people.get(r.get("assignee_id") or "") or {}).get("name", "")
        if r["urgency"] == "overdue":
            r["late_days"] = core.late_days(r.get("due"), today, cal)   # working days when the calendar is on
    if scope == "all":
        _need(c.sa or c.can("management", "view"), "Only management sees everyone's tasks.")
        picked, free = rows, []
    elif scope == "team":
        team = hr_core.reports_of(c.people, me) if me else set()
        _need(bool(team) or c.sa, "You don't have a team in the HRM.")
        picked, free = [r for r in rows if r.get("assignee_id") in team], []
    else:
        picked = [r for r in rows if me and r.get("assignee_id") == me]
        free = [r for r in rows if not r.get("assignee_id") and r["kind"] != "todo" and c.can(r["area"], "update")]
    return {"tasks": core.sort_tasks(picked), "unassigned": core.sort_tasks(free)}


@router.get("/tasks")
async def oos_tasks(scope: str = "mine", c: Ctx = Depends(member_ctx)):
    if scope not in ("mine", "team", "all"):
        raise HTTPException(status_code=400, detail="scope is mine, team or all")
    out = await _task_rows(c, scope)
    out["counts"] = core.counts(out["tasks"])
    out["reprints"] = await _open_reprints()
    # New editions that are out: send the alert (catalogue / management).
    out["reminders"] = ([{"id": t["id"], "title": t["title"], "previous_title": t.get("previous_title")}
                         async for t in db.oos_titles.find({"edition_alert": "pending", "deleted": {"$ne": True}}, {"_id": 0, "id": 1, "title": 1, "previous_title": 1})]
                        if c.can("available") or c.can("management") else [])
    return out


# ------------------------------------------------------------------- titles ---
def _view_title(t: dict, c: Ctx) -> dict:
    """What this person may see of a title: stages Hidden for them are
    "restricted" (status only), and the agreement file's details need
    Agreements access."""
    t = dict(t)
    ag = (t.get("stages") or {}).get("agreement") or {}
    f = (ag.get("fields") or {}).get("agreement_file")
    if f and not c.can("agreements", "view"):
        stages = dict(t["stages"])
        stages["agreement"] = {**ag, "fields": {**ag["fields"], "agreement_file": {"present": True}}}
        t["stages"] = stages
    t["stages"] = core.restrict(t.get("stages") or {}, c.access, c.sa)
    return t


async def _title(title_id: str) -> dict:
    t = await db.oos_titles.find_one({"id": title_id, "deleted": {"$ne": True}}, {"_id": 0})
    if not t:
        raise HTTPException(status_code=404, detail="Title not found")
    return t


@router.get("/titles")
async def titles_list(status: str = "active", c: Ctx = Depends(member_ctx)):
    if not _sees_pipeline(c):
        return []
    await sync_all()
    q: dict = {"deleted": {"$ne": True}}
    if status in ("active", "done", "stopped"):
        q["status"] = status
    rows = await db.oos_titles.find(q, {"_id": 0}).sort("created_at", -1).to_list(2000)
    today = _today()
    out = []
    for t in rows:
        rec = (t.get("stages") or {}).get(t.get("current") or "") or {}
        if t.get("current") and not _sees(c, t["current"]):
            rec = {}   # the title is at a stage Hidden for this person: no who / when
        out.append({k: t.get(k) for k in ("id", "title", "authors", "type", "status", "current", "trial", "created_at")}
                   | {"assignee": (c.people.get(rec.get("assignee_id") or "") or {}).get("name", ""), "due": rec.get("due"),
                      "urgency": core.urgency(rec.get("due"), today) if t.get("status") == "active" else "none",
                      # Each stage's status, for the Pipeline's green / yellow / red step colours.
                      "stage_status": {k: (v or {}).get("status") for k, v in (t.get("stages") or {}).items()}})
    return out


class TitleBody(BaseModel):
    type: str = "new_title"
    title: str
    authors: Optional[str] = ""
    category: Optional[str] = ""
    formats: List[str] = ["print"]
    previous_book_id: Optional[str] = None
    notes: Optional[str] = ""


@router.post("/titles")
async def titles_create(body: TitleBody, c: Ctx = Depends(member_ctx)):
    first = "review" if body.type == "new_edition" else "proposal"
    _need(c.can(first) or c.can("management"), f"Starting a title needs update access to {core.STAGE[first]['label']}.")
    if body.type not in core.TYPES:
        raise HTTPException(status_code=400, detail="Pick New title or New edition.")
    title = " ".join((body.title or "").split())[:200]
    if len(title) < 2:
        raise HTTPException(status_code=400, detail="Give the book a working title.")
    prev = None
    if body.type == "new_edition":
        if not body.previous_book_id:
            raise HTTPException(status_code=400, detail="Pick the current edition on the website.")
        prev = await db.books.find_one({"id": body.previous_book_id}, {"_id": 0, "id": 1, "title": 1})
        if not prev:
            raise HTTPException(status_code=400, detail="That book isn't in the catalogue.")
    doc = await _create_title(c, body.type, title, body.authors, body.category, body.formats, prev, body.notes)
    return _view_title(doc, c)


async def _create_title(c: Ctx, kind: str, title: str, authors, category, formats, prev, notes, extra: Optional[dict] = None,
                        first_checks: Optional[list] = None) -> dict:
    settings = core.stage_settings(c.settings["stages"])
    stages, first = core.new_stages(kind, _today(), settings, await _calendar(c.settings))
    if first_checks:
        stages[first]["checks"] = core.clean_checks(first, first_checks)
    doc = {"id": uuid.uuid4().hex, "type": kind, "title": title, "authors": " ".join((authors or "").split())[:200],
           "category": " ".join((category or "").split())[:80],
           "formats": [f for f in dict.fromkeys(formats or []) if f in ("print", "ebook", "kindle")] or ["print"],
           "previous_book_id": prev["id"] if prev else None, "previous_title": prev["title"] if prev else None,
           "notes": (notes or "").strip()[:2000], "status": "active", "current": first, "stages": stages,
           "trial": c.trial, "created_at": _now(), "created_by": c.name, "deleted": False, **(extra or {})}
    await db.oos_titles.insert_one(dict(doc))
    await _event(doc["id"], c, f"{core.TYPES[kind]['label']} started. {core.STAGE[first]['label']} is due {stages[first]['due']}.")
    await _audit(c, "OOS_TITLE_CREATED", {"id": doc["id"], "type": kind, "trial": c.trial, "submission": (extra or {}).get("submission_id")})
    return doc


@router.post("/titles/from-submission/{sub_id}")
async def titles_from_submission(sub_id: str, c: Ctx = Depends(member_ctx)):
    """Admin → Inbox → Submissions → "Start OOS title" (R2). A person decides
    which proposals become titles — website submissions include spam and
    unsuitable proposals, so nothing is created automatically. One title per
    submission. Only the author's NAME travels into OOS (everyone in OOS sees
    titles); email / phone stay in Submissions, linked by id."""
    _need(c.can("proposal") or c.can("management"), "Starting a title needs update access to Proposal.")
    sub = await db.submissions.find_one({"id": sub_id}, {"_id": 0})
    if not sub:
        raise HTTPException(status_code=404, detail="Submission not found")
    have = await db.oos_titles.find_one({"submission_id": sub_id, "deleted": {"$ne": True}}, {"_id": 0, "id": 1})
    if have:
        raise HTTPException(status_code=409, detail="This submission is already a title in OOS.")
    title = " ".join((sub.get("working_title") or "").split())[:200] or "Untitled proposal"
    notes = "From a website submission. " + ((sub.get("synopsis") or "").strip()[:1800])
    doc = await _create_title(c, "new_title", title, sub.get("name"), sub.get("category"), ["print"], None, notes,
                              extra={"submission_id": sub_id},
                              first_checks=[1])   # "Author details recorded" — they came with the submission
    return _view_title(doc, c)


@router.get("/submission-links")
async def submission_links(c: Ctx = Depends(member_ctx)):
    """{submission id: title id} — so Submissions can show "In OOS"."""
    return {t["submission_id"]: t["id"] async for t in db.oos_titles.find({"submission_id": {"$nin": [None, ""]}, "deleted": {"$ne": True}},
                                                                          {"_id": 0, "id": 1, "submission_id": 1})}


@router.get("/titles/{title_id}")
async def titles_get(title_id: str, c: Ctx = Depends(member_ctx)):
    t = await _title(title_id)
    if not _sees_pipeline(c):
        # Only a book linked to one of their own tasks, and even then every stage shows as Restricted.
        mine = (c.me or {}).get("id")
        _need(bool(mine and await db.oos_todos.find_one({"assignee_id": mine, "title_id": title_id, "deleted": {"$ne": True}}, {"_id": 1})),
              "You don't have access to the book pipeline.")
    if t.get("status") == "active" and t.get("current") in core.AUTO_KEYS:
        await _sync_title(t, await _system())
        t = await _title(title_id)
    events = [e for e in await db.oos_events.find({"title_id": title_id}, {"_id": 0}).sort("at", -1).to_list(300)
              if not e.get("stage") or _sees(c, e["stage"])]
    out = _view_title(t, c)
    for rec in out["stages"].values():
        if rec.get("assignee_id"):
            rec["assignee"] = (c.people.get(rec["assignee_id"]) or {}).get("name", "")
    nbi = (t["stages"].get("nbi") or {}).get("fields") or {}
    lid = ((t["stages"].get("listing") or {}).get("fields") or {}).get("book_id")
    book = await db.books.find_one({"id": lid}, {"_id": 0, "id": 1, "title": 1, "price": 1, "original_price": 1, "enabled": 1, "stock": 1}) if lid else None
    out["gate"] = ({t["current"]: core.gate(t["current"], t["stages"][t["current"]], {"book": book, "nbi_mrp": nbi.get("mrp")})}
                   if t.get("current") and t["status"] == "active" and _sees(c, t["current"]) else {})
    out["listing_book"] = book if _sees(c, "listing") else None
    cur = out["stages"].get(t.get("current") or "") or {}
    if t["status"] == "active" and cur.get("due") and not cur.get("restricted"):
        # Same "days late" as My tasks (working days when that's on).
        cur["late_now"] = core.late_days(cur["due"], _today(), await _calendar(c.settings))
    return {"title": out, "events": events}


class StagePatch(BaseModel):
    assignee_id: Optional[str] = None
    clear_assignee: bool = False
    due: Optional[str] = None
    reason: Optional[str] = None       # required when the due date moves
    notify: Optional[str] = "digest"   # now | digest | none — the pop-up's choice
    checks: Optional[List[int]] = None
    fields: Optional[dict] = None


@router.patch("/titles/{title_id}/stages/{key}")
async def stage_patch(title_id: str, key: str, body: StagePatch, c: Ctx = Depends(member_ctx)):
    if key not in core.STAGE:
        raise HTTPException(status_code=404, detail="Unknown stage")
    t = await _title(title_id)
    rec = t["stages"][key]
    _need(t["status"] == "active" and rec.get("status") == "active", "Only the current stage of an active title can be changed.")
    area = key   # each stage is its own section
    upd, notes = {}, []
    if body.checks is not None or body.fields is not None:
        _need(c.can(area), f"Updating this stage needs update access to {core.STAGE[key]['label']}.")
        if body.checks is not None:
            upd[f"stages.{key}.checks"] = core.clean_checks(key, body.checks)
        if body.fields is not None:
            try:
                f = core.clean_fields(key, body.fields)
            except ValueError as e:
                raise HTTPException(status_code=400, detail=str(e))
            for k, v in f.items():
                upd[f"stages.{key}.fields.{k}"] = v
            if key == "listing" and f.get("book_id"):
                _need(bool(await db.books.find_one({"id": f["book_id"]}, {"_id": 1})), "That book isn't in the catalogue.")
    if body.assignee_id is not None or body.clear_assignee or body.due is not None:
        _need(c.can(area) or c.can("management"), "Reassigning needs update access to this stage or to Management.")
        if body.clear_assignee:
            upd[f"stages.{key}.assignee_id"] = None
            notes.append("Unassigned.")
        elif body.assignee_id is not None:
            await _assignee_ok(body.assignee_id, area, c)
            upd[f"stages.{key}.assignee_id"] = body.assignee_id
            notes.append(f"Assigned to {c.people[body.assignee_id].get('name', '')}.")
        push = None
        if body.due is not None and body.due != rec.get("due"):
            try:
                date.fromisoformat(body.due)
            except ValueError:
                raise HTTPException(status_code=400, detail="Due date: use a date.")
            try:
                reason = core.clean_reason(body.reason)
            except ValueError as e:
                raise HTTPException(status_code=400, detail=str(e))
            upd[f"stages.{key}.due"] = body.due
            push = {f"stages.{key}.due_history": {"from": rec.get("due"), "to": body.due, "reason": reason, "by": c.name, "at": _now()}}
            notes.append(f"Due date moved {rec.get('due') or '—'} → {body.due}: {reason}")
    else:
        push = None
    if not upd:
        raise HTTPException(status_code=400, detail="Nothing to change.")
    upd["updated_at"] = _now()
    res = await db.oos_titles.update_one({"id": title_id, "current": key, "status": "active"}, {"$set": upd, **({"$push": push} if push else {})})
    if not res.modified_count:
        raise HTTPException(status_code=409, detail="This title just changed — refresh.")
    if notes:
        await _event(title_id, c, f"{core.STAGE[key]['label']}: " + " ".join(notes), stage=key)
        # Tell whoever now holds this stage (assigned to them, or its due date moved).
        who = body.assignee_id or (None if body.clear_assignee else rec.get("assignee_id"))
        if who and (body.assignee_id or body.due is not None):
            due = body.due or rec.get("due")
            await _notify(c, who, f"OOS: {core.STAGE[key]['label']} · {t['title']}",
                          (f"{c.name} assigned you “{core.STAGE[key]['label']}” for {t['title']}" if body.assignee_id else
                           f"{c.name} changed the due date of “{core.STAGE[key]['label']}” for {t['title']}") + (f", due {due}." if due else "."),
                          f"/oos?v=pipeline&t={title_id}", body.notify or "digest")
    return await titles_get(title_id, c)


async def _advance(t: dict, key: str, c: Ctx, status: str, note: str) -> dict:
    today = _today()
    settings = core.stage_settings(c.settings["stages"])
    stages = t["stages"]
    nxt = core.next_key({**stages, key: {"status": status}}, key)
    cal = await _calendar(c.settings)
    upd = {f"stages.{key}.status": status, f"stages.{key}.done_on": today.isoformat(), f"stages.{key}.done_by": c.name, "updated_at": _now(),
           # Late history: how many (working) days after its due date it finished; 0 = on time.
           f"stages.{key}.late_days": core.late_days((stages.get(key) or {}).get("due"), today, cal) if status == "done" else 0}
    if nxt:
        st = settings[nxt]
        upd.update({"current": nxt, f"stages.{nxt}.status": "active", f"stages.{nxt}.assignee_id": st["owner"],
                    f"stages.{nxt}.due": core.add_working(today, st["days"], cal), f"stages.{nxt}.started_on": today.isoformat()})
    else:
        upd.update({"current": None, "status": "done", "completed_on": today.isoformat()})
        if t.get("type") == "new_edition":
            # R2: remind the team to send the "new edition" alert to people
            # who wished for or bought the old one (sending stays manual).
            upd["edition_alert"] = "pending"
    res = await db.oos_titles.update_one({"id": t["id"], "current": key, "status": "active"}, {"$set": upd})
    if not res.modified_count:
        raise HTTPException(status_code=409, detail="This title just changed — refresh.")
    tail = f" Next: {core.STAGE[nxt]['label']}, due {upd[f'stages.{nxt}.due']}." if nxt else " All stages done — the book is available."
    if upd.get("edition_alert") == "pending":
        tail += f" Reminder: send the new-edition alert to readers of {t.get('previous_title') or 'the old edition'}."
    await _event(t["id"], c, note + tail, stage=key)
    if nxt and upd.get(f"stages.{nxt}.assignee_id"):
        # The next stage's default owner hears about it in the 10 am email.
        await _notify(c, upd[f"stages.{nxt}.assignee_id"], f"OOS: {core.STAGE[nxt]['label']} · {t['title']}",
                      f"{t['title']} has reached “{core.STAGE[nxt]['label']}”, assigned to you, due {upd[f'stages.{nxt}.due']}.",
                      f"/oos?v=pipeline&t={t['id']}", "digest")
    return upd


@router.post("/titles/{title_id}/stages/{key}/done")
async def stage_done(title_id: str, key: str, c: Ctx = Depends(member_ctx)):
    if key not in core.STAGE:
        raise HTTPException(status_code=404, detail="Unknown stage")
    t = await _title(title_id)
    rec = t["stages"][key]
    _need(t["status"] == "active" and t.get("current") == key, "Only the current stage can be marked done.")
    _need(c.can(key), f"Marking this done needs update access to {core.STAGE[key]['label']}.")
    lid = (rec.get("fields") or {}).get("book_id")
    book = await db.books.find_one({"id": lid}, {"_id": 0}) if lid else None
    missing = core.gate(key, rec, {"book": book, "nbi_mrp": ((t["stages"].get("nbi") or {}).get("fields") or {}).get("mrp")})
    if missing:
        raise HTTPException(status_code=400, detail="Still needed: " + "; ".join(missing))
    await _advance(t, key, c, "done", f"{core.STAGE[key]['label']} done.")
    await _audit(c, "OOS_STAGE_DONE", {"title": title_id, "stage": key})
    return await titles_get(title_id, c)


@router.post("/titles/{title_id}/stages/{key}/skip")
async def stage_skip(title_id: str, key: str, c: Ctx = Depends(member_ctx)):
    t = await _title(title_id)
    _need(key in core.TYPES[t["type"]]["optional"], "This stage can't be skipped.")
    _need(t["status"] == "active" and t.get("current") == key, "Only the current stage can be skipped.")
    _need(c.can(key), f"Needs update access to {core.STAGE[key]['label']}.")
    await _advance(t, key, c, "not_needed", f"{core.STAGE[key]['label']} marked not needed (same terms).")
    await _audit(c, "OOS_STAGE_SKIPPED", {"title": title_id, "stage": key})
    return await titles_get(title_id, c)


@router.post("/titles/{title_id}/agreement")
async def agreement_upload(title_id: str, file: UploadFile = File(...), c: Ctx = Depends(member_ctx)):
    from features import APP_NAME, put_object
    from uploads_guard import is_pdf, read_limited, require_safe_pdf
    _need(c.can("agreements"), "Uploading agreements needs update access to Agreements.")
    t = await _title(title_id)
    _need(t["status"] == "active" and t.get("current") == "agreement", "Upload the agreement while its stage is current.")
    data = await read_limited(file, AGREEMENT_MAX, "Agreement")
    if not is_pdf(data):
        raise HTTPException(status_code=400, detail="Upload the signed agreement as a PDF.")
    require_safe_pdf(data, "This PDF", allow_encrypted=True)
    # "contracts" is a private storage path (features._is_private_path): the
    # private bucket, never the public CDN. Served only via agreement_get.
    path = f"{APP_NAME}/contracts/{title_id}/{uuid.uuid4().hex}.pdf"
    await asyncio.to_thread(put_object, path, data, "application/pdf")
    meta = {"path": path, "name": (file.filename or "agreement.pdf")[-120:], "size": len(data), "at": _now(), "by": c.name}
    await db.oos_titles.update_one({"id": title_id}, {"$set": {"stages.agreement.fields.agreement_file": meta, "updated_at": _now()}})
    await _event(title_id, c, "Signed agreement uploaded (visible to Agreements access only).", stage="agreement")
    await _audit(c, "OOS_AGREEMENT_UPLOADED", {"title": title_id, "size": len(data)})
    return await titles_get(title_id, c)


@router.get("/titles/{title_id}/agreement")
async def agreement_get(title_id: str, c: Ctx = Depends(member_ctx)):
    from features import get_object
    _need(c.can("agreements", "view"), "Only Agreements access can open agreements.")
    t = await _title(title_id)
    f = (((t["stages"].get("agreement") or {}).get("fields") or {}).get("agreement_file")) or {}
    if not f.get("path"):
        raise HTTPException(status_code=404, detail="No agreement uploaded")
    data, _ = await asyncio.to_thread(get_object, f["path"])
    await _audit(c, "OOS_AGREEMENT_VIEWED", {"title": title_id})
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": 'inline; filename="agreement.pdf"', "Cache-Control": "private, no-store"})


class NoteBody(BaseModel):
    text: str


@router.post("/titles/{title_id}/updates")
async def title_note(title_id: str, body: NoteBody, c: Ctx = Depends(member_ctx)):
    _need(c.sa or any(c.can(a) for a in core.SECTIONS), "Adding updates needs update access to some part of OOS.")
    await _title(title_id)
    text = (body.text or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="Write the update first.")
    await _event(title_id, c, text, kind="note")
    return {"ok": True}


@router.post("/titles/{title_id}/stop")
async def title_stop(title_id: str, body: NoteBody, c: Ctx = Depends(member_ctx)):
    _need(c.can("management"), "Stopping a title needs update access to Management.")
    t = await _title(title_id)
    _need(t["status"] == "active", "Only an active title can be stopped.")
    await db.oos_titles.update_one({"id": title_id}, {"$set": {"status": "stopped", "stopped_on": _today().isoformat(), "updated_at": _now()}})
    await _event(title_id, c, "Stopped. " + (body.text or "").strip()[:500])
    await _audit(c, "OOS_TITLE_STOPPED", {"title": title_id})
    return {"ok": True}


@router.post("/titles/{title_id}/resume")
async def title_resume(title_id: str, c: Ctx = Depends(member_ctx)):
    _need(c.can("management"), "Restarting a title needs update access to Management.")
    t = await _title(title_id)
    _need(t["status"] == "stopped", "Only a stopped title can be restarted.")
    await db.oos_titles.update_one({"id": title_id}, {"$set": {"status": "active", "updated_at": _now()}})
    await _event(title_id, c, "Restarted.")
    return {"ok": True}


@router.delete("/titles/{title_id}")
async def title_delete(title_id: str, c: Ctx = Depends(member_ctx)):
    _need(c.sa, "Only a super admin can delete.")
    await _title(title_id)
    await db.oos_titles.update_one({"id": title_id}, {"$set": {"deleted": True, "deleted_at": _now(), "deleted_by": c.name}})
    await _audit(c, "OOS_TITLE_DELETED", {"title": title_id})
    return {"ok": True}


@router.post("/titles/{title_id}/edition-alert-done")
async def edition_alert_done(title_id: str, c: Ctx = Depends(member_ctx)):
    _need(c.can("available") or c.can("management"), "Needs update access to Available to buy or Management.")
    res = await db.oos_titles.update_one({"id": title_id, "edition_alert": "pending"}, {"$set": {"edition_alert": "done"}})
    if not res.modified_count:
        raise HTTPException(status_code=404, detail="No pending alert for this title")
    await _event(title_id, c, "New-edition alert sent.")
    return {"ok": True}


# ------------------------------------------------------ automatic steps (R2) ---
class _System:
    """Who an automatic step is recorded as: "System", on the timeline and in
    the audit log, with what triggered it in the note."""
    name = "System"
    user = {"email": "system", "role": "system"}

    def __init__(self, settings):
        self.settings = settings


async def _system() -> _System:
    return _System(await _settings())


_last_sync = 0.0
SYNC_EVERY = 60   # seconds — /me runs on every admin page for the badge


async def sync_all(force: bool = False) -> int:
    """Move every title whose current stage the system can complete. Runs when
    OOS is read (throttled) — no background job on the 512 MB box. Never
    raises: an automation hiccup must not break My tasks."""
    global _last_sync
    import time
    if not force and time.monotonic() - _last_sync < SYNC_EVERY:
        return 0
    _last_sync = time.monotonic()
    n = 0
    try:
        sysc = await _system()
        async for t in db.oos_titles.find({"status": "active", "current": {"$in": list(core.AUTO_KEYS)}, "deleted": {"$ne": True}}, {"_id": 0}):
            n += await _sync_title(t, sysc)
    except Exception:  # noqa: BLE001
        log.exception("oos: sync failed")
    return n


async def _auto_ctx(t: dict) -> dict:
    st = t["stages"]
    bid = ((st.get("listing") or {}).get("fields") or {}).get("book_id")
    book = await db.books.find_one({"id": bid}, {"_id": 0}) if bid else None
    if not book:
        isbn = core.isbn_digits(((st.get("nbi") or {}).get("fields") or {}).get("isbn"))
        if len(isbn) in (10, 13):
            # ISBNs are stored with and without hyphens; compare digits only.
            async for b in db.books.find({"isbn": {"$regex": "^[0-9Xx -]+$"}}, {"_id": 0}):
                if core.isbn_digits(b.get("isbn")) == isbn:
                    book = b
                    break
    stock = None
    if book:
        press = (st.get("press") or {})
        since = (press.get("fields") or {}).get("sent_on") or press.get("done_on") or (t.get("created_at") or "")[:10]
        doc = await db.warehouse_docs.find_one(
            {"direction": "in", "status": "confirmed", "practice": {"$ne": True}, "confirmed_lines.book_id": book["id"],
             "confirmed_at": {"$gte": since}},
            {"_id": 0, "doc_number": 1, "confirmed_at": 1, "confirmed_lines": 1}, sort=[("confirmed_at", 1)])
        if doc:
            qty = sum(int(ln.get("qty") or 0) for ln in doc.get("confirmed_lines") or [] if ln.get("book_id") == book["id"])
            stock = {"at": (doc.get("confirmed_at") or "")[:10], "qty": qty, "doc": doc.get("doc_number") or "(no number)"}
    return {"book": book, "stock": stock}


async def _sync_title(t: dict, sysc) -> int:
    moved = 0
    for _ in range(len(core.AUTO_KEYS)):
        key = t.get("current")
        if t.get("status") != "active" or key not in core.AUTO_KEYS:
            break
        step = core.auto_step(key, t, await _auto_ctx(t))
        if not step:
            break
        upd = {f"stages.{key}.fields.{k}": v for k, v in step["fields"].items()}
        if step["checks"] is not None:
            upd[f"stages.{key}.checks"] = step["checks"]
        if upd:
            await db.oos_titles.update_one({"id": t["id"], "current": key}, {"$set": upd})
        if step["done"]:
            t = await db.oos_titles.find_one({"id": t["id"]}, {"_id": 0})
            try:
                await _advance(t, key, sysc, "done", f"{core.STAGE[key]['label']}: {step['note']}")
            except HTTPException:   # someone moved it meanwhile
                break
            await audit_log(db, "OOS_AUTO_STAGE_DONE", email="system", role="system", meta={"title": t["id"], "stage": key})
            moved += 1
        elif step["fields"]:
            await _event(t["id"], sysc, f"{core.STAGE[key]['label']}: {step['note']}", stage=key)
        t = await db.oos_titles.find_one({"id": t["id"]}, {"_id": 0})
        if not step["done"]:
            break
    return moved


# ----------------------------------------------------------------- dispatch ---
class DispatchItem(BaseModel):
    book_id: str
    qty: int


class DispatchBody(BaseModel):
    channel: str
    ref: Optional[str] = ""
    customer: Optional[str] = ""
    items: List[DispatchItem]
    needed_by: Optional[str] = None
    assignee_id: Optional[str] = None
    note: Optional[str] = ""


def _can_dispatch_view(c: Ctx) -> bool:
    return any(c.can(a, "view") for a in ("sales", "fulfilment", "management"))


@router.get("/dispatch")
async def dispatch_list(status: str = "open", c: Ctx = Depends(member_ctx)):
    _need(_can_dispatch_view(c), "Dispatch requests are for Sales, Fulfilment and Management.")
    q: dict = {"deleted": {"$ne": True}}
    if status == "open":
        q["status"] = {"$nin": ["delivered", "cancelled"]}
    elif status in core.DISPATCH_FLOW + ["cancelled"]:
        q["status"] = status
    rows = await db.oos_dispatch.find(q, {"_id": 0}).sort("created_at", -1).to_list(500)
    for r in rows:
        r["assignee"] = (c.people.get(r.get("assignee_id") or "") or {}).get("name", "")
    return rows


@router.post("/dispatch")
async def dispatch_create(body: DispatchBody, c: Ctx = Depends(member_ctx)):
    _need(c.can("sales"), "Raising a dispatch request needs update access to Sales.")
    if body.channel not in core.DISPATCH_CHANNELS:
        raise HTTPException(status_code=400, detail="Pick B2B, Website, Amazon or Flipkart.")
    customer = " ".join((body.customer or "").split())[:160]
    ref = " ".join((body.ref or "").split())[:80]
    if body.channel == "b2b" and not customer:
        raise HTTPException(status_code=400, detail="Who is it for? Enter the customer or institution.")
    if body.channel != "b2b" and not ref:
        raise HTTPException(status_code=400, detail="Enter the order number.")
    if not body.items or len(body.items) > 50:
        raise HTTPException(status_code=400, detail="Add between 1 and 50 books.")
    ids = [i.book_id for i in body.items]
    books = {b["id"]: b async for b in db.books.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "title": 1})}
    items = []
    for i in body.items:
        if i.book_id not in books:
            raise HTTPException(status_code=400, detail="One of the books isn't in the catalogue.")
        if not 1 <= int(i.qty) <= 10000:
            raise HTTPException(status_code=400, detail="Quantity must be 1 to 10,000.")
        items.append({"book_id": i.book_id, "title": books[i.book_id]["title"], "qty": int(i.qty)})
    if body.needed_by:
        try:
            date.fromisoformat(body.needed_by)
        except ValueError:
            raise HTTPException(status_code=400, detail="Needed by: use a date.")
    await _assignee_ok(body.assignee_id, "fulfilment", c)
    doc = {"id": uuid.uuid4().hex, "channel": body.channel, "ref": ref, "customer": customer, "items": items,
           "needed_by": body.needed_by or None, "assignee_id": body.assignee_id or None, "note": (body.note or "").strip()[:1000],
           # Amazon / Flipkart: a record only (they ship through the marketplace flow).
           "record_only": body.channel in ("amazon", "flipkart"),
           "status": "requested", "history": [{"at": _now(), "by": c.name, "status": "requested"}],
           "trial": c.trial, "created_at": _now(), "created_by": c.name, "deleted": False}
    await db.oos_dispatch.insert_one(dict(doc))
    await _audit(c, "OOS_DISPATCH_CREATED", {"id": doc["id"], "channel": body.channel, "items": len(items)})
    return doc


class DispatchPatch(BaseModel):
    status: Optional[str] = None
    assignee_id: Optional[str] = None
    note: Optional[str] = None


@router.patch("/dispatch/{dispatch_id}")
async def dispatch_patch(dispatch_id: str, body: DispatchPatch, c: Ctx = Depends(member_ctx)):
    d = await db.oos_dispatch.find_one({"id": dispatch_id, "deleted": {"$ne": True}}, {"_id": 0})
    if not d:
        raise HTTPException(status_code=404, detail="Dispatch request not found")
    upd: dict = {}
    hist = {"at": _now(), "by": c.name}
    if body.status:
        if not core.dispatch_next_ok(d["status"], body.status):
            raise HTTPException(status_code=400, detail=f"Can't go from {d['status']} to {body.status}.")
        area = core.DISPATCH_AREA[body.status]
        _need(c.can(area) or c.can("management"), f"Moving it to {body.status} needs update access to {core.SECTIONS[area]}.")
        upd["status"] = body.status
        hist["status"] = body.status
    if body.assignee_id is not None:
        _need(c.can("fulfilment") or c.can("management"), "Assigning needs Fulfilment or Management update access.")
        await _assignee_ok(body.assignee_id or None, "fulfilment", c)
        upd["assignee_id"] = body.assignee_id or None
    if body.note:
        _need(_can_dispatch_view(c) and any(c.can(a) for a in ("sales", "fulfilment", "management")), "Needs update access.")
        hist["note"] = body.note.strip()[:500]
    if len(hist) == 2 and not upd:
        raise HTTPException(status_code=400, detail="Nothing to change.")
    upd["updated_at"] = _now()
    res = await db.oos_dispatch.update_one({"id": dispatch_id, "status": d["status"]}, {"$set": upd, "$push": {"history": hist}})
    if not res.modified_count:
        raise HTTPException(status_code=409, detail="This request just changed — refresh.")
    await _audit(c, "OOS_DISPATCH_UPDATED", {"id": dispatch_id, **{k: v for k, v in upd.items() if k != "updated_at"}})
    return await db.oos_dispatch.find_one({"id": dispatch_id}, {"_id": 0})


@router.delete("/dispatch/{dispatch_id}")
async def dispatch_delete(dispatch_id: str, c: Ctx = Depends(member_ctx)):
    _need(c.sa, "Only a super admin can delete.")
    res = await db.oos_dispatch.update_one({"id": dispatch_id, "deleted": {"$ne": True}}, {"$set": {"deleted": True, "deleted_at": _now()}})
    if not res.modified_count:
        raise HTTPException(status_code=404, detail="Dispatch request not found")
    await _audit(c, "OOS_DISPATCH_DELETED", {"id": dispatch_id})
    return {"ok": True}


# ----------------------------------------------------------------- reprints ---
async def _open_reprints() -> list:
    """Open notices. A "gone for reprint" notice closes itself once the
    warehouse confirms a printer's bill for that book after the notice was
    raised — checked here, on read, so there is no job to keep in step."""
    rows = await db.oos_reprints.find({"closed_at": None, "deleted": {"$ne": True}}, {"_id": 0}).sort("created_at", -1).to_list(200)
    out = []
    for r in rows:
        if r["kind"] == "reprint":
            doc = await db.warehouse_docs.find_one({"direction": "in", "status": "confirmed", "practice": {"$ne": True},
                                                    "confirmed_at": {"$gt": r["created_at"]}, "confirmed_lines.book_id": r["book_id"]},
                                                   {"_id": 0, "id": 1, "confirmed_at": 1})
            if doc:
                await db.oos_reprints.update_one({"id": r["id"], "closed_at": None},
                                                 {"$set": {"closed_at": _now(), "closed_reason": "Printed stock received at the warehouse."}})
                continue
        out.append(r)
    return out


class ReprintBody(BaseModel):
    book_id: str
    kind: str = "reprint"
    qty: Optional[int] = None
    expected_on: Optional[str] = None
    note: Optional[str] = ""


def _reprint_html(r: dict) -> str:
    e = html.escape
    what = (f"has gone for reprint — {r['qty']} copies, expected at the warehouse on {e(r['expected_on'])}."
            if r["kind"] == "reprint" else "will NOT be reprinted for now.")
    note = f"<p>{e(r['note'])}</p>" if r.get("note") else ""
    return (f"<p><b>{e(r['book_title'])}</b> {what}</p>{note}<p style='color:#6B7280'>Raised by {e(r['created_by'])} in OakBridge OOS. "
            f"<a href='{SITE}/oos'>Open OOS</a></p>")


async def _notify_reprint(r: dict, mode: str, testers: list) -> None:
    """Email everyone in OOS with Sales, Fulfilment, Production or Management
    access (in trial: testers only). Never raises."""
    try:
        import hrm
        from emailer import send_email
        people = await hrm._people()
        acc = await _access_map()
        to = []
        for p in people.values():
            a = acc.get(p["id"])
            if not p.get("work_email") or not core.member(mode, False, p, a, testers):
                continue
            if core.can(a, "reprints", "view"):
                to.append(p["work_email"])
        if to:
            subj = f"{'Gone for reprint' if r['kind'] == 'reprint' else 'Not reprinting'}: {r['book_title']}"
            await send_email(sorted(set(to)), subj, _reprint_html(r))
    except Exception:  # noqa: BLE001 — the notice is on screen either way
        log.exception("oos: reprint email failed")


@router.get("/reprints")
async def reprints_list(c: Ctx = Depends(member_ctx)):
    return {"open": await _open_reprints(),
            "closed": await db.oos_reprints.find({"closed_at": {"$ne": None}, "deleted": {"$ne": True}}, {"_id": 0}).sort("closed_at", -1).to_list(30)}


@router.post("/reprints")
async def reprints_create(body: ReprintBody, bg: BackgroundTasks, c: Ctx = Depends(member_ctx)):
    _need(c.can("reprints") or c.can("management"), "Reprint notices need update access to Reprints.")
    if body.kind not in ("reprint", "not_reprinting"):
        raise HTTPException(status_code=400, detail="Pick 'Gone for reprint' or 'Not reprinting'.")
    book = await db.books.find_one({"id": body.book_id}, {"_id": 0, "id": 1, "title": 1})
    if not book:
        raise HTTPException(status_code=400, detail="That book isn't in the catalogue.")
    if body.kind == "reprint":
        if not body.qty or not 1 <= int(body.qty) <= 100000:
            raise HTTPException(status_code=400, detail="How many copies are being printed?")
        try:
            date.fromisoformat(body.expected_on or "")
        except ValueError:
            raise HTTPException(status_code=400, detail="When is the stock expected at the warehouse?")
    if await db.oos_reprints.find_one({"book_id": book["id"], "closed_at": None, "deleted": {"$ne": True}}, {"_id": 1}):
        raise HTTPException(status_code=409, detail="There's already an open notice for this book — close it first.")
    r = {"id": uuid.uuid4().hex, "book_id": book["id"], "book_title": book["title"], "kind": body.kind,
         "qty": int(body.qty) if body.kind == "reprint" else None, "expected_on": body.expected_on if body.kind == "reprint" else None,
         "note": (body.note or "").strip()[:500], "created_at": _now(), "created_by": c.name, "closed_at": None,
         "trial": c.trial, "deleted": False}
    await db.oos_reprints.insert_one(dict(r))
    bg.add_task(_notify_reprint, r, c.settings["mode"], c.settings["testers"])
    await _audit(c, "OOS_REPRINT_NOTICE", {"id": r["id"], "book": book["id"], "kind": body.kind})
    return r


@router.post("/reprints/{reprint_id}/close")
async def reprints_close(reprint_id: str, c: Ctx = Depends(member_ctx)):
    _need(c.can("reprints") or c.can("management"), "Needs update access to Reprints.")
    res = await db.oos_reprints.update_one({"id": reprint_id, "closed_at": None, "deleted": {"$ne": True}},
                                           {"$set": {"closed_at": _now(), "closed_reason": f"Closed by {c.name}."}})
    if not res.modified_count:
        raise HTTPException(status_code=404, detail="Open notice not found")
    return {"ok": True}


@router.delete("/reprints/{reprint_id}")
async def reprints_delete(reprint_id: str, c: Ctx = Depends(member_ctx)):
    _need(c.sa, "Only a super admin can delete.")
    res = await db.oos_reprints.update_one({"id": reprint_id, "deleted": {"$ne": True}}, {"$set": {"deleted": True, "deleted_at": _now()}})
    if not res.modified_count:
        raise HTTPException(status_code=404, detail="Notice not found")
    await _audit(c, "OOS_REPRINT_DELETED", {"id": reprint_id})
    return {"ok": True}


# ------------------------------------------------------------ super admin ---
class SettingsBody(BaseModel):
    mode: Optional[str] = None
    testers: Optional[List[str]] = None
    stages: Optional[dict] = None
    digest: Optional[bool] = None
    escalate: Optional[bool] = None
    escalate_after: Optional[int] = None
    notify: Optional[bool] = None
    working_days: Optional[bool] = None
    escalate_repeat: Optional[int] = None


@router.get("/settings")
async def settings_get(c: Ctx = Depends(member_ctx)):
    _need(c.sa, "Super admins only.")
    s = c.settings
    return {**s, "stage_settings": core.stage_settings(s["stages"]),
            "trial_records": {k: await getattr(db, k).count_documents({"trial": True, "deleted": {"$ne": True}})
                              for k in ("oos_titles", "oos_dispatch", "oos_reprints", "oos_todos")}}


@router.put("/settings")
async def settings_put(body: SettingsBody, c: Ctx = Depends(member_ctx)):
    _need(c.sa, "Super admins only.")
    upd: dict = {"key": SETTINGS_KEY}
    if body.mode is not None:
        if body.mode not in core.MODES:
            raise HTTPException(status_code=400, detail="Mode is hidden, trial or live.")
        upd["mode"] = body.mode
        if body.mode == "live" and c.settings["mode"] != "live":
            upd["went_live_at"] = _now()
    if body.digest is not None:
        upd["digest"] = bool(body.digest)
    if body.escalate is not None:
        upd["escalate"] = bool(body.escalate)
    if body.notify is not None:
        upd["notify"] = bool(body.notify)
    if body.working_days is not None:
        upd["working_days"] = bool(body.working_days)
    if body.escalate_repeat is not None:
        if not 0 <= int(body.escalate_repeat) <= 30:
            raise HTTPException(status_code=400, detail="Remind every 0 to 30 days (0 = escalate once only).")
        upd["escalate_repeat"] = int(body.escalate_repeat)
    if body.escalate_after is not None:
        if not 1 <= int(body.escalate_after) <= 30:
            raise HTTPException(status_code=400, detail="Escalate after 1 to 30 days.")
        upd["escalate_after"] = int(body.escalate_after)
    if body.testers is not None:
        upd["testers"] = [i for i in dict.fromkeys(body.testers) if _active_emp(c, i)][:100]
    if body.stages is not None:
        clean = {}
        for k, v in body.stages.items():
            if k not in core.STAGE or not isinstance(v, dict):
                continue
            o = {}
            if isinstance(v.get("days"), int) and 0 < v["days"] <= 365:
                o["days"] = v["days"]
            if v.get("owner"):
                await _assignee_ok(v["owner"], k, c)
                o["owner"] = v["owner"]
            clean[k] = o
        upd["stages"] = clean
    await db.integrations.update_one({"key": SETTINGS_KEY}, {"$set": upd}, upsert=True)
    await _audit(c, "OOS_SETTINGS_SAVED", {k: v for k, v in upd.items() if k in ("mode", "testers", "digest", "escalate", "escalate_after", "notify", "working_days", "escalate_repeat")})
    return await settings_get(await _ctx(c.user))


class GoLiveBody(BaseModel):
    clear_trial: bool = False


@router.post("/go-live")
async def go_live(body: GoLiveBody, c: Ctx = Depends(member_ctx)):
    """Open OOS to everyone given access. With clear_trial, everything made
    during the trial is hidden (soft-deleted, so it can be recovered)."""
    _need(c.sa, "Super admins only.")
    cleared = {}
    if body.clear_trial:
        for k in ("oos_titles", "oos_dispatch", "oos_reprints", "oos_todos"):
            res = await getattr(db, k).update_many({"trial": True, "deleted": {"$ne": True}},
                                                   {"$set": {"deleted": True, "deleted_at": _now(), "deleted_reason": "trial cleared at go-live"}})
            cleared[k] = res.modified_count
    await db.integrations.update_one({"key": SETTINGS_KEY}, {"$set": {"key": SETTINGS_KEY, "mode": "live", "went_live_at": _now()}}, upsert=True)
    await _audit(c, "OOS_WENT_LIVE", {"cleared": cleared})
    return {"ok": True, "cleared": cleared}


@router.get("/access")
async def access_list(c: Ctx = Depends(member_ctx)):
    _need(c.sa, "Super admins only.")
    return list((await _access_map()).values())


class AccessBody(BaseModel):
    sections: dict
    notify: Optional[str] = "digest"


@router.put("/access/{employee_id}")
async def access_put(employee_id: str, body: AccessBody, c: Ctx = Depends(member_ctx)):
    """Per person, per section: Hidden / View / Update (Dec 2026). Saving
    replaces any older per-area record."""
    _need(c.sa, "Super admins only.")
    _need(bool(_active_emp(c, employee_id)), "That person isn't an active employee.")
    sections = core.clean_sections(body.sections)
    before = core.sections_of(await db.oos_access.find_one({"employee_id": employee_id}, {"_id": 0}))
    await db.oos_access.update_one({"employee_id": employee_id},
                                   {"$set": {"employee_id": employee_id, "sections": sections, "updated_at": _now(), "updated_by": c.name},
                                    "$unset": {"areas": ""}}, upsert=True)
    await _audit(c, "OOS_ACCESS_SET", {"employee": employee_id, "sections": sections})
    after = core.sections_of({"sections": sections})
    changed = [core.SECTIONS[k] for k in core.SECTIONS if before.get(k) != after.get(k)]
    if changed:
        c2 = await _ctx(c.user)   # settings + people as they are now
        await _notify(c2, employee_id, "OOS: your access changed",
                      f"{c.name} changed what you can see and do in OOS: {', '.join(changed[:8])}{' …' if len(changed) > 8 else ''}.",
                      "/oos", body.notify or "digest")
    return {"ok": True, "sections": sections}


# ------------------------------------------------ reports and 10 am email (R3) ---
@router.get("/reports")
async def reports(c: Ctx = Depends(member_ctx)):
    _need(c.sa or c.can("reports", "view"), "Reports need Reports access.")
    await sync_all()
    titles = await db.oos_titles.find({"deleted": {"$ne": True}}, {"_id": 0, "status": 1, "current": 1, "stages": 1, "completed_on": 1}).to_list(5000)
    todos = await db.oos_todos.find({"deleted": {"$ne": True}}, {"_id": 0, "assignee_id": 1, "status": 1, "due": 1, "done_at": 1,
                                                                 "late_days": 1}).to_list(5000)
    r = core.report(titles, _today(), core.stage_settings(c.settings["stages"]), c.people, todos)
    if not c.sa:   # stages Hidden for this person aren't reported to them
        r["stages"] = [s if _sees(c, s["key"]) else {"key": s["key"], "label": s["label"], "restricted": True} for s in r["stages"]]
    return r


def _task_html(rows: list, late: bool = False) -> str:
    e = html.escape
    items = []
    for r in rows:
        link = (f"{SITE}/oos?v=dispatch" if r["kind"] == "dispatch" else f"{SITE}/oos?v=tasks&task={r['id']}" if r["kind"] == "todo"
                else f"{SITE}/oos?v=pipeline&t={r['id']}")
        when = (f"{r['days_late']} days late" if late else
                f"{r.get('late_days') or ''} days late".strip() if r["urgency"] == "overdue" else
                "due tomorrow" if r.get("tomorrow") else "due today")
        who = f" · {e(r.get('assignee') or 'Unassigned')}" if late else ""
        items.append(f"<li style='margin:0 0 8px'><a href='{link}' style='color:#002B5C'><b>{e(r['stage_label'])}</b> · {e(r['title'])}</a>"
                     f" <span style='color:{'#A61B1B' if r['urgency'] == 'overdue' else '#8A5A00'}'>({when}{who})</span></li>")
    return "<ul style='padding-left:18px'>" + "".join(items) + "</ul>"


async def _daily_plan() -> dict:
    """Who gets what in today's emails — used by the job and by the super
    admin's preview, so the preview is exactly what will go out."""
    import hrm
    st = await _settings()
    people = await hrm._people()
    acc = await _access_map()

    sa_ids = await _sa_user_ids()
    holders = await _task_holders()

    def may_email(p: dict) -> bool:
        return _can_receive(st, p, acc.get(p["id"]), sa_ids, p["id"] in holders)

    class _All:   # task rows for everyone, without a person's scope
        pass
    a = _All()
    a.people, a.me, a.sa, a.access, a.settings = people, None, True, None, st
    a.can = lambda area, need="update": True
    rows = (await _task_rows(a, "all"))["tasks"]
    today = _today()
    cal = await _calendar(st)
    # Early warning: work due on the next working day is in today's mail too.
    digest = core.digests(rows, people, may_email, soon=core.next_working(today, cal)) if st["digest"] else {}
    managers = [pid for pid, p in people.items() if may_email(p) and core.can(acc.get(pid), "management", "update")]
    esc = core.escalations(rows, people, today, st["escalate_after"], may_email, managers, cal) if st["escalate"] else {}
    # Escalate once, then remind every N days — not every morning.
    prev = {e["key"]: e async for e in db.oos_escalations.find({}, {"_id": 0})}
    esc = {to: [r for r in items if core.escalate_now(prev.get(f"{to}|{core.escalation_key(r)}"), today, st["escalate_repeat"])]
           for to, items in esc.items()}
    esc = {to: items for to, items in esc.items() if items}
    # Updates queued for the 10 am email (assignments, access changes, … where
    # "In the 10 am mail" was chosen). Sent with the task list, once.
    notices: dict = {}
    async for n in db.oos_notices.find({"when": "digest", "sent_at": None}, {"_id": 0}).sort("at", 1):
        if n["to"] in people and may_email(people[n["to"]]):
            notices.setdefault(n["to"], []).append(n)
    return {"settings": st, "people": people, "digest": digest, "escalations": esc, "notices": notices}


@router.get("/daily-preview")
async def daily_preview(c: Ctx = Depends(member_ctx)):
    """Super admin: who would get the 10 am email today, and about what — nothing is sent."""
    _need(c.sa, "Super admins only.")
    plan = await _daily_plan()
    pp = plan["people"]
    return {"mode": plan["settings"]["mode"], "digest_on": plan["settings"]["digest"], "escalate_on": plan["settings"]["escalate"],
            "escalate_after": plan["settings"]["escalate_after"], "last_daily": plan["settings"].get("last_daily"),
            "digest": [{"name": pp[k].get("name", ""), "email": pp[k].get("work_email", ""),
                        "tasks": [r["stage_label"] + " · " + r["title"] for r in plan["digest"].get(k, [])],
                        "updates": [n["text"] for n in plan["notices"].get(k, [])]}
                       for k in list(dict.fromkeys(list(plan["digest"]) + list(plan["notices"])))],
            "escalations": [{"name": pp[k].get("name", ""), "email": pp[k].get("work_email", ""),
                             "tasks": [f"{r['stage_label']} · {r['title']} ({r.get('assignee') or 'Unassigned'}, {r['days_late']} days late)" for r in v]}
                            for k, v in plan["escalations"].items()]}


async def _send_daily(plan: dict, only_to: Optional[str] = None) -> dict:
    from emailer import send_email
    pp = plan["people"]
    sent = {"digest": 0, "escalations": 0}
    for pid in dict.fromkeys(list(plan["digest"]) + list(plan["notices"])):
        rows, notes = plan["digest"].get(pid, []), plan["notices"].get(pid, [])
        to = only_to or pp[pid]["work_email"]
        n_late = sum(1 for r in rows if r["urgency"] == "overdue")
        subj = (f"OOS: {n_late} overdue, {len(rows) - n_late} due today" if n_late else f"OOS: {len(rows)} due today" if rows
                else f"OOS: {len(notes)} update(s)")
        e = html.escape
        upd_html = ("<p><b>Updates since yesterday</b></p><ul style='padding-left:18px'>"
                    + "".join(f"<li style='margin:0 0 6px'><a href='{SITE}{n['link']}' style='color:#002B5C'>{e(n['text'])}</a></li>" for n in notes)
                    + "</ul>") if notes else ""
        body = (f"<p>Good morning {e(pp[pid].get('name', '').split(' ')[0])},</p>"
                + (f"<p>Your OOS tasks for today:</p>{_task_html(rows)}" if rows else "")
                + upd_html + f"<p><a href='{SITE}/oos'>Open My tasks</a></p>")
        if await send_email(to, subj + (f" (preview for {pp[pid].get('name', '')})" if only_to else ""), body):
            sent["digest"] += 1
            if not only_to and notes:
                await db.oos_notices.update_many({"id": {"$in": [n["id"] for n in notes]}}, {"$set": {"sent_at": _now()}})
    for pid, rows in plan["escalations"].items():
        to = only_to or pp[pid]["work_email"]
        body = (f"<p>These OOS tasks are {plan['settings']['escalate_after']}+ working days late:</p>{_task_html(rows, late=True)}"
                f"<p>Reassign, approve more time, or move the due date (with a reason) in <a href='{SITE}/oos'>OOS</a>.</p>")
        if await send_email(to, f"OOS: {len(rows)} task(s) running late in your team" + (f" (preview for {pp[pid].get('name', '')})" if only_to else ""), body):
            sent["escalations"] += 1
            if not only_to:
                for r in rows:
                    k = f"{pid}|{core.escalation_key(r)}"
                    await db.oos_escalations.update_one({"key": k}, {"$set": {"key": k, "last_on": _today().isoformat()}, "$inc": {"count": 1}},
                                                        upsert=True)
    return sent


@router.post("/daily-test")
async def daily_test(c: Ctx = Depends(member_ctx)):
    """Super admin: send today's emails to MYSELF only, to see them."""
    _need(c.sa, "Super admins only.")
    if not c.user.get("email"):
        raise HTTPException(status_code=400, detail="Your account has no email address.")
    plan = await _daily_plan()
    if not plan["digest"] and not plan["escalations"] and not plan["notices"]:
        return {"ok": True, "sent": {"digest": 0, "escalations": 0}, "note": "Nobody has anything overdue or due today."}
    return {"ok": True, "sent": await _send_daily(plan, only_to=c.user["email"])}


async def daily() -> dict:
    """The 10 am job (marketing.periodic dispatches it after 10:00 IST). Once a
    day, guaranteed by claiming the date in the settings first; then the
    automatic steps run, then the emails go. Hidden mode sends nothing (only
    super admins can open OOS then); trial mode emails testers only."""
    await sync_all(force=True)
    # Hidden: send nothing — and DON'T use up today's run, so switching to
    # Trial or Live later the same day still gets today's mail (Dec 2026 fix:
    # the morning run while Hidden used to claim the day).
    if (await _settings())["mode"] == "hidden":
        return {"skipped": "hidden"}
    today = _today().isoformat()
    claim = await db.integrations.update_one({"key": SETTINGS_KEY, "last_daily": {"$ne": today}}, {"$set": {"last_daily": today}})
    if not claim.modified_count:
        return {"skipped": "already ran today"}
    plan = await _daily_plan()
    sent = await _send_daily(plan)
    await audit_log(db, "OOS_DAILY_EMAILS", email="system", role="system", meta=sent)
    return sent


try:
    import jobs as _jobs

    @_jobs.handler("oos_daily")
    async def _job(p: dict) -> None:
        await daily()
except Exception:  # noqa: BLE001
    pass


# ------------------------------------------------------- tasks made by people ---
class TodoBody(BaseModel):
    what: str
    category: str = "other"
    details: Optional[str] = ""
    assignee_id: str
    due: Optional[str] = None
    priority: str = "normal"          # normal | urgent
    title_id: Optional[str] = None    # optional link to a book in OOS
    notify: Optional[str] = None      # now | digest | none — urgent defaults to now


class TodoPatch(BaseModel):
    reason: Optional[str] = None       # required when the due date moves
    what: Optional[str] = None
    category: Optional[str] = None
    details: Optional[str] = None
    assignee_id: Optional[str] = None
    due: Optional[str] = None
    clear_due: bool = False
    priority: Optional[str] = None
    notify: Optional[str] = None


def _todo_view(d: dict, c: Ctx) -> dict:
    return {**d, "assignee": (c.people.get(d.get("assignee_id") or "") or {}).get("name", ""),
            "can_edit": _todo_can_edit(d, c), "can_close": _todo_can_close(d, c)}


def _todo_can_edit(d: dict, c: Ctx) -> bool:
    me = (c.me or {}).get("id")
    return c.sa or (me and d.get("created_by_id") == me) or c.can("create_tasks")


def _todo_can_close(d: dict, c: Ctx) -> bool:
    me = (c.me or {}).get("id")
    return _todo_can_edit(d, c) or bool(me and d.get("assignee_id") == me)


def _todo_can_see(d: dict, c: Ctx) -> bool:
    me = (c.me or {}).get("id")
    return _todo_can_close(d, c) or _sees(c, "management")


async def _todo(todo_id: str) -> dict:
    d = await db.oos_todos.find_one({"id": todo_id, "deleted": {"$ne": True}}, {"_id": 0})
    if not d:
        raise HTTPException(status_code=404, detail="Task not found")
    return d


async def _todo_assignee_ok(emp_id: str, c: Ctx) -> None:
    """Any active employee can be given a task (Dec 2026) — no OOS access or
    tester tick needed: the task itself lets them open OOS to see it."""
    _need(bool(_active_emp(c, emp_id)), "That person isn't an active employee.")


def _clean_due(v: Optional[str]) -> Optional[str]:
    if not v:
        return None
    try:
        date.fromisoformat(v)
    except ValueError:
        raise HTTPException(status_code=400, detail="Due date: use a date.")
    return v


@router.post("/todos")
async def todo_create(body: TodoBody, c: Ctx = Depends(member_ctx)):
    """A task anyone with "Create and assign tasks" (or a super admin) gives
    to an employee. Urgent tasks email straight away unless told otherwise."""
    _need(c.can("create_tasks"), "Creating tasks needs the “Create and assign tasks” access.")
    what = " ".join((body.what or "").split())[:200]
    if len(what) < 3:
        raise HTTPException(status_code=400, detail="Say what needs doing.")
    if body.priority not in ("normal", "urgent"):
        raise HTTPException(status_code=400, detail="Priority is normal or urgent.")
    if body.category not in core.TASK_CATEGORIES:
        raise HTTPException(status_code=400, detail="Pick what the task is about.")
    await _todo_assignee_ok(body.assignee_id, c)
    link_title = None
    if body.title_id:
        link_title = await db.oos_titles.find_one({"id": body.title_id, "deleted": {"$ne": True}}, {"_id": 0, "id": 1, "title": 1})
        if not link_title:
            raise HTTPException(status_code=400, detail="That book isn't in OOS.")
    if not body.due:
        # Every task has a deadline (Dec 2026): without one it can never be late or escalate.
        raise HTTPException(status_code=400, detail="Give the task a due date.")
    d = {"id": uuid.uuid4().hex, "what": what, "category": body.category, "details": (body.details or "").strip()[:2000], "assignee_id": body.assignee_id,
         "due": _clean_due(body.due), "priority": body.priority, "title_id": link_title["id"] if link_title else None,
         "title_name": link_title["title"] if link_title else None, "status": "open", "notes": [],
         "created_at": _now(), "created_by": c.name, "created_by_id": (c.me or {}).get("id"), "trial": c.trial, "deleted": False}
    await db.oos_todos.insert_one(dict(d))
    await _audit(c, "OOS_TASK_CREATED", {"id": d["id"], "assignee": body.assignee_id, "priority": body.priority})
    when = body.notify or ("now" if body.priority == "urgent" else "digest")
    await _notify(c, body.assignee_id, f"OOS: {'URGENT task' if body.priority == 'urgent' else 'New task'} — {what}",
                  f"{c.name} gave you a task: {what}" + (f" (due {d['due']})" if d["due"] else "") + (f" — for {d['title_name']}" if d["title_name"] else "") + ".",
                  f"/oos?v=tasks&task={d['id']}", when)
    return _todo_view(d, c)


@router.get("/todos/{todo_id}")
async def todo_get(todo_id: str, c: Ctx = Depends(member_ctx)):
    d = await _todo(todo_id)
    _need(_todo_can_see(d, c), "This task isn't yours to see.")
    return _todo_view(d, c)


@router.patch("/todos/{todo_id}")
async def todo_patch(todo_id: str, body: TodoPatch, c: Ctx = Depends(member_ctx)):
    d = await _todo(todo_id)
    _need(_todo_can_edit(d, c), "Only the person who made the task (or a super admin) can change it.")
    _need(d["status"] == "open", "Reopen the task first.")
    upd: dict = {}
    if body.what is not None:
        w = " ".join(body.what.split())[:200]
        if len(w) < 3:
            raise HTTPException(status_code=400, detail="Say what needs doing.")
        upd["what"] = w
    if body.details is not None:
        upd["details"] = body.details.strip()[:2000]
    if body.category is not None:
        if body.category not in core.TASK_CATEGORIES:
            raise HTTPException(status_code=400, detail="Pick what the task is about.")
        upd["category"] = body.category
    if body.priority is not None:
        if body.priority not in ("normal", "urgent"):
            raise HTTPException(status_code=400, detail="Priority is normal or urgent.")
        upd["priority"] = body.priority
    push = {"notes": None}
    if body.clear_due:
        raise HTTPException(status_code=400, detail="Every task needs a due date — move it instead.")
    if body.due is not None and body.due != d.get("due"):
        upd["due"] = _clean_due(body.due)
        try:
            reason = core.clean_reason(body.reason)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        push["due_history"] = {"from": d.get("due"), "to": upd["due"], "reason": reason, "by": c.name, "at": _now()}
    reassigned = body.assignee_id and body.assignee_id != d.get("assignee_id")
    if reassigned:
        await _todo_assignee_ok(body.assignee_id, c)
        upd["assignee_id"] = body.assignee_id
    if not upd:
        raise HTTPException(status_code=400, detail="Nothing to change.")
    upd["updated_at"] = _now()
    push["notes"] = {"at": _now(), "by": c.name, "text": "Changed: " + ", ".join(k for k in upd if k != "updated_at")
                     + (f" — due {d.get('due')} → {upd['due']}: {push['due_history']['reason']}" if "due_history" in push else "")}
    await db.oos_todos.update_one({"id": todo_id}, {"$set": upd, "$push": push})
    n = {**d, **upd}
    if reassigned or "due" in upd or "priority" in upd:
        when = body.notify or ("now" if n.get("priority") == "urgent" else "digest")
        await _notify(c, n["assignee_id"], f"OOS: task {'assigned to you' if reassigned else 'changed'} — {n['what']}",
                      (f"{c.name} assigned you a task: {n['what']}" if reassigned else f"{c.name} changed your task “{n['what']}”")
                      + (f", due {n['due']}." if n.get("due") else "."), f"/oos?v=tasks&task={todo_id}", when)
    await _audit(c, "OOS_TASK_EDITED", {"id": todo_id, "fields": sorted(k for k in upd if k != "updated_at")})
    return _todo_view(await _todo(todo_id), c)


class TodoNote(BaseModel):
    text: str


@router.post("/todos/{todo_id}/note")
async def todo_note(todo_id: str, body: TodoNote, c: Ctx = Depends(member_ctx)):
    d = await _todo(todo_id)
    _need(_todo_can_close(d, c), "Only the people on this task can add notes.")
    text = (body.text or "").strip()[:1000]
    if not text:
        raise HTTPException(status_code=400, detail="Write the note first.")
    await db.oos_todos.update_one({"id": todo_id}, {"$push": {"notes": {"at": _now(), "by": c.name, "text": text}}})
    return _todo_view(await _todo(todo_id), c)


@router.post("/todos/{todo_id}/done")
async def todo_done(todo_id: str, c: Ctx = Depends(member_ctx)):
    d = await _todo(todo_id)
    _need(_todo_can_close(d, c), "Only the person it's assigned to, or who made it, can mark it done.")
    late = core.late_days(d.get("due"), _today(), await _calendar(c.settings))
    res = await db.oos_todos.update_one({"id": todo_id, "status": "open"}, {"$set": {"status": "done", "done_at": _now(), "done_by": c.name, "late_days": late},
                                                                          "$push": {"notes": {"at": _now(), "by": c.name, "text": "Marked done."}}})
    if not res.modified_count:
        raise HTTPException(status_code=409, detail="Already done.")
    # The person who made it hears in the 10 am mail.
    who = next((pid for pid, p in c.people.items() if pid == d.get("created_by_id")), None)
    await _notify(c, who, f"OOS: done — {d['what']}", f"{c.name} finished the task “{d['what']}”.", f"/oos?v=tasks&task={todo_id}", "digest")
    await _audit(c, "OOS_TASK_DONE", {"id": todo_id})
    return _todo_view(await _todo(todo_id), c)


@router.post("/todos/{todo_id}/reopen")
async def todo_reopen(todo_id: str, c: Ctx = Depends(member_ctx)):
    d = await _todo(todo_id)
    _need(_todo_can_edit(d, c), "Only the person who made the task (or a super admin) can reopen it.")
    await db.oos_todos.update_one({"id": todo_id}, {"$set": {"status": "open"}, "$push": {"notes": {"at": _now(), "by": c.name, "text": "Reopened."}}})
    return _todo_view(await _todo(todo_id), c)


@router.delete("/todos/{todo_id}")
async def todo_delete(todo_id: str, c: Ctx = Depends(member_ctx)):
    _need(c.sa, "Only a super admin can delete.")
    await _todo(todo_id)
    await db.oos_todos.update_one({"id": todo_id}, {"$set": {"deleted": True, "deleted_at": _now()}})
    await _audit(c, "OOS_TASK_DELETED", {"id": todo_id})
    return {"ok": True}


# ------------------------------------------------- asking for more time (Dec 2026) ---
class ExtensionBody(BaseModel):
    kind: str          # stage | todo
    ref_id: str        # the title's id (stage) or the task's id
    new_due: str
    reason: str


class DecideBody(BaseModel):
    approve: bool
    note: Optional[str] = ""


async def _approvers(c: Ctx, requester: str, extra: list) -> list:
    """Who decides: the requester's manager in the HRM, the person who made the
    task (for a task), and everyone with Management update access. Super
    admins can always decide as well. Never the requester themselves."""
    acc = await _access_map()
    out = []
    boss = (c.people.get(requester) or {}).get("manager_id")
    for pid in [boss, *extra, *[p for p in acc if core.can(acc.get(p), "management", "update")]]:
        if pid and pid != requester and _active_emp(c, pid) and pid not in out:
            out.append(pid)
    return out


@router.post("/extensions")
async def extension_request(body: ExtensionBody, c: Ctx = Depends(member_ctx)):
    """The person doing the work asks for a later due date, with a reason.
    One open request per item; the approvers are emailed straight away."""
    me = (c.me or {}).get("id")
    _need(bool(me), "Only employees can ask for more time.")
    try:
        new_due = date.fromisoformat(body.new_due).isoformat()
        reason = core.clean_reason(body.reason)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e) if "why" in str(e) else "New due date: use a date.")
    if body.kind == "stage":
        t = await _title(body.ref_id)
        key = t.get("current")
        rec = (t.get("stages") or {}).get(key or "") or {}
        _need(t["status"] == "active" and rec.get("assignee_id") == me, "Only the person this stage is assigned to can ask for more time.")
        cur, label, link, extra, stage = rec.get("due"), f"{core.STAGE[key]['label']} · {t['title']}", f"/oos?v=pipeline&t={t['id']}", [], key
    elif body.kind == "todo":
        d = await _todo(body.ref_id)
        _need(d["status"] == "open" and d.get("assignee_id") == me, "Only the person this task is for can ask for more time.")
        cur, label, link, extra, stage = d.get("due"), f"Task · {d['what']}", f"/oos?v=tasks&task={d['id']}", [d.get("created_by_id")], None
    else:
        raise HTTPException(status_code=400, detail="kind is stage or todo")
    if new_due < _today().isoformat() or (cur and new_due <= cur):
        raise HTTPException(status_code=400, detail="Pick a date later than the current due date.")
    if await db.oos_extensions.find_one({"kind": body.kind, "ref_id": body.ref_id, "stage": stage, "status": "pending"}, {"_id": 1}):
        raise HTTPException(status_code=409, detail="There's already a request waiting for a decision.")
    approvers = await _approvers(c, me, [x for x in extra if x])
    doc = {"id": uuid.uuid4().hex, "kind": body.kind, "ref_id": body.ref_id, "stage": stage, "label": label, "link": link,
           "current_due": cur, "new_due": new_due, "reason": reason, "requested_by": me, "requested_by_name": c.name,
           "approvers": approvers, "status": "pending", "at": _now(), "trial": c.trial}
    await db.oos_extensions.insert_one(dict(doc))
    if body.kind == "stage":
        await _event(body.ref_id, c, f"{core.STAGE[stage]['label']}: {c.name} asked to move the due date {cur} → {new_due}: {reason}", stage=stage)
    else:
        await db.oos_todos.update_one({"id": body.ref_id}, {"$push": {"notes": {"at": _now(), "by": c.name,
                                                                                 "text": f"Asked for more time: {cur} → {new_due} — {reason}"}}})
    for pid in approvers:
        await _notify(c, pid, f"OOS: more time requested — {label}",
                      f"{c.name} asks to move “{label}” from {cur} to {new_due}: {reason}. Approve or reject it in OOS → My tasks.",
                      "/oos?v=tasks", "now")
    if not approvers:   # nobody to ask in OOS — the super admins hear directly
        try:
            import hrm
            from emailer import send_email
            to = await hrm.superadmin_emails()
            if to and c.settings["mode"] != "hidden":
                await send_email(to, f"OOS: more time requested — {label}",
                                 f"<p>{html.escape(c.name)} asks to move “{html.escape(label)}” from {cur} to {new_due}: {html.escape(reason)}.</p>"
                                 f"<p><a href='{SITE}/oos?v=tasks'>Decide in OOS</a></p>")
        except Exception:  # noqa: BLE001
            log.exception("oos: extension email to super admins failed")
    await _audit(c, "OOS_EXTENSION_REQUESTED", {"id": doc["id"], "kind": body.kind, "ref": body.ref_id, "to": new_due})
    return doc


@router.get("/extensions")
async def extension_list(c: Ctx = Depends(member_ctx)):
    me = (c.me or {}).get("id")
    q = {"status": "pending"} if c.sa else {"status": "pending", "approvers": me or "-"}
    to_decide = [e for e in await db.oos_extensions.find(q, {"_id": 0}).sort("at", 1).to_list(200) if e.get("requested_by") != me]
    mine = await db.oos_extensions.find({"requested_by": me or "-"}, {"_id": 0}).sort("at", -1).to_list(20)
    return {"to_decide": to_decide, "mine": mine}


@router.post("/extensions/{ext_id}/decide")
async def extension_decide(ext_id: str, body: DecideBody, c: Ctx = Depends(member_ctx)):
    e = await db.oos_extensions.find_one({"id": ext_id}, {"_id": 0})
    if not e:
        raise HTTPException(status_code=404, detail="Request not found")
    me = (c.me or {}).get("id")
    _need(c.sa or (me and me in (e.get("approvers") or [])), "You're not one of the people who decide this.")
    _need(me != e["requested_by"] or c.sa, "You can't decide your own request.")
    if e["status"] != "pending":
        raise HTTPException(status_code=409, detail=f"Already {e['status']}.")
    note = (body.note or "").strip()[:300]
    if body.approve:
        reason = f"More time approved by {c.name}: {e['reason']}"
        hist = {"from": e["current_due"], "to": e["new_due"], "reason": reason, "by": c.name, "at": _now()}
        if e["kind"] == "stage":
            res = await db.oos_titles.update_one({"id": e["ref_id"], "current": e["stage"], "status": "active"},
                                                 {"$set": {f"stages.{e['stage']}.due": e["new_due"], "updated_at": _now()},
                                                  "$push": {f"stages.{e['stage']}.due_history": hist}})
            if not res.modified_count:
                raise HTTPException(status_code=409, detail="That stage has moved on — nothing to extend.")
            await _event(e["ref_id"], c, f"{core.STAGE[e['stage']]['label']}: due date moved {e['current_due']} → {e['new_due']} ({reason}).", stage=e["stage"])
        else:
            res = await db.oos_todos.update_one({"id": e["ref_id"], "status": "open"},
                                                {"$set": {"due": e["new_due"], "updated_at": _now()},
                                                 "$push": {"due_history": hist, "notes": {"at": _now(), "by": c.name,
                                                                                          "text": f"More time approved: due {e['new_due']}." + (f" {note}" if note else "")}}})
            if not res.modified_count:
                raise HTTPException(status_code=409, detail="That task is already finished.")
    elif e["kind"] == "todo":
        await db.oos_todos.update_one({"id": e["ref_id"]}, {"$push": {"notes": {"at": _now(), "by": c.name,
                                                                                 "text": "More time refused." + (f" {note}" if note else "")}}})
    else:
        await _event(e["ref_id"], c, f"{core.STAGE[e['stage']]['label']}: request for more time refused." + (f" {note}" if note else ""), stage=e["stage"])
    status = "approved" if body.approve else "rejected"
    await db.oos_extensions.update_one({"id": ext_id, "status": "pending"},
                                       {"$set": {"status": status, "decided_by": c.name, "decided_at": _now(), "note": note}})
    await _notify(c, e["requested_by"], f"OOS: more time {status} — {e['label']}",
                  (f"{c.name} approved your request: “{e['label']}” is now due {e['new_due']}." if body.approve
                   else f"{c.name} didn't approve more time for “{e['label']}” — it's still due {e['current_due']}.") + (f" Note: {note}" if note else ""),
                  e["link"], "now")
    await _audit(c, "OOS_EXTENSION_" + status.upper(), {"id": ext_id})
    return {"ok": True, "status": status}
