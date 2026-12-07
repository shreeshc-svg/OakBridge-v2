"""OakBridge Operations System (OOS) — the rules, with no database (Dec 2026).

Everything here is pure so it is tested directly (tests/test_oos_core.py);
oos.py does the reading, writing and access checks around it.

  * STAGES — the 13 steps a book goes through, each owned by one AREA, with a
    target number of days, a checklist and the details it must record before
    it can be marked done (the "gate").
  * TYPES — a new title runs all 13; a new edition skips proposal and
    commissioning, and its agreement may be marked "not needed" (same terms).
    A reprint is NOT a project: it is a notice (oos.py, reprints).
  * Access — per person, per area: none / view / update, set by a super
    admin. "management" is the overview area: view = see everyone's tasks,
    update = also stop / restart titles and approve dispatch requests.
  * Visibility — hidden (super admins only) → trial (super admins + chosen
    testers) → live (everyone given access). Records made during the trial
    carry trial=True so they can be cleared at go-live.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Optional

AREAS = {
    "editorial": "Editorial",
    "contracts": "Contracts",
    "design": "Design",
    "production": "Production",
    "catalogue": "Catalogue and ecommerce",
    "warehouse": "Warehouse",
    "sales": "Sales",
    "fulfilment": "Fulfilment",
    "management": "Management (overview)",
}
LEVELS = ("none", "view", "update")
MODES = ("hidden", "trial", "live")

# Field types: text, date, number, book (a catalogue book id), file (the
# agreement PDF), check. "req" = must be filled before the stage is done.
STAGES = [
    {"key": "proposal", "label": "Proposal", "area": "editorial", "days": 7,
     "checks": ["Proposal and sample chapters received", "Author details recorded"], "fields": []},
    {"key": "review", "label": "Review", "area": "editorial", "days": 14,
     "checks": ["Editorial / peer review done", "Market fit checked"],
     "fields": [{"key": "review_note", "label": "Review outcome", "type": "text", "req": True}]},
    {"key": "commissioning", "label": "Commissioning", "area": "editorial", "days": 7,
     "checks": ["Commissioning approved", "Print run and budget estimated"],
     "fields": [{"key": "commissioned_on", "label": "Commissioned on", "type": "date", "req": True}]},
    {"key": "agreement", "label": "Agreement signing", "area": "contracts", "days": 14, "checks": [],
     "fields": [{"key": "signed_on", "label": "Signed on", "type": "date", "req": True},
                {"key": "agreement_file", "label": "Signed agreement (PDF)", "type": "file", "req": True}]},
    {"key": "editorial", "label": "Editorial review", "area": "editorial", "days": 30,
     "checks": ["Copy-edit done", "Legal and citation check", "Author sign-off on proofs"], "fields": []},
    {"key": "design", "label": "Book and cover design", "area": "design", "days": 14,
     "checks": ["Interior typeset", "Cover approved"], "fields": []},
    {"key": "print_files", "label": "Files ready for printing", "area": "production", "days": 5,
     "checks": ["Print-ready interior PDF", "Print-ready cover PDF", "Final proof approved"], "fields": []},
    {"key": "press", "label": "Details sent to press", "area": "production", "days": 3, "checks": [],
     "fields": [{"key": "printer", "label": "Printer", "type": "text", "req": True},
                {"key": "print_run", "label": "Print run (copies)", "type": "number", "req": True},
                {"key": "binding", "label": "Binding", "type": "text", "req": True},
                {"key": "paper", "label": "Paper", "type": "text", "req": False},
                {"key": "trim", "label": "Size", "type": "text", "req": False},
                {"key": "sent_on", "label": "Sent to press on", "type": "date", "req": True}]},
    {"key": "nbi", "label": "NBI created", "area": "production", "days": 3, "checks": [],
     "fields": [{"key": "isbn", "label": "ISBN", "type": "text", "req": True},
                {"key": "mrp", "label": "MRP (₹)", "type": "number", "req": True},
                {"key": "pages", "label": "Pages", "type": "number", "req": True},
                {"key": "trim", "label": "Size", "type": "text", "req": False},
                {"key": "pub_date", "label": "Publication date", "type": "date", "req": True}]},
    {"key": "listing", "label": "Listed on website and Ecommerce Platforms | NBI shared with vendors", "area": "catalogue", "days": 3, "checks": [],
     "fields": [{"key": "book_id", "label": "Book on the website", "type": "book", "req": True}]},
    {"key": "stock_in", "label": "Printed stock at warehouse", "area": "warehouse", "days": 21, "checks": [],
     "fields": [{"key": "received_on", "label": "Received on", "type": "date", "req": True},
                {"key": "qty", "label": "Copies received", "type": "number", "req": True}]},
    {"key": "inventory", "label": "Inventory updated", "area": "warehouse", "days": 2,
     "checks": ["Stock added on the warehouse screen"], "fields": []},
    {"key": "available", "label": "Available to buy", "area": "catalogue", "days": 2, "checks": [],
     "fields": [{"key": "website", "label": "On the website", "type": "check", "req": False},
                {"key": "ereader", "label": "On the eReader", "type": "check", "req": False},
                {"key": "kindle", "label": "On Kindle", "type": "check", "req": False},
                {"key": "kindle_asin", "label": "Kindle ASIN", "type": "text", "req": False}]},
]
STAGE = {s["key"]: s for s in STAGES}
# Everything a super admin grants per person (Dec 2026). Stages first, in order.
SECTIONS = {**{s["key"]: s["label"] for s in STAGES},
            "agreements": "Agreements (signed PDFs)", "sales": "Dispatch: Sales (raise requests)",
            "fulfilment": "Dispatch: Fulfilment (pack, dispatch)", "management": "Management (approve, stop titles, everyone's tasks)",
            "reprints": "Reprint notices", "reports": "Reports", "create_tasks": "Create and assign tasks"}
ORDER = [s["key"] for s in STAGES]

TYPES = {
    "new_title": {"label": "New title", "skip": set(), "optional": set()},
    "new_edition": {"label": "New edition", "skip": {"proposal", "commissioning"}, "optional": {"agreement"}},
}
# What a task is about — OOS runs operations, not only books (Dec 2026).
TASK_CATEGORIES = {"books": "Books and publishing", "sales": "Sales", "warehouse": "Warehouse and dispatch", "events": "Events",
                   "marketing": "Marketing", "accounts": "Accounts and finance", "admin": "Admin and office", "it": "IT and website",
                   "hr": "HR", "other": "Other"}
DISPATCH_CHANNELS = {"b2b": "B2B / bulk", "website": "Website", "amazon": "Amazon", "flipkart": "Flipkart"}
DISPATCH_FLOW = ["requested", "approved", "packed", "dispatched", "delivered"]
# Who may move a dispatch request INTO each status (besides super admins).
DISPATCH_AREA = {"approved": "management", "packed": "fulfilment", "dispatched": "fulfilment",
                 "delivered": "fulfilment", "cancelled": "sales"}
ISBN_RE = re.compile(r"^(97[89])?\d{9}[\dX]$")


# --------------------------------------------------------------- access ---
def sections_of(access: Optional[dict]) -> dict:
    """{section: level} for one person (Dec 2026: per SECTION, not per area).

    A section is one of the 13 pipeline stages, or Agreements, Sales,
    Fulfilment, Management, Reprints, Reports, Create tasks. "none" shows as
    Hidden: that stage is "Restricted" for them everywhere.

    Access saved before sections existed (per area) is read through the old
    area of each stage, so nobody loses or gains anything at the switch."""
    a = access or {}
    if isinstance(a.get("sections"), dict):
        sec = a["sections"]
        return {k: (sec.get(k) if sec.get(k) in LEVELS else "none") for k in SECTIONS}
    areas = a.get("areas") or {}
    lv = (lambda k: areas.get(k) if areas.get(k) in LEVELS else "none")
    out = {s["key"]: lv(s["area"]) for s in STAGES}
    out.update({"agreements": lv("contracts"), "sales": lv("sales"), "fulfilment": lv("fulfilment"), "management": lv("management"),
                "reports": lv("management"),
                "reprints": "update" if "update" in (lv("production"), lv("management")) else ("view" if any(v != "none" for v in areas.values()) else "none"),
                "create_tasks": "update" if lv("management") == "update" else "none"})
    return out


def level(access: Optional[dict], key: str, superadmin: bool = False) -> str:
    if superadmin:
        return "update"
    return sections_of(access).get(key, "none")


def can(access: Optional[dict], key: str, need: str, superadmin: bool = False) -> bool:
    return LEVELS.index(level(access, key, superadmin)) >= LEVELS.index(need)


def has_any(access: Optional[dict]) -> bool:
    return any(v in ("view", "update") for v in sections_of(access).values())


def clean_sections(sections: dict) -> dict:
    """Only known sections and levels; anything else is dropped (never trusted).
    Create tasks is on/off: view means nothing there, so it becomes none."""
    out = {k: v for k, v in (sections or {}).items() if k in SECTIONS and v in LEVELS and v != "none"}
    if out.get("create_tasks") == "view":
        out.pop("create_tasks")
    return out


def clean_areas(areas: dict) -> dict:
    """Legacy (per-area) access, kept for old records; new saves use sections."""
    return {a: v for a, v in (areas or {}).items() if a in AREAS and v in LEVELS and v != "none"}


def restrict(stages: dict, access: Optional[dict], superadmin: bool) -> dict:
    """A title's stages as this person may see them: a Hidden stage keeps only
    its status (so the 13-step bar still reads right) and is marked restricted
    — no assignee, dates, checklist or details."""
    if superadmin:
        return stages
    sec = sections_of(access)
    return {k: (v if sec.get(k, "none") != "none" else {"status": (v or {}).get("status"), "restricted": True})
            for k, v in (stages or {}).items()}


def can_open(mode: str, superadmin: bool, employee: Optional[dict]) -> bool:
    """May this person OPEN OOS (and see the My OOS button)? (Dec 2026)

    Every active employee, in Trial and Live — what they see inside is decided
    per section by a super admin (Settings → Access by person); with no access
    they see only My tasks (their own tasks, if any). Hidden: super admins
    only. Who gets OOS EMAILS is narrower — see member()."""
    if superadmin:
        return True
    return mode != "hidden" and bool(employee) and employee.get("status") == "active"


def member(mode: str, superadmin: bool, employee: Optional[dict], access: Optional[dict], testers: list,
           has_tasks: bool = False) -> bool:
    """May this person open OOS at all?

    has_tasks (Dec 2026): someone who has been GIVEN a task by a super admin
    or a manager with "Create and assign tasks" can open OOS to see and finish
    their own tasks — in Trial and Live, even with no access of their own and
    even if they aren't a tester. They see only My tasks (every other section
    is Hidden for them). Hidden mode stays super admins only."""
    if superadmin:
        return True
    if not employee or employee.get("status") != "active" or mode == "hidden":
        return False
    if has_tasks:
        return True
    if not has_any(access):
        return False
    if mode == "live":
        return True
    return employee["id"] in (testers or [])


# --------------------------------------------------------------- stages ---
def stage_settings(overrides: Optional[dict]) -> dict:
    """{key: {days, owner}} — the code defaults with the super admin's changes."""
    out = {}
    for s in STAGES:
        o = (overrides or {}).get(s["key"]) or {}
        days = o.get("days")
        out[s["key"]] = {"days": int(days) if isinstance(days, int) and 0 < days <= 365 else s["days"],
                         "owner": o.get("owner") or None}
    return out


