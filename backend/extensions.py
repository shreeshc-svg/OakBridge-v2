"""
Oakbridge Publishing — Extensions module.
Bundles:
  - JWT auth (register/login/me/logout) with bcrypt + role-based access
  - Admin router (books CRUD, orders, dashboard stats)
  - Public extras router (authors, reviews, my-orders)
  - Seeders for admin user + authors
"""
from __future__ import annotations

import os
import re
import time
import uuid
import logging
import secrets
import unicodedata
from datetime import datetime, timezone, timedelta
from typing import List, Optional

import bcrypt
import jwt
import rbac
import volume_sets
from audit import audit_log, LOGIN, LOGIN_FAILED, LOGOUT, REGISTER, USER_DELETED, SPAM_PURGED
from book_clean import clean_book_fields, isbn_clash, isbn_key
from csv_export import csv_response, flatten_items
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.security.utils import get_authorization_scheme_param
from motor.motor_asyncio import AsyncIOMotorClient
from pydantic import BaseModel, ConfigDict, EmailStr, Field

log = logging.getLogger(__name__)

# ============== DB ==============
_mongo_client = AsyncIOMotorClient(os.environ["MONGO_URL"])
db = _mongo_client[os.environ["DB_NAME"]]

# ============== CONSTANTS ==============
JWT_ALG = "HS256"
ACCESS_TTL_MIN = 60 * 24 * 7  # 7 days — bearer token in localStorage


def _secret() -> str:
    return os.environ["JWT_SECRET"]


# ============== PASSWORDS ==============
def hash_password(p: str) -> str:
    return bcrypt.hashpw(p.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(p: str, h: str) -> bool:
    try:
        return bcrypt.checkpw(p.encode("utf-8"), h.encode("utf-8"))
    except Exception:
        return False


# ============== JWT ==============
def create_access_token(user_id: str, email: str, role: str) -> str:
    payload = {
        "sub": user_id,
        "email": email,
        "role": role,
        "exp": datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TTL_MIN),
        "type": "access",
    }
    return jwt.encode(payload, _secret(), algorithm=JWT_ALG)


