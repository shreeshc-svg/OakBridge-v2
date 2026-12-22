"""Mail-security scanner clicks (21 Dec 2026).

Measured live: 75 of 324 campaign "clicks" came 3–8 s after sending (Safe
Links / Proofpoint / Mimecast open every link on arrival). They inflated
"Links clicked" (12 for the DPDP mail while 1 person opened registration),
marked opens, and on a re-confirm email would have counted as a "yes".

* SCANNER_SECS is 60 (15 let through scanners clicking 15–40 s after sending), and
  a burst — 3 clicks in 10 s, or 2 different links in 3 s — is a machine at any time;
* core.scanner_click: fast / no-browser / known-checker clicks are machines;
* track_click: a scanner click still redirects, but sets no click, no open,
  no consent; a person's click afterwards counts normally;
* adm_clean_scanner_clicks: past scanner clicks stop counting; a later real
  click is kept; the open the scanner implied goes unless the pixel loaded.

Run: python backend/tests/test_scanner_clicks.py
"""
import ast
import asyncio
import os
import re
import sys
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import marketing_core as core  # noqa: E402
from _fakedb import DB  # noqa: E402

failed = 0


def check(cond, label):
    global failed
    print(("ok   " if cond else "FAIL ") + label)
    failed += 0 if cond else 1


CHROME = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
print("-- who is a scanner --")
check(core.scanner_click(CHROME, 4) != "" and core.scanner_click(CHROME, 33) != "", "4 s and 33 s after sending: scanner")
check(core.scanner_click(CHROME, 61) == "", "61 s: judged by the pattern, not the clock")
check(core.scanner_click(CHROME, 600) == "", "10 min later in Chrome: a person")
check(core.scanner_click(CHROME, None) == "", "no send time, real browser: a person")
check(core.scanner_click("", 600) != "", "no user agent: scanner")
for ua in ("python-requests/2.31", "Go-http-client/1.1", "Mozilla/5.0 (compatible; proofpoint)", "Barracuda Sentinel", "curl/8.0"):
    check(core.scanner_click(ua, 900) != "", f"known checker: {ua}")
check(core.scanner_click("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148", 1200) == "",
      "iPhone mail app: a person")

src = open(os.path.join(os.path.dirname(HERE), "marketing.py"), encoding="utf-8").read()
tree = ast.parse(src)
want = {"track_click", "track_open", "_secs_since", "_apply_rejudge", "adm_clean_scanner_clicks"}
fns = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in want]
for f in fns:
    f.decorator_list = []
check({f.name for f in fns} == want, "functions found")
db = DB()
NOW = datetime(2026, 12, 21, 10, 30, tzinfo=timezone.utc)
AUD, REFRESHED, PROVEN = [], [], []


class Redirect:
    def __init__(self, url, status_code=302):
        self.url = url


async def _audit(db_, action, **k):
    AUD.append(action)


async def _refresh(cid):
    REFRESHED.append(cid)


async def _proven(cid):
    PROVEN.append(cid)

ns = {"db": db, "core": core, "re": re, "datetime": datetime, "Optional": __import__("typing").Optional, "RedirectResponse": Redirect,
      "SITE": "https://www.oakbridge.in", "_secret": lambda: "s", "_iso": lambda: NOW.isoformat(), "_now": lambda: NOW,
      "_consent": lambda st, so, by="": {"status": st, "source": so}, "mark_contact_proven": _proven,
      "audit_log": _audit, "refresh_campaign_stats": _refresh, "Depends": lambda *a: None, "require_superadmin": None,
      "DryRunBody": None, "Request": None, "RECONFIRMED": "re-confirmed (campaign click)", "GIF": b"", "Response": lambda **k: None}
core_check = core.check_sig
core.check_sig = lambda *a: True
exec(compile(ast.Module(body=fns, type_ignores=[]), "<m>", "exec"), ns)


class Req:
    def __init__(self, ua):
        self.headers = {"user-agent": ua}


class B:
    def __init__(self, dry):
        self.dry_run = dry


def iso(secs_before_now):
    return (NOW - timedelta(seconds=secs_before_now)).isoformat()


