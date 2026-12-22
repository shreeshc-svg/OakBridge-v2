"""marketing_core: verification verdicts, typo fixes, tracked rendering, tokens,
auto-pause and funnel maths.

Run: python backend/tests/test_marketing_core.py
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import marketing_core as m  # noqa: E402

failed = 0


def check(cond, label):
    global failed
    print(("ok   " if cond else "FAIL ") + label)
    if not cond:
        failed += 1


print("-- syntax and cleaning --")
c = m.check_syntax("  <Rohan.K@Gmail.com> ")
check(c["email"] == "rohan.k@gmail.com" and c["ok"] and not c["reasons"], "trimmed, lowercased, brackets removed")
check(m.check_syntax("mailto:a@b.co")["email"] == "a@b.co", "mailto: prefix removed")
# Oct 2026: a doubled dot and a stray leading dot are repaired now (clean_raw),
# not rejected — see the spreadsheet-repair checks below.
for bad in ["", "abc", "a@", "@b.com", "a@b", "a b@c.com x", "a@@b.com", "john smith@gmail.com"]:
    check(not m.check_syntax(bad)["ok"], f"rejects {bad!r}")
check(m.check_syntax("first.last+tag@company.co.in")["ok"], "accepts dots, plus and co.in")

print("-- typos, role, throwaway --")
check(m.check_syntax("x@gmial.com")["suggestion"] == "x@gmail.com", "gmial.com -> gmail.com")
check(m.check_syntax("x@gmail.co")["suggestion"] == "x@gmail.com", "gmail.co -> gmail.com")
check(m.check_syntax("x@yahooo.com")["suggestion"] == "x@yahoo.com", "yahooo.com -> yahoo.com")
check(m.check_syntax("x@oakbridge.in")["suggestion"] is None, "a real company domain is never 'fixed'")
check(m.check_syntax("x@gmx.com")["suggestion"] is None, "short real domains near gmail are not 'fixed'")
check(m.check_syntax("info@school.edu.in")["role"], "info@ is a role address")
check(m.check_syntax("me@mailinator.com")["disposable"] and not m.check_syntax("me@mailinator.com")["ok"], "throwaway domain is invalid")

print("-- verdicts --")
ok = m.check_syntax("a@company.com")
check(m.verdict(ok, True) == "valid", "good syntax + mail server -> valid")
check(m.verdict(ok, False) == "invalid", "domain without a mail server -> invalid")
check(m.verdict(ok, None) == "risky", "lookup could not finish -> risky, not invalid")
check(m.verdict(ok, True, proven=True) == "verified", "OTP-confirmed / delivered before -> verified")
check(m.verdict(m.check_syntax("info@company.com"), True) == "risky", "role address -> risky")
check(m.verdict(ok, True, suppressed="bounced") == "suppressed", "bounced before -> suppressed, whatever else")
check(m.SEND_ORDER["verified"] < m.SEND_ORDER["valid"] < m.SEND_ORDER["risky"], "proven addresses are sent first")

print("-- SES email validation --")


def ses(overall, **ev):
    return {"MailboxValidation": {"IsValid": {"ConfidenceVerdict": overall},
                                  "Evaluations": {k: {"ConfidenceVerdict": v} for k, v in ev.items()}}}


st, rs = m.ses_verdict(ses("LOW", MailboxExists="LOW", IsRandomInput="HIGH", IsRoleAddress="LOW"))
check(st == "invalid" and "SES: mailbox does not exist" in rs and "SES: looks randomly typed" in rs
      and not any("role" in r for r in rs), f"LOW + no mailbox + random -> invalid with reasons {rs}")
check(m.ses_verdict(ses("MEDIUM", MailboxExists="MEDIUM")) == ("risky", ["SES: mailbox not confirmed"]), "MEDIUM -> risky")
check(m.ses_verdict(ses("HIGH", MailboxExists="HIGH", IsDisposable="LOW"))[0] == "valid", "HIGH -> valid")
check(m.ses_verdict(ses("LOW"))[1] == ["SES: unlikely to be deliverable"], "LOW with no detail still explains itself")
check(m.ses_verdict({}) == (None, []) and m.ses_verdict(None) == (None, []), "no verdict -> treated as not checked")
check(m.worse("valid", "invalid") == "invalid" and m.worse("risky", "valid") == "risky", "SES can only downgrade")
check(m.worse("verified", "risky") == "risky" and m.worse("valid", None) == "valid", "worse() edge cases")

print("-- risk kinds and send decisions --")
check(m.ses_details(ses("MEDIUM", MailboxExists="MEDIUM", IsRoleAddress="HIGH")) == {"overall": "MEDIUM", "mailbox": "MEDIUM", "role": True, "random": False},
      "ses_details keeps overall / mailbox / role")
check(m.risk_kind(role=True, domain="school.edu.in") == "role", "role address -> role")
check(m.risk_kind(role=False, domain="lawfirm.co.in", ses_overall="MEDIUM", mailbox="MEDIUM") == "catch_all",
      "company domain SES can't confirm -> catch-all")
check(m.risk_kind(role=False, domain="gmail.com", ses_overall="MEDIUM", mailbox="MEDIUM") == "unconfirmed",
      "Gmail is never catch-all: uncertain there means unconfirmed")
check(m.risk_kind(role=False, domain="x.com") == "unconfirmed", "no SES detail -> unconfirmed")
P = m.DEFAULT_RISK_POLICY
check(m.send_decision("verified", "", P, needs_ses=True, has_ses=False)[:2] == ("send", 0), "verified goes first, no check needed")
check(m.send_decision("valid", "", P, needs_ses=True, has_ses=False)[0] == "skip", "unproven + unchecked -> skipped, not sent blind")
check(m.send_decision("valid", "", P, needs_ses=True, has_ses=True)[:2] == ("send", 1), "checked valid -> send")
check(m.send_decision("valid", "", P, needs_ses=False, has_ses=False)[0] == "send", "SES switched off -> free checks decide")
check(m.send_decision("risky", "role", P, needs_ses=True, has_ses=True)[0] == "send", "default: role addresses are sent")
check(m.send_decision("risky", "catch_all", P, needs_ses=True, has_ses=True)[:2] == ("tail", 3), "default: catch-all goes last as the tail")
d = m.send_decision("risky", "unconfirmed", P, needs_ses=True, has_ses=True)
check(d[0] == "skip" and "unconfirmed" in d[2], "default: unconfirmed is skipped with a reason")
check(m.send_decision("risky", "unconfirmed", {"unconfirmed": "tail"}, needs_ses=True, has_ses=True)[0] == "tail", "rule is configurable")
check(m.send_decision("invalid", "", P, needs_ses=False, has_ses=False)[0] == "skip", "invalid never sent")
check(m.is_bad_domain("deadfirm.in", 3) and not m.is_bad_domain("deadfirm.in", 2), "3 hard bounces mark a company domain bad")
check(not m.is_bad_domain("gmail.com", 50), "webmail domains are never marked bad")
check(m.checks_for_budget(850, 85) == 1000 and m.checks_for_budget(0, 85) == 0 and m.checks_for_budget(100, 0) == 0, "₹ budget -> checks")
check(not m.tail_should_stop(10, 5) and m.tail_should_stop(40, 2) and not m.tail_should_stop(40, 1), "tail stops above 3% after 20 sends")

print("-- mailbox missing + status tick-boxes --")
st, rs = m.ses_verdict(ses("MEDIUM", MailboxExists="LOW"))
check(st == "invalid" and "SES: mailbox does not exist" in rs, "mailbox does not exist -> invalid even with a MEDIUM overall score")
check(m.ses_status("MEDIUM", "LOW") == "invalid" and m.ses_status("HIGH", "HIGH") == "valid" and m.ses_status("", "LOW") is None,
      "ses_status: decisive mailbox LOW; no overall -> not checked")
check(m.selected_statuses(None) == frozenset(m.SELECTABLE) and m.selected_statuses({"statuses": ["junk"]}) == frozenset(m.SELECTABLE),
      "no / junk selection -> all three (old campaigns unchanged)")
A = m.selected_statuses({"statuses": ["verified", "valid"]})
check(m.send_decision("verified", "", P, needs_ses=True, has_ses=False, allowed=A)[0] == "send", "ticked verified -> sent")
d = m.send_decision("risky", "role", P, needs_ses=True, has_ses=True, allowed=A)
check(d[0] == "skip" and "not ticked" in d[2], "risky not ticked -> skipped with the reason, even if the rule says send")
check(m.send_decision("verified", "", P, needs_ses=False, has_ses=False, allowed=frozenset({"valid"}))[0] == "skip", "verified can be unticked too")
check(m.send_decision("invalid", "", P, needs_ses=False, has_ses=False, allowed=frozenset(m.SELECTABLE))[0] == "skip", "invalid never selectable")

print("-- confidence score --")
check(m.name_matches("renu.rawat", "Renu Rawat") and m.name_matches("rrawat", "Renu Rawat") and m.name_matches("rawat.r", "Renu Rawat"),
      "name matches: full, initial+surname, surname first")
check(not m.name_matches("qqqqqqqwerty", "test") and not m.name_matches("abc", "") and not m.name_matches("xy", "Xy Z"),
      "no name / short / unrelated -> no match")
S = m.score_address
check(S({"ses": "", "mailbox": ""})["status"] == "valid", "free checks only, nothing against it -> valid (same as before)")
check(S({"ses": "HIGH", "mailbox": "HIGH"})["score"] == 90, "SES high + mailbox exists -> 90")
q = S({"ses": "MEDIUM", "mailbox": "MEDIUM", "random": True, "catch_all": False})
check(q["status"] == "invalid" and q["score"] == 15, f"qqqqqqqwerty@gmail.com pattern -> invalid ({q['score']})")
w = S({"ses": "MEDIUM", "mailbox": "MEDIUM", "catch_all": False})
check(w["status"] == "risky" and "mailbox_doubt" in w["flags"], "Gmail 'mailbox not confirmed' -> risky")
c = S({"ses": "MEDIUM", "mailbox": "MEDIUM", "catch_all": True})
check("mailbox_doubt" not in c["flags"] and c["status"] == "risky", "catch-all: unconfirmed mailbox is not held against it")
g = S({"ses": "MEDIUM", "mailbox": "MEDIUM", "catch_all": True, "domain_good": True, "name_match": True})
check(g["status"] == "valid" and g["score"] == 70, f"catch-all firm with delivery history + name match -> valid ({g['score']})")
check(S({"ses": "HIGH", "mailbox": "HIGH", "domain_bad": True})["status"] == "risky", "bad domain capped at risky")
check(S({"ses": "HIGH", "role": True}, role_ok=False)["status"] == "risky" and S({"ses": "HIGH", "role": True})["status"] == "valid",
      "role cap only when 'role as valid' is off")
check(S({"ses": "MEDIUM", "mailbox": "MEDIUM"}, adjust={"ses_medium": 20, "mailbox_doubt": 10})["status"] == "valid",
      "learned adjustments move the score")
check(S({"ses": "MEDIUM"}, thresholds={"valid": 50})["status"] == "valid", "threshold is configurable")
check(len(S({"ses": "MEDIUM", "mailbox": "MEDIUM", "random": True})["reasons"]) <= 3, "at most 3 reasons, biggest first")

print("-- self-learning --")
L = m.learn_adjustments({"random": {"sent": 100, "bounced": 20}, "name_match": {"sent": 200, "bounced": 0},
                         "catch_all": {"sent": 10, "bounced": 5}}, baseline=0.02)
check(L["random"] < -10 and L["name_match"] > 5 and "catch_all" not in L, f"bad signal down, good up, too few sends ignored {L}")
check(all(-20 <= v <= 20 for v in m.learn_adjustments({"x": {"sent": 1000, "bounced": 900}}, baseline=0.001).values()), "adjustments capped ±20")
check(m.calibrate_threshold(65, {"sent": 100, "bounced": 5}, {}) == 70, "valid band bouncing above 2% -> stricter")
check(m.calibrate_threshold(65, {"sent": 100, "bounced": 0}, {"sent": 100, "bounced": 0}) == 60, "clean risky band -> looser")
check(m.calibrate_threshold(65, {"sent": 10, "bounced": 5}, {}) == 65, "too few sends -> unchanged")
check(m.calibrate_threshold(85, {"sent": 100, "bounced": 50}, {}) == 85, "bounded")

print("-- made-up detector, svix, lists, quiet readers --")
for bad in ["xxxxxxxxxxxxxxxxxxx", "zyzqwerty1234567", "onetwothree123", "asdfgh", "rahul1234", "bcdfghjklmn"]:
    check(m.looks_made_up(bad) is not None, f"made-up: {bad} ({m.looks_made_up(bad)})")
for ok in ["renu.rawat", "khushi.mehra", "rohan.kapoor", "info", "a.sharma1990", "priya_2024", "shashi", "contact"]:
    check(m.looks_made_up(ok) is None, f"real-looking: {ok}")
check(m.score_address({"ses": "", "made_up": True})["status"] == "risky", "made-up alone -> risky, not invalid")
# Svix's own published example (docs.svix.com, manual verification)
SV = ("whsec_plJ3nmyCDGBKInavdOK15jsl", "msg_loFOjxBNrRLzqYUf", "1731705121", b'{"event_type":"ping","data":{"success":true}}')
check(m.svix_verify(*SV, "v1,rAvfW3dJ/X/qxhsaXPOyyCGmRKsaKWcsNccKXlIktD0=", now=1731705121), "svix: published example verifies")
check(m.svix_verify(*SV, "v2,xx v1,rAvfW3dJ/X/qxhsaXPOyyCGmRKsaKWcsNccKXlIktD0=", now=1731705121), "svix: any v1 in the list")
check(not m.svix_verify(*SV, "v1,rAvfW3dJ/X/qxhsaXPOyyCGmRKsaKWcsNccKXlIktD0=", now=1731705121 + 3600), "svix: old timestamp rejected (replay)")
check(not m.svix_verify(SV[0], SV[1], SV[2], SV[3] + b" ", "v1,rAvfW3dJ/X/qxhsaXPOyyCGmRKsaKWcsNccKXlIktD0=", now=1731705121), "svix: changed body rejected")
check(not m.svix_verify("whsec_other", SV[1], SV[2], SV[3], "v1,rAvfW3dJ/X/qxhsaXPOyyCGmRKsaKWcsNccKXlIktD0=", now=1731705121), "svix: wrong secret rejected")
check(m.parse_domain_list("# c\nMailinator.com\n\nbad line\nx.io # note\n") == {"mailinator.com", "x.io"}, "domain list parsing")
check(not hasattr(m, "sunset_state") and "inactive" not in m.BASE_DELTAS, "quiet readers: no rule marks or drops them (owner, 22 Dec 2026)")
check(m.mark_auto("https://www.oakbridge.in/books?x=1#a") == "https://www.oakbridge.in/books?x=1&oak_auto=1#a"
      and m.mark_auto("https://www.oakbridge.in/academy/register") == "https://www.oakbridge.in/academy/register?oak_auto=1"
      and m.mark_auto("https://amazon.in/x") == "https://amazon.in/x", "a scanner's page is marked oak_auto=1, on our site only")

print("-- auto-pause --")
check(m.should_pause(40, 5, 0) is None, "no decision on too little data")
check(m.should_pause(100, 2, 0) is None, "2% bounces is allowed")
check("bounce" in (m.should_pause(100, 3, 0) or ""), "3% bounces pauses")
check("complaint" in (m.should_pause(1000, 0, 2) or ""), "0.2% spam complaints pauses")

print("-- duplicates --")
check(m.unique_emails(["A.B@gmail.com", "ab@gmail.com", "ab+x@googlemail.com", "c@d.com"]) == ["A.B@gmail.com", "c@d.com"],
      "one Gmail inbox counted once (dots, +tags, googlemail)")

print("-- tokens --")
sig = m.sign("s3cret", "open", "send1")
check(m.check_sig("s3cret", sig, "open", "send1") and not m.check_sig("s3cret", sig, "open", "send2"), "signed links can't be swapped")
check(not m.check_sig("other", sig, "open", "send1"), "and need the server secret")

print("-- rendering --")
blocks = [
    {"type": "heading", "text": "Hi {{first_name}}"},
    {"type": "text", "text": "Read **this** [now](https://www.oakbridge.in/a?b=1&c=2) <script>x</script>"},
    {"type": "button", "label": "Shop", "url": "https://www.oakbridge.in/books"},
    {"type": "text", "text": "[bad](javascript:alert(1))"},
]
links = m.collect_links(blocks)
check(links == ["https://www.oakbridge.in/a?b=1&c=2", "https://www.oakbridge.in/books"], f"links collected in order {links}")
html_doc, text_doc = m.render_email(blocks, brand={"footer": "Oakbridge, Gurgaon"}, contact={"name": "Asha Verma"},
                                    link_for=lambda u: f"T{links.index(u)}", open_pixel="PIX", unsubscribe_url="UNSUB")
check("Hi Asha" in html_doc and "<script>" not in html_doc and "&lt;script&gt;" in html_doc, "personalised, and HTML in text is escaped")
check(re.findall(r'href="(T\d)"', html_doc) == ["T0", "T1"], "every content link is the tracked one")
check("javascript:" not in html_doc, "javascript: links are dropped")
check('src="PIX"' in html_doc and 'href="UNSUB"' in html_doc and "Unsubscribe: UNSUB" in text_doc, "open pixel + unsubscribe in HTML and text")

print("-- utm and funnel --")
check(m.add_utm("https://www.oakbridge.in/books?x=1", "abcdef123") == "https://www.oakbridge.in/books?x=1&utm_source=email&utm_medium=campaign&utm_campaign=mk-abcdef12",
      "own-site links get utm tags tying orders to the campaign")
check(m.add_utm("https://amazon.in/x", "abcdef123") == "https://amazon.in/x", "other sites are left alone")
f = m.funnel({"sent": 1000, "delivered": 980, "opened": 300, "clicked": 60, "orders": 6, "paid": 5})
check([s["count"] for s in f] == [1000, 980, 300, 60, 6, 5] and f[2]["from_prev"] == round(300 / 980, 4), "funnel steps and step conversion")

print("-- merge variables & templates (15 Oct 2026) --")
from datetime import datetime as _dt
_now = _dt(2026, 10, 15)
_p = lambda t, c: m.personalise(t, c, now=_now)  # noqa: E731
check(_p("Hi {{first_name}} {{last_name}}", {"name": "Asha  Rani Verma"}) == "Hi Asha Rani Verma", "first and last name split on spaces")
check(_p("Hi {{first_name}}", {}) == "Hi there", "no name: the variable's default")
check(_p("Hi {{ first_name | Reader }}", {}) == "Hi Reader", "per-use fallback, spaces allowed")
check(_p("{{month}} {{year}}", {}) == "October 2026", "month and year (India time)")
check(_p("Dear {{company}}!", {"name": "A"}) == "Dear !", "unknown variable is blanked, never mailed as raw braces")
check(m.unknown_variables("{{first_name}}", "{{company}} {{Company}}") == ["company"], "unknown variables are reported once")
check(_p("{{email}}", {"email": "a@b.co"}) == "a@b.co", "email")
keys = {v["key"] for v in m.VARIABLES}
used = set()
for t in m.STARTER_TEMPLATES:
    t_used = set()
    for txt in [t["subject"], t["preheader"]] + [b.get("text", "") + b.get("label", "") + b.get("url", "") for b in t["blocks"]]:
        t_used |= {x.group(1) for x in m._VAR_RE.finditer(txt)}
    # A sheet column ({{offer_link}}) only when the starter declares it in `fields`.
    check(t_used <= keys | set(t.get("fields") or {}), f"starter '{t['key']}' uses only known or declared variables ({sorted(t_used)})")
    used |= t_used
check("first_name" in used, "starters personalise")
ev = next(t for t in m.STARTER_TEMPLATES if t["key"] == "event-special-offer")
ev_used = set()
for txt in m.campaign_texts(ev):
    ev_used |= {x.group(1) for x in m._VAR_RE.finditer(txt)}
check(ev_used >= keys | {"offer_link", "pass_no"} and any(b.get("url") == "{{offer_link}}" for b in ev["blocks"] if b["type"] == "button"),
      "event offer: every built-in variable + personal {{offer_link}} (button) and {{pass_no}}")
eh, _ = m.render_email(ev["blocks"], brand={}, contact={"name": "Asha Verma", "email": "asha@x.in", "_fields": {"offer_link": "https://www.oakbridge.events/offer/o/AE78xn9Y5H?k=1", "pass_no": "ILATS26-0042"}}, link_for=lambda u: u)
check('href="https://www.oakbridge.events/offer/o/AE78xn9Y5H?k=1"' in eh and eh.count("ILATS26-0042") == 2 and "{{" not in eh,
      "event offer renders her own booking link and pass number, no raw braces")
check(len({t["key"] for t in m.STARTER_TEMPLATES}) == len(m.STARTER_TEMPLATES) >= 5, "starter templates have unique keys")

print("-- exports & clean-up (15 Oct 2026) --")
check([m.safe_cell(x) for x in ["=HYPERLINK(\"x\")", "+91 98", "-5", "@SUM(A1)", "Asha", 5, None, True]]
      == ["'=HYPERLINK(\"x\")", "'+91 98", "'-5", "'@SUM(A1)", "Asha", 5, "", "yes"], "spreadsheet formulas are neutralised")
check([m.send_outcome(x) for x in [{"status": "sent", "clicked_at": "t", "opened_at": "t"}, {"status": "sent", "opened_at": "t"},
       {"status": "sent", "delivered_at": "t"}, {"status": "bounced", "opened_at": "t"}, {"status": "skipped"},
       {"status": "sent", "unsubscribed_at": "t", "clicked_at": "t"}]]
      == ["clicked", "opened", "delivered", "bounced", "skipped", "unsubscribed"], "one outcome per recipient")
check([m.cleanup_kind(x) for x in [{"suppressed": "bounced"}, {"suppressed": "invalid (SES validation)"},
       {"email_status": "invalid"}, {"suppressed": "complained"}, {"email_consent": {"status": "unsubscribed"}},
       {"email_status": "valid", "email_consent": {"status": "subscribed"}}]]
      == ["bounced", "blocked", "invalid", "complained", "unsubscribed", ""], "clean-up groups")

print("-- risky rules after the Oct 2026 bounce spike --")
check(m.clean_policy({"unconfirmed": "send", "catch_all": "send", "role": "send"}) == {"role": "send", "catch_all": "tail", "unconfirmed": "tail"},
      "unconfirmed / catch-all can't be 'send' (lowered to send-last); role can")
check(m.send_decision("risky", "unconfirmed", {"unconfirmed": "send"}, needs_ses=False, has_ses=True)[0] == "tail", "an old saved 'send' is applied as tail")
check(m.send_decision("risky", "bad_provider", {"unconfirmed": "tail"}, needs_ses=False, has_ses=True)[0] == "skip", "a learned bad provider is always skipped")
check(m.bad_provider(100, 19) and not m.bad_provider(212, 2) and not m.bad_provider(3, 3), "bad provider: rate AND enough sends")
check(m.ses_unverifiable(25, 0) and not m.ses_unverifiable(25, 20) and not m.ses_unverifiable(5, 0), "SES-unverifiable provider")
for diag in ["smtp; 552-5.2.2 inbox is out of storage space and inactive OverQuotaPerm", "554 30 This mailbox is disabled (554.30)",
             "550-5.2.1 The email account that you tried to reach is inactive DisabledUser", "552 1 Requested mail action aborted, mailbox not found"]:
    check(m.dead_mailbox(diag), f"dead mailbox: {diag[:40]}")
check(not m.dead_mailbox("421 4.7.0 Try again later, closing connection") and not m.dead_mailbox("452 4.2.2 mailbox full"), "a temporary problem is not a dead mailbox")

print("-- spreadsheet repairs (gc and company mail.xlsx, Oct 2026) --")
for raw, want in [("sumankumar@smcindiaonline.c om", "sumankumar@smcindiaonline.com"),
                  ("sunilmalhotra@lawareassociate s.com", "sunilmalhotra@lawareassociates.com"),
                  ("rakeshmishra@mass.motherso n.com", "rakeshmishra@mass.motherson.com"),
                  ("pramod_chauhan@jindalgroup. com", "pramod_chauhan@jindalgroup.com"),
                  ("akhileshmishra@crescofutures. Com", "akhileshmishra@crescofutures.com"),
                  ("bhavikamukherjee91@gmail.co m", "bhavikamukherjee91@gmail.com"),
                  ("Rahul Rao <rahul@x.com>", "rahul@x.com"), ("mailto:a@b.co", "a@b.co"), ("a [at] b [dot] com", "a@b.com"),
                  ("a@b..com", "a@b.com"), (".a@b.com", "a@b.com"), ("a@gmail,com.", "a@gmail.com"), ("\u200bx@y.com", "x@y.com"),
                  ("“a@b.com”", "a@b.com")]:
    r = m.check_syntax(raw)
    check(r["ok"] and r["email"] == want, f"{raw!r} -> {want} (got {r['email']!r})")
r = m.check_syntax("a@b.com; c@d.com")
check(r["email"] == "a@b.com" and "c@d.com" in " ".join(r["cleaned"]), "two in one cell: first kept, the other named")
check(m.check_syntax("")["reasons"] == ["no email address in this row"], "empty cell explained plainly")
check("mmtclimited.com" in m.domain_typo_candidates("mmtckimited.com"), "one-key-off candidates include the intended domain")
check(m.closest_known("mmtckimited.com", ["mmtclimited.com", "gmail.com"]) == "mmtclimited.com", "closest working domain found")
check(m.closest_known("abc.com", ["abd.com", "abe.com"]) is None, "two equally close: no guess")
check(m.closest_known("mmtckimited.com", ["mmtclimited.in"]) is None, "a different ending is never 'corrected' to")

print()
if failed:
    print(f"{failed} assertion(s) failed")
    sys.exit(1)
print("all assertions passed")
