"""Enquiry emails (emailer.enquiry_recipients + notify_config.py), Dec 2026.
Submissions, contact messages, job applications and feedback replies also go to
the enquiry people — e.g. bhupendra.y@oakbridge.in — without the order alerts.
Run: python backend/tests/test_enquiry_emails.py"""
import asyncio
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
        self.__dict__.update(k)


def _mod(name, **attrs):
    m = types.ModuleType(name)
    m.__dict__.update(attrs)
    sys.modules[name] = m
    return m


db, AUD = DB(), []


async def _audit(db_, action, **k):
    AUD.append((action, k.get("meta")))

_mod("resend", Emails=types.SimpleNamespace(send=lambda *a, **k: {"id": "x"}), api_key=None)
_mod("fastapi", APIRouter=_Router, HTTPException=HTTPException, Depends=lambda *a, **k: None)
_mod("pydantic", BaseModel=BaseModel)
_mod("audit", audit_log=_audit)
_mod("extensions", db=db, require_admin=None, require_superadmin=None)
os.environ["ADMIN_NOTIFY_EMAIL"] = "info@oakbridge.in, ops@oakbridge.in"
import emailer  # noqa: E402
import notify_config as nc  # noqa: E402

SENT = []


async def _send_email(to, subject, html, **k):
    SENT.append({"to": emailer._recipients(to), "subject": subject, "html": html, "reply_to": k.get("reply_to")})
    return True

emailer.send_email = _send_email


async def main():
    print("-- who gets what --")
    check(await emailer.enquiry_recipients() == ["bhupendra.y@oakbridge.in"], "default: Bhupendra")
    await emailer.send_submission_admin({"working_title": "My Book", "name": "A", "email": "author@x.in"})
    check(SENT[-1]["to"] == ["info@oakbridge.in", "ops@oakbridge.in", "bhupendra.y@oakbridge.in"] and SENT[-1]["reply_to"] == "author@x.in",
          "submission: the admin list + Bhupendra, reply-to the author")
    await emailer.send_contact_admin_alert({"subject": "Bulk order", "name": "B", "email": "b@x.in", "message": "hi"})
    check("bhupendra.y@oakbridge.in" in SENT[-1]["to"] and "info@oakbridge.in" in SENT[-1]["to"], "contact message: admin list + Bhupendra")
    await emailer.send_job_application_admin({"name": "C", "role": "Editor", "email": "c@x.in"})
    check("bhupendra.y@oakbridge.in" in SENT[-1]["to"], "job application: + Bhupendra")
    await emailer.send_feedback_admin({"name": "Asha <b>Rao</b>", "email": "asha@x.in", "rating": 5, "comment": "<script>x</script> Great",
                                       "publish_choice": "anonymous"})
    m = SENT[-1]
    check(m["to"] == ["bhupendra.y@oakbridge.in"] and "★★★★★" in m["subject"] and "<script>" not in m["html"] and "<b>Rao" not in m["html"]
          and "quoted anonymously" in m["html"], "feedback reply: enquiry people ONLY, escaped, shows the sharing choice")
    await emailer.send_admin_paid_order({"order_number": "OAK-1", "total": 100, "items": [], "full_name": "D", "email": "d@x.in"}) \
        if hasattr(emailer, "send_admin_paid_order") else None
    check("bhupendra.y@oakbridge.in" not in SENT[-1]["to"], "paid-order alert: NOT sent to the enquiry people")

    print("-- the setting (super admins) --")
    try:
        await nc.set_emails(nc.EmailsBody(emails=["good@oakbridge.in", "not an email"]), user={"email": "boss@x", "role": "superadmin"})
        check(False, "bad address refused")
    except HTTPException as e:
        check(e.status_code == 400 and "not an email" in e.detail, "bad address refused")
    r = await nc.set_emails(nc.EmailsBody(emails=["bhupendra.y@oakbridge.in", " New.Person@oakbridge.in ", "BHUPENDRA.Y@oakbridge.in", ""]),
                            user={"email": "boss@x", "role": "superadmin"})
    check(r["emails"] == ["bhupendra.y@oakbridge.in", "New.Person@oakbridge.in"] and AUD[-1][0] == "ENQUIRY_EMAILS_SET", "saved: trimmed, de-duplicated, audited")
    check(await emailer.enquiry_recipients() == ["bhupendra.y@oakbridge.in", "New.Person@oakbridge.in"], "used from then on")
    await nc.set_emails(nc.EmailsBody(emails=[]), user={"email": "boss@x", "role": "superadmin"})
    n = len(SENT)
    ok = await emailer.send_feedback_admin({"name": "E", "rating": 4, "comment": "ok"})
    check(ok is False and len(SENT) == n, "list emptied: feedback replies email nobody")
    await emailer.send_submission_admin({"working_title": "T", "name": "F", "email": "f@x.in"})
    check(SENT[-1]["to"] == ["info@oakbridge.in", "ops@oakbridge.in"], "...and submissions go to the admin list only")
    src = open(os.path.join(os.path.dirname(HERE), "notify_config.py"), encoding="utf-8").read()
    check("async def set_emails(body: EmailsBody, user: dict = Depends(require_superadmin)):" in src
          and "async def get_emails(user: dict = Depends(require_superadmin)):" in src, "super admins only")
    check("db.settings" not in src.split('"""', 2)[2], "not stored in the public settings")

asyncio.run(main())
print(f"\n{'ALL OK' if not failed else f'{failed} FAILED'}")
sys.exit(1 if failed else 0)
