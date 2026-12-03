"""OakBridge Operations System (oos_core + oos.py), Dec 2026.
Core rules directly; the API on the fake DB with the HRM stubbed.
Run: python backend/tests/test_oos.py"""
import asyncio
import os
import sys
import types
from datetime import date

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

T = date(2026, 12, 4)

print("-- core: access and visibility --")
acc = {"areas": {"editorial": "update", "sales": "view"}}
check(core.can(acc, "editorial", "update") and core.can(acc, "sales", "view") and not core.can(acc, "sales", "update"), "levels: update ⊇ view")
check(not core.can(acc, "contracts", "view") and core.can(None, "contracts", "update", superadmin=True), "no access by default; super admin everything")
check(core.clean_areas({"editorial": "update", "hacker": "update", "sales": "admin", "design": "none"}) == {"editorial": "update"}, "unknown areas / levels dropped")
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
    await oos.access_put("e1", oos.AccessBody(areas={"editorial": "update", "production": "update", "catalogue": "update", "warehouse": "update"}), sa)
    await oos.access_put("e2", oos.AccessBody(areas={"management": "update", "contracts": "update", "sales": "update", "fulfilment": "update"}), sa)
    await oos.access_put("e3", oos.AccessBody(areas={"sales": "update"}), sa)
    ravi = await ctx("u1")
    check(not ravi.member, "hidden: an employee with access still can't open OOS")
    await oos.settings_put(oos.SettingsBody(mode="trial", testers=["e1", "e2", "e4"]), sa)
    s = await oos._settings()
    check(s["mode"] == "trial" and s["testers"] == ["e1", "e2"], "trial testers saved (leaver dropped)")
    ravi, pankaj, priya = await ctx("u1"), await ctx("u2"), await ctx("u3")
    check(ravi.member and pankaj.member and not priya.member, "trial: only testers in")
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
    await oos.stage_patch(tid, "review", oos.StagePatch(assignee_id="e1", due="2026-12-01"), ravi)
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
    view_r = (await oos.titles_get(tid, ravi))["title"]["stages"]["agreement"]["fields"]["agreement_file"]
    view_p = (await oos.titles_get(tid, pankaj))["title"]["stages"]["agreement"]["fields"]["agreement_file"]
    check(view_r == {"present": True} and view_p.get("path") == path, "file details hidden from people without Contracts access")
    await expect(oos.agreement_get(tid, ravi), 403, "only Contracts access opens the agreement")
    check((await oos.agreement_get(tid, pankaj))["media_type"] == "application/pdf", "Contracts access opens it")
    await oos.stage_patch(tid, "agreement", oos.StagePatch(fields={"signed_on": "2026-12-03"}), pankaj)
    await oos.stage_done(tid, "agreement", pankaj)
    await expect(oos.stage_patch(tid, "editorial", oos.StagePatch(checks=[0]), pankaj), 403, "contracts person can't tick editorial")
    await oos.access_put("e1", oos.AccessBody(areas={"editorial": "update", "production": "update", "catalogue": "update",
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


asyncio.run(run())
print(f"\n{failed} FAILED" if failed else "\nALL PASSED")
sys.exit(1 if failed else 0)
