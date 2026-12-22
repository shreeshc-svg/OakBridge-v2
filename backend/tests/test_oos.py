"""OakBridge Operations System (oos_core + oos.py), Dec 2026.
Core rules directly; the API on the fake DB with the HRM stubbed.
Run: python backend/tests/test_oos.py"""
import asyncio
import os
import sys
import types
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from _fakedb import DB  # noqa: E402

failed = 0


def check(cond, label):
    global failed
    print(("ok   " if cond else "FAIL ") + label)
    failed += 0 if cond else 1


class HTTPException(Exception):
    def __init__(self, status_code=500, detail=""):
        super().__init__(str(detail))
        self.status_code, self.detail = status_code, detail


class _Router:
    def __init__(self, *a, **k):
        pass

    def __getattr__(self, name):
        return lambda *a, **k: (lambda fn: fn)


def _mod(name, **attrs):
    m = types.ModuleType(name)
    m.__dict__.update(attrs)
    sys.modules[name] = m
    return m


class _BM:
    def __init__(self, **k):
        for c in reversed(type(self).__mro__):
            for kk, v in c.__dict__.items():
                if not kk.startswith("_") and not callable(v) and not isinstance(v, property):
                    setattr(self, kk, v)
        self.__dict__.update(k)


class _BG:
    def __init__(self):
        self.tasks = []

    def add_task(self, fn, *a):
        self.tasks.append((fn, a))


db = DB()
AUD, STORED, MAILS = [], {}, []
PEOPLE = {
    "e1": {"id": "e1", "name": "Ravi", "status": "active", "user_id": "u1", "work_email": "ravi@x"},
    "e2": {"id": "e2", "name": "Pankaj", "status": "active", "user_id": "u2", "work_email": "pankaj@x"},
    "e3": {"id": "e3", "name": "Priya", "status": "active", "user_id": "u3", "work_email": "priya@x", "manager_id": "e2"},
    "e4": {"id": "e4", "name": "Left", "status": "exited", "user_id": "u4"},
}


async def _people():
    return {k: dict(v) for k, v in PEOPLE.items()}


async def _me(user, people):
    return next((p for p in people.values() if p.get("user_id") == user["id"]), None)


async def _audit(db_, action, **k):
    AUD.append((action, k.get("meta")))


async def _send(to, subj, html_):
    MAILS.append((to, subj))
    return True


_mod("fastapi", APIRouter=_Router, HTTPException=HTTPException, Depends=lambda *a, **k: None, File=lambda *a, **k: None,
     UploadFile=object, BackgroundTasks=_BG)
_mod("fastapi.responses", Response=lambda data, **k: {"data": data, **k})
try:
    import pydantic  # noqa: F401
except ImportError:
    _mod("pydantic", BaseModel=_BM)
_mod("audit", audit_log=_audit)
_mod("extensions", db=db, get_current_user=None)
_mod("hrm", _people=_people, _me=_me)
_mod("emailer", send_email=_send)
_mod("features", APP_NAME="oakbridge", put_object=lambda p, d, t: STORED.__setitem__(p, d), get_object=lambda p: (STORED[p], "application/pdf"))
import oos_core as core  # noqa: E402
import oos  # noqa: E402


def AB(areas):
    """Access given the old per-area way, saved as per-section access."""
    return oos.AccessBody(sections={k: v for k, v in core.sections_of({"areas": areas}).items() if v != "none"})

T = date(2026, 12, 4)

print("-- core: access and visibility --")
acc = {"areas": {"editorial": "update", "sales": "view"}}
check(core.can(acc, "proposal", "update") and core.can(acc, "editorial", "update") and core.can(acc, "sales", "view")
      and not core.can(acc, "sales", "update"), "old per-area access read per stage (editorial → stages 1, 2, 3, 5)")
check(not core.can(acc, "agreements", "view") and not core.can(acc, "design", "view") and core.can(None, "agreements", "update", superadmin=True),
      "no access by default; super admin everything")
check(core.clean_sections({"proposal": "update", "hacker": "update", "sales": "admin", "design": "none", "create_tasks": "view"}) == {"proposal": "update"},
      "unknown sections / levels dropped; create tasks is on/off")
sec = {"sections": {"proposal": "view", "press": "update"}}
check(core.level(sec, "press") == "update" and core.level(sec, "review") == "none", "per-section levels")
r = core.restrict({"proposal": {"status": "done", "fields": {"x": 1}}, "review": {"status": "active", "assignee_id": "e9", "due": "2026-12-01"}}, sec, False)
check(r["review"] == {"status": "active", "restricted": True} and r["proposal"]["fields"] == {"x": 1}, "Hidden stage: status only, marked restricted")
emp = PEOPLE["e1"]
check(not core.member("hidden", False, emp, acc, ["e1"]) and core.member("hidden", True, None, None, []), "hidden: super admins only")
check(core.member("trial", False, emp, acc, ["e1"]) and not core.member("trial", False, emp, acc, []), "trial: testers only")
check(core.member("live", False, emp, acc, []) and not core.member("live", False, emp, {"areas": {}}, []), "live: anyone with access")
check(not core.member("live", False, PEOPLE["e4"], acc, []), "someone who left: no access")

print("-- core: stages --")
st = core.stage_settings({"review": {"days": 10, "owner": "e1"}, "editorial": {"days": 999}})
check(st["review"] == {"days": 10, "owner": "e1"} and st["editorial"]["days"] == 30, "overrides applied; bad days ignored")
stages, first = core.new_stages("new_title", T, st)
check(first == "proposal" and stages["proposal"]["due"] == "2026-12-11" and len(stages) == 13, "new title: 13 stages, proposal due in 7 days")
stages2, first2 = core.new_stages("new_edition", T, st)
check(first2 == "review" and stages2["proposal"]["status"] == "not_needed" and stages2["commissioning"]["status"] == "not_needed"
      and stages2["review"]["assignee_id"] == "e1", "new edition: starts at review with its default owner")