# ============== MODELS ==============
class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6, max_length=128)
    name: str = Field(min_length=1, max_length=120)
    phone: str = Field(min_length=6, max_length=20)
    # Honeypot: hidden from people, so anything that fills it is a script.
    website: Optional[str] = ""
    # Milliseconds between the form rendering and being submitted.
    form_ms: Optional[int] = None
    # DPDP Act 2023 s.6: consent to process the sign-up details must be a
    # clear affirmative action — the unticked box on the sign-up form. Checked
    # again here so no client (old cached bundle, script) can skip it.
    consent_account: bool = False
    # Separate, optional and unticked: marketing is a different purpose and
    # may not be bundled with the account consent (s.6(1) "specified purpose").
    email_marketing_optin: bool = False


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class UserPublic(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    email: EmailStr
    name: str
    phone: Optional[str] = None
    role: str = "customer"
    created_at: str
    email_verified: bool = False
    # Per-user section overrides, and they must be DECLARED here to survive.
    #
    # extra="ignore" means this model is a filter: anything it does not name is
    # dropped from the response. So granting somebody an extra section wrote to
    # Mongo, was honoured by the API — can_path reads the database — and then
    # got stripped out of /auth/me on the way to their browser. The backend let
    # them in; the sidebar never offered the door.
    #
    # None, not [], because the frontend distinguishes them: an array is an
    # explicit override, and no array means "use the preset for their role".
    # An empty list would read as "this person may see nothing".
    sections: Optional[List[str]] = None
    # True for a customer whose last agreement predates the current Privacy
    # Notice (accounts made before consent was recorded, or before an update):
    # the site shows the update once and records their tick (POST
    # /auth/policy-consent). Declared here or it would be filtered out.
    policy_update_due: bool = False


def _policy_update_due(user: dict) -> bool:
    if (user.get("role") or "customer") != "customer":
        return False
    from legal_defaults import POLICY_VERSION
    return ((user.get("consents") or {}).get("account") or {}).get("policy_version") != POLICY_VERSION


def public_user(user: dict) -> "UserPublic":
    """One place that turns a user document into the API shape, so login and
    /auth/me can't drift apart (login used to build it by hand and dropped
    `sections`, so a staff member's sidebar was wrong until they reloaded)."""
    return UserPublic(**{**user, "policy_update_due": _policy_update_due(user)})


class AuthResponse(BaseModel):
    user: UserPublic
    access_token: str
    token_type: str = "bearer"


class BookAdminCreate(BaseModel):
    title: str
    subtitle: Optional[str] = None
    author: str
    author_bio: Optional[str] = None
    author_photo: Optional[str] = None
    isbn: str
    category: str
    subject: str
    grade: Optional[str] = None
    binding: Optional[str] = None
    size: Optional[str] = None
    description: str
    price: float
    original_price: Optional[float] = None
    cover_image: str
    pages: int = 100
    language: str = "English"
    publisher: str = "Oakbridge Publishing"
    publication_year: int = 2024
    bestseller: bool = False
    new_release: bool = False
    star_title: bool = False
    ebook_url: Optional[str] = None
    # {store_id: https url} — where this book is sold elsewhere (Amazon,
    # Flipkart, Kindle…); store ids come from the "home_stores" collection.
    store_links: Optional[dict] = None
    ebook_price: Optional[float] = None  # ex-GST; grossed up for display
    coming_soon: Optional[bool] = None
    launch_at: Optional[str] = None        # ISO datetime; when it publishes
    coming_soon_label: Optional[str] = None
    pod: Optional[bool] = None             # print on demand while out of stock (pod_core.py)
    rating: float = 4.5
    stock: int = 100
    variants: Optional[list] = None
    # Multi-volume set. `pages` above is derived from these and whatever is sent
    # for it is overwritten — see volume_sets.py.
    is_volume_set: bool = False
    volumes: Optional[list] = None
    gallery: Optional[list] = None   # more covers: back, spine … (clean_gallery)


GALLERY_MAX = 8


def clean_gallery(items) -> list:
    """A book's extra images after the front cover (back cover first, then
    any others), as image URLs in display order. Same field a hamper uses
    (Book.gallery), so the product page reads one list either way.

    Kept to what the uploader produces — our upload paths or a web link —
    so a pasted value can't put anything else into an <img>; blanks and
    repeats dropped; at most GALLERY_MAX."""
    out = []
    for x in items or []:
        u = str(x or "").strip()[:500]
        if u and (u.startswith(("https://", "http://", "/")) and not u.startswith("//")) and u not in out:
            out.append(u)
    return out[:GALLERY_MAX]


class BookAdminUpdate(BaseModel):
    title: Optional[str] = None
    subtitle: Optional[str] = None
    author: Optional[str] = None
    author_bio: Optional[str] = None
    author_photo: Optional[str] = None
    isbn: Optional[str] = None
    category: Optional[str] = None
    subject: Optional[str] = None
    grade: Optional[str] = None
    binding: Optional[str] = None
    size: Optional[str] = None
    # The CSV import sets the edition but an edit could not (the field was
    # not accepted here and silently dropped — Pydantic ignores unknown
    # fields). A 2nd edition imported as "1" stayed "1st edition" on its page
    # and in search results (found 30 Nov 2026, Psychology Paper I 2015–2023).
    edition: Optional[str] = None
    description: Optional[str] = None
    price: Optional[float] = None
    original_price: Optional[float] = None
    cover_image: Optional[str] = None
    pages: Optional[int] = None
    # Was missing, so the year typed into the edit form was silently discarded
    # — the field is on create and in the CSV importer, but every edit dropped
    # it on the floor.
    publication_year: Optional[int] = None
    bestseller: Optional[bool] = None
    new_release: Optional[bool] = None
    star_title: Optional[bool] = None
    ebook_url: Optional[str] = None
    # {store_id: https url} — where this book is sold elsewhere (Amazon,
    # Flipkart, Kindle…); store ids come from the "home_stores" collection.
    store_links: Optional[dict] = None
    ebook_price: Optional[float] = None  # ex-GST; grossed up for display
    coming_soon: Optional[bool] = None
    launch_at: Optional[str] = None        # ISO datetime; when it publishes
    coming_soon_label: Optional[str] = None
    pod: Optional[bool] = None             # print on demand while out of stock (pod_core.py)
    stock: Optional[int] = None
    variants: Optional[list] = None
    # Optional[bool], but False still reaches the update: admin_update_book
    # filters on `is not None`, so unticking the box is a real edit rather than
    # a silently discarded one. Same for an emptied volumes list.
    is_volume_set: Optional[bool] = None
    volumes: Optional[list] = None
    gallery: Optional[list] = None   # [] clears it (not None, so it reaches the update)


# Desk copies -- free examination copies for educators -- were retired in
# August 2026. The models, both routes, the dashboard tile, the book-page CTA
# and the admin screen are all gone. The `desk_copies` COLLECTION is left in
# place on purpose: deleting a customer's submitted enquiry to tidy up a
# refactor is not ours to do, and the records cost nothing to keep. If the
# programme ever comes back, the data is still there.


class ReviewCreate(BaseModel):
    rating: int = Field(ge=1, le=5)
    title: str = Field(min_length=1, max_length=120)
    comment: str = Field(min_length=1, max_length=2000)


class Review(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    book_id: str
    user_id: str
    user_name: str
    rating: int
    title: str
    comment: str
    created_at: str
    # Admin → Catalogue → Reviews (reviews_admin.py): Oakbridge's public reply,
    # and the label every review earns — create_review only accepts a buyer.
    reply: Optional[dict] = None
    verified: bool = True


class Author(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    name: str
    bio: str
    photo: str
    affiliation: str
    specialty: str
    category: str = ""
    title_count: int = 0
    enabled: bool = True
    order: int = 0


class AuthorWrite(BaseModel):
    # All optional so PATCH can send just the changed fields.
    name: Optional[str] = None
    bio: Optional[str] = None
    photo: Optional[str] = None
    affiliation: Optional[str] = None
    specialty: Optional[str] = None
    category: Optional[str] = None
    enabled: Optional[bool] = None
    order: Optional[int] = None


class AuthorOrder(BaseModel):
    ids: List[str]


class OrderStatusUpdate(BaseModel):
    status: str  # confirmed | processing | shipped | delivered | cancelled
    reason: Optional[str] = None  # legacy name for `note`, kept so old callers still work
    note: Optional[str] = None  # free text added to the customer's email (tracking, delay, etc.)
    # The customer has always been emailed on every status change, with no way
    # to stop it — a mis-click on the dropdown told them their order had
    # shipped. Defaults to True so nothing silently stops notifying.
    notify: bool = True
    # Dispatch details. Kept as real fields rather than free text in `note` so
    # they can be shown in the orders list, corrected later without re-sending
    # anything, and turned into a tracking link.
    courier: Optional[str] = None
    tracking_id: Optional[str] = None


class WriteOffUpdate(BaseModel):
    """Accept that a bounced order's money is never arriving — or take it back.

    `written_off: False` restores the order to Not collected, so a write-off
    made in error is a second click rather than a database repair.
    """

    written_off: bool = True
    note: Optional[str] = ""
    # Send the customer the last-chance email (emailer.send_last_chance).
    # Default False: an older client that doesn't send the field must never
    # email a customer by surprise; the admin dialog sends True unless unticked.
    notify: bool = False


class TrackingUpdate(BaseModel):
    courier: Optional[str] = ""
    tracking_id: str = Field(min_length=1, max_length=64)
    note: Optional[str] = ""
    notify: bool = True


# ============== AUTH DEPENDENCIES ==============
async def _decode_token(request: Request) -> Optional[dict]:
    auth = request.headers.get("Authorization", "")
    scheme, token = get_authorization_scheme_param(auth)
    if not token or scheme.lower() != "bearer":
        return None
    try:
        payload = jwt.decode(token, _secret(), algorithms=[JWT_ALG])
        if payload.get("type") != "access":
            return None
        return payload
    except jwt.PyJWTError:
        return None


async def get_current_user(request: Request) -> dict:
    payload = await _decode_token(request)
    if not payload:
        raise HTTPException(status_code=401, detail="Not authenticated")
    user = await db.users.find_one({"id": payload["sub"]}, {"_id": 0, "password_hash": 0})
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return user


async def get_current_user_optional(request: Request) -> Optional[dict]:
    payload = await _decode_token(request)
    if not payload:
        return None
    user = await db.users.find_one({"id": payload["sub"]}, {"_id": 0, "password_hash": 0})
    return user


async def require_admin(request: Request, user: dict = Depends(get_current_user)) -> dict:
    """Gate every /api/admin/* route on the caller's role tier.

    Area is derived from the request path (see rbac.resolve_area), so this single
    dependency covers all admin endpoints — including ones added later — and
    unknown paths fall back to superadmin-only rather than being left open.
    """
    role = user.get("role")
    if role not in rbac.ADMIN_ROLES:
        raise HTTPException(status_code=403, detail="Admin access required")
    if not rbac.can_path(user, request.url.path):
        raise HTTPException(
            status_code=403,
            detail="You don't have access to this section. Ask a superadmin to enable it.",
        )
    # Deleting is reserved to superadmin and the legacy admin role.
    #
    # Checked on the METHOD, here, rather than on each of the nine endpoints
    # that currently delete something. A per-endpoint decorator protects the
    # nine that exist; this protects the tenth, written by somebody who has
    # never read this file. Access to a section still means read and write —
    # a fulfilment user can edit an order, they simply cannot destroy one.
    if request.method == "DELETE" and not rbac.is_superadmin(role):
        raise HTTPException(
            status_code=403,
            detail="Only an admin can delete. Ask a superadmin if this needs removing.",
        )
    return user


async def require_superadmin(user: dict = Depends(get_current_user)) -> dict:
    """For user management: creating admins and changing roles."""
    if not rbac.is_superadmin(user.get("role")):
        raise HTTPException(status_code=403, detail="Superadmin access required")
    return user


# ============== SEEDERS ==============
AUTHORS_SEED = [
    {
        "id": "ananya-ghosh",
        "name": "Prof. Ananya Ghosh",
        "bio": "Historian and editor-in-chief of Oakbridge Publishing. Former faculty at Jadavpur University. Author of three critically acclaimed surveys of modern Indian history.",
        "photo": "https://images.unsplash.com/photo-1580489944761-15a19d654956?auto=format&fit=crop&w=600&q=80",
        "affiliation": "Oakbridge Publishing",
        "specialty": "Modern Indian History",
    },
    {
        "id": "kaushik-banerjee",
        "name": "Prof. Kaushik Banerjee",
        "bio": "Development economist with two decades of teaching experience across IIM Calcutta and Ashoka University. Author of Oakbridge's Principles of Economics.",
        "photo": "https://images.unsplash.com/photo-1507003211169-0a1dd7228f2d?auto=format&fit=crop&w=600&q=80",
        "affiliation": "Ashoka University",
        "specialty": "Economics",
    },
    {
        "id": "neha-saxena",
        "name": "Dr. Neha Saxena",
        "bio": "Organic chemist and pedagogy researcher. Her textbooks are adopted across 40+ Indian universities.",
        "photo": "https://images.unsplash.com/photo-1573496359142-b8d87734a5a2?auto=format&fit=crop&w=600&q=80",
        "affiliation": "IIT Kanpur",
        "specialty": "Organic Chemistry",
    },
    {
        "id": "vikram-iyer",
        "name": "Dr. Vikram Iyer",
        "bio": "Scholar of English literature and pedagogy. Former CBSE curriculum reviewer for Grades 9–12.",
        "photo": "https://images.unsplash.com/photo-1519085360753-af0119f7cbe7?auto=format&fit=crop&w=600&q=80",
        "affiliation": "Delhi University",
        "specialty": "English Literature",
    },
    {
        "id": "sunita-rao",
        "name": "Dr. Sunita Rao",
        "bio": "Biologist and NEET preparation specialist. Her structured MCQ banks have helped over 200,000 aspirants.",
        "photo": "https://images.unsplash.com/photo-1594824476967-48c8b964273f?auto=format&fit=crop&w=600&q=80",
        "affiliation": "AIIMS Delhi (visiting)",
        "specialty": "Biology / NEET",
    },
    {
        "id": "tara-banerjee",
        "name": "Tara Banerjee",
        "bio": "Award-winning children's author and illustrator. Her picture books draw on Bengali folk traditions.",
        "photo": "https://images.unsplash.com/photo-1438761681033-6461ffad8d80?auto=format&fit=crop&w=600&q=80",
        "affiliation": "Independent",
        "specialty": "Children's Literature",
    },
]


async def seed_admin():
    email = os.environ.get("ADMIN_EMAIL", "admin@oakbridge.in").lower()
    password = os.environ.get("ADMIN_PASSWORD")
    if not password:
        log.warning("ADMIN_PASSWORD not set — skipping admin seed. Set it to create/rotate the admin account.")
        return
    existing = await db.users.find_one({"email": email})
    now_iso = datetime.now(timezone.utc).isoformat()
    if not existing:
        await db.users.insert_one({
            "id": str(uuid.uuid4()),
            "email": email,
            "password_hash": hash_password(password),
            "name": "Oakbridge Admin",
            "role": "admin",
            "created_at": now_iso,
            "email_verified": True,
        })
        log.info(f"Seeded admin user: {email}")
    elif not verify_password(password, existing["password_hash"]):
        await db.users.update_one(
            {"email": email},
            {"$set": {"password_hash": hash_password(password)}},
        )
        log.info(f"Updated admin password for: {email}")


async def seed_authors():
    cnt = await db.authors.count_documents({})
    if cnt > 0:
        return
    # title_count is left at 0 on purpose. It was computed here with a fourth
    # private copy of the author-matching rule, and being written once at seed
    # it was stale from the next import onwards -- it reads 0 for Sudhir Mishra,
    # whose Climate Justice is live and on sale. Nothing on the storefront reads
    # it: the author page counts the books it actually renders. Kept on the
    # model only so old documents still validate.
    await db.authors.insert_many([{**a, "title_count": 0} for a in AUTHORS_SEED])
    log.info(f"Seeded {len(AUTHORS_SEED)} authors")


async def ensure_indexes():
    await db.users.create_index("email", unique=True)
    await db.reviews.create_index("book_id")


# ============== AUTH ROUTER ==============
auth_router = APIRouter(prefix="/api/auth", tags=["auth"])


def _signup_consents(payload: "UserCreate", now: str) -> dict:
    from legal_defaults import POLICY_VERSION
    rec = {"account": {"given": True, "at": now, "source": "register",
                       "purpose": "create and run the account: verification, orders, delivery, support",
                       "policy_version": POLICY_VERSION}}
    if payload.email_marketing_optin:
        rec["email_marketing"] = {"given": True, "at": now, "source": "register",
                                  "purpose": "emails about new books, events and offers",
                                  "policy_version": POLICY_VERSION}
    return rec


@auth_router.post("/register", response_model=AuthResponse)
async def register(payload: UserCreate, request: Request):
    from antispam import screen, record_rejection, normalise_email

    email = payload.email.lower()

    reason = await screen(
        request,
        kind="register",
        email=email,
        name=payload.name,
        honeypot=payload.website,
        form_ms=payload.form_ms,
        ip_limit=3,
        email_limit=2,
    )
    if reason:
        await record_rejection(
            "register",
            reason,
            request,
            {k: v for k, v in payload.model_dump().items() if k != "password"},
        )
        # Registration cannot answer a decoy success — the browser expects a
        # token and would sign the bot in. A flat refusal is the honest answer,
        # and it tells a script nothing it did not already know.
        raise HTTPException(status_code=429, detail="Too many attempts. Please try again later.")

    if not payload.consent_account:
        raise HTTPException(
            status_code=400,
            detail="Please tick the box to agree to the Terms and Privacy Policy — we need your consent to create the account.",
        )

    existing = await db.users.find_one({"email": email})
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")

    # One mailbox, one account. Gmail ignores dots and everything after a '+',
    # so te.x.as.f.l.or.i.d.a@gmail.com and texasflorida@gmail.com are the same
    # inbox — which is exactly how dozens of these accounts were created.
    norm = normalise_email(email)
    if norm != email and await db.users.find_one({"email_normalised": norm}):
        raise HTTPException(status_code=400, detail="Email already registered")
    user_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    otp = f"{secrets.randbelow(1000000):06d}"
    doc = {
        "id": user_id,
        "email": email,
        "email_normalised": normalise_email(email),
        "password_hash": hash_password(payload.password),
        "name": payload.name.strip(),
        "phone": payload.phone.strip(),
        "role": "customer",
        "created_at": now,
        "email_verified": False,
        "otp_hash": hash_password(otp),
        "otp_expires_at": (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat(),
        "otp_attempts": 0,
        # Proof of consent (DPDP s.6(10): the business must be able to show
        # when and to what the person agreed). The policy version is the
        # "last updated" date of the Privacy Policy/Terms in force at sign-up.
        "consents": _signup_consents(payload, now),
        "email_marketing_optin": bool(payload.email_marketing_optin),
    }
    await db.users.insert_one({**doc})
    # Logged right after the insert, before the OTP and welcome mail: those are
    # best-effort and swallow their own failures, so hanging the audit line off
    # them would lose the record of accounts that were genuinely created.
    await audit_log(db, REGISTER, email=email, role="customer",
                    meta={"name": doc["name"], "consent_account": True,
                          "email_marketing_optin": doc["email_marketing_optin"],
                          "policy_version": doc["consents"]["account"]["policy_version"]})
    if doc["email_marketing_optin"]:
        # Same path as the footer newsletter form: double opt-in confirmation
        # email, address check, consent stored on the marketing contact.
        try:
            from marketing import on_newsletter
            await on_newsletter(email, "account sign-up")
        except Exception:  # noqa: BLE001 — the account exists; marketing is best-effort
            logging.getLogger(__name__).exception("marketing opt-in at sign-up failed for %s", email)
    try:
        from sms import send_otp_sms, sms_configured
        if sms_configured():
            await send_otp_sms(doc["phone"], otp, doc["name"])
        else:
            from emailer import send_verification_otp
            await send_verification_otp(email, doc["name"], otp)
    except Exception:  # noqa: BLE001
        logging.getLogger(__name__).exception("verification OTP send failed for %s", email)
    try:
        from emailer import send_account_welcome
        await send_account_welcome(email, doc["name"])
    except Exception:  # noqa: BLE001
        logging.getLogger(__name__).exception("welcome email failed for %s", email)
    token = create_access_token(user_id, email, "customer")
    return AuthResponse(
        user=UserPublic(id=user_id, email=email, name=doc["name"], phone=doc["phone"], role="customer", created_at=now, email_verified=False),
        access_token=token,
    )


@auth_router.post("/login", response_model=AuthResponse)
async def login(payload: UserLogin):
    email = payload.email.lower()
    user = await db.users.find_one({"email": email})
    if not user or not verify_password(payload.password, user["password_hash"]):
        # Deliberately does NOT record whether the address exists. A failure row
        # that distinguished "no such user" from "wrong password" would turn the
        # audit trail into an account-enumeration oracle for anyone reading it.
        await audit_log(db, LOGIN_FAILED, email=email, meta={"reason": "invalid credentials"})
        raise HTTPException(status_code=401, detail="Invalid email or password")
    role = user.get("role", "customer")
    await audit_log(db, LOGIN, email=user["email"], role=role, meta={"role": role})
    token = create_access_token(user["id"], user["email"], role)
    return AuthResponse(user=public_user(user), access_token=token)


@auth_router.get("/me", response_model=UserPublic)
async def me(user: dict = Depends(get_current_user)):
    return public_user(user)


class PolicyConsent(BaseModel):
    agree: bool = False


@auth_router.post("/policy-consent", response_model=UserPublic)
async def policy_consent(payload: PolicyConsent, user: dict = Depends(get_current_user)):
    """An existing customer ticked "I have read the updated Privacy Notice and
    agree". Recorded the same way as at sign-up (DPDP s.6(10): provable)."""
    if not payload.agree:
        raise HTTPException(status_code=400, detail="Please tick the box to agree.")
    from legal_defaults import POLICY_VERSION
    now = datetime.now(timezone.utc).isoformat()
    rec = {"given": True, "at": now, "source": "policy update notice",
           "purpose": "create and run the account: verification, orders, delivery, support",
           "policy_version": POLICY_VERSION}
    await db.users.update_one({"id": user["id"]}, {"$set": {"consents.account": rec}})
    await audit_log(db, "POLICY_CONSENT", email=user.get("email", ""), role=user.get("role", ""),
                    meta={"policy_version": POLICY_VERSION})
    fresh = await db.users.find_one({"id": user["id"]}, {"_id": 0}) or user
    return public_user(fresh)


@auth_router.post("/logout")
async def logout(user: Optional[dict] = Depends(get_current_user_optional)):
    """Client-side token removal is what actually ends a bearer session.

    The dependency is OPTIONAL on purpose: a client clearing an already-expired
    token still gets a 200 and still logs out cleanly. Requiring a valid token
    would fail exactly the people whose session has gone stale.
    """
    if user:
        await audit_log(db, LOGOUT, email=user.get("email", ""), role=user.get("role", ""))
    return {"ok": True}


class OtpVerify(BaseModel):
    code: str


@auth_router.post("/verify-otp")
async def verify_otp(payload: OtpVerify, user: dict = Depends(get_current_user)):
    doc = await db.users.find_one({"id": user["id"]})
    if not doc:
        raise HTTPException(status_code=404, detail="User not found")
    if doc.get("email_verified"):
        return {"ok": True, "already_verified": True}
    if not doc.get("otp_hash"):
        raise HTTPException(status_code=400, detail="No verification pending. Request a new code.")
    exp = doc.get("otp_expires_at")
    if exp and datetime.fromisoformat(exp) < datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="Code expired. Request a new one.")
    if int(doc.get("otp_attempts", 0)) >= 5:
        raise HTTPException(status_code=429, detail="Too many attempts. Request a new code.")
    if not verify_password(payload.code.strip(), doc["otp_hash"]):
        await db.users.update_one({"id": user["id"]}, {"$inc": {"otp_attempts": 1}})
        raise HTTPException(status_code=400, detail="Incorrect code. Please try again.")
    await db.users.update_one(
        {"id": user["id"]},
        {"$set": {"email_verified": True}, "$unset": {"otp_hash": "", "otp_expires_at": "", "otp_attempts": ""}},
    )
    return {"ok": True}


@auth_router.post("/resend-otp")
async def resend_otp(user: dict = Depends(get_current_user)):
    doc = await db.users.find_one({"id": user["id"]})
    if not doc:
        raise HTTPException(status_code=404, detail="User not found")
    if doc.get("email_verified"):
        return {"ok": True, "already_verified": True}
    otp = f"{secrets.randbelow(1000000):06d}"
    await db.users.update_one(
        {"id": user["id"]},
        {"$set": {
            "otp_hash": hash_password(otp),
            "otp_expires_at": (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat(),
            "otp_attempts": 0,
        }},
    )
    try:
        from sms import send_otp_sms, sms_configured
        if sms_configured():
            await send_otp_sms(doc.get("phone", ""), otp, doc.get("name", ""))
        else:
            from emailer import send_verification_otp
            await send_verification_otp(doc["email"], doc.get("name", ""), otp)
    except Exception:  # noqa: BLE001
        logging.getLogger(__name__).exception("resend OTP failed for %s", doc.get("email"))
    return {"ok": True, "message": "A new code is on its way."}


class ForgotPasswordRequest(BaseModel):
    email: str


class ResetPasswordRequest(BaseModel):
    token: str
    password: str = Field(min_length=6, max_length=128)


@auth_router.post("/forgot-password")
async def forgot_password(payload: ForgotPasswordRequest):
    import hashlib
    email = payload.email.lower().strip()
    user = await db.users.find_one({"email": email})
    # Always return ok — never reveal whether an account exists.
    if user:
        raw = secrets.token_urlsafe(32)
        await db.users.update_one(
            {"id": user["id"]},
            {"$set": {
                "reset_token_hash": hashlib.sha256(raw.encode()).hexdigest(),
                "reset_expires_at": (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat(),
            }},
        )
        site = os.environ.get("SITE_URL", "http://localhost:3000").rstrip("/")
        reset_url = f"{site}/reset-password?token={raw}"
        try:
            from emailer import send_password_reset
            await send_password_reset(user["email"], user.get("name", ""), reset_url)
        except Exception:  # noqa: BLE001
            logging.getLogger(__name__).exception("password reset email failed for %s", email)
    return {"ok": True, "message": "If that email is registered, a reset link is on its way."}


@auth_router.post("/reset-password")
async def reset_password(payload: ResetPasswordRequest):
    import hashlib
    token = payload.token.strip()
    if not token:
        raise HTTPException(status_code=400, detail="Invalid or expired reset link.")
    thash = hashlib.sha256(token.encode()).hexdigest()
    user = await db.users.find_one({"reset_token_hash": thash})
    if not user:
        raise HTTPException(status_code=400, detail="This reset link is invalid or has expired. Please request a new one.")
    exp = user.get("reset_expires_at")
    if exp and datetime.fromisoformat(exp) < datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="This reset link has expired. Please request a new one.")
    await db.users.update_one(
        {"id": user["id"]},
        {
            "$set": {"password_hash": hash_password(payload.password)},
            "$unset": {"reset_token_hash": "", "reset_expires_at": ""},
        },
    )
    return {"ok": True}


# ============== PUBLIC EXTRAS ROUTER ==============
extras_router = APIRouter(prefix="/api", tags=["extras"])


async def _authors_order_mode() -> str:
    doc = await db.settings.find_one({"key": "authors_order"}, {"_id": 0, "value": 1})
    return (doc or {}).get("value") or "alpha"


@extras_router.get("/authors", response_model=List[Author])
async def list_authors():
    # Public page: hidden authors excluded, ordered per admin choice.
    # No cap — the roster is 140+ and grows.
    authors = await db.authors.find({"enabled": {"$ne": False}}, {"_id": 0}).to_list(None)
    if await _authors_order_mode() == "custom":
        authors.sort(key=lambda a: (a.get("order", 10**6), (a.get("name") or "").lower()))
    else:
        authors.sort(key=lambda a: (a.get("name") or "").lower())
    return authors


@extras_router.get("/authors/{author_id}", response_model=Author)
async def get_author(author_id: str):
    author = await db.authors.find_one({"id": author_id}, {"_id": 0})
    if not author:
        raise HTTPException(status_code=404, detail="Author not found")
    return author


# Honorifics and post-nominals that appear glued to a name in the Title Master
# but are not part of it. "Lohit Matani, IPS" is one author, not two, and the
# author record is filed as plain "Lohit Matani".
_HONORIFIC_PREFIX = re.compile(
    r"^(?:prof\.?|dr\.?|adv\.?|justice|hon\.?|shri|smt\.?|ca|cs|cma)\s+",
    re.IGNORECASE,
)


# Post-nominals typed into the record's own name field. One author is filed as
# "Dr K K Khandelwal, IAS (R)" -- books credit him as "K K Khandelwal" or
# "Dr K K Khandelwal" and never carry the suffix, so an exact-substring match
# missed him on all eleven of his titles, the most of any author. His page was
# also absent from the sitemap, which advertises only authors a book resolves to.
#
# \b binds only to the bare-word alternatives: "(retd.)" ends in a bracket, so a
# trailing \b after the whole group would never match it.
_POST_NOMINAL = re.compile(
    r"[,\s]+(?:(?:ias|ips|irs|ifs|irts|icas)\b|\(\s*r\s*\)|\(\s*retd\.?\s*\)).*$",
    re.IGNORECASE,
)


def author_match_key(name: str) -> str:
    """The form of an author's name we look for inside a book's author string."""
    n = re.sub(r"\s+", " ", (name or "").strip())
    # Strip repeatedly: "Prof. Dr. Anil Malhotra" carries two.
    while True:
        stripped = _HONORIFIC_PREFIX.sub("", n)
        if stripped == n:
            break
        n = stripped
    n = n.strip().lower()
    # Only drop the suffix while two or more words survive. "Rao, IAS" must not
    # collapse to "rao", which would match inside half the catalogue.
    without = _POST_NOMINAL.sub("", n).strip()
    return without if len(without.split()) >= 2 else n


def match_authors(book_author: str, index: List[dict]) -> List[str]:
    """Author ids whose name appears in `book_author`, in order of appearance.

    Books store their authors as one free-text string. The Title Master writes
    multi-author titles every way a human might -- "A & B", "A, B and C",
    "A, B, and C" -- and also writes post-nominals that look exactly like a
    separator ("Lohit Matani, IPS") and nested editor lists ("Daksh ( Editor -
    Shruti Vidyasagar, Sandhya P. R., ... and Harish Narasappa)"). Splitting
    that string on punctuation gets all of those wrong.

    So we do not split it. We ask which known authors appear inside it, which
    is the same question /authors/{id}/books already asks in the other
    direction, and it degrades gracefully: a name we have no record for simply
    contributes nothing instead of producing a bogus author.

    Matches must fall on word boundaries, or "Vishal" would match inside
    "Vishalakshi". Where two records both match and one's span sits inside the
    other's, the longer wins -- with records for both "Chythanya" and
    "K K Chythanya", the string "H Padamchand Khincha & K K Chythanya" names
    the latter, once.
    """
    haystack = re.sub(r"\s+", " ", (book_author or "")).lower()
    if not haystack:
        return []
    spans = []  # (start, end, author_id)
    for entry in index:
        key = entry.get("match_key") or ""
        if not key:
            continue
        for m in re.finditer(rf"(?<![\w']){re.escape(key)}(?![\w'])", haystack):
            spans.append((m.start(), m.end(), entry["id"]))
            break  # one hit per author is enough; we only need position
    # Longest first, then drop any span contained in one we already kept.
    spans.sort(key=lambda s: (s[0] - s[1], s[0]))
    kept: List[tuple] = []
    for start, end, aid in spans:
        if any(start >= k[0] and end <= k[1] for k in kept):
            continue
        if any(aid == k[2] for k in kept):
            continue
        kept.append((start, end, aid))
    kept.sort(key=lambda s: s[0])
    return [aid for _, _, aid in kept]


# Spellings a book uses for an author we file under a different one.
#
# The book's author line and the author record are maintained by different
# people at different times, and they disagree in ways no rule can bridge
# safely. Three kinds appear here:
#
#   spacing   "AP Bhardwaj" / "A P Bhardwaj", "NS Nappinai" / "N S Nappinai"
#   misspelt  "Mukesh Butani" for Bhutani, "N Vijiayaraghavan", "Kacchwaha"
#   different "Apoorva Kumar Singh" where the record says "Apoorva K Singh"
#
# A general fuzzy match would cover all three and is exactly what must not be
# used: the cost of a wrong match is a real person's biography printed under
# another person's name. Measured, a rule that merely collapsed spaced initials
# made things WORSE -- 164 books correct down to 146 -- because it also fused
# names that should stay apart. So this is a list, not an algorithm. Every
# entry was read and confirmed against the record's own bio.
#
# Keyed by author id. Add a line when a book credits someone we already hold
# under another spelling; it takes effect on deploy, with no data migration.
AUTHOR_ALIASES: dict = {
    "a-p-bhardwaj": ("AP Bhardwaj", "Ap Bhardwaj", "A P Bharadwaj"),
    "ss-naganand": ("S S Naganand",),
    "p-v-srinivasan": ("PV Srinivasan",),
    "n-vijayaraghavan": ("N Vijiayaraghavan",),
    "mukesh-bhutani": ("Mukesh Butani",),
    "ns-nappinai": ("N S Nappinai",),
    "sandhya-p.r.": ("Sandhya P. R.", "Sandhya P. R"),
    "somesh-upadhyay": ("Somesh Upadhyay",),
    "tg-suresh": ("T G Suresh",),
    "md.-tauseef-alam-": ("Md Tauseef Alam",),
    "richa-kachhwaha": ("Richa Kacchwaha",),
    "apoorva-k-singh": ("Apoorva Kumar Singh",),
    # The Hindi edition credits him in Devanagari. Same man, and no
    # normalisation can cross scripts -- only a list can.
    "dr.-kuldip-chand-agnihotri-": ("प्रोफेसर कुलदीप चन्द अग्निहोत्री",),
    # Disaster Management credits "P Kumar" and "Praveen Kumar" as if they were
    # two people. Confirmed one man by the editorial team, 2026-08-25. An alias
    # rather than a second record, or his one title would show him twice.
    "p-kumar": ("Praveen Kumar",),
    # His portrait arrived as "Harish Byrasandra Narasappa"; the sheet, the book
    # and DAKSH all say "Harish Narasappa". Without this the photo matches
    # nobody and he is the one author of the fourteen who lands without one.
    "harish-narasappa": ("Harish Byrasandra Narasappa",),
}


# Every PDP view would otherwise re-read the whole 140+ roster to answer one
# book. The index is names only and rebuilt on a short TTL, so an edit in
# Admin shows up within the minute without a restart.
_author_index_cache: Optional[List[dict]] = None
_author_index_at: float = 0.0
_AUTHOR_INDEX_TTL = 60.0


async def _author_index() -> List[dict]:
    global _author_index_cache, _author_index_at
    now = time.monotonic()
    if _author_index_cache is None or now - _author_index_at > _AUTHOR_INDEX_TTL:
        rows = await db.authors.find(
            {"enabled": {"$ne": False}}, {"_id": 0, "id": 1, "name": 1}
        ).to_list(None)
        # One entry per spelling, all pointing at the same id. match_authors
        # dedupes by id, so an author whose book names them twice over -- once
        # as filed and once as an alias -- still renders once.
        _author_index_cache = []
        for r in rows:
            if not r.get("id"):
                continue
            for spelling in (r.get("name", ""), *AUTHOR_ALIASES.get(r["id"], ())):
                key = author_match_key(spelling)
                if key:
                    _author_index_cache.append({"id": r["id"], "match_key": key})
        _author_index_at = now
    return _author_index_cache


@extras_router.get("/books/{book_id}/authors", response_model=List[Author])
async def book_authors(book_id: str):
    """The author records behind a book, for the About the Author section.

    The book carries its own author_bio, but that is a separate copy that
    drifts from the author page. The author record is the source of truth; the
    frontend falls back to author_bio only when this returns nothing.
    """
    book = await db.books.find_one({"id": book_id}, {"_id": 0, "author": 1})
    if not book:
        raise HTTPException(status_code=404, detail="Book not found")
    ids = match_authors(book.get("author", ""), await _author_index())
    if not ids:
        return []
    rows = await db.authors.find({"id": {"$in": ids}}, {"_id": 0}).to_list(None)
    by_id = {r["id"]: r for r in rows}
    return [by_id[i] for i in ids if i in by_id]


async def books_for_authors(author_ids: Optional[set] = None) -> dict:
    """author id -> the books crediting them, using the ONE matcher.

    This used to be a Mongo $regex on the record's raw name, with only the
    literal "Prof. " and "Dr. " stripped. It failed the moment a book spelled an
    honorific differently: Prof Dr Aditya Tomar is filed as "Prof Dr" and his
    book credits "Prof (Dr)", so his page reported zero titles while the product
    page listed him correctly. One bracket.

    It also passed a user-editable name straight into a regex, so the dots in
    "Sandhya P.R." matched any character.

    Same answer as the PDP now, aliases and all, because it is the same code.
    """
    if author_ids is not None:
        # One author's page: use the memoised author -> book-id map and fetch
        # only that author's books. This used to load EVERY field of EVERY book
        # and run the matcher over all of them for each author page (~0.5 s,
        # growing with the catalogue). Same matcher, same answer, same order.
        id_map = await _author_book_ids()
        wanted = {aid: id_map.get(aid, []) for aid in author_ids}
        ids = list({i for v in wanted.values() for i in v})
        docs = {d["id"]: d async for d in db.books.find({"id": {"$in": ids}}, {"_id": 0})} if ids else {}
        return {aid: [docs[i] for i in v if i in docs] for aid, v in wanted.items() if v}
    index = await _author_index()
    books = await db.books.find({}, {"_id": 0}).to_list(None)
    out: dict = {}
    for book in books:
        for aid in match_authors(book.get("author", ""), index):
            out.setdefault(aid, []).append(book)
    return out


_AUTHOR_MAP_MEMO = None


async def _author_book_ids() -> dict:
    """author id -> [book ids], in catalogue order, built from `id` + `author`
    only. Memoised for 60 s (the same window as _author_index) and dropped at
    once by any admin write (cache.py's shared version)."""
    global _AUTHOR_MAP_MEMO
    if _AUTHOR_MAP_MEMO is None:
        from cache import Memo, shared_version
        _AUTHOR_MAP_MEMO = Memo(shared_version(db))

    async def build() -> dict:
        index = await _author_index()
        out: dict = {}
        async for b in db.books.find({}, {"_id": 0, "id": 1, "author": 1}):
            for aid in match_authors(b.get("author", ""), index):
                out.setdefault(aid, []).append(b["id"])
        return out

    return await _AUTHOR_MAP_MEMO.get("author_book_ids", 60, build)


@extras_router.get("/authors/{author_id}/books")
async def author_books(author_id: str):
    author = await db.authors.find_one({"id": author_id}, {"_id": 0, "id": 1})
    if not author:
        raise HTTPException(status_code=404, detail="Author not found")
    return (await books_for_authors({author_id})).get(author_id, [])[:50]



async def refresh_review_stats(book_id: Optional[str] = None) -> int:
    """Write each book's REAL review figures: review_count and rating_avg.

    The page and its Google markup show stars only from these. `rating` on the
    book is the 4.5 every title was created with, and showing it beside "No
    reviews yet" was a score nobody gave. Reviews are purchase-verified
    (create_review). With book_id, refreshes that one book (also to 0 when its
    last review is gone); without, every reviewed book (startup backfill).
    """
    # A review hidden in Admin → Reviews no longer counts (reviews_admin.py).
    match = {**({"book_id": book_id} if book_id else {}), "hidden": {"$ne": True}}
    n = 0
    seen = set()
    async for g in db.reviews.aggregate([
        {"$match": match},
        {"$group": {"_id": "$book_id", "n": {"$sum": 1}, "avg": {"$avg": "$rating"}}},
    ]):
        if not g.get("_id"):
            continue
        seen.add(g["_id"])
        await db.books.update_one({"id": g["_id"]}, {"$set": {
            "review_count": int(g["n"]), "rating_avg": round(float(g["avg"] or 0), 1)}})
        n += 1
    if book_id and book_id not in seen:
        await db.books.update_one({"id": book_id}, {"$set": {"review_count": 0, "rating_avg": None}})
    return n


@extras_router.get("/books/{book_id}/reviews", response_model=List[Review])
async def list_reviews(book_id: str):
    # Hidden in Admin → Reviews: off the site, kept on record (reviews_admin.py).
    reviews = await db.reviews.find({"book_id": book_id, "hidden": {"$ne": True}}, {"_id": 0}).sort([("created_at", -1)]).to_list(200)
    return reviews


def owned_orders(user: dict) -> dict:
    """The orders that are this person's: placed while signed in, or without an
    account using their email (checkout needs none since 31 Dec 2026). The email
    counts only once they proved it is theirs: orders carry an address."""
    mine = {"user_id": user["id"]}
    email = str(user.get("email") or "").strip()
    if not (email and user.get("email_verified")):
        return mine
    return {"$or": [mine, {"user_id": None, "email": {"$in": sorted({email, email.lower()})}}]}


@extras_router.post("/books/{book_id}/reviews", response_model=Review)
async def create_review(book_id: str, payload: ReviewCreate, user: dict = Depends(get_current_user)):
    book = await db.books.find_one({"id": book_id}, {"_id": 0})
    if not book:
        raise HTTPException(status_code=404, detail="Book not found")
    # Require a purchase: the user must have a paid order containing this book.
    purchased = await db.orders.find_one(
        {**owned_orders(user), "payment_status": "paid", "items.book_id": book_id},
        {"_id": 0, "id": 1},
    )
    if not purchased:
        raise HTTPException(status_code=403, detail="You can only review a book you've purchased.")
    # One review per user per book
    existing = await db.reviews.find_one({"book_id": book_id, "user_id": user["id"]})
    if existing:
        raise HTTPException(status_code=400, detail="You have already reviewed this book")
    doc = {
        "id": str(uuid.uuid4()),
        "book_id": book_id,
        "user_id": user["id"],
        "user_name": user["name"],
        "rating": payload.rating,
        "title": payload.title.strip(),
        "comment": payload.comment.strip(),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    await db.reviews.insert_one({**doc})
    try:
        await refresh_review_stats(book_id)
    except Exception:  # noqa: BLE001 — the review is saved; the count catches up at next start
        logging.getLogger(__name__).exception("review stats refresh failed for %s", book_id)
    try:
        from emailer import send_review_submitted
        await send_review_submitted(user.get("email"), user.get("name", ""), book.get("title", "your book"), payload.rating)
    except Exception:  # noqa: BLE001
        logging.getLogger(__name__).exception("review confirmation email failed")
    return Review(**doc)


@extras_router.get("/my/orders")
async def my_orders(user: dict = Depends(get_current_user)):
    orders = await db.orders.find(
        owned_orders(user), {"_id": 0}
    ).sort([("created_at", -1)]).to_list(200)
    return orders


# ============== ADMIN ROUTER ==============
admin_router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_admin)])


# ---- Authors management ----
def _author_slug(name: str) -> str:
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-zA-Z0-9]+", "-", s).strip("-").lower()
    return s or "author"


@admin_router.get("/authors")
async def admin_list_authors():
    """Full roster including hidden authors, in the site's current order.

    WHY EACH ROW CARRIES ITS SITEMAP STATUS

    The sitemap advertises an author only if they have at least one live title
    — a deliberate rule, so Google is never handed a dead-end page. (A bio was
    also required until 2026-09-30; see the sitemap in server.py for why that
    was dropped.) What was wrong originally is that the rule's cost was
    invisible.

    Somesh Kumar Upadhyay ranked 8th for a 260-a-month keyword and was the
    highest-traffic landing page on the site, and his page was not in the
    sitemap, because his bio is empty. Nothing anywhere said so. The only way
    to find out was to diff 160 author ids against the sitemap XML by hand,
    which is what it took to find it.

    So the reason travels with the row. `title_count` is NOT used for this —
    it is stale (it reads 1 for authors whose book is no longer on sale), and
    the sitemap has ignored it for exactly that reason since the day it was
    written. The live matcher is asked instead, which is the same question the
    author's own page asks when it renders.
    """
    authors = await db.authors.find({}, {"_id": 0}).to_list(None)
    with_books = await books_for_authors()
    for a in authors:
        # Must mirror the sitemap rule in server.py exactly, or this screen
        # reports a status the XML does not have.
        has_books = bool(with_books.get(a.get("id")))
        a["in_sitemap"] = has_books
        a["sitemap_reason"] = "" if has_books else "No live titles"
        # What the matcher actually found, so a stale title_count is obvious
        # rather than quietly believed.
        a["live_title_count"] = len(with_books.get(a.get("id")) or [])

    mode = await _authors_order_mode()
    if mode == "custom":
        authors.sort(key=lambda a: (a.get("order", 10**6), (a.get("name") or "").lower()))
    else:
        authors.sort(key=lambda a: (a.get("name") or "").lower())
    return {"authors": authors, "order_mode": mode}


@admin_router.put("/authors-order-mode")
async def admin_set_author_order_mode(mode: str = "alpha"):
    mode = "custom" if mode == "custom" else "alpha"
    await db.settings.update_one(
        {"key": "authors_order"}, {"$set": {"key": "authors_order", "value": mode}}, upsert=True
    )
    return {"ok": True, "order_mode": mode}


@admin_router.put("/authors-order")
async def admin_reorder_authors(payload: AuthorOrder):
    """Persist a custom order and switch the site to custom ordering."""
    for i, aid in enumerate(payload.ids):
        await db.authors.update_one({"id": aid}, {"$set": {"order": i}})
    await db.settings.update_one(
        {"key": "authors_order"}, {"$set": {"key": "authors_order", "value": "custom"}}, upsert=True
    )
    return {"ok": True, "count": len(payload.ids)}


@admin_router.post("/authors")
async def admin_create_author(payload: AuthorWrite):
    if not (payload.name or "").strip():
        raise HTTPException(status_code=400, detail="Name is required")
    base = _author_slug(payload.name)
    aid = base
    n = 2
    while await db.authors.find_one({"id": aid}):
        aid = f"{base}-{n}"
        n += 1
    last = await db.authors.find({}, {"_id": 0, "order": 1}).sort("order", -1).limit(1).to_list(1)
    nxt = (last[0].get("order", 0) + 1) if last else 0
    doc = {
        "id": aid,
        "name": payload.name.strip(),
        "bio": (payload.bio or "").strip(),
        "photo": (payload.photo or "").strip(),
        "affiliation": (payload.affiliation or "").strip(),
        "specialty": (payload.specialty or "").strip(),
        "category": (payload.category or "").strip(),
        "title_count": 0,
        "enabled": True if payload.enabled is None else payload.enabled,
        "order": nxt,
    }
    await db.authors.insert_one(doc)
    doc.pop("_id", None)
    return doc


@admin_router.patch("/authors/{author_id}")
async def admin_update_author(author_id: str, payload: AuthorWrite):
    existing = await db.authors.find_one({"id": author_id})
    if not existing:
        raise HTTPException(status_code=404, detail="Author not found")
    updates = {k: v for k, v in payload.model_dump(exclude_none=True).items()}
    for str_field in ("name", "bio", "photo", "affiliation", "specialty", "category"):
        if str_field in updates:
            updates[str_field] = str(updates[str_field]).strip()
    if updates:
        await db.authors.update_one({"id": author_id}, {"$set": updates})
    doc = await db.authors.find_one({"id": author_id}, {"_id": 0})
    return doc


@admin_router.delete("/authors/{author_id}")
async def admin_delete_author(author_id: str):
    res = await db.authors.delete_one({"id": author_id})
    if res.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Author not found")
    return {"ok": True}


@admin_router.post("/orders/{order_id}/payment-link")
async def admin_send_payment_link(order_id: str):
    """Email the customer a link that reopens this exact order for payment.

    Manual on purpose. An abandoned order is a judgement call — one placed an
    hour ago by someone still deciding is not the same as one from last week,
    and nobody wants an automatic chaser to be the site's first instinct. Once
    there is enough of a pattern to read, the same call can run on a schedule.
    """
    order = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.get("payment_status") == "paid":
        raise HTTPException(status_code=400, detail="This order is already paid.")
    if not order.get("email"):
        raise HTTPException(status_code=400, detail="This order has no email address.")

    # Late imports: payments imports extensions for `db`, so a module-level
    # import here would close the loop.
    from payments import make_payment_token
    from emailer import send_payment_link

    site = (os.environ.get("SITE_URL") or "https://www.oakbridge.in").rstrip("/")
    url = f"{site}/pay/{order_id}?t={make_payment_token(order_id)}"

    ok = await send_payment_link(order, url)
    if ok:
        await db.orders.update_one(
            {"id": order_id},
            {
                "$set": {"payment_link_sent_at": datetime.now(timezone.utc).isoformat()},
                "$inc": {"payment_link_count": 1},
            },
        )
    return {"ok": bool(ok), "to": order.get("email")}


@admin_router.post("/orders/{order_id}/reconcile-payment")
async def admin_reconcile_payment(order_id: str):
    """Ask Razorpay what it actually holds for this order, and settle it if paid.

    For the case the order list cannot distinguish on its own: "pending" means no
    confirmation reached us, which looks identical whether the customer walked
    away or whether they paid and the confirmation went missing. Only Razorpay
    knows which, so this asks.

    Read-then-settle, never the reverse — it can mark an order paid but has no
    path to marking one failed, so pressing it on the wrong order does nothing.
    """
    order = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    # Late import: payments imports extensions for `db`, so a module-level
    # import here would close the loop.
    from payments import reconcile_order

    return await reconcile_order(order, source="admin")


def _range_window(frm: str | None, to: str | None) -> dict:
    """Turn two ISO strings from the dashboard into a `created_at` filter.

    THE FORMAT HAS TO MATCH THE WRITE, not merely parse. Every `created_at` in
    this database is a STRING produced by `datetime.now(timezone.utc).isoformat()`
    -- "2026-08-31T07:40:36.373000+00:00" -- and Mongo compares strings
    lexicographically, with no idea they are dates. A bound built any other way
    still compares, it just compares wrong: "...Z" sorts after "...+00:00" at an
    identical instant, and a naive local-time bound is off by the offset. So the
    incoming value is parsed and re-emitted through the same call the writer
    uses, and the comparison is then plain text against plain text.

    The browser sends real instants, converted from the admin's own clock, which
    is what makes "this month" mean the month they are living in rather than the
    month in UTC -- a distinction that matters at 3am in Gurugram, where the
    date has already turned but UTC still says yesterday.

    An unparseable bound is dropped rather than raising. A dashboard that 500s
    because a date input was mid-edit is worse than one showing all time.
    """
    window: dict = {}
    for key, raw in (("$gte", frm), ("$lte", to)):
        if not raw:
            continue
        try:
            parsed = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        except (ValueError, TypeError):
            continue
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        window[key] = parsed.astimezone(timezone.utc).isoformat()
    return window


@admin_router.get("/stats")
async def admin_stats(
    frm: str | None = Query(None, alias="from"),
    to: str | None = Query(None),
):
    """Dashboard numbers, optionally narrowed to a date range.

    WHAT THE RANGE DOES AND DOES NOT TOUCH is the whole design. Money and events
    -- orders, revenue, new customers, sign-ups, submissions -- are things that
    HAPPENED, so they answer to a range. Titles on sale and stock levels are
    things that ARE TRUE NOW; asking how many books you sold in July is a
    question, asking how many books you had in July is a different and much
    harder one that this endpoint does not pretend to answer. Those come back
    unscoped, and the UI labels them ALL TIME so the two kinds of number can
    never be read as the same kind.

    Without `from`/`to` the window is empty and every figure is all-time, which
    is exactly the behaviour this endpoint had before ranges existed.
    """
    window = _range_window(frm, to)
    # For records whose only date IS their creation -- a sign-up, a submission,
    # a customer account. Orders use `_when` below instead, because an order has
    # two dates and the interesting one is when the money moved.
    in_range = {"created_at": window} if window else {}

    # Books is the catalogue, not a sales figure, so it ignores the range --
    # and it excludes hampers, which live in db.books so they can be sold
    # through the same cart but are not titles. Counting them here was why this
    # tile said 195 while the bookstore's categories added up to 194.
    books = await db.books.count_documents({"product_type": {"$ne": "hamper"}})
    # Counted over the same effective date as the money, so the Orders tile and
    # the Revenue tile can never describe different sets of orders.
    orders_agg = await db.orders.aggregate([
        {"$addFields": {"_when": {"$ifNull": ["$paid_at", "$created_at"]}}},
        *([{"$match": {"_when": window}}] if window else []),
        {"$count": "n"},
    ]).to_list(1)
    orders = orders_agg[0]["n"] if orders_agg else 0
    customers = await db.users.count_documents({"role": "customer"})
    new_customers = await db.users.count_documents({"role": "customer", **in_range})
    recent = await db.orders.find({}, {"_id": 0}).sort([("created_at", -1)]).limit(5).to_list(5)

    # ===== Revenue is money RECEIVED =====
    #
    # This aggregation used to sum every order regardless of payment state, so
    # the headline Revenue tile included abandoned checkouts. An order document
    # is written BEFORE the customer reaches Razorpay — it has to be, since the
    # payment needs something to attach to — which means a closed payment window
    # leaves behind a full-looking order carrying a rupee figure that was never
    # collected. Roughly 40% of recent orders are in that state, so the overstatement
    # was not marginal.
    #
    # Grouping by payment_status in one pass gives paid and unpaid separately at
    # the cost of a single round trip. There is no refund path in the backend yet
    # — payments.py only ever writes pending/paid/failed — so no "refunded" bucket
    # is reported here. When refunds land, they belong in this same aggregation.
    #
    # $ifNull guards documents predating the field. Order.payment_status has
    # defaulted to "pending" since server.py:183, so this should never fire — but
    # if it ever did, the safe place for an unknown order is unpaid, not revenue.
    #
    # THE WINDOW IS APPLIED TO WHEN THE MONEY MOVED, not when the order was
    # created. An order placed on 31 July and paid on 2 August is August's
    # revenue -- that is what a bank statement will say, and this is the tile
    # someone reconciles against one. `paid_at` is null on anything unpaid, so
    # those fall back to created_at, which is the only date they have.
    by_state = await db.orders.aggregate([
        {"$addFields": {"_when": {"$ifNull": ["$paid_at", "$created_at"]}}},
        *([{"$match": {"_when": window}}] if window else []),
        {"$group": {
            # Grouped by payment state AND by whether the amount has been
            # written off, so the two can be reported apart in ONE pass. A
            # second aggregation would need its own `_when` expression, and the
            # moment there are two copies of that expression they can drift —
            # which is the whole reason the Orders tile shares this one.
            "_id": {
                "state": {"$ifNull": ["$payment_status", "pending"]},
                "written_off": {"$eq": [{"$ifNull": ["$written_off", False]}, True]},
            },
            "total": {"$sum": "$total"},
            "count": {"$sum": 1},
        }},
    ]).to_list(40)
    # Accumulate rather than assign. Mongo groups case-sensitively, so "Paid" and
    # "paid" would arrive as two rows; a dict comprehension keyed on the lowercased
    # status would silently keep only the last one and drop the other bucket's
    # money. Every writer is lowercase today, so this cannot fire — but the failure
    # mode is an understated revenue figure with no error, on the very tile this
    # change exists to make trustworthy.
    totals: dict = {}
    written_off_total = 0
    written_off_count = 0
    for r in by_state:
        key = r["_id"] if isinstance(r["_id"], dict) else {"state": r["_id"]}
        state = str(key.get("state") or "pending").lower()
        amount = r.get("total") or 0
        count = r.get("count") or 0
        # A written-off amount is one the team has accepted is never arriving.
        # It is reported on its own rather than folded into Not collected.
        #
        # The `state != "paid"` guard is deliberate and defensive. Writing off a
        # paid order is refused by the endpoint, and a later capture clears the
        # flag — so this cannot happen. But if it ever did, the failure mode of
        # trusting the flag would be an UNDERSTATED revenue figure with no
        # error, on the tile the business is run from. Money that Razorpay says
        # was captured is revenue, whatever any flag says.
        if key.get("written_off") and state != "paid":
            written_off_total += amount
            written_off_count += count
            continue
        acc = totals.setdefault(state, {"total": 0, "count": 0})
        acc["total"] += amount
        acc["count"] += count

    def _sum(state: str, field: str) -> int:
        return (totals.get(state) or {}).get(field, 0) or 0

    revenue = _sum("paid", "total")
    paid_orders = _sum("paid", "count")
    pending_revenue = _sum("pending", "total")
    pending_orders = _sum("pending", "count")
    failed_orders = _sum("failed", "count")

    # Sign-ups and submissions are events, so they follow the range. Stock is a
    # state, so it does not: "how many titles are low right now" is the only
    # question the books collection can actually answer, since it keeps no
    # history of what the stock level used to be.
    waitlist_signups = await db.newsletter.count_documents(in_range)
    submissions = await db.submissions.count_documents(in_range)
    # THESE MUST MATCH THE INVENTORY SCREEN, and twice they did not.
    #
    # The threshold was a literal 5 here while Inventory used 10, so the same
    # catalogue reported 13 low-stock items on the dashboard and 17 on the page
    # the strip links to. It now comes from the shared `low_stock_threshold`
    # setting that both read.
    #
    # And hampers are counted, where they were previously excluded. That
    # exclusion was borrowed from the Books tile, which is right there: Books
    # means titles on sale. Stock is a different question -- a hamper is
    # physical, shippable and can sell out, Inventory has always listed it, and
    # a restock warning that silently ignores one of the things you stock is
    # worse than one that counts it.
    from features import _low_stock_threshold  # late import avoids a cycle
    threshold = await _low_stock_threshold()
    low_stock_count = await db.books.count_documents({"stock": {"$lte": threshold, "$gt": 0}})
    out_of_stock_count = await db.books.count_documents({"stock": {"$lte": 0}})

    return {
        # --- scoped by the range (all-time when none was sent) ---
        "orders": orders,
        "revenue": revenue,              # paid only — see the aggregation above
        "paid_orders": paid_orders,
        "pending_orders": pending_orders,
        "pending_revenue": pending_revenue,
        "failed_orders": failed_orders,
        # Amounts a superadmin has written off as never arriving. Excluded from
        # pending_revenue above, and reported here so the Not collected tile can
        # say where the money went instead of appearing to lose it.
        "written_off_revenue": written_off_total,
        "written_off_orders": written_off_count,
        "new_customers": new_customers,
        "waitlist_signups": waitlist_signups,
        "submissions": submissions,
        # --- never scoped: these are states, not events ---
        "books": books,
        "customers": customers,          # all-time total, for context under new_customers
        "low_stock_books": low_stock_count,
        # Echoed so the alert strip can name the threshold it used rather than
        # printing a count whose meaning lives on another screen.
        "low_stock_threshold": threshold,
        "out_of_stock_books": out_of_stock_count,
        "recent_orders": recent,
        # The window ACTUALLY applied. The dashboard labels itself from this
        # rather than from the buttons, because the two differ whenever a bound
        # failed to parse and was silently dropped -- and a label that says
        # "01 Aug - 31 Aug" over all-time numbers is worse than no label.
        "range": {
            "from": window.get("$gte"),
            "to": window.get("$lte"),
            "applied": bool(window),
        },
    }


# ============== RELEASE ORDER ==============
#
# `release_rank` is the manual publication order of the catalogue — rank 1 is
# the most recent title — and it is what the "Newest" and "New Arrivals" sorts
# actually run on. It is stamped onto books from release_order.json, matched by
# ISBN, by Admin → "Apply release order".
#
# The gap that file leaves: it is a snapshot. Every title added afterwards
# matches nothing in it and carries no rank, and an unranked book sorts to the
# very end of "Newest" — the one place someone would look for a book they had
# just added.
#
# So an unranked book gets a rank derived from its publication year, placed
# among the titles published in that year. Fractional on purpose: it slots
# between two existing ranks without renumbering anything, so applying the real
# order later still overwrites it cleanly and no other book moves.

_release_order_cache: Optional[List[dict]] = None


def _release_order() -> List[dict]:
    """release_order.json, read once. Returns [] if it is missing or unreadable."""
    global _release_order_cache
    if _release_order_cache is None:
        import json as _json

        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "release_order.json")
        try:
            with open(path, encoding="utf-8") as fh:
                _release_order_cache = _json.load(fh)
        except Exception:  # noqa: BLE001
            logging.getLogger(__name__).exception("Could not read release_order.json")
            _release_order_cache = []
    return _release_order_cache


