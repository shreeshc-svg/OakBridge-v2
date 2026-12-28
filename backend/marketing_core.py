"""Marketing — the pure parts, testable without a database or network.

  * email verification rules (syntax, typos, role / disposable addresses) and
    the final verdict that combines them with a domain (MX) lookup
  * the email-safe HTML renderer for campaign blocks
  * signed tokens for open / click / unsubscribe / confirm links
  * funnel and rate maths for the dashboard

Nothing here does I/O. marketing.py does the lookups, the database and SES.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import html
import re
from datetime import datetime
from typing import Iterable, Optional

# ------------------------------------------------------------ addresses ---
_DOT_DOMAINS = {"gmail.com", "googlemail.com"}


def normalise_email(email: str) -> str:
    """Reduce an address to the mailbox that actually receives it.

    Gmail ignores dots in the local part and everything after a '+', so
    `te.x.as@gmail.com` and `texas+3@googlemail.com` are one inbox. Used for
    de-duplication only — mail always goes to the address as given.
    (antispam.normalise_email is this same function.)
    """
    e = str(email or "").strip().lower()
    if "@" not in e:
        return e
    local, _, domain = e.partition("@")
    local = local.split("+", 1)[0]
    if domain in _DOT_DOMAINS:
        local = local.replace(".", "")
        domain = "gmail.com"
    return f"{local}@{domain}"


# Practical address syntax: what real mail systems accept and Excel sheets
# contain. Not the full RFC (quoted locals etc. never appear in a list and are
# almost always mistakes when they do).
_LOCAL = r"[a-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[a-z0-9!#$%&'*+/=?^_`{|}~-]+)*"
_DOMAIN = r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}"
EMAIL_RE = re.compile(rf"^{_LOCAL}@{_DOMAIN}$")

COMMON_DOMAINS = (
    "gmail.com", "yahoo.com", "yahoo.co.in", "yahoo.in", "hotmail.com", "outlook.com", "live.com",
    "rediffmail.com", "icloud.com", "ymail.com", "protonmail.com", "aol.com", "msn.com", "me.com",
    "zoho.com", "outlook.in", "hotmail.co.in", "live.in", "proton.me",
)
# Wrong endings on the big providers that a distance check would miss or
# misjudge (gmail.co is 1 edit from gmail.com but also a real TLD pattern).
TYPO_FIXES = {
    "gmail.co": "gmail.com", "gmail.cm": "gmail.com", "gmail.om": "gmail.com", "gmail.con": "gmail.com",
    "gmail.in": "gmail.com", "gmail.co.in": "gmail.com", "gamil.com": "gmail.com", "gmial.com": "gmail.com",
    "gmai.com": "gmail.com", "gmal.com": "gmail.com", "gnail.com": "gmail.com", "gmaill.com": "gmail.com",
    "yahoo.co": "yahoo.com", "yaho.com": "yahoo.com", "yahooo.com": "yahoo.com", "yhoo.com": "yahoo.com",
    "hotmail.co": "hotmail.com", "hotmial.com": "hotmail.com", "hotmal.com": "hotmail.com",
    "outlook.co": "outlook.com", "outlok.com": "outlook.com", "rediffmail.co": "rediffmail.com",
    "rediff.com": "rediffmail.com", "redifmail.com": "rediffmail.com", "icloud.co": "icloud.com",
}
ROLE_LOCALS = frozenset({
    "admin", "administrator", "info", "contact", "sales", "support", "help", "office", "accounts",
    "billing", "hr", "jobs", "careers", "marketing", "noreply", "no-reply", "donotreply", "postmaster",
    "webmaster", "hostmaster", "abuse", "enquiry", "enquiries", "team", "hello", "mail", "service",
    "admissions", "library", "principal", "registrar", "editor", "orders",
})
# The most common throwaway providers. Not exhaustive by design: a full list
# is thousands of domains and churns weekly; the MX + bounce layers catch the
# rest, and the admin can add more in Settings (extra_disposable).
DISPOSABLE = frozenset({
    "mailinator.com", "guerrillamail.com", "guerrillamail.info", "sharklasers.com", "10minutemail.com",
    "10minutemail.net", "tempmail.com", "temp-mail.org", "temp-mail.io", "tempmail.net", "throwawaymail.com",
    "yopmail.com", "yopmail.fr", "getnada.com", "nada.email", "dispostable.com", "trashmail.com", "trashmail.de",
    "maildrop.cc", "mintemail.com", "fakeinbox.com", "mailnesia.com", "moakt.com", "emailondeck.com",
    "spamgourmet.com", "mytemp.email", "tempail.com", "tempr.email", "discard.email", "mohmal.com",
    "burnermail.io", "mailcatch.com", "inboxkitten.com", "emailfake.com", "fakemail.net", "luxusmail.org",
    "tmpmail.org", "tmpmail.net", "mail.tm", "mailpoof.com", "getairmail.com", "anonaddy.me", "33mail.com",
    "spambox.us", "trbvm.com", "wegwerfmail.de", "einrot.com", "armyspy.com", "cuvox.de", "dayrep.com",
    "fleckens.hu", "gustr.com", "jourrapide.com", "rhyta.com", "superrito.com", "teleworm.us",
})


def levenshtein(a: str, b: str, cap: int = 3) -> int:
    if abs(len(a) - len(b)) > cap:
        return cap + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


# QWERTY neighbours, for "one key off" company-domain typos (mmtckimited.com
# -> mmtclimited.com). Used only to propose candidates; a candidate must really
# receive email before it is used (marketing._repair_domains).
_KEYS = ["qwertyuiop", "asdfghjkl", "zxcvbnm"]
_NEAR: dict = {}
for _r, _row in enumerate(_KEYS):
    for _c, _ch in enumerate(_row):
        n = set()
        for dr in (-1, 0, 1):
            rr = _r + dr
            if 0 <= rr < len(_KEYS):
                for dc in (-1, 0, 1):
                    cc = _c + dc
                    if 0 <= cc < len(_KEYS[rr]) and (dr or dc):
                        n.add(_KEYS[rr][cc])
        _NEAR[_ch] = n


def domain_typo_candidates(domain: str, limit: int = 120) -> list:
    """Plausible intended domains for one that doesn't receive mail: one key
    swapped for a neighbour, one letter dropped, two letters swapped — in the
    name only (the ending .com / .co.in is left alone)."""
    d = (domain or "").lower()
    if "." not in d:
        return []
    label, _, tld = d.partition(".")
    out, seen = [], set()

    def add(lbl):
        if lbl and lbl != label and re.match(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$", lbl):
            c = f"{lbl}.{tld}"
            if c not in seen:
                seen.add(c)
                out.append(c)
    for i, ch in enumerate(label):
        for nb in sorted(_NEAR.get(ch, ())):
            add(label[:i] + nb + label[i + 1:])
    for i in range(len(label)):
        add(label[:i] + label[i + 1:])
    for i in range(len(label) - 1):
        add(label[:i] + label[i + 1] + label[i] + label[i + 2:])
    return out[:limit]


def closest_known(domain: str, known: Iterable) -> Optional[str]:
    """A domain from `known` (ones that receive mail / we delivered to) that is
    almost certainly what was meant: same ending, 1 edit (2 for long names),
    and the only such match."""
    d = (domain or "").lower()
    tld = d.partition(".")[2]
    hits = []
    for k in known:
        k = (k or "").lower()
        if not k or k == d or k.partition(".")[2] != tld:
            continue
        dist = levenshtein(d, k, cap=2)
        if dist == 1 or (dist == 2 and len(d) >= 12):
            hits.append((dist, k))
    hits.sort()
    if not hits or (len(hits) > 1 and hits[0][0] == hits[1][0]):
        return None
    return hits[0][1]


def suggest_domain(domain: str) -> Optional[str]:
    """'gmial.com' -> 'gmail.com'. None if the domain looks intended."""
    d = domain.lower()
    if d in COMMON_DOMAINS:
        return None
    if d in TYPO_FIXES:
        return TYPO_FIXES[d]
    best, dist = None, 9
    for c in COMMON_DOMAINS:
        k = levenshtein(d, c, cap=2)
        if k < dist:
            best, dist = c, k
    # One edit on a short common domain is almost always a typo; two edits
    # only for the long ones (rediffmail.com), to avoid "fixing" real domains.
    if best and (dist == 1 or (dist == 2 and len(best) >= 10)):
        return best
    return None


_INVISIBLE = re.compile(r"[\u200b\u200c\u200d\u2060\ufeff\u00ad]")
_LOOKALIKES = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u00a0": " ",
                             "\uff20": "@", "\uff0e": ".", "\u3002": "."})


_CELL_SEP = re.compile(r"[\s,;/|]+")
# Stripped from each address found in a shared cell: separators, and the
# brackets/quotes of "Name <a@b.com>" / "(a@b.com)". A live note (Dec 2026)
# had "(casumitkansal@gmail.com" because "(" was not stripped.
_PART_STRIP = ".,;:<>()[]{}\"'`"
# The note clean_raw() leaves when it keeps the first of several addresses.
# Imports before 21 Dec 2026 dropped the rest; recover_shared_cell() reads
# them back out of this note (see marketing.adm_recover_shared_cells).
SHARED_CELL_MARK = "addresses in one cell — kept the first; also there: "
SHARED_CELL_NOTE_MAX = 80


def split_cell(raw) -> list:
    """One spreadsheet cell -> the addresses in it, in order, duplicates
    removed. A cell with one address (or anything that does not split
    cleanly into addresses with exactly one "@" each) comes back unchanged as
    [raw], so clean_raw / check_syntax judge it exactly as before.

    Since 21 Dec 2026 the importer turns every extra address into its own row
    (same name, phone, custom fields, list and consent as the cell's row) and
    each one is verified on its own; until then only the first was kept."""
    s = str(raw if raw is not None else "")
    t = _INVISIBLE.sub("", s).translate(_LOOKALIKES)
    if t.count("@") < 2:
        return [s]
    parts = [p.strip(_PART_STRIP) for p in _CELL_SEP.split(t) if "@" in p]
    if len(parts) < 2 or not all(p.count("@") == 1 and p.split("@")[0] and "." in p.split("@")[1] for p in parts):
        return [s]
    out, seen = [], set()
    for p in parts:
        if p.lower() not in seen:
            seen.add(p.lower())
            out.append(p)
    return out


def recover_shared_cell(reasons) -> tuple:
    """The addresses an old import dropped, read back from its note in a
    contact's reasons -> (addresses, cut_off). The note was cut at
    SHARED_CELL_NOTE_MAX characters, so when it is that long its last address
    may be incomplete ("abc@gmail.co" for ".com") — a wrong but well-formed
    address must never be imported, so it is returned in cut_off for a person
    to check instead."""
    for r in reasons or []:
        r = str(r)
        i = r.find(SHARED_CELL_MARK)
        if i < 0:
            continue
        tail = r[i + len(SHARED_CELL_MARK):]
        # verify_emails joins several fixes with "; " after "fixed: ".
        tail = tail.split("; ")[0]
        parts = [p.strip(_PART_STRIP) for p in tail.split(", ")]
        parts = [p for p in parts if p]
        cut = []
        if len(tail) >= SHARED_CELL_NOTE_MAX and parts:
            cut.append(parts.pop())
        good = [p for p in parts if p.count("@") == 1 and check_syntax(p)["ok"]]
        cut += [p for p in parts if p not in good]
        return good, cut
    return [], []


def clean_raw(raw) -> tuple:
    """Repair what spreadsheets do to addresses (Oct 2026: a live import had 11
    addresses split by a space, e.g. "gmail.co m", "jindalgroup. com").
    Returns (cleaned, [what was fixed]). Deterministic and safe:

    - invisible characters, non-breaking spaces, curly quotes, full-width @ / .;
    - "Name <a@b.com>" -> the address; mailto:; [at] / (at) / [dot];
    - two addresses in one cell -> the first (the rest are named in the note);
    - spaces inside the DOMAIN (a line-wrap: "gmail.co m") and around @ / dots;
      a space inside the name part ("john smith@…") is NOT guessed at — it
      stays invalid for a person to check;
    - stray punctuation at either end, "gmail,com", doubled dots."""
    s0 = str(raw or "")
    t = _INVISIBLE.sub("", s0).translate(_LOOKALIKES)
    notes = []
    m = re.search(r"<\s*([^<>\s]+@[^<>\s]+)\s*>", t)
    if m and t.strip() != m.group(0):
        t = m.group(1)
        notes.append("took the address out of “Name <address>”")
    t = t.strip().strip("<>\"'`()[]{}").strip()
    t2 = re.sub(r"^mailto:\s*", "", t, flags=re.I)
    if t2 != t:
        t = t2
        notes.append("removed “mailto:”")
    t2 = re.sub(r"\s*[\[(]\s*at\s*[\])]\s*", "@", t, flags=re.I)
    t2 = re.sub(r"\s*[\[(]\s*dot\s*[\])]\s*", ".", t2, flags=re.I)
    if t2 != t:
        t = t2
        notes.append("[at] / [dot] written out")
    if t.count("@") > 1:
        parts = [p.strip(_PART_STRIP) for p in _CELL_SEP.split(t) if "@" in p]
        if len(parts) > 1 and all(p.count("@") == 1 for p in parts):
            notes.append(f"{len(parts)} addresses in one cell — kept the first; also there: {', '.join(parts[1:])[:80]}")
            t = parts[0]
    t2 = re.sub(r"\s*@\s*", "@", t)
    t2 = re.sub(r"\s*\.\s*", ".", t2)
    if "@" in t2 and t2.count("@") == 1 and re.search(r"\s", t2.split("@")[0]):
        return t.strip().lower(), notes  # "john smith@…": not guessed at — a person checks it
    if "@" in t2 and t2.count("@") == 1:
        local, dom = t2.split("@")
        if re.search(r"\s", dom):
            dom = re.sub(r"\s+", "", dom)
        dom2 = dom.replace(",", ".")
        if dom2 != dom:
            notes.append("comma in the domain changed to a dot")
        t2 = f"{local}@{dom2}"
    if t2 != t and re.sub(r"\s+", "", t2) == re.sub(r"\s+", "", t):
        notes.append("removed spaces inside the address")
    t = t2
    t2 = t.strip(".,;: ")
    if t2 != t:
        t = t2
        notes.append("removed stray punctuation at the end")
    t2 = re.sub(r"\.{2,}", ".", t)
    if t2 != t:
        t = t2
        notes.append("removed a doubled dot")
    return t.lower(), notes


def check_syntax(raw: str) -> dict:
    """First-pass verdict on one address, no network.

    Returns {email, ok, reasons[], suggestion, role, disposable, cleaned[]}.
    `email` is repaired by clean_raw (what was changed is in `cleaned`).
    """
    e, cleaned = clean_raw(raw)
    out = {"email": e, "ok": True, "reasons": [], "suggestion": None, "role": False, "disposable": False, "cleaned": cleaned}
    if not e:
        out.update(ok=False, reasons=["no email address in this row"])
        return out
    if e.count("@") != 1 or not EMAIL_RE.match(e) or len(e) > 254 or len(e.split("@")[0]) > 64:
        why = "bad format"
        if e.count("@") == 1 and re.search(r"\s", e.split("@")[0]):
            why = "bad format — a space inside the name part (check by hand)"
        elif "@" not in e:
            why = "bad format — no @"
        out.update(ok=False, reasons=[why])
        return out
    local, domain = e.split("@")
    sug = suggest_domain(domain)
    if sug:
        out["suggestion"] = f"{local}@{sug}"
        out["reasons"].append(f"typo? {domain} -> {sug}")
    if local in ROLE_LOCALS or local.split(".")[0] in ROLE_LOCALS:
        out["role"] = True
        out["reasons"].append("role address")
    if domain in DISPOSABLE:
        out["disposable"] = True
        out["ok"] = False
        out["reasons"].append("throwaway domain")
    return out


def verdict(syntax: dict, mx: Optional[bool], *, proven: bool = False, suppressed: Optional[str] = None) -> str:
    """Combine every layer into one status.

    verified  proven real: OTP-confirmed account, delivered/opened before
    valid     good syntax and the domain receives mail
    risky     deliverable domain but role address, or a suggested typo not
              applied, or the domain lookup could not be completed
    invalid   bad syntax, throwaway, or the domain cannot receive mail
    suppressed  bounced / complained / unsubscribed earlier — never mailed
    """
    if suppressed:
        return "suppressed"
    if not syntax.get("ok"):
        return "invalid"
    if mx is False:
        return "invalid"
    if proven:
        return "verified"
    if mx is None or syntax.get("role") or syntax.get("suggestion"):
        return "risky"
    return "valid"


# Send order inside a campaign: proven first, unproven last, so bounces —
# if any — come at the end where the auto-pause can still stop the run.
SEND_ORDER = {"verified": 0, "valid": 1, "risky": 2}
SENDABLE = frozenset(SEND_ORDER)

_SEVERITY = {"verified": 0, "valid": 1, "unknown": 1, "risky": 2, "invalid": 3, "suppressed": 4}


def worse(a: str, b: Optional[str]) -> str:
    """The more cautious of two statuses. Combining our free checks with SES
    can only ever downgrade an address, never vouch for one our own checks
    already doubted (a role address stays risky even if SES says HIGH)."""
    if not b:
        return a
    return a if _SEVERITY.get(a, 1) >= _SEVERITY.get(b, 1) else b


def ses_verdict(resp: dict) -> tuple:
    """Amazon SES Email Validation (sesv2 GetEmailAddressInsights) -> (status, reasons).

    IsValid is SES's overall confidence that the address is deliverable:
    HIGH -> valid, MEDIUM -> risky (sent only if a campaign asks for risky),
    LOW -> invalid (never sent). For IsDisposable / IsRandomInput /
    IsRoleAddress the confidence is that the address IS that thing, so HIGH
    there is bad news. Returns (None, []) for a response without a verdict,
    which callers treat as "not checked" rather than guessing."""
    mv = (resp or {}).get("MailboxValidation") or {}
    overall = str((mv.get("IsValid") or {}).get("ConfidenceVerdict") or "").upper()
    ev = mv.get("Evaluations") or {}

    def lvl(k: str) -> str:
        return str((ev.get(k) or {}).get("ConfidenceVerdict") or "").upper()

    reasons = []
    if lvl("HasValidSyntax") == "LOW":
        reasons.append("SES: address format not accepted")
    if lvl("HasValidDnsRecords") == "LOW":
        reasons.append("SES: domain can't receive email")
    if lvl("MailboxExists") == "LOW":
        reasons.append("SES: mailbox does not exist")
    elif lvl("MailboxExists") == "MEDIUM":
        reasons.append("SES: mailbox not confirmed")
    if lvl("IsDisposable") == "HIGH":
        reasons.append("SES: throwaway address")
    if lvl("IsRandomInput") == "HIGH":
        reasons.append("SES: looks randomly typed")
    if lvl("IsRoleAddress") == "HIGH":
        reasons.append("SES: shared / role mailbox")
    status = ses_status(overall, lvl("MailboxExists"))
    if not status:
        return None, []
    default = {"valid": "SES: mailbox likely exists", "risky": "SES: deliverability uncertain",
               "invalid": "SES: unlikely to be deliverable"}[status]
    return status, reasons or [default]


def ses_status(overall: str, mailbox: str = "") -> Optional[str]:
    """Status from SES's levels. "Mailbox does not exist" (MailboxExists LOW)
    is decisive on its own: SES can still give such an address a MEDIUM
    overall score, but mailing it is a guaranteed bounce."""
    overall, mailbox = (overall or "").upper(), (mailbox or "").upper()
    if mailbox == "LOW":
        return "invalid" if overall else None
    return {"HIGH": "valid", "MEDIUM": "risky", "LOW": "invalid"}.get(overall)


def ses_details(resp: dict) -> dict:
    """The raw SES levels we keep beside the verdict: overall confidence,
    mailbox-exists confidence, and whether SES thinks it's a role mailbox."""
    mv = (resp or {}).get("MailboxValidation") or {}
    ev = mv.get("Evaluations") or {}

    def lvl(k: str) -> str:
        return str((ev.get(k) or {}).get("ConfidenceVerdict") or "").upper()

    return {"overall": str((mv.get("IsValid") or {}).get("ConfidenceVerdict") or "").upper(),
            "mailbox": lvl("MailboxExists"), "role": lvl("IsRoleAddress") == "HIGH",
            "random": lvl("IsRandomInput") == "HIGH"}


# Big free-mail providers answer mailbox checks definitively, so "uncertain"
# there means uncertain. Company / college servers often accept ANY address
# (catch-all), which is why SES can't confirm the mailbox — a different risk.
# They are also never "learned" as bad domains: three typo'd Gmail addresses
# say nothing about Gmail.
WEBMAIL = frozenset(COMMON_DOMAINS) | {"googlemail.com", "rediff.com"}
RISK_KINDS = ("role", "catch_all", "unconfirmed")
DEFAULT_RISK_POLICY = {"role": "send", "catch_all": "tail", "unconfirmed": "skip"}
# Unconfirmed and catch-all addresses can no longer be mixed into the main send
# ("send"): the most they get is the tail — small batches after everyone
# confirmed, stopping itself on bounces. A live campaign in Oct 2026 sent 475
# unconfirmed Yahoo/Rediff/old-company addresses with "send" and bounced ~10%,
# AWS's pause line. Role addresses may still be sent.
TAIL_ONLY_KINDS = frozenset({"catch_all", "unconfirmed"})
# A provider (gmail.com, yahoo.co.in, a company domain…) whose UNPROVEN
# addresses bounce this much, over at least this many sends, is learned as a
# bad provider: its unproven addresses are skipped until proven another way.
PROVIDER_MIN_SENDS = 20
PROVIDER_MAX_BOUNCE = 0.08
# SES can't confirm mailboxes at some providers (Yahoo, Rediff…): after this
# many paid checks with almost no confirmed answer, stop paying for that provider.
UNVERIFIABLE_MIN_CHECKS = 20
UNVERIFIABLE_MAX_CONFIRMED = 0.05


def clean_policy(pol: Optional[dict]) -> dict:
    """The risky-address rules as they are APPLIED: defaults filled in, and
    'send' lowered to 'tail' for the tail-only kinds (older saved settings)."""
    out = dict(DEFAULT_RISK_POLICY)
    for k, v in (pol or {}).items():
        if k in RISK_KINDS and v in ("send", "tail", "skip"):
            out[k] = v
    for k in TAIL_ONLY_KINDS:
        if out.get(k) == "send":
            out[k] = "tail"
    return out


def bad_provider(sent: int, bounced: int) -> bool:
    """Learned from our own sends to unproven addresses at one provider."""
    return sent >= PROVIDER_MIN_SENDS and bounced / max(sent, 1) > PROVIDER_MAX_BOUNCE


def ses_unverifiable(checks: int, confirmed: int) -> bool:
    """SES keeps answering "can't confirm" for this provider: checks there buy nothing."""
    return checks >= UNVERIFIABLE_MIN_CHECKS and confirmed / max(checks, 1) < UNVERIFIABLE_MAX_CONFIRMED


# Bounces some providers label "Transient" but which mean the mailbox is dead:
# Gmail's "inactive / out of storage" (OverQuotaPerm, 5.2.1 DisabledUser) and
# Yahoo's "mailbox is disabled" (554.30). Retrying them three times is three
# more bounces on our record.
_DEAD_MAILBOX_RE = re.compile(r"OverQuotaPerm|DisabledUser|\binactive\b|mailbox is disabled|554\.30|"
                              r"5\.2\.1|mailbox not found|does not exist|NoSuchUser|RecipientNotFound|user unknown", re.I)


def dead_mailbox(diagnostic: str) -> bool:
    return bool(_DEAD_MAILBOX_RE.search(diagnostic or ""))


def risk_kind(*, role: bool, domain: str, ses_overall: str = "", mailbox: str = "") -> str:
    """Why a 'risky' address is risky, so each kind can get its own rule."""
    if role:
        return "role"
    if ses_overall == "MEDIUM" and mailbox in ("MEDIUM", "") and (domain or "").lower() not in WEBMAIL:
        return "catch_all"
    return "unconfirmed"


SELECTABLE = ("verified", "valid", "risky")


def selected_statuses(audience: Optional[dict]) -> frozenset:
    """Which address statuses a campaign goes to (the admin's tick-boxes).
    Missing / empty / junk -> all three, so older campaigns behave as before."""
    got = frozenset(x for x in ((audience or {}).get("statuses") or []) if x in SELECTABLE)
    return got or frozenset(SELECTABLE)


def send_decision(status: str, kind: str, policy: Optional[dict], *, needs_ses: bool, has_ses: bool,
                  allowed: Optional[frozenset] = None) -> tuple:
    """-> (action, priority, reason) for one recipient when a campaign is
    prepared. action: 'send' | 'tail' (sent last, stops itself if it bounces)
    | 'skip' (recorded with the reason, never sent). Lower priority goes first.
    `allowed` = the statuses ticked for this campaign; the status used is the
    one AFTER the pre-send check."""
    if status in ("invalid", "suppressed"):
        return "skip", 9, f"address {status}"
    if allowed is not None and status in SELECTABLE and status not in allowed:
        return "skip", 9, f"{status} — not ticked for this campaign"
    if status == "verified":
        return "send", 0, ""
    if needs_ses and not has_ses:
        return "skip", 9, "mailbox not checked (monthly budget used up or AWS unavailable)"
    if status == "valid":
        return "send", 1, ""
    if status == "risky":
        if kind == "bad_provider":
            return "skip", 9, "risky (provider bounces too often for unconfirmed addresses) — skipped"
        act = clean_policy(policy).get(kind) or DEFAULT_RISK_POLICY.get(kind, "skip")
        if act == "send":
            return "send", 2, ""
        if act == "tail":
            return "tail", 3, ""
        return "skip", 9, f"risky ({(kind or 'unconfirmed').replace('_', ' ')}) — skipped by rule"
    return "skip", 9, "address not checked"


# ----------------------------------------------------------- scoring ---
# Every not-yet-proven address gets a 0-100 confidence score from the
# evidence we have; the score — not one signal — decides valid / risky /
# invalid. Base deltas are a starting point; learn_adjustments() nudges each
# signal from real bounce outcomes (bounded, minimum sample sizes).
BASE_DELTAS = {
    "ses_high": 20, "ses_medium": -15, "mailbox_high": 5, "mailbox_doubt": -10, "catch_all": -5,
    "random": -25, "domain_good": 15, "domain_bad": -30, "name_match": 10, "no_ses": 0,
    "made_up": -20,
}
SIGNAL_LABELS = {
    "ses_high": "SES: deliverable", "ses_medium": "SES: uncertain", "mailbox_high": "SES: mailbox exists",
    "mailbox_doubt": "SES: mailbox not confirmed", "catch_all": "domain accepts any address",
    "random": "looks randomly typed", "domain_good": "this domain receives our email",
    "domain_bad": "this domain bounced 3+ addresses", "name_match": "name matches the address",
    "no_ses": "no mailbox check", "made_up": "looks made-up",
}
DEFAULT_THRESHOLDS = {"valid": 65, "invalid": 35}
START_SCORE = 65  # format + mail server + not throwaway: passes the free checks


def name_matches(local: str, name: str) -> bool:
    """'renu.rawat', 'rrawat', 'renu_r', 'rawat.renu' for 'Renu Rawat'.
    A real person's address usually contains their name; a typo'd or made-up
    one usually doesn't."""
    parts = [p for p in re.split(r"[^a-z]+", (name or "").lower()) if len(p) >= 3]
    loc = re.sub(r"[^a-z]", "", (local or "").lower().split("+")[0])
    if not parts or len(loc) < 3:
        return False
    if any(p in loc for p in parts):
        return True
    first, last = parts[0], parts[-1]
    return len(parts) >= 2 and (loc.startswith(first[0] + last) or loc.startswith(last + first[0]))


def score_address(signals: dict, *, adjust: Optional[dict] = None, thresholds: Optional[dict] = None,
                  role_ok: bool = True) -> dict:
    """signals: {ses: 'HIGH'|'MEDIUM'|'', mailbox: 'HIGH'|'MEDIUM'|'', catch_all: True|False|None,
    random: bool, role: bool, domain_good: bool, domain_bad: bool, name_match: bool}
    -> {score, status ('valid'|'risky'|'invalid'), flags[], reasons[]}.
    Hard facts (mailbox missing, throwaway, bounced before) are decided before
    this and never reach it. Role addresses and bad domains are capped at
    risky whatever the score: those are rules, not evidence."""
    adjust = adjust or {}
    th = {**DEFAULT_THRESHOLDS, **(thresholds or {})}
    flags = []
    ses, mailbox = (signals.get("ses") or "").upper(), (signals.get("mailbox") or "").upper()
    if ses == "HIGH":
        flags.append("ses_high")
    elif ses == "MEDIUM":
        flags.append("ses_medium")
    else:
        flags.append("no_ses")
    if mailbox == "HIGH":
        flags.append("mailbox_high")
    elif mailbox == "MEDIUM" and signals.get("catch_all") is not True:
        # At a catch-all domain "can't confirm the mailbox" says nothing; at a
        # domain that does confirm mailboxes it is a real doubt.
        flags.append("mailbox_doubt")
    if signals.get("catch_all") is True:
        flags.append("catch_all")
    for f in ("random", "domain_good", "domain_bad", "name_match", "made_up"):
        if signals.get(f):
            flags.append(f)
    score, reasons = START_SCORE, []
    for f in flags:
        d = BASE_DELTAS.get(f, 0) + int(adjust.get(f, 0))
        score += d
        if d:
            reasons.append((d, f"{'+' if d > 0 else '−'}{abs(d)} {SIGNAL_LABELS.get(f, f)}"))
    score = max(0, min(100, score))
    status = "valid" if score >= th["valid"] else "risky" if score >= th["invalid"] else "invalid"
    if status == "valid" and (signals.get("domain_bad") or (signals.get("role") and not role_ok)):
        status = "risky"
    reasons.sort(key=lambda x: -abs(x[0]))
    return {"score": score, "status": status, "flags": flags, "reasons": [r for _, r in reasons[:3]]}


def learn_adjustments(flag_stats: dict, *, baseline: float, min_sent: int = 30, cap: int = 20, k: float = 8.0) -> dict:
    """Self-learning, kept simple and bounded. For each signal: how often did
    addresses carrying it hard-bounce, compared with all sends? Twice the
    usual bounce rate -> about -8 points; half -> about +8; capped at ±cap,
    and nothing changes below min_sent sends (no learning from noise).
    flag_stats = {flag: {"sent": n, "bounced": b}}."""
    import math
    out = {}
    base = max(float(baseline), 0.002)
    for flag, st in (flag_stats or {}).items():
        n, b = int(st.get("sent", 0)), int(st.get("bounced", 0))
        if n < min_sent:
            continue
        rate = (b + base * 10) / (n + 10)          # smoothed towards the baseline
        adj = -k * math.log2(max(rate, 0.0005) / base)
        out[flag] = int(max(-cap, min(cap, round(adj))))
    return out


def calibrate_threshold(current: int, valid_band: dict, risky_band: dict, *, target: float = 0.02,
                        lo: int = 55, hi: int = 85, step: int = 5, min_sent: int = 50) -> int:
    """Move the 'valid' line from what actually bounced: if addresses we
    called valid bounce above target, be stricter; if the risky band turns out
    clean (under half the target), be looser. One step at a time, bounded."""
    vn, vb = int(valid_band.get("sent", 0)), int(valid_band.get("bounced", 0))
    rn, rb = int(risky_band.get("sent", 0)), int(risky_band.get("bounced", 0))
    if vn >= min_sent and vb / vn > target:
        current += step
    elif rn >= min_sent and rb / rn < target / 2:
        current -= step
    return max(lo, min(hi, current))


_KEYBOARD_ROWS = ("qwertyuiop", "asdfghjkl", "zxcvbnm", "1234567890")
_NUMBER_WORDS = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")


def looks_made_up(local: str) -> Optional[str]:
    """Free 'is this a made-up address?' check on the part before the @.
    Returns the reason, or None. Lowers the score; never decides on its own
    (some real people do use rahul1234@…)."""
    loc = (local or "").lower().split("+")[0]
    letters = re.sub(r"[^a-z]", "", loc)
    if re.search(r"(.)\1{4,}", loc):
        return "one character repeated"
    for row in _KEYBOARD_ROWS:
        for i in range(len(row) - 4):
            w = row[i:i + 5]
            if w in loc or w[::-1] in loc:
                return "keyboard run"
    for i in range(len(loc) - 3):
        seg = loc[i:i + 4]
        if seg.isdigit():
            d = [int(c) for c in seg]
            if all(d[k + 1] - d[k] == 1 for k in range(3)) or all(d[k] - d[k + 1] == 1 for k in range(3)) or len(set(seg)) == 1:
                return "number run"
    if sum(1 for w in _NUMBER_WORDS if w in letters) >= 3:
        return "spelled-out numbers"
    if len(letters) >= 8 and sum(c in "aeiou" for c in letters) / len(letters) < 0.15:
        return "no vowels — random letters"
    return None


def svix_verify(secret: str, msg_id: str, timestamp: str, body: bytes, signature_header: str, *,
                now: Optional[float] = None, tolerance: int = 300) -> bool:
    """Svix / Standard Webhooks signature check (Resend signs webhooks this
    way): HMAC-SHA256 over "id.timestamp.body" with the base64 secret after
    'whsec_', compared in constant time against any 'v1,<sig>' in the header,
    and the timestamp must be within `tolerance` seconds (replay guard)."""
    import time as _t
    try:
        ts = int(timestamp)
    except (TypeError, ValueError):
        return False
    if abs((now if now is not None else _t.time()) - ts) > tolerance:
        return False
    try:
        key = base64.b64decode((secret or "").split("_", 1)[-1])
    except (ValueError, TypeError):
        return False
    if not key or not msg_id:
        return False
    signed = f"{msg_id}.{timestamp}.".encode() + (body or b"")
    expected = base64.b64encode(hmac.new(key, signed, hashlib.sha256).digest()).decode()
    for part in (signature_header or "").split():
        ver, _, sig = part.partition(",")
        if ver == "v1" and hmac.compare_digest(sig, expected):
            return True
    return False


def parse_domain_list(text: str) -> set:
    """One domain per line, '#' comments, blanks ignored, lowercased."""
    out = set()
    for line in (text or "").splitlines():
        d = line.split("#", 1)[0].strip().lower()
        if d and "." in d and " " not in d:
            out.add(d)
    return out


def is_bad_domain(domain: str, hard_bounced: int, threshold: int = 3) -> bool:
    """A company domain where several different addresses hard-bounced is
    probably dead or rejecting us; new addresses there become risky."""
    return (domain or "").lower() not in WEBMAIL and hard_bounced >= threshold


def checks_for_budget(budget_inr: float, usd_inr: float, usd_per_check: float = 0.01) -> int:
    """₹ monthly budget -> how many SES checks it buys."""
    try:
        if usd_inr <= 0 or budget_inr <= 0:
            return 0
        return int(float(budget_inr) / (usd_per_check * float(usd_inr)))
    except (TypeError, ValueError):
        return 0


def tail_should_stop(sent: int, bounced: int, *, max_rate: float = 0.03, min_sent: int = 20) -> bool:
    """The catch-all tail stops itself (without pausing the campaign) once
    enough of it has gone out to judge and its bounces pass the limit."""
    return sent >= min_sent and bounced / max(sent, 1) > max_rate


def should_pause(sent: int, bounced: int, complained: int, *, min_sent: int = 50,
                 max_bounce: float = 0.02, max_complaint: float = 0.001) -> Optional[str]:
    """Stop a campaign before it can hurt the sender reputation. Amazon starts
    reviewing an account around 5% bounces / 0.1% complaints; we stop at 2%
    bounces (or any complaint rate above 0.1%) once there is enough signal."""
    if sent < min_sent:
        return None
    if bounced / sent > max_bounce:
        return f"bounce rate {bounced / sent:.1%} is above {max_bounce:.0%}"
    if complained / sent > max_complaint:
        return f"spam-complaint rate {complained / sent:.2%} is above {max_complaint:.1%}"
    return None


# --------------------------------------------------------------- tokens ---
def sign(secret: str, *parts: str) -> str:
    msg = "|".join(parts).encode()
    return base64.urlsafe_b64encode(hmac.new(secret.encode(), msg, hashlib.sha256).digest()[:18]).decode().rstrip("=")


def check_sig(secret: str, sig: str, *parts: str) -> bool:
    return hmac.compare_digest(sign(secret, *parts), sig or "")


# ------------------------------------------------------------ rendering ---
def _esc(s) -> str:
    return html.escape(str(s or ""), quote=True)


def inline_md(s: str) -> str:
    """**bold**, *italic* and [text](https://link) in text blocks; everything
    else is escaped. Links are http(s)/mailto only."""
    t = _esc(s)
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"(?<!\*)\*(?!\*)(.+?)\*(?!\*)", r"<em>\1</em>", t)

    def link(m):
        url = html.unescape(m.group(2))
        if not re.match(r"^(https?://|mailto:)", url, re.I):
            return m.group(1)
        return f'<a href="{_esc(url)}" style="color:#002B5C;text-decoration:underline">{m.group(1)}</a>'

    t = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, t)
    return t.replace("\n", "<br>")