async def run():
    await db.mk_campaigns.insert_one({"id": "K", "links": ["https://www.oakbridge.in/academy/register"], "kind": "reconfirm"})
    await db.mk_contacts.insert_one({"id": "p1", "email_consent": {"status": "none"}, "stats": {"clicked": 0}})
    await db.mk_sends.insert_one({"id": "s1", "campaign_id": "K", "contact_id": "p1", "sent_at": iso(5)})

    print("-- live clicks --")
    r = await ns["track_click"]("s1", 0, "sig", Req(CHROME))
    s1 = await db.mk_sends.find_one({"id": "s1"}, {"_id": 0})
    check("utm_source=email" in r.url and r.url.endswith("&oak_auto=1"), "a scanner is still sent on to the page, marked so the page's own counters skip it")
    check(not s1.get("clicked_at") and not s1.get("opened_at") and s1.get("bot_clicks") == 1, "…but it is not a click or an open")
    c = await db.mk_contacts.find_one({"id": "p1"}, {"_id": 0})
    check(c["email_consent"]["status"] == "none" and not PROVEN, "…and never a re-confirm 'yes'")
    await db.mk_sends.update_one({"id": "s1"}, {"$set": {"sent_at": iso(900)}})
    await ns["track_click"]("s1", 0, "sig", Req(CHROME))
    s1 = await db.mk_sends.find_one({"id": "s1"}, {"_id": 0})
    c = await db.mk_contacts.find_one({"id": "p1"}, {"_id": 0})
    check(s1.get("clicked_at") and c["email_consent"]["status"] == "subscribed", "a person 15 min later counts (and re-confirms)")

    print("-- a burst, minutes after sending --")
    clock = [NOW]
    ns["_iso"] = lambda: clock[0].isoformat()
    await db.mk_campaigns.insert_one({"id": "K2", "kind": "reconfirm", "links": [f"https://www.oakbridge.in/books/{n}" for n in range(4)]})
    await db.mk_contacts.insert_one({"id": "p9", "email_consent": {"status": "none"}, "permission_pending": True, "stats": {"clicked": 0}})
    await db.mk_sends.insert_one({"id": "s9", "campaign_id": "K2", "contact_id": "p9", "sent_at": iso(300)})
    r1 = await ns["track_click"]("s9", 0, "sig", Req(CHROME))
    c9 = await db.mk_contacts.find_one({"id": "p9"}, {"_id": 0})
    check("oak_auto" not in r1.url and c9["email_consent"]["status"] == "subscribed", "the first click alone looks like a person")
    clock[0] = NOW + timedelta(seconds=1)
    r2 = await ns["track_click"]("s9", 1, "sig", Req(CHROME))
    s9 = await db.mk_sends.find_one({"id": "s9"}, {"_id": 0})
    c9 = await db.mk_contacts.find_one({"id": "p9"}, {"_id": 0})
    check(r2.url.endswith("oak_auto=1") and "clicked_at" not in s9 and "opened_at" not in s9 and s9["click_count"] == 0, "a second link 1 s later: both are a machine's")
    check(c9["email_consent"]["status"] == "none" and c9.get("permission_pending") is True, "…and the re-confirm 'yes' is taken back")
    clock[0] = NOW + timedelta(minutes=40)
    await ns["track_click"]("s9", 2, "sig", Req(CHROME))
    s9 = await db.mk_sends.find_one({"id": "s9"}, {"_id": 0})
    check(s9.get("clicked_at") == clock[0].isoformat() and s9["click_count"] == 1, "the person who clicks later counts")
    J = lambda *cl: [bool(x.get("bot")) for x in core.judge_clicks([{"i": i, "at": (NOW + timedelta(seconds=t)).isoformat()} for i, t in cl], NOW.isoformat())]  # noqa: E731
    check(J((0, 600), (0, 601)) == [False, False], "the same link twice (a double tap): a person")
    check(J((0, 600), (1, 606)) == [False, False], "two books opened 6 s apart: a person")
    check(J((0, 600), (0, 604), (0, 608), (1, 900)) == [True, True, True, False], "three clicks in 10 s: a machine; one later: a person")

    print("-- opens --")
    clock[0] = NOW
    await db.mk_sends.insert_one({"id": "o1", "campaign_id": "K", "contact_id": "p1", "sent_at": iso(20)})
    await ns["track_open"]("o1", "sig")
    o1 = await db.mk_sends.find_one({"id": "o1"}, {"_id": 0})
    check("opened_at" not in o1 and o1.get("bot_opens") == 1 and core.likely_person(o1) == (False, False), "pictures loaded 20 s after sending: noted, not an open")
    clock[0] = NOW + timedelta(minutes=5)
    await ns["track_open"]("o1", "sig")
    o1 = await db.mk_sends.find_one({"id": "o1"}, {"_id": 0})
    check(o1.get("opened_at") and o1.get("open_count") == 1 and core.likely_person(o1) == (True, False), "5 min later: an open")
    check(core.likely_person({"sent_at": iso(500), "opened_at": iso(490), "clicked_at": iso(480), "clicks": [{"i": 0, "at": iso(480)}]}) == (False, False), "old records are judged by the new rule in the report")
    ns["_iso"] = lambda: NOW.isoformat()

    print("-- cleaning past clicks --")
    sent = NOW - timedelta(hours=2)
    at = lambda s: (sent + timedelta(seconds=s)).isoformat()  # noqa: E731
    await db.mk_contacts.insert_one({"id": "p2", "stats": {"clicked": 1}})
    await db.mk_contacts.insert_one({"id": "p3", "stats": {"clicked": 1}})
    await db.mk_contacts.insert_one({"id": "p4", "stats": {"clicked": 1}})
    await db.mk_sends.insert_one({"id": "a", "campaign_id": "C", "contact_id": "p2", "sent_at": sent.isoformat(), "clicked_at": at(4),
                                  "opened_at": at(4), "click_count": 2, "clicks": [{"i": 0, "at": at(4)}, {"i": 0, "at": at(4)}]})
    await db.mk_sends.insert_one({"id": "b", "campaign_id": "C", "contact_id": "p3", "sent_at": sent.isoformat(), "clicked_at": at(3),
                                  "opened_at": at(3), "click_count": 2, "clicks": [{"i": 0, "at": at(3)}, {"i": 0, "at": at(700)}]})
    await db.mk_sends.insert_one({"id": "c", "campaign_id": "C", "contact_id": "p4", "sent_at": sent.isoformat(), "clicked_at": at(5),
                                  "opened_at": at(1), "open_count": 1, "click_count": 1, "clicks": [{"i": 0, "at": at(5)}]})
    await db.mk_sends.insert_one({"id": "d", "campaign_id": "D", "contact_id": "p1", "sent_at": sent.isoformat(), "clicked_at": at(600),
                                  "opened_at": at(600), "click_count": 1, "clicks": [{"i": 0, "at": at(600)}]})
    r = await ns["adm_clean_scanner_clicks"](B(True), user={"email": "boss@oakbridge.in"})
    check(r == {"dry_run": True, "sends": 3, "campaigns": 1}, f"dry run counts ({r})")
    check((await db.mk_sends.find_one({"id": "a"}, {"_id": 0})).get("clicked_at"), "dry run changes nothing")
    await ns["adm_clean_scanner_clicks"](B(False), user={"email": "boss@oakbridge.in"})
    a = await db.mk_sends.find_one({"id": "a"}, {"_id": 0})
    b = await db.mk_sends.find_one({"id": "b"}, {"_id": 0})
    c_ = await db.mk_sends.find_one({"id": "c"}, {"_id": 0})
    d = await db.mk_sends.find_one({"id": "d"}, {"_id": 0})
    check("clicked_at" not in a and "opened_at" not in a and a["click_count"] == 0, "scanner-only: no click, no implied open")
    check(b["clicked_at"] == at(700) and b["opened_at"] == at(700) and b["click_count"] == 1, "a later real click is kept")
    check("clicked_at" not in c_ and c_["opened_at"] == at(1), "a real pixel open stays")
    check(d["clicked_at"] == at(600), "a normal click is untouched")
    # (contacts' stats.clicked uses a nested $inc, which the fake DB doesn't do — real MongoDB does)
    check(REFRESHED == ["C"] and AUD[-1] == "MARKETING_SCANNER_CLICKS_CLEANED", "campaign numbers recounted; logged")
    r = await ns["adm_clean_scanner_clicks"](B(False), user={})
    check(r["sends"] == 0, "running again finds nothing")

asyncio.run(run())
core.check_sig = core_check
print()
if failed:
    print(f"{failed} check(s) failed")
    sys.exit(1)
print("ALL PASSED")
