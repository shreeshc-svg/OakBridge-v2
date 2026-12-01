"""Catalogues — the pure parts (Dec 2026). catalogues.py has the endpoints.

1. READ an uploaded catalogue (read_tiles). Oakbridge's catalogues are
   Illustrator PDFs on A4: a grid of book tiles, each a COVER image with the
   AUTHOR(S) on one or two lines and the price (MRP) beneath — "` 995.00", the
   backtick being the rupee glyph of the font the designer used — sometimes a
   note such as "(Set of 2 Vols.)". Section headings ("LAW", "TAX", "LAW
   SCHOOL") sit above groups of tiles. There is no title text: the title is
   on the cover. So a tile is found as an image, taller than wide, with
   text directly beneath it.

2. MATCH each tile to a book on the site (match_tiles): author names (titles
   such as Dr / Prof / CA / Justice ignored) and the MRP, with the cover
   picture as the tie-breaker when one author has several books at one price
   (Raju Z. Moray has four at ₹495–595). Each result says matched / unsure /
   not on the website — the admin confirms the unsure ones.

3. BUILD a catalogue PDF in the same template (build_pdf): pale-blue cover
   band with the big serif title and year, a red subtitle bar, the logo, amber
   section tabs (red bar for a "LAW SCHOOL"-style section), a grid of tiles —
   cover, author(s), MRP and note — and on the last page the "Follow us on" /
   address block and the red "To place your order please call …" bar. Prices
   are MRP, as in the designer's catalogues (Dec 2026 decision). Fonts are
   bundled (assets/fonts, DejaVu — free licence beside them) because the
   rupee sign must print on any server.
"""
from __future__ import annotations

import io
import os
import re
from typing import Callable, Optional

# "` 995.00" (backtick = the designer font's rupee), "₹ 995", or a bare
# "1695.00" where the glyph was set as a separate object.
PRICE_RE = re.compile(r"(?:[`₹]\s*([0-9][0-9,]*)(?:\.\d{2})?)|(?:\b([0-9][0-9,]{1,})\.\d{2}\b)")
NOTE_RE = re.compile(r"\(([^)]{3,40})\)")
TITLE_WORDS = {"dr", "prof", "professor", "ca", "cs", "cma", "adv", "advocate", "justice", "hon", "honble", "maj", "gen", "col", "lt",
               "retd", "rtd", "ias", "ips", "irs", "mr", "mrs", "ms", "shri", "smt", "sir", "and", "with"}
SECTION_STYLES = ("amber", "red")
ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")

DEFAULT_SECTIONS = {
    "law_tax": [{"key": "law", "label": "LAW", "style": "amber"}, {"key": "tax", "label": "TAX", "style": "amber"},
                {"key": "law-school", "label": "LAW SCHOOL", "style": "red"}],
    "academic": [{"key": "all", "label": "", "style": "amber"}],
    "general": [{"key": "all", "label": "", "style": "amber"}],
}


# ------------------------------------------------------------------- read ---
def _rects(page) -> list:
    tp = page.get_textpage()
    out = []
    for i in range(tp.count_rects()):
        l, b, r, t = tp.get_rect(i)
        s = " ".join((tp.get_text_bounded(l, b, r, t) or "").split())
        if s:
            out.append((l, b, r, t, s))
    return out


