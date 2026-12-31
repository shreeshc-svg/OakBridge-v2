"""Buying without an account (31 Dec 2026): who may see which order. Reads the real functions out of the files.
Run: python backend/tests/test_guest_orders.py"""
import ast
import asyncio
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from _fakedb import DB  # noqa: E402

failed = 0


def check(cond, label):
    global failed
    print(("ok   " if cond else "FAIL ") + label)
    failed += 0 if cond else 1


def pull(path, name, **env):
    src = open(os.path.join(HERE, "..", path), encoding="utf-8").read()
    fn = next(n for n in ast.parse(src).body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name)
    fn.decorator_list = []
    exec(compile(ast.Module([fn], []), path, "exec"), env)   # noqa: S102 — our own source
    return env[name], ast.get_source_segment(src, fn)


class HTTPException(Exception):
    def __init__(self, status_code=500, detail=""):
        super().__init__(detail)
        self.status_code = status_code


db = DB()
owned, _ = pull("extensions.py", "owned_orders")
get_order, _ = pull("server.py", "get_order", db=db, HTTPException=HTTPException)
_, create = pull("server.py", "create_order", OrderCreate=None, Request=None, Optional=dict, dict=dict, Depends=lambda *a: None, get_current_user_optional=None)


async def main():
    for i, (uid, mail) in enumerate([("u1", "a@x.in"), (None, "a@x.in"), (None, "b@x.in"), ("u2", "a@x.in")]):
        await db.orders.insert_one({"id": f"long-id-{i}", "order_number": f"OAK-261231-AAAAA{i}", "user_id": uid, "email": mail})
    ids = lambda q: _ids(q)  # noqa: E731

    async def _ids(q):
        return sorted(o["id"] for o in await db.orders.find(q, {"_id": 0}).to_list(50))
    yes = {"id": "u1", "email": "A@x.in", "email_verified": True}
    check(await ids(owned(yes)) == ["long-id-0", "long-id-1"], "own orders + guest orders with their proven email; never another account's")
    check(await ids(owned({**yes, "email_verified": False})) == ["long-id-0"], "an email nobody proved opens nothing")
    check(await ids(owned({"id": "u9", "email": "", "email_verified": True})) == [], "no email: no guest orders")
    check((await get_order("long-id-1"))["id"] == "long-id-1", "the confirmation page opens with the long id")
    try:
        await get_order("OAK-261231-AAAAA1")
        check(False, "a guessable order number opens nothing")
    except HTTPException as e:
        check(e.status_code == 404, "a guessable order number opens nothing")
    check('_too_many(f"ip:{ip}", "guest_order", 20, 3600)' in create and "if user and not user.get(\"email_verified\")" in create, "guests limited per hour; an unverified account still verifies")
    ext = open(os.path.join(HERE, "..", "extensions.py"), encoding="utf-8").read()
    check(ext.count("owned_orders(user)") >= 2 and "owned_orders(user)" in open(os.path.join(HERE, "..", "features.py"), encoding="utf-8").read(), "My orders, reviews and Asterisk use the same rule")


asyncio.run(main())
print(f"\n{failed} FAILED" if failed else "\nALL PASSED")
sys.exit(1 if failed else 0)