check(core.next_key(stages2, "review") == "agreement", "next stage skips not-needed ones")
check(core.gate("editorial", {"checks": [0, 1]}) == ["Author sign-off on proofs"], "gate lists the unticked checklist item")
check(core.gate("press", {"fields": {"printer": "Thomson", "print_run": 500, "binding": "PB", "sent_on": "2026-12-01"}}) == [], "press gate clear")
check("A valid ISBN (10 or 13 digits)" in core.gate("nbi", {"fields": {"isbn": "12345", "mrp": 495, "pages": 300, "pub_date": "2027-01-01"}}), "bad ISBN refused")
check(core.gate("nbi", {"fields": {"isbn": "978-93-12345-67-8", "mrp": 495, "pages": 300, "pub_date": "2027-01-01"}}) == [], "ISBN with hyphens OK")
g = core.gate("listing", {"fields": {"book_id": "b1"}}, {"book": {"original_price": 595, "price": 476}, "nbi_mrp": 495})
check(any("doesn't match" in x for x in g), "listing: website MRP must match NBI MRP")
check(core.gate("listing", {"fields": {"book_id": "b1"}}, {"book": {"original_price": 495, "price": 396}, "nbi_mrp": 495}) == [], "listing at MRP: clear")
check(core.gate("available", {"fields": {"kindle": True}}) == ["Kindle ASIN"], "Kindle needs its ASIN")
try:
    core.clean_fields("press", {"print_run": "lots"})
    check(False, "number field refuses text")
except ValueError:
    check(True, "number field refuses text")
check(core.clean_fields("agreement", {"agreement_file": {"path": "x"}, "signed_on": "2026-12-01"}) == {"signed_on": "2026-12-01"},
      "the agreement file can't be set from a form")
check(core.clean_checks("editorial", [0, 2, 2, 9, -1, "x"]) == [0, 2], "checklist indexes cleaned")
check([core.urgency(d, T) for d in ("2026-12-01", "2026-12-04", "2026-12-09", "2026-12-30", None)] == ["overdue", "today", "week", "later", "none"], "urgency buckets")
check(core.dispatch_next_ok("requested", "approved") and not core.dispatch_next_ok("requested", "packed")
      and core.dispatch_next_ok("packed", "cancelled") and not core.dispatch_next_ok("delivered", "cancelled"), "dispatch: one step at a time")


async def ctx(uid, role="customer"):
    return await oos._ctx({"id": uid, "email": f"{uid}@x", "role": role})


async def expect(coro, code, label):
    try:
        await coro
        check(False, label)
    except HTTPException as e:
        check(e.status_code == code, f"{label} ({e.status_code})")