# Merge variables for campaigns and templates. Shown to the admin (Templates
# tab, campaign editor) from this one list, so the help text can never offer a
# variable the renderer does not fill.
#   key: what goes between {{ }}; default: used when the contact has no value.
# A fallback can be given per use: {{first_name|Reader}}.
VARIABLES = [
    {"key": "first_name", "label": "First name", "default": "there", "example": "Asha"},
    {"key": "last_name", "label": "Last name", "default": "", "example": "Verma"},
    {"key": "name", "label": "Full name", "default": "there", "example": "Asha Verma"},
    {"key": "email", "label": "Email address", "default": "", "example": "asha@example.com"},
    {"key": "month", "label": "Current month", "default": "", "example": "October"},
    {"key": "year", "label": "Current year", "default": "", "example": "2026"},
]
_VAR_RE = re.compile(r"\{\{\s*([a-z_]+)\s*(?:\|\s*([^}]*?)\s*)?\}\}", re.I)
_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December"]


def variable_values(contact: dict, now=None) -> dict:
    """{key: value} for one recipient; "" when unknown (the default applies)."""
    from datetime import datetime, timedelta, timezone
    now = now or (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30))   # India time
    name = re.sub(r"\s+", " ", (contact.get("name") or "")).strip()
    parts = name.split(" ") if name else []
    return {"first_name": parts[0] if parts else "", "last_name": " ".join(parts[1:]) if len(parts) > 1 else "",
            "name": name, "email": (contact.get("email") or "").strip(),
            "month": _MONTHS[now.month - 1], "year": str(now.year)}


