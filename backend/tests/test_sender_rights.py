"""Marketing → Settings → Sender: who may change what (28 Dec 2026).
"Marketing: edit sender details" is ticked per person in Admin → Users.

Run: python backend/tests/test_sender_rights.py
"""
import ast
import asyncio
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import marketing_core as core  # noqa: E402
import rbac  # noqa: E402
from _fakedb import DB  # noqa: E402

failed = 0


def check(cond, label):
    global failed
    print(("ok   " if cond else "FAIL ") + label)
    failed += 0 if cond else 1


src = open(os.path.join(os.path.dirname(HERE), "marketing.py"), encoding="utf-8").read()
fn = next(n for n in ast.parse(src).body if isinstance(n, ast.AsyncFunctionDef) and n.name == "adm_put_settings")
check(ast.unparse(fn.args.defaults[0]) == "Depends(require_admin)", "the endpoint still needs a signed-in admin with Marketing")
fn.decorator_list = []


class HTTPException(Exception):
    def __init__(self, status_code, detail=""):
        self.status_code, self.detail = status_code, detail


db, LOG = DB(), []


async def _settings(fresh=False):
    return await db.integrations.find_one({"key": "marketing"}, {"_id": 0}) or {}


async def _audit(*a, **k):
    LOG.append(k)
ns = {"core": core, "db": db, "HTTPException": HTTPException, "get_settings": _settings, "audit_log": _audit, "_iso": lambda: "now", "Depends": lambda *a: None,
      "require_admin": None, "SettingsBody": None, "dispatch": lambda *a, **k: None, "MAX_BOUNCE_CEILING": 0.04}
exec(compile(ast.Module(body=[fn], type_ignores=[]), "<m>", "exec"), ns)


async def put(user, **body):
    try:
        await ns["adm_put_settings"](types.SimpleNamespace(model_dump=lambda: body), user=user)
        return 200
    except HTTPException as e:
        return e.status_code

KHUSHI = {"role": "editor", "sections": ["marketing", "marketing-sender"], "email": "k"}
OTHER = {"role": "manager", "sections": ["marketing"], "email": "p"}
BOSS = {"role": "superadmin", "email": "b"}
GOOD = {"from_name": "OakBridge", "from_email": "books@oakbridge.in", "reply_to": "", "logo": "", "footer": "OakBridge\nGurugram"}


async def run():
    check(await put(KHUSHI, **GOOD) == 200 and (await _settings())["from_email"] == "books@oakbridge.in" and LOG, "granted: saves the sender, and it is logged")
    check("\n" in (await _settings())["footer"], "the footer keeps its lines")
    check(await put(KHUSHI, **GOOD, max_bounce=0.04) == 400 and "max_bounce" not in await _settings(), "…but nothing else, not even in the same save")
    check(await put(KHUSHI, from_email="x@gmail.com") == 400 and await put(KHUSHI, from_email="x@evil-oakbridge.in") == 400, "…and only an @oakbridge.in address")
    check(await put(OTHER, **GOOD) == 403, "Marketing access alone doesn't allow it")
    check(await put(BOSS, max_bounce=0.03, from_email="info@oakbridge.in") == 200, "a super admin changes everything, as before")
    check(await put(KHUSHI, footer="  ") == 400 and await put(BOSS, footer="") == 400 and await put(KHUSHI, from_name="") == 400, "footer and names can't be emptied")
    check(await put(KHUSHI, logo="javascript:alert(1)") == 400 and await put(KHUSHI, reply_to="nope") == 400, "logo must be https; reply-to a real address")
    await put(KHUSHI, from_name="Oak\r\nBcc: a@b.c")
    check("\n" not in (await _settings())["from_name"] and "\r" not in (await _settings())["from_name"], "no line breaks into the mail header")

asyncio.run(run())
check(not rbac.can_path({"role": "editor", "sections": ["marketing-sender"]}, "/api/admin/marketing/settings"), "the right opens no page by itself")
check("marketing-sender" not in rbac.ROLE_PRESETS["manager"] and "marketing-sender" in rbac.SECTIONS, "nobody gets it with a role: it is ticked per person")
print("\nALL PASSED" if not failed else f"\n{failed} check(s) failed")
sys.exit(1 if failed else 0)
