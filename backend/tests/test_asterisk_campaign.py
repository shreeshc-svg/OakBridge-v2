"""Asterisk for Admin → "create a campaign" (assistant_campaign.py), Dec 2026.

* "create a campaign …" opens the steps without the model; look-ups don't;
* a ticked SEGMENT now reaches its members (it used to reach nobody: the
  campaign filter only matched contacts' static `lists`), and a left-out
  segment removes them;
* the quote explains every drop (duplicates, left out, no consent, stopped,
  address quality) and ends on the same total as the campaign filter;
* only real list ids; a DRAFT is created, nothing is sent; the model's draft
  is cut to size and its absence is fine.

marketing.py needs the whole app, so its audience functions are pulled out
with ast and run against the fake DB.
Run: python backend/tests/test_asterisk_campaign.py
"""
import ast
import asyncio
import os
import re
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
                    setattr(self, kk, list(v) if isinstance(v, list) else v)
        self.__dict__.update(k)


def _mod(name, **attrs):
    m = types.ModuleType(name)
    m.__dict__.update(attrs)
    sys.modules[name] = m
    return m


db, AUD, LLM = DB(), [], {"text": "", "fail": False, "seen": []}


async def _audit(db_, action, **k):
    AUD.append((action, k.get("meta")))


async def _chat(system, messages, temperature=0.4):
    LLM["seen"].append(messages)
    if LLM["fail"]:
        raise RuntimeError("provider down")
    return LLM["text"]

_mod("fastapi", APIRouter=_Router, HTTPException=HTTPException, Depends=lambda *a, **k: None)
_mod("pydantic", BaseModel=BaseModel)
_mod("audit", audit_log=_audit)
_mod("extensions", db=db, require_admin=None, require_superadmin=None)
_mod("llm", chat=_chat)

import marketing_core as mcore  # noqa: E402

src = open(os.path.join(os.path.dirname(HERE), "marketing.py"), encoding="utf-8").read()
want = {"audience_core", "_rule_parts", "audience_filter"}
fns = [n for n in ast.parse(src).body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in want]
check({f.name for f in fns} == want, "marketing audience functions found")
mk = _mod("marketing", core=mcore, db=db)


async def _rule_emails(r):
    return None


async def _noop(*a, **k):
    return None


async def _settings():
    return {"usd_inr": 88, "wa_rate_marketing": 0.96}


async def _quote(c):
    flt = await mk.audience_filter(c)
    total = await db.mk_contacts.count_documents(flt)
    if c["channel"] == "whatsapp":
        return {"total": total, "by_status": {}, "estimated_cost_inr": round(total * 0.96 * 1.18, 2)}
    return {"total": total, "by_status": {}, "estimated_cost_inr": round(total / 1000 * 0.10 * 88, 2),
            "needs_check": 0, "check_cost_inr": 0, "checks_left": 0, "ses_on": False}


async def _ses():
    return {"per_check_inr": 0.88}


async def _lists():
    return [{**x, "count": 0} for x in await db.mk_lists.find({}, {"_id": 0}).to_list(100)]


async def _templates():
    return {"templates": [{"id": "starter:x", "name": "Starter"}]}


async def _template(tid):
    if tid != "starter:x":
        raise HTTPException(404, "Template not found")
    return {"blocks": [{"type": "heading", "text": "Hi"}], "subject": "T subj", "preheader": ""}

mk.__dict__.update(_rule_emails=_rule_emails, heal_proven=_noop, get_settings=_settings, audience_quote=_quote, ses_usage=_ses,
                   adm_lists=_lists, adm_templates=_templates, _template=_template, _clean_blocks=lambda b: list(b))
exec(compile(ast.Module(body=fns, type_ignores=[]), "<marketing>", "exec"), mk.__dict__)

import admin_assistant_core as acore  # noqa: E402
import assistant_campaign as ac  # noqa: E402

print("-- asking --")
for m in ("Create a campaign for the DPDP workshop", "make an email campaign about new releases", "new campaign", "set up a WhatsApp campaign"):
    check(acore.wants_campaign(m), f"opens the steps: {m!r}")
for m in ("how many campaigns were sent this week", "show campaigns for MSME", "send the campaign", "orders from Suresh"):
    check(not acore.wants_campaign(m), f"stays a look-up: {m!r}")


def C(i, lists, consent="subscribed", status="valid", **k):
    return {"id": i, "email": f"{i}@x.com", "email_norm": f"{i}@x.com", "lists": lists, "email_consent": {"status": consent},
            "email_status": status, "suppressed": "", "source": k.pop("source", "import"), **k}