def personalise(text: str, contact: dict, now=None, url: bool = False) -> str:
    """Fill {{variables}}. {{first_name|Reader}} uses "Reader" when there is no
    first name; otherwise the variable's own default. An unknown {{thing}} is
    removed rather than mailed to thousands of people as raw braces.

    Custom fields (a CSV column kept at import — offer_link, pass_no …) come
    from contact["_fields"], put there by the sender for THIS campaign's
    lists (marketing.contact_fields). They never override a built-in
    variable: a sheet with a "first_name" column can't change how names work."""
    if not text or "{{" not in text:
        return text or ""
    vals = {**{k: str(v) for k, v in (contact.get("_fields") or {}).items()}, **variable_values(contact, now)}
    defaults = {v["key"]: v["default"] for v in VARIABLES}

    def sub(m):
        key, fallback = m.group(1).lower(), m.group(2)
        if url:
            # INSIDE a link (…?email={{email}}&name={{name}}): percent-encoded,
            # so "Asha Verma" / "a+b@x.in" / "R&D" can't break the link or add
            # a parameter of their own; and no friendly default — a form must
            # not arrive pre-filled with name=there.
            from urllib.parse import quote
            v = vals.get(key) or (fallback or "")
            return quote(str(v), safe="")
        if key not in vals:
            return fallback or ""
        return vals[key] or (fallback if fallback is not None else defaults.get(key, ""))

    return _VAR_RE.sub(sub, text)


