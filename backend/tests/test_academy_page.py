"""Academy page v2 (academy_page_core + academy_page.py), Dec 2026.
Fake DB; workshops / audit are stubs. Run: python backend/tests/test_academy_page.py"""
import asyncio
import copy
import os
import sys
import types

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


class BaseModel:
    def __init__(self, **k):
        for c in reversed(type(self).__mro__):
            for kk, v in c.__dict__.items():
                if not kk.startswith("_") and not callable(v):
                    setattr(self, kk, v)
        self.__dict__.update(k)


def _mod(name, **attrs):
    m = types.ModuleType(name)
    m.__dict__.update(attrs)
    sys.modules[name] = m


db, AUD = DB(), []


async def _audit(db_, action, **k):
    AUD.append(action)


async def _release(wid):
    return 0


_mod("fastapi", APIRouter=_Router, HTTPException=HTTPException, Depends=lambda *a, **k: None)
_mod("pydantic", BaseModel=BaseModel)
_mod("audit", audit_log=_audit)
_mod("extensions", db=db, require_admin=None, require_superadmin=None)
_mod("workshops", release_expired=_release, public_view=lambda ws, preview=False, drafts=False: {"id": ws["id"], "title": ws["title"], "preview": preview})
import academy_page_core as core  # noqa: E402
import academy_page as ap  # noqa: E402

print("-- rules --")
d = core.default_page()
check(d[0]["type"] == "intro" and len(d) == 12 and core.clean_page(copy.deepcopy(d))[1] is None, "default page = the approved v2 design (12 sections), valid")
check([b["nav"] for b in d if b["nav"]] == ["Why DPDP", "What you'll learn", "Who should join", "What you get", "Certificate", "Agenda", "FAQ"], "sticky menu labels as designed")
why_b = next(b for b in d if b["nav"] == "Why DPDP"); learn = next(b for b in d if b["nav"] == "What you'll learn")
check(why_b["rows"] == [] and why_b["now_title"] == "Why now" and learn["type"] == "comparison" and len(learn["rows"]) == 6
      and learn["before_label"] == "Before the workshop" and not learn["now_title"],
      "DPDP before/after table removed (Why now box kept); What you'll learn = 6-row Before/After the workshop table")
check(not any(b["type"] in ("seats", "addons") for b in d) and next(b for b in d if b["type"] == "carousel")["id"] == "offer", "no seat-prices / books sections; anchors for the buttons")
car = next(b for b in d if b["type"] == "carousel")
txt_all = str(d).lower()
check([x["tab"] for x in car["slides"]] == ["Our mission", "Why learn with us", "Live workshops"] and "certification" not in txt_all and "online course" not in txt_all and "e-learning" not in txt_all,
      "no certification tracks / online courses anywhere (not offered yet)")
for bad in ("javascript:alert(1)", "data:text/html,x", "//evil.com", "http://plain.com", "JAVASCRIPT:alert(1)", " #a b"):
    check(core.clean_link(bad) == "", f"link refused: {bad}")
for good in ("register", "waitlist", "#workshop", "/books?category=law", "https://www.oakbridge.in/x"):
    check(core.clean_link(good) == good, f"link kept: {good}")
check(core.clean_image("/api/files/oakbridge/media/a.png") and core.clean_image("https://cdn.x.com/a.jpg") and not core.clean_image("javascript:x") and not core.clean_image("/etc/passwd"), "images: our uploads or https only")
blocks, why = core.clean_page([{"type": "text", "title": "A"}, {"type": "intro", "on": False, "title": "Hi"}])
check(why is None and blocks[0]["type"] == "intro" and blocks[0]["on"] is True, "intro forced first and always shown")
check(core.clean_page([{"type": "text"}])[1] and "intro" in core.clean_page([{"type": "text"}])[1], "intro can't be deleted")
check("Only one" in core.clean_page([{"type": "intro"}, {"type": "workshop"}, {"type": "workshop"}])[1], "one workshop card at most")
check(core.clean_page([{"type": "intro"}, {"type": "evil"}])[1] == "Unknown section type.", "unknown section type refused")
check(core.clean_page([{"type": "intro"}] + [{"type": "text"}] * 40)[1], "40-section cap")
b, _ = core.clean_page([{"type": "intro"}, {"type": "list", "style": "weird", "items": [{"title": "x" * 900, "evil": 1}] * 50, "on": False}])
lst = b[1]
check(lst["style"] == "numbered" and len(lst["items"]) == 30 and len(lst["items"][0]["title"]) == 200 and "evil" not in lst["items"][0] and lst["on"] is False,
      "fields cleaned: bad select -> default, items capped, text capped, unknown keys dropped, hidden kept")
