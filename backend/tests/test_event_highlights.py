"""Event highlights (event_highlights.py), Dec 2026: YouTube link parsing,
photo shrinking (EXIF/GPS stripped), and add / hide / reorder / delete on the
fake DB. Run: python backend/tests/test_event_highlights.py"""
import asyncio
import io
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


def _mod(name, **attrs):
    m = types.ModuleType(name)
    m.__dict__.update(attrs)
    sys.modules[name] = m
    return m


db = DB()
AUD, STORED, DELETED = [], {}, []


async def _audit(db_, action, **k):
    AUD.append((action, k.get("meta")))


async def _read_limited(f, limit, label):
    return f.data


_mod("fastapi", APIRouter=_Router, HTTPException=HTTPException, Depends=lambda *a, **k: None, File=lambda *a, **k: None,
     Form=lambda *a, **k: "", UploadFile=object)
try:
    import pydantic  # noqa: F401
except ImportError:
    class _BM:
        def __init__(self, **k):
            for kk, v in type(self).__dict__.items():
                if not kk.startswith("_") and not callable(v):
                    setattr(self, kk, v)
            self.__dict__.update(k)
    _mod("pydantic", BaseModel=_BM)
_mod("audit", audit_log=_audit)
_mod("extensions", db=db, require_admin=None)
_mod("features", APP_NAME="oakbridge", put_object=lambda p, d, t: STORED.__setitem__(p, d) or {"path": p},
     delete_object=lambda p: DELETED.append(p) or True)
import uploads_guard  # noqa: E402,F401  (real one: pure)
uploads_guard.read_limited = _read_limited
import event_highlights as eh  # noqa: E402

print("-- YouTube links --")
V = "dQw4w9WgXcQ"
for u, want in [(f"https://www.youtube.com/watch?v={V}&t=10s", V), (f"youtu.be/{V}?si=abc", V), (f"https://m.youtube.com/shorts/{V}", V),
                (f"https://www.youtube.com/live/{V}?feature=share", V), (f"https://www.youtube-nocookie.com/embed/{V}", V), (V, V),
                (f"https://evil.com/watch?v={V}", None), (f"https://youtube.com.evil.com/watch?v={V}", None), ("javascript:alert(1)", None),
                ("https://www.youtube.com/playlist?list=PLx", None), (f'https://www.youtube.com/watch?v={V}"><script>', None),
                ("https://www.youtube.com/@oakbridge", None), ("", None)]:
    check(eh.youtube_id(u) == want, f"{u!r} -> {want}")

print("-- photos --")
HAVE_PIL = True
try:
    from PIL import Image
except ImportError:
    HAVE_PIL = False


class F:
    def __init__(self, data, name="p.jpg"):
        self.data, self.filename = data, name


def jpeg_with_gps(w, h):
    im = Image.new("RGB", (w, h), (200, 30, 60))
    ex = Image.Exif()
    ex[0x010F] = "PhoneMaker"                      # Make
    ex[0x8825] = {1: "N", 2: (28.0, 36.0, 0.0)}    # GPSInfo
    ex[0x0112] = 6                                  # Orientation: rotate 90° CW
    b = io.BytesIO()
    im.save(b, "JPEG", exif=ex)
    return b.getvalue()