def unknown_variables(*texts: str, extra: Iterable[str] = ()) -> list:
    """{{names}} used that the renderer does not know — shown as a warning.
    `extra`: custom field keys the campaign's lists carry (CSV columns)."""
    known = {v["key"] for v in VARIABLES} | set(extra or ())
    out = []
    for t in texts:
        for m in _VAR_RE.finditer(t or ""):
            k = m.group(1).lower()
            if k not in known and k not in out:
                out.append(k)
    return out


# ---------------------------------------------------------- custom fields ---
#
# Columns of an imported sheet beyond email / name / phone are kept PER LIST
# (marketing.mk_list_fields) and become {{variables}} for campaigns sent to
# that list: a personal payment link ({{offer_link}}), an event-pass serial
# number ({{pass_no}}), a seat, a ticket type.
#
# Per list, not per contact: the same customer can be on the Law Summit list
# with pass 0042 and on the Book Fair list with pass 0107, and a campaign to
# one list must never print the other's number.
RESERVED_FIELDS = {v["key"] for v in VARIABLES} | {"unsubscribe", "phone", "mobile", "whatsapp"}
MAX_FIELDS = 20
FIELD_VALUE_MAX = 500
# A key that names something meant to be ONE PER PERSON. Two people with the
# same serial number or the same payment link is a mistake in the sheet, and
# mailing it would sell one pass twice — so a duplicate blocks the send.
_UNIQUE_HINT = re.compile(r"(serial|pass|ticket|seat|code|link|url|number|_no$|^no$|_id$|^id$)")


