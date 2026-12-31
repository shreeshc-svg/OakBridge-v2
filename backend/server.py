from fastapi import FastAPI, APIRouter, HTTPException, Query, Depends, Request, Response
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import os
import re
import logging
from pathlib import Path
from pydantic import BaseModel, Field, ConfigDict, EmailStr
from typing import List, Optional
import uuid
from datetime import datetime, timezone, timedelta
from hot_press import hot_order
from launch_time import parse_launch_at


ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# MongoDB connection
mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]

# The interactive API docs list every endpoint, admin ones included, with
# their parameters — a map for anyone probing the site. Off unless API_DOCS=on
# (set it locally, never on Render).
_API_DOCS = os.environ.get("API_DOCS", "off").strip().lower() == "on"
app = FastAPI(title="Oakbridge Publishing API",
              docs_url="/docs" if _API_DOCS else None,
              redoc_url="/redoc" if _API_DOCS else None,
              openapi_url="/openapi.json" if _API_DOCS else None)
api_router = APIRouter(prefix="/api")

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Extensions (auth, admin, authors, reviews)
from extensions import (
    AUTHOR_ALIASES,
    auth_router,
    admin_router,
    books_for_authors,
    extras_router,
    get_current_user_optional,
    seed_admin,
    seed_authors,
    ensure_indexes,
)

# Features (coupons, ebooks, inventory, submissions)
from hampers import (
    public_router as hampers_public_router,
    admin_router as hampers_admin_router,
)

import volume_sets
from book_formats import LISTED, attach as attach_formats, to_primaries as to_primary_formats  # one card per title; see book_formats.py
from packs import (
    public_router as packs_public_router,
    admin_router as packs_admin_router,
)
from features import (
    public_router as features_public_router,
    customer_router as features_customer_router,
    admin_router as features_admin_router,
    init_storage,
    seed_coupons,
    ensure_feature_indexes,
    tasks_router as features_tasks_router,
)


def _decorate_book(doc: dict) -> dict:
    """Annotate raw book doc with has_ebook based on presence of ebook_path.

    Also fills a hamper's editable copy from the defaults. Done here because
    this is the one function every book response already passes through --
    /books, /books/{id} and all three carousels -- so the product page cannot
    receive a hamper with half its labels missing.
    """
    if doc is not None:
        doc["has_ebook"] = bool(doc.get("ebook_path"))
        if doc.get("product_type") == "hamper":
            from hampers import merge_copy

            doc["hamper_copy"] = merge_copy(doc.get("hamper_copy"))
        # A volume set's page count is the sum of its volumes, recomputed here
        # rather than trusted from the document. The bulk CSV importer writes
        # `pages` from a column, so a hand-edited backup can leave a stored
        # total that disagrees with the volumes stored beside it. Deriving on
        # the way out means the specs tab cannot print a total that contradicts
        # the per-volume rows printed underneath it. See volume_sets.py.
        volume_sets.apply(doc)
    return doc


# ============== MODELS ==============