async def run():
    if HAVE_PIL:
        raw = jpeg_with_gps(4000, 3000)
        r = await eh.adm_photo("law-ai-tech-summit", F(raw), "Keynote", {"email": "a@x", "role": "admin"})
        it = r["item"]
        full = Image.open(io.BytesIO(STORED[it["path"]]))
        check(max(full.size) == 2000 and full.size == (1500, 2000), f"shrunk to 2000 px and turned upright (got {full.size})")
        check(not full.getexif() and b"PhoneMaker" not in STORED[it["path"]], "EXIF (GPS, camera) stripped")
        check(max(Image.open(io.BytesIO(STORED[it["thumb_path"]])).size) == 640, "640 px thumbnail")
        check(it["src"].startswith("/api/files/oakbridge/events/") and it["caption"] == "Keynote", "public events/ path + caption")
        try:
            await eh.adm_photo("law-ai-tech-summit", F(b"<svg onload=alert(1)>"), "", {"email": "a@x"})
            check(False, "SVG refused")
        except HTTPException as e:
            check(e.status_code == 400, "SVG / non-image refused")
        big = Image.new("RGB", (9000, 8000))
        b = io.BytesIO(); big.save(b, "PNG")
        try:
            await eh.adm_photo("law-ai-tech-summit", F(b.getvalue(), "big.png"), "", {"email": "a@x"})
            check(False, "72 MP refused")
        except HTTPException as e:
            check(e.status_code == 400, "72 MP image refused (decompression-bomb guard)")
    else:
        print("skip photo checks (no Pillow)")
        await db.event_highlights.insert_one({"id": "p0", "event": "law-ai-tech-summit", "kind": "photo", "enabled": True, "order": 0,
                                              "path": "oakbridge/events/highlights/x.jpg", "thumb_path": "oakbridge/events/highlights/x-t.jpg", "deleted": False})

    print("-- videos --")
    r = await eh.adm_video("law-ai-tech-summit", eh.VideoBody(url=f"https://youtu.be/{V}", caption="  Panel   on AI "), {"email": "a@x"})
    vid = r["item"]
    check(vid["youtube_id"] == V and vid["caption"] == "Panel on AI" and vid["src"] is None, "stores the ID only; caption tidied")
    for bad, code in [(f"https://youtu.be/{V}", 409), ("https://vimeo.com/123", 400)]:
        try:
            await eh.adm_video("law-ai-tech-summit", eh.VideoBody(url=bad), {"email": "a@x"})
            check(False, f"{bad} refused")
        except HTTPException as e:
            check(e.status_code == code, f"{bad} refused ({code})")
    try:
        await eh.adm_video("no-such-event", eh.VideoBody(url=V), {"email": "a@x"})
        check(False, "unknown event refused")
    except HTTPException as e:
        check(e.status_code == 404, "unknown event refused")

    print("-- public list, hide, reorder, delete --")
    rows = (await eh.adm_list("law-ai-tech-summit"))["rows"]
    ids = [x["id"] for x in rows]
    check(len(ids) == 2 and rows[-1]["kind"] == "video", "admin list in order, video appended last")
    await eh.adm_patch(ids[0], eh.ItemPatch(enabled=False), {"email": "a@x"})
    pub = (await eh.highlights("law-ai-tech-summit"))["items"]
    check([x["id"] for x in pub] == [ids[1]], "hidden item not public")
    check(set(pub[0]) == {"id", "kind", "src", "thumb", "youtube_id", "caption", "w", "h"}, "public shape has no paths / uploader")
    await eh.adm_patch(ids[0], eh.ItemPatch(enabled=True), {"email": "a@x"})
    await eh.adm_order("law-ai-tech-summit", eh.OrderBody(ids=[ids[1], ids[0]]), {"email": "a@x"})
    check([x["id"] for x in (await eh.highlights("law-ai-tech-summit"))["items"]] == [ids[1], ids[0]], "reorder applied")
    try:
        await eh.adm_order("law-ai-tech-summit", eh.OrderBody(ids=[ids[0]]), {"email": "a@x"})
        check(False, "partial order refused")
    except HTTPException as e:
        check(e.status_code == 409, "partial / stale order refused (409)")
    photo = next(x for x in rows if x["kind"] == "photo")
    await eh.adm_delete(photo["id"], {"email": "s@x", "role": "superadmin"})
    check(photo["path"] in DELETED and photo["thumb_path"] in DELETED, "delete removes both photo files")
    check([x["id"] for x in (await eh.highlights("law-ai-tech-summit"))["items"]] == [vid["id"]], "deleted item gone from site")
    check(any(a == "EVENT_HIGHLIGHT_DELETED" for a, _ in AUD), "audited")
    try:
        await eh.adm_delete(photo["id"], {"email": "s@x"})
        check(False, "second delete 404")
    except HTTPException as e:
        check(e.status_code == 404, "second delete 404")


asyncio.run(run())
print(f"\n{failed} FAILED" if failed else "\nALL PASSED")
sys.exit(1 if failed else 0)