def field_key(header: str) -> str:
    """'Offer Link' -> 'offer_link'; 'Pass No.' -> 'pass_no'. "" if unusable."""
    k = re.sub(r"[^a-z0-9]+", "_", (header or "").strip().lower()).strip("_")[:30]
    if not k or not k[0].isalpha() or k in RESERVED_FIELDS:
        return ""
    return k


def is_link(v: str) -> bool:
    return bool(re.match(r"^https?://[^\s<>\"]+$", (v or "").strip(), re.I))


def should_be_unique(key: str, values: Iterable[str] = ()) -> bool:
    vals = [v for v in values if v]
    return bool(_UNIQUE_HINT.search(key)) or (bool(vals) and all(is_link(v) for v in vals))


def resolve_url(u: str, contact: dict) -> str:
    """A link that may hold a {{variable}} ("{{offer_link}}", or
    "https://pay.example/{{pass_no}}"), filled for one recipient. Anything
    that doesn't come out as a plain http(s) link is dropped to "" — a
    sheet cell can never become a javascript: link or a half-built URL; the
    sender skips that person instead (marketing.missing_fields)."""
    if not u or "{{" not in u:
        return u or ""
    # The whole link is one field ({{offer_link}}): its value IS the URL, used
    # as is. Otherwise the variables sit inside a link we wrote
    # (https://www.oakbridge.events/offer/o/…?email={{email}}&name={{name}})
    # and each value is percent-encoded into it.
    whole = _VAR_RE.fullmatch(u.strip())
    out = personalise(u, contact, url=not whole).strip()
    return out if is_link(out) else ""


def used_fields(texts: Iterable[str], custom: Iterable[str]) -> dict:
    """{key: required?} for the custom fields a campaign uses. Required =
    used at least once WITHOUT a fallback ({{pass_no|TBC}} isn't)."""
    custom = set(custom or ())
    out: dict = {}
    for t in texts:
        for m in _VAR_RE.finditer(t or ""):
            k = m.group(1).lower()
            if k in custom:
                out[k] = out.get(k, False) or m.group(2) is None
    return out


def campaign_texts(c: dict) -> list:
    """Everything in a campaign a {{variable}} can appear in, links included."""
    texts = [c.get("subject") or "", c.get("preheader") or ""]
    for b in c.get("blocks") or []:
        texts += [b.get(k) or "" for k in ("text", "label", "url", "kicker", "body", "when", "where", "note")]
    return texts


# -------------------------------------------------------- people search ---
#
# "Who got what, when" (marketing_people.py): find a person by any part of
# their name, email or phone, the way the team actually has it in hand —
# "rastogi", "shivam1292", "98100 12345", "+91-9810012345".
PEOPLE_Q_MAX = 100


def people_terms(q: str) -> dict:
    """The parsed search: {"text", "words", "digits"}; empty text = no search."""
    text = " ".join(str(q or "").split())[:PEOPLE_Q_MAX]
    return {"text": text, "words": [w for w in re.split(r"\s+", text) if w], "digits": re.sub(r"\D", "", text)}


def people_filter(q: str) -> Optional[dict]:
    """Mongo filter for contacts matching the search, or None (too short).

    Any of: the email contains what was typed; EVERY word is in the name
    ("shivam rastogi" and "rastogi shivam" both work); the phone contains the
    digits typed (4+), whatever separators either side used. All patterns
    are escaped — a typed "(" or "+" is a character, never regex syntax."""
    t = people_terms(q)
    if len(t["text"]) < 2:
        return None
    ors: list = [{"email": {"$regex": re.escape(t["text"]), "$options": "i"}}]
    if t["words"]:
        ors.append({"$and": [{"name": {"$regex": re.escape(w), "$options": "i"}} for w in t["words"]]})
    if len(t["digits"]) >= 4:
        # 4+ digits anywhere: "9810012345" finds "+91 98100 12345". A typed
        # country code ("+91 98100 12345") is dropped, so it still finds a
        # number stored without one.
        d = t["digits"][-10:] if len(t["digits"]) > 10 else t["digits"]
        ors.append({"phone": {"$regex": r"\D*".join(d)}})
    return {"$or": ors}


def people_rank(contact: dict, q: str) -> tuple:
    """Sort key: exact email, email starting with it, name starting with
    it, phone match, then the rest — alphabetical within each."""
    t = people_terms(q)
    ql = t["text"].lower()
    email = (contact.get("email") or "").lower()
    name = (contact.get("name") or "").lower()
    phone = re.sub(r"\D", "", contact.get("phone") or "")
    if email == ql:
        r = 0
    elif email.startswith(ql):
        r = 1
    elif name.startswith(ql):
        r = 2
    elif len(t["digits"]) >= 4 and t["digits"][-10:] in phone:
        r = 3
    else:
        r = 4
    return (r, name or email)


# Starter templates: read-only, always available. "Use" makes a campaign from
# one; "Duplicate" makes an editable copy in the team's own templates. Links
# point at real site pages; book blocks are left for the admin to pick.
STARTER_TEMPLATES = [
    {"key": "for-you", "name": "Latest releases — picked for each reader",
     "description": "Each person gets the new releases closest to what they bought, carted or asked about.",
     "subject": "{{first_name|Reader}}, new books we think you'll like", "preheader": "Fresh from our press — chosen for you",
     "blocks": [{"type": "heading", "text": "New for you, {{first_name|reader}}"},
                {"type": "text", "text": "We've just published a few titles we think fit what you read. Here they are:"},
                {"type": "for_you", "text": "Picked for you", "count": 3},
                {"type": "button", "label": "See all new releases", "url": "https://www.oakbridge.in/books?new_release=true"}]},
    {"key": "new-release", "name": "New release", "description": "Announce one new book.",
     "subject": "New from Oakbridge: [book title]", "preheader": "Out now — {{first_name|you}} heard it here first",
     "blocks": [{"type": "heading", "text": "Just published"},
                {"type": "text", "text": "Hi {{first_name}}, our newest title is out today. Here is why we think you'll want it:"},
                {"type": "book"},
                {"type": "text", "text": "**Who it's for:** …\n**What's inside:** …"},
                {"type": "button", "label": "Get your copy", "url": "https://www.oakbridge.in/books"}]},
    {"key": "monthly-roundup", "name": "Monthly round-up", "description": "Several books and news for the month.",
     "subject": "Oakbridge in {{month}}: new books and what's coming", "preheader": "Our {{month}} {{year}} picks",
     "blocks": [{"type": "heading", "text": "{{month}} at Oakbridge"},
                {"type": "text", "text": "Hi {{first_name}}, here's what we published this month and what's coming next."},
                {"type": "book"}, {"type": "book"}, {"type": "book"},
                {"type": "divider"},
                {"type": "text", "text": "**Coming soon:** …"},
                {"type": "button", "label": "See all new books", "url": "https://www.oakbridge.in/books"}]},
    {"key": "event-invite", "name": "Event invitation", "description": "Invite readers to a launch, talk or summit.",
     "subject": "You're invited: [event name]", "preheader": "[date] · [city / online]",
     "blocks": [{"type": "heading", "text": "You're invited, {{first_name}}"},
                {"type": "text", "text": "**What:** …\n**When:** …\n**Where:** …"},
                {"type": "image"},
                {"type": "button", "label": "Reserve your place", "url": "https://www.oakbridge.in/events"}]},
    {"key": "offer", "name": "Offer / discount", "description": "A time-limited price or coupon.",
     "subject": "{{first_name|Readers}}, [offer] until [date]", "preheader": "Use code [CODE] at checkout",
     "blocks": [{"type": "heading", "text": "[Offer headline]"},
                {"type": "text", "text": "Hi {{first_name}}, until **[date]** use code **[CODE]** at checkout. [Terms in one line.]"},
                {"type": "book"},
                {"type": "button", "label": "Shop the offer", "url": "https://www.oakbridge.in/books"}]},
    {"key": "author-spotlight", "name": "Author spotlight", "description": "Introduce an author and their books.",
     "subject": "Meet [author name]", "preheader": "The person behind [book title]",
     "blocks": [{"type": "heading", "text": "Meet [author name]"},
                {"type": "image"},
                {"type": "text", "text": "Hi {{first_name}}, [two or three lines about the author and why their work matters]."},
                {"type": "book"},
                {"type": "button", "label": "All books by [author]", "url": "https://www.oakbridge.in/authors"}]},
    # Event special offer (Nov 2026): each person's own booking link comes
    # from the list's sheet — import it with an "Offer Link" column. `fields`
    # names the sheet columns a starter needs (key -> an example for the
    # preview); a campaign to a list without that column can't be sent
    # (unknown variable), so nobody gets a "Book now" button with no link.
    # Every built-in variable is used, each where a blank still reads well.
    {"key": "event-special-offer", "name": "Event special offer — personal booking link",
     "description": "India Law, AI & Tech Summit 2026 Delegate Pass at ₹7,999. Needs a list imported with “Offer Link” and “Pass No” columns ({{offer_link}}, {{pass_no}}).",
     "fields": {"offer_link": "https://www.oakbridge.events/offer/o/AE78xn9Y5H", "pass_no": "ILATS26-0001"},
     "subject": "{{first_name|Hello}}, your Delegate Pass at ₹7,999 — India Law, AI & Tech Summit 2026",
     "preheader": "A special price reserved for {{name|you}} · Saturday 28 November, Shangri-La Eros, New Delhi",
     "blocks": [{"type": "heading", "text": "{{first_name|Hello}}, a special price for you"},
                {"type": "text", "text": "We'd love to see you at the **India Law, AI & Tech Summit 2026** — **Saturday, 28 November 2026** at "
                                         "**Shangri-La Eros, New Delhi**.\n\nAs one of our readers, you can book your "
                                         "**Delegate Pass at the special price of ₹7,999** — up to 5 passes."},
                {"type": "text", "text": "Your pass no.: **{{pass_no}}**\nPass holder: **{{first_name|(add your name on the booking page)}} {{last_name}}**\nPasses are emailed to: **{{email}}**\n\n"
                                         "Your booking page is personal to you. Your pass is confirmed and emailed "
                                         "as soon as your payment goes through."},
                {"type": "button", "label": "Book pass {{pass_no}} — ₹7,999", "url": "{{offer_link}}"},
                {"type": "text", "text": "Offer valid until **28 November 2026**. Questions? Call +91 88003 37299 or simply reply to this email."},
                {"type": "divider"},
                {"type": "text", "text": "This personal offer was sent to {{email}} in {{month}} {{year}} because you're part of the Oakbridge community."}]},
    {"key": "welcome", "name": "Welcome", "description": "First email to a new subscriber.",
     "subject": "Welcome to Oakbridge, {{first_name|there}}", "preheader": "What to expect from us",
     "blocks": [{"type": "heading", "text": "Welcome, {{first_name}}"},
                {"type": "text", "text": "Thanks for joining. We'll write when there's a new book, an event or an offer worth your time — no more than a few times a month."},
                {"type": "button", "label": "Browse the bookstore", "url": "https://www.oakbridge.in/books"}]},
]