class Book(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    title: str
    subtitle: Optional[str] = None
    author: str = ""
    author_bio: Optional[str] = None
    author_photo: Optional[str] = None
    # Defaulted, not Optional: a hamper has no ISBN, and every consumer of
    # this field (packing email, order-line join, admin table) prints it raw.
    # "" formats; None would make each of them learn a new case.
    isbn: str = ""
    category: str  # school | higher-ed | professional | test-prep | children
    subject: str
    grade: Optional[str] = None
    edition: Optional[str] = None  # e.g. "3" — from the Title Master's Edition column
    binding: Optional[str] = None  # read-only spec (e.g. "Hardcover"), shown in Specs tab
    size: Optional[str] = None     # read-only spec (e.g. "6.5 x 9.5 in"), shown in Specs tab
    description: str
    price: float
    original_price: Optional[float] = None
    cover_image: str
    pages: int = 0
    language: str = "English"
    publisher: str = "Oakbridge Publishing"
    # Tolerate a missing/null year in the DB rather than 500-ing the whole
    # catalogue response: a single bad document used to break /api/books entirely.
    publication_year: Optional[int] = 2024
    bestseller: bool = False
    new_release: bool = False
    # Editor's pick. Unlike bestseller/new_release this drives no carousel and
    # no filter — it only changes how the card is drawn, wherever it appears.
    #
    # It has to be declared HERE or it does not exist as far as the site is
    # concerned: /books, /books/featured, /books/new-releases, /books/bestsellers
    # and /books/{id} all carry response_model=Book, and Pydantic drops any key
    # the model does not name. The admin could tick the box, Mongo would store
    # it, and every page would still receive a book without it.
    star_title: bool = False
    rating: float = 4.5
    # Real review figures (extensions.refresh_review_stats). `rating` above is
    # the creation default and is no longer shown or marked up anywhere.
    review_count: int = 0
    rating_avg: Optional[float] = None
    # Quotes from named people (Admin → Catalogue → Reviews → Endorsements,
    # reviews_admin.py). Declared, or response_model would drop them.
    endorsements: Optional[list] = None
    # Where else the book is sold ({store_id: https url}); see the "Also
    # available on" buttons on the book page. Declared or response_model drops it.
    store_links: dict = Field(default_factory=dict)
    stock: int = 100
    has_ebook: bool = False
    # Link to this title on the Oakbridge eReader (ebooks.oakbridge.in), which
    # is a separate application with its own catalogue. A non-empty value is
    # what makes the eBook label and CTA appear on the listing and product page
    # — there is no second flag to keep in step with it.
    #
    # NOT the same thing as has_ebook above, which means "a PDF is attached to
    # this record here" and drives the gated download. One is a link out, the
    # other is a file we hold.
    #
    # Declared HERE or it does not exist: every books endpoint carries
    # response_model=Book and Pydantic drops what the model does not name.
    ebook_url: Optional[str] = None
    # What the eReader charges for this title, BEFORE GST.
    #
    # Stored ex-GST and grossed up at display time from a single admin-set rate,
    # because the rate is a law that changes for every title at once while these
    # prices change one at a time. Storing the gross figure would mean re-uploading
    # 110 rows the day the rate moves — and, worse, leaving the ones nobody
    # remembered to re-upload quietly wrong.
    #
    # Same rule as ebook_url: declared here or response_model=Book drops it.
    ebook_price: Optional[float] = None
    # Pre-order. `coming_soon` is the switch, `launch_at` is when it stops
    # being one — an ISO datetime, so the countdown can be exact rather than
    # rounding to a day.
    #
    # Deliberately NOT publication_date: that is the historical date the
    # release master owns and overwrites on every apply, which would wipe a
    # launch date the moment somebody ranked the catalogue.
    #
    # Same rule as every other field here — declared or response_model=Book
    # drops it.
    coming_soon: bool = False
    launch_at: Optional[str] = None
    coming_soon_label: Optional[str] = None
    # Print on demand (pod_core.py): sold at the listed price while stock is
    # 0, printed per order, dispatched in 5–7 working days. Declared, or
    # response_model=Book drops it and the storefront never sees the offer.
    pod: bool = False
    variants: list = Field(default_factory=list)  # [{binding,size,price,mrp?,stock?}]
    # Formats (book_formats.py): this title is also sold as another book —
    # "Paperback" here, "Hardback" under its own id, ISBN, price and stock.
    # `formats` is filled per response by book_formats.attach (the siblings
    # with label / price / stock), [] for an ordinary book. Declared, or
    # response_model=Book drops them and the switcher never appears.
    format_group: Optional[str] = None
    format_label: Optional[str] = None
    format_primary: Optional[bool] = None
    formats: list = Field(default_factory=list)

    # ---- Gift hampers -------------------------------------------------------
    #
    # A hamper is a book document with product_type="hamper", not a collection of
    # its own. Everything that makes a sale work -- cart, Razorpay, orders, stock,
    # invoices, coupons, packing emails, Admin -> Orders -- is keyed off
    # db.books. A second collection would mean reimplementing every one of those
    # on a live store, and every feature written afterwards would have to
    # remember both. The cost of this flag is a few branches in display code.
    #
    # Same rule as every field above: declared here or response_model=Book drops
    # it, the admin ticks a box, Mongo stores it, and the site never sees it.
    product_type: str = "book"  # book | hamper

    # ---- Multi-volume sets --------------------------------------------------
    #
    # A set is ONE book: one ISBN (the publisher prints the same one on every
    # volume), one price, one stock count. The volumes below are descriptive —
    # they exist to be printed in the specs tab, not to be bought. Nothing in
    # cart, orders, stock or invoicing knows they exist, which is the point.
    #
    # `pages` above is the SUM of volumes[].pages, derived in _decorate_book
    # rather than typed. Full reasoning in volume_sets.py.
    #
    # Same rule as every field here: declared or response_model=Book drops it,
    # the admin ticks the box, Mongo stores it, and the site never sees it.
    is_volume_set: bool = False
    # ---- Packs (product_type="pack") — see packs.py. Declared, or
    # response_model=Book drops them and the PDP cannot list the books inside.
    pack_items: list = Field(default_factory=list)   # [{book_id}]
    pack_pricing: dict = Field(default_factory=dict)  # {mode, value}
    # [{no, title, pages, blurb}] — renumbered 1..n on save.
    volumes: list = Field(default_factory=list)
    # Hampers have no ISBN. `isbn` stays a str rather than becoming Optional so
    # nothing downstream has to learn to format None -- the packing email and
    # the order line join both print it raw.
    sku: Optional[str] = None
    # [{book_id?, label, note, image, value, qty}] -- an entry either points at a
    # catalogue title, in which case cover/author/price are read live so they
    # cannot drift, or it is a free-text good (bookmarks, carry bag, the card).
    hamper_items: list = Field(default_factory=list)
    occasion: Optional[str] = None          # "Raksha Bandhan"
    # The order-by date, ISO. Held per hamper rather than in a global setting
    # because two hampers can run to different festivals at once.
    order_by: Optional[str] = None
    gift_message_enabled: bool = True
    bulk_enquiry: bool = True
    # Every visible string on the hamper page, admin-editable. Defaults live in
    # hampers.py and are merged in by _decorate_book on the way out, so there is
    # one source of truth rather than a second copy in the frontend.
    hamper_copy: dict = Field(default_factory=dict)
    gallery: list = Field(default_factory=list)
    # Books have no on/off switch; a seasonal hamper needs one, and needs to keep
    # its place in the row when it comes back.
    enabled: bool = True
    order: int = 0


class Category(BaseModel):
    id: str
    name: str
    description: str
    image: str
    book_count: int = 0
    # Declared, or response_model=Category drops it and the bookstore row falls
    # back to alphabetical -- the trap documented at the top of this file.
    order: int = 99
    # A computed shelf, not a stored category (e.g. Print on Demand): its books
    # also belong to a real category, so it is left out of the "All" total.
    virtual: bool = False


# Bookstore → "Print on Demand" tab (pod_core.py). Treated like a category in
# the URL (?category=print-on-demand) so the existing category row, links and
# filters work unchanged; it selects books, it isn't a field on them.
POD_CATEGORY = "print-on-demand"
POD_SHELF = {"pod": True, "stock": {"$lte": 0}, "coming_soon": {"$ne": True}}


class NewsletterSignup(BaseModel):
    email: EmailStr
    source: Optional[str] = None
    # Honeypot: hidden from people, so anything that fills it is a script.
    website: Optional[str] = ""
    # Milliseconds between the form rendering and being submitted.
    form_ms: Optional[int] = None


class NewsletterResponse(BaseModel):
    id: str
    email: str
    created_at: str


class ContactMessage(BaseModel):
    name: str
    email: EmailStr
    subject: str
    message: str
    # Honeypot: hidden from people, so anything that fills it is a script.
    website: Optional[str] = ""
    # Milliseconds between the form rendering and being submitted.
    form_ms: Optional[int] = None


class ContactResponse(BaseModel):
    id: str
    name: str
    email: str
    subject: str
    created_at: str


class CartItem(BaseModel):
    book_id: str
    title: str
    author: str
    cover_image: str
    price: float
    quantity: int
    binding: Optional[str] = None
    size: Optional[str] = None


class OrderCreate(BaseModel):
    full_name: str
    email: EmailStr
    phone: str
    address_line1: str
    address_line2: Optional[str] = ""
    city: str
    state: str
    pincode: str
    items: List[CartItem]
    subtotal: float
    shipping: float
    tax: float
    total: float
    notes: Optional[str] = ""
    coupon_code: Optional[str] = None
    # "Printed specially for me — no cancellation or return unless damaged or
    # misprinted." Required when the cart holds a print-on-demand book.
    pod_ack: bool = False
    discount: Optional[float] = 0

    # ---- Gift delivery ------------------------------------------------------
    #
    # Until now an order had exactly one address, so a gift could only ever be
    # sent to the person paying for it. A hamper bought for a sibling in another
    # city was not expressible.
    #
    # The fields above stay the BILLING identity -- who paid, where the invoice
    # goes. These are where the parcel goes. When deliver_elsewhere is false they
    # are ignored entirely and shipping_address() falls back, so every existing
    # order and every caller that never sets them behaves exactly as before.
    deliver_elsewhere: bool = False
    delivery_name: Optional[str] = ""
    delivery_phone: Optional[str] = ""
    delivery_address_line1: Optional[str] = ""
    delivery_address_line2: Optional[str] = ""
    delivery_city: Optional[str] = ""
    delivery_state: Optional[str] = ""
    delivery_pincode: Optional[str] = ""
    gift_message: Optional[str] = ""
    gift_recipient: Optional[str] = ""
    # Checkout ticks: order updates on WhatsApp (utility), and reminders /
    # new-release news on WhatsApp (marketing — stored on the account).
    wa_optin: bool = False
    wa_marketing_optin: bool = False
    email_marketing_optin: bool = False
    # {utm_source, utm_medium, utm_campaign, utm_term, utm_content, referrer,
    # landed_at} -- whichever of those the landing URL carried. Free-form
    # because campaign tags are whatever the person building the link typed,
    # and rejecting an order over an unexpected key would be absurd.
    attribution: Optional[dict] = None
    # The "I agree to the Terms, Privacy Policy and Shipping Policy" tick.
    # It always existed in the browser but never reached the server, so no
    # order could prove it (DPDP s.6(10)). True = ticked. None = a page loaded
    # before this field existed — that page also refused to submit without
    # the tick, so it is recorded as such. False = refused.
    consent_terms: Optional[bool] = None


_ATTRIBUTION_KEYS = frozenset(
    {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
     "referrer", "landed_at", "ref"}   # ref = partner code from a share link (growth.py)
)


class Order(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    order_number: str
    user_id: Optional[str] = None
    full_name: str
    email: str
    phone: str
    address_line1: str
    address_line2: str = ""
    city: str
    state: str
    pincode: str
    items: List[CartItem]
    subtotal: float
    shipping: float
    tax: float
    total: float
    notes: str = ""
    coupon_code: Optional[str] = None
    discount: float = 0
    # Festive promotion that gave `discount` instead of a coupon (promotions.py).
    # Declared, or response_model=Order drops them and the receipt can't name the occasion.
    promo_id: Optional[str] = None
    promo_label: Optional[str] = None
    # Print on demand (pod_core.py): the order waits for its printed copy and
    # ships in one parcel. Dates are India-time days, recomputed at payment.
    pod: bool = False
    pod_items: List[str] = Field(default_factory=list)
    dispatch_from: Optional[str] = None
    dispatch_to: Optional[str] = None
    # Where the parcel goes, when that is not where the invoice goes. Declared
    # here or response_model=Order drops it and the packing slip silently ships
    # a gift back to the buyer.
    deliver_elsewhere: bool = False
    delivery_name: str = ""
    delivery_phone: str = ""
    delivery_address_line1: str = ""
    delivery_address_line2: str = ""
    delivery_city: str = ""
    delivery_state: str = ""
    delivery_pincode: str = ""
    gift_message: str = ""
    gift_recipient: str = ""
    # WhatsApp consent (interakt.py). Declared, or response_model=Order drops it.
    wa_optin: bool = False
    # "Email me new books & offers" at checkout (marketing.py consent).
    email_marketing_optin: bool = False
    # Declared here or response_model=Order drops it and the campaign that
    # earned the sale is lost between creating the order and reading it back.
    attribution: dict = Field(default_factory=dict)
    status: str = "pending"
    payment_status: str = "pending"  # pending | paid | failed
    payment_provider: Optional[str] = None
    rzp_order_id: Optional[str] = None
    rzp_payment_id: Optional[str] = None
    paid_at: Optional[str] = None
    created_at: str


# ============== SEED DATA ==============

# "Professional" is not how anyone shops. It was one shelf holding two trades
# that never overlap -- a tax practitioner has no use for an arbitration
# commentary -- and it forced Law and Tax to live as a sub-filter you could only
# find after picking the parent. The footer had already given up on it and was
# linking ?subject=Law directly. So Law and Tax are categories now, and
# `professional` is retired: see PROFESSIONAL_SPLIT below for the migration, and
# the alias in list_books() that keeps every published link working.
#
# `order` drives the row above the bookstore grid. Without it the endpoint
# returned Mongo's natural order, which is insertion order, which is whatever
# the last deploy happened to do.
CATEGORIES_SEED = [
    {
        "id": "law",
        "order": 1,
        "name": "Law",
        "description": "Authoritative commentaries, treatises and practitioner guides across constitutional, corporate, IP, arbitration and general law.",
        "image": "https://images.unsplash.com/photo-1589994965851-a8f479c573a9?auto=format&fit=crop&w=1200&q=85",
    },
    {
        "id": "tax",
        "order": 2,
        "name": "Tax",
        "description": "Direct and indirect taxation — GST, income tax and international tax, from ready reckoners to section-wise commentaries.",
        "image": "https://images.unsplash.com/photo-1554224155-6726b3ff858f?auto=format&fit=crop&w=1200&q=85",
    },
    {
        "id": "academic",
        "order": 3,
        "name": "Academic",
        "description": "Scholarly textbooks and reference works for Civil Services, UPSC and university programmes — economics, psychology, history, geography, general studies and more.",
        "image": "https://images.unsplash.com/photo-1456513080510-7bf3a84b82f8?auto=format&fit=crop&w=1200&q=85",
    },
    {
        "id": "bgr",
        "order": 4,
        "name": "Business & General",
        "description": "Business, governance, leadership and general-interest titles — from management and public policy to biographies and general reading.",
        "image": "https://images.unsplash.com/photo-1507842217343-583bb7270b66?auto=format&fit=crop&w=1200&q=85",
    },
    # These two ship with no titles. The bookstore hides a category with an
    # empty shelf, so neither appears in the row until a book is assigned to it
    # in Admin -> Books -- at which point the tab turns up by itself, with no
    # second deploy.
    {
        "id": "coffee-table",
        "order": 5,
        "name": "Coffee Table",
        "description": "Large-format illustrated volumes — photography, art and heritage, made to be left out and picked up.",
        "image": "",
    },
    {
        "id": "bespoke",
        "order": 6,
        "name": "Bespoke",
        "description": "Commissioned and curated works produced for institutions, firms and private collections.",
        "image": "",
    },
]

# The old category, and where each of its books goes, decided by the `subject`
# it already carries. Anything else that was filed under Professional lands in
# `law`, which is the larger of the two and the safer guess for a legal
# publisher -- and the migration logs exactly how many took that fallback, so a
# surprise shows up in the deploy log instead of hiding in the shelf.
PROFESSIONAL_SPLIT = {"Law": "law", "Tax": "tax"}
PROFESSIONAL_FALLBACK = "law"
RETIRED_CATEGORY = "professional"

BOOK_COVERS = [
    "https://images.unsplash.com/photo-1544947950-fa07a98d237f?auto=format&fit=crop&w=600&q=80",
    "https://images.unsplash.com/photo-1532012197267-da84d127e765?auto=format&fit=crop&w=600&q=80",
    "https://images.unsplash.com/photo-1543002588-bfa74002ed7e?auto=format&fit=crop&w=600&q=80",
    "https://images.unsplash.com/photo-1519681393784-d120267933ba?auto=format&fit=crop&w=600&q=80",
    "https://images.unsplash.com/photo-1495446815901-a7297e633e8d?auto=format&fit=crop&w=600&q=80",
    "https://images.unsplash.com/photo-1491841550275-ad7854e35ca6?auto=format&fit=crop&w=600&q=80",
    "https://images.unsplash.com/photo-1512820790803-83ca734da794?auto=format&fit=crop&w=600&q=80",
    "https://images.unsplash.com/photo-1589829085413-56de8ae18c73?auto=format&fit=crop&w=600&q=80",
    "https://images.unsplash.com/photo-1621827979802-6d778e161b28?auto=format&fit=crop&w=600&q=80",
    "https://images.unsplash.com/photo-1531072901881-d644216d4bf9?auto=format&fit=crop&w=600&q=80",
    "https://images.unsplash.com/photo-1592496431122-2349e0fbc666?auto=format&fit=crop&w=600&q=80",
    "https://images.unsplash.com/photo-1535905557558-afc4877a26fc?auto=format&fit=crop&w=600&q=80",
]


def _cover(i: int) -> str:
    return BOOK_COVERS[i % len(BOOK_COVERS)]


# Demo titles, inserted ONLY into an empty books collection -- so this runs on a
# fresh local database and never on production. It still has to use live category
# ids: seed_data() deletes stale categories a few lines before it inserts these,
# so a book seeded under a dead id would land unreachable from every filter and
# every count on boot #1, and be silently rescued into the wrong shelf on boot #2.
# `professional`, `business`, `general-reference`, `test-prep` and `children` were
# all still here after the Law/Tax split; they are mapped onto the live six.
BOOKS_SEED = [
    # Academic
    {"title": "Principles of Economics", "subtitle": "An Indian Perspective", "author": "Prof. Kaushik Banerjee", "category": "academic", "subject": "Economics", "description": "A rigorous introduction to micro and macroeconomics calibrated for Indian undergraduate programmes, with case studies from Indian policy.", "price": 895, "original_price": 1050, "pages": 624, "bestseller": True},
    {"title": "Organic Chemistry", "subtitle": "Mechanisms & Synthesis", "author": "Dr. Neha Saxena", "category": "academic", "subject": "Chemistry", "description": "Graduate-level organic chemistry with deep coverage of reaction mechanisms, retrosynthesis and modern spectroscopic methods.", "price": 1250, "pages": 912},
    {"title": "Engineering Mathematics III", "author": "Dr. Meera Krishnan", "category": "academic", "subject": "Mathematics", "description": "Complex analysis, Fourier series, probability and statistics — structured for the third-semester BE/BTech curriculum.", "price": 649, "pages": 478, "new_release": True},
    {"title": "Introductory Microbiology", "author": "Dr. Harshad Desai", "category": "academic", "subject": "Biology", "description": "A visually rich microbiology textbook covering bacteriology, virology, mycology and the emerging microbiome sciences.", "price": 995, "pages": 680, "bestseller": True},
    {"title": "Modern Indian History", "subtitle": "1857 to the Present", "author": "Prof. Ananya Ghosh", "category": "academic", "subject": "History", "description": "A narrative-driven survey of Indian history from the Revolt of 1857 through the post-liberalisation decades.", "price": 820, "pages": 596},
    {"title": "Data Structures in C++", "author": "Dr. Sanjay Bhatia", "category": "academic", "subject": "Computer Science", "description": "A hands-on textbook for second-year engineering students. Includes 200+ solved problems and a complete STL reference.", "price": 749, "original_price": 899, "pages": 512},

    # Law
    {"title": "Constitutional Law of India", "subtitle": "Commentary & Cases", "author": "Justice R. Venkatachari (Retd.)", "category": "law", "subject": "Constitutional Law", "description": "A definitive commentary on the Constitution of India with over 1200 leading judgments analysed chronologically.", "price": 2450, "original_price": 2795, "pages": 1480, "bestseller": True},
    {"title": "Corporate Law Essentials", "author": "Adv. Pooja Chandra", "category": "law", "subject": "Corporate Law", "description": "Companies Act, SEBI regulations and the evolving compliance landscape — written for in-house counsel and CS aspirants.", "price": 1350, "pages": 720, "bestseller": True},
    {"title": "Criminal Procedure Code", "subtitle": "Practitioner's Guide", "author": "Adv. Harish Narula", "category": "law", "subject": "Criminal Law", "description": "Section-by-section commentary on the CrPC with recent Supreme Court and High Court rulings.", "price": 1895, "pages": 1120},
    {"title": "Intellectual Property Law", "author": "Dr. Shalini Menon", "category": "law", "subject": "IP Law", "description": "Patents, trademarks, copyrights and designs in the Indian and international context.", "price": 1495, "pages": 820, "new_release": True},
    {"title": "Family Law & Succession", "author": "Prof. Kamla Raghavan", "category": "law", "subject": "Family Law", "description": "Hindu, Muslim, Christian and Parsi personal laws alongside the Special Marriage Act, with landmark case law.", "price": 1195, "pages": 680},
    {"title": "Contract Act & Specific Relief", "author": "Adv. Malvika Sinha", "category": "law", "subject": "Contract Law", "description": "A clause-by-clause treatise on the Indian Contract Act and the Specific Relief Act with commercial illustrations.", "price": 1695, "original_price": 1895, "pages": 980},

    # Tax
    {"title": "Direct Tax Law & Practice", "subtitle": "AY 2025-26", "author": "CA Rajiv Khanna", "category": "tax", "subject": "Direct Tax", "description": "Comprehensive Income-tax commentary updated for the latest Finance Act, with 400+ illustrations and rulings.", "price": 1950, "original_price": 2250, "pages": 1620, "bestseller": True},
    {"title": "GST: Complete Commentary", "author": "CA Neeraj Bansal", "category": "tax", "subject": "GST", "description": "Section-by-section CGST/IGST commentary with sector-specific FAQs and departmental notifications.", "price": 2250, "pages": 1780, "bestseller": True},
    {"title": "International Taxation", "subtitle": "Treaties & Transfer Pricing", "author": "Dr. Ashish Goyal", "category": "tax", "subject": "International Tax", "description": "DTAA interpretation, OECD guidelines and Indian transfer pricing practice with 150+ international case studies.", "price": 2895, "pages": 1240, "new_release": True},
    {"title": "Tax Audit Handbook", "author": "CA Meera Iyer", "category": "tax", "subject": "Audit", "description": "Form 3CD clause analysis, audit documentation and reporting standards, with checklists for every business type.", "price": 1295, "pages": 720},
    {"title": "Customs Law & Procedures", "author": "Shri P. K. Mohanty (IRS Retd.)", "category": "tax", "subject": "Customs", "description": "Practical guide to the Customs Act, valuation, classification and SEZ/EOU schemes.", "price": 1595, "pages": 860},

    # Business
    {"title": "Financial Accounting for Managers", "author": "CA Rohit Malhotra", "category": "bgr", "subject": "Finance", "description": "Practical accounting for non-accountants — written for MBA students and professionals stepping into leadership roles.", "price": 1150, "original_price": 1350, "pages": 544, "bestseller": True},
    {"title": "Strategic Marketing", "subtitle": "Indian Case Studies", "author": "Prof. Ishan Dutta", "category": "bgr", "subject": "Marketing", "description": "20+ original Indian case studies alongside frameworks for brand, channel and digital strategy.", "price": 1095, "pages": 488, "new_release": True},
    {"title": "Project Management Playbook", "author": "Dr. Aarti Nair", "category": "bgr", "subject": "Management", "description": "Agile, waterfall and hybrid methodologies — distilled into actionable playbooks for delivery managers.", "price": 999, "pages": 420},
    {"title": "Founder's Guide to Scale", "author": "Nikhil Shetty", "category": "bgr", "subject": "Entrepreneurship", "description": "From seed to Series B — how Indian founders have built category-defining businesses. 30 practitioner interviews.", "price": 849, "pages": 360, "bestseller": True},
    {"title": "Leadership in Turbulent Times", "author": "Dr. Vandana Murthy", "category": "bgr", "subject": "Leadership", "description": "Evidence-based playbooks for leaders navigating transformation, layoffs and cultural change.", "price": 895, "pages": 312, "new_release": True},

    # General & Reference
    {"title": "Oakbridge Concise Encyclopedia", "author": "Editorial Board", "category": "bgr", "subject": "Encyclopedia", "description": "A single-volume, India-first encyclopedia with 12,000+ entries across arts, sciences, biography and history.", "price": 2495, "pages": 1680, "bestseller": True},
    {"title": "English Dictionary & Thesaurus", "author": "Editorial Board", "category": "bgr", "subject": "Dictionary", "description": "Over 70,000 headwords with pronunciation, etymology and usage notes calibrated for Indian English.", "price": 795, "original_price": 895, "pages": 1280},
    {"title": "Oakbridge World Atlas", "subtitle": "Premium Edition", "author": "Cartographic Team", "category": "bgr", "subject": "Atlas", "description": "200+ full-colour maps of countries, regions and thematic topics — updated political boundaries and climate data.", "price": 1195, "pages": 320, "new_release": True},
    {"title": "Yearbook of India 2026", "author": "Research Staff", "category": "bgr", "subject": "Yearbook", "description": "Statistics, profiles and developments across government, economy, sports and culture for the past year.", "price": 595, "pages": 680},
    {"title": "Oxford-style Scientific Terms", "author": "Dr. S. Bhattacharya", "category": "bgr", "subject": "Reference", "description": "An A-to-Z reference of 15,000 scientific terms across physics, chemistry, biology and earth sciences.", "price": 995, "pages": 780},

    # Professional
    {"title": "Clinical Pharmacology Handbook", "author": "Dr. Vivek Rao, MD", "category": "bgr", "subject": "Medical", "description": "A bedside reference for practising clinicians. Drug interactions, dosing guides and differential decision trees.", "price": 1750, "pages": 864},
    {"title": "Machine Learning Engineering", "author": "Abhishek Verma", "category": "bgr", "subject": "Technology", "description": "A practitioner's guide to deploying, monitoring and scaling ML systems in production environments.", "price": 1499, "original_price": 1799, "pages": 576, "bestseller": True},
    {"title": "HVAC Systems Design", "author": "Er. Sunil Phadke", "category": "bgr", "subject": "Engineering", "description": "A design-first reference for mechanical engineers working on commercial HVAC and refrigeration systems.", "price": 1895, "pages": 720},
    {"title": "Clinical Research in India", "author": "Dr. Nandita Kapoor", "category": "bgr", "subject": "Medical", "description": "Regulatory landscape, trial design and site operations for clinical research professionals.", "price": 1395, "pages": 540, "new_release": True},

    # Test Prep
    {"title": "JEE Advanced Physics", "subtitle": "Complete Reference", "author": "HC Mathur & Team", "category": "academic", "subject": "Physics", "description": "The definitive JEE Advanced physics reference with 3000+ problems, previous-year solutions and conceptual masterclasses.", "price": 899, "original_price": 1099, "pages": 1024, "bestseller": True},
    {"title": "NEET Biology Master", "author": "Dr. Sunita Rao", "category": "academic", "subject": "Biology", "description": "Chapter-wise theory, NCERT mapping and 5000+ NEET-style MCQs with detailed explanations.", "price": 799, "pages": 896, "bestseller": True},
    {"title": "CAT Quantitative Aptitude", "author": "Arun Sharma (Oakbridge ed.)", "category": "academic", "subject": "Quantitative", "description": "Structured 12-week CAT preparation across arithmetic, algebra, geometry and modern math.", "price": 725, "pages": 612},
    {"title": "UPSC General Studies Vol. I", "author": "Dr. Rajiv Menon", "category": "academic", "subject": "General Studies", "description": "Indian history, geography, polity and economy — curated for UPSC Prelims and Mains aspirants.", "price": 650, "original_price": 799, "pages": 720, "new_release": True},
    {"title": "GRE Verbal Reasoning", "author": "Oakbridge Test Prep", "category": "academic", "subject": "Verbal", "description": "A strategy-first approach to GRE Verbal, including reading comprehension drills and a 2000-word high-frequency list.", "price": 599, "pages": 384},
    {"title": "GMAT Focus Edition Guide", "author": "Oakbridge Test Prep", "category": "academic", "subject": "GMAT", "description": "Aligned with the GMAT Focus format — quantitative, verbal and data insights — with four full-length practice tests.", "price": 849, "pages": 520, "new_release": True},

    # Children's
    {"title": "The Moonlit Owl", "subtitle": "A Forest Story", "author": "Tara Banerjee", "category": "bgr", "subject": "Picture Book", "grade": "Ages 4-7", "description": "A lyrical picture book about a curious owlet who discovers the magic of asking questions.", "price": 299, "pages": 32, "bestseller": True},
    {"title": "Maya and the Monsoon", "author": "Rohan Kapoor", "category": "bgr", "subject": "Early Reader", "grade": "Ages 6-9", "description": "A chapter book about a little girl in Kerala who befriends a cloud during the monsoon.", "price": 349, "original_price": 425, "pages": 96, "new_release": True},
    {"title": "Illustrated Indian Folktales", "author": "Various", "category": "bgr", "subject": "Folklore", "grade": "Ages 8-12", "description": "Twenty richly illustrated folktales from across India — from Panchatantra to lesser-known regional stories.", "price": 499, "pages": 184, "bestseller": True},
    {"title": "Numbers & Patterns", "subtitle": "Kindergarten Workbook", "author": "Oakbridge Early Learning", "category": "bgr", "subject": "Mathematics", "grade": "Kindergarten", "description": "A playful workbook with 120 activities to build early numeracy and pattern recognition.", "price": 225, "pages": 108},
    {"title": "My First Atlas", "author": "Dr. Shalini Bose", "category": "bgr", "subject": "Geography", "grade": "Ages 7-10", "description": "A beautifully illustrated atlas of the world tailored for young readers with cultural highlights from every continent.", "price": 549, "original_price": 649, "pages": 80, "new_release": True},
    {"title": "The Science Detective", "author": "Vikas Naidu", "category": "bgr", "subject": "Science", "grade": "Ages 9-12", "description": "Puzzle-driven stories that teach children the scientific method through everyday mysteries.", "price": 375, "pages": 156},
]


async def migrate_professional_split():
    """Move every book still filed under `professional` into Law or Tax.

    RUNS BEFORE THE CATEGORY RECONCILE, and the order is not incidental. The
    reconcile deletes any category not in the seed, so `professional` is about
    to disappear; a book left pointing at it would vanish from every filter and
    every count at once, with no redirect and no error -- just a shelf that is
    quietly a hundred-odd titles short.

    Idempotent by construction: it only ever matches `category: "professional"`,
    and after the first run there is nothing left to match. Safe on a fresh
    database, safe on the fiftieth restart, safe to run while the shop is open.

    `subject` is left exactly as it was. It is still searchable, still shown on
    the book page, and still the field this split was derived from -- rewriting
    it would destroy the evidence for a migration that has to be re-checkable.
    """
    remaining = await db.books.count_documents({"category": "professional"})
    if not remaining:
        return

    moved = {}
    for subject, target in PROFESSIONAL_SPLIT.items():
        r = await db.books.update_many(
            {"category": "professional", "subject": subject},
            {"$set": {"category": target}},
        )
        moved[target] = r.modified_count

    # Whatever is left had a subject we did not plan for. It goes to the
    # fallback rather than staying on a category that is about to be deleted --
    # a wrong shelf is recoverable from the admin, an orphan is not.
    # Sampled for the log, but the update itself is unbounded -- reporting the
    # length of a capped list would under-count the fallback past the cap, on
    # exactly the number someone would act on.
    sample = await db.books.find(
        {"category": "professional"}, {"_id": 0, "subject": 1}
    ).to_list(200)
    fell_back = await db.books.update_many(
        {"category": "professional"}, {"$set": {"category": PROFESSIONAL_FALLBACK}}
    )
    if fell_back.modified_count:
        subjects = sorted({(row.get("subject") or "(blank)") for row in sample})
        logger.warning(
            "Professional split: %d title(s) had no Law/Tax subject and were filed "
            "under '%s'. Subjects seen: %s. Reassign in Admin -> Books if wrong.",
            fell_back.modified_count, PROFESSIONAL_FALLBACK, ", ".join(subjects),
        )

    logger.info(
        "Professional split: %d title(s) moved -> %s, %d by fallback",
        remaining,
        ", ".join(f"{count} {target}" for target, count in moved.items()),
        fell_back.modified_count,
    )


async def migrate_drop_desk_copy_settings():
    """Remove the settings keys left behind when desk copies were retired.

    Three rows in `settings` still referred to a feature that no longer exists:
    "book.desk_copy" inside hidden_sections, a book_section_order whose only
    member was "desk_copy", and "/admin/desk-copies" inside admin_nav_order.

    NONE OF THEM DID ANY HARM -- the code that read them is gone, so they were
    inert. They could not be cleared from the Admin screens either: the section
    registry no longer lists the Book Page group, so there was no checkbox left
    to untick. Orphaned rows that the UI cannot reach are exactly what a
    migration is for.

    Idempotent: each branch only writes when the stale value is actually
    present, so the second boot is a no-op and the tenth is too.
    """
    changed = []

    doc = await db.settings.find_one({"key": "hidden_sections"}, {"_id": 0, "value": 1})
    hidden = (doc or {}).get("value")
    if isinstance(hidden, list) and "book.desk_copy" in hidden:
        await db.settings.update_one(
            {"key": "hidden_sections"},
            {"$set": {"value": [h for h in hidden if h != "book.desk_copy"]}},
        )
        changed.append("hidden_sections")

    # The whole key goes, not just its contents: the Book Page group had exactly
    # one hideable section, so an empty order for it means nothing to anyone.
    res = await db.settings.delete_one({"key": "book_section_order"})
    if res.deleted_count:
        changed.append("book_section_order")

    doc = await db.settings.find_one({"key": "admin_nav_order"}, {"_id": 0, "value": 1})
    nav = (doc or {}).get("value")
    if isinstance(nav, list) and "/admin/desk-copies" in nav:
        await db.settings.update_one(
            {"key": "admin_nav_order"},
            {"$set": {"value": [n for n in nav if n != "/admin/desk-copies"]}},
        )
        changed.append("admin_nav_order")

    if changed:
        logger.info("Desk-copy settings cleanup: cleared %s", ", ".join(changed))


async def seed_data():
    """Seed books if empty, and reconcile categories to the canonical set on every startup."""
    # Books move off `professional` BEFORE the reconcile deletes that category.
    await migrate_professional_split()
    await migrate_drop_desk_copy_settings()

    # Reconcile categories: upsert the canonical set and remove any stale ones.
    # This self-heals databases seeded under an older category taxonomy.
    canonical_ids = [c["id"] for c in CATEGORIES_SEED]
    for c in CATEGORIES_SEED:
        # Update name/description/order on every boot, but only seed the image on
        # first insert so admin-set category images survive restarts.
        await db.categories.update_one(
            {"id": c["id"]},
            {"$set": {"id": c["id"], "name": c["name"], "description": c["description"],
                      "order": c["order"]},
             "$setOnInsert": {"image": c["image"]}},
            upsert=True,
        )
    removed = await db.categories.delete_many({"id": {"$nin": canonical_ids}})
    logger.info(
        f"Reconciled {len(CATEGORIES_SEED)} categories "
        f"(removed {removed.deleted_count} stale)"
    )

    book_count = await db.books.count_documents({})
    if book_count == 0:
        docs = []
        for i, b in enumerate(BOOKS_SEED):
            book = Book(
                **b,
                isbn=f"978-81-{7000+i:04d}-{(i*13)%100:02d}-{i%10}",
                cover_image=_cover(i),
            )
            docs.append(book.model_dump())
        await db.books.insert_many(docs)
        logger.info(f"Seeded {len(docs)} books")


@app.on_event("startup")
async def startup_event():
    await seed_data()
    await seed_admin()
    await seed_authors()
    await seed_coupons()
    await ensure_indexes()
    await ensure_feature_indexes()
    from chat_log import ensure_indexes as asterisk_indexes   # Asterisk chats: one-year TTL
    await asterisk_indexes()
    from hrm import ensure_indexes as hrm_indexes
    from hrm_leave import ensure_indexes as hrm_leave_indexes
    from hrm_goals import ensure_indexes as hrm_goals_indexes
    await hrm_indexes()
    await hrm_leave_indexes()
    await hrm_goals_indexes()
    from hrm_appraisal import ensure_indexes as hrm_appraisal_indexes
    await hrm_appraisal_indexes()
    from hrm_separation import ensure_indexes as hrm_separation_indexes
    await hrm_separation_indexes()
    from hrm_profile import ensure_indexes as hrm_profile_indexes
    await hrm_profile_indexes()
    from warehouse_marketplace import ensure_indexes as wh_mp_indexes
    await wh_mp_indexes()
    from warehouse_shortship import ensure_indexes as wh_owed_indexes
    await wh_owed_indexes()
    from search_learning import ensure_indexes as search_learning_indexes
    await search_learning_indexes()
    from book_formats import ensure_indexes as book_formats_indexes
    await book_formats_indexes()
    try:
        # Real review figures for every reviewed book (stars are shown only
        # from these — extensions.refresh_review_stats).
        from extensions import refresh_review_stats
        await refresh_review_stats()
    except Exception:  # noqa: BLE001
        logging.getLogger(__name__).exception("review stats backfill failed")
    init_storage()
    # Marketing: carry on with any campaign a deploy interrupted mid-send.
    import asyncio as _asyncio
    from marketing import resume_on_startup
    _asyncio.create_task(resume_on_startup())


# ============== ROUTES ==============

@api_router.get("/")
async def root():
    return {"message": "Oakbridge Publishing API", "status": "ok"}


@api_router.get("/health")
async def health():
    """Lightweight liveness + DB check for uptime monitors (e.g. UptimeRobot).

    Returns 200 only when MongoDB responds to a ping; 503 otherwise so the
    monitor alerts on a DB outage, not just a dead process.
    """
    try:
        await client.admin.command("ping")
        return {"status": "ok", "db": "up"}
    except Exception as e:  # noqa: BLE001
        logger.error("health check DB ping failed: %s", e)
        return Response(
            content='{"status":"degraded","db":"down"}',
            media_type="application/json",
            status_code=503,
        )


# Public site origin used to build absolute URLs in the sitemap. Override with
# SITE_URL env if the canonical host ever changes.
#
# MUST stay in sync with the canonical host in frontend/src/components/Seo.jsx
# and frontend/public/index.html — all three are www. This default was the apex,
# which meant every one of the ~208 sitemap entries submitted a URL that
# 308-redirects, while the page at the other end declared a www canonical.
# Google resolves that, but it is a contradictory signal on every URL we own,
# and redirected sitemap entries are reported as errors in Search Console.
SITE_URL = (os.environ.get("SITE_URL") or "https://www.oakbridge.in").rstrip("/")

# Top-level pages that should always be in the sitemap (mirrors the storefront
# routes; excludes the noindex ones already blocked in robots.txt).
#
# If you add a storefront route in frontend/src/App.js, add it here too — a page
# missing from this list is not forbidden to Google, just never volunteered, so
# it is only found if something happens to link to it. /solutions, /careers,
# /media and /cookie-policy were all live and all absent for exactly that reason.
_SITEMAP_STATIC_PATHS = [
    "/", "/books", "/authors", "/events", "/about", "/contact",
    "/submissions", "/academy", "/digital-solutions", "/what-we-do", "/ebooks", "/catalogues",
    # The three detail pages are listed one by one rather than derived: the
    # prerenderer keeps an identical hardcoded list and sanity-check #7 compares
    # the two, so a slug added in Admin needs adding in both places or it ships
    # the empty shell. Deriving it here alone would silently break that parity.
    # /solutions/higher-ed and /solutions/educators are left out while they
    # marked Coming soon: they carry noindex, and a sitemap asks for indexing
    # (frontend/src/lib/comingSoon.js says how to launch one).
    "/solutions", "/solutions/schools",
    "/gifting",
    "/careers", "/media",
    "/terms", "/privacy", "/refund-policy", "/shipping-policy", "/cookie-policy",
]


@api_router.get("/sitemap.xml")
async def sitemap():
    """Dynamic sitemap — always reflects the LIVE catalogue (deleted titles drop
    out automatically, new ones appear), unlike a hand-maintained static file.
    Served at https://oakbridge.in/sitemap.xml via a Vercel rewrite."""
    from xml.sax.saxutils import escape

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    urls = [
        f"  <url><loc>{SITE_URL}{p}</loc><changefreq>weekly</changefreq></url>"
        for p in _SITEMAP_STATIC_PATHS
    ]
    # A disabled pack 404s (get_book), so it must not be advertised either.
    books = await db.books.find({"enabled": {"$ne": False}}, {"_id": 0, "id": 1}).to_list(None)
    for b in books:
        bid = escape(str(b.get("id", "")))
        if bid:
            urls.append(
                f"  <url><loc>{SITE_URL}/books/{bid}</loc>"
                f"<lastmod>{today}</lastmod><changefreq>weekly</changefreq></url>"
            )

    # Reading lists (reading_lists.py): landing pages for a subject or audience.
    try:
        from reading_lists import ensure_seed
        await ensure_seed()
        urls.append(f"  <url><loc>{SITE_URL}/reading-lists</loc><changefreq>weekly</changefreq></url>")
        async for rl in db.reading_lists.find({"enabled": True, "deleted": {"$ne": True}}, {"_id": 0, "slug": 1}):
            urls.append(f"  <url><loc>{SITE_URL}/reading-lists/{escape(rl['slug'])}</loc><lastmod>{today}</lastmod><changefreq>weekly</changefreq></url>")
    except Exception:  # noqa: BLE001 — the rest of the sitemap must still go out
        logging.getLogger(__name__).exception("sitemap: reading lists skipped")

    # Author pages, filtered — NOT the whole roster.
    #
    # All are prerendered and indexable, but a sitemap is a recommendation, not
    # an inventory: submitting pages with nothing on them invites Google to
    # judge the site by its weakest URLs. One condition:
    #
    #   has a book    — an author with no live titles is a dead end for a
    #                   shopper, however good the bio.
    #
    # A bio USED to be required too (2026-09-30: dropped, owner's decision). It
    # cost more than it protected: an author with a live book already renders
    # a "Books by …" grid, so the page is never just a name and whitespace —
    # but the rule kept Somesh Kumar Upadhyay, the site's top landing page, out
    # of the sitemap for his blank bio, and later Mini Srivastava and Neeraj
    # Nachiketa, both with books on sale. Bios are still worth adding; they
    # are no longer a gate.
    #
    # The book test DELIBERATELY IGNORES the stored `title_count`. That field is
    # stale: it reads 0 for Sudhir Mishra, whose Climate Justice is live and on
    # sale right now, so filtering on it would have withheld authors who do have
    # books. A page is advertised only if it will actually show titles when
    # opened — which means asking the question the way the page itself asks it.
    #
    # It now literally does. This used to carry its own copy of the rule, a
    # substring test that stripped only "Prof. " and "Dr. ", and the two drifted:
    # Khandelwal's page was absent from the sitemap for months while his product
    # pages listed him fine. Same function, one answer.
    authors = await db.authors.find(
        {"enabled": {"$ne": False}}, {"_id": 0, "id": 1, "name": 1}
    ).to_list(None)
    with_books = await books_for_authors()
    for a in authors:
        aid = escape(str(a.get("id", "")))
        if not aid:
            continue
        if not with_books.get(a.get("id")):
            continue
        urls.append(
            f"  <url><loc>{SITE_URL}/authors/{aid}</loc>"
            f"<lastmod>{today}</lastmod><changefreq>monthly</changefreq></url>"
        )

    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(urls)
        + "\n</urlset>\n"
    )
    return Response(content=xml, media_type="application/xml")


@api_router.get("/categories", response_model=List[Category])
async def list_categories(shelves: bool = False):
    # Sorted by the seed's `order`, not Mongo's natural order -- the bookstore
    # renders this list straight into the row above the grid, so "whatever order
    # the last deploy inserted them in" is not good enough. `id` breaks ties so
    # the result is stable rather than merely usually right.
    cats = await db.categories.find({}, {"_id": 0}).sort([("order", 1), ("id", 1)]).to_list(100)
    # Compute book counts. The storefront hides a category with none, so this
    # number is what makes Coffee Table and Bespoke appear the moment a title is
    # assigned to them -- no deploy, no switch.
    for c in cats:
        # LISTED: a title in two formats is one title on the shelf, not two.
        c["book_count"] = await db.books.count_documents({**NOT_A_HAMPER, **LISTED, "category": c["id"]})
    # Virtual shelves only for the storefront row (?shelves=true). Admin's
    # category pickers (Books, Packs, Pages, Marketing) call it plain, so
    # nobody can assign a book to "Print on Demand" as if it were a category.
    n_pod = await db.books.count_documents({**NOT_A_HAMPER, "enabled": {"$ne": False}, **POD_SHELF}) if shelves else 0
    if n_pod:
        cats.append({"id": POD_CATEGORY, "name": "Print on Demand", "order": 1000, "book_count": n_pod, "virtual": True,
                     "description": "Out-of-stock titles we print specially for your order — same price, dispatched in 5–7 working days.",
                     "image": ""})
    return cats


# How many of the most recently published titles count as "new releases" when no
# book carries an explicit new_release flag. release_rank 1 = most recent.
NEW_RELEASE_TOP_N = 24


def _new_release_clause() -> dict:
    """Which books belong in Hot Off the Press / "New Releases".

    The ticked flag, the most recently published titles, and — since Oct 2026,
    when pre-orders were put at the top of the row — every pre-order that has
    not launched yet. That last test compares the launch date's first ten
    characters (YYYY-MM-DD) against today's UTC date as strings: exact enough
    to drop a pre-order the day after it launches, without parsing a
    free-typed field inside the database. Whether it is still a LIVE pre-order
    (and so sorts in the top group) is decided precisely by _preorder_active.
    """
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return {"$or": [
        {"new_release": True},
        {"release_rank": {"$lte": NEW_RELEASE_TOP_N}},
        {"coming_soon": True, "launch_at": {"$gte": today}},
    ]}

# Fields a storefront search looks at, best-match first.
# format_isbns: on a title sold in several formats, the LISTED record carries
# every format's ISBN (book_formats._write_group), so typing the hardback's
# ISBN finds the title's one card instead of nothing.
SEARCH_FIELDS = ("title", "subtitle", "author", "subject", "isbn", "description", "format_isbns")


#
# "…, 5th ed" — an edition the shopper typed and the catalogue spells differently.
#
# Search AND-s every word, so one token that matches nothing empties the shelf.
# The catalogue writes editions as "5/e" and "2/e", nobody types that, and
# "Environment and Ecology With Disaster Management, 5th ed" therefore returned
# nothing while the same query without the suffix returned three titles —
# including the fifth edition being asked for.
#
# Dropped rather than translated. Matching "5" and "e" as separate tokens would
# put a one-character pattern into the regex and match most of the catalogue,
# and a shopper who names an edition wants the book more than they want that
# edition — showing all editions is a better answer than showing none.
#
# Deliberately narrow: it only fires on a DIGIT followed by ed/edn/edition, so
# "Premium Collectors' Edition" and "Article 370" are untouched.
_EDITION_PHRASE = re.compile(
    r"\b\d{1,2}\s*(?:st|nd|rd|th)?\s*(?:ed|edn|edition)\b\.?", re.IGNORECASE
)

# A bare ordinal is an edition too. "social justice (1st" and its typo
# "(1t" were logged as zero-result searches: no title contains "1st", and
# every token is AND-ed, so the one word naming the edition emptied the shelf.
#
# Two shapes, both narrow on purpose:
#   * a 1-2 digit number with an ordinal suffix — "1st", "2nd", "5th"
#   * a 1-2 digit number opened by "(" with at most two trailing letters —
#     "(1t", "(2", "(3rd)" — the way people type "(1st edition)" half-way
# A plain number is never touched, so "Article 370", "2023" and the "(46 of
# 2023)" act number keep their meaning ("(46" goes, "of 2023" still matches).
_ORDINAL = re.compile(
    r"\b\d{1,2}(?:st|nd|rd|th)\b\.?|\(\s*\d{1,2}[a-z]{0,2}\b\.?\)?",
    re.IGNORECASE,
)


def _strip_edition(search: str) -> str:
    """Remove an edition suffix, unless that is all there was."""
    cleaned = _EDITION_PHRASE.sub(" ", str(search or ""))
    cleaned = _ORDINAL.sub(" ", cleaned)
    cleaned = re.sub(r"[\s,;/]+", " ", cleaned).strip()
    return cleaned or str(search or "")


def _alias_pairs() -> tuple:
    """Every pair of spellings the alias table says mean one person.

    AUTHOR_ALIASES already records that "P Kumar" and "Praveen Kumar" are one
    man — confirmed by the editorial team — but only the AUTHOR INDEX read it.
    Book search asks a different question, of a different collection, so a
    shopper searching "praveen kumar" got nothing while the catalogue carried
    "Disaster Management, 2/e" credited to "P Kumar". Five searches in a month.

    The alias key is the author's slug, so it doubles as the canonical spelling
    once the punctuation is turned back into spaces. Pairs are emitted BOTH
    ways: either spelling should find the book, because we cannot know which
    one the shopper has seen.

    `\\w` with re.UNICODE on purpose — one alias is in Devanagari, and no
    normalisation can cross scripts, which is the whole reason a list exists.
    """
    pairs = []
    for slug, spellings in AUTHOR_ALIASES.items():
        canonical = re.sub(r"[^\w]+", " ", str(slug).lower(), flags=re.UNICODE).strip()
        for spelling in spellings:
            alt = re.sub(r"[^\w]+", " ", str(spelling).lower(), flags=re.UNICODE).strip()
            # Both sides must be more than one word. A single-word alias would
            # match inside half the catalogue — the same trap author_match_key
            # guards against when it refuses to collapse "Rao, IAS" to "rao".
            if not alt or not canonical or alt == canonical:
                continue
            if len(alt.split()) < 2 or len(canonical.split()) < 2:
                continue
            pairs.append((alt, canonical))
            pairs.append((canonical, alt))
    return tuple(pairs)


_ALIAS_PAIRS: tuple = ()


def _name_phrase(name: str) -> str:
    """A regex matching a person's name as a CONTIGUOUS phrase.

    WHY A PHRASE AND NOT TOKENS — THE BUG THIS FUNCTION EXISTS FOR

    The first version of this feature swapped the spelling and handed the
    result back to the ordinary tokeniser, which AND-s words across all search
    fields. For "Praveen Kumar" that produced a search for "p" AND "kumar" —
    and "p" is a ONE-CHARACTER pattern that matches any field containing the
    letter p. So the alias worked, the swap happened, and the query returned
    Sacred Tiger Tales by Dr Manoj Kumar while the book actually credited to
    P Kumar never surfaced. Worse than the empty shelf it replaced: an empty
    result says "we don't have it", a wrong result says "this is what we have".

    Initials are the whole point of an alias table, so any design that
    tokenises them is wrong by construction. Matched here as one phrase
    against the AUTHOR field only, with separators optional between the parts
    so "P Kumar", "P. Kumar" and "P.Kumar" are one thing.

    The lookarounds stop "p kumar" matching inside "Deep Kumar".
    """
    parts = [
        re.escape(w)
        for w in re.split(r"[^\w]+", str(name or ""), flags=re.UNICODE)
        if w
    ]
    if not parts:
        return ""
    return r"(?<![0-9A-Za-z])" + r"[^0-9A-Za-z]*".join(parts) + r"(?![0-9A-Za-z])"


def _alias_matches(search: str) -> List[tuple]:
    """(query with the name removed, the other spelling of that name) per alias.

    The rest of the query is returned separately so it stays AND-ed: searching
    "disaster management praveen kumar" must still require the subject, rather
    than widening to every title the man ever wrote.
    """
    global _ALIAS_PAIRS
    if not _ALIAS_PAIRS:
        _ALIAS_PAIRS = _alias_pairs()
    norm = re.sub(r"[^\w]+", " ", str(search or "").lower(), flags=re.UNICODE).strip()
    if not norm:
        return []
    out = []
    seen = set()
    for found, counterpart in _ALIAS_PAIRS:
        # Whole words only: "p kumar" sits inside "deep kumar" as a substring.
        pattern = r"(?<!\w)" + re.escape(found) + r"(?!\w)"
        if not re.search(pattern, norm, flags=re.UNICODE):
            # A name still being typed. "praveen ku" was logged as a zero:
            # the alias only fired on the finished name. Accepted when the
            # WHOLE query is a prefix of the alias and the first word is
            # already complete — "praveen ku" yes, "pra" no, so a two-letter
            # fragment cannot pull an author into an unrelated search.
            first = found.split()[0]
            if (
                found.startswith(norm)
                and norm != found
                and len(norm) > len(first) + 1
                and norm.startswith(first + " ")
            ):
                key = ("", counterpart)
                if key not in seen:
                    seen.add(key)
                    out.append(key)
            continue
        rest = re.sub(pattern, " ", norm, flags=re.UNICODE)
        rest = re.sub(r"\s+", " ", rest).strip()
        key = (rest, counterpart)
        if key not in seen:
            seen.add(key)
            out.append(key)
    return out


def _search_clauses(search: str) -> List[dict]:
    """Build a forgiving, injection-safe query for a storefront search.

    Three things the previous single-regex version got wrong:

    * The raw term went straight to the regex engine, so a title containing
      "(2 Vol. Set)" — or any query with ( [ * + — was parsed as a PATTERN and
      could 500 the endpoint. Every character is escaped now.
    * Punctuation had to match exactly, so "978-93-9576-4544" found nothing
      because the stored ISBN has no hyphens. Separators are stripped from the
      query and made optional between characters, so hyphens, spaces and full
      stops match in either direction ("e-commerce" == "e commerce", "P.R." == "P R").
    * A multi-word query was treated as one phrase. Words are now AND-ed and may
      land in different fields, so "malhotra global indians" finds the book.

    Case-insensitivity comes from the "i" option, as before.
    """
    import re as _re

    out: List[dict] = []
    # "&" and "and" are the same word to a shopper: the catalogue has both
    # "Legal Aptitude & Reasoning" and "…Health and Working Conditions".
    normalised = _re.sub(r"\s*&\s*", " and ", _strip_edition(search))
    for token in normalised.split():
        alnum = _re.sub(r"[^0-9A-Za-z]+", "", token)
        if not alnum:
            continue

        def sep(word: str) -> str:
            # Allow any run of separators between the characters the user typed.
            return "[^0-9A-Za-z]*".join(_re.escape(ch) for ch in word)

        variants = {sep(alnum)}
        if alnum.lower() == "and":
            variants.add(_re.escape("&"))
        # Light stemming: a plural query should still find a singular title
        # ("insights" -> "Insight into the Bharatiya Nagarik Suraksha Sanhita").
        if len(alnum) > 3 and alnum.lower().endswith("s"):
            variants.add(sep(alnum[:-1]))
        pattern = "|".join(f"(?:{v})" for v in sorted(variants))

        out.append(
            {"$or": [{f: {"$regex": pattern, "$options": "i"}} for f in SEARCH_FIELDS]}
        )
    return out


def _alias_aware_clauses(search: str) -> List[dict]:
    """`_search_clauses`, but a name spelled either way finds the same book.

    Each branch is a COMPLETE, AND-ed query; only whole branches are OR-ed.
    OR-ing the individual word clauses instead would drop the AND between the
    words and turn "praveen kumar" into "praveen OR kumar".

    The alias branch matches the other spelling as a phrase against `author`
    (see _name_phrase) and AND-s whatever else was typed — so the name is found
    precisely, and "disaster management praveen kumar" still requires the
    subject.
    """
    base = _search_clauses(search)
    branches: List[List[dict]] = [base] if base else []

    for rest, counterpart in _alias_matches(search):
        phrase = _name_phrase(counterpart)
        if not phrase:
            continue
        branch = _search_clauses(rest) if rest else []
        branch.append({"author": {"$regex": phrase, "$options": "i"}})
        branches.append(branch)

    if not branches:
        return []
    if len(branches) == 1:
        return branches[0]
    return [{"$or": [{"$and": b} for b in branches]}]


# ---------------------------------------------------------- typo tolerance ---
# Vocabulary of every word in the catalogue, cached briefly.
#
# WHY THIS EXISTS SERVER-SIDE WHEN THE BROWSER ALREADY CORRECTS
#
# Catalog.jsx recovers a typo by noticing an empty result set and re-running the
# search — two round trips, with a flash of "no results" in between, and only if
# its suggest-index has finished loading. Correcting here removes the second
# trip, removes the flash, and keeps working when that index is slow, blocked or
# fails. It also makes /api/books?search= self-sufficient for anything that is
# not our React app.
#
# The cache is deliberate: rebuilding on every zero-result search would re-read
# every book, and zero-result searches are exactly what a bot hammering the
# endpoint produces. Sixty seconds is short enough that a newly-added title
# becomes searchable-by-typo almost immediately.
_VOCAB_TTL = 60.0
# A SORTED TUPLE, not a set — determinism depends on it. The scan below stops
# early on a distance-1 hit, and Python randomises string hashing per process,
# so iterating a set made the same typo correct differently after every restart:
# "cost" became "most" in one process and "post" in the next. Identical input,
# identical data, different answer.
_vocab_cache: "tuple[float, tuple]" = (0.0, ())


async def _catalogue_vocabulary() -> tuple:
    import time as _time

    ts, words = _vocab_cache
    now = _time.monotonic()
    # `is not None`, not truthiness: an empty catalogue is a legitimate answer
    # and must be cached too, or every zero-result search re-reads the whole
    # collection while the shelf is empty.
    if words is not None and ts and now - ts < _VOCAB_TTL:
        return words

    docs = await db.books.find(
        {}, {"_id": 0, "title": 1, "subtitle": 1, "author": 1, "subject": 1}
    ).to_list(None)
    fresh = set()
    for d in docs:
        blob = " ".join(str(d.get(f) or "") for f in ("title", "subtitle", "author", "subject"))
        for w in re.split(r"[^0-9A-Za-z]+", blob.lower()):
            # Two-character words carry no signal and make every correction
            # ambiguous — "of" is within one edit of "on", "or", "if".
            # Pure numbers are excluded as well: the catalogue is full of years
            # (1988, 2013, 2023) and without this an ISBN fragment or a numeric
            # query gets "corrected" into an unrelated year.
            if len(w) > 2 and not w.isdigit():
                fresh.add(w)

    ordered = tuple(sorted(fresh))
    globals()["_vocab_cache"] = (now, ordered)
    return ordered


def _edit_distance(a: str, b: str, max_d: int) -> int:
    """Levenshtein, abandoned once it provably exceeds max_d."""
    if a == b:
        return 0
    if abs(len(a) - len(b)) > max_d:
        return max_d + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        best = i
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
            best = min(best, cur[j])
        if best > max_d:
            return max_d + 1
        prev = cur
    return prev[-1]


def _budget(word: str) -> int:
    """How wrong a word may be before we stop guessing.

    MUST match `budget` in frontend/src/lib/fuzzy.js exactly:
        w.length <= 4 ? 0 : w.length <= 7 ? 1 : 2

    An earlier, looser version of this (1 edit at length 4, 2 at length 6) was
    measurably worse, not just inconsistent. On the real catalogue it turned
    "cost" into "post" and "cooking" into "working" — a shopper searching for a
    subject we simply do not publish got a shelf of unrelated law books under a
    notice claiming they were the closest titles. Short words are short: one
    edit is usually a different word, not a typo.
    """
    n = len(word)
    if n <= 4:
        return 0
    if n <= 7:
        return 1
    return 2


# Longest query we will attempt to correct.
#
# This is a CPU bound, not a UX one. The distance scan is pure Python with no
# await in it, so it blocks the event loop — and Render runs a single uvicorn
# worker that also serves checkout and the Razorpay webhook. Nonsense input is
# the worst case AND the common case for bots, because the early exit never
# fires: 2000 junk words measured at ~3s of solid CPU, which is a stalled
# checkout for everyone else. Nobody searching a bookshop types nine words.
_MAX_CORRECT_WORDS = 8


async def _correct_search(search: str) -> Optional[str]:
    """Nearest in-catalogue spelling of `search`, or None if nothing is close.

    Deliberately mirrors didYouMean() in frontend/src/lib/fuzzy.js — same
    length-scaled edit budget — so a typo cannot correct one way in the browser
    and another way on the server. The vocabularies still differ slightly (this
    one also reads subtitle and subject), so treat that as "the same rules over
    a slightly wider dictionary" rather than a guarantee of identical output.
    """
    words = [w for w in re.split(r"[^0-9A-Za-z]+", (search or "").lower()) if w]
    if not words or len(words) > _MAX_CORRECT_WORDS:
        return None

    vocab = await _catalogue_vocabulary()
    if not vocab:
        return None

    corrected: List[str] = []
    changed = False
    vocab_set = set(vocab)
    for w in words:
        # Digits are never corrected — an ISBN fragment or a year must be taken
        # literally, not nudged toward a nearby number.
        if w in vocab_set or len(w) <= 2 or w.isdigit():
            corrected.append(w)
            continue
        allow = _budget(w)
        best, best_d = None, allow + 1
        if allow:
            # Full scan, no early exit. Stopping at the first distance-1 hit
            # made the result depend on iteration order; even over a sorted
            # vocabulary it would return the alphabetically-first near match
            # rather than the closest one. The vocabulary is under a thousand
            # words and this only runs when a search found nothing.
            for v in vocab:
                d = _edit_distance(w, v, allow)
                if d < best_d:
                    best_d, best = d, v
            # THE LAST WORD MAY BE HALF-TYPED. "sexual harashme" was logged as
            # a zero: "harashme" is 3 edits from "harassment", over the budget
            # of 2 — but it is ONE edit from "harassme", the first 8 letters.
            # So for the final word only, and only when no whole word was
            # close, compare against each vocabulary word cut to the typed
            # length. Earlier words are finished words, and a prefix match on
            # them would turn every short word into a longer one.
            #
            # This runs server-side only; didYouMean() in fuzzy.js does not do
            # it, so the browser's own suggestions stay as they were.
            if best is None and w == words[-1] and len(w) >= 5:
                for v in vocab:
                    if len(v) <= len(w):
                        continue
                    d = _edit_distance(w, v[: len(w)], allow)
                    if d < best_d:
                        best_d, best = d, v
        if best:
            corrected.append(best)
            changed = True
        else:
            corrected.append(w)

    if not changed:
        return None
    fixed = " ".join(corrected)
    return fixed if fixed != (search or "").lower().strip() else None


async def _curated_bestseller_ids() -> List[str]:
    """Book IDs the admin curated for the home bestseller carousel.

    Reused as the bestseller filter's source so the storefront filter and the home
    carousel can never disagree about what a bestseller is.
    """
    doc = await db.settings.find_one({"key": "home_bestsellers"}, {"_id": 0, "value": 1})
    value = (doc or {}).get("value") or []
    return [str(x) for x in value if x]


@api_router.get("/books", response_model=List[Book])
async def list_books(
    response: Response,
    category: Optional[str] = None,
    subject: Optional[str] = None,
    search: Optional[str] = None,
    bestseller: Optional[bool] = None,
    new_release: Optional[bool] = None,
    pod: Optional[bool] = None,
    ebook: Optional[bool] = None,
    min_price: Optional[float] = None,
    max_price: Optional[float] = None,
    sort: Optional[str] = Query("featured", description="featured | price_asc | price_desc | title | rating_desc | newest"),
    limit: int = 60,
    skip: int = 0,
    # Admin screens (Books, Inventory, Packs, Hampers) must see EVERY format
    # as its own row — a Hardback hidden from Admin → Books could never be
    # edited. Not a secret: each format has its own public page anyway.
    all_formats: bool = False,
):
    # Clauses are collected and combined with $and, because several of them below
    # are themselves $or expressions (search, bestseller, new_release). Assigning
    # query["$or"] more than once would silently drop all but the last.
    query: dict = dict(NOT_A_HAMPER)
    # A pack switched off in Admin → Packs must leave the bookstore and search.
    # Books carry no `enabled` field, and $ne False matches a missing field, so
    # every existing title is unaffected.
    query["enabled"] = {"$ne": False}
    # One card per title: a Hardback sold beside a Paperback is listed once,
    # through its primary format (book_formats.LISTED / attach).
    if not all_formats:
        query.update(LISTED)
    clauses: List[dict] = []
    if category:
        # `professional` was retired when Law and Tax became categories of their
        # own, but it is still out there: on the homepage imprint tile, in the
        # footer, in the chatbot's link vocabulary, and in whatever anyone has
        # bookmarked or published. Resolving it to both halves means every one of
        # those keeps returning the books it always did, instead of an empty
        # shelf with a 200 and no clue what went wrong.
        if category == RETIRED_CATEGORY:
            query["category"] = {"$in": list(PROFESSIONAL_SPLIT.values())}
        elif category == POD_CATEGORY:
            clauses.append(dict(POD_SHELF))
        else:
            query["category"] = category
    if subject:
        query["subject"] = subject

    if bestseller is not None:
        if bestseller:
            # No title in the catalogue carries an explicit `bestseller` flag, so a
            # literal match returns an empty shelf. Fall back to the list the admin
            # already curates for the home carousel — real editorial intent rather
            # than an invented flag. An explicit flag, once set, still counts.
            ids = await _curated_bestseller_ids()
            clauses.append(
                {"$or": [{"bestseller": True}, {"id": {"$in": ids}}]}
                if ids
                else {"bestseller": True}
            )
        else:
            query["bestseller"] = False

    if ebook is not None:
        # The presence of a LINK, not the has_ebook flag.
        #
        # has_ebook means "a PDF is attached to this record here" and drives the
        # gated download. ebook_url is the link out to the eReader, and that is
        # what somebody browsing for eBooks actually wants. Conflating the two
        # would list titles with nowhere to go and hide titles that are there.
        has_link = {"ebook_url": {"$nin": [None, ""]}}
        clauses.append(has_link if ebook else {"$nor": [has_link]})

    if pod:
        # Bookstore → "Print on Demand" tab: ticked, no stock, not a pre-order.
        clauses.append(dict(POD_SHELF))

    if new_release is not None:
        if new_release:
            # Same problem, better answer: we know the real publication order, so
            # "new releases" means the most recently published titles rather than a
            # flag nobody maintains.
            clauses.append(_new_release_clause())
        else:
            query["new_release"] = False

    price_q = {}
    if min_price is not None:
        price_q["$gte"] = min_price
    if max_price is not None:
        price_q["$lte"] = max_price
    if price_q:
        query["price"] = price_q

    if search:
        clauses.extend(_alias_aware_clauses(search))

    if clauses:
        query["$and"] = clauses

    # `_rank` is the publisher's release order (1 = most recent). Books without a
    # rank fall to the end rather than jumping to the front on an ascending sort.
    sort_map = {
        "price_asc": [("price", 1)],
        "price_desc": [("price", -1)],
        "title": [("title", 1)],
        "rating_desc": [("rating", -1)],
        "newest": [("_rank", 1)],
        "new_arrivals": [("_rank", 1)],
        "featured": [("bestseller", -1), ("_rank", 1), ("rating", -1)],
    }
    chosen = sort_map.get(sort, sort_map["featured"])
    # In-stock books always rank above out-of-stock ones, then the chosen sort
    # applies within each group. Works across every category and sort option,
    # and stays correct across skip/limit pagination (infinite scroll).
    sort_stage = {"_in_stock": -1}
    for field, direction in chosen:
        sort_stage[field] = direction
    # "View all" from Hot Off the Press lands here with the default sort; it
    # must show the homepage row's order (pre-orders first, newest added
    # first — see hot_press.py), not in-stock-first, which would sink every
    # pre-order to the bottom. That order is computed in Python from the
    # ObjectId, so the whole (small: tick + top 24 + pre-orders) set is
    # fetched and the page sliced afterwards; pagination stays correct.
    hot = bool(new_release) and sort in (None, "featured")
    fetch_n = HOT_FETCH_CAP if hot else limit
    pipeline = [
        {"$match": query},
        {
            "$addFields": {
                "_in_stock": {"$cond": [{"$gt": [{"$ifNull": ["$stock", 0]}, 0]}, 1, 0]},
                "_rank": {"$ifNull": ["$release_rank", 10**6]},
            }
        },
        {"$sort": sort_stage},
        {"$skip": skip},
        {"$limit": limit},
        {"$project": {"_id": 0, "_in_stock": 0, "_rank": 0}},
    ]
    if hot:
        pipeline = pipeline[:2] + [{"$limit": HOT_FETCH_CAP}, {"$project": {"_in_stock": 0, "_rank": 0}}]
    docs = await db.books.aggregate(pipeline).to_list(fetch_n)

    # Nothing matched a search term — try the nearest in-catalogue spelling
    # before giving up, and report what we changed in a response header so the
    # storefront can explain itself.
    #
    # EVERY PAGE, NOT JUST THE FIRST. This was originally gated on `skip == 0`,
    # on the reasoning that page two would already carry the corrected term.
    # It does not: the storefront deliberately leaves the URL showing what the
    # visitor typed, so infinite scroll re-sends the ORIGINAL misspelling with
    # skip=24. The server then declined to correct, returned nothing, and the
    # page concluded it had reached the end — a corrected search matching 33
    # titles showed 24 and said "that's everything". Correction is idempotent
    # and the vocabulary is cached, so simply doing it on every page is both
    # cheaper to reason about and correct.
    # A LEARNED fix comes first (search_learning.py): a search the team has
    # approved an answer for — "civil and judicial services english" → our
    # Compulsory English — or an obvious one checked by the rules. Only when
    # the literal search found nothing; never overrides real results. Only the
    # approved book ids are used; the note is written by our code.
    if search and not docs:
        try:
            import search_learning
            rw = await search_learning.lookup(search)
        except Exception:  # noqa: BLE001 — a learning hiccup must never break search
            rw = None
        if rw:
            rw_clauses = [c for c in clauses if c not in _alias_aware_clauses(search)]
            rw_clauses.append({"id": {"$in": rw["book_ids"]}})
            rw_query = dict(query)
            rw_query["$and"] = rw_clauses
            docs = await db.books.aggregate([{"$match": rw_query}] + pipeline[1:]).to_list(fetch_n)
            if docs:
                from urllib.parse import quote
                response.headers["X-Search-Note"] = quote(rw["note"])
                response.headers["X-Search-Rewrite"] = rw["id"]
                if skip == 0:
                    await search_learning.count_hit(rw["id"])

    if search and not docs:
        fixed = await _correct_search(search)
        if fixed:
            # Both sides through the SAME builder as the first attempt, or the
            # diff below removes nothing and the original search stays AND-ed
            # onto the corrected one — which can only ever return zero.
            retry_clauses = [c for c in clauses if c not in _alias_aware_clauses(search)]
            retry_clauses.extend(_alias_aware_clauses(fixed))
            retry_query = dict(query)
            if retry_clauses:
                retry_query["$and"] = retry_clauses
            else:
                retry_query.pop("$and", None)
            retry_pipeline = [{"$match": retry_query}] + pipeline[1:]
            docs = await db.books.aggregate(retry_pipeline).to_list(fetch_n)
            if docs:
                response.headers["X-Search-Corrected-To"] = fixed

        if not docs:
            reduced = await _drop_dead_words(query, clauses, search, fixed)
            if reduced:
                red_clauses = [c for c in clauses if c not in _alias_aware_clauses(search)]
                red_clauses.extend(_alias_aware_clauses(reduced))
                red_query = dict(query)
                if red_clauses:
                    red_query["$and"] = red_clauses
                else:
                    red_query.pop("$and", None)
                docs = await db.books.aggregate(
                    [{"$match": red_query}] + pipeline[1:]
                ).to_list(fetch_n)
                if docs:
                    # Same header as a spelling fix, so the storefront says
                    # "Showing results for …" and the visitor can see which
                    # word was set aside rather than being silently overruled.
                    response.headers["X-Search-Corrected-To"] = reduced

    if hot:
        docs = hot_order(docs, _preorder_active)[skip:skip + limit]
        for d in docs:
            d.pop("_id", None)
    return await attach_formats([_decorate_book(d) for d in docs])


async def _drop_dead_words(
    query: dict, clauses: List[dict], search: str, fixed: Optional[str]
) -> Optional[str]:
    """The query minus the words that match nothing on their own, or None.

    WHY: every word is AND-ed, so ONE unmatched word empties the shelf even when
    the rest names the book exactly. Logged zeros: "applied psychology by
    smarak swin" (the book is Applied Psychology, Smarak Swain — "swin" is 4
    letters, below the spelling-correction floor) and "harpreet cair" (Harpreet
    Kaur). Neither is a typo the corrector may fix: the 4-letter floor exists
    because loosening it turned "cost" into "post". Dropping the dead word is
    safer than guessing what it meant.

    Guarded so it cannot turn a real gap into noise:
      * runs only when everything else — including correction — found nothing;
      * a word is dead only if it matches NO book by itself (within any
        category/price filters already applied);
      * at least one live word of 3+ letters must remain, and at least one word
        must actually be dead — "ufgc ney", where nothing is alive, stays a
        zero, which is the honest answer;
      * starts from the corrected spelling when there is one, so a fixed
        "smarak" is kept and only "swin" goes.
    One count per word, capped by _MAX_CORRECT_WORDS, on a ~200-document
    collection, and only on the zero-result path.
    """
    base_text = fixed or search
    words = [w for w in re.split(r"\s+", _strip_edition(base_text).strip()) if w]
    if len(words) < 2 or len(words) > _MAX_CORRECT_WORDS:
        return None
    base_clauses = [c for c in clauses if c not in _alias_aware_clauses(search)]
    live, dead = [], []
    for w in words:
        wc = _search_clauses(w)
        if not wc:
            continue
        q = dict(query)
        q["$and"] = base_clauses + wc
        if await db.books.count_documents(q, limit=1):
            live.append(w)
        else:
            dead.append(w)
    if not dead or not any(len(re.sub(r"[^0-9A-Za-z]", "", w)) >= 3 for w in live):
        return None
    return " ".join(live)


# A hamper lives in db.books so it can be sold, but it is not a book and must
# not turn up in the bookstore grid, the homepage rows, category counts or
# search. Every listing query is filtered through this; the hamper's own pages
# ask for it explicitly. Written as $ne so the ~200 existing documents, which
# have no product_type at all, still count as books.
NOT_A_HAMPER = {"product_type": {"$ne": "hamper"}}

# Most books the Hot Off the Press set can hold (tick + top 24 + pre-orders);
# a guard, not a page size.
HOT_FETCH_CAP = 500


@api_router.get("/books/featured", response_model=List[Book])
async def featured_books(limit: int = 8):
    cursor = db.books.find({**NOT_A_HAMPER, **LISTED, "bestseller": True}, {"_id": 0}).limit(limit)
    docs = await cursor.to_list(limit)
    return await attach_formats([_decorate_book(d) for d in docs])


@api_router.get("/books/new-releases", response_model=List[Book])
async def new_release_books(limit: int = 8, skip: int = 0):
    """Newest titles for the homepage "Hot Off the Press" row.

    Previously this matched `new_release: True` literally. No title in the
    catalogue carries that flag, so the endpoint returned an empty list and the
    homepage row silently backfilled with arbitrary books — while its own
    "View all" link (/books?new_release=true) used the release_rank logic and
    showed a completely different set. Both now agree: explicit flag OR the
    most recently published titles, ordered newest first.
    """
    # Order (Oct 2026): live pre-orders first, then everything else, each
    # newest-ADDED first — hot_press.py has the rule and why. `_id` is kept
    # for that and removed before the response. `enabled` matches /books: a
    # pack switched off in Admin left the store but stayed in this row.
    docs = await db.books.find(
        {**NOT_A_HAMPER, **LISTED, "enabled": {"$ne": False}, **_new_release_clause()}
    ).to_list(HOT_FETCH_CAP)
    # skip (Dec 2026): the homepage row loads 12 at a time as the visitor scrolls.
    start = max(0, min(skip, HOT_FETCH_CAP))
    docs = hot_order(docs, _preorder_active)[start:start + max(0, min(limit, 60))]
    for d in docs:
        d.pop("_id", None)
    return await attach_formats([_decorate_book(d) for d in docs])


@api_router.get("/books/bestsellers", response_model=List[Book])
async def bestseller_books(limit: int = 12, days: int = 90):
    """Real bestsellers ranked by units actually sold (paid orders in the last `days`).
    Admin curation is layered on top: any `home_bestsellers` ids are pinned to the front
    and `home_bestsellers_excluded` ids are removed. Falls back to bestseller-flagged /
    new / top-rated titles for cold start so the row is never empty."""
    sdocs = await db.settings.find(
        {"key": {"$in": ["home_bestsellers", "home_bestsellers_excluded"]}}, {"_id": 0}
    ).to_list(10)
    smap = {d["key"]: d["value"] for d in sdocs}
    pinned = smap.get("home_bestsellers") or []
    excluded = set(smap.get("home_bestsellers_excluded") or [])

    # Sales ranking from paid orders within the window.
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    ranked_ids = []
    try:
        agg = await db.orders.aggregate([
            {"$match": {"payment_status": "paid", "created_at": {"$gte": since}}},
            {"$unwind": "$items"},
            {"$group": {"_id": "$items.book_id", "units": {"$sum": "$items.quantity"}}},
            {"$sort": {"units": -1}},
            {"$limit": 60},
        ]).to_list(60)
        ranked_ids = [a["_id"] for a in agg if a.get("_id")]
    except Exception:  # noqa: BLE001
        ranked_ids = []

    ordered, seen = [], set()
    for bid in list(pinned) + ranked_ids:
        if bid and bid not in seen and bid not in excluded:
            seen.add(bid)
            ordered.append(bid)

    # Cold-start / top-up fallback.
    if len(ordered) < limit:
        fillers = await db.books.find(
            {**NOT_A_HAMPER, **LISTED, "id": {"$nin": list(seen | excluded)}}, {"_id": 0, "id": 1}
        ).sort([("bestseller", -1), ("new_release", -1), ("rating", -1)]).limit(limit * 3).to_list(limit * 3)
        for f in fillers:
            if len(ordered) >= limit:
                break
            if f["id"] not in seen and f["id"] not in excluded:
                seen.add(f["id"])
                ordered.append(f["id"])

    ordered = ordered[:limit]
    docs = await db.books.find(
        {**NOT_A_HAMPER, "id": {"$in": ordered}}, {"_id": 0}
    ).to_list(len(ordered) or 1)
    by_id = {d["id"]: d for d in docs}
    # Sales of a Hardback are sales of the title: a ranked secondary format
    # is shown as the title's listed card, once (book_formats.to_primaries).
    docs = await to_primary_formats([by_id[i] for i in ordered if i in by_id])
    return await attach_formats([_decorate_book(d) for d in docs if d["id"] not in excluded])


@api_router.get("/books/{book_id}", response_model=Book)
async def get_book(book_id: str):
    book = await db.books.find_one({"id": book_id}, {"_id": 0})
    # A disabled pack is withdrawn: its page must not be reachable by old link.
    if not book or (book.get("product_type") == "pack" and book.get("enabled") is False):
        raise HTTPException(status_code=404, detail="Book not found")
    return (await attach_formats([_decorate_book(book)]))[0]


@api_router.post("/newsletter", response_model=NewsletterResponse)
async def newsletter_signup(payload: NewsletterSignup, request: Request):
    from antispam import screen, record_rejection, normalise_email

    reason = await screen(
        request,
        kind="newsletter",
        email=payload.email,
        honeypot=payload.website,
        form_ms=payload.form_ms,
        ip_limit=6,
        email_limit=2,
    )
    if reason:
        await record_rejection("newsletter", reason, request, payload.model_dump())
        if reason.startswith("rate"):
            raise HTTPException(status_code=429, detail="Too many attempts. Please try again later.")
        # Looks like success, stores nothing, emails nobody.
        return NewsletterResponse(
            id="", email=payload.email, created_at=datetime.now(timezone.utc).isoformat()
        )

    # One mailbox, one subscription.
    #
    # Matching the address as typed let ly.ri.c.l.a.ng.le.y.1.3@gmail.com and
    # lyriclangley13@gmail.com both subscribe — Gmail delivers them to the same
    # place. Every welcome email to a duplicate is a send against a real inbox
    # that did not ask twice, and the reputation cost lands on the receipts
    # customers actually need.
    norm = normalise_email(payload.email)
    existing = await db.newsletter.find_one(
        {"$or": [{"email": payload.email}, {"email_normalised": norm}]}, {"_id": 0}
    )
    if existing:
        return NewsletterResponse(**existing)
    doc = {
        "id": str(uuid.uuid4()),
        "email": payload.email,
        "email_normalised": norm,
        "source": payload.source or "newsletter",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    await db.newsletter.insert_one({**doc})

    # Marketing contact (double opt-in when switched on in Admin → Marketing).
    try:
        from marketing import on_newsletter
        await on_newsletter(payload.email, doc["source"])
    except Exception:  # noqa: BLE001
        logging.getLogger(__name__).exception("Marketing hook failed for %s", payload.email)

    # Best-effort welcome email (never blocks signup if email fails)
    try:
        from emailer import send_waitlist_welcome
        await send_waitlist_welcome(payload.email, doc["source"])
    except Exception:  # noqa: BLE001
        logging.getLogger(__name__).exception("Welcome email failed for %s", payload.email)

    return NewsletterResponse(**doc)


@api_router.post("/contact", response_model=ContactResponse)
async def contact_submit(payload: ContactMessage, request: Request):
    from antispam import screen, record_rejection

    reason = await screen(
        request,
        kind="contact",
        email=payload.email,
        name=payload.name,
        honeypot=payload.website,
        form_ms=payload.form_ms,
        ip_limit=4,
        email_limit=3,
    )
    if reason:
        await record_rejection("contact", reason, request, payload.model_dump())
        if reason.startswith("rate"):
            raise HTTPException(status_code=429, detail="Too many attempts. Please try again later.")
        # No row, no admin alert, no acknowledgement — and a 200 the bot believes.
        return ContactResponse(
            id="",
            name=payload.name,
            email=payload.email,
            subject=payload.subject,
            created_at=datetime.now(timezone.utc).isoformat(),
        )

    doc = {
        "id": str(uuid.uuid4()),
        "name": payload.name,
        "email": payload.email,
        "subject": payload.subject,
        "message": payload.message,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    await db.contact_messages.insert_one({**doc})
    try:
        from emailer import send_contact_admin_alert, send_publishing_enquiry_reply

        await send_contact_admin_alert(doc)
        # The ONLY automatic reply a contact message gets: the proposal-form
        # email, and only when "Manuscript Submission" was chosen in the subject
        # dropdown. Every other subject gets no automatic email at all (the
        # internal alert above still goes) — editorial decision, 2026-09-28.
        if (doc.get("subject") or "").strip().lower() == "manuscript submission":
            if await send_publishing_enquiry_reply(doc.get("email")):
                await db.contact_messages.update_one(
                    {"id": doc["id"]},
                    {"$set": {"proposal_sent_at": datetime.now(timezone.utc).isoformat(),
                              "proposal_sent_by": "auto"}},
                )
        else:
            # Every other subject: a short, signed "we've got your message"
            # (Oct 2026 — customer service with a personal touch; this reverses
            # the 2026-09-28 no-auto-reply rule). Switchable without a deploy in
            # Admin → Email Manager → "We've received your message".
            from emailer import send_contact_ack
            await send_contact_ack(doc)
    except Exception:  # noqa: BLE001
        logger.exception("contact email failed for %s", doc.get("email"))
    return ContactResponse(
        id=doc["id"],
        name=doc["name"],
        email=doc["email"],
        subject=doc["subject"],
        created_at=doc["created_at"],
    )


SETTINGS_DEFAULTS = {
    "tax_percent": 5,
    "free_ship_threshold": 1500,
    "ship_flat": 60,
    "pdp_shipping": "Free shipping on orders over \u20b91,500",
    "pdp_delivery": "3\u20137 business days",
    "binding_options": ["Hardcover", "Softcover"],
    "size_options": ["Demi", "Royal", "Crown"],
}


async def _get_settings() -> dict:
    docs = await db.settings.find({}, {"_id": 0}).to_list(200)
    return {**SETTINGS_DEFAULTS, **{d["key"]: d["value"] for d in docs}}


def _variant_price(bdoc: dict, binding, size) -> float:
    base = float(bdoc.get("price", 0) or 0)
    if not (binding or size):
        return base
    for v in (bdoc.get("variants") or []):
        if v.get("binding") == binding and v.get("size") == size and v.get("price") not in (None, ""):
            return float(v["price"])
    return base


PREORDER_MAX_QTY = 10  # same per-order cap as the cart (CartContext.jsx)


def _preorder_active(bdoc: dict) -> bool:
    """Server copy of frontend/src/lib/preorder.js `preorderState().active`.

    Flag AND a future launch date, read by launch_time.parse_launch_at — the
    same rule the browser uses, so the two sides flip from pre-order to
    ordinary title at the same moment. (Until Oct 2026 a time typed in Admin
    was read as UTC here but as local time in the browser: 5½ hours apart.)
    """
    if not bdoc.get("coming_soon"):
        return False
    at = parse_launch_at(bdoc.get("launch_at"))
    return bool(at) and at > datetime.now(timezone.utc)


def _checkout_consents(payload: "OrderCreate", at: str) -> dict:
    """What the buyer agreed to with this order, provably (stored on the order
    document only — the Order response model does not carry it)."""
    from legal_defaults import POLICY_VERSION
    base = {"given": True, "at": at, "policy_version": POLICY_VERSION}
    rec = {"terms_privacy_shipping": {**base, "source": "checkout" if payload.consent_terms
                                      else "checkout (older page; tick enforced in the browser)"}}
    if payload.email_marketing_optin:
        rec["email_marketing"] = {**base, "source": "checkout"}
    if payload.wa_optin:
        rec["whatsapp_order_updates"] = {**base, "source": "checkout"}
    if payload.wa_marketing_optin:
        rec["whatsapp_marketing"] = {**base, "source": "checkout"}
    return rec


@api_router.post("/orders", response_model=Order)
async def create_order(payload: OrderCreate, request: Request, user: Optional[dict] = Depends(get_current_user_optional)):
    # No account needed to buy (31 Dec 2026). A guest is held to a number of
    # orders an hour per connection: each one writes a row and may email somebody.
    if not user:
        from antispam import _too_many, client_ip
        ip = client_ip(request)
        if ip and await _too_many(f"ip:{ip}", "guest_order", 20, 3600):
            raise HTTPException(status_code=429, detail="Too many orders from this connection. Please try again in an hour, or write to info@oakbridge.in.")
    # Fallback verification gate: a signed-in but unverified account must verify
    # (email/phone OTP) before placing an order. Browsing stays fully open.
    if user and not user.get("email_verified"):
        raise HTTPException(
            status_code=403,
            detail="Please verify your account (check for your verification code) before placing an order.",
        )
    if not payload.items:
        raise HTTPException(status_code=400, detail="Cart is empty")
    if payload.consent_terms is False:
        raise HTTPException(status_code=400, detail="Please tick the box to agree to the Terms, Privacy Policy and Shipping Policy.")

    # Load authoritative book data and guard availability. Prices, titles and
    # covers come from the DB, never the client, so totals cannot be tampered with.
    books_by_id = {}
    shortages = []
    for it in payload.items:
        if it.quantity <= 0:
            raise HTTPException(status_code=400, detail="Invalid quantity")
        bdoc = await db.books.find_one(
            {"id": it.book_id},
            {"_id": 0, "id": 1, "title": 1, "author": 1, "cover_image": 1, "price": 1, "stock": 1, "variants": 1,
             "coming_soon": 1, "launch_at": 1, "product_type": 1, "pod": 1},
        )
        if not bdoc:
            raise HTTPException(status_code=404, detail=f"Book not found: {it.book_id}")
        books_by_id[it.book_id] = bdoc
        # A live pre-order has no stock by design (locked at 0 in Admin), so it
        # is capped per order instead of by stock — otherwise every pre-order
        # was refused here as "out of stock" while the page offered to take it.
        # payments._apply_stock_decrement already skips its decrement.
        # Print on demand (pod_core.py): no stock by design, printed per order,
        # capped per order like a pre-order.
        import pod_core
        is_pre = _preorder_active(bdoc)
        if pod_core.pod_active(bdoc, preorder=is_pre):
            avail = pod_core.MAX_QTY
        else:
            avail = PREORDER_MAX_QTY if is_pre else int(bdoc.get("stock", 0) or 0)
        if it.quantity > avail:
            shortages.append({"title": bdoc.get("title", "Item"), "requested": it.quantity, "available": avail})
    if shortages:
        raise HTTPException(
            status_code=409,
            detail={"message": "Some items are out of stock or exceed available quantity.", "items": shortages},
        )

    # Rebuild line items from DB prices (ignore any client-supplied price/subtotal/total).
    server_items = []
    for it in payload.items:
        b = books_by_id[it.book_id]
        server_items.append(CartItem(
            book_id=it.book_id,
            title=b["title"],
            author=b.get("author", ""),
            cover_image=b.get("cover_image", ""),
            price=_variant_price(b, it.binding, it.size),
            quantity=it.quantity,
            # A title sold in formats: the line says which one ("Hardback"),
            # from OUR record, so the invoice and packing slip name it. Each
            # format is its own book id, so price and stock are already right.
            binding=it.binding or (b.get("format_label") if b.get("format_group") else None),
            size=it.size,
        ))
    subtotal = round(sum(i.price * i.quantity for i in server_items), 2)

    # Re-validate the coupon server-side; never trust a client-supplied discount.
    discount = 0.0
    coupon_code = None
    if payload.coupon_code:
        from features import validate_coupon, CouponValidateRequest  # local import avoids import cycle
        cres = await validate_coupon(CouponValidateRequest(code=payload.coupon_code, subtotal=subtotal))
        if cres.valid:
            discount = float(cres.discount)
            coupon_code = cres.code

    # Print on demand: the customer must have confirmed it is printed for them
    # (no cancellation / return unless damaged), and the whole order then
    # ships together in 5–7 working days.
    import pod_core
    pod_items = [i.book_id for i in server_items
                 if pod_core.pod_active(books_by_id[i.book_id], preorder=_preorder_active(books_by_id[i.book_id]))]
    dispatch_from = dispatch_to = None
    if pod_items:
        if not payload.pod_ack:
            raise HTTPException(status_code=400, detail="Please confirm the print-on-demand note at checkout: the book is "
                                                        "printed for you and can't be cancelled or returned unless damaged.")
        from pod import window_now
        dispatch_from, dispatch_to = await window_now()

    # Festive promotion (Admin → Coupons & Promotions): the better of it and
    # the coupon, never both — decided here, whatever the browser showed.
    promo_id = promo_label = None
    from promotions import live_promotion
    import promotions_core as pcore
    promo = await live_promotion()
    if promo:
        eligible = pcore.eligible_subtotal([
            {"price": i.price, "quantity": i.quantity, "product_type": books_by_id[i.book_id].get("product_type"),
             "preorder": _preorder_active(books_by_id[i.book_id])} for i in server_items])
        promo_off = pcore.discount(promo, eligible, subtotal)
        if pcore.choose(promo_off, discount) == "promo":
            discount, coupon_code = promo_off, None
            promo_id, promo_label = promo["id"], promo["label"]

    settings = await _get_settings()
    tax_pct = float(settings.get("tax_percent", 0) or 0)
    free_thr = float(settings.get("free_ship_threshold", 1500) or 0)
    ship_flat = float(settings.get("ship_flat", 60) or 0)
    discounted = max(0.0, subtotal - discount)
    shipping = 0.0 if discounted <= 0 else (0.0 if discounted > free_thr else ship_flat)
    tax = float(round(discounted * tax_pct / 100.0))
    total = round(discounted + shipping + tax, 2)

    order_number = "OAK-" + datetime.now(timezone.utc).strftime("%y%m%d") + "-" + uuid.uuid4().hex[:6].upper()
    order = Order(
        order_number=order_number,
        user_id=(user or {}).get("id"),
        full_name=payload.full_name,
        email=payload.email if user else str(payload.email).lower(),   # a guest's is matched to an account later
        phone=payload.phone,
        address_line1=payload.address_line1,
        address_line2=payload.address_line2 or "",
        city=payload.city,
        state=payload.state,
        pincode=payload.pincode,
        items=server_items,
        subtotal=subtotal,
        shipping=shipping,
        tax=tax,
        total=total,
        coupon_code=coupon_code,
        discount=discount,
        promo_id=promo_id,
        promo_label=promo_label,
        pod=bool(pod_items),
        pod_items=pod_items,
        dispatch_from=dispatch_from,
        dispatch_to=dispatch_to,
        notes=payload.notes or "",
        # Only carried when the box actually goes somewhere else. Storing a
        # half-filled delivery address on every ordinary order would leave the
        # packing slip guessing which of two addresses it should trust.
        deliver_elsewhere=bool(payload.deliver_elsewhere and (payload.delivery_address_line1 or "").strip()),
        delivery_name=(payload.delivery_name or "").strip(),
        delivery_phone=(payload.delivery_phone or "").strip(),
        delivery_address_line1=(payload.delivery_address_line1 or "").strip(),
        delivery_address_line2=(payload.delivery_address_line2 or "").strip(),
        delivery_city=(payload.delivery_city or "").strip(),
        delivery_state=(payload.delivery_state or "").strip(),
        delivery_pincode=(payload.delivery_pincode or "").strip(),
        gift_message=(payload.gift_message or "").strip()[:200],
        gift_recipient=(payload.gift_recipient or "").strip()[:120],
        wa_optin=bool(payload.wa_optin),
        email_marketing_optin=bool(payload.email_marketing_optin),
        # Trusted only as far as it is useful: keys we know, values clipped.
        # This arrives from the browser, so it is somebody's input, not a fact.
        attribution={
            k: str(v)[:200]
            for k, v in (payload.attribution or {}).items()
            if k in _ATTRIBUTION_KEYS and v
        },
        created_at=datetime.now(timezone.utc).isoformat(),
    )
    doc = order.model_dump()
    doc["consents"] = _checkout_consents(payload, doc["created_at"])
    await db.orders.insert_one({**doc})
    if user and payload.wa_marketing_optin:
        await db.users.update_one({"id": user["id"]}, {"$set": {
            "wa_marketing_optin": True, "wa_marketing_optin_at": datetime.now(timezone.utc).isoformat(),
            "phone": (payload.phone or "").strip()}})
    if user:
        await db.carts.update_one(
            {"user_id": user["id"]},
            {"$set": {"items": [], "updated_at": datetime.now(timezone.utc).isoformat(), "reminders_sent": []}},
            upsert=True,
        )
    return order


@api_router.get("/orders/{order_id}", response_model=Order)
async def get_order(order_id: str):
    """The confirmation page. It holds a name, address and phone, and answers
    without a sign-in, so ONLY the long random id opens it. The order number did
    too until 31 Dec 2026: six characters after the date, short enough to guess."""
    order = await db.orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return order


app.include_router(api_router)
app.include_router(auth_router)
app.include_router(extras_router)
app.include_router(admin_router)
app.include_router(features_public_router)
app.include_router(features_customer_router)
from payments import payments_router, webhooks_router, payment_tasks_router  # noqa: E402
app.include_router(payments_router, prefix="/api")
app.include_router(webhooks_router, prefix="/api")
# POST /api/tasks/payment-reconcile — hourly cron target, x-task-token protected.
app.include_router(payment_tasks_router, prefix="/api")
app.include_router(features_admin_router)
app.include_router(features_tasks_router)
app.include_router(hampers_public_router)
app.include_router(hampers_admin_router)
app.include_router(packs_public_router)
app.include_router(packs_admin_router)
from inventory_sync import inventory_router  # noqa: E402
# BEFORE wh_router: its own routes are under /api/warehouse/marketplace/… and
# must not be swallowed by a /api/warehouse/{something}/{action} pattern.
from orders_cleanup import router as orders_cleanup_router  # noqa: E402  (bulk delete unpaid / archive orders) — before admin routes with /orders/{id}
app.include_router(orders_cleanup_router)
from search_learning import admin_router as search_learning_admin_router, public_router as search_learning_public_router  # noqa: E402  (search that learns)
app.include_router(search_learning_admin_router)
from book_formats import admin_router as book_formats_admin_router  # noqa: E402  (Paperback / Hardback formats)
app.include_router(book_formats_admin_router)
app.include_router(search_learning_public_router)
from warehouse_marketplace import router as wh_marketplace_router, admin_router as wh_marketplace_admin_router  # noqa: E402  (Amazon / Flipkart daily sheet)
app.include_router(wh_marketplace_router)
app.include_router(wh_marketplace_admin_router)
from warehouse_shortship import router as wh_owed_router, admin_router as wh_owed_admin_router  # noqa: E402  (short shipments: still to send)
app.include_router(wh_owed_router)
app.include_router(wh_owed_admin_router)
from warehouse_undeliver import router as wh_undeliver_router  # noqa: E402  (shipped carton came back undelivered)
app.include_router(wh_undeliver_router)
from warehouse_match import router as wh_match_router  # noqa: E402  (website stock back in step with the warehouse count)
app.include_router(wh_match_router)
from warehouse_cycle import router as wh_cycle_router  # noqa: E402  (count today + reprint soon)
app.include_router(wh_cycle_router)
from warehouse_pages import router as wh_pages_router  # noqa: E402  (more than one page per bill / sheet)
app.include_router(wh_pages_router)
from wishlist import admin_router as wishlist_admin_router, customer_router as wishlist_router, public_router as wishlist_public_router  # noqa: E402
app.include_router(wishlist_router)
app.include_router(wishlist_public_router)
app.include_router(wishlist_admin_router)
from reviews_admin import router as reviews_admin_router  # noqa: E402  (Admin → Catalogue → Reviews)
app.include_router(reviews_admin_router)
from reading_lists import admin_router as reading_lists_admin_router, public_router as reading_lists_router  # noqa: E402
app.include_router(reading_lists_router)
app.include_router(reading_lists_admin_router)
from catalogues import admin_router as catalogues_admin_router, book_router as catalogues_book_router, public_router as catalogues_router  # noqa: E402
app.include_router(catalogues_router)
app.include_router(catalogues_admin_router)
app.include_router(catalogues_book_router)
from event_highlights import admin_router as event_highlights_admin_router, public_router as event_highlights_router  # noqa: E402
app.include_router(event_highlights_router)
app.include_router(event_highlights_admin_router)
from oos import router as oos_router  # noqa: E402
app.include_router(oos_router)
from chat_log import admin_router as asterisk_admin_router, public_router as asterisk_router  # noqa: E402
from admin_assistant import router as admin_assistant_router  # noqa: E402  (Asterisk for Admin — super admins, read-only)
app.include_router(admin_assistant_router)
from assistant_campaign import router as assistant_campaign_router  # noqa: E402  (Asterisk for Admin — create a campaign DRAFT; never sends)
app.include_router(assistant_campaign_router)
from system_health import router as system_health_router  # noqa: E402  (Admin → System health — super admins, read-only)
app.include_router(system_health_router)
from content_trash import router as content_trash_router  # noqa: E402  (page content deleted in Admin, restorable for 30 days)
app.include_router(content_trash_router)
from log_cleanup import router as log_cleanup_router  # noqa: E402  (System health → old technical logs)
app.include_router(log_cleanup_router)
from reports import router as reports_router  # noqa: E402  (Admin → Reports — super admins; daily sales + monthly reports)
app.include_router(reports_router)
from stock_alerts import router as stock_alerts_router  # noqa: E402  (low / out-of-stock emails — also registers the job)
app.include_router(stock_alerts_router)
from customer_feedback import admin_router as feedback_admin_router, public_router as feedback_public_router, wall_router as feedback_wall_router, added_router as feedback_added_router  # noqa: E402  (Admin → Users → Ask for feedback)
app.include_router(feedback_admin_router)
app.include_router(feedback_public_router)
app.include_router(feedback_wall_router)   # homepage "reader feedback" carousel (approved 4–5★)
app.include_router(feedback_added_router)   # Admin → Catalogue → Reviews → Added reviews
app.include_router(asterisk_router)
app.include_router(asterisk_admin_router)
from chat_insights import router as chat_insights_router  # noqa: E402  (Asterisk chats → Insights: KPIs, failing topics, broken links)
app.include_router(chat_insights_router)
from chat_learn import router as chat_learn_router  # noqa: E402  (Asterisk AI → Learning: answers the team approved)
app.include_router(chat_learn_router)
from admin_notifications import router as admin_notifications_router  # noqa: E402  (the admin bell — staff, per-section)
app.include_router(admin_notifications_router)
from notify_config import router as notify_config_router  # noqa: E402  (Admin → Settings → Enquiry emails — super admins)
app.include_router(notify_config_router)
from workshops import public_router as workshops_public_router, admin_router as workshops_admin_router  # noqa: E402  (/academy workshop bookings — hidden until a super admin publishes)
app.include_router(workshops_public_router)
app.include_router(workshops_admin_router)
from workshop_ebooks import router as workshop_ebooks_router  # noqa: E402  (eBook codes issued by the eReader, one per attendee per book)
app.include_router(workshop_ebooks_router)
from academy_page import public_router as academy_page_public_router, admin_router as academy_page_admin_router  # noqa: E402  (Academy page v2 — hidden until a super admin publishes)
app.include_router(academy_page_public_router)
app.include_router(academy_page_admin_router)
from academy_insights import public_router as academy_insights_public_router, admin_router as academy_insights_admin_router  # noqa: E402  (Academy visits/clicks/leads — staff never counted)
app.include_router(academy_insights_public_router)
app.include_router(academy_insights_admin_router)
from academy_starts import public_router as academy_starts_public_router, admin_router as academy_starts_admin_router  # noqa: E402  (started registering, didn't pay)
app.include_router(academy_starts_public_router)
app.include_router(academy_starts_admin_router)
from whats_new import public_router as whats_new_public_router, admin_router as whats_new_admin_router  # noqa: E402  (homepage "What's new" cards above the hero)
app.include_router(whats_new_public_router)
app.include_router(whats_new_admin_router)
from warehouse import wh_router, wh_admin_router  # noqa: E402
app.include_router(inventory_router)
app.include_router(wh_router)
app.include_router(wh_admin_router)
from courier_runs import admin_router as courier_runs_admin_router, phone_router as courier_runs_phone_router  # noqa: E402
app.include_router(courier_runs_admin_router)
app.include_router(courier_runs_phone_router)
from interakt import admin_router as interakt_admin_router, webhook_router as interakt_webhook_router  # noqa: E402
app.include_router(interakt_webhook_router)
app.include_router(interakt_admin_router)
from marketing import (admin_router as marketing_admin_router, public_router as marketing_public_router,  # noqa: E402
                       tasks_router as marketing_tasks_router)
app.include_router(marketing_public_router)
# BEFORE marketing_admin_router: its catch-all POST /campaigns/{cid}/{action}
# (pause/resume/cancel) would otherwise swallow POST /campaigns/{cid}/attachments
# and answer "Unknown action". FastAPI matches routes in registration order.
from marketing_attachments import router as marketing_attachments_router  # noqa: E402
app.include_router(marketing_attachments_router)
from marketing_people import router as marketing_people_router  # noqa: E402  (who got which email, and when)
app.include_router(marketing_people_router)
from book_emails import router as book_emails_router  # noqa: E402  (fortnightly book-email drafts by reader type — never sends)
app.include_router(book_emails_router)
from hrm import router as hrm_router  # noqa: E402  (HRM: /api/hrm, own access rules — see hrm.py)
app.include_router(hrm_router)
from hrm_leave import router as hrm_leave_router  # noqa: E402  (HRM release 2: leave)
app.include_router(hrm_leave_router)
from hrm_goals import router as hrm_goals_router  # noqa: E402  (HRM release 3: goals)
app.include_router(hrm_goals_router)
from hrm_lifecycle import router as hrm_lifecycle_router  # noqa: E402  (HRM release 4: hiring, onboarding, exit)
app.include_router(hrm_lifecycle_router)
import cart_reminders  # noqa: E402,F401  (registers the hourly cart-reminder job when jobs run in this process)
from hrm_appraisal import router as hrm_appraisal_router  # noqa: E402  (HRM: annual appraisal — CTC encrypted, see hr_crypto.py)
app.include_router(hrm_appraisal_router)
from hrm_separation import router as hrm_separation_router  # noqa: E402  (HRM: resignation / termination / F&F)
app.include_router(hrm_separation_router)
from hrm_recognition import router as hrm_recognition_router  # noqa: E402  (HRM: appreciation, awards, rewards)
app.include_router(hrm_recognition_router)
from hrm_profile import router as hrm_profile_router  # noqa: E402  (HRM: My profile — personal details, emergency contacts)
app.include_router(hrm_profile_router)
app.include_router(marketing_admin_router)
app.include_router(marketing_tasks_router)
from newsletter import router as newsletter_router  # noqa: E402  (also registers the nl_tick job)
app.include_router(newsletter_router)
from growth import public_router as growth_public_router, admin_router as growth_admin_router  # noqa: E402
app.include_router(growth_public_router)
app.include_router(growth_admin_router)
from email_manager_api import admin_router as email_manager_admin_router  # noqa: E402
app.include_router(email_manager_admin_router)
from ai_insights import admin_router as marketing_ai_admin_router  # noqa: E402
app.include_router(marketing_ai_admin_router)
from promotions import public_router as promotions_public_router, admin_router as promotions_admin_router  # noqa: E402
from pod import public_router as pod_public_router, admin_router as pod_admin_router  # noqa: E402
app.include_router(pod_public_router)
app.include_router(pod_admin_router)
app.include_router(promotions_public_router)
app.include_router(promotions_admin_router)

# The production domains, Vercel preview and local dev are always allowed; any
# extra origins in the CORS_ORIGINS env var (comma-separated) are merged in. This
# way the domain cutover to oakbridge.in works even if the env var isn't updated.
_BASE_CORS_ORIGINS = [
    "https://oakbridge.in",
    "https://www.oakbridge.in",
    "https://oak-bridge-v2.vercel.app",
    "http://localhost:3000",
]
_ALLOWED_ORIGINS = sorted(
    set(_BASE_CORS_ORIGINS)
    | {o.strip() for o in os.environ.get("CORS_ORIGINS", "").split(",") if o.strip()}
)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=_ALLOWED_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
    # A browser cannot READ a custom response header unless it is exposed here —
    # "*" on allow_headers governs the request side only. Without this line the
    # search-correction header is sent, arrives, and is invisible to JavaScript,
    # so the "Showing results for …" notice would silently never appear.
    #
    # Content-Disposition is on this list for the same reason, and it was
    # missing. Every admin download goes through downloadBlob(), which reads the
    # filename out of that header — and the API is a different origin from the
    # site (api.oakbridge.in vs www.oakbridge.in), so the header arrived and was
    # invisible to JavaScript. Each export therefore saved under its hardcoded
    # fallback name instead of the dated one the server chose, which is the one
    # thing the comment on downloadBlob promises: "two downloads a week apart do
    # not overwrite each other in the Downloads folder". They did.
    expose_headers=["X-Search-Corrected-To", "X-Search-Note", "X-Search-Rewrite", "Content-Disposition"],
)


# Response compression. JSON (book lists, home content, admin tables) shrinks to
# a fraction of its size; nothing compressed it before (no middleware here, and
# Render's proxy does not promise to). Level 5, not Starlette's default 9: on a
# 0.5-CPU instance the last few percent of size are not worth the CPU. Binary
# downloads are skipped — images, PDFs, e-books and .xlsx are already compressed,
# so gzipping them again only burns CPU. Bodies under 1 KB are left alone.
_NO_GZIP = re.compile(r"^/api/(files/|my/books/[^/]+/ebook|admin/job-applications/[^/]+/cv|admin/books/import-template)"
                      r"|\.(pdf|xlsx|zip|epub|jpe?g|png|webp|gif|avif)$", re.I)


class _SelectiveGZip:
    def __init__(self, app):
        from starlette.middleware.gzip import GZipMiddleware
        self.app = app
        self.gzip = GZipMiddleware(app, minimum_size=1024, compresslevel=5)

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http" and not _NO_GZIP.search(scope.get("path") or ""):
            return await self.gzip(scope, receive, send)
        return await self.app(scope, receive, send)


app.add_middleware(_SelectiveGZip)

# Public response cache (backend/cache.py). Added LAST so it is the outermost
# layer: it stores the finished, already-gzipped response with its CORS headers,
# and a hit costs no handler, no database and no compression. PUBLIC_CACHE=off on
# Render switches it off without a deploy-time code change.
if os.environ.get("PUBLIC_CACHE", "on").strip().lower() != "off":
    from cache import PUBLIC_STORE, ResponseCacheMiddleware, shared_version  # noqa: E402
    app.add_middleware(ResponseCacheMiddleware, version=shared_version(db), store=PUBLIC_STORE)

# Request timing (backend/perf.py) — outermost, so the health panel shows what a
# visitor really waits, cache hits included. Records only method, path shape,
# status and milliseconds.
from perf import TimingMiddleware  # noqa: E402
app.add_middleware(TimingMiddleware)

# Browser security headers (backend/security_headers.py). Outermost of all, so
# cache hits carry them too.
from security_headers import SecurityHeadersMiddleware  # noqa: E402
app.add_middleware(SecurityHeadersMiddleware)


@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()