async def run():
    await db.mk_lists.insert_one({"id": "A", "name": "Boutique Law Firms", "kind": "static"})
    await db.mk_lists.insert_one({"id": "B", "name": "MSME", "kind": "static"})
    await db.mk_lists.insert_one({"id": "X", "name": "Exhibitors", "kind": "static"})
    await db.mk_lists.insert_one({"id": "S", "name": "From the website", "kind": "segment", "rules": [{"type": "source", "value": "web"}]})
    for c in [C("a1", ["A"]), C("a2", ["A", "B"]), C("b1", ["B"]), C("b2", ["B"], consent="none"),
              C("b3", ["B"], suppressed="bounced"), C("b4", ["B"], status="risky"), C("x1", ["A", "X"]),
              C("w1", [], source="web"), C("w2", ["A"], source="web"), C("w3", [], source="web", status="verified")]:
        await db.mk_contacts.insert_one(c)

    print("-- segments in a campaign --")
    f = await mk.audience_filter({"channel": "email", "audience": {"list_ids": ["S"], "statuses": ["verified", "valid"]}})
    who = sorted(d["id"] for d in await db.mk_contacts.find(f, {"_id": 0}).to_list(100))
    check(who == ["w1", "w2", "w3"], f"a ticked segment reaches its members ({who})")
    f = await mk.audience_filter({"channel": "email", "audience": {"list_ids": ["A"], "exclude_list_ids": ["S", "X"]}})
    who = sorted(d["id"] for d in await db.mk_contacts.find(f, {"_id": 0}).to_list(100))
    check(who == ["a1", "a2"], f"left-out segment and list remove their members ({who})")

    print("-- quote --")
    q = await ac.quote(ac.AudienceIn(channel="email", list_ids=["A", "B", "S"], exclude_list_ids=["X"], statuses=["verified", "valid"]), user={})
    s = q["steps"]
    # A: a1 a2 x1 w2 (4) · B: a2 b1 b2 b3 b4 (5) · S: w1 w2 w3 (3) = 12; distinct 10 → 2 dupes;
    # X leaves out x1 → 9; b2 no consent → 8; b3 bounced → 7; b4 risky not ticked → 6.
    check(s == {"in_lists": 12, "duplicates": 2, "left_out": 1, "no_consent": 1, "stopped": 1, "not_ticked": 1},
          f"every drop explained ({s})")
    check(q["total"] == 6 and q["total"] == s["in_lists"] - sum(v for k, v in s.items() if k != "in_lists"),
          f"the steps add up to the campaign's own total ({q['total']})")
    check(q["estimated_cost_inr"] == round(6 / 1000 * 0.10 * 88, 2) and q["per_check_inr"] == 0.88, "email price")
    qw = await ac.quote(ac.AudienceIn(channel="whatsapp", list_ids=["A"]), user={})
    check(qw["total"] == 0 and qw["steps"]["no_consent"] == 4 and "wa_rate" in qw, "WhatsApp needs WhatsApp consent and a number")
    for bad, why in ((ac.AudienceIn(list_ids=[]), "Tick at least"), (ac.AudienceIn(list_ids=["NOPE"]), "no longer exists"),
                     (ac.AudienceIn(channel="sms", list_ids=["A"]), "Email or WhatsApp")):
        try:
            await ac.quote(bad, user={})
            check(False, f"refused: {why}")
        except HTTPException as e:
            check(why in str(e.detail), f"refused: {why}")
    aud = await ac._audience(ac.AudienceIn(list_ids=["A", "A", "B"], exclude_list_ids=["B", "X"]))
    check(aud["list_ids"] == ["A", "B"] and aud["exclude_list_ids"] == ["X"], "duplicates dropped; a list can't be both in and out")

    print("-- drafting --")
    LLM["text"] = 'Here: {"name": "' + "N" * 200 + '", "subject": "DPDP: get ready", "preheader": "5 Feb"}'
    d = await ac.suggest(ac.SuggestIn(channel="email", topic="Create a campaign for the DPDP workshop"), user={})
    check(len(d["name"]) == 80 and d["subject"] == "DPDP: get ready", "model draft cut to size")
    check(all("@" not in str(m) for m in LLM["seen"][-1]), "the model sees only the admin's request — no contact data")
    LLM["fail"] = True
    d = await ac.suggest(ac.SuggestIn(channel="email", topic="Create a campaign for the DPDP workshop"), user={})
    check(d == {"name": "DPDP workshop", "subject": "", "preheader": ""}, f"model down: falls back to the request ({d})")

    print("-- create --")
    sends_before = await db.mk_sends.count_documents({})
    r = await ac.create(ac.CreateIn(channel="email", list_ids=["A", "S"], statuses=["valid"], name=" DPDP  push ", subject="S",
                                    template_id="starter:x"), user={"email": "boss@oakbridge.in", "role": "superadmin"})
    c = await db.mk_campaigns.find_one({"id": r["id"]}, {"_id": 0})
    check(c["status"] == "draft" and c["created_via"] == "asterisk" and c["name"] == "DPDP push", "a draft, named, marked as from Asterisk")
    check(c["audience"]["list_ids"] == ["A", "S"] and c["audience"]["statuses"] == ["valid"], "the ticked audience is stored")
    check(c["blocks"] == [{"type": "heading", "text": "Hi"}] and c["subject"] == "S", "template content copied; typed subject wins")
    check(await db.mk_sends.count_documents({}) == sends_before and not any(a == "MARKETING_CAMPAIGN_SENT" for a, _ in AUD),
          "nothing sent")
    check(any(a == "MARKETING_CAMPAIGN_CREATED" and m["via"] == "asterisk" for a, m in AUD), "audit-logged")
    try:
        await ac.create(ac.CreateIn(list_ids=["A"], name="  "), user={})
        check(False, "needs a name")
    except HTTPException:
        check(True, "needs a name")
    w = await ac.create(ac.CreateIn(channel="whatsapp", list_ids=["A"], name="WA", subject="ignored", template_id="starter:x"), user={})
    cw = await db.mk_campaigns.find_one({"id": w["id"]}, {"_id": 0})
    check(cw["subject"] == "" and cw["blocks"] == [] and "statuses" not in cw["audience"], "WhatsApp draft: no subject, no email content")

asyncio.run(run())
print()
if failed:
    print(f"{failed} check(s) failed")
    sys.exit(1)
print("ALL PASSED")