# ------------------------------------------------- "Picked for you" ---
def pick_for_you(profile: dict, pool: list, n: int = 3) -> list:
    """Latest releases chosen for ONE reader from what they bought and showed
    interest in. Pure, so it is tested directly.

    profile: {"bought": set(book ids), "interest": set(book ids from cart /
              notify-me), "authors": {name: weight}, "subjects": {...},
              "categories": {...}}  — weights = how often it appeared.
    pool:    latest releases, NEWEST FIRST (each {id, author, subject, category, …}).

    Never a book they already bought. Scored: a book they put in a cart or
    asked to be told about (+6), same author (+3 x weight), same subject (+2 x),
    same category (+1 x); ties keep newest first. Fewer than `n` matches are
    topped up with the newest releases, so everyone gets a full email."""
    bought = set(profile.get("bought") or ())
    interest = set(profile.get("interest") or ())
    A, S, C = profile.get("authors") or {}, profile.get("subjects") or {}, profile.get("categories") or {}
    scored = []
    for i, b in enumerate(pool or []):
        if not b or b.get("id") in bought:
            continue
        sc = (6 if b.get("id") in interest else 0) + 3 * A.get((b.get("author") or "").strip().lower(), 0) \
            + 2 * S.get((b.get("subject") or "").strip().lower(), 0) + C.get((b.get("category") or "").strip().lower(), 0)
        scored.append((-sc, i, b))
    scored.sort(key=lambda t: (t[0], t[1]))
    matched = [b for sc, _, b in scored if sc < 0][:n]
    if len(matched) < n:
        seen = {b.get("id") for b in matched}
        matched += [b for _, _, b in sorted(scored, key=lambda t: t[1]) if b.get("id") not in seen][:n - len(matched)]
    return matched


def collect_links(blocks: list) -> list:
    """Every link a campaign contains, in order. Click tracking redirects by
    INDEX into this list, so a tracking URL can only ever lead to a link the
    campaign itself contained — never an open redirect."""
    out = []
    for b in blocks or []:
        if b.get("type") in ("button", "image", "book", "hero", "event") and b.get("url"):
            out.append(b["url"])
        if b.get("type") == "duo":
            out += [x["url"] for x in b.get("books") or [] if isinstance(x, dict) and x.get("url")]
        if b.get("type") == "text":
            # `{{offer_link}}` too: a personal link is tracked like any other,
            # by index; the send stores this recipient's resolved list.
            out += [html.unescape(u) for u in re.findall(r"\]\(((?:https?://|\{\{)[^)\s]+)\)", b.get("text") or "")]
    seen, uniq = set(), []
    for u in out:
        if u not in seen:
            seen.add(u)
            uniq.append(u)
    return uniq


def _tmpl(href: str, targets: list) -> str:
    """inline_md only links http(s)/mailto, so a "{{offer_link}}" target goes
    through it as a numbered placeholder; this turns it back into the target
    as written, for L()."""
    m = re.match(r"^https://x\.invalid/(\d+)$", href)
    return targets[int(m.group(1))] if m and int(m.group(1)) < len(targets) else href


# ---------------------------------------------------------- email design (Dec 2026) ---
# One look for every email — campaigns, templates, automatic emails: white
# header with the logo, big tappable buttons, covers that stand out. Approved
# mockup: docs/mockups/growth-plan-dec-2026.html (section 6).
#
# "Tones" colour the band behind a main book (hero) or an event and name the
# reader in the header. Only the band and the accent change, so the three
# reader types still look like one publisher.
TONES = {
    "law": {"band": "#0B2A4F", "accent": "#F5C451", "tag": "For law professionals"},
    "business": {"band": "#10243A", "accent": "#5FD6C4", "tag": "For business & compliance"},
    "readers": {"band": "#160A12", "accent": "#FF8A5C", "tag": "For curious readers"},
    "academy": {"band": "#2A2163", "accent": "#2A2163", "tag": "OakBridge Academy"},
    # The weekly book update (newsletter_core.smart_blocks): readers of every kind.
    "weekly": {"band": "#0B2A4F", "accent": "#F5C451", "tag": "New at OakBridge"},
    # Christmas (Dec 2026): evergreen and gold, same colours as the site's theme.
    "christmas": {"band": "#0F3D2E", "accent": "#F5C451", "tag": "Season\u2019s greetings", "top": "&#10052; &nbsp; &#10022; &nbsp; &#10052; &nbsp; &#10022; &nbsp; &#10052;"},
}
_FONT = "font-family:Arial,Helvetica,sans-serif"


def _btn(href: str, label: str, color: str) -> str:
    """A full-width button. The colour sits on the table cell as well as the
    link: Outlook ignores padding on links, and without the cell its button
    would be a thin strip — hard to tap, easy to miss."""
    return (f'<table role="presentation" width="100%" cellspacing="0" cellpadding="0"><tr><td align="center" bgcolor="{color}" '
            f'style="background:{color};border-radius:8px"><a href="{href}" style="display:block;padding:16px 20px;{_FONT};font-size:17px;'
            f'line-height:1.25;font-weight:700;color:#ffffff;text-decoration:none;border-radius:8px">{label}</a></td></tr></table>')


def _cover(src: str, alt: str, width: int, *, frame: int = 0) -> str:
    """A book cover. `frame` = a white border that many px wide: on the dark
    band a dark cover (e.g. "Who Controls Your Mind?") melted into the
    background and readers could not see where the book was (owner, 22 Dec 2026).
    The border is a white table cell, which every mail app draws."""
    img = f'<img src="{_esc(src)}" alt="{_esc(alt)}" width="{width}" style="display:block;width:{width}px;height:auto;border:0">'
    if not frame:
        return f'<div style="border:1px solid #E5E7EB;display:inline-block">{img}</div>'
    return (f'<table role="presentation" align="center" cellspacing="0" cellpadding="0" style="margin:0 auto"><tr>'
            f'<td bgcolor="#ffffff" style="background:#ffffff;padding:{frame}px">{img}</td></tr></table>')


def _price_line(price, mrp, note, color: str, note_color: str, size: int = 22) -> str:
    out = f'<b style="font-size:{size}px;color:{color}">{_esc(price)}</b>' if price else ""
    if price and mrp and mrp != price:
        out += f' <s style="font-size:15px;color:{color};opacity:.65">{_esc(mrp)}</s>'
    if note:
        out += f' &nbsp;<span style="font-size:14px;font-weight:700;color:{note_color}">{_esc(note)}</span>'
    return out