def rank_for_year(year: Optional[int]) -> float:
    """Where a book published in `year` belongs in the release order.

    Ranks ascend as publication dates get older, so this finds the first rank
    whose year is already at or below the book's, and sits half a step in front
    of it — making the book the newest of its own year rather than the oldest.

    With no year, or no order file, it goes to the front. A book somebody just
    added is far more likely to be new than to be the oldest thing we sell, and
    the person who added it is about to go looking for it.
    """
    entries = [e for e in _release_order() if e.get("year") and e.get("rank")]
    if not entries:
        return 0.5
    if not year:
        return 0.5

    older_or_same = [e for e in entries if int(e["year"]) <= int(year)]
    if not older_or_same:
        # Newer than everything in the catalogue.
        return 0.5
    return float(min(e["rank"] for e in older_or_same)) - 0.5


def _finalise_volume_set(doc: dict) -> None:
    """Normalise the volumes, refuse a malformed set, derive `pages`.

    Shared by create and update so the two cannot drift — the failure mode of
    validating in one and not the other is a set that is well-formed when it is
    created and broken the first time it is edited.
    """
    doc["volumes"] = volume_sets.normalise(doc.get("volumes"))
    err = volume_sets.validate(bool(doc.get("is_volume_set")), doc["volumes"])
    if err:
        raise HTTPException(status_code=400, detail=err)
    volume_sets.apply(doc)