b, _ = core.clean_page([{"type": "intro", "id": "x"}, {"type": "text", "id": "x"}, {"type": "text", "id": "<script>"}])
check(len({x["id"] for x in b}) == 3 and all(x["id"].isalnum() or "_" in x["id"] or "-" in x["id"] for x in b), "ids unique and safe (anchors)")
txt = core.page_text([{"type": "text", "on": True, "title": "Visible words", "new_field_added_later": "Brand new wording"},
                      {"type": "text", "on": False, "title": "Hidden words"}])
check("Visible words" in txt and "Brand new wording" in txt and "Hidden words" not in txt, "Asterisk text: shown sections incl. new fields, never hidden ones")


async def main():
    SA = {"email": "boss@oakbridge.in", "role": "superadmin"}
    print("-- routes --")
    check((await ap.public_page()) == {"page": None}, "nothing public until published")
    g = await ap.adm_get()
    check(g["unsaved"] and len(g["blocks"]) == 12, "admin sees the default before the first save")
    try:
        await ap.adm_publish(ap.PublishIn(on=True), user=SA)
        check(False, "can't publish an unsaved page")
    except HTTPException:
        check(True, "can't publish an unsaved page")
    blocks = g["blocks"]
    blocks[3]["on"] = False                                   # hide Why DPDP
    hidden_id = blocks[3]["id"]
    blocks.insert(2, {"type": "quote", "text": "Learning that sticks.", "by": "Faculty"})
    blocks[1], blocks[2] = blocks[2], blocks[1]               # reorder
    r = await ap.adm_save(ap.SaveIn(blocks=blocks, strip_on=False), user=SA)
    check([x["type"] for x in r["blocks"]][:3] == ["intro", "quote", "carousel"] and r["strip_on"] is False and "ACADEMY_PAGE_SAVED" in AUD, "save: order, new section, settings, audited")
    await ap.adm_publish(ap.PublishIn(on=True), user=SA)
    pub = await ap.public_page()
    check(pub["page"] and not any(x["id"] == hidden_id for x in pub["page"]["blocks"]) and pub["workshop"] is None, "public: hidden sections left out; no workshop live -> none")
    await db.workshops.insert_one({"id": "w1", "title": "DPDP", "published": False, "date": "2027-02-05", "created_at": "2026-12-01"})
    pv = await ap.adm_preview()
    check(pv["workshop"]["id"] == "w1" and pv["workshop"]["preview"] is True and any(x["type"] == "quote" for x in pv["page"]["blocks"]), "preview: draft + the hidden workshop")
    check((await ap.public_page())["workshop"] is None, "public never shows a hidden workshop")
    await db.workshops.insert_one({"id": "w0", "title": "Old draft", "published": False, "date": "2027-02-05", "created_at": "2026-12-20"})
    await db.workshops.update_one({"id": "w1"}, {"$set": {"updated_at": "2026-12-18T10:00:00"}})
    check((await ap.adm_preview())["workshop"]["id"] == "w1", "preview: the most recently EDITED workshop, not the newest-created draft")
    check((await ap.adm_preview(ws="w0"))["workshop"]["id"] == "w0", "preview ?ws=<id>: exactly the workshop being edited")
    try:
        await ap.adm_save(ap.SaveIn(blocks=[{"type": "text"}]), user=SA)
        check(False, "save refuses a page without the intro")
    except HTTPException as e:
        check(e.status_code == 400, "save refuses a page without the intro")
    g1 = await ap.adm_get()
    await ap.adm_save(ap.SaveIn(blocks=g1["blocks"], strip_on=False, base_updated_at=g1["updated_at"]), user=SA)   # tab A saves
    try:
        await ap.adm_save(ap.SaveIn(blocks=g1["blocks"], strip_on=True, base_updated_at=g1["updated_at"]), user=SA)  # tab B, stale
        check(False, "a stale editor can't overwrite a newer save")
    except HTTPException as e:
        check(e.status_code == 409 and "Reload" in str(e.detail), "a stale editor can't overwrite a newer save (409, asks to reload)")
    r = await ap.adm_reset(user=SA)
    check(len(r["blocks"]) == 12 and r["published"] is True, "reset: back to the default, stays published")
    sch = await ap.adm_schema()
    check(sch["types"]["intro"]["locked"] and any(f["kind"] == "list" and f["item"] for f in sch["types"]["carousel"]["fields"]), "schema for the editor (locked intro, nested slide fields)")
    src = open(os.path.join(os.path.dirname(HERE), "academy_page.py")).read()
    check("async def adm_publish(body: PublishIn, user: dict = Depends(require_superadmin))" in src and "async def adm_reset(user: dict = Depends(require_superadmin))" in src,
          "publish + reset are super-admin only")
    rb = open(os.path.join(os.path.dirname(HERE), "rbac.py")).read()
    check('"workshops": {"workshops", "academy-page", "academy-insights"}' in rb, "RBAC: Academy workshops section covers the page editor")


asyncio.run(main())
print(f"\n{failed} FAILED" if failed else "\nALL PASSED")
sys.exit(1 if failed else 0)
