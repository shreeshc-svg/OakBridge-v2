"""Tidy book fields on every write path (shared by extensions.py and the
CSV import in features.py; pure, so tests import it as is)."""
import re


def clean_book_fields(d: dict) -> dict:
    """Tidy the fields shoppers and search engines read, on every write path
    (create, edit, CSV import). Found live 27 Nov 2026: an ISBN ending in a
    TAB (copied from a sheet — it never matched a lookup or a barcode), eight
    titles with double / trailing spaces, and prices stored as
    395.20000000000005 (shown with paise; charged rounded, but it looked
    wrong). In place; returns d."""
    if isinstance(d.get("title"), str):
        d["title"] = " ".join(d["title"].split())
    if isinstance(d.get("isbn"), str):
        d["isbn"] = re.sub(r"\s+", "", d["isbn"])
    for k in ("price", "original_price"):
        if isinstance(d.get(k), float):
            d[k] = round(d[k], 2)
    return d


def isbn_key(v) -> str:
    """An ISBN compared on its digits (and a final X) only, so
    "978-81-999-8819-7" and "9788199888197" are the same book."""
    return re.sub(r"[^0-9X]", "", str(v or "").upper())


SELLABLE_AS_BOOK = (None, "", "book")   # packs and hampers may share an ISBN with the titles inside them


def isbn_clash(isbn, product_type, others: list) -> dict | None:
    """The existing single BOOK this ISBN already belongs to, if any (Dec 2026).

    Two single-book listings with one ISBN is one title sold twice: the second
    one's stock is never counted and its sales don't touch the real copies
    (the "Law & Laughter Collectors Edition" case). A pack (for the Books
    section) or a hamper (for Gifting) is the right way to list a set twice,
    so those are allowed to share. others: [{id, title, isbn, product_type}]."""
    key = isbn_key(isbn)
    if len(key) < 10 or product_type not in SELLABLE_AS_BOOK:
        return None
    for o in others:
        if isbn_key(o.get("isbn")) == key and o.get("product_type") in SELLABLE_AS_BOOK:
            return o
    return None