def read_tiles(data: bytes, section_labels: Optional[list] = None, with_images: bool = False) -> dict:
    """Tiles in reading order (page, then top→bottom rows, then left→right):
    {page, box, authors, price, note, section, image?}. `section_labels` are
    headings to look for ("LAW", "TAX", "LAW SCHOOL")."""
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw

    labels = sorted({(s or "").strip().upper() for s in (section_labels or []) if (s or "").strip()}, key=len, reverse=True)
    pdf = pdfium.PdfDocument(data)
    tiles, pages = [], len(pdf)
    heads = []   # (page, y, label) — every heading found, in reading order
    for pno in range(pages):
        page = pdf[pno]
        W, H = page.get_size()
        lines = _rects(page)
        for (l, b, r, t, s) in lines:
            up = s.upper().strip()
            if up in labels and (t - b) >= 7:
                heads.append((pno, t, up))
        for obj in page.get_objects(filter=(raw.FPDF_PAGEOBJ_IMAGE,), max_depth=8):
            l, b, r, t = obj.get_bounds()
            w, h = r - l, t - b
            # A cover: portrait, a sensible size — not the banner, logo or icons.
            if w < 30 or h < 40 or h < w * 1.05 or w > W * 0.4:
                continue
            below = sorted((x for x in lines if b - 64 <= x[3] <= b + 3 and l - 5 <= x[0] <= l + w * 0.65), key=lambda x: -x[3])
            got, last = [], b
            for x in below:
                if last - x[3] > 14:   # a gap: the next row's tile starts here
                    break
                got.append(x[4])
                last = x[1]
            text = " ".join(got)
            m = PRICE_RE.search(text)
            price = float((m.group(1) or m.group(2)).replace(",", "")) if m else None
            authors = " ".join((text[:m.start()] if m else text).replace("`", " ").split()).strip(" ,")
            rest = text[m.end():] if m else ""
            nm = NOTE_RE.search(rest)
            tile = {"page": pno + 1, "box": [round(v, 1) for v in (l, b, r, t)], "authors": authors, "price": price,
                    "note": nm.group(1).strip() if nm else ""}
            if with_images:
                try:
                    # Shrunk at once: a designer's cover can be 1500 px tall,
                    # and 100+ of them at full size would not fit in the
                    # server's 512 MB. 120×180 is plenty for the picture hash
                    # and the admin thumbnail.
                    im = obj.get_bitmap(render=False).to_pil().convert("RGB")
                    im.thumbnail((120, 180))
                    tile["image"] = im
                except Exception:  # noqa: BLE001 — an odd image: match without its picture
                    tile["image"] = None
            tiles.append(tile)
    # One tile per box: a cover built from two stacked images (a photo plus a
    # transparent overlay) must not count as two books.
    def _overlap(a, b):
        l, bt, r, t = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
        inter = max(0, r - l) * max(0, t - bt)
        area = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])) or 1
        return inter / area
    uniq = []
    for tl in tiles:
        if not any(u["page"] == tl["page"] and _overlap(u["box"], tl["box"]) > 0.7 for u in uniq):
            uniq.append(tl)
    tiles = uniq
    # Reading order: rows (3pt tolerance) top to bottom, then left to right.
    tiles.sort(key=lambda x: (x["page"], -round(x["box"][3] / 6), x["box"][0]))
    heads.sort(key=lambda h: (h[0], -h[1]))
    for tl in tiles:
        sec = ""
        for (p, y, lab) in heads:
            if (p + 1, -y) <= (tl["page"], -tl["box"][3]):
                sec = lab
        tl["section"] = sec
    return {"pages": pages, "tiles": tiles}


# ------------------------------------------------------------------ match ---
def name_tokens(s: str) -> set:
    s = re.sub(r"[^a-z ]+", " ", (s or "").lower().replace("&", " "))
    return {w for w in s.split() if len(w) > 1 and w not in TITLE_WORDS}


def _same_word(x: str, y: str) -> bool:
    """Equal, or the same long word with a stray letter or two stuck on —
    the PDF's text layer sometimes glues neighbouring glyphs on ("Khandelwalmy",
    "DDhana" — seen in the Law & Tax catalogue, Dec 2026)."""
    if x == y:
        return True
    short, long_ = sorted((x, y), key=len)
    return len(short) >= 5 and len(long_) - len(short) <= 3 and (long_.startswith(short) or long_.endswith(short))


def author_score(tile_authors: str, book_author: str) -> float:
    a, b = name_tokens(tile_authors), name_tokens(book_author)
    if not a or not b:
        return 0.0
    hit = sum(1 for x in a if any(_same_word(x, y) for y in b))
    return min(1.0, hit / max(1, min(len(a), len(b))))