def clean_store_links(raw) -> dict:
    """Only https links, under known-looking store ids; empty values dropped.
    These are shown as buttons on the book page, so nothing but a plain web
    link may get through (no javascript:, no relative paths)."""
    out = {}
    for k, v in (raw or {}).items() if isinstance(raw, dict) else []:
        key = re.sub(r"[^a-z0-9-]", "", str(k).lower())[:30]
        url = str(v or "").strip()
        if len(key) >= 2 and url.lower().startswith("https://") and len(url) <= 500 and " " not in url:
            out[key] = url
        if len(out) >= 12:
            break
    return out


NOT_WAREHOUSE_COUNTED = ("hamper", "pack")
STOCK_LOCKED_MSG = ("Stock for this book is counted in the warehouse now. Change it in "
                    "Admin → Warehouse → Stock (Adjust) — the website follows automatically.")


async def warehouse_owns_stock(product_type: Optional[str]) -> bool:
    """One stock number (Nov 2026): once the warehouse is LIVE, a book's stock
    is its shelf count and changes only through Warehouse → Inventory, where
    every change is a ledger line. Typing website stock elsewhere used to move
    the warehouse count by the same amount behind the admin's back — the
    Man & The Judge −96. Packs and hampers are not counted in the warehouse;
    their stock stays website-only and editable here."""
    if (product_type or "book") in NOT_WAREHOUSE_COUNTED:
        return False
    try:
        from warehouse import warehouse_is_master
        return await warehouse_is_master()
    except Exception:  # noqa: BLE001 — never block an edit on a lookup hiccup
        return False