def render_email(blocks: list, *, brand: dict, contact: dict, link_for, open_pixel: str = "",
                 unsubscribe_url: str = "", preheader: str = "") -> tuple[str, str]:
    """(html, text) for one recipient. Table layout and inline styles — what
    every mail client (Outlook included) renders the same way.

    link_for(url) -> the tracked URL for that link."""
    navy, red = brand.get("navy", "#002B5C"), brand.get("red", "#CC0033")
    rows, text = [], []

    def L(u):
        # link_for gets the link AS WRITTEN (it may be "{{offer_link}}"):
        # tracking indexes the campaign's own list. When it comes back
        # untracked (preview, test), fill it for this recipient here.
        return _esc(resolve_url(link_for(u), contact)) if u else ""

    def U(u):   # the plain-text part: the recipient's own link
        return resolve_url(u, contact)

    def P(v):
        return personalise(v or "", contact)

    def book_row(x):
        """One book in a list: cover left, words right. Shared by "book" blocks
        and each reader's own picks, so the two can never drift apart."""
        title, url = x.get("title") or "", x["url"]
        cover = f'<td width="122" valign="top"><a href="{L(url)}">{_cover(x["cover"], title, 120)}</a></td>' if x.get("cover") else ""
        price = f'<div style="padding-top:6px">{_price_line(x.get("price"), x.get("mrp"), "", red, red, 18)}</div>' if x.get("price") else ""
        why = f'<div style="font-size:12px;color:#6B7280;padding-top:4px">{_esc(x.get("why"))}</div>' if x.get("why") else ""
        rows.append(
            f'<tr><td style="padding:14px 24px"><table role="presentation" width="100%" cellspacing="0" cellpadding="0"><tr>{cover}'
            f'<td valign="top" style="{_FONT};padding-left:{16 if cover else 0}px;color:#1F2937">'
            f'<div style="font-size:18px;font-weight:700;color:{navy};line-height:1.3">{_esc(title)}</div>'
            f'<div style="font-size:14px;color:#4B5563;padding-top:4px">{_esc(x.get("author"))}</div>{price}{why}'
            f'<div style="padding-top:12px"><a href="{L(url)}" style="color:{navy};font-weight:700;font-size:15px">View the book &rarr;</a></div>'
            f'</td></tr></table></td></tr>')
        text.append(f"{title} — {x.get('author') or ''} {x.get('price') or ''}: {url}")

    tone = {}
    for b in blocks or []:
        t = b.get("type")
        if t in ("hero", "event") and not tone:
            tone = TONES.get("academy" if t == "event" else b.get("tone")) or {}
        if t == "heading":
            s = P(b.get("text"))
            rows.append(f'<tr><td style="padding:24px 24px 4px;{_FONT};font-size:26px;line-height:1.25;font-weight:700;color:{navy}">{_esc(s)}</td></tr>')
            text.append(s.upper())
        elif t == "text":
            # Link targets are set aside before personalising, so a
            # [Pay now]({{offer_link}}) still reaches L() as written — that is
            # what collect_links saw and what click tracking indexes.
            targets: list = []

            def _stash(m):
                targets.append(m.group(1))
                return f"](\x00{len(targets) - 1}\x00)"
            s = personalise(re.sub(r"\]\(([^)\s]+)\)", _stash, b.get("text") or ""), contact)
            s = re.sub("\x00(\\d+)\x00", lambda m: targets[int(m.group(1))], s)
            body = inline_md(re.sub(r"\]\((\{\{[^)\s]+)\)", lambda m: "](https://x.invalid/" + str(targets.index(m.group(1))) + ")", s))
            # Every [text](url) becomes a tracked link (same URL collect_links saw).
            body = re.sub(r'href="([^"]+)"', lambda m: f'href="{L(_tmpl(html.unescape(m.group(1)), targets))}"', body)
            rows.append(f'<tr><td style="padding:10px 24px;{_FONT};font-size:16px;line-height:1.6;color:#1F2937">{body}</td></tr>')
            text.append(re.sub(r"\[([^\]]+)\]\(([^)]+)\)", lambda m: f"{m.group(1)} ({U(m.group(2))})", s))
        elif t == "image" and b.get("src"):
            img = f'<img src="{_esc(b["src"])}" alt="{_esc(b.get("alt"))}" width="552" style="display:block;width:100%;max-width:552px;height:auto;border:0">'
            if b.get("url"):
                img = f'<a href="{L(b["url"])}">{img}</a>'
            rows.append(f'<tr><td style="padding:12px 24px">{img}</td></tr>')
        elif t == "button" and b.get("url"):
            label = P(b.get("label") or "Find out more")
            rows.append(f'<tr><td style="padding:14px 24px">{_btn(L(b["url"]), _esc(label), red)}</td></tr>')
            text.append(f"{label}: {U(b['url'])}")
        elif t == "book" and b.get("url"):
            book_row(b)
        elif t == "hero" and b.get("url"):
            # The main book. Everything a reader needs to decide — headline,
            # cover, TITLE, AUTHOR, price, button — inside the first phone
            # screen (~640 px; test_email_design.py adds it up). Order and
            # sizes are the point: don't grow the cover without re-checking.
            tn = TONES.get(b.get("tone")) or {"band": navy, "accent": "#F5C451"}
            kick, head, label = P(b.get("kicker")), P(b.get("text")), P(b.get("label") or "See the book")
            title, author = b.get("title") or "", b.get("author") or ""
            part = lambda st, v: f'<tr><td align="center" style="{_FONT};{st}">{v}</td></tr>'  # noqa: E731
            inner = "".join([
                part(f'font-size:16px;line-height:1.2;color:{tn["accent"]};padding-bottom:10px', tn["top"]) if tn.get("top") else "",
                part(f'font-size:12px;line-height:1.3;letter-spacing:.14em;font-weight:700;color:{tn["accent"]};padding-bottom:6px', _esc(kick)) if kick else "",
                part('font-size:25px;line-height:1.2;font-weight:700;color:#ffffff;padding-bottom:14px', _esc(head)) if head else "",
                f'<tr><td align="center" style="padding-bottom:12px"><a href="{L(b["url"])}" style="text-decoration:none">{_cover(b["cover"], title, 118, frame=5)}</a></td></tr>' if b.get("cover") else "",
                part('font-size:17px;line-height:1.3;font-weight:700;color:#ffffff', _esc(title)) if title else "",
                part('font-size:14px;line-height:1.35;color:#D6DEE8;padding-top:3px', _esc(author)) if author else "",
                part('padding:9px 0 13px;line-height:1.2', _price_line(b.get("price"), b.get("mrp"), P(b.get("note")), "#ffffff", tn["accent"])),
                f'<tr><td>{_btn(L(b["url"]), _esc(label) + " &rarr;", red)}</td></tr>'])
            rows.append(f'<tr><td bgcolor="{tn["band"]}" style="background:{tn["band"]};padding:20px 24px 24px">'
                        f'<table role="presentation" align="center" width="100%" cellspacing="0" cellpadding="0" style="max-width:420px;margin:0 auto">{inner}</table></td></tr>')
            text += [x for x in (kick.upper(), head) if x]
            if title:   # a festive offer has no single book
                text.append(f"{title} — {author} {b.get('price') or ''}")
            text += [x for x in (P(b.get("note")) if not title else "",) if x] + [f"{label}: {U(b['url'])}"]
        elif t == "event" and b.get("url"):
            # A workshop / event: when, where, price and the button before any
            # picture or long text. The first DPDP mail had its button ~1,740 px
            # down; nobody who opened it on a phone saw one without scrolling.
            ind = TONES["academy"]["band"]
            head, body, label = P(b.get("text")), P(b.get("body")), P(b.get("label") or "Book my seat")
            when, where, note = P(b.get("when")), P(b.get("where")), P(b.get("note"))
            facts = "".join(f'<div style="padding:3px 0">{v}</div>' for v in (
                f"&#128197;&nbsp; <b>{_esc(when)}</b>" if when else "", f"&#128205;&nbsp; {_esc(where)}" if where else "",
                f"&#127903;&nbsp; {_price_line(b.get('price'), b.get('mrp'), '', ind, ind, 18)}" if b.get("price") else "",
                f'<span style="font-size:14px">{_esc(note)}</span>' if note else "") if v)
            rows.append(f'<tr><td style="padding:22px 24px 8px;{_FONT}">'
                        f'<div style="font-size:26px;line-height:1.2;font-weight:700;color:{ind}">{_esc(head)}</div>'
                        + (f'<div style="font-size:16px;line-height:1.5;color:#1F2937;padding-top:10px">{_esc(body)}</div>' if body else "")
                        + (f'<div style="background:#F6F5FD;padding:12px 14px;margin:14px 0 16px;font-size:15px;line-height:1.5;color:{ind}">{facts}</div>' if facts else '<div style="height:14px"></div>')
                        + _btn(L(b["url"]), _esc(label) + " &rarr;", red) + "</td></tr>")
            text += [x for x in (head.upper(), body, when, where, " ".join(x for x in (b.get("price"), note) if x)) if x]
            text.append(f"{label}: {U(b['url'])}")
        elif t == "duo":
            # Two smaller books side by side: plain links, so the one red
            # button above stays the obvious thing to press.
            two = [x for x in b.get("books") or [] if isinstance(x, dict) and x.get("url")][:2]
            if two:
                s = P(b.get("text"))
                cells = "".join(
                    f'<td width="50%" valign="top" style="padding:0 6px;{_FONT};font-size:14px;line-height:1.4;color:#4B5563">'
                    f'<table role="presentation" width="100%" cellspacing="0" cellpadding="0"><tr><td align="center" bgcolor="#F5F7FA" style="background:#F5F7FA;padding:12px 0">'
                    f'<a href="{L(x["url"])}">{_cover(x["cover"], x.get("title") or "", 104) if x.get("cover") else _esc(x.get("title"))}</a></td></tr></table>'
                    f'<div style="font-size:15px;font-weight:700;color:{navy};padding-top:8px;line-height:1.3">{_esc(x.get("title"))}</div>{_esc(x.get("author"))}'
                    f'<div style="padding-top:4px"><b style="color:#1F2937">{_esc(x.get("price"))}</b> &nbsp;<a href="{L(x["url"])}" style="color:{navy};font-weight:700">View</a></div></td>' for x in two)
                rows.append((f'<tr><td style="padding:18px 24px 10px;{_FONT};font-size:13px;font-weight:700;letter-spacing:.06em;color:#6B7280;border-top:1px solid #E5E7EB">{_esc(s.upper())}</td></tr>' if s else "")
                            + f'<tr><td style="padding:0 18px 20px"><table role="presentation" width="100%" cellspacing="0" cellpadding="0"><tr>{cells}</tr></table></td></tr>')
                text += [x for x in [s.upper()] if x] + [f"{x.get('title')} — {x.get('author') or ''} {x.get('price') or ''}: {x['url']}" for x in two]
        elif t == "for_you":
            # One reader's own picks (pick_for_you), attached to the contact
            # as `_picks` by the sender; their links are stored on the send so
            # click tracking still only ever redirects to known URLs.
            picks = contact.get("_picks") or []
            if picks and b.get("text"):
                s = P(b.get("text"))
                rows.append(f'<tr><td style="padding:18px 24px 0;{_FONT};font-size:13px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:{red}">{_esc(s)}</td></tr>')
                text.append(s.upper())
            for p in picks:
                book_row(p)
        elif t == "divider":
            rows.append('<tr><td style="padding:12px 24px"><div style="border-top:1px solid #E5E7EB;height:1px;line-height:1px">&nbsp;</div></td></tr>')
            text.append("-" * 20)
        elif t == "spacer":
            rows.append('<tr><td style="height:20px;line-height:20px">&nbsp;</td></tr>')

    academy = tone is TONES["academy"]
    name = "OakBridge Academy" if academy else brand.get("name", "Oakbridge")
    logo = brand.get("academy_logo") if academy else brand.get("logo")
    mark = (f'<img src="{_esc(logo)}" alt="{_esc(name)}" height="46" style="display:block;height:46px;width:auto;border:0">'
            if logo else f'<span style="{_FONT};font-size:20px;font-weight:700;color:{navy}">{_esc(name)}</span>')
    tag = f'<td align="right" style="{_FONT};font-size:13px;color:#6B7280">{_esc(tone["tag"])}</td>' if tone else ""
    head = (f'<tr><td style="padding:11px 24px;border-bottom:3px solid {TONES["academy"]["band"] if academy else red}">'
            f'<table role="presentation" width="100%" cellspacing="0" cellpadding="0"><tr><td>{mark}</td>{tag}</tr></table></td></tr>')
    footer_txt = _esc(brand.get("footer") or "")
    unsub = f'<a href="{_esc(unsubscribe_url)}" style="color:#4B5563">Unsubscribe</a>' if unsubscribe_url else ""
    pixel = f'<img src="{_esc(open_pixel)}" width="1" height="1" alt="" style="display:block;border:0;width:1px;height:1px">' if open_pixel else ""
    pre = f'<div style="display:none;max-height:0;overflow:hidden;opacity:0">{_esc(preheader)}</div>' if preheader else ""
    html_doc = (
        '<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="color-scheme" content="light"></head>'
        f'<body style="margin:0;padding:0;background:#F5F7FA">{pre}'
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:#F5F7FA"><tr><td align="center" style="padding:12px 8px 24px">'
        '<table role="presentation" width="600" cellspacing="0" cellpadding="0" style="width:100%;max-width:600px;background:#ffffff">'
        + head + "".join(rows) +
        f'<tr><td style="padding:20px 24px;{_FONT};font-size:12px;line-height:1.6;color:#6B7280;border-top:1px solid #E5E7EB">'
        f'{footer_txt}<br>{unsub}</td></tr>'
        f'</table>{pixel}</td></tr></table></body></html>'
    )
    text_doc = "\n\n".join(x for x in text if x) + (f"\n\n--\n{brand.get('footer') or ''}\nUnsubscribe: {unsubscribe_url}" if unsubscribe_url else "")
    return html_doc, text_doc


# ---------------------------------------------------------- sender details ---
SENDER_KEYS = ("from_name", "from_email", "reply_to", "logo", "footer")
OWN_DOMAIN = "oakbridge.in"