def mrp_of(book: dict) -> Optional[float]:
    v = book.get("original_price") or book.get("price")
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def dhash(img, size: int = 8) -> Optional[int]:
    """64-bit difference hash of a picture (Pillow only)."""
    if img is None:
        return None
    try:
        g = img.convert("L").resize((size + 1, size))
        px = list(g.getdata())
        bits = 0
        for row in range(size):
            for col in range(size):
                bits = (bits << 1) | (1 if px[row * (size + 1) + col] > px[row * (size + 1) + col + 1] else 0)
        return bits
    except Exception:  # noqa: BLE001
        return None


def hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


def match_tiles(tiles: list, books: list, cover_hash: Optional[Callable[[dict], Optional[int]]] = None) -> list:
    """Each tile -> {status: matched|unsure|missing, book_id, candidates, price_diff}.
    cover_hash(book) returns a dhash of the book's cover (called only for ties)."""
    out = []
    for t in tiles:
        scored = []
        for b in books:
            a = author_score(t.get("authors", ""), b.get("author", ""))
            if a < 0.5:
                continue
            m = mrp_of(b)
            price_ok = t.get("price") is not None and m is not None and abs(m - t["price"]) < 1
            scored.append((round(a * 0.6 + (0.4 if price_ok else 0.0), 3), price_ok, b))
        scored.sort(key=lambda x: -x[0])
        top = [s for s in scored if s[0] == scored[0][0]] if scored else []
        res = {"status": "missing", "book_id": None, "candidates": [s[2]["id"] for s in scored[:5]], "price_diff": None}
        if not scored and cover_hash and t.get("image") is not None and t.get("price") is not None:
            # No author text on the tile (a Hindi/English pair, a cover-only
            # tile): the books at that MRP, compared by cover picture.
            th = dhash(t["image"])
            same_mrp = [b for b in books if mrp_of(b) is not None and abs(mrp_of(b) - t["price"]) < 1][:40]
            ranked = sorted(((hamming(th, h), b) for b in same_mrp if th is not None and (h := cover_hash(b)) is not None), key=lambda x: x[0])
            if ranked:
                res["candidates"] = [b["id"] for _, b in ranked[:5]]
                best = ranked[0][0]
                clear = len(ranked) == 1 or ranked[1][0] - best >= 6
                if best <= 10 and clear:
                    res.update(status="matched", book_id=ranked[0][1]["id"])
                elif best <= 16:
                    res.update(status="unsure", book_id=ranked[0][1]["id"])
            out.append(res)
            continue
        if len(top) > 1 and cover_hash and t.get("image") is not None:
            th = dhash(t["image"])
            ranked = sorted(((hamming(th, h), s) for s in top if th is not None and (h := cover_hash(s[2])) is not None), key=lambda x: x[0])
            if ranked and ranked[0][0] <= 12 and (len(ranked) == 1 or ranked[1][0] - ranked[0][0] >= 6):
                top = [ranked[0][1]]
        if len(top) == 1 and top[0][0] >= 0.9:
            res.update(status="matched", book_id=top[0][2]["id"])
        elif scored and scored[0][0] >= 0.6:
            res.update(status="unsure", book_id=top[0][2]["id"] if len(top) == 1 else None)
        if res["book_id"]:
            m = mrp_of(next(b for b in books if b["id"] == res["book_id"]))
            if t.get("price") is not None and m is not None and abs(m - t["price"]) >= 1:
                res["price_diff"] = {"catalogue": t["price"], "website": m}
        out.append(res)
    return out


# ------------------------------------------------------------------ build ---
NAVY, RED, AMBER, BAND, GREY = "#002B5C", "#C8102E", "#F2B134", "#DCEEF6", "#4B5563"


def _fonts():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    if "OB-Sans" not in pdfmetrics.getRegisteredFontNames():
        d = os.path.join(ASSETS, "fonts")
        pdfmetrics.registerFont(TTFont("OB-Sans", os.path.join(d, "DejaVuSans.ttf")))
        pdfmetrics.registerFont(TTFont("OB-Sans-Bold", os.path.join(d, "DejaVuSans-Bold.ttf")))
        pdfmetrics.registerFont(TTFont("OB-Serif", os.path.join(d, "DejaVuSerif.ttf")))


