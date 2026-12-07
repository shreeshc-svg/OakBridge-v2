"""book_clean.clean_book_fields — tabs in ISBNs, double spaces in titles,
float-noise prices (all found live 27 Nov 2026). Run: python backend/tests/test_book_clean.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from book_clean import clean_book_fields  # noqa: E402

failed = 0


def check(cond, label):
    global failed
    print(("ok   " if cond else "FAIL ") + label)
    failed += 0 if cond else 1


d = clean_book_fields({"title": "Insights into  the Act, 2002 ", "isbn": "9788169999083\t", "price": 395.20000000000005, "original_price": 494})
check(d["title"] == "Insights into the Act, 2002", "double / trailing spaces gone")
check(d["isbn"] == "9788169999083", "a tab copied from a sheet is not part of the ISBN")
check(d["price"] == 395.2 and d["original_price"] == 494, "float noise rounded to paise; whole rupees untouched")
check(clean_book_fields({"stock": 3}) == {"stock": 3}, "an edit without these fields is left alone")
src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "extensions.py"), encoding="utf-8").read()
check("doc = clean_book_fields({\"id\": str(uuid.uuid4()), **payload.model_dump()})" in src
      and "updates = clean_book_fields({k: v for k, v in payload.model_dump().items() if v is not None})" in src, "create and edit both clean")
fsrc = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "features.py"), encoding="utf-8").read()
check("clean = clean_book_fields(dict(clean))" in fsrc, "CSV import cleans too")
check("    edition: Optional[str] = None\n" in src[src.index("class BookAdminUpdate"):src.index("class BookAdminUpdate") + 2500],
      "an edit can correct the edition (it was silently dropped)")

# One ISBN = one single-book listing (Dec 2026, the Law & Laughter duplicate).
from book_clean import isbn_clash, isbn_key  # noqa: E402
others = [{"id": "b", "title": "Law & Laughter", "isbn": "978-81-99888-19-7", "product_type": "book"},
          {"id": "p", "title": "Law & Laughter pack", "isbn": "9788199888197", "product_type": "pack"}]
check(isbn_key("978-81-99888-19-7") == "9788199888197", "ISBNs compared on digits")
check((isbn_clash("9788199888197", None, others) or {}).get("id") == "b", "a second single-book listing of the same ISBN is caught")
check(isbn_clash("9788199888197", "pack", others) is None and isbn_clash("9788199888197", "hamper", others) is None,
      "packs and hampers may share the ISBN")
check(isbn_clash("9788199888197", "book", others[1:]) is None, "a book may share an ISBN with a pack")
check(isbn_clash("", "book", others) is None, "no ISBN, no check")
check("await _refuse_isbn_clash(doc.get(\"isbn\"), doc.get(\"product_type\"))" in src
      and "if isbn_key(updates[\"isbn\"]) != isbn_key((old or {}).get(\"isbn\")):" in src,
      "checked on create, and on edit only when the ISBN changes")
print("\n" + ("ALL PASSED" if not failed else f"{failed} FAILED"))
sys.exit(1 if failed else 0)