def sender_problem(upd: dict, *, full: bool) -> str:
    """Why these sender details can't be saved, or "". `full` = a super admin;
    anyone else holds only the "edit sender details" right, so may change these
    five fields and nothing else, and only to an address of our own domain: a
    typo there would stop every campaign, or send it from a stranger's address."""
    if not full:
        other = [k for k in upd if k not in SENDER_KEYS]
        if other:
            return "You can change the sender details only. A superadmin changes the rest."
        if "from_email" in upd and str(upd["from_email"]).rpartition("@")[2].lower() != OWN_DOMAIN:
            return f"The From address must be an @{OWN_DOMAIN} address."
    if "from_email" in upd and not upd["from_email"]:
        return "The From address can't be empty."
    if "from_name" in upd and not upd["from_name"]:
        return "The From name can't be empty."
    if "footer" in upd and not upd["footer"]:
        return "The footer can't be empty: marketing email must show the company name and postal address."
    if upd.get("logo") and not re.match(r"^https://[^\s\"'<>]+$", upd["logo"], re.I):
        return "The logo must be a web address starting with https://"
    return ""


# ------------------------------------------------------------ analytics ---
def rate(part: int, whole: int) -> Optional[float]:
    return round(part / whole, 4) if whole else None


def funnel(stats: dict) -> list:
    """Sent → Delivered → Opened → Clicked → Ordered → Paid, each with its
    count and the conversion from the step before."""
    steps = [("Sent", stats.get("sent", 0)), ("Delivered", stats.get("delivered", 0)), ("Opened", stats.get("opened", 0)),
             ("Clicked", stats.get("clicked", 0)), ("Ordered", stats.get("orders", 0)), ("Paid", stats.get("paid", 0))]
    out, prev = [], None
    for name, n in steps:
        out.append({"step": name, "count": n, "from_prev": rate(n, prev) if prev is not None else None})
        prev = n
    return out


def campaign_tag(campaign_id: str) -> str:
    """utm_campaign value that ties an order back to a campaign."""
    return f"mk-{campaign_id[:8]}"


# Mail-security scanners (Microsoft Defender Safe Links, Proofpoint, Mimecast,
# Barracuda…) open every link in an email the moment it arrives, before any
# person sees it. Measured on 21 Dec 2026: 75 of 324 campaign "clicks" came 3–8
# seconds after sending, mostly to company addresses — none of them reached the
# site's own registration tracking. Such a click must not count as a click,
# prove an open, or (on a re-confirm email) count as a "yes".
#
# 15 s was too short. The three book emails of 22 Dec 2026 went to company
# addresses again: scanners clicked 15–40 s after sending, over and over, on
# every link, while the people clicked minutes to hours later, 1–3 times. Hence
# 60 s, plus judge_clicks: many clicks at once are a machine whenever they come.
# A person who clicks inside the first minute still lands on the page; only the
# count misses them — "likely people" is a floor, never an exaggeration.
SCANNER_SECS = 60
BURST_SECS, BURST_CLICKS = 10, 3   # this many clicks this close together…
PAIR_SECS = 3                      # …or two DIFFERENT links this close: nobody reads that fast
BURST_WHY = "several links at once — a mail-security scanner"
EARLY_WHY = "opened within a minute of sending — a mail-security scanner"
_SCANNER_UA = re.compile(
    r"python|go-http|curl|wget|java/|okhttp|libwww|headless|\bbot\b|crawler|spider|scanner|proofpoint|mimecast|barracuda|"
    r"symantec|trendmicro|fortinet|forcepoint|ironport|safelinks|urldefense|zscaler|sophos|apache-httpclient|axios|node-fetch", re.I)


def scanner_click(ua: str, secs_since_sent) -> str:
    """Why this click is a machine, or "" for a person."""
    if secs_since_sent is not None and 0 <= secs_since_sent < SCANNER_SECS:
        return f"opened {int(secs_since_sent)} s after sending — a mail-security scanner"
    if not (ua or "").strip():
        return "no browser — a mail-security scanner"
    if _SCANNER_UA.search(ua):
        return "automated link checker"
    return ""


def secs_between(sent_iso, at_iso) -> Optional[float]:
    try:
        return (datetime.fromisoformat(at_iso) - datetime.fromisoformat(sent_iso)).total_seconds()
    except (TypeError, ValueError):
        return None


def early(sent_iso, at_iso) -> bool:
    """Within SCANNER_SECS of sending. Unknown times are not early."""
    s = secs_between(sent_iso, at_iso)
    return s is not None and 0 <= s < SCANNER_SECS


def judge_clicks(clicks: list, sent_iso) -> list:
    """A send's clicks with the machine ones marked `bot`: too soon after
    sending, or part of a burst. A mark already there is kept."""
    out = [dict(c) for c in clicks or []]
    for c in out:
        if not c.get("bot") and early(sent_iso, c.get("at")):
            c["bot"] = EARLY_WHY
    seq = sorted((c for c in out if c.get("at")), key=lambda c: c["at"])
    gap = lambda a, b: secs_between(a["at"], b["at"])  # noqa: E731
    for n, a in enumerate(seq):
        near = [b for b in seq[n:] if (gap(a, b) if gap(a, b) is not None else 1e9) <= BURST_SECS]
        pair = [b for b in near if gap(a, b) <= PAIR_SECS]
        hit = near if len(near) >= BURST_CLICKS else pair if len({b.get("i") for b in pair}) > 1 else []
        for b in hit:
            b["bot"] = b.get("bot") or BURST_WHY
    return out


def rejudge(send: dict) -> Optional[dict]:
    """What to change on a send whose recorded click turns out to be a machine's.
    None = nothing. {"set", "unset", "lost"}; lost = no person clicked at all.
    An "open" that only the click implied goes with it; one the tracking
    picture recorded by itself stays."""
    if not send.get("clicked_at"):
        return None
    had = send.get("clicks") or []
    rows = judge_clicks(had or [{"at": send["clicked_at"]}], send.get("sent_at"))
    human = sorted(c["at"] for c in rows if not c.get("bot") and c.get("at"))
    if human and human[0] <= send["clicked_at"] and not any(c.get("bot") and not o.get("bot") for c, o in zip(rows, had)):
        return None
    st: dict = {"click_count": len(human), **({"clicks": rows} if had else {})}
    uns: dict = {}
    implied = send.get("opened_at") and not int(send.get("open_count") or 0)
    if human:
        st["clicked_at"] = human[0]
        if implied:
            st["opened_at"] = human[0]
    else:
        uns["clicked_at"] = ""
        if implied:
            uns["opened_at"] = ""
    return {"set": st, "unset": uns, "lost": not human}


def likely_person(send: dict) -> tuple:
    """(opened, clicked) by a person, as far as anyone can tell — also right for
    sends recorded before the rules above, which still count machines."""
    sent = send.get("sent_at")
    clicked = bool(send.get("clicked_at")) and any(
        not c.get("bot") for c in judge_clicks(send.get("clicks") or [{"at": send["clicked_at"]}], sent))
    return clicked or bool(send.get("opened_at") and not early(sent, send["opened_at"])), clicked


def add_utm(url: str, campaign_id: str, channel: str = "email") -> str:
    """Add utm tags to our own site's links only (oakbridge.in)."""
    if not re.match(r"^https?://(www\.)?oakbridge\.in(/|$|\?)", url or "", re.I):
        return url
    if "utm_campaign=" in url:
        return url
    sep = "&" if "?" in url else "?"
    frag = ""
    if "#" in url:
        url, frag = url.split("#", 1)
        frag = "#" + frag
    return f"{url}{sep}utm_source={channel}&utm_medium=campaign&utm_campaign={campaign_tag(campaign_id)}{frag}"


def mark_auto(url: str) -> str:
    """The page a scanner (scanner_click) is sent on to, marked `oak_auto=1` so
    the site's own counters know this arrival was a machine too — a scanner
    opens the page in a real browser, so nothing in the page can tell
    (frontend/src/lib/attribution.js reads and removes the mark). Our own
    pages only; other sites get their link untouched."""
    if not re.match(r"^https?://(www\.)?oakbridge\.in(/|$|\?)", url or "", re.I):
        return url
    base, _, frag = url.partition("#")
    return f"{base}{'&' if '?' in base else '?'}oak_auto=1" + (f"#{frag}" if frag else "")


def unique_emails(rows: Iterable[str]) -> list:
    seen, out = set(), []
    for r in rows:
        k = normalise_email(r)
        if k and k not in seen:
            seen.add(k)
            out.append(r)
    return out


# ------------------------------------------------------------- exports ---
def safe_cell(v):
    """A value for a CSV/Excel cell that a spreadsheet will not run.

    Anything starting with = + - @ (or a tab / carriage return) is a formula
    to Excel and Google Sheets — and contact names, sources and bounce
    messages come from outside ("=HYPERLINK(...)" typed into a sign-up form).
    Such text gets a leading apostrophe, which spreadsheets show as plain text.
    """
    if v is None:
        return ""
    if isinstance(v, bool):
        return "yes" if v else ""
    if isinstance(v, (int, float)):
        return v
    s = str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def send_outcome(s: dict) -> str:
    """One word per recipient for the report: the furthest it got."""
    st = s.get("status") or ""
    if st in ("bounced", "complained", "blocked", "skipped", "failed", "queued"):
        return st
    if s.get("unsubscribed_at"):
        return "unsubscribed"
    if s.get("clicked_at"):
        return "clicked"
    if s.get("opened_at"):
        return "opened"
    if s.get("delivered_at"):
        return "delivered"
    return st or "unknown"


# Clean-up kinds -> how a contact qualifies. Bounced / blocked / invalid are
# removed by default; complaints and unsubscribes only when chosen (they are
# the person's own "no", and the hash kept afterwards still honours it).
CLEANUP_KINDS = {
    "bounced": "bounced (hard bounce, or 3 soft bounces)",
    "blocked": "blocked by AWS (address unlikely to exist)",
    "invalid": "invalid address (failed our checks)",
    "complained": "marked our email as spam",
    "unsubscribed": "unsubscribed",
}


def cleanup_kind(c: dict) -> str:
    """Which clean-up kind this contact falls under, or "" if none."""
    sup = (c.get("suppressed") or "").lower()
    if sup.startswith("bounced"):
        return "bounced"
    if "ses validation" in sup or sup.startswith("invalid"):
        return "blocked"
    if sup.startswith("complained") or (c.get("email_consent") or {}).get("status") == "complained":
        return "complained"
    if (c.get("email_consent") or {}).get("status") == "unsubscribed" or sup.startswith("unsubscribed"):
        return "unsubscribed"
    if c.get("email_status") == "invalid":
        return "invalid"
    return ""