def _wrap(text: str, font: str, size: float, width: float, max_lines: int) -> list:
    from reportlab.pdfbase.pdfmetrics import stringWidth
    words, lines, cur = (text or "").split(), [], ""
    for w in words:
        nxt = (cur + " " + w).strip()
        if stringWidth(nxt, font, size) <= width:
            cur = nxt
            continue
        if cur:
            lines.append(cur)
        cur = w
        while stringWidth(cur, font, size) > width and len(cur) > 1:   # one very long word
            cur = cur[:-1]
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        while lines[-1] and stringWidth(lines[-1] + "…", font, size) > width:
            lines[-1] = lines[-1][:-1]
        lines[-1] += "…"
    return lines


def build_pdf(cat: dict, items: list, footer: dict, load_cover: Callable[[str], Optional[bytes]], logo: Optional[bytes] = None) -> bytes:
    """items: [{section, book: {title, author, original_price, price, cover_image}, note}] in order."""
    from reportlab.lib.colors import HexColor, white
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    _fonts()
    W, H = A4
    # 7 tiles a row, as on the designer's inner pages (page 1 has 6 beside
    # the cover band; 7 throughout keeps one tile size and fewer pages).
    M, COLS, GAP = 24, 7, 9
    tw = (W - 2 * M - (COLS - 1) * GAP) / COLS
    ch = tw * 1.45
    TILE_H = ch + 36
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4, pageCompression=1)
    c.setTitle(f"{cat.get('title', '')} {cat.get('year', '')}".strip())
    c.setAuthor("Oakbridge Publishing")

    def band():
        c.setFillColor(HexColor(BAND))
        c.rect(0, H - 150, W, 150, stroke=0, fill=1)
        c.setFillColor(HexColor(NAVY))
        title = (cat.get("title") or "").upper()
        size = 46
        while size > 20 and c.stringWidth(title, "OB-Serif", size) > W - 2 * M - 90:
            size -= 2
        c.setFont("OB-Serif", size)
        c.drawString(M, H - 70, title)
        if cat.get("year"):
            c.setFont("OB-Serif", 26)
            c.drawRightString(W - M - 90 if logo else W - M, H - 104, str(cat["year"]))
        if logo:
            try:
                c.drawImage(ImageReader(io.BytesIO(logo)), W - M - 70, H - 90, 70, 70, preserveAspectRatio=True, mask="auto")
            except Exception:  # noqa: BLE001
                pass
        if cat.get("subtitle"):
            c.setFillColor(HexColor(RED))
            c.rect(0, H - 146, W * 0.62, 24, stroke=0, fill=1)
            c.setFillColor(white)
            c.setFont("OB-Sans-Bold", 13)
            c.drawCentredString(W * 0.31, H - 138, cat["subtitle"].upper())
        return H - 166

    def section_head(label, style, y):
        if not label:
            return y
        if style == "red":
            c.setFillColor(HexColor(RED))
            c.rect(M, y - 22, W - 2 * M, 22, stroke=0, fill=1)
            c.setFillColor(white)
            c.setFont("OB-Sans-Bold", 13)
            c.drawCentredString(W / 2, y - 16, label.upper())
        else:
            c.setFillColor(HexColor(AMBER))
            p = c.beginPath()
            p.moveTo(M, y)
            p.lineTo(M + 120, y)
            p.lineTo(M + 132, y - 11)
            p.lineTo(M + 120, y - 22)
            p.lineTo(M, y - 22)
            p.close()
            c.drawPath(p, stroke=0, fill=1)
            c.setFillColor(HexColor(NAVY))
            c.setFont("OB-Sans-Bold", 11)
            c.drawString(M + 10, y - 15, label.upper())
        return y - 32

    def tile(x, y, it):
        b = it["book"]
        img = None
        raw = load_cover(b.get("cover_image") or "") if b.get("cover_image") else None
        if raw:
            try:
                img = ImageReader(io.BytesIO(raw))
            except Exception:  # noqa: BLE001
                img = None
        if img:
            c.drawImage(img, x, y - ch, tw, ch, preserveAspectRatio=True, anchor="s", mask="auto")
        else:   # no cover: the title on a quiet card, never a blank hole
            c.setFillColor(HexColor("#F5F7FA"))
            c.rect(x, y - ch, tw, ch, stroke=0, fill=1)
            c.setFillColor(HexColor(NAVY))
            c.setFont("OB-Serif", 8)
            for i, ln in enumerate(_wrap(b.get("title", ""), "OB-Serif", 8, tw - 10, 6)):
                c.drawString(x + 5, y - 16 - i * 10, ln)
        c.setFillColor(HexColor("#222222"))
        c.setFont("OB-Sans", 6.6)
        ty = y - ch - 9
        for ln in _wrap(b.get("author", ""), "OB-Sans", 6.6, tw, 2):
            c.drawString(x, ty, ln)
            ty -= 8
        m = b.get("original_price") or b.get("price")
        price = f"₹ {float(m):,.2f}" if m else ""
        note = (it.get("note") or "").strip()
        c.setFont("OB-Sans-Bold", 6.8)
        for ln in _wrap(price + (f" ({note})" if note else ""), "OB-Sans-Bold", 6.8, tw, 2):
            c.drawString(x, ty, ln)
            ty -= 8

    def footer_block(y):
        h = 120
        c.setFillColor(HexColor(BAND))
        c.rect(0, 0, W, h, stroke=0, fill=1)
        c.setFillColor(HexColor(NAVY))
        c.setFont("OB-Sans", 9)
        if footer.get("socials_label", "Follow us on"):
            c.drawCentredString(W / 2, h - 22, footer.get("socials_label", "Follow us on") + "  " + "  ".join(footer.get("socials") or []))
        c.setFont("OB-Sans-Bold", 11)
        c.drawCentredString(W / 2, h - 42, footer.get("company", "OakBridge Publishing Private Limited"))
        c.setFont("OB-Sans", 8)
        yy = h - 56
        for ln in (footer.get("address", ""), footer.get("contact_line", "")):
            if ln:
                c.drawCentredString(W / 2, yy, ln)
                yy -= 11
        phones = " | ".join(f"{p.get('name', '')} {p.get('phone', '')}".strip() for p in (footer.get("phones") or []) if p.get("phone"))
        if phones:
            c.setFillColor(HexColor(RED))
            c.rect(0, 0, W, 22, stroke=0, fill=1)
            c.setFillColor(white)
            c.setFont("OB-Sans-Bold", 9)
            c.drawCentredString(W / 2, 7, f"{footer.get('order_label', 'To place your order please call')}: {phones}")

    y = band()
    sections = cat.get("sections") or [{"key": "all", "label": "", "style": "amber"}]
    by_sec = {}
    for it in items:
        by_sec.setdefault(it.get("section") or sections[0]["key"], []).append(it)
    keys = [s["key"] for s in sections] + [k for k in by_sec if k not in {s["key"] for s in sections}]
    labels = {s["key"]: s for s in sections}
    FOOT = 130
    for k in keys:
        rows = by_sec.get(k) or []
        if not rows:
            continue
        sec = labels.get(k, {"label": k.upper(), "style": "amber"})
        if y - 32 - TILE_H < 30:
            c.showPage()
            y = H - M
        y = section_head(sec.get("label", ""), sec.get("style", "amber"), y)
        for i in range(0, len(rows), COLS):
            if y - TILE_H < 30:
                c.showPage()
                y = H - M
            for j, it in enumerate(rows[i:i + COLS]):
                tile(M + j * (tw + GAP), y, it)
            y -= TILE_H
        y -= 6
    if y - FOOT < 20:
        c.showPage()
    footer_block(0)
    c.showPage()
    c.save()
    return buf.getvalue()