def add_days(start: date, days: int) -> str:
    return (start + timedelta(days=days)).isoformat()


# ------------------------------------------------------ working days (Dec 2026) ---
# A "calendar" is (company holidays: set of ISO dates, weekly off: {weekdays,
# saturdays}) from the HRM. With one, target days and "days late" count
# WORKING days, so a 3-day stage started on a Friday isn't due on Monday.
# Without one (None), plain calendar days — the old behaviour.
def _working(d: date, cal) -> bool:
    if not cal:
        return True
    holidays, weekly = cal
    w = weekly or {}
    if d.weekday() in (w.get("weekdays") or []):
        return False
    if d.weekday() == 5 and ((d.day - 1) // 7 + 1) in (w.get("saturdays") or []):
        return False
    return d.isoformat() not in holidays


def add_working(start: date, n: int, cal=None) -> str:
    """The date n working days after start (n=0: start itself)."""
    if not cal:
        return (start + timedelta(days=n)).isoformat()
    d, left = start, n
    while left > 0:
        d += timedelta(days=1)
        if _working(d, cal):
            left -= 1
    return d.isoformat()


def next_working(d: date, cal=None) -> date:
    n = d + timedelta(days=1)
    while cal and not _working(n, cal):
        n += timedelta(days=1)
    return n


def late_days(due: Optional[str], on: date, cal=None) -> int:
    """How many (working) days after `due` the date `on` is; 0 if not late."""
    try:
        d = date.fromisoformat(str(due)[:10])
    except (TypeError, ValueError):
        return 0
    if on <= d:
        return 0
    if not cal:
        return (on - d).days
    n, x = 0, d
    while x < on:
        x += timedelta(days=1)
        n += _working(x, cal)
    return n


def new_stages(kind: str, today: date, settings: dict, cal=None) -> tuple[dict, str]:
    """All 13 stage records for a new project and the key of the first one."""
    t = TYPES[kind]
    stages, first = {}, None
    for key in ORDER:
        if key in t["skip"]:
            stages[key] = {"status": "not_needed"}
            continue
        stages[key] = {"status": "pending", "checks": [], "fields": {}}
        if first is None:
            first = key
    st = settings[first]
    stages[first].update({"status": "active", "assignee_id": st["owner"], "due": add_working(today, st["days"], cal),
                          "started_on": today.isoformat()})
    return stages, first


def next_key(stages: dict, after: str) -> Optional[str]:
    for key in ORDER[ORDER.index(after) + 1:]:
        if stages.get(key, {}).get("status") == "pending":
            return key
    return None


def _empty(v) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


def gate(key: str, rec: dict, ctx: Optional[dict] = None) -> list:
    """What still stops this stage from being marked done ([] = it can be).

    ctx carries what the database knows: {"nbi_mrp": float|None,
    "book": {...}|None} for the listing check."""
    s = STAGE[key]
    missing = []
    done = set(rec.get("checks") or [])
    for i, c in enumerate(s["checks"]):
        if i not in done:
            missing.append(c)
    f = rec.get("fields") or {}
    for fd in s["fields"]:
        if fd.get("req") and _empty(f.get(fd["key"])):
            missing.append(fd["label"])
    if key == "nbi" and not _empty(f.get("isbn")) and not ISBN_RE.match(str(f["isbn"]).replace("-", "").upper()):
        missing.append("A valid ISBN (10 or 13 digits)")
    if key == "listing" and not _empty(f.get("book_id")):
        book, mrp = (ctx or {}).get("book"), (ctx or {}).get("nbi_mrp")
        if not book:
            missing.append("That book isn't in the catalogue")
        elif book.get("enabled") is False:
            missing.append("The book is switched off on the website")
        elif mrp is not None and book_mrp(book) is not None and abs(book_mrp(book) - float(mrp)) > 0.5:
            missing.append(f"Website MRP ₹{book_mrp(book):g} doesn't match the NBI MRP ₹{float(mrp):g}")
    if key == "available":
        if not any(f.get(k) for k in ("website", "ereader", "kindle")):
            missing.append("Where it's available (website, eReader or Kindle)")
        if f.get("kindle") and _empty(f.get("kindle_asin")):
            missing.append("Kindle ASIN")
    return missing


def book_mrp(book: dict) -> Optional[float]:
    v = book.get("original_price") or book.get("price")
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def clean_fields(key: str, fields: dict) -> dict:
    """Keep only this stage's own fields, typed; the file field is set by the
    upload endpoint only, never from a form."""
    out = {}
    for fd in STAGE[key]["fields"]:
        k = fd["key"]
        if k not in (fields or {}) or fd["type"] == "file":
            continue
        v = fields[k]
        if fd["type"] == "check":
            out[k] = bool(v)
        elif fd["type"] == "number":
            try:
                out[k] = None if _empty(v) else float(v)
            except (TypeError, ValueError):
                raise ValueError(f"{fd['label']}: enter a number")
            if out[k] is not None and out[k] < 0:
                raise ValueError(f"{fd['label']}: can't be negative")
        elif fd["type"] == "date":
            s = "" if v is None else str(v).strip()
            if s:
                try:
                    date.fromisoformat(s)
                except ValueError:
                    raise ValueError(f"{fd['label']}: use a date")
            out[k] = s or None
        else:
            out[k] = " ".join(str(v or "").split())[:300] or None
    return out


def clean_checks(key: str, checks) -> list:
    n = len(STAGE[key]["checks"])
    return sorted({int(i) for i in (checks or []) if isinstance(i, int) and 0 <= i < n})


# ---------------------------------------------------------------- tasks ---
def urgency(due: Optional[str], today: date) -> str:
    if not due:
        return "none"
    d = date.fromisoformat(due)
    if d < today:
        return "overdue"
    if d == today:
        return "today"
    if d <= today + timedelta(days=7):
        return "week"
    return "later"


def tasks_from(titles: list, today: date) -> list:
    """One task per title: its active stage."""
    out = []
    for t in titles:
        if t.get("status") != "active" or not t.get("current"):
            continue
        rec = t["stages"].get(t["current"]) or {}
        out.append({"kind": "stage", "id": t["id"], "title": t["title"], "type": t.get("type"),
                    "stage": t["current"], "stage_label": STAGE[t["current"]]["label"], "area": t["current"],   # area = the permission key (the stage itself)
                    "assignee_id": rec.get("assignee_id"), "due": rec.get("due"), "urgency": urgency(rec.get("due"), today)})
    return out


def sort_tasks(rows: list) -> list:
    rank = {"overdue": 0, "today": 1, "week": 2, "later": 3, "none": 4}
    return sorted(rows, key=lambda r: (rank[r["urgency"]], r.get("due") or "9999", r.get("title") or ""))


def counts(rows: list) -> dict:
    c = {"overdue": 0, "today": 0, "week": 0}
    for r in rows:
        if r["urgency"] in c:
            c[r["urgency"]] += 1
    return c


def dispatch_next_ok(cur: str, new: str) -> bool:
    if cur in ("delivered", "cancelled"):
        return False
    if new == "cancelled":
        return True
    if new not in DISPATCH_FLOW or cur not in DISPATCH_FLOW:
        return False
    return DISPATCH_FLOW.index(new) == DISPATCH_FLOW.index(cur) + 1


# ------------------------------------------------- automatic steps (R2) ---
# Stages the system can move by itself, from data the site already has. The
# rules are here (pure, tested); oos.py gathers the data and applies them.
AUTO_KEYS = ("listing", "stock_in", "inventory", "available")


def isbn_digits(v) -> str:
    return re.sub(r"[^0-9X]", "", str(v or "").upper())


def auto_step(key: str, t: dict, ctx: dict) -> Optional[dict]:
    """What the system can do for the CURRENT stage `key`, or None.

    ctx: {"book": linked/ISBN-matched catalogue book or None,
          "stock": {"at": "YYYY-MM-DD", "qty": int, "doc": str} — a printer's
                   bill for this book confirmed by the warehouse after the
                   files went to press — or None}
    Returns {"fields": {...}, "checks": [...]|None, "done": bool, "note": str}.
    It only ever fills what is empty and only completes the current stage;
    a person's own entries are never overwritten."""
    rec = (t.get("stages") or {}).get(key) or {}
    f = rec.get("fields") or {}
    book, stock = ctx.get("book"), ctx.get("stock")
    if key == "listing":
        if not book:
            return None
        fields = {} if f.get("book_id") else {"book_id": book["id"]}
        merged = {**rec, "fields": {**f, **fields}}
        nbi_mrp = (((t["stages"].get("nbi") or {}).get("fields")) or {}).get("mrp")
        done = not gate("listing", merged, {"book": book, "nbi_mrp": nbi_mrp})
        if not fields and not done:
            return None
        note = (f"Found on the website by ISBN: {book.get('title', '')}. " if fields else "") + \
               ("Listed at the NBI MRP — listing done automatically." if done else "Waiting: the website listing doesn't match yet.")
        return {"fields": fields, "checks": None, "done": done, "note": note}
    if key == "stock_in":
        if not stock:
            return None
        return {"fields": {"received_on": stock["at"], "qty": float(stock["qty"])}, "checks": None, "done": True,
                "note": f"Printer's bill {stock['doc']} confirmed by the warehouse: {stock['qty']} copies on {stock['at']}."}
    if key == "inventory":
        if not stock:
            return None
        return {"fields": {}, "checks": [0], "done": True, "note": "Stock was added when the warehouse confirmed the printer's bill."}
    if key == "available":
        if not book:
            return None
        formats = set(t.get("formats") or ["print"])
        site = bool(book.get("enabled", True) is not False and isinstance(book.get("stock"), (int, float)) and book["stock"] > 0)
        reader = bool(book.get("ebook_url"))
        fields = {}
        if site and not f.get("website"):
            fields["website"] = True
        if reader and not f.get("ereader"):
            fields["ereader"] = True
        # Done only on what the SITE shows (not on ticks a person made — they
        # press Mark done themselves). Kindle can't be checked from here: a
        # person ticks it with the ASIN.
        done = ("kindle" not in formats and ("print" not in formats or site)
                and ("ebook" not in formats or reader) and (site or reader))
        if not fields and not done:
            return None
        bits = [x for x, on in (("in stock on the website", fields.get("website")), ("live on the eReader", fields.get("ereader"))) if on]
        return {"fields": fields, "checks": None, "done": bool(done),
                "note": ("Now " + " and ".join(bits) + ". " if bits else "") + ("Available — done automatically." if done else
                         "Kindle still needs ticking by hand." if "kindle" in formats else "")}
    return None


# ------------------------------------------- daily email and reports (R3) ---
def days_between(a: Optional[str], b: date) -> Optional[int]:
    try:
        return (b - date.fromisoformat(str(a)[:10])).days
    except (TypeError, ValueError):
        return None


def digests(rows: list, people: dict, may_email, soon: Optional[date] = None) -> dict:
    """{employee id: [tasks overdue, due today, or due on the next working
    day (`soon`, the early warning)]} for the 10 am email — only people who
    may receive it (may_email(employee) → bool)."""
    out: dict = {}
    s = soon.isoformat() if soon else None
    for r in rows:
        pid = r.get("assignee_id")
        tomorrow = bool(s and r.get("due") == s and r["urgency"] not in ("overdue", "today"))
        if (r["urgency"] in ("overdue", "today") or tomorrow) and pid and pid in people and may_email(people[pid]):
            out.setdefault(pid, []).append({**r, "tomorrow": tomorrow} if tomorrow else r)
    return {k: sort_tasks(v) for k, v in out.items()}


def escalations(rows: list, people: dict, today: date, after_days: int, may_email, managers_fallback: list, cal=None) -> dict:
    """{employee id to tell: [tasks]} — tasks overdue by `after_days` or more go
    to the assignee's manager (HRM reporting line); unassigned ones, or ones
    whose person has no manager, go to `managers_fallback` (people with
    Management update access). Nobody is told about their own task here —
    that's what their digest is for."""
    out: dict = {}
    for r in rows:
        late = late_days(r.get("due"), today, cal)
        if r["urgency"] != "overdue" or late < after_days:
            continue
        who = people.get(r.get("assignee_id") or "") or {}
        boss = who.get("manager_id")
        targets = [boss] if boss and boss in people and may_email(people[boss]) else list(managers_fallback)
        for t in targets:
            if t and t != r.get("assignee_id"):
                out.setdefault(t, []).append({**r, "days_late": late})
    return out


def report(titles: list, today: date, settings: dict, people: dict, todos: Optional[list] = None) -> dict:
    """Where books get stuck: per stage (titles there now, overdue, average
    days there, how long it really took over the last 90 days against its
    target, how often its due date was moved, and its on-time rate) and per
    person (open, overdue, and the on-time rate of what they finished in the
    last 90 days — stages and tasks)."""
    stages = {s["key"]: {"key": s["key"], "label": s["label"], "target": settings[s["key"]]["days"], "now": 0, "overdue": 0,
                         "waiting_days": [], "took": [], "moves": 0, "finished": []} for s in STAGES}
    persons: dict = {}
    finished_by: dict = {}

    def person(pid):
        return persons.setdefault(pid or "", {"id": pid, "name": (people.get(pid or "") or {}).get("name", "") if pid else "Unassigned",
                                              "open": 0, "overdue": 0})
    for t in titles:
        for key, rec in (t.get("stages") or {}).items():
            if key not in stages:
                continue
            recent = rec.get("done_on") and (days_between(rec["done_on"], today) or 0) <= 90
            if rec.get("status") == "done" and rec.get("started_on") and recent:
                d = days_between(rec["started_on"], date.fromisoformat(rec["done_on"][:10]))
                if d is not None:
                    stages[key]["took"].append(d)
            if rec.get("status") == "done" and recent:
                item = {"late_days": rec.get("late_days") or 0}
                stages[key]["finished"].append(item)
                if rec.get("assignee_id"):
                    finished_by.setdefault(rec["assignee_id"], []).append(item)
            if rec.get("status") == "active" or recent:
                stages[key]["moves"] += len(rec.get("due_history") or [])
        if t.get("status") != "active" or not t.get("current"):
            continue
        rec = t["stages"].get(t["current"]) or {}
        st = stages[t["current"]]
        st["now"] += 1
        u = urgency(rec.get("due"), today)
        st["overdue"] += u == "overdue"
        w = days_between(rec.get("started_on"), today)
        if w is not None:
            st["waiting_days"].append(w)
        p = person(rec.get("assignee_id"))
        p["open"] += 1
        p["overdue"] += u == "overdue"
    for d in todos or []:
        if d.get("status") == "open":
            p = person(d.get("assignee_id"))
            p["open"] += 1
            p["overdue"] += urgency(d.get("due"), today) == "overdue"
        elif d.get("status") == "done" and _within_90(d.get("done_at"), today):
            finished_by.setdefault(d.get("assignee_id"), []).append({"late_days": d.get("late_days") or 0})
    for pid, items in finished_by.items():
        if pid in people:
            person(pid)["on_time"] = on_time_stats(items)
    avg = (lambda xs: round(sum(xs) / len(xs), 1) if xs else None)
    out_stages = []
    for s in stages.values():
        out_stages.append({"key": s["key"], "label": s["label"], "target": s["target"], "now": s["now"], "overdue": s["overdue"],
                           "avg_waiting": avg(s["waiting_days"]), "avg_took": avg(s["took"]), "done_90d": len(s["took"]),
                           "slow": bool(s["took"]) and avg(s["took"]) > s["target"],
                           "moves": s["moves"], "on_time": on_time_stats(s["finished"])})
    return {"stages": out_stages,
            "people": sorted(persons.values(), key=lambda p: (-p["overdue"], -p["open"], p["name"])),
            "titles": {"active": sum(1 for t in titles if t.get("status") == "active"),
                       "done_90d": sum(1 for t in titles if t.get("status") == "done" and _within_90(t.get("completed_on"), today))}}


def _within_90(d: Optional[str], today: date) -> bool:
    """Finished in the last 90 days. (Not `days_between(...) or 999`: that
    treated work finished TODAY — 0 days ago — as never finished.)"""
    n = days_between(d, today)
    return n is not None and n <= 90


def escalation_key(r: dict) -> str:
    """One late item at one due date — moving the date starts it afresh."""
    return f"{r['kind']}:{r['id']}:{r.get('stage', '')}:{r.get('due', '')}"


def escalate_now(prev: Optional[dict], today: date, repeat_days: int) -> bool:
    """Escalate once, then remind every `repeat_days` (0 = never again)."""
    if not prev:
        return True
    if repeat_days <= 0:
        return False
    return (days_between(prev.get("last_on"), today) or 0) >= repeat_days


def clean_reason(v: Optional[str]) -> str:
    r = " ".join((v or "").split())[:300]
    if len(r) < 3:
        raise ValueError("Say why the date is moving.")
    return r


def on_time_stats(items: list) -> dict:
    """items: [{late_days: int}] for finished work → {done, on_time, rate}."""
    done = len(items)
    ok = sum(1 for i in items if not i.get("late_days"))
    return {"done": done, "on_time": ok, "rate": round(100 * ok / done) if done else None}