async def run():
    print("-- api: visibility --")
    sa = await ctx("sa", "superadmin")
    check(sa.member and sa.settings["mode"] == "hidden", "default mode hidden; super admin still in")
    await oos.access_put("e1", AB({"editorial": "update", "production": "update", "catalogue": "update", "warehouse": "update"}), sa)
    await oos.access_put("e2", AB({"management": "update", "contracts": "update", "sales": "update", "fulfilment": "update"}), sa)
    await oos.access_put("e3", AB({"sales": "update"}), sa)
    ravi = await ctx("u1")
    check(not ravi.member, "hidden: an employee with access still can't open OOS")
    await oos.settings_put(oos.SettingsBody(mode="trial", testers=["e1", "e2", "e4"]), sa)
    s = await oos._settings()
    check(s["mode"] == "trial" and s["testers"] == ["e1", "e2"], "trial testers saved (leaver dropped)")
    ravi, pankaj, priya = await ctx("u1"), await ctx("u2"), await ctx("u3")
    check(ravi.member and pankaj.member and priya.member, "trial: every active employee can open OOS (sees what their access allows)")
    check(not (await ctx("u4")).member and not (await ctx("nobody")).member, "…but not someone who left, or a non-employee")
    check(core.member("trial", False, PEOPLE["e3"], None, ["e1", "e2"]) is False, "emails in Trial still go to testers only")
    await expect(oos.settings_get(ravi), 403, "settings: super admins only")

    print("-- api: titles --")
    await db.books.insert_one({"id": "b1", "title": "DPDP Act Commentary", "original_price": 495, "price": 396, "enabled": True})
    await db.books.insert_one({"id": "b0", "title": "In-House Matters", "original_price": 795, "price": 636})
    await expect(oos.titles_create(oos.TitleBody(title="X"), priya if priya.member else await ctx("u3")), 403, "sales can't start a title")
    t = await oos.titles_create(oos.TitleBody(title="DPDP Act Commentary", authors="Dr A. Sharma"), ravi)
    check(t["trial"] is True and t["current"] == "proposal", "title created during trial is marked trial")
    tid = t["id"]
    await expect(oos.stage_done(tid, "proposal", ravi), 400, "proposal can't be done with checklist empty")
    await oos.stage_patch(tid, "proposal", oos.StagePatch(checks=[0, 1]), ravi)
    r = await oos.stage_done(tid, "proposal", ravi)
    check(r["title"]["current"] == "review" and r["title"]["stages"]["proposal"]["status"] == "done", "done → next stage starts")
    await expect(oos.stage_patch(tid, "review", oos.StagePatch(assignee_id="e3"), ravi), 400, "can't assign to someone without update on that area")
    await oos.stage_patch(tid, "review", oos.StagePatch(assignee_id="e1", due="2026-12-01", reason="Author is travelling"), ravi)
    tasks = await oos._task_rows(ravi, "mine")
    check(len(tasks["tasks"]) == 1 and tasks["tasks"][0]["urgency"] == "overdue", "assigned + past due → overdue on My tasks")
    # walk to the agreement
    await oos.stage_patch(tid, "review", oos.StagePatch(checks=[0, 1], fields={"review_note": "Go"}), ravi)
    await oos.stage_done(tid, "review", ravi)
    await oos.stage_patch(tid, "commissioning", oos.StagePatch(checks=[0, 1], fields={"commissioned_on": "2026-12-02"}), ravi)
    await oos.stage_done(tid, "commissioning", ravi)
    await expect(oos.stage_patch(tid, "agreement", oos.StagePatch(fields={"signed_on": "2026-12-03"}), ravi), 403, "editorial can't fill the agreement")
    await expect(oos.stage_skip(tid, "agreement", pankaj), 403, "a new title's agreement can't be skipped")

    class F:
        filename = "signed.pdf"

    import uploads_guard
    uploads_guard.read_limited = lambda f, n, l: asyncio.sleep(0, result=b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF")
    uploads_guard.require_safe_pdf = lambda *a, **k: None
    await oos.agreement_upload(tid, F(), pankaj)
    path = next(p for p in STORED if "/contracts/" in p)
    check(path.startswith("oakbridge/contracts/"), "agreement stored under the private contracts/ path")
    view_r = (await oos.titles_get(tid, ravi))["title"]["stages"]["agreement"]
    view_p = (await oos.titles_get(tid, pankaj))["title"]["stages"]["agreement"]["fields"]["agreement_file"]
    check(view_r == {"status": "active", "restricted": True} and view_p.get("path") == path,
          "agreement stage Restricted for someone without access to it; full details for Agreements access")
    ev_r = (await oos.titles_get(tid, ravi))["events"]
    check(not any("agreement uploaded" in e["text"] for e in ev_r), "…and its timeline lines are hidden from them too")
    # Agreement stage visible but no Agreements (file) access: file shows only as present.
    await oos.access_put("e1", oos.AccessBody(sections={**{k: v for k, v in core.sections_of({"areas": {"editorial": "update", "production": "update",
                         "catalogue": "update", "warehouse": "update"}}).items() if v != "none"}, "agreement": "view"}), sa)
    ravi = await ctx("u1")
    check((await oos.titles_get(tid, ravi))["title"]["stages"]["agreement"]["fields"]["agreement_file"] == {"present": True},
          "stage visible without Agreements access: file shows only as on file")
    await expect(oos.agreement_get(tid, ravi), 403, "only Contracts access opens the agreement")
    check((await oos.agreement_get(tid, pankaj))["media_type"] == "application/pdf", "Contracts access opens it")
    await oos.stage_patch(tid, "agreement", oos.StagePatch(fields={"signed_on": "2026-12-03"}), pankaj)
    await oos.stage_done(tid, "agreement", pankaj)
    await expect(oos.stage_patch(tid, "editorial", oos.StagePatch(checks=[0]), pankaj), 403, "contracts person can't tick editorial")
    await oos.access_put("e1", AB({"editorial": "update", "production": "update", "catalogue": "update",
                                                     "warehouse": "update", "design": "update"}), sa)
    ravi = await ctx("u1")
    for k in ("editorial", "design", "print_files"):
        await oos.stage_patch(tid, k, oos.StagePatch(checks=list(range(len(core.STAGE[k]["checks"])))), ravi)
        await oos.stage_done(tid, k, ravi)
    await oos.stage_patch(tid, "press", oos.StagePatch(fields={"printer": "Thomson", "print_run": 500, "binding": "PB", "sent_on": "2026-12-04"}), ravi)
    await oos.stage_done(tid, "press", ravi)
    await oos.stage_patch(tid, "nbi", oos.StagePatch(fields={"isbn": "9789312345678", "mrp": 595, "pages": 320, "pub_date": "2027-01-10"}), ravi)
    await oos.stage_done(tid, "nbi", ravi)
    await oos.stage_patch(tid, "listing", oos.StagePatch(fields={"book_id": "b1"}), ravi)
    await expect(oos.stage_done(tid, "listing", ravi), 400, "listing blocked: website MRP 495 ≠ NBI 595")
    await db.books.update_one({"id": "b1"}, {"$set": {"original_price": 595}})
    await oos.stage_done(tid, "listing", ravi)
    await oos.stage_patch(tid, "stock_in", oos.StagePatch(fields={"received_on": "2026-12-20", "qty": 500}), ravi)
    await oos.stage_done(tid, "stock_in", ravi)
    await oos.stage_patch(tid, "inventory", oos.StagePatch(checks=[0]), ravi)
    await oos.stage_done(tid, "inventory", ravi)
    await oos.stage_patch(tid, "available", oos.StagePatch(fields={"website": True}), ravi)
    r = await oos.stage_done(tid, "available", ravi)
    check(r["title"]["status"] == "done" and r["title"]["current"] is None, "all 13 done → title complete")
    check(len(r["events"]) >= 14, "every step is on the timeline")

    print("-- api: new edition --")
    ne = await oos.titles_create(oos.TitleBody(type="new_edition", title="In-House Matters 2e", previous_book_id="b0"), ravi)
    check(ne["current"] == "review" and ne["previous_title"] == "In-House Matters", "new edition linked to the current edition")
    await expect(oos.titles_create(oos.TitleBody(type="new_edition", title="Y"), ravi), 400, "new edition needs the current edition")
    await oos.stage_patch(ne["id"], "review", oos.StagePatch(checks=[0, 1], fields={"review_note": "Update for 2027"}), ravi)
    await oos.stage_done(ne["id"], "review", ravi)
    r = await oos.stage_skip(ne["id"], "agreement", pankaj)
    check(r["title"]["current"] == "editorial" and r["title"]["stages"]["agreement"]["status"] == "not_needed", "new edition: agreement marked not needed")

    print("-- api: dispatch --")
    await expect(oos.dispatch_create(oos.DispatchBody(channel="b2b", customer="NLU", items=[oos.DispatchItem(book_id="b1", qty=40)]), ravi),
                 403, "only Sales raises dispatch requests")
    d = await oos.dispatch_create(oos.DispatchBody(channel="b2b", customer="NLU Delhi", items=[oos.DispatchItem(book_id="b1", qty=40)],
                                                   needed_by="2026-12-02"), pankaj)
    check(d["status"] == "requested" and d["items"][0]["title"] == "DPDP Act Commentary", "B2B request raised")
    await expect(oos.dispatch_patch(d["id"], oos.DispatchPatch(status="packed"), pankaj), 400, "can't skip approval")
    await oos.dispatch_patch(d["id"], oos.DispatchPatch(status="approved"), pankaj)
    d2 = await oos.dispatch_patch(d["id"], oos.DispatchPatch(status="packed", note="2 cartons"), pankaj)
    check(d2["status"] == "packed" and d2["history"][-1].get("note") == "2 cartons", "status + note in history")
    az = await oos.dispatch_create(oos.DispatchBody(channel="amazon", ref="402-1188", items=[oos.DispatchItem(book_id="b0", qty=1)]), pankaj)
    check(az["record_only"] is True, "Amazon: record only")
    all_t = await oos._task_rows(pankaj, "all")
    check(any(x["kind"] == "dispatch" and x["id"] == d["id"] for x in all_t["tasks"] + all_t["unassigned"])
          and not any(x["id"] == az["id"] for x in all_t["tasks"] + all_t["unassigned"]), "dispatch task for B2B, none for Amazon")
    await expect(oos.dispatch_delete(d["id"], pankaj), 403, "only super admin deletes")

    print("-- api: reprints --")
    bg = _BG()
    await expect(oos.reprints_create(oos.ReprintBody(book_id="b0"), bg, ravi), 400, "reprint needs copies and date")
    rp = await oos.reprints_create(oos.ReprintBody(book_id="b0", qty=500, expected_on="2026-12-15"), bg, ravi)
    await bg.tasks[0][0](*bg.tasks[0][1])
    check(MAILS and MAILS[-1][0] == ["pankaj@x", "ravi@x"] and "Gone for reprint" in MAILS[-1][1], "email to Sales/Fulfilment/Production/Management members, testers only in trial (Priya not a tester)")
    await expect(oos.reprints_create(oos.ReprintBody(book_id="b0", kind="not_reprinting"), bg, ravi), 409, "one open notice per book")
    check(len(await oos._open_reprints()) == 1, "notice open")
    await db.warehouse_docs.insert_one({"id": "w1", "direction": "in", "status": "confirmed", "confirmed_at": "2099-01-01T00:00:00",
                                        "confirmed_lines": [{"book_id": "b0", "qty": 500}]})
    check(await oos._open_reprints() == [], "closes itself when the warehouse confirms the printer's bill")

    print("-- api: go live --")
    await expect(oos.title_delete(tid, ravi), 403, "only super admin deletes titles")
    r = await oos.go_live(oos.GoLiveBody(clear_trial=True), sa)
    check(r["cleared"]["oos_titles"] == 2 and r["cleared"]["oos_dispatch"] == 2, "go-live clears trial records")
    priya = await ctx("u3")
    check(priya.member and (await oos._settings())["mode"] == "live", "live: everyone with access is in")
    check(await oos.titles_list("active", priya) == [], "cleared trial titles are gone")
    check(any(a == "OOS_WENT_LIVE" for a, _ in AUD) and any(a == "OOS_AGREEMENT_VIEWED" for a, _ in AUD), "audited")



async def run_r2():
    print("-- R2: automatic steps (core) --")
    t = {"formats": ["print"], "stages": {"nbi": {"fields": {"mrp": 495}}, "listing": {"fields": {}}, "available": {"fields": {}}}}
    st = core.auto_step("listing", t, {"book": {"id": "bk", "title": "X", "original_price": 495, "enabled": True}})
    check(st["fields"] == {"book_id": "bk"} and st["done"], "listing: book found by ISBN at the NBI MRP → done")
    st = core.auto_step("listing", t, {"book": {"id": "bk", "title": "X", "original_price": 595}})
    check(st["fields"] == {"book_id": "bk"} and not st["done"], "listing: linked but MRP differs → not done")
    t["stages"]["listing"]["fields"] = {"book_id": "bk"}
    check(core.auto_step("listing", t, {"book": {"id": "bk", "original_price": 595}}) is None, "nothing new → no repeat timeline note")
    check(core.auto_step("stock_in", t, {"book": {"id": "bk"}, "stock": None}) is None, "no confirmed bill → stock stage waits")
    st = core.auto_step("stock_in", t, {"stock": {"at": "2026-12-20", "qty": 500, "doc": "0684"}})
    check(st["done"] and st["fields"] == {"received_on": "2026-12-20", "qty": 500.0}, "confirmed printer's bill → stock received")
    check(core.auto_step("inventory", t, {"stock": {"at": "x", "qty": 1, "doc": "d"}})["checks"] == [0], "inventory ticked with it")
    st = core.auto_step("available", t, {"book": {"stock": 12}})
    check(st["done"] and st["fields"] == {"website": True}, "print title in stock → available")
    t2 = {**t, "formats": ["print", "kindle"]}
    st = core.auto_step("available", t2, {"book": {"stock": 12}})
    check(st and not st["done"] and "Kindle" in st["note"], "Kindle titles wait for a person")
    t3 = {**t, "formats": ["print", "ebook"]}
    check(not core.auto_step("available", t3, {"book": {"stock": 3}})["done"], "eBook format: waits for the eReader link")
    check(core.auto_step("available", t3, {"book": {"stock": 3, "ebook_url": "https://ebooks.x/1"}})["done"], "…then done")
    check(core.auto_step("available", t, {"book": {"stock": 0}}) is None, "out of stock → nothing")
    check(core.isbn_digits("978-93-12345-67-x") == "978931234567X", "ISBN compared on digits")

    print("-- R2: API --")
    sa = await ctx("sa", "superadmin")
    await oos.access_put("e1", AB({"editorial": "update", "production": "update", "catalogue": "update",
                                                     "warehouse": "update", "design": "update"}), sa)
    ravi = await ctx("u1")
    await db.submissions.insert_one({"id": "s1", "name": "Dr K Rao", "email": "rao@x", "phone": "+91-555-0100", "working_title": "Arbitration Today",
                                     "category": "Law", "synopsis": "A practical guide."})
    t = await oos.titles_from_submission("s1", ravi)
    check(t["submission_id"] == "s1" and t["authors"] == "Dr K Rao" and t["stages"]["proposal"]["checks"] == [1], "submission → title (author recorded)")
    check("rao@x" not in str(t) and "+91-555-0100" not in str(t), "author's email / phone stay in Submissions")
    await expect(oos.titles_from_submission("s1", ravi), 409, "one title per submission")
    check((await oos.submission_links(ravi)) == {"s1": t["id"]}, "Submissions can show In OOS")
    await expect(oos.titles_from_submission("s1", await ctx("u3")), 403 if (await ctx("u3")).member else 403, "sales can't start titles")

    # A title sitting at Listing, with an NBI.
    await db.books.insert_one({"id": "b9", "title": "Arbitration Today", "isbn": "978-93-11111-11-1", "original_price": 695, "price": 556,
                               "enabled": True, "stock": 0})
    tid = t["id"]
    stages = {k: {"status": "done"} for k in core.ORDER}
    stages.update({"nbi": {"status": "done", "fields": {"isbn": "9789311111111", "mrp": 695}},
                   "press": {"status": "done", "fields": {"sent_on": "2026-12-01"}},
                   "listing": {"status": "active", "fields": {}, "checks": []},
                   "stock_in": {"status": "pending"}, "inventory": {"status": "pending"}, "available": {"status": "pending"}})
    await db.oos_titles.update_one({"id": tid}, {"$set": {"stages": stages, "current": "listing"}})
    oos._last_sync = 0
    await oos.sync_all(force=True)
    tt = await db.oos_titles.find_one({"id": tid})
    check(tt["current"] == "stock_in" and tt["stages"]["listing"]["fields"]["book_id"] == "b9", "listing found by ISBN and done automatically")
    # an older bill (before press) must not count
    await db.warehouse_docs.insert_one({"id": "w0", "direction": "in", "status": "confirmed", "confirmed_at": "2026-11-20T10:00:00",
                                        "doc_number": "OLD", "confirmed_lines": [{"book_id": "b9", "qty": 50}]})
    await oos.sync_all(force=True)
    check((await db.oos_titles.find_one({"id": tid}))["current"] == "stock_in", "a bill from before the print run doesn't count")
    await db.warehouse_docs.insert_one({"id": "w2", "direction": "in", "status": "draft", "confirmed_at": None,
                                        "doc_number": "DRAFT", "confirmed_lines": [{"book_id": "b9", "qty": 500}]})
    await oos.sync_all(force=True)
    check((await db.oos_titles.find_one({"id": tid}))["current"] == "stock_in", "an unconfirmed bill doesn't count")
    await db.warehouse_docs.insert_one({"id": "w3", "direction": "in", "status": "confirmed", "confirmed_at": "2026-12-20T09:00:00",
                                        "doc_number": "0701", "confirmed_lines": [{"book_id": "b9", "qty": 300}, {"book_id": "b9", "qty": 200}]})
    await db.books.update_one({"id": "b9"}, {"$set": {"stock": 500}})
    await oos.sync_all(force=True)
    tt = await db.oos_titles.find_one({"id": tid})
    check(tt["status"] == "done", "bill confirmed + in stock → stock, inventory and available done in one go")
    check(tt["stages"]["stock_in"]["fields"] == {"received_on": "2026-12-20", "qty": 500.0}, "received date and copies from the bill")
    ev = [e["text"] for e in await db.oos_events.find({"title_id": tid}).to_list(100) if e["by"] == "System"]
    check(len(ev) >= 4 and any("0701" in x for x in ev), "each automatic step on the timeline as System, with its trigger")
    check(any(a == "OOS_AUTO_STAGE_DONE" for a, _ in AUD), "automatic steps audited")
    oos._last_sync = 10 ** 12
    check(await oos.sync_all() == 0, "throttled between reads")

    print("-- R2: new-edition reminder --")
    ne = await oos.titles_create(oos.TitleBody(type="new_edition", title="Arbitration Today 2e", previous_book_id="b9"), ravi)
    await db.oos_titles.update_one({"id": ne["id"]}, {"$set": {"current": "available", "stages.available": {"status": "active", "fields": {}},
                                                               "stages.stock_in.status": "done", "stages.inventory.status": "done"}})
    await oos.stage_patch(ne["id"], "available", oos.StagePatch(fields={"website": True}), ravi)
    await oos.stage_done(ne["id"], "available", ravi)
    tt = await db.oos_titles.find_one({"id": ne["id"]})
    check(tt["edition_alert"] == "pending", "new edition done → alert reminder")
    rem = (await oos.oos_tasks("mine", ravi))["reminders"]
    check([r["id"] for r in rem] == [ne["id"]], "reminder on My tasks for Catalogue")
    await oos.edition_alert_done(ne["id"], ravi)
    check((await db.oos_titles.find_one({"id": ne["id"]}))["edition_alert"] == "done", "marked sent")



async def run_r3():
    print("-- R3: daily email, escalation, reports (core) --")
    T0 = date(2026, 12, 10)
    ppl = {"a": {"id": "a", "name": "A", "manager_id": "m", "work_email": "a@x"}, "m": {"id": "m", "name": "M", "work_email": "m@x"},
           "b": {"id": "b", "name": "B", "work_email": "b@x"}}
    rows = [{"kind": "stage", "id": "t1", "title": "T1", "stage_label": "Design", "assignee_id": "a", "due": "2026-12-05", "urgency": "overdue"},
            {"kind": "stage", "id": "t2", "title": "T2", "stage_label": "NBI", "assignee_id": "a", "due": "2026-12-10", "urgency": "today"},
            {"kind": "stage", "id": "t3", "title": "T3", "stage_label": "Press", "assignee_id": "b", "due": "2026-12-12", "urgency": "week"},
            {"kind": "stage", "id": "t4", "title": "T4", "stage_label": "Review", "assignee_id": None, "due": "2026-12-01", "urgency": "overdue"},
            {"kind": "stage", "id": "t5", "title": "T5", "stage_label": "Listing", "assignee_id": "b", "due": "2026-12-09", "urgency": "overdue"}]
    ok = lambda p: True
    d = core.digests(rows, ppl, ok)
    check([r["id"] for r in d["a"]] == ["t1", "t2"] and [r["id"] for r in d["b"]] == ["t5"], "task email: overdue + today only, per person")
    check("b" not in core.digests(rows, ppl, lambda p: p["id"] != "b"), "people who can't open OOS get nothing")
    e = core.escalations(rows, ppl, T0, 3, ok, ["m"])
    check([r["id"] for r in e["m"]] == ["t1", "t4"] and e["m"][0]["days_late"] == 5, "5 days late → manager; unassigned → Management; 1 day late → not yet")
    e2 = core.escalations(rows, ppl, T0, 1, ok, ["m"])
    check(any(r["id"] == "t5" for r in e2["m"]), "no manager in HRM → Management")
    check(core.escalations([{**rows[0], "assignee_id": "m"}], {**ppl, "m": {**ppl["m"]}}, T0, 3, ok, ["m"]) == {}, "nobody is escalated to about their own task")
    titles = [{"status": "active", "current": "design", "stages": {"design": {"status": "active", "started_on": "2026-12-01", "due": "2026-12-05", "assignee_id": "a"},
                                                                     "review": {"status": "done", "started_on": "2026-11-01", "done_on": "2026-11-21"}}},
              {"status": "done", "completed_on": "2026-12-02", "stages": {"review": {"status": "done", "started_on": "2026-11-10", "done_on": "2026-11-20"}}}]
    rep = core.report(titles, T0, core.stage_settings({}), ppl)
    dz = next(x for x in rep["stages"] if x["key"] == "design")
    rv = next(x for x in rep["stages"] if x["key"] == "review")
    check(dz["now"] == 1 and dz["overdue"] == 1 and dz["avg_waiting"] == 9.0, "report: titles at a stage, late, days waiting")
    check(rv["avg_took"] == 15.0 and rv["slow"] and rv["done_90d"] == 2, "report: how long a stage really took vs its 14-day target")
    check(rep["people"][0] == {"id": "a", "name": "A", "open": 1, "overdue": 1} and rep["titles"] == {"active": 1, "done_90d": 1}, "report: per person, totals")

    print("-- R3: API --")
    sa = await ctx("sa", "superadmin")
    ravi = await ctx("u1")
    await expect(oos.reports(await ctx("u3")), 403, "reports: Management only")
    check("stages" in await oos.reports(sa), "reports for super admin")
    MAILS.clear()
    await db.integrations.update_one({"key": "oos_settings"}, {"$set": {"last_daily": None}})
    t = await oos.titles_create(oos.TitleBody(title="Late book"), ravi)
    await oos.stage_patch(t["id"], "proposal", oos.StagePatch(assignee_id="e1", due="2026-11-01", reason="Backdated for the test"), ravi)
    oos._last_sync = 0
    pv = await oos.daily_preview(sa)
    check(any(x["email"] == "ravi@x" for x in pv["digest"]), "preview: Ravi would get his task email")
    check(any(x["email"] == "pankaj@x" for x in pv["escalations"]), "preview: escalation to Management (Ravi has no HRM manager)")
    check(MAILS == [], "preview sends nothing")
    r = await oos.daily_test(sa)
    check(r["sent"]["digest"] >= 1 and all(m[0] == "sa@x" for m in MAILS), "test send goes to the super admin only")
    MAILS.clear()
    r = await oos.daily()
    check(r.get("digest", 0) >= 1 and any(m[0] == "ravi@x" for m in MAILS) and any(m[0] == "pankaj@x" for m in MAILS), "9 am job sends")
    MAILS.clear()
    check((await oos.daily()).get("skipped") == "already ran today" and MAILS == [], "once a day only")
    await db.integrations.update_one({"key": "oos_settings"}, {"$set": {"last_daily": None, "mode": "hidden"}})
    check((await oos.daily()).get("skipped") == "hidden" and MAILS == [], "hidden mode: no emails")
    await oos.settings_put(oos.SettingsBody(mode="live", digest=False, escalate=False), sa)
    await db.integrations.update_one({"key": "oos_settings"}, {"$set": {"last_daily": None}})
    check((await oos.daily()) == {"digest": 0, "escalations": 0} and MAILS == [], "both switched off: nothing sent")
    await expect(oos.settings_put(oos.SettingsBody(escalate_after=0), sa), 400, "escalate-after must be 1–30")
    await expect(oos.daily_preview(ravi), 403, "preview: super admin only")



async def run_r4():
    print("-- sections, tasks, emails --")
    sa = await ctx("sa", "superadmin")
    await oos.settings_put(oos.SettingsBody(mode="live", notify=True), sa)
    MAILS.clear()
    await db.oos_notices.delete_many({})
    # Priya: sees only Proposal + Review, can update Review; nothing else.
    await oos.access_put("e3", oos.AccessBody(sections={"proposal": "view", "review": "update"}, notify="now"), sa)
    check(MAILS and MAILS[-1][0] == "priya@x" and "access changed" in MAILS[-1][1], "access change emailed (super admin chose: now)")
    priya = await ctx("u3")
    t = await oos.titles_create(oos.TitleBody(title="Section test"), sa)
    await db.oos_titles.update_one({"id": t["id"]}, {"$set": {"current": "design", "stages.proposal.status": "done", "stages.design.status": "active",
                                                              "stages.design.assignee_id": "e1", "stages.design.due": "2026-11-01"}})
    rows = await oos.titles_list("active", priya)
    me_row = next(r for r in rows if r["id"] == t["id"])
    check(me_row["assignee"] == "" and me_row["due"] is None, "Pipeline: title at a Hidden stage shows no who / when")
    tt = (await oos.titles_get(t["id"], priya))["title"]
    check(tt["stages"]["design"] == {"status": "active", "restricted": True} and "fields" in tt["stages"]["review"], "title page: Design restricted, Review visible")
    check(tt["gate"] == {}, "no checklist / gate shown for a Hidden current stage")
    alltasks = await oos._task_rows(sa, "all")
    check(any(r["id"] == t["id"] for r in alltasks["tasks"]), "super admin sees the Design task")
    await expect(oos.stage_patch(t["id"], "design", oos.StagePatch(checks=[0]), priya), 403, "can't update a Hidden stage")
    await expect(oos.titles_create(oos.TitleBody(title="Nope"), priya), 403, "Proposal view only → can't start titles")
    await expect(oos.reports(priya), 403, "no Reports section → no reports")

    print("-- tasks made by people --")
    ravi = await ctx("u1")
    await expect(oos.todo_create(oos.TodoBody(what="Call printer", assignee_id="e3"), ravi), 403, "no Create tasks access → can't create")
    await oos.access_put("e2", oos.AccessBody(sections={"management": "update", "create_tasks": "update", "sales": "update"}, notify="none"), sa)
    pankaj = await ctx("u2")
    MAILS.clear()
    d = await oos.todo_create(oos.TodoBody(what="Chase the ISBN agency", assignee_id="e3", due="2026-11-30", priority="urgent"), pankaj)
    check(MAILS and MAILS[-1][0] == "priya@x" and "URGENT" in MAILS[-1][1], "urgent task: emailed straight away")
    MAILS.clear()
    d2 = await oos.todo_create(oos.TodoBody(what="Update the catalogue sheet", assignee_id="e3", due="2026-12-20", notify="digest"), pankaj)
    check(MAILS == [] and await db.oos_notices.find_one({"to": "e3", "when": "digest", "sent_at": None}), "normal task: queued for the 10 am mail")
    await oos.todo_create(oos.TodoBody(what="No email for this", assignee_id="e3", due="2026-12-20", notify="none"), pankaj)
    check(MAILS == [], "“Don't email” respected")
    await expect(oos.todo_create(oos.TodoBody(what="x", assignee_id="e3"), pankaj), 400, "needs a real description")
    await expect(oos.todo_create(oos.TodoBody(what="For a leaver", assignee_id="e4"), pankaj), 403, "can't assign to someone who left")
    mine = await oos._task_rows(priya, "mine")
    ids = [r["id"] for r in mine["tasks"]]
    check(d["id"] in ids and d2["id"] in ids and mine["tasks"][0]["id"] == d["id"], "tasks on Priya's My tasks, overdue urgent first")
    await expect(oos.todo_patch(d["id"], oos.TodoPatch(what="Changed by assignee"), priya), 403, "assignee can't rewrite the task")
    await expect(oos.todo_get(d["id"], ravi), 403, "others can't see someone's task")
    MAILS.clear()
    await oos.todo_done(d["id"], priya)
    check(MAILS == [] and await db.oos_notices.find_one({"to": "e2", "subject": {"$regex": "done"}}), "done → creator told in the 10 am mail")
    await expect(oos.todo_done(d["id"], priya), 409, "can't finish twice")
    await expect(oos.todo_delete(d2["id"], pankaj), 403, "only super admin deletes")

    print("-- 10 am mail with updates --")
    await db.integrations.update_one({"key": "oos_settings"}, {"$set": {"last_daily": None}})
    pv = await oos.daily_preview(sa)
    pr = next(x for x in pv["digest"] if x["email"] == "priya@x")
    check(any("Update the catalogue sheet" in u for u in pr["updates"]), "preview shows queued updates per person")
    MAILS.clear()
    await oos.daily()
    check(any(m[0] == "priya@x" for m in MAILS) and any(m[0] == "pankaj@x" for m in MAILS), "10 am mail sent with tasks and updates")
    check(await db.oos_notices.find_one({"when": "digest", "sent_at": None, "to": {"$in": ["e2", "e3"]}}) is None, "queued updates marked sent (not repeated)")
    await oos.settings_put(oos.SettingsBody(notify=False), sa)
    pankaj = await ctx("u2")   # a new request reads the new setting
    MAILS.clear()
    await oos.todo_create(oos.TodoBody(what="Emails switched off", assignee_id="e3", due="2026-12-20", priority="urgent"), pankaj)
    check(MAILS == [], "Settings → emails off: nothing sent")

asyncio.run(run())
asyncio.run(run_r2())
asyncio.run(run_r3())


async def run_fix():
    print("-- fixes: hidden doesn't use up the day; super admin employees get emails --")
    sa = await ctx("sa", "superadmin")
    await db.integrations.update_one({"key": "oos_settings"}, {"$set": {"mode": "hidden", "last_daily": None, "notify": True}})
    check((await oos.daily()).get("skipped") == "hidden", "hidden: skipped")
    s = await oos._settings()
    check(s["last_daily"] is None, "…and today's run is NOT used up")
    await db.integrations.update_one({"key": "oos_settings"}, {"$set": {"mode": "trial", "testers": ["e3"]}})
    MAILS.clear()
    r = await oos.daily()
    check(r.get("skipped") is None, "switched to Trial later the same day: today's mail still goes")
    # Pankaj's login becomes a super admin; he has no OOS access and isn't a tester.
    await db.users.insert_one({"id": "u2", "role": "superadmin", "email": "u2@x"})
    await oos.access_put("e2", oos.AccessBody(sections={}, notify="none"), sa)
    priya = await ctx("u3")
    await db.oos_access.update_one({"employee_id": "e3"}, {"$set": {"sections": {"proposal": "view"}}})
    MAILS.clear()
    await db.oos_notices.delete_many({})
    await oos._notify(priya, "e2", "OOS: done — x", "Priya finished x.", "/oos", "now")
    check(MAILS and MAILS[-1][0] == "pankaj@x", "an employee whose login is a super admin gets OOS emails without OOS access")
    MAILS.clear()
    await oos._notify(priya, "e1", "OOS: x", "x", "/oos", "now")
    check(MAILS == [], "a non-tester without super admin login still gets nothing in Trial")

asyncio.run(run_r4())
asyncio.run(run_fix())


async def run_ops():
    print("-- operations tasks: any employee, any topic --")
    PEOPLE["e5"] = {"id": "e5", "name": "Mohan", "status": "active", "user_id": "u5", "work_email": "mohan@x"}
    sa = await ctx("sa", "superadmin")
    await db.integrations.update_one({"key": "oos_settings"}, {"$set": {"mode": "trial", "testers": ["e3"], "notify": True}})
    mohan = await ctx("u5")
    check(mohan.member and await oos.titles_list("active", mohan) == [], "Mohan (no access) can open OOS but sees no pipeline")
    MAILS.clear()
    await oos._notify(sa, "e5", "x", "x", "/oos", "now")
    check(MAILS == [], "…and gets no OOS emails in Trial until he has a task")
    await expect(oos.todo_create(oos.TodoBody(what="Count the stock in rack B", assignee_id="e5", category="books-and-stuff"), sa), 400, "unknown category refused")
    MAILS.clear()
    d = await oos.todo_create(oos.TodoBody(what="Count the stock in rack B", category="warehouse", assignee_id="e5", due="2026-12-20", notify="now"), sa)
    check(d["category"] == "warehouse" and MAILS and MAILS[-1][0] == "mohan@x", "task for anyone (no access, not a tester): created and emailed")
    mohan = await ctx("u5")
    check(mohan.member, "…and now he can open OOS, in Trial too")
    rows = (await oos._task_rows(mohan, "mine"))["tasks"]
    check([r["id"] for r in rows] == [d["id"]] and rows[0]["stage_label"] == "Task · Warehouse and dispatch", "he sees his task, labelled by topic")
    check(await oos.titles_list("active", mohan) == [], "…but no book pipeline")
    any_title = (await db.oos_titles.find({"deleted": {"$ne": True}}).to_list(1))[0]
    await expect(oos.titles_get(any_title["id"], mohan), 403, "…and can't open books")
    await expect(oos.reports(mohan), 403, "…or reports")
    await oos.todo_done(d["id"], mohan)
    check((await db.oos_todos.find_one({"id": d["id"]}))["status"] == "done", "he can finish it")
    await db.integrations.update_one({"key": "oos_settings"}, {"$set": {"mode": "hidden"}})
    check(not (await ctx("u5")).member, "Hidden mode: back to super admins only")
    await db.integrations.update_one({"key": "oos_settings"}, {"$set": {"mode": "trial"}})

asyncio.run(run_ops())


async def run_deadlines():
    print("-- deadlines: working days, reasons, warning, escalation cadence, more time, late history --")
    cal = ({"2026-12-25"}, {"weekdays": [6], "saturdays": [2, 4]})
    check(core.add_working(date(2026, 12, 24), 3, cal) == "2026-12-30", "3 working days from Thu 24 Dec skips Christmas, 4th Sat, Sunday → Wed 30")
    check(core.late_days("2026-12-24", date(2026, 12, 28), cal) == 1 and core.late_days("2026-12-24", date(2026, 12, 28)) == 4,
          "days late: 1 working day (4 calendar days)")
    check(core.next_working(date(2026, 12, 24), cal) == date(2026, 12, 28), "next working day after Thu 24 Dec is Mon 28")
    check(core.escalate_now(None, date(2026, 12, 10), 3) and not core.escalate_now({"last_on": "2026-12-09"}, date(2026, 12, 10), 3)
          and core.escalate_now({"last_on": "2026-12-07"}, date(2026, 12, 10), 3) and not core.escalate_now({"last_on": "2026-12-01"}, date(2026, 12, 10), 0),
          "escalate once, then every 3 days; 0 = once only")
    rows = [{"kind": "todo", "id": "x", "title": "X", "stage_label": "Task", "assignee_id": "a", "due": "2026-12-11", "urgency": "week"}]
    dg = core.digests(rows, {"a": {"id": "a"}}, lambda p: True, soon=date(2026, 12, 11))
    check(dg["a"][0]["tomorrow"] is True, "early warning: due on the next working day is in today's mail")

    sa = await ctx("sa", "superadmin")
    await db.integrations.update_one({"key": "oos_settings"}, {"$set": {"mode": "live", "notify": True, "working_days": True}})
    await db.integrations.update_one({"key": "hr_settings"}, {"$set": {"key": "hr_settings", "weekly_off": {"weekdays": [6], "saturdays": []}}}, upsert=True)
    await oos.access_put("e2", oos.AccessBody(sections={"management": "update", "create_tasks": "update"}), sa)
    pankaj, priya = await ctx("u2"), await ctx("u3")
    await expect(oos.todo_create(oos.TodoBody(what="No date given", category="other", assignee_id="e3"), pankaj), 400, "every task needs a due date")
    d = await oos.todo_create(oos.TodoBody(what="Send GST returns", category="accounts", assignee_id="e3", due="2026-12-10"), pankaj)
    await expect(oos.todo_patch(d["id"], oos.TodoPatch(due="2026-12-12"), pankaj), 400, "moving a due date needs a reason")
    await oos.todo_patch(d["id"], oos.TodoPatch(due="2026-12-12", reason="CA is on leave"), pankaj)
    dd = await db.oos_todos.find_one({"id": d["id"]})
    check(dd["due_history"][-1]["reason"] == "CA is on leave" and dd["due_history"][-1]["from"] == "2026-12-10", "date move recorded with reason")

    print("-- asking for more time --")
    # Days from today: the rule refuses past dates, and the fixed December dates used here expired on 21 Dec 2026.
    D = lambda n: (date.today() + timedelta(days=n)).isoformat()  # noqa: E731
    await db.oos_todos.update_one({"id": d["id"]}, {"$set": {"due": D(2)}})
    await expect(oos.extension_request(oos.ExtensionBody(kind="todo", ref_id=d["id"], new_due=D(8), reason="Waiting"), pankaj), 403,
                 "only the person it's for can ask")
    await expect(oos.extension_request(oos.ExtensionBody(kind="todo", ref_id=d["id"], new_due=D(1), reason="Waiting on bank"), priya), 400,
                 "must be later than the current due date")
    MAILS.clear()
    e = await oos.extension_request(oos.ExtensionBody(kind="todo", ref_id=d["id"], new_due=D(8), reason="Waiting on bank statements"), priya)
    check("e2" in e["approvers"] and "e3" not in e["approvers"], "approvers: her manager / the task's creator / Management — not herself")
    check(any(m[0] == "pankaj@x" and "more time" in m[1] for m in MAILS), "approvers emailed straight away")
    await expect(oos.extension_request(oos.ExtensionBody(kind="todo", ref_id=d["id"], new_due=D(9), reason="Again"), priya), 409,
                 "one open request at a time")
    lst = await oos.extension_list(pankaj)
    check([x["id"] for x in lst["to_decide"]] == [e["id"]], "shows on the approver's My tasks")
    await expect(oos.extension_decide(e["id"], oos.DecideBody(approve=True), priya), 403, "can't approve your own request")
    MAILS.clear()
    await oos.extension_decide(e["id"], oos.DecideBody(approve=True, note="OK, but no later"), pankaj)
    dd = await db.oos_todos.find_one({"id": d["id"]})
    check(dd["due"] == D(8) and "approved" in dd["due_history"][-1]["reason"], "approved: new due date, recorded with the reason")
    check(any(m[0] == "priya@x" and "approved" in m[1] for m in MAILS), "she's told straight away")
    await expect(oos.extension_decide(e["id"], oos.DecideBody(approve=False), pankaj), 409, "can't decide twice")
    e2 = await oos.extension_request(oos.ExtensionBody(kind="todo", ref_id=d["id"], new_due=D(19), reason="Bank holiday"), priya)
    await oos.extension_decide(e2["id"], oos.DecideBody(approve=False, note="Needed for the audit"), pankaj)
    check((await db.oos_todos.find_one({"id": d["id"]}))["due"] == D(8), "refused: the date stays")

    print("-- late history and on-time rate --")
    await db.oos_todos.update_one({"id": d["id"]}, {"$set": {"due": "2026-11-02"}})
    await oos.todo_done(d["id"], priya)
    late = (await db.oos_todos.find_one({"id": d["id"]}))["late_days"]
    check(late > 0, f"finished late is recorded ({late} working days)")
    d3 = await oos.todo_create(oos.TodoBody(what="Book the hall", category="events", assignee_id="e3", due="2099-01-01"), pankaj)
    await oos.todo_done(d3["id"], priya)
    rep = await oos.reports(sa)
    pr = next(p for p in rep["people"] if p["id"] == "e3")
    check(pr["on_time"]["done"] >= 2 and pr["on_time"]["on_time"] >= 1 and pr["on_time"]["rate"] < 100, "Reports: on-time rate per person")
    check(all("moves" in st and "on_time" in st for st in rep["stages"]), "Reports: date moves and on-time rate per stage")

    print("-- escalation cadence --")
    late_t = await oos.todo_create(oos.TodoBody(what="Overdue thing", category="other", assignee_id="e3", due="2026-11-01"), pankaj)
    await db.oos_escalations.delete_many({})
    await db.integrations.update_one({"key": "oos_settings"}, {"$set": {"last_daily": None, "escalate": True, "escalate_after": 1, "escalate_repeat": 3}})
    MAILS.clear()
    await oos.daily()
    first = [m for m in MAILS if "late in your team" in m[1]]
    check(first, "first day over the limit: escalated")
    await db.integrations.update_one({"key": "oos_settings"}, {"$set": {"last_daily": None}})
    MAILS.clear()
    await oos.daily()
    check(not [m for m in MAILS if "late in your team" in m[1]], "next morning: not escalated again (every 3 days)")
    await db.oos_escalations.update_many({}, {"$set": {"last_on": "2000-01-01"}})
    await db.integrations.update_one({"key": "oos_settings"}, {"$set": {"last_daily": None}})
    MAILS.clear()
    await oos.daily()
    check([m for m in MAILS if "late in your team" in m[1]], "3+ days later: reminded again")
    await oos.todo_done(late_t["id"], priya)

asyncio.run(run_deadlines())
print(f"\n{failed} FAILED" if failed else "\nALL PASSED")
sys.exit(1 if failed else 0)
