"""What's new at Oakbridge (whats_new_core.py): links, validation, what the
homepage shows, and the live-workshop entry.

Run: python backend/tests/test_whats_new.py
"""
import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import whats_new_core as c  # noqa: E402

failed = 0


def check(cond, label):
    global failed
    print(("ok   " if cond else "FAIL ") + label)
    if not cond:
        failed += 1


print("-- links --")
check(c.clean_link("/academy") == "/academy", "a page on this site")
check(c.clean_link("/academy/register?seats=2") == "/academy/register?seats=2", "with a query")
check(c.clean_link("https://example.com/x") == "https://example.com/x", "an https address")
for bad in ("javascript:alert(1)", "//evil.com", "http://example.com", "data:text/html,x", "academy", "/a b", "https://", " "):
    check(c.clean_link(bad) == "", f"refused: {bad!r}")

print("-- saving --")
doc, why = c.clean_doc({"show": 9, "items": [{"title": "A", "on": True}]})
check(why is None and doc["show"] == 3, "show capped at 3")
doc, why = c.clean_doc({"show": 0, "items": []})
check(doc["show"] == 1 and doc["heading"] == c.DEFAULT_HEADING, "show at least 1; blank heading -> default")
_, why = c.clean_doc({"items": [{"on": True, "title": ""}]})
check(why and "title" in why, "a switched-on entry needs a title")
_, why = c.clean_doc({"items": [{"on": False, "title": ""}]})
check(why is None, "…a switched-off draft doesn't")
_, why = c.clean_doc({"items": [{"on": True, "workshop": True, "title": ""}]})
check(why is None, "…a workshop entry takes the workshop's title")
_, why = c.clean_doc({"items": [{"title": "A", "cta_label": "Go", "link": "javascript:x"}]})
check(why and "link" in why, "a button with a refused link is an error, not a dead button")
_, why = c.clean_doc({"items": [{"title": "A", "show_from": "2027-01-10", "show_until": "2027-01-01"}]})
check(why and "before" in why, "until before from")
_, why = c.clean_doc({"items": [{"title": "A"}] * 21})
check(why and "20" in why, "at most 20 entries")
_, why = c.clean_doc({"items": [{"id": "x", "title": "A"}, {"id": "x", "title": "B"}]})
check(why and "same id" in why, "duplicate ids refused")
doc, _ = c.clean_doc({"items": [{"title": "A" * 500, "show_from": "nonsense"}]})
check(len(doc["items"][0]["title"]) == 120 and doc["items"][0]["show_from"] == "", "lengths capped, bad dates dropped")

print("-- live workshop --")
ws = {"title": "DPDP Workshop", "lead": "One day.", "date": "2027-01-17", "state": "open", "few_left": 7,
      "tier": {"name": "Hot seat", "price": 3500}, "ladder": [{"price": 3500}, {"price": 4500}, {"price": 7500}]}
card = c.workshop_card(ws)
check(card["price"] == 3500 and card["was"] == 7500 and card["few_left"] == 7, f"price, struck standard, seats left ({card})")
check(c.workshop_card({**ws, "state": "closed"}) is None, "closed -> hidden")
check(c.workshop_card({**ws, "state": "not_published"}) is None, "unpublished -> hidden")
check(c.workshop_card(None) is None, "no workshop -> hidden")
check(c.workshop_card({**ws, "state": "sold_out"})["state"] == "sold_out", "sold out still shows (says so)")
check(c.workshop_card({**ws, "ladder": [{"price": 3500}]})["was"] is None, "nothing to strike when the price is the standard one")

print("-- what the homepage shows --")
today = date(2027, 1, 5)
items = [
    {"id": "w", "on": True, "workshop": True, "title": "", "text": "", "cta_label": "", "link": ""},
    {"id": "a", "on": True, "title": "A"},
    {"id": "off", "on": False, "title": "Off"},
    {"id": "later", "on": True, "title": "Later", "show_from": "2027-02-01"},
    {"id": "b", "on": True, "title": "B", "show_until": "2027-01-05"},
    {"id": "c", "on": True, "title": "C"},
]
doc = {"on": True, "show": 1, "items": items}
out = c.public_items(doc, today, card)
check([x["id"] for x in out] == ["w"], "show 1: the first one")
check(out[0]["title"] == "DPDP Workshop" and out[0]["text"] == "One day.", "blank title/text -> the workshop's")
check(out[0]["link"] == "/academy/register" and out[0]["link2"] == "/academy" and out[0]["cta_label"], "buttons default to register + academy")
check(out[0]["live"]["price"] == 3500, "live details attached")
check(out[0]["badge"] == "Hot seat | Offer", f"badge: the price on now + Offer ({out[0]['badge']})")
check(c.public_items({**doc, "items": [{**items[0], "badge": "Book now — {tier}"}]}, today, card)[0]["badge"] == "Book now — Hot seat",
      "{tier} works in admin's own badge")
check(c.public_items(doc, today, {**card, "tier_name": ""})[0]["badge"] == "Offer", "no tier name: just Offer, no stray {tier}")
out = c.public_items({**doc, "show": 3}, today, card)
check([x["id"] for x in out] == ["w", "a", "b"], f"show 3: in order, skipping off and not-yet ({[x['id'] for x in out]})")
out = c.public_items({**doc, "show": 3}, today, None)
check([x["id"] for x in out] == ["a", "b", "c"], "workshop off sale: its entry drops out, the next ones move up")
check(c.public_items({**doc, "on": False}, today, card) == [], "section switched off: nothing")
check(c.public_items({**doc, "show": 3}, date(2027, 1, 6), card)[-1]["id"] == "c", "the day after show_until it's gone")
check("on" not in c.public_items(doc, today, card)[0] and "show_from" not in c.public_items(doc, today, card)[0], "admin-only fields not sent")

d = c.default_doc()
check(d["items"][0]["workshop"] and d["show"] == 1, "default: one entry, linked to the workshop")
check(c.clean_doc(d)[1] is None, "the default passes its own validation")

print()
if failed:
    print(f"{failed} assertion(s) failed")
    sys.exit(1)
print("all assertions passed")