async def _refuse_isbn_clash(isbn, product_type, exclude_id: Optional[str] = None) -> None:
    """One ISBN = one single-book listing. To show a set in Books AND Gifting,
    make a pack and a hamper of its titles (both share the real stock)."""
    key = isbn_key(isbn)
    if len(key) < 10:
        return
    digits = "[^0-9Xx]*".join(re.escape(ch) for ch in key)
    q = {"isbn": {"$regex": f"^[^0-9Xx]*{digits}[^0-9Xx]*$"}}
    if exclude_id:
        q["id"] = {"$ne": exclude_id}
    others = await db.books.find(q, {"_id": 0, "id": 1, "title": 1, "isbn": 1, "product_type": 1}).to_list(20)
    hit = isbn_clash(isbn, product_type, others)
    if hit:
        raise HTTPException(status_code=409, detail=(
            f"ISBN {isbn} is already used by “{hit.get('title', '')}”. One book can be listed only once — to show it in "
            "Gifting too, make a hamper of it; for a set of several books, make a pack."))


@admin_router.post("/books")
async def admin_create_book(payload: BookAdminCreate):
    doc = clean_book_fields({"id": str(uuid.uuid4()), **payload.model_dump()})
    await _refuse_isbn_clash(doc.get("isbn"), doc.get("product_type"))
    doc["store_links"] = clean_store_links(doc.get("store_links"))
    doc["gallery"] = clean_gallery(doc.get("gallery"))
    if doc.get("coming_soon") and doc.get("pod"):
        raise HTTPException(status_code=400, detail="A book can be a pre-order or print on demand, not both.")
    doc["pod"] = bool(doc.get("pod"))
    if doc.get("coming_soon"):
        doc["stock"] = 0  # a pre-order has no copies yet (see admin_update_book)
    if await warehouse_owns_stock(doc.get("product_type")):
        # A new title has no copies counted yet: it starts at 0 and the
        # warehouse gives it its first count (Save count / Set both).
        doc["stock"] = 0
    _finalise_volume_set(doc)
    # Without this a book added here can never appear under "Newest".
    #
    # That sort runs on release_rank, which is stamped from release_order.json
    # by ISBN. A title added after that file was generated matches nothing, so
    # it keeps no rank at all, and the sort pushes unranked books to the very
    # end — behind all 251 that do have one. It looked like the book had not
    # saved.
    doc.setdefault("release_rank", rank_for_year(doc.get("publication_year")))
    await db.books.insert_one({**doc})
    return doc


async def _notify_back_in_stock(book: dict) -> None:
    """Email everyone waiting on this title, then clear the waitlist (one-shot)."""
    try:
        subs = await db.stock_notifications.find({"book_id": book["id"]}, {"_id": 0}).to_list(2000)
        if not subs:
            return
        from emailer import send_back_in_stock  # late import avoids circular import
        for s in subs:
            try:
                await send_back_in_stock(s["email"], book)
            except Exception:  # noqa: BLE001
                logging.getLogger(__name__).exception("back-in-stock email failed for %s", s.get("email"))
        await db.stock_notifications.delete_many({"book_id": book["id"]})
    except Exception:  # noqa: BLE001
        logging.getLogger(__name__).exception("back-in-stock processing failed for book %s", book.get("id"))


@admin_router.patch("/books/{book_id}")
async def admin_update_book(book_id: str, payload: BookAdminUpdate):
    updates = clean_book_fields({k: v for k, v in payload.model_dump().items() if v is not None})
    if "store_links" in updates:
        updates["store_links"] = clean_store_links(updates["store_links"])
    if "gallery" in updates:
        updates["gallery"] = clean_gallery(updates["gallery"])
    if not updates:
        raise HTTPException(status_code=400, detail="No updates provided")
    prev = await db.books.find_one(
        {"id": book_id},
        {"_id": 0, "stock": 1, "release_rank": 1, "is_volume_set": 1, "volumes": 1, "coming_soon": 1, "pod": 1, "product_type": 1},
    )
    if prev is None:
        raise HTTPException(status_code=404, detail="Book not found")
    if "isbn" in updates:
        # Checked only when the ISBN actually changes, so a duplicate made
        # before this check can still be edited (and switched off).
        old = await db.books.find_one({"id": book_id}, {"_id": 0, "isbn": 1})
        if isbn_key(updates["isbn"]) != isbn_key((old or {}).get("isbn")):
            await _refuse_isbn_clash(updates["isbn"], updates.get("product_type", prev.get("product_type")), exclude_id=book_id)
    # A pre-order is a promise of a publication day; print on demand is a
    # promise of 5–7 working days. One book can't make both.
    if updates.get("coming_soon", prev.get("coming_soon")) and updates.get("pod", prev.get("pod")):
        raise HTTPException(status_code=400, detail="A book can be a pre-order or print on demand, not both.")

    # One stock number: in live mode a counted book's stock is set in the
    # warehouse only. The Books form sends stock only when it was actually
    # edited (an unchanged value is just dropped here); a real change is
    # refused with where to make it instead.
    if "stock" in updates and not updates.get("coming_soon") and await warehouse_owns_stock(prev.get("product_type")):
        if int(updates["stock"] or 0) == int(prev.get("stock") or 0):
            updates.pop("stock")
        else:
            raise HTTPException(status_code=409, detail=STOCK_LOCKED_MSG)
        if not updates:
            return await db.books.find_one({"id": book_id}, {"_id": 0})

    # A pre-order carries no stock: there are no printed copies, and any number
    # here showed "Only N left in stock" on the storefront. Locked server-side
    # too, because the Inventory screen edits stock directly and must not be a
    # way round the Books form. Untick Pre-order once copies arrive.
    is_preorder = updates.get("coming_soon", prev.get("coming_soon"))
    if is_preorder:
        if int(updates.get("stock") or 0) > 0 and "coming_soon" not in updates:
            raise HTTPException(
                status_code=400,
                detail="This book is a pre-order, so its stock is locked at 0. "
                       "Untick Pre-order in Books → Edit once copies arrive.",
            )
        updates["stock"] = 0

    # A PATCH carries only what changed, so the set has to be validated against
    # the MERGED state. Ticking the box without sending volumes, or editing the
    # volumes without resending the flag, are both ordinary edits from the form,
    # and validating either half alone would pass a set that is actually broken.
    if "is_volume_set" in updates or "volumes" in updates:
        merged = {
            "is_volume_set": updates.get("is_volume_set", prev.get("is_volume_set")),
            "volumes": updates["volumes"] if "volumes" in updates else prev.get("volumes"),
        }
        _finalise_volume_set(merged)
        updates["volumes"] = merged["volumes"]
        # Only when it IS a set. Unticking must not go on overwriting `pages`,
        # or an ex-set could never be given an ordinary page count again.
        if merged.get("is_volume_set") and merged["volumes"]:
            updates["pages"] = merged["pages"]

    # Correcting the year re-slots the book under "Newest" — but only if its
    # rank was one we derived. A whole-number rank came from the release master,
    # which is the authority on where a title sits; a fractional one is our
    # guess from the year, and a corrected year makes it a better guess.
    if "publication_year" in updates:
        rank = prev.get("release_rank")
        if rank is None or float(rank) != int(float(rank)):
            updates["release_rank"] = rank_for_year(updates["publication_year"])

    await db.books.update_one({"id": book_id}, {"$set": updates})
    book = await db.books.find_one({"id": book_id}, {"_id": 0})
    # Back-in-stock: if stock crossed from 0 -> positive, notify everyone waiting.
    if int(prev.get("stock", 0) or 0) <= 0 and int((book or {}).get("stock", 0) or 0) > 0:
        await _notify_back_in_stock(book)
    if "isbn" in updates and (book or {}).get("format_group"):
        # The listed format carries every format's ISBN for search; an ISBN
        # corrected here must reach it (book_formats._write_group).
        from book_formats import heal_quietly
        await heal_quietly()
    if "stock" in updates:
        # Live warehouse system: a typed stock number becomes a ledger
        # correction, so the warehouse count never silently disagrees.
        from warehouse import record_admin_stock_edit
        await record_admin_stock_edit(book_id, int(prev.get("stock", 0) or 0), int(updates["stock"] or 0))
    return book


