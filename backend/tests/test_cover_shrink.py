"""Covers are shrunk when uploaded; pictures with one-off names may be kept by
browsers (features._cover_image, _ONE_OFF).

Run: python backend/tests/test_cover_shrink.py
"""
import ast
import io
import os
import re
import sys

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
failed = 0


def check(cond, label):
    global failed
    print(("ok   " if cond else "FAIL ") + label)
    failed += 0 if cond else 1


class HTTPException(Exception):
    def __init__(self, status_code, detail=""):
        self.status_code = status_code


src = open(os.path.join(os.path.dirname(HERE), "features.py"), encoding="utf-8").read()
tree = ast.parse(src)
pick = [n for n in tree.body if (isinstance(n, ast.FunctionDef) and n.name == "_cover_image")
        or (isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") in ("COVER_WIDTH", "_ONE_OFF"))]
ns = {"re": re, "HTTPException": HTTPException, "log": __import__("logging").getLogger("t")}
exec(compile(ast.fix_missing_locations(ast.Module(body=[ast.ImportFrom(module="__future__", names=[ast.alias("annotations")], level=0), *pick], type_ignores=[])), "<f>", "exec"), ns)
shrink = ns["_cover_image"]


def pic(w, h, fmt="JPEG", mode="RGB"):
    im = Image.effect_noise((w // 8, h // 8), 60).resize((w, h)).convert(mode)
    out = io.BytesIO()
    im.save(out, fmt)
    return out.getvalue()


big = pic(3000, 4500)
d, ext = shrink(big, "jpg")
im = Image.open(io.BytesIO(d))
check(ext == "jpg" and im.size == (1000, 1500) and len(d) < len(big), f"3000x4500 -> {im.size}, {len(big) // 1024} KB -> {len(d) // 1024} KB")
small = pic(700, 1000)
check(shrink(small, "jpg") == (small, "jpg"), "a cover already small enough is untouched")
d, ext = shrink(pic(2000, 3000, "PNG", "RGBA"), "png")
check(ext == "jpg" and Image.open(io.BytesIO(d)).mode == "RGB", "a see-through PNG becomes a JPEG on white")
check(shrink(b"not a picture", "jpg") == (b"not a picture", "jpg"), "unreadable: stored as it came")
try:
    Image.MAX_IMAGE_PIXELS = 1000
    shrink(big, "jpg")
    check(False, "an enormous picture is refused")
except HTTPException as e:
    check(e.status_code == 400, "an enormous picture is refused, not opened (the server has 512 MB)")
U = "1bc4095b-ce7f-4fed-a10f-60301724cb9a"
one = ns["_ONE_OFF"].search
check(one(f"oakbridge/covers/{U}.jpg") and one(f"oakbridge/email/{U}.png") and not one("oakbridge/covers/9789395764544.jpg") and not one(f"oakbridge/previews/{U}/3.jpg")
      and not one(f"oakbridge/cv/{U}.pdf"), "kept by browsers: only pictures whose name is never reused")
print("\nALL PASSED" if not failed else f"\n{failed} check(s) failed")
sys.exit(1 if failed else 0)