@admin_router.delete("/books/{book_id}")
async def admin_delete_book(book_id: str):
    result = await db.books.delete_one({"id": book_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Book not found")
    # Deleting one format of a title (say the listed Paperback) must not take
    # the Hardback off the store with it — book_formats.heal re-lists it.
    from book_formats import heal_quietly
    await heal_quietly()
    return {"ok": True}


@admin_router.get("/orders")
async def admin_list_orders(archived: bool = False):
    """Orders newest-first, with each line item enriched for fulfilment.

    Order items only persist book_id/title/author/price/qty (a snapshot taken at
    checkout), so ISBN and edition — what a packer actually needs to pick the
    right stock — are joined from the catalogue here. Done server-side in one
    query so it also applies to orders placed before these fields existed.
    """
    # Archived orders (orders_cleanup.py) are hidden unless asked for; they
    # still count everywhere else (reports, revenue, the customer's account).
    flt = {"archived": True} if archived else {"archived": {"$ne": True}}
    orders = await db.orders.find(flt, {"_id": 0}).sort([("created_at", -1)]).to_list(500)

    ids = {
        it.get("book_id")
        for o in orders
        for it in (o.get("items") or [])
        if it.get("book_id")
    }
    if ids:
        books = await db.books.find(
            {"id": {"$in": list(ids)}},
            {"_id": 0, "id": 1, "isbn": 1, "edition": 1, "author": 1},
        ).to_list(None)
        by_id = {b["id"]: b for b in books}
        for o in orders:
            for it in o.get("items") or []:
                b = by_id.get(it.get("book_id"))
                if not b:
                    continue
                it.setdefault("isbn", b.get("isbn"))
                it.setdefault("edition", b.get("edition"))
                if not it.get("author"):
                    it["author"] = b.get("author")
    return orders


@admin_router.patch("/orders/{order_id}")
async def admin_update_order(order_id: str, payload: OrderStatusUpdate, actor: dict = Depends(require_admin)):
    # "bounced" is the checkout that was started and left at the payment page.
    # It is a fulfilment state like the rest — payment_status still says pending,
    # and only Razorpay can change that — but it lets the team mark the ones
    # they have chased apart from the ones they have not.
    allowed = {"confirmed", "processing", "shipped", "delivered", "cancelled", "bounced"}
    if payload.status not in allowed:
        raise HTTPException(status_code=400, detail=f"Invalid status. Use one of {sorted(allowed)}")
    note = (payload.note if payload.note is not None else payload.reason) or ""
    note = note.strip()

    # Read before writing, for the one status that depends on what is already
    # there: chasing payment for an order that is paid would be a mistake the
    # customer sees, and it is cheaper to refuse it than to apologise for it.
    if payload.status == "bounced":
        existing = await db.orders.find_one({"id": order_id}, {"_id": 0, "payment_status": 1, "email": 1})
        if not existing:
            raise HTTPException(status_code=404, detail="Order not found")
        if existing.get("payment_status") == "paid":
            raise HTTPException(
                status_code=400,
                detail="This order is already paid — it cannot be marked bounced.",
            )
        if payload.notify and not existing.get("email"):
            raise HTTPException(
                status_code=400,
                detail="This order has no email address, so no reminder can be sent. "
                "Untick 'Email the customer' to mark it bounced anyway.",
            )

    updates = {"status": payload.status}
    if payload.status == "cancelled" and note:
        updates["cancel_reason"] = note
    if payload.courier is not None:
        updates["courier"] = payload.courier.strip()
    if payload.tracking_id is not None:
        updates["tracking_id"] = payload.tracking_id.strip()
        # Same stamp the tracking button writes, so the admin list can say when
        # the AWB was added whichever way it was entered.
        if updates["tracking_id"]:
            updates["tracking_set_at"] = datetime.now(timezone.utc).isoformat()

    # The status before this change decides what happens to stock: an order
    # cancelled before it shipped puts its copies back; one cancelled after it
    # shipped waits for the parcel to return (order_stock.py).
    before = await db.orders.find_one({"id": order_id}, {"_id": 0, "status": 1})
    prev_status = (before or {}).get("status", "")

    result = await db.orders.update_one({"id": order_id}, {"$set": updates})
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Order not found")
    order = await db.orders.find_one({"id": order_id}, {"_id": 0})

    stock_result = {"action": "none", "copies": 0}
    who = actor.get("email", "")
    from order_stock import cancel_restock_decision, restore_order_stock, retake_order_stock
    if payload.status == "cancelled" and prev_status != "cancelled":
        decision = cancel_restock_decision(prev_status, order)
        if decision == "restore":
            r = await restore_order_stock(db, order_id, by=who, why="Cancelled before shipping")
            stock_result = {"action": "restored", "copies": r["copies"]}
        elif decision == "hold_warehouse":
            await db.orders.update_one({"id": order_id}, {"$set": {"wh_cancel_pending": True}})
            stock_result = {"action": "ask_warehouse", "copies": 0}
        elif decision == "hold_shipped":
            stock_result = {"action": "held_shipped", "copies": 0}
    elif prev_status == "cancelled" and payload.status != "cancelled":
        await db.orders.update_one({"id": order_id}, {"$set": {"wh_cancel_pending": False}})
        if order.get("stock_restored"):
            r = await retake_order_stock(db, order_id, by=who)
            stock_result = {"action": "retaken", "copies": r["copies"], "short": r["short"]}
    if stock_result["action"] != "none":
        await audit_log(db, "ORDER_STOCK_" + stock_result["action"].upper(), email=who,
                        role=actor.get("role", ""),
                        meta={"order": order.get("order_number"), "from": prev_status,
                              "to": payload.status, "copies": stock_result["copies"]})
        order = await db.orders.find_one({"id": order_id}, {"_id": 0})

    sent = False
    if payload.notify:
        try:
            if payload.status == "bounced":
                # Not a status announcement — a way back in.
                #
                # "Your order is now bounced" tells the customer nothing they can
                # act on. What they need is the order, the total and a link that
                # reopens it, which is exactly the email the Payment link button
                # already sends. Same mail, same 7-day token, so the two ways of
                # chasing an order cannot drift apart.
                from payments import make_payment_token
                from emailer import send_payment_link

                site_url = (os.environ.get("SITE_URL") or "https://www.oakbridge.in").rstrip("/")
                sent = await send_payment_link(
                    order, f"{site_url}/pay/{order_id}?t={make_payment_token(order_id)}"
                )
                if sent:
                    # Counted alongside the manual sends, so "how many times has
                    # this customer been chased?" has one answer rather than two.
                    await db.orders.update_one(
                        {"id": order_id},
                        {
                            "$set": {"payment_link_sent_at": datetime.now(timezone.utc).isoformat()},
                            "$inc": {"payment_link_count": 1},
                        },
                    )
            elif payload.status == "cancelled":
                from emailer import send_order_cancelled
                sent = await send_order_cancelled(order, note)
            elif payload.status == "shipped" and order.get("tracking_id"):
                # A dispatch with a consignment number gets the email built
                # around that number rather than the generic "on its way".
                from emailer import send_order_dispatched
                sent = await send_order_dispatched(order, note)
            else:
                from emailer import send_order_status_update
                sent = await send_order_status_update(order, note)
        except Exception:  # noqa: BLE001
            logging.getLogger(__name__).exception("order status email failed for %s", order_id)

    # WhatsApp shipped / cancelled (interakt.py) — same "notify" tick as the
    # email, so unticking it means the customer hears nothing on either.
    wa = None
    if payload.notify and payload.status in ("shipped", "cancelled"):
        from interakt import on_order_status
        wa = await on_order_status(await db.orders.find_one({"id": order_id}, {"_id": 0}) or order, payload.status, note)

        # Pushed AFTER the attempt, carrying its result.
    #
    # Recording notify as "notified" before sending would have logged intent and
    # called it fact: send_order_status_update returns False for an order with no
    # email address, and a Resend failure is swallowed on purpose so a mail
    # outage cannot block dispatch. The history exists to answer "did we tell the
    # customer it shipped?", which only the outcome can answer.
    await db.orders.update_one(
        {"id": order_id},
        {
            "$push": {
                "status_history": {
                    "status": payload.status,
                    "note": note,
                    "notify_requested": bool(payload.notify),
                    "notified": bool(sent),
                    "at": datetime.now(timezone.utc).isoformat(),
                }
            }
        },
    )

    order = await db.orders.find_one({"id": order_id}, {"_id": 0})
    # Not persisted — lets the admin toast say what actually happened.
    order["email_sent"] = bool(sent)
    order["stock_result"] = stock_result
    order["whatsapp"] = {"status": wa.get("status"), "error": wa.get("error", "")} if wa else None
    return order


@admin_router.post("/orders/{order_id}/restock")
async def admin_restock_order(order_id: str, actor: dict = Depends(require_admin)):
    """"Returned — put back in stock": a cancelled order whose parcel had
    already left (shipped, or gone with the courier) has come back."""
    from order_stock import restore_order_stock

    order = await db.orders.find_one({"id": order_id}, {"_id": 0, "status": 1, "payment_status": 1,
                                                         "stock_restored": 1, "order_number": 1})
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.get("status") != "cancelled":
        raise HTTPException(status_code=400, detail="Only a cancelled order can be put back in stock.")
    if order.get("payment_status") != "paid" or order.get("stock_restored"):
        raise HTTPException(status_code=409, detail="Nothing to put back — this order's stock is already back, or none was taken.")
    r = await restore_order_stock(db, order_id, by=actor.get("email", ""), why="Returned parcel")
    await audit_log(db, "ORDER_STOCK_RETURNED", email=actor.get("email", ""), role=actor.get("role", ""),
                    meta={"order": order.get("order_number"), "copies": r["copies"]})
    return {"ok": True, "copies": r["copies"]}


@admin_router.post("/orders/{order_id}/write-off")
async def admin_write_off_order(
    order_id: str,
    payload: WriteOffUpdate,
    actor: dict = Depends(require_superadmin),
):
    """Take a dead order's money out of Not collected, without deleting anything.

    WHY NOT A DELETE

    An order is a financial record. This codebase already reached that
    conclusion once, in the account-deletion path, which keeps a customer's
    orders after erasing the customer. There is a second, sharper reason here:
    `invoice_no` is a statutorily sequential GST series allocated per financial
    year, and it is allocated as a side effect of *viewing* an invoice or
    resending a receipt — with no paid check, so a pending order can already
    carry one. Deleting such an order would leave an unexplained gap in that
    series. So the row stays, in the list and in the CSV, and only the money
    moves.

    WHY SUPERADMIN, EXPLICITLY

    `require_admin` promotes to superadmin automatically for DELETE requests
    only. This is a POST, so without this dependency it would be reachable by
    the fulfilment role — who can already edit tracking numbers, and should not
    also be able to move money off the dashboard. `SUPERADMIN_ONLY_PATHS` cannot
    fence it either: that matches on the first path segment, which here is
    `orders`, and fencing that would take the whole Orders screen with it.

    WHY IT MUST ALREADY BE BOUNCED

    Two steps, two judgements. Somebody decides the order is dead and marks it
    bounced — which chases the customer with a payment link first. Only then can
    the amount be written off. One misclick cannot do both.
    """
    order = await db.orders.find_one(
        {"id": order_id},
        {"_id": 0, "id": 1, "order_number": 1, "status": 1, "payment_status": 1,
         "total": 1, "written_off": 1, "invoice_no": 1, "email": 1},
    )
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    note = (payload.note or "").strip()
    now = datetime.now(timezone.utc).isoformat()

    if payload.written_off:
        if order.get("payment_status") == "paid":
            raise HTTPException(
                status_code=400,
                detail="This order is paid — there is nothing uncollected to write off.",
            )
        if order.get("status") != "bounced":
            raise HTTPException(
                status_code=400,
                detail="Only a bounced order can be written off. Mark it bounced first — "
                "that also sends the customer one last payment link.",
            )
        if order.get("written_off"):
            # Idempotent on purpose: a double-click, or a retry after a timeout,
            # should not raise and must not write a second audit line claiming
            # the money was written off twice.
            return {"ok": True, "written_off": True, "already": True}
        updates = {
            "written_off": True,
            "written_off_at": now,
            "written_off_by": actor.get("email", ""),
            "written_off_note": note,
        }
    else:
        if not order.get("written_off"):
            return {"ok": True, "written_off": False, "already": True}
        updates = {
            "written_off": False,
            "written_off_at": None,
            "written_off_by": None,
            "written_off_note": note,
        }

    await db.orders.update_one({"id": order_id}, {"$set": updates})

    # Recorded on the order as well as in the audit log. The audit log answers
    # "who did this?" across the whole site; status_history answers "what
    # happened to THIS order?" and is the thing anyone opening the order will
    # actually read.
    await db.orders.update_one(
        {"id": order_id},
        {"$push": {"status_history": {
            "status": "written_off" if payload.written_off else "write_off_reversed",
            "note": note,
            "notify_requested": bool(payload.written_off and payload.notify),
            "notified": False,
            "at": now,
        }}},
    )

    await audit_log(
        db,
        "ORDER_WRITTEN_OFF" if payload.written_off else "ORDER_WRITE_OFF_REVERSED",
        email=actor.get("email", ""),
        role=actor.get("role", ""),
        meta={
            "order_number": order.get("order_number"),
            "amount": order.get("total"),
            "invoice_no": order.get("invoice_no"),
            "note": note,
        },
    )

    # Writing off is our bookkeeping, not the customer's goodbye: they get one
    # last, warm "don't miss out" email with a fresh 7-day link to the same
    # order (emailer.render_last_chance_html). If they pay, the order is paid
    # like any other and the dashboard stops counting it as written off
    # (state "paid" wins in the revenue split above).
    emailed = False
    if payload.written_off and payload.notify and order.get("email"):
        try:
            from payments import PAYMENT_LINK_TTL_DAYS, make_payment_token
            from emailer import send_last_chance
            full = await db.orders.find_one({"id": order_id}, {"_id": 0})
            site = (os.environ.get("SITE_URL") or "https://www.oakbridge.in").rstrip("/")
            emailed = bool(await send_last_chance(full, f"{site}/pay/{order_id}?t={make_payment_token(order_id)}",
                                                  PAYMENT_LINK_TTL_DAYS))
        except Exception:  # noqa: BLE001 — the write-off itself has already succeeded
            log.exception("write-off: last-chance email failed for %s", order.get("order_number"))
        if emailed:
            await db.orders.update_one({"id": order_id}, {
                "$set": {"payment_link_sent_at": now, "last_chance_sent_at": now},
                "$inc": {"payment_link_count": 1}})
            # The history entry above was written before sending; correct its
            # "notified" so the order's own history doesn't say we never told them.
            await db.orders.update_one(
                {"id": order_id},
                {"$set": {"status_history.$[h].notified": True}},
                array_filters=[{"h.status": "written_off", "h.at": now}],
            )

    fresh = await db.orders.find_one({"id": order_id}, {"_id": 0})
    return {"ok": True, "written_off": bool(payload.written_off), "order": fresh, "emailed": emailed}


@admin_router.post("/orders/{order_id}/tracking")
async def admin_set_tracking(order_id: str, payload: TrackingUpdate):
    """Add or correct a consignment number, and tell the customer.

    Separate from the status change because the two rarely happen together: a
    parcel is marked shipped when it leaves the desk, and the courier hands over
    the number later. Forcing the number into the status transition meant either
    holding the status back or never recording it at all.

    Re-sending is allowed on purpose — a corrected number that nobody is told
    about is worse than a second email.
    """
    order = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    tracking_id = payload.tracking_id.strip()
    courier = (payload.courier or "").strip()
    now = datetime.now(timezone.utc).isoformat()

    await db.orders.update_one(
        {"id": order_id},
        {
            "$set": {"tracking_id": tracking_id, "courier": courier, "tracking_set_at": now},
            "$push": {
                "status_history": {
                    "status": order.get("status") or "",
                    "note": f"Tracking {tracking_id}" + (f" ({courier})" if courier else ""),
                    "notify_requested": bool(payload.notify),
                    "at": now,
                }
            },
        },
    )
    fresh = await db.orders.find_one({"id": order_id}, {"_id": 0})

    sent = False
    if payload.notify:
        try:
            from emailer import send_order_dispatched
            sent = await send_order_dispatched(fresh, (payload.note or "").strip())
        except Exception:  # noqa: BLE001
            logging.getLogger(__name__).exception("dispatch email failed for %s", order_id)

    fresh["email_sent"] = bool(sent)
    return fresh


class SpamPurge(BaseModel):
    """Explicit ids only.

    Deliberately NOT a filter. "Delete everything matching this rule" is one
    off-by-one from deleting a real customer, and there is no undo on a Mongo
    delete. The admin sees the rows, ticks the ones to go, and those exact ids
    come back here.
    """
    collection: str  # users | newsletter | submissions | contact_messages
    ids: List[str] = Field(min_length=1, max_length=500)


_SPAM_COLLECTIONS = {
    "users": ("users", "email"),
    "newsletter": ("newsletter", "email"),
    "submissions": ("submissions", "email"),
    "contact_messages": ("contact_messages", "email"),
}


@admin_router.get("/spam")
async def admin_spam_review(days: int = 30, limit: int = 200):
    """Everything that looks automated, for a person to judge.

    Two different things, kept apart because they mean different things:

    * REFUSED — screening already stopped these, nothing was stored in the real
      collections. Shown so a false positive is recoverable: if a genuine
      enquiry is sitting here, the thresholds are wrong and I want to know.
    * SUSPECTS — these got through, before the screening existed or around it.
      Flagged on two signals: a name no human would type, and several accounts
      resolving to one mailbox once Gmail dots and +tags are stripped.

    Nothing is deleted here. This endpoint only reads.
    """
    from antispam import SPAM_LOG, looks_machine_generated, normalise_email

    since = (datetime.now(timezone.utc) - timedelta(days=max(1, days))).isoformat()

    refused = await db[SPAM_LOG].find(
        {"at": {"$gte": since}}, {"_id": 0}
    ).sort([("at", -1)]).to_list(limit)
    by_reason: dict = {}
    for r in refused:
        by_reason[r.get("reason", "?")] = by_reason.get(r.get("reason", "?"), 0) + 1

    suspects: dict = {}
    for key, (coll, _) in _SPAM_COLLECTIONS.items():
        rows = await db[coll].find(
            {}, {"_id": 0, "id": 1, "email": 1, "name": 1, "full_name": 1,
                 "created_at": 1, "working_title": 1, "subject": 1, "role": 1}
        ).sort([("created_at", -1)]).to_list(2000)

        # One mailbox holding several rows is the dot trick, and it is the
        # signal that does not depend on guessing at somebody's name.
        seen: dict = {}
        for r in rows:
            n = normalise_email(r.get("email") or "")
            if n:
                seen.setdefault(n, []).append(r.get("id"))
        duplicated = {n for n, ids in seen.items() if len(ids) > 1}

        flagged = []
        for r in rows:
            # Never flag staff, whatever their name looks like.
            if r.get("role") and r["role"] != "customer":
                continue
            name = r.get("name") or r.get("full_name") or ""
            norm = normalise_email(r.get("email") or "")
            reasons = []
            if looks_machine_generated(name):
                reasons.append("machine_name")
            if norm and norm in duplicated:
                reasons.append("shared_mailbox")
            if reasons:
                flagged.append(
                    {
                        "id": r.get("id"),
                        "email": r.get("email"),
                        "name": name,
                        "normalised": norm,
                        "created_at": r.get("created_at"),
                        "detail": r.get("working_title") or r.get("subject") or "",
                        "reasons": reasons,
                    }
                )
        suspects[key] = flagged

    return {
        "days": days,
        "refused": refused,
        "refused_by_reason": by_reason,
        "suspects": suspects,
        "suspect_counts": {k: len(v) for k, v in suspects.items()},
    }


@admin_router.post("/spam/purge")
async def admin_spam_purge(payload: SpamPurge, actor: dict = Depends(get_current_user)):
    """Delete the rows an admin explicitly selected. Nothing else.

    Takes ids, never a query. Every deletion is recorded first, so there is at
    least an account of what went even though the rows themselves cannot come
    back.
    """
    entry = _SPAM_COLLECTIONS.get(payload.collection)
    if not entry:
        raise HTTPException(status_code=400, detail="Unknown collection")
    coll, _ = entry

    doomed = await db[coll].find({"id": {"$in": payload.ids}}, {"_id": 0}).to_list(len(payload.ids))
    # Staff accounts are never removable through this route, whatever is sent.
    if coll == "users":
        keep = {d["id"] for d in doomed if (d.get("role") or "customer") != "customer"}
        if keep:
            doomed = [d for d in doomed if d["id"] not in keep]
    ids = [d["id"] for d in doomed]
    if not ids:
        return {"deleted": 0, "skipped": len(payload.ids)}

    await db.spam_purges.insert_one(
        {
            "at": datetime.now(timezone.utc).isoformat(),
            "collection": coll,
            "count": len(ids),
            "rows": doomed,
        }
    )
    res = await db[coll].delete_many({"id": {"$in": ids}})
    await audit_log(
        db, SPAM_PURGED,
        email=actor.get("email", ""), role=actor.get("role", ""),
        meta={"collection": coll, "deleted": res.deleted_count},
    )
    return {"deleted": res.deleted_count, "skipped": len(payload.ids) - res.deleted_count}


@admin_router.get("/users")
async def admin_list_users():
    users = await db.users.find({}, {"_id": 0, "password_hash": 0}).sort([("created_at", -1)]).to_list(500)
    return users


@admin_router.get("/roles")
async def admin_list_roles(user: dict = Depends(get_current_user)):
    """Role vocabulary + the caller's own permissions, so the UI can hide what it
    cannot use instead of showing sections that 403 on click."""
    return {
        "sections": list(rbac.SECTIONS),
        "section_labels": rbac.SECTION_LABELS,
        "shared_content_sections": sorted(rbac.SHARED_CONTENT_SECTIONS),
        "assignable": list(rbac.ASSIGNABLE_ROLES),
        "role_presets": {r: list(s) for r, s in rbac.ROLE_PRESETS.items()},
        "me": {
            "role": user.get("role"),
            "sections": sorted(rbac.effective_sections(user)),
            "is_superadmin": rbac.is_superadmin(user.get("role")),
        },
    }


class AdminUserCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    phone: str = Field(default="", max_length=20)
    role: str = "fulfilment"
    # Optional explicit section list. Omit to inherit the role's preset.
    sections: Optional[List[str]] = None


class AdminUserRole(BaseModel):
    role: str


class AdminUserSections(BaseModel):
    sections: List[str]


@admin_router.post("/users")
async def admin_create_user(
    payload: AdminUserCreate, actor: dict = Depends(require_superadmin)
):
    """Create a staff account with a restricted role. Superadmin only."""
    if payload.role not in rbac.ASSIGNABLE_ROLES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid role. Use one of {list(rbac.ASSIGNABLE_ROLES)}",
        )
    email = payload.email.lower().strip()
    if await db.users.find_one({"email": email}, {"_id": 1}):
        raise HTTPException(status_code=409, detail="A user with that email already exists")

    now = datetime.now(timezone.utc).isoformat()
    doc = {
        "id": str(uuid.uuid4()),
        "email": email,
        "name": payload.name.strip(),
        "phone": (payload.phone or "").strip(),
        "password_hash": bcrypt.hashpw(payload.password.encode(), bcrypt.gensalt()).decode(),
        "role": payload.role,
        "created_at": now,
        "email_verified": True,  # created by a superadmin, no self-verification needed
        "created_by": actor.get("email"),
    }
    if payload.sections is not None and payload.role != "customer":
        doc["sections"] = [s for s in payload.sections if s in rbac.SECTIONS]
    await db.users.insert_one(doc)
    log.info("Staff account created: %s (%s) by %s", email, payload.role, actor.get("email"))
    return {"ok": True, "id": doc["id"], "email": email, "role": payload.role}


@admin_router.delete("/users/{user_id}")
async def admin_delete_user(user_id: str, actor: dict = Depends(require_superadmin)):
    """Remove an account — customer OR staff (Nov 2026: so a mistakenly
    created staff ID can be removed). Superadmin only.

    ORDERS ARE NOT TOUCHED. An order carries its own snapshot of name, email,
    phone and address taken at checkout, so the record of what was bought and
    where it went survives the account being removed. That matters: order
    history is a financial record, and deleting an account is not a reason to
    lose one.

    Guards (the mistakes that can't be undone from the admin):
      * not yourself;
      * not the LAST superadmin — someone must keep the keys;
      * a staff account linked to an HRM employee is UNLINKED first: the
        employee record (leave, goals, exit history) stays, and HR can send
        them a fresh login from the HRM. The staff role goes with the account,
        so admin access ends at once (every request re-reads the user).

    The row is copied into deleted_users first. It does not bring the account
    back, but it answers "what was that address" afterwards.
    """
    doc = await db.users.find_one({"id": user_id}, {"_id": 0, "password_hash": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="User not found")
    if user_id == actor.get("id"):
        raise HTTPException(status_code=400, detail="You cannot delete your own account.")
    role = doc.get("role") or "customer"
    if rbac.is_superadmin(role):
        others = await db.users.count_documents({"role": {"$in": list(rbac.SUPERADMIN_ROLES)}, "id": {"$ne": user_id}})
        if not others:
            raise HTTPException(status_code=409, detail="This is the last super admin — make someone else super admin first.")
    hrm_unlinked = 0
    if role != "customer":
        res = await db.hr_employees.update_many({"user_id": user_id}, {"$set": {"user_id": None, "invited_at": None}})
        hrm_unlinked = getattr(res, "modified_count", 0) or 0

    orders = await db.orders.count_documents({"user_id": user_id})
    await db.deleted_users.insert_one(
        {
            "at": datetime.now(timezone.utc).isoformat(),
            "by": actor.get("email"),
            "orders_left_intact": orders,
            "hrm_unlinked": hrm_unlinked,
            "row": doc,
        }
    )
    await db.users.delete_one({"id": user_id})
    await audit_log(
        db, USER_DELETED,
        email=actor.get("email", ""), role=actor.get("role", ""),
        # The deleted account's address is the point of the record; the row
        # itself is already preserved in deleted_users.
        meta={"deleted_email": doc.get("email"), "role": role, "orders_kept": orders, "hrm_unlinked": hrm_unlinked},
    )
    return {"deleted": True, "email": doc.get("email"), "role": role, "orders_kept": orders, "hrm_unlinked": hrm_unlinked}


@admin_router.patch("/users/{user_id}/role")
async def admin_set_user_role(
    user_id: str, payload: AdminUserRole, actor: dict = Depends(require_superadmin)
):
    """Change a user's role. Superadmin only.

    Refuses to remove the last superadmin — including yourself — so the admin can
    never end up with nobody able to manage users.
    """
    if payload.role not in rbac.ASSIGNABLE_ROLES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid role. Use one of {list(rbac.ASSIGNABLE_ROLES)}",
        )
    target = await db.users.find_one({"id": user_id}, {"_id": 0, "role": 1, "email": 1})
    if not target:
        raise HTTPException(status_code=404, detail="User not found")

    if rbac.is_superadmin(target.get("role")) and not rbac.is_superadmin(payload.role):
        remaining = await db.users.count_documents(
            {"role": {"$in": list(rbac.SUPERADMIN_ROLES)}, "id": {"$ne": user_id}}
        )
        if remaining == 0:
            raise HTTPException(
                status_code=400,
                detail="This is the only superadmin — promote someone else first.",
            )

    # Changing role resets any bespoke section list back to that role's preset,
    # so a demoted account cannot keep permissions from its old tier.
    await db.users.update_one(
        {"id": user_id}, {"$set": {"role": payload.role}, "$unset": {"sections": ""}}
    )
    log.info(
        "Role changed: %s -> %s by %s", target.get("email"), payload.role, actor.get("email")
    )
    return {
        "ok": True,
        "id": user_id,
        "role": payload.role,
        "sections": list(rbac.ROLE_PRESETS.get(payload.role, ())),
    }


@admin_router.patch("/users/{user_id}/sections")
async def admin_set_user_sections(
    user_id: str, payload: AdminUserSections, actor: dict = Depends(require_superadmin)
):
    """Set exactly which admin sections a user can open. Superadmin only.

    Superadmins always hold every section, so their list is not editable — that
    keeps at least one account able to restore everyone else's access.
    """
    target = await db.users.find_one({"id": user_id}, {"_id": 0, "role": 1, "email": 1})
    if not target:
        raise HTTPException(status_code=404, detail="User not found")
    if rbac.is_superadmin(target.get("role")):
        raise HTTPException(
            status_code=400,
            detail="Superadmins always have every section. Change the role first to restrict them.",
        )

    clean = [s for s in payload.sections if s in rbac.SECTIONS]
    # Dashboard is a choice now (sales and revenue aren't for every staff
    # member). Someone without it lands on their first ticked section
    # (AdminLayout) — but they need at least ONE, or they'd have no page at all.
    if not clean:
        raise HTTPException(status_code=400, detail="Tick at least one section — or change their role to customer to remove admin access.")
    await db.users.update_one({"id": user_id}, {"$set": {"sections": clean}})
    log.info("Sections set for %s by %s: %s", target.get("email"), actor.get("email"), clean)
    return {"ok": True, "id": user_id, "sections": clean}


# ============== Contact / enquiry messages ==============

@admin_router.get("/messages")
async def admin_list_messages():
    return await db.contact_messages.find({}, {"_id": 0}).sort([("created_at", -1)]).to_list(1000)


@admin_router.delete("/messages/{msg_id}")
async def admin_delete_message(msg_id: str):
    r = await db.contact_messages.delete_one({"id": msg_id})
    if not r.deleted_count:
        raise HTTPException(status_code=404, detail="Message not found")
    return {"ok": True}


# ============== Waitlists ==============

@admin_router.get("/waitlists")
async def admin_list_waitlists(source: Optional[str] = None):
    query = {"source": source} if source else {}
    entries = (
        await db.newsletter.find(query, {"_id": 0})
        .sort([("created_at", -1)])
        .to_list(2000)
    )
    counts = await db.newsletter.aggregate(
        [
            {"$group": {"_id": "$source", "count": {"$sum": 1}}},
            {"$sort": {"count": -1}},
        ]
    ).to_list(50)
    summary = [{"source": (c["_id"] or "newsletter"), "count": c["count"]} for c in counts]
    return {"summary": summary, "entries": entries}


# ============== CSV exports ==============
#
# Server-side rather than built in the browser, so an export is the whole
# collection rather than whatever the current page happened to have loaded, and
# so the escaping rules live in one place. See csv_export.py for why cells are
# guarded against formula injection and why the files carry a BOM.

@admin_router.get("/users/export.csv")
async def admin_export_users():
    rows = await db.users.find({}, {"_id": 0, "password_hash": 0, "otp_hash": 0}).sort(
        [("created_at", -1)]
    ).to_list(20000)
    return csv_response(
        "oakbridge-users",
        ["name", "email", "phone", "role", "email_verified", "created_at"],
        [
            [u.get("name"), u.get("email"), u.get("phone"), u.get("role"),
             u.get("email_verified"), u.get("created_at")]
            for u in rows
        ],
    )


@admin_router.get("/orders/export.csv")
async def admin_export_orders():
    rows = await db.orders.find({}, {"_id": 0}).sort([("created_at", -1)]).to_list(20000)
    return csv_response(
        "oakbridge-orders",
        [
            "order_number", "placed", "status", "payment_status", "total",
            "captured", "customer", "email", "phone",
            "address_1", "address_2", "city", "state", "pincode",
            # These must stay in step with the row below. A header shorter than
            # its row does not error — it silently slides every later column one
            # place left, and the first person to notice is the courier.
            "is_gift", "deliver_name", "deliver_phone",
            "deliver_address_1", "deliver_address_2", "deliver_city",
            "deliver_state", "deliver_pincode", "gift_message",
            "utm_source", "utm_medium", "utm_campaign", "referrer",
            "courier", "tracking_id", "items",
        ],
        [
            [
                o.get("order_number"), o.get("created_at"), o.get("status"),
                o.get("payment_status"), o.get("total"),
                # What Razorpay actually took, where we recorded it. Blank on the
                # older orders, and blank is the honest answer for those.
                (o.get("amount_captured_paise") / 100) if o.get("amount_captured_paise") is not None else "",
                o.get("full_name"), o.get("email"), o.get("phone"),
                o.get("address_line1"), o.get("address_line2"), o.get("city"),
                o.get("state"), o.get("pincode"),
                # Where it actually ships, kept as its own columns so a courier
                # upload can use them without anyone re-deriving the fallback.
                "yes" if o.get("deliver_elsewhere") else "",
                o.get("delivery_name", ""), o.get("delivery_phone", ""),
                o.get("delivery_address_line1", ""), o.get("delivery_address_line2", ""),
                o.get("delivery_city", ""), o.get("delivery_state", ""),
                o.get("delivery_pincode", ""), o.get("gift_message", ""),
                (o.get("attribution") or {}).get("utm_source", ""),
                (o.get("attribution") or {}).get("utm_medium", ""),
                (o.get("attribution") or {}).get("utm_campaign", ""),
                (o.get("attribution") or {}).get("referrer", ""),
                o.get("courier"), o.get("tracking_id"),
                flatten_items(o.get("items")),
            ]
            for o in rows
        ],
    )


# The bulk-import template's columns, in its order. Exporting in exactly this
# shape means a row can be copied out, edited in Excel and pasted back into an
# import file without renaming anything -- which is the only reason to prefer a
# CSV over a database dump.
_BOOK_EXPORT_IMPORTABLE = [
    "title", "subtitle", "author", "author_bio", "author_photo", "isbn",
    "category", "subject", "description", "price", "original_price",
    "cover_image", "pages", "stock", "bestseller", "new_release", "star_title",
    "ebook_url", "ebook_price", "coming_soon", "launch_at", "grade", "language",
    "publisher", "publication_year", "rating",
]

# Everything else worth having in a backup. The importer builds its document
# from an explicit list of keys, so these extra columns are ignored on the way
# back in rather than causing an error.
_BOOK_EXPORT_REFERENCE = [
    "id", "edition", "binding", "size", "sku", "enabled", "has_ebook", "order",
    # A set's volumes are the only thing in a book document that a CSV cannot
    # round-trip, so they are exported flattened and read-only. Without this a
    # backup silently loses the difference between a 1440-page single book and
    # a three-volume set, which is the one thing you would be comparing for.
    "is_volume_set", "volumes",
]

# CSV has no null. A blank cell and the string "None" are worlds apart when the
# file goes back through the importer, and `str(None)` is how a backup quietly
# becomes 194 books whose subtitle is the word None.
def _book_cell(b: dict, key: str):
    v = b.get(key)
    if v is None:
        return ""
    if key == "volumes":
        # "1: Bala Kanda (480) | 2: Ayodhya Kanda (512)". Flattened rather than
        # JSON because this column is read by a person comparing two exports,
        # and the importer ignores it either way.
        if not isinstance(v, list) or not v:
            return ""
        return " | ".join(
            f"{i.get('no')}: {i.get('title') or '—'} ({i.get('pages') or 0})"
            for i in v
            if isinstance(i, dict)
        )
    if isinstance(v, bool):
        # _csv_bool() accepts true/yes/1; TRUE is what the template documents.
        return "TRUE" if v else "FALSE"
    return v


@admin_router.get("/books/export.csv")
async def admin_export_books():
    """Every book with its data, in the bulk-import column order.

    HAMPERS ARE EXCLUDED, matching what the Books tab actually lists. They live
    in db.books so they can be sold through the same cart, but they are managed
    on their own screen and a hamper row in a book export is a row somebody has
    to notice and delete.

    Sorted by title rather than by insertion order, because the useful thing to
    do with this file is compare it against last month's.
    """
    rows = await db.books.find(
        {"product_type": {"$nin": ["hamper", "pack"]}}, {"_id": 0}
    ).sort([("title", 1)]).to_list(20000)
    cols = _BOOK_EXPORT_IMPORTABLE + _BOOK_EXPORT_REFERENCE
    return csv_response(
        "oakbridge-books",
        cols,
        [[_book_cell(b, c) for c in cols] for b in rows],
    )


@admin_router.get("/inventory/export.csv")
async def admin_export_inventory():
    rows = await db.books.find({}, {"_id": 0}).sort([("title", 1)]).to_list(20000)
    return csv_response(
        "oakbridge-inventory",
        ["isbn", "title", "author", "category", "subject", "edition",
         "binding", "price", "original_price", "stock", "pages", "publication_year"],
        [
            [b.get("isbn"), b.get("title"), b.get("author"), b.get("category"),
             b.get("subject"), b.get("edition"), b.get("binding"), b.get("price"),
             b.get("original_price"), b.get("stock"), b.get("pages"),
             b.get("publication_year")]
            for b in rows
        ],
    )


@admin_router.get("/messages/export.csv")
async def admin_export_messages():
    rows = await db.contact_messages.find({}, {"_id": 0}).sort(
        [("created_at", -1)]
    ).to_list(20000)
    return csv_response(
        "oakbridge-messages",
        ["received", "name", "email", "subject", "message"],
        [
            [m.get("created_at"), m.get("name"), m.get("email"),
             m.get("subject"), m.get("message")]
            for m in rows
        ],
    )


@admin_router.get("/waitlists/export.csv")
async def admin_export_waitlists(source: Optional[str] = None):
    query = {"source": source} if source else {}
    entries = (
        await db.newsletter.find(query, {"_id": 0})
        .sort([("created_at", -1)])
        .to_list(20000)
    )
    return csv_response(
        f"oakbridge-waitlist-{source or 'all'}",
        ["email", "source", "created_at"],
        [[e.get("email"), e.get("source"), e.get("created_at")] for e in entries],
    )


# ============== Resend receipt ==============

@admin_router.post("/orders/{order_id}/resend-receipt")
async def admin_resend_receipt(order_id: str):
    """Re-send the order receipt email to the customer on the order."""
    from emailer import send_order_receipt
    order = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        order = await db.orders.find_one({"order_number": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if not order.get("email"):
        raise HTTPException(status_code=400, detail="Order has no email on file")
    pdf = None
    try:  # invoice is best-effort — never let it block the receipt email
        from invoice import build_order_invoice

        pdf = await build_order_invoice(db, order)
    except Exception:  # noqa: BLE001
        logging.getLogger(__name__).exception("Invoice build failed for %s", order_id)
    ok = await send_order_receipt(order, invoice_pdf=pdf or None)
    return {"ok": ok, "to": order["email"]}


@admin_router.get("/orders/{order_id}/invoice.pdf")
async def admin_download_invoice(order_id: str):
    """Generate (or regenerate) the tax invoice PDF for an order and return it."""
    from fastapi.responses import Response

    order = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        order = await db.orders.find_one({"order_number": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    pdf = b""
    try:
        from invoice import build_order_invoice

        pdf = await build_order_invoice(db, order)
    except Exception:  # noqa: BLE001
        logging.getLogger(__name__).exception("Invoice generation failed for %s", order_id)
    if not pdf:
        raise HTTPException(
            status_code=503,
            detail="Invoice generator unavailable — is 'reportlab' installed on the server?",
        )
    inv = order.get("invoice_no") or order.get("order_number", "invoice")
    filename = f"Invoice-{str(inv).replace('/', '-')}.pdf"
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ============== AI-drafted author bios ==============

@admin_router.post("/books/{book_id}/draft-author-bio")
async def admin_draft_author_bio(book_id: str):
    """Generate a polished 3-4 sentence author bio using the configured LLM (Ollama by default)."""
    bio = await _draft_bio_for_book_id(book_id)
    return {"author_bio": bio}


async def _draft_bio_for_book_id(book_id: str) -> str:
    book = await db.books.find_one({"id": book_id}, {"_id": 0})
    if not book:
        raise HTTPException(status_code=404, detail="Book not found")

    from llm import generate as llm_generate, LLMError  # provider-agnostic (Ollama/Groq/OpenAI)

    system = (
        "You are a senior editorial copywriter for Oakbridge Publishing, a scholarly "
        "press in Gurugram, India. Draft polished, factual-sounding author bios of about "
        "60-90 words (3-4 sentences) for the back-flap of a serious reference title. "
        "Use formal but readable Indian English. Mention plausible academic or "
        "professional affiliations consistent with the subject. NEVER fabricate "
        "specific awards, university appointments or institutional affiliations that "
        "cannot be verified — keep claims general and plausible. End with a one-line "
        "statement of editorial focus. Return ONLY the bio paragraph as plain text — "
        "no quotation marks, no headings, no notes."
    )
    prompt = (
        f"Draft an author bio for the following book.\n\n"
        f"Title: {book.get('title', '')}\n"
        f"Subtitle: {book.get('subtitle') or '—'}\n"
        f"Author: {book.get('author', '')}\n"
        f"Subject area: {book.get('subject', '')} ({book.get('category', '')})\n"
        f"Description: {book.get('description', '')}\n"
    )
    try:
        bio = await llm_generate(system, prompt)
    except LLMError as e:
        log.exception("LLM bio drafting failed")
        raise HTTPException(status_code=502, detail=f"AI service error: {e}")

    return (bio or "").strip().strip('"').strip("'")


@admin_router.post("/books/bulk-draft-author-bios")
async def admin_bulk_draft_author_bios(limit: int = 999, overwrite: bool = False):
    """
    Draft author bios for every book missing one (or all books if overwrite=true).
    Sequential to avoid overwhelming the LLM provider. Returns per-book results.
    """
    query = {} if overwrite else {
        "$or": [{"author_bio": None}, {"author_bio": ""}, {"author_bio": {"$exists": False}}],
    }
    books = await db.books.find(query, {"_id": 0, "id": 1, "title": 1}).limit(limit).to_list(limit)

    drafted, failed = 0, 0
    sample: list = []
    for b in books:
        try:
            bio = await _draft_bio_for_book_id(b["id"])
            if bio:
                await db.books.update_one({"id": b["id"]}, {"$set": {"author_bio": bio}})
                drafted += 1
                if len(sample) < 3:
                    sample.append({"title": b["title"], "bio": bio[:140] + "…"})
            else:
                failed += 1
        except Exception:  # noqa: BLE001
            log.exception("Bulk-bio failed for %s", b["id"])
            failed += 1

    return {
        "drafted": drafted,
        "failed": failed,
        "total_processed": len(books),
        "sample": sample,
    }
