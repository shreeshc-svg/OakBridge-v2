import { PromoBadge } from "../components/PromoBits";
import { CoverTrim } from "../components/Festive";
import WorkshopCallout, { aboutDpdp } from "../components/academy/WorkshopCallout";
import React, { useEffect, useRef, useState } from "react";
import { bootHas, useBootState } from "../lib/boot";
import { track } from "../lib/analytics";
import Breadcrumbs from "../components/Breadcrumbs";
import HamperDetail from "./HamperDetail";
import BookPreview from "../components/BookPreview";
import Seo, { SITE } from "../components/Seo";
import NoIndex from "../components/NoIndex";
import EbookCta from "../components/EbookCta";
import { Link, useParams, useNavigate } from "react-router-dom";
import { Minus, Plus, ShoppingBag, ArrowLeft, Star, ChevronLeft, ChevronRight, BookOpen, Truck, PackageCheck, RotateCcw, ShieldCheck, BadgeCheck, ExternalLink } from "lucide-react";
import BookCard from "../components/BookCard";
import FormatSwitcher from "../components/FormatSwitcher";
import ReviewsSection from "../components/ReviewsSection";
import { fetchBook, fetchBooks, formatINR, notifyBackInStock, fetchSettings, mediaUrl,
    fetchBookPreview, fetchBookAuthors, fetchPackItems, fetchCollection, API,
} from "../lib/api";
import { trackStep } from "../lib/attribution";
import { useCart } from "../context/CartContext";
import { useAuth } from "../context/AuthContext";
import { toast } from "sonner";
import VerifyNotice from "../components/VerifyNotice";
import { ebookEdition } from "../lib/ebook";
import { metaDescription, bookSeoTitle, editionLabel, bookFormatUrl, ratingLd } from "../lib/schema";
import { preorderState, useCountdown, formatLaunchDate, formatLaunchTimes } from "../lib/preorder";
import { podActive, dispatchWindow, fmtPodDay } from "../lib/pod";
import DeliveryEstimate from "../components/DeliveryEstimate";
import WishlistHeart from "../components/WishlistHeart";
import EditionAlert from "../components/EditionAlert";
import FeaturedIn from "../components/FeaturedIn";
import StickyBuyBar from "../components/StickyBuyBar";
import WhyBuyHere from "../components/WhyBuyHere";
import BookReaderFeedback from "../components/BookReaderFeedback";

// Trust badges under the price. Admin-managed via Settings key `pdp_badges`;
// this is only the fallback when nothing is saved yet. Spelled-out column
// classes so Tailwind's JIT keeps them.
const DEFAULT_PDP_BADGES = [
    { label: "Free Shipping", value: "On all orders", enabled: true },
    { label: "Delivery", value: "3–7 business days", enabled: true },
];

/**
 * An icon for a badge, chosen from its label.
 *
 * These badges are admin-managed: the label is free text, so the icon has to
 * be inferred rather than configured. Matching on keywords keeps "Delivery",
 * "Delivery time" and "Fast delivery" all pointing at the same mark.
 *
 * A LABEL THAT MATCHES NOTHING GETS NO ICON, deliberately. A generic fallback
 * — a dot, an info circle — would put a meaningless glyph beside copy nobody
 * here has read, and a wrong icon is worse than none: it tells the customer
 * something the words do not say. The badge simply renders as it does today.
 *
 * Truck is delivery, not shipping cost, so it matches the line under every
 * book card. Free shipping is a price promise and gets its own mark.
 */
const BADGE_ICONS = [
    [/return|refund|exchange/i, RotateCcw],
    [/secure|payment|safe|encrypt/i, ShieldCheck],
    [/authentic|genuine|original|publisher/i, BadgeCheck],
    [/ship/i, PackageCheck],
    [/deliver|dispatch|days/i, Truck],
];
const badgeIcon = (label) =>
    (BADGE_ICONS.find(([re]) => re.test(label || "")) || [])[1] || null;

/*
 * The phone's one-line back link ("← Law books"). Keyed by the category ids in
 * CATEGORIES_SEED (backend/server.py), which are reconciled on every start and
 * not editable, so a map here saves a /categories request on every book page.
 * An id that isn't here links to the whole bookstore instead.
 */
const SHELF_NAMES = { law: "Law books", tax: "Tax books", academic: "Academic books", bgr: "Business & General books" };

export default function BookDetail() {
    const { id } = useParams();
    /*
     * Boot state (lib/boot.js). Every book page is prerendered with the book
     * loaded, but this component used to start at loading=true, so its first
     * client render was "Loading…" — React #418, the page discarded and rebuilt
     * on every book URL. That rebuild is what Search Console reported as poor
     * CLS on mobile from mid-August, when every route started being prerendered.
     *
     * `warm` marks a hydrating mount: the effects below then refresh quietly
     * instead of first resetting to empty/Loading…, which would reproduce the
     * same shift one step later. The first effect run consumes it (see the last
     * effect in this group).
     */
    const k = `pdp:${id}`;
    const warm = useRef(bootHas(`${k}:book`));
    const [preview, setPreview] = useBootState(`${k}:preview`, { pages: [], page_count: 0 });
    const [previewOpen, setPreviewOpen] = useState(false);
    // The page the viewer opens at: the first, or the one tapped in the strip.
    const [previewAt, setPreviewAt] = useState(0);
    const openPreview = (at = 0) => { setPreviewAt(at); setPreviewOpen(true); };
    // Which cover is shown: 0 = front, then the book's gallery (back cover …).
    const [shot, setShot] = useState(0);
    useEffect(() => { setShot(0); }, [id]);
    const [book, setBook] = useBootState(`${k}:book`, null);
    const [related, setRelated] = useBootState(`${k}:related`, []);
    const relatedRef = useRef(null);
    const scrollRelated = (dir) => {
        const el = relatedRef.current;
        if (el) el.scrollBy({ left: dir * el.clientWidth * 0.85, behavior: "smooth" });
    };
    const [qty, setQty] = useState(1);
    const [loading, setLoading] = useBootState(`${k}:loading`, true);
    const [tab, setTab] = useState("description");
    // `site` for the eBook copy and toggles below — CartContext already fetches
    // site content once for the whole app, so this costs no extra request.
    const { addItem, setIsOpen, site, podSchedule, podFlags } = useCart();
    const { user, isAuthenticated } = useAuth();
    const nav = useNavigate();
    const [notifyEmail, setNotifyEmail] = useState("");
    const [notifyBusy, setNotifyBusy] = useState(false);
    const [notified, setNotified] = useState(false);
    const [settings, setSettings] = useBootState("pdp:settings", null);
    // Same hidden_sections setting every other page uses; the book page simply
    // was never listed in SECTION_REGISTRY.
    const [binding, setBinding] = useBootState(`${k}:binding`, null);
    const [size, setSize] = useBootState(`${k}:size`, null);
    // Author records behind this book. The book's own author_bio is a separate
    // copy that drifts from the author page, so the record wins wherever we
    // have one and author_bio is the fallback for books nobody in the roster
    // matches. Kept in its own request so a failure here cannot affect the
    // product itself, for the same reason the related-books call is separate.
    const [bookAuthors, setBookAuthors] = useBootState(`${k}:authors`, []);
    // Stores this title is also sold on (Admin → Pages → Stores; links per book
    // in Admin → Books). Read once — the list is the same for every book.
    // Marketing → Growth funnel step "viewed a book" (cookie-free, once per session).
    useEffect(() => {
        if (book?.id) trackStep(API, "view_item");
    }, [book?.id]);
    const [stores, setStores] = useBootState("pdp:stores", []);
    useEffect(() => {
        fetchCollection("home_stores").then((d) => setStores((d?.items || []).filter((x) => x && x.enabled !== false))).catch(() => {});
    }, [setStores]);

    useEffect(() => {
        const quiet = warm.current;
        if (!quiet) setBookAuthors([]);
        // Back to Description on every book. The author tab is conditional now,
        // so arriving on a book that has no author content while `tab` still
        // reads "author" would render an empty panel under no visible tab.
        setTab("description");
        fetchBookAuthors(id)
            .then(setBookAuthors)
            .catch(() => {
                if (!quiet) setBookAuthors([]);
            });
    }, [id, setBookAuthors]);

    useEffect(() => {
        const quiet = warm.current;
        if (!quiet) setLoading(true);
        /*
         * The two requests have SEPARATE error handling, and that is the point.
         *
         * They used to share one .catch at the end of the chain, so a failure
         * fetching the RELATED books — a nice-to-have carousel at the bottom of
         * the page — ran `setBook(null)` and rendered "Book not found." for a
         * book that had loaded perfectly. One flaky secondary request told a
         * customer the product does not exist.
         *
         * Related books now fail to an empty array. Only the book's own request
         * can produce the not-found state.
         */
        fetchBook(id)
            .then((b) => {
                setBook(b);
                /*
                 * The missing rung in the funnel. Pageviews say a URL was
                 * opened; this says WHICH book was considered, so the gap
                 * between looking and adding to cart can be read per title
                 * rather than as one number for the whole catalogue.
                 *
                 * Fired here rather than in an effect on `book`: this runs once
                 * per fetch, whereas an effect would re-fire on every unrelated
                 * re-render that happened to touch the object.
                 */
                track("view_item", {
                    book_id: b?.id,
                    title: b?.title,
                    price: b?.price,
                    category: b?.category,
                    in_stock: Number(b?.stock ?? 0) > 0,
                    product_type: b?.product_type || "book",
                });
                // Not this title in another format: those are in the switcher.
                return fetchBooks({ category: b.category, limit: 20 })
                    .then((list) => list.filter((x) => !b.format_group || x.format_group !== b.format_group))
                    .catch(() => []);
            })
            .then((list) => setRelated(list.filter((x) => x.id !== id).slice(0, 12)))
            // On a quiet refresh the prerendered book stays up if the request
            // fails; a blip must not turn a page on screen into "not found".
            .catch(() => {
                if (!quiet) setBook(null);
            })
            .finally(() => setLoading(false));
    }, [id, setBook, setRelated, setLoading]);

    useEffect(() => {
        fetchSettings().then(setSettings).catch(() => {});
    }, [setSettings]);

    /* The books inside a pack, read live so a title or cover change in the
       catalogue shows here without re-saving the pack. Only fetched for packs. */
    const [packItems, setPackItems] = useBootState(`${k}:packItems`, []);
    const isPack = book?.product_type === "pack";
    useEffect(() => {
        if (!warm.current) setPackItems([]);
        if (!isPack) return;
        fetchPackItems(id)
            .then((d) => setPackItems(d?.items || []))
            .catch(() => {});
    }, [id, isPack, setPackItems]);

    useEffect(() => {
        if (!warm.current) setPreview({ pages: [], page_count: 0 });
        fetchBookPreview(id)
            .then((p) => setPreview(p || { pages: [], page_count: 0 }))
            .catch(() => {});
    }, [id, setPreview]);

    // Last of the fetch effects on purpose: effects run in declaration order,
    // so every one above has read `warm` before it is cleared here. Any later
    // navigation to another book is then a normal, non-quiet load.
    useEffect(() => {
        warm.current = false;
    }, [id]);

    useEffect(() => {
        const vs = book && Array.isArray(book.variants) ? book.variants : [];
        if (vs.length) {
            setBinding(vs[0].binding || null);
            setSize(vs[0].size || null);
        } else {
            setBinding(settings?.binding_options?.[0] ?? null);
            setSize(settings?.size_options?.[0] ?? null);
        }
    }, [book, settings, setBinding, setSize]);

    /*
     * Above the early returns on purpose.
     *
     * useCountdown is a hook, and the two `return`s below mean a hook placed
     * after them runs on some renders and not others — React counts hooks by
     * position, so the first load (still fetching) and the second (book in
     * hand) would disagree about how many there are. preorderState handles a
     * null book, so this is safe to read before the book exists.
     */
    const preorder = preorderState(book);
    const left = useCountdown(preorder.active ? preorder.at : null);

    if (loading) {
        return (
            <div className="px-6 md:px-12 lg:px-16 2xl:px-24 3xl:px-40 py-32 text-center text-sm font-mono text-[#4B5563]">
                Loading…
            </div>
        );
    }
    /*
     * A hamper is stored in db.books so it can be sold through the same cart and
     * checkout, which means it arrives at this route. It is not a book, though,
     * and everything below assumes one -- ISBN, pages, binding, related titles,
     * the eBook edition. Hand it over rather than adding a dozen
     * conditionals to a page that is already long.
     *
     * Placed after the loading guard so `book` exists, and before the not-found
     * guard so the branch cannot be reached with nothing to branch on.
     */
    if (book?.product_type === "hamper") {
        return <HamperDetail id={id} />;
    }

    if (!book) {
        return (
            <div className="px-6 md:px-12 lg:px-16 2xl:px-24 3xl:px-40 py-32 text-center">
                {/* This branch had no title source at all, so a dead book URL
                    showed whatever title the previous page left behind and was
                    indexable. noindex also stops a mistyped or retired ID
                    accumulating in search results. */}
                <NoIndex title="Book not found" />
                <h1 className="font-serif text-4xl text-[#002B5C]">Book not found.</h1>
                <Link
                    to="/books"
                    className="mt-6 inline-flex border-b border-[#002B5C] text-sm pb-0.5"
                >
                    Back to bookstore
                </Link>
            </div>
        );
    }

    const discount = book.original_price
        ? Math.round(100 - (book.price / book.original_price) * 100)
        : 0;

    const variants = Array.isArray(book.variants) ? book.variants : [];
    const hasVariants = variants.length > 0;

    /* Multi-volume set. One product, one ISBN, one price — the volumes are
       descriptive only, so nothing below this line touches cart, stock or
       price. They are read for the Specifications tab and the set badge and
       nowhere else. `pages` already arrives as their sum, derived server-side
       in _decorate_book. */
    const volumes = Array.isArray(book.volumes) ? book.volumes : [];
    const isVolumeSet = Boolean(book.is_volume_set) && volumes.length > 0;

    /* eBook edition — three conditions, read from two places. The store and the
       PDP mark are site-wide switches; ebook_url belongs to this title alone,
       and is what keeps the CTA off the 141 books that are not on the reader. */
    const ebookHref = (book?.ebook_url || "").trim();
    /*
     * The per-title eBook links leave for the eReader. They are the leading
     * suspect for orders falling while traffic held: a visitor who clicks here
     * may well buy the book, just not here, and nothing in this site's numbers
     * would show it. `where` separates the small price link from the big CTA,
     * because they are very different levels of intent.
     */
    const trackEbookExit = (where) => () =>
        track("ebook_cta_clicked", {
            placement: "pdp",
            variant: where,
            url: ebookHref,
            book_id: book?.id,
            title: book?.title,
        });
    const ebookOnPdp =
        Boolean(ebookHref) &&
        String(site?.ebook_enabled ?? "on").toLowerCase() !== "off" &&
        String(site?.ebook_pdp_enabled ?? "on").toLowerCase() !== "off";
    const ebookTitle = site?.ebook_pdp_title || "Prefer to read it now?";
    const ebookBody = site?.ebook_pdp_body ?? "This title is available on the Oakbridge eReader.";
    const ebookButton = site?.ebook_pdp_button || "Read";
    /* The price pair. Null unless the price switch is on for this placement AND
       the title is linked — a price the customer cannot act on is worse than no
       price at all. Same helper the tiles use, so the two cannot disagree. */
    const ebookPrice = ebookEdition(book, site, "pdp").price;
    const printLabel = site?.ebook_price_print_label || "Book";
    const ebookPriceLabel = site?.ebook_price_ebook_label || "eBook";

    // Admin-managed trust badges; drop any hidden or empty ones.
    const pdpBadges = (Array.isArray(settings?.pdp_badges) ? settings.pdp_badges : DEFAULT_PDP_BADGES)
        .filter((b) => b && b.enabled !== false && (b.label || b.value));
    // Options: use the book's own matrix if present, else fall back to the
    // global Settings placeholders so PDPs always expose Binding/Size choices.
    // Binding/Size *selectors* appear ONLY for books with a real variant matrix
    // (admin-controlled per book). No global fallback — by default no slicing
    // selectors show. Plain binding/size specs are shown in the Specs tab instead.
    const bindings = hasVariants
        ? [...new Set(variants.map((v) => v.binding).filter(Boolean))]
        : [];
    const sizes = hasVariants
        ? [...new Set(variants.map((v) => v.size).filter(Boolean))]
        : [];
    const hasOptions = bindings.length > 0 || sizes.length > 0;
    const activeVariant = hasVariants
        ? variants.find((v) => v.binding === binding && v.size === size) || null
        : null;
    const activePrice =
        activeVariant && activeVariant.price != null ? Number(activeVariant.price) : book.price;
    const activeStock =
        activeVariant && Number.isFinite(activeVariant.stock)
            ? activeVariant.stock
            : Number.isFinite(book.stock)
              ? book.stock
              : 0;
    const chosenVariant = hasOptions
        ? { binding, size, price: activePrice, stock: activeStock }
        : null;

    // Front cover, then the gallery (back cover first). A hamper uses the same
    // field for its photos, but hampers render on HamperDetail, not here.
    const covers = [book.cover_image, ...(Array.isArray(book.gallery) ? book.gallery : [])].filter(Boolean);
    const hasRating = Number(book.review_count) > 0 && Number(book.rating_avg) > 0;
    const endorsed = Array.isArray(book.endorsements) && book.endorsements.length > 0;
    // One delivery promise for the page and the phone buy bar.
    const deliveryText = settings?.pdp_delivery ?? "3–7 business days";
    const freeShipping = Number(settings?.free_ship_threshold ?? 1500) === 0;
    const coverName = (i) => (i === 0 ? "Front" : i === 1 ? "Back" : `View ${i + 1}`);

    const LOW_STOCK = 5;
    const stock = hasVariants ? activeStock : Number.isFinite(book.stock) ? book.stock : 0;
    // Print on demand (lib/pod.js): out of stock but sold — printed for this
    // order, dispatched in 5–7 working days. Never the out-of-stock panel.
    const pod = podActive({ ...book, stock }, preorder.active);
    const oos = stock <= 0 && !preorder.active && !pod;
    // Quantity is capped at stock everywhere below; a pre-order / POD has
    // none, so it gets the same per-order limit the cart uses.
    const qtyCap = preorder.active || pod ? 10 : stock;
    const podDates = pod && podSchedule ? dispatchWindow(Date.now(), podSchedule.holidays) : null;
    // No stock line on a pre-order: it has no copies by definition, so this
    // read "Only 0 left in stock — order soon" right above the Pre-order
    // button, contradicting it.
    const low = !oos && !preorder.active && !pod && stock <= LOW_STOCK;

    /*
     * The line that earns the click, so it is not a hard character cut.
     *
     * slice(0, 160) ended a lot of these mid-word — "…an overview of the
     * Compan" — and led with whatever the description happened to open with,
     * which for a reference title is often a sentence about scope rather than
     * about the book. Author and edition go first: they are what somebody
     * scanning ten blue links is actually checking.
     */
    // "A P Bhardwaj · 6th edition · 766 pages." — "6 edition" read like a typo.
    const seoLead = [book.author, editionLabel(book.edition), Number(book.pages) > 0 ? `${book.pages} pages` : ""]
        .filter(Boolean)
        .join(" · ");
    const seoDesc = metaDescription(
        seoLead ? `${seoLead}. ${book.description || ""}` : book.description,
    );
    // Absolute, www-host cover URL. og:image and schema.org `image` are fetched
    // by machines that have no page to resolve a relative path against, so the
    // stored "/api/files/…" value is useless to them as-is.
    const coverAbs = mediaUrl(book.cover_image);
    const bookUrl = `${SITE}/books/${book.id}`;
    const bookLd = {
        "@context": "https://schema.org",
        "@type": "Book",
        name: book.title,
        ...(book.subtitle ? { alternateName: book.subtitle } : {}),
        /*
         * One Person per author we can actually identify, each with the @id of
         * their author page, so Google can join the book to the same entity the
         * author page describes instead of treating "A & B" as one person with
         * a peculiar name.
         *
         * Falls back to the raw string when nobody matches the roster. Note
         * this only reaches a crawler that runs JS: /books/:id is prerendered,
         * and at prerender time this request has to resolve before the capture
         * — which it does, since the prerenderer waits on network idle.
         */
        author:
            bookAuthors.length > 0
                ? bookAuthors.map((a) => ({
                      "@type": "Person",
                      "@id": `${SITE}/authors/${a.id}#person`,
                      name: a.name,
                      url: `${SITE}/authors/${a.id}`,
                      ...(a.photo ? { image: mediaUrl(a.photo) } : {}),
                  }))
                : { "@type": "Person", name: book.author },
        isbn: book.isbn,
        numberOfPages: book.pages,
        inLanguage: book.language,
        // From the stored binding. It said Hardcover for every title, and most
        // of the catalogue is paperback. Unknown binding: no claim.
        ...(bookFormatUrl(book.binding) ? { bookFormat: bookFormatUrl(book.binding) } : {}),
        ...(book.publication_year ? { datePublished: String(book.publication_year) } : {}),
        ...(editionLabel(book.edition) ? { bookEdition: editionLabel(book.edition) } : {}),
        // Only real, purchase-verified reviews (see lib/schema.ratingLd).
        ...ratingLd(book),
        publisher: { "@type": "Organization", name: book.publisher },
        image: coverAbs,
        description: book.description,
        url: bookUrl,
        /*
         * NO `offers` BLOCK — deliberate, and the reason is prerendering.
         *
         * Prerendered HTML is frozen at build time, so anything in it is only as
         * current as the last deploy. Price and stock are exactly the fields
         * that change without a deploy, and they are the two an Offer exists to
         * state. A search result advertising a price we no longer charge is a
         * consumer-protection problem in India, not merely an SEO one, and
         * "InStock" on a sold-out title earns a cancelled order and a refund.
         *
         * Google simply shows no price rich-result without this, which is the
         * correct outcome: no claim beats a wrong claim. If price in search is
         * ever wanted, the fix is a rebuild hook on price changes, not putting
         * this block back.
         */
    };
    const crumbLd = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        itemListElement: [
            { "@type": "ListItem", position: 1, name: "Home", item: `${SITE}/` },
            { "@type": "ListItem", position: 2, name: "Bookstore", item: `${SITE}/books` },
            { "@type": "ListItem", position: 3, name: book.title, item: bookUrl },
        ],
    };

    const onAdd = () => {
        addItem(book, qty, chosenVariant);
    };

    const submitNotify = async (e) => {
        e.preventDefault();
        const em = (notifyEmail || user?.email || "").trim();
        if (!em) return;
        setNotifyBusy(true);
        try {
            const res = await notifyBackInStock(book.id, em);
            setNotifyEmail(em);
            setNotified(true);
            toast.success(res?.message || "We'll email you when it's back in stock.");
        } catch (err) {
            toast.error("Could not register. Please try again.");
        } finally {
            setNotifyBusy(false);
        }
    };

    return (
        <div data-testid="book-detail-page">
            {/*
             * PHONES vs DESKTOP — one DOM, responsive classes (Dec 2026).
             *
             * Measured at 390px: the cover filled the first screen, the title
             * started ~820px down, the price ~1,250px and Add to Cart ~1,360px;
             * 2,204 visits looked at a book and 103 added one to the cart. On
             * phones (below md) the cover is now a 128px thumbnail beside the
             * title, and price, delivery date and both buttons follow on the
             * first screen. From md up the page is as it was.
             *
             * The parts after the title are in DESKTOP order in the source and
             * carry order-* classes; those act only on phones, where their
             * wrapper is a flex column (it is a plain block from md up). No
             * window-width check anywhere: the page is prerendered, and a
             * width-dependent render would be a hydration mismatch. Nothing is
             * rendered twice either — StickyBuyBar and ChatWidget look the buy
             * buttons up by id / data-testid.
             */}
            <div className="hidden md:block">
                <Breadcrumbs items={[{ label: "Bookstore", to: "/books" }, { label: book.title }]} />
            </div>
            <Seo
                title={bookSeoTitle(book)}
                description={seoDesc}
                path={`/books/${book.id}`}
                image={coverAbs}
                type="book"
                jsonLd={[bookLd, crumbLd]}
            />
            <div className="px-6 md:px-12 lg:px-16 2xl:px-24 3xl:px-40 pt-3 pb-3 md:pt-10 md:pb-8">
                <Link
                    to={SHELF_NAMES[book.category] ? `/books?category=${book.category}` : "/books"}
                    data-testid="back-to-shelf-link"
                    className="md:hidden inline-flex items-center gap-1.5 text-xs text-[#4B5563]"
                >
                    <ArrowLeft size={13} strokeWidth={1.5} /> {SHELF_NAMES[book.category] || "All books"}
                </Link>
                <Link
                    to="/books"
                    data-testid="back-to-catalog-link"
                    className="hidden md:inline-flex items-center gap-2 text-xs font-mono uppercase tracking-widest text-[#4B5563] hover:text-[#002B5C]"
                >
                    <ArrowLeft size={12} strokeWidth={1.5} /> Back to catalogue
                </Link>
            </div>

            <section className="px-6 md:px-12 lg:px-16 2xl:px-24 3xl:px-40 grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 md:grid-cols-1 lg:grid-cols-12 md:gap-12 pb-12 md:pb-20">
                {/* Cover: beside the title on phones (112px on the narrowest), its own column from lg. */}
                <div className="w-28 min-[360px]:w-32 md:w-auto lg:col-span-5">
                    <div className="md:sticky md:top-24 md:max-w-[340px] lg:max-w-[380px] md:mx-auto lg:mx-0">
                        <div className="relative aspect-[2/3] bg-[#F5F7FA] border border-[#E5E7EB] overflow-hidden shadow-sm group">
                            {covers.length > 0 ? (
                                <img
                                    src={mediaUrl(covers[Math.min(shot, covers.length - 1)])}
                                    alt={shot === 0
                                        ? (book.author ? `${book.title} — book cover, by ${book.author}` : `${book.title} — book cover`)
                                        : `${book.title} — ${coverName(shot).toLowerCase()}`}
                                    className="absolute inset-0 w-full h-full object-contain"
                                />
                            ) : (
                                // No cover on file: an <img> without a src printed its
                                // alt text across the box, over the title beside it.
                                <span className="absolute inset-0 flex items-center justify-center text-[#9CA3AF]" aria-hidden="true">
                                    <BookOpen size={32} strokeWidth={1} />
                                </span>
                            )}
                            {book.bestseller && (
                                <span className="absolute top-0 left-0 md:top-4 md:left-4 bg-[#002B5C] text-[#FFFFFF] text-[10px] font-mono uppercase tracking-widest px-2 py-1">
                                    Bestseller
                                </span>
                            )}
                            <CoverTrim show={!oos && !preorder.active && book.product_type !== "hamper"} />
                            {preview.page_count > 0 && (
                                <button
                                    type="button"
                                    onClick={() => openPreview()}
                                    data-testid="look-inside-cover"
                                    aria-label="Look inside this book"
                                    className="absolute inset-0 flex items-end justify-center bg-[#002B5C]/0 hover:bg-[#002B5C]/20 transition-colors"
                                >
                                    {/* Wider than the phone's cover; the button under it says the same. */}
                                    <span className="mb-5 hidden md:inline-flex items-center gap-2 bg-[#F59E0B] text-[#002B5C] text-[11px] font-mono uppercase tracking-widest px-4 py-2 shadow-lg translate-y-0 group-hover:-translate-y-1 transition-transform">
                                        <BookOpen size={13} strokeWidth={2} />
                                        Look inside
                                    </span>
                                </button>
                            )}
                        </div>
                        {/* Front, back and any other covers the admin added
                            (Admin → Books → "Back cover" / more images). */}
                        {covers.length > 1 && (
                            <div className="mt-2 md:mt-3 flex gap-1.5 md:gap-2 overflow-x-auto" role="tablist" aria-label="Book covers" data-testid="cover-thumbs">
                                {covers.map((u, i) => (
                                    <button key={u} type="button" role="tab" aria-selected={shot === i} aria-label={`${coverName(i)} cover`} onClick={() => setShot(i)}
                                        className={`flex-shrink-0 w-[38px] md:w-16 text-center ${shot === i ? "" : "opacity-70 hover:opacity-100"}`}>
                                        <span className={`block aspect-[2/3] bg-[#F5F7FA] border overflow-hidden ${shot === i ? "border-[#002B5C] ring-1 ring-[#002B5C]" : "border-[#E5E7EB]"}`}>
                                            <img src={mediaUrl(u)} alt="" loading="lazy" className="w-full h-full object-contain" />
                                        </span>
                                        <span className="hidden md:block mt-1 text-[10px] font-mono uppercase tracking-wider text-[#4B5563]">{coverName(i)}</span>
                                    </button>
                                ))}
                            </div>
                        )}
                        {preview.page_count > 0 && (
                            <button
                                type="button"
                                onClick={() => openPreview()}
                                data-testid="look-inside-button"
                                className="mt-2 md:mt-4 w-full inline-flex items-center justify-center gap-1.5 md:gap-2 border border-[#002B5C] text-[#002B5C] px-1 md:px-5 py-2 md:py-3 text-[13px] md:text-sm font-medium hover:bg-[#F5F7FA] transition-colors"
                            >
                                <BookOpen size={15} strokeWidth={1.5} />
                                Look inside<span className="hidden md:inline"> · {preview.page_count} pages</span>
                            </button>
                        )}
                    </div>
                </div>

                {/* Details. `contents` on phones: the title block becomes the grid
                    cell beside the cover and everything after it a full-width row. */}
                <div className="contents md:block lg:col-span-7">
                <div className="min-w-0" data-testid="book-headline">
                    <div className="overline hidden md:block">{book.subject}</div>
                    {/* A few law titles run past 100 characters: one size down on
                        phones so the block stays about as tall as the cover. */}
                    <h1
                        data-testid="book-title"
                        className={`font-serif ${book.title.length > 100 ? "text-[17px]" : "text-[19px]"} leading-[1.2] break-words md:text-5xl md:leading-[1.05] md:mt-3 text-[#002B5C]`}
                    >
                        {book.title}
                    </h1>
                    {book.subtitle && (
                        <p className="font-serif text-[13px] leading-snug md:text-xl italic text-[#4B5563] mt-1.5 md:mt-2">
                            {book.subtitle}
                        </p>
                    )}
                    {/* Phones only (wider screens keep their old header), and only when the title doesn't already say it. */}
                    {editionLabel(book.edition) && !/edition/i.test(`${book.title} ${book.subtitle || ""}`) && (
                        <p className="md:hidden mt-1.5 text-[13px] text-[#4B5563]" data-testid="book-edition-line">{editionLabel(book.edition)}</p>
                    )}
                    {/* The byline links to each author's page: those pages are what
                        rank for author searches, and the only other link to them
                        sat inside a tab crawlers do not open. */}
                    {(bookAuthors.length > 0 || book.author) && (
                    <p className="mt-1.5 text-[13px] md:mt-4 md:text-base text-[#4B5563]" data-testid="book-byline">
                        by{" "}
                        {bookAuthors.length > 0 ? (
                            bookAuthors.map((a, i) => (
                                <React.Fragment key={a.id}>
                                    {i > 0 && (i === bookAuthors.length - 1 ? " & " : ", ")}
                                    <Link
                                        to={`/authors/${a.id}`}
                                        className="text-[#002B5C] font-medium hover:text-[#CC0033] underline-offset-4 hover:underline"
                                    >
                                        {a.name}
                                    </Link>
                                </React.Fragment>
                            ))
                        ) : (
                            <span className="text-[#002B5C] font-medium">{book.author}</span>
                        )}
                    </p>
                    )}
                    {/* Phones only: the binding badge and the Specifications tab say this on wider screens. */}
                    {(book.binding || Number(book.pages) > 0 || isPack) && (
                        <p className="md:hidden mt-1.5 text-xs text-[#6B7280]" data-testid="book-meta-line">
                            {[
                                isPack && packItems.length > 0 ? `Pack of ${packItems.length} books` : "",
                                book.binding,
                                !isVolumeSet && Number(book.pages) > 0 ? `${book.pages} pages` : "",
                            ].filter(Boolean).join(" · ")}
                        </p>
                    )}

                    {/* Stated next to the title, not left to the Specifications
                        tab. The price below is for the whole set, and a buyer
                        who has to open a tab to find that out has already
                        decided the book is overpriced. */}
                    {isVolumeSet && (
                        <p
                            data-testid="volume-set-note"
                            className="mt-2 md:mt-3 inline-flex items-center border border-[#002B5C] text-[#002B5C] font-mono uppercase tracking-wide md:tracking-widest text-[10px] px-2 py-1"
                        >
                            Set of {volumes.length} volumes · {book.pages} pages
                        </p>
                    )}
                </div>

                {/* Phones: a flex column, ordered by the order-* classes below —
                    rating, formats, price, options, stock/countdown, delivery,
                    buttons, terms, trust row, pack contents, look inside, what
                    readers say, then the rest. md up: source order. */}
                <div className="col-span-2 min-w-0 flex flex-col md:block" data-testid="book-buy-column">

                    {/* A pack is sold as one shrink-wrapped product with its own
                        ISBN and stock. The books are listed so the buyer knows
                        exactly what is in the box; they link to their own
                        pages, but the pack's price and stock are the pack's. */}
                    {isPack && packItems.length > 0 && (
                        <div className="order-10 mt-5" data-testid="pack-items">
                            <p className="inline-flex items-center border border-[#002B5C] text-[#002B5C] font-mono uppercase tracking-widest text-[10px] px-2 py-1">
                                Pack of {packItems.length} books
                            </p>
                            <div className="overline !text-[10px] mt-4 mb-2">Included in this pack</div>
                            <ul className="divide-y divide-[#E5E7EB] border-y border-[#E5E7EB]">
                                {packItems.map((it) => (
                                    <li key={it.id} className="py-2.5">
                                        <Link
                                            to={`/books/${it.id}`}
                                            data-testid={`pack-item-${it.id}`}
                                            className="group flex items-center gap-3"
                                        >
                                            <span className="w-9 h-12 shrink-0 bg-[#F5F7FA] border border-[#E5E7EB] overflow-hidden">
                                                {it.cover_image ? (
                                                    <img
                                                        src={mediaUrl(it.cover_image)}
                                                        alt={it.title}
                                                        loading="lazy"
                                                        className="w-full h-full object-contain"
                                                    />
                                                ) : null}
                                            </span>
                                            <span className="min-w-0">
                                                <span className="block text-sm text-[#002B5C] leading-snug line-clamp-2 group-hover:text-[#CC0033]">
                                                    {it.title}
                                                </span>
                                                {(it.author || it.publication_year) && (
                                                    <span className="block text-xs text-[#4B5563] truncate">
                                                        {/* Each book's own year: the pack's year (Specifications) is when the pack was made. */}
                                                        {[it.author, it.publication_year].filter(Boolean).join(" · ")}
                                                    </span>
                                                )}
                                            </span>
                                        </Link>
                                    </li>
                                ))}
                            </ul>
                        </div>
                    )}

                    {/* Stars only from real reviews (review_count / rating_avg,
                        counted by the server). Every book used to show 4.5 —
                        the default it was created with — next to "No reviews
                        yet": a score no reader gave. */}
                    <div className={`order-1 mt-3 md:mt-6 items-center gap-2 md:gap-4 ${hasRating ? "flex" : "hidden md:flex"}`} data-testid="book-rating-row">
                        {hasRating && (
                            <div className="flex items-center gap-1 text-[#F59E0B]" data-testid="book-rating">
                                {Array.from({ length: 5 }).map((_, i) => (
                                    <Star
                                        key={`star-${i}`}
                                        size={14}
                                        strokeWidth={1.5}
                                        fill={i < Math.round(book.rating_avg) ? "#F59E0B" : "none"}
                                    />
                                ))}
                            </div>
                        )}
                        <span className="text-xs text-[#4B5563] font-mono">
                            {hasRating && `${Number(book.rating_avg).toFixed(1)} (${book.review_count} review${Number(book.review_count) === 1 ? "" : "s"})`}
                            {/* Phones: the ISBN is in Specifications. */}
                            <span className="hidden md:inline">{hasRating && " · "}ISBN {book.isbn}</span>
                        </span>
                    </div>

                    {/* Format (Hardback / Paperback) from the Title Master. The
                        `hasOptions` block further down only renders for titles with
                        selectable variants, so without this a book's binding was
                        never surfaced outside the Specifications tab. */}
                    {/* Sold in formats: the switcher names the format, so the
                        binding badge below would only repeat it. */}
                    {/* Endorsements: quotes from named people, entered in Admin →
                        Catalogue → Reviews from a real source (reviews_admin.py). */}
                    {endorsed && (
                        <div className="order-12 mt-8 md:mt-6 space-y-3" data-testid="pdp-endorsements">
                            <div className="md:hidden font-serif text-lg text-[#002B5C]">What readers say</div>
                            {book.endorsements.slice(0, 3).map((e, i) => (
                                <blockquote key={i} className="border-l-2 border-[#F59E0B] pl-4">
                                    <p className="font-serif text-[#002B5C] leading-snug">&ldquo;{e.quote}&rdquo;</p>
                                    <footer className="mt-1 text-xs text-[#4B5563]">— {e.name}{e.role ? `, ${e.role}` : ""}</footer>
                                </blockquote>
                            ))}
                        </div>
                    )}
                    <div className="order-2"><FormatSwitcher book={book} /></div>
                    <div className="order-[15] mt-4 flex items-center gap-3 flex-wrap">
                        {book.binding && !(book.formats?.length > 1) && (
                            <>
                                <span
                                    data-testid="book-binding-badge"
                                    className="hidden md:inline-flex items-center gap-2 border border-[#002B5C]/20 bg-[#F5F7FA] px-3 py-1.5"
                                >
                                    <BookOpen size={14} strokeWidth={1.5} className="text-[#002B5C]" />
                                    <span className="font-mono text-[11px] uppercase tracking-widest text-[#002B5C]">
                                        {book.binding}
                                    </span>
                                </span>
                                {book.size && (
                                    <span className="hidden md:inline font-mono text-[11px] text-[#4B5563]">
                                        {book.size}
                                    </span>
                                )}
                            </>
                        )}
                        {/* E-book platform link — renders only once ebook_url is set in admin. */}
                        <EbookCta variant="inline" />
                    </div>

                    {/*
                     * No reserved blank row here, unlike the tiles: a product
                     * page has one price block and nothing beside it to line up
                     * with, so the eBook line simply appears or doesn't.
                     */}
                    <div className="order-3 mt-4 md:mt-8 md:pb-8 md:border-b md:border-[#E5E7EB]">
                        <div className="flex flex-wrap md:flex-nowrap items-baseline gap-x-2.5 md:gap-4">
                            {/* Labelled whenever a second line follows it, which now
                                includes the out-of-print case where that line reads
                                "Coming soon". An unlabelled struck price above a
                                labelled one asks the reader to infer which is which. */}
                            {(ebookPrice !== null || oos) && (
                                <span className="text-xs text-[#4B5563] w-11 flex-shrink-0">
                                    {printLabel}
                                </span>
                            )}
                            <span
                                data-testid="book-price"
                                /* Struck and dimmed when the print run is out, so the
                                   eBook line below it reads as the live option. No
                                   "out of stock" wording beside it -- a struck price
                                   says that already, and the panel further down says
                                   it once more in full. */
                                className={`font-serif text-[32px] leading-10 md:text-5xl text-[#002B5C] ${oos ? "line-through opacity-45" : ""}`}
                            >
                                {formatINR(activePrice)}
                            </span>
                            {book.original_price && (
                                <>
                                    <span className="text-[#4B5563] line-through">
                                        {formatINR(book.original_price)}
                                    </span>
                                    {/* The rupee figure first: "Save ₹199" is read faster
                                        than a percentage, and the percentage stays beside it. */}
                                    <span className="bg-[#CC0033] text-white text-xs font-mono px-2 py-1" data-testid="pdp-you-save">
                                        Save {formatINR(Math.max(0, Number(book.original_price) - Number(activePrice)))} ({discount}%)
                                    </span>
                                </>
                            )}
                        </div>
                        {!oos && !preorder.active && <PromoBadge book={book} price={activePrice} />}
                        {/* Out of stock here, but another format of the same title is
                            on the shelf: say so where the price is, not only in the
                            switcher above — this is a sale, not a dead end. */}
                        {oos && (book.formats || []).filter((f) => f.id !== book.id && f.stock > 0 && !f.coming_soon).slice(0, 1).map((f) => (
                            <Link key={f.id} to={`/books/${f.id}`} data-testid="pdp-other-format-in-stock"
                                className="mt-3 inline-flex items-center gap-2 text-sm text-[#15803D] border-b border-[#15803D]/40 hover:text-[#002B5C]">
                                The {f.label} is in stock — {formatINR(f.price)} →
                            </Link>
                        ))}
                        {ebookPrice === null && oos && (
                            /* Out of print, with no eBook price we are allowed to
                               show. Promised rather than sold — and still a line
                               in the price block, so the card that linked here and
                               this page say the same thing. */
                            <div className="mt-3 flex items-baseline gap-4">
                                <span className="text-xs text-[#4B5563] w-11 flex-shrink-0">
                                    {ebookPriceLabel}
                                </span>
                                <span
                                    data-testid="pdp-ebook-soon"
                                    className="font-serif text-2xl text-[#B4750F]"
                                >
                                    Coming soon
                                </span>
                            </div>
                        )}
                        {ebookPrice !== null && (
                            <div className="mt-3 flex items-baseline gap-4">
                                <span className="text-xs text-[#4B5563] w-11 flex-shrink-0">
                                    {ebookPriceLabel}
                                </span>
                                <a
                                    href={ebookHref}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    onClick={trackEbookExit("price_link")}
                                    data-testid="pdp-ebook-price"
                                    aria-label={`Read this title on the Oakbridge eReader — ${formatINR(ebookPrice)}`}
                                    className="font-serif text-2xl text-[#0A7D55] border-b border-[#0A7D55]/40 hover:text-[#002B5C] hover:border-[#002B5C] transition-colors inline-flex items-center gap-2"
                                >
                                    {formatINR(ebookPrice)}
                                    <ExternalLink size={14} strokeWidth={1.5} aria-hidden="true" />
                                </a>
                            </div>
                        )}
                    </div>

                    {hasOptions && (
                        <div className="order-4 mt-4 md:mt-6 space-y-3 md:space-y-4">
                            {bindings.length > 0 && (
                                <div>
                                    <div className="overline !text-[10px] mb-2">Binding</div>
                                    <div className="flex flex-wrap gap-2">
                                        {bindings.map((b) => (
                                            <button
                                                key={b}
                                                type="button"
                                                onClick={() => setBinding(b)}
                                                className={`px-4 py-2 text-sm border transition-colors ${binding === b ? "border-[#002B5C] bg-[#002B5C] text-white" : "border-[#E5E7EB] hover:border-[#002B5C]"}`}
                                            >
                                                {b}
                                            </button>
                                        ))}
                                    </div>
                                </div>
                            )}
                            {sizes.length > 0 && (
                                <div>
                                    <div className="overline !text-[10px] mb-2">Size</div>
                                    <div className="flex flex-wrap gap-2">
                                        {sizes.map((sz) => (
                                            <button
                                                key={sz}
                                                type="button"
                                                onClick={() => setSize(sz)}
                                                className={`px-4 py-2 text-sm border transition-colors ${size === sz ? "border-[#002B5C] bg-[#002B5C] text-white" : "border-[#E5E7EB] hover:border-[#002B5C]"}`}
                                            >
                                                {sz}
                                            </button>
                                        ))}
                                    </div>
                                </div>
                            )}
                        </div>
                    )}

                    {low && (
                        <div data-testid="low-stock-note" className="order-5 mt-2.5 md:mt-6 inline-flex items-center gap-2 text-sm font-medium text-[#CC0033]">
                            <span className="inline-block w-2 h-2 rounded-full bg-[#CC0033]" />
                            Only {stock} left in stock — order soon
                        </div>
                    )}

                    {preorder.active && (
                        /*
                         * Sits between the price and the buy buttons, which is
                         * the one place a customer is already deciding. Above
                         * the price it would be decoration; below the buttons
                         * it would be an explanation nobody scrolled to.
                         */
                        <div
                            data-testid="preorder-panel"
                            className="order-5 mt-4 md:mt-8 max-w-md border border-[#F59E0B]/45 bg-[#F59E0B]/[0.07] p-4 md:p-5"
                        >
                            <div className="font-mono uppercase tracking-[0.14em] text-[10px] text-[#854F0B]">
                                Publishes in
                            </div>
                            <div className="mt-3 flex gap-2.5" data-testid="preorder-countdown">
                                {[
                                    ["Days", left.days],
                                    ["Hrs", left.hours],
                                    ["Min", left.minutes],
                                    ["Sec", left.seconds],
                                ].map(([unit, value]) => (
                                    <div
                                        key={unit}
                                        className="flex-1 bg-white border border-[#F59E0B]/40 py-2.5 text-center"
                                    >
                                        <div className="font-serif text-2xl md:text-[26px] leading-none text-[#002B5C]">
                                            {String(value).padStart(2, "0")}
                                        </div>
                                        <div className="mt-1.5 font-mono uppercase tracking-[0.14em] text-[9px] text-[#854F0B]">
                                            {unit}
                                        </div>
                                    </div>
                                ))}
                            </div>
                            <p className="mt-3 text-xs text-[#4B5563] leading-relaxed">
                                {preorder.timed ? (
                                    <>Launches {formatLaunchDate(preorder.at)}, <span data-testid="preorder-launch-times" className="whitespace-nowrap">{formatLaunchTimes(preorder.at)}</span>.</>
                                ) : (
                                    <>Ships on {formatLaunchDate(preorder.at)}.</>
                                )}{" "}
                                Pre-order now and we
                                despatch on publication day — you are charged today.
                            </p>
                        </div>
                    )}

                    {oos ? (
                        <div data-testid="oos-panel" className="order-7 mt-4 md:mt-8 border border-[#E5E7EB] bg-[#F5F7FA] p-4 md:p-6 max-w-md">
                            <div className="font-serif text-lg text-[#002B5C]">Currently out of stock</div>
                            {notified ? (
                                <p className="mt-2 text-sm text-[#4B5563]">
                                    ✓ Thanks — we'll email <span className="text-[#002B5C]">{notifyEmail}</span> the moment it's back.
                                </p>
                            ) : (
                                <>
                                    <p className="mt-2 text-sm text-[#4B5563]">
                                        Leave your email and we'll notify you the moment it's restocked.
                                    </p>
                                    <form onSubmit={submitNotify} className="mt-4 flex gap-2">
                                        <input
                                            type="email"
                                            required
                                            value={notifyEmail}
                                            onChange={(e) => setNotifyEmail(e.target.value)}
                                            placeholder="you@email.com"
                                            data-testid="notify-email-input"
                                            className="flex-1 min-w-0 border border-[#E5E7EB] bg-white px-4 py-3 text-sm outline-none focus:border-[#002B5C]"
                                        />
                                        <button
                                            type="submit"
                                            disabled={notifyBusy}
                                            data-testid="notify-me-button"
                                            className="bg-[#002B5C] text-white px-4 md:px-6 py-3 text-sm font-medium hover:bg-[#001F42] disabled:opacity-60 whitespace-nowrap"
                                        >
                                            {notifyBusy ? "…" : "Notify me"}
                                        </button>
                                    </form>
                                    <p className="mt-2 text-xs text-[#4B5563]" data-testid="notify-privacy-notice">
                                        Used only to email you when this book is back — nothing else. See our <Link to="/privacy" className="underline">Privacy Policy</Link>.
                                    </p>
                                </>
                            )}
                        </div>
                    ) : (
                        <div className="order-7 mt-3 md:mt-8 flex flex-wrap items-center gap-x-3 gap-y-2 md:gap-4">
                            {/* Phones: "Quantity − 1 +" on one compact line, then a
                                full-width button per line. */}
                            <span className="md:hidden text-[13px] text-[#4B5563]">Quantity</span>
                            <div className="flex items-center border border-[#E5E7EB] bg-white">
                                <button
                                    onClick={() => setQty(Math.max(1, qty - 1))}
                                    data-testid="qty-decrement"
                                    className="px-3.5 md:px-3 py-2.5 md:py-3 hover:bg-[#F5F7FA]"
                                    aria-label="Decrease"
                                >
                                    <Minus size={14} strokeWidth={1.5} />
                                </button>
                                <span className="px-2 md:px-6 font-mono text-sm md:text-base min-w-[36px] md:min-w-[44px] text-center">
                                    {qty}
                                </span>
                                <button
                                    onClick={() => setQty(Math.min(qty + 1, qtyCap))}
                                    data-testid="qty-increment"
                                    disabled={qty >= qtyCap}
                                    className="px-3.5 md:px-3 py-2.5 md:py-3 hover:bg-[#F5F7FA] disabled:opacity-40"
                                    aria-label="Increase"
                                >
                                    <Plus size={14} strokeWidth={1.5} />
                                </button>
                            </div>
                            {/*
                             * A pre-order gets ONE button, and it goes straight
                             * to payment.
                             *
                             * Add to Cart beside it would offer a choice that
                             * does not exist: a reserved copy of an unprinted
                             * book is only reserved once it is paid for. Two
                             * buttons would also leave the softer one looking
                             * like the safe option, and a cart full of
                             * unpaid pre-orders reserves nothing for anybody.
                             */}
                            {!preorder.active && !pod && (
                                <button
                                    onClick={onAdd}
                                    id="pdp-add-to-cart"
                                    data-testid="add-to-cart-main-button"
                                    className="atc-shine w-full md:w-auto justify-center inline-flex items-center gap-2 bg-[#002B5C] text-[#FFFFFF] px-8 py-3 md:py-4 text-base md:text-sm font-medium hover:bg-[#001F42] transition-all"
                                >
                                    {/* .atc-shine (index.css): light sweep + soft ring to draw the eye. */}
                                    <ShoppingBag size={16} strokeWidth={1.5} />
                                    <span>Add to Cart</span>
                                </button>
                            )}
                            <button
                                onClick={() => {
                                    addItem(book, qty, chosenVariant);
                                    setIsOpen(false);
                                    if (isAuthenticated) {
                                        nav("/checkout");
                                    } else {
                                        toast.info("Please sign in to complete your purchase.");
                                        nav("/login", { state: { from: { pathname: "/checkout" } } });
                                    }
                                }}
                                data-testid={preorder.active ? "preorder-button" : pod ? "pod-button" : "buy-now-button"}
                                className={
                                    preorder.active || pod
                                        ? `${pod ? "atc-shine " : ""}w-full md:w-auto justify-center inline-flex items-center gap-2 bg-[#002B5C] text-[#FFFFFF] px-8 py-3 md:py-4 text-base md:text-sm font-medium hover:bg-[#001F42] transition-all`
                                        : "w-full md:w-auto justify-center inline-flex items-center gap-2 border border-[#002B5C] px-8 py-3 md:py-4 text-base md:text-sm font-medium hover:bg-[#F5F7FA] transition-all"
                                }
                            >
                                {(preorder.active || pod) && <ShoppingBag size={16} strokeWidth={1.5} />}
                                <span>{preorder.active ? "Pre-order" : pod ? "Print on Demand" : "Buy Now"}</span>
                                {/* New service (Oct 2026): flagged so a reader who expected
                                    "Out of stock" notices they can still have the book. */}
                                {pod && podFlags?.show_new === true && <span className="pod-new ml-1 bg-[#F59E0B] text-[#002B5C] text-[10px] font-bold uppercase tracking-wider px-1.5 py-0.5">New</span>}
                            </button>
                        </div>
                    )}
                    {/* A date, not a range of days: "will it come in time?" (lib/delivery.js). */}
                    {!oos && !preorder.active && !pod && (
                        <DeliveryEstimate text={deliveryText} freeShipping={freeShipping} className="order-6" />
                    )}
                    {/* Why buy here rather than on Amazon/Flipkart (components/WhyBuyHere.jsx).
                        Same condition as the delivery line: an in-stock book you can order now —
                        returns and dispatch promises don't fit a pre-order or print-on-demand copy. */}
                    {/* A reader of a DPDP book is the person our DPDP workshop is for. */}
                    {aboutDpdp(`${book.title} ${book.subject || ""}`) && <div className="order-9"><WorkshopCallout name="book" soft className="mt-6" /></div>}
                    <div className="order-9">
                        {!oos && !preorder.active && !pod && <WhyBuyHere setting={settings?.pdp_why_buy} book={book} />}
                    </div>
                    {/* Phones only: the first pages, each opening the viewer at that
                        page. Nothing until a preview is uploaded. On wider screens
                        the cover and its button already say "Look inside". */}
                    {preview.page_count > 0 && (
                        <div className="order-11 md:hidden mt-6 border-t border-[#E5E7EB] pt-5" data-testid="look-inside-strip">
                            <div className="font-serif text-lg text-[#002B5C]">Look inside</div>
                            <div className="mt-2.5 grid grid-cols-3 gap-2.5">
                                {(preview.pages || []).slice(0, 3).map((p, i) => (
                                    <button key={p} type="button" onClick={() => openPreview(i)} aria-label={`Look inside: page ${i + 1}`}
                                        className="block aspect-[5/7] bg-[#F5F7FA] border border-[#D7DEE7] overflow-hidden">
                                        <img src={mediaUrl(p)} alt="" loading="lazy" className="w-full h-full object-cover object-top" />
                                    </button>
                                ))}
                            </div>
                            <p className="mt-1.5 text-xs text-[#6B7280]">
                                {preview.page_count === 1 ? "Tap to read this page" : `Tap to read the first ${preview.page_count} pages`}
                            </p>
                        </div>
                    )}
                    {/* Approved 4–5★ customer feedback: one card, a carousel from 3 (components/BookReaderFeedback.jsx). */}
                    <div className="order-12"><BookReaderFeedback bookId={book.id} /></div>
                    {/* Wishlist heart + "email me when a new edition is out" (Dec 2026). */}
                    <div className="order-[13] mt-4" data-testid="pdp-wishlist">
                        <WishlistHeart book={book} size={18} withLabel className="border border-[#E5E7EB] px-3 py-2 hover:border-[#CC0033]" />
                        <EditionAlert book={book} />
                        <FeaturedIn bookId={book.id} />
                    </div>
                    {pod && (
                        <div data-testid="pod-info" className="order-8 mt-4 max-w-md border border-[#F59E0B] bg-[#FFF8EB] p-3 text-sm text-[#002B5C]">
                            <div className="flex items-center gap-2">
                                {podFlags?.show_new === true && <span className="bg-[#002B5C] text-[#F59E0B] text-[10px] font-bold uppercase tracking-wider px-1.5 py-0.5">New at Oakbridge</span>}
                                <span className="font-semibold">Printed on demand for you</span>
                            </div>
                            <p className="mt-1 text-xs text-[#B45309]">Out of stock? We now print it specially for you — no waiting for a reprint.</p>
                            <p className="mt-1 text-[#4B5563] leading-snug">
                                Same price, printed specially for your order.{" "}
                                {podDates ? <>Dispatched between <b className="text-[#002B5C]">{fmtPodDay(podDates[0])}</b> and <b className="text-[#002B5C]">{fmtPodDay(podDates[1])}</b> (5–7 working days).</>
                                    : <>Dispatched in 5–7 working days.</>}
                                {" "}Not cancellable or returnable after payment.
                            </p>
                        </div>
                    )}

                    <VerifyNotice className="order-8 mt-3 md:mt-6 max-w-md" />

                    {/* "Also available on": only stores where THIS book has a
                        link (Admin → Books → Store links). Opens the store in a
                        new tab; logo when uploaded, else the store's name. */}
                    {(() => {
                        const links = book.store_links || {};
                        const here = stores.filter((st) => links[st.id]);
                        if (!here.length) return null;
                        return (
                            <div className="order-[16] mt-6" data-testid="book-store-links">
                                <div className="text-xs text-[#4B5563] mb-2">Also available on</div>
                                <div className="flex flex-wrap gap-2">
                                    {here.map((st) => (
                                        <a
                                            key={st.id}
                                            href={links[st.id]}
                                            target="_blank"
                                            rel="noopener noreferrer"
                                            data-testid={`book-store-${st.id}`}
                                            className="inline-flex items-center gap-2 border border-[#E5E7EB] bg-white px-3 py-2 text-sm text-[#002B5C] hover:border-[#002B5C]"
                                            aria-label={`Buy on ${st.name} (opens in a new tab)`}
                                        >
                                            {st.logo
                                                ? <img src={mediaUrl(st.logo)} alt="" className="h-5 w-auto max-w-[90px] object-contain" loading="lazy" />
                                                : <span>{st.name}</span>}
                                            <ExternalLink size={13} strokeWidth={1.5} aria-hidden="true" />
                                        </a>
                                    ))}
                                </div>
                            </div>
                        );
                    })()}


                    {/*
                     * The eBook edition, for titles that have one.
                     *
                     * Sits below Buy Now and above the trust badges: with the
                     * things a customer can DO, not the things they are told.
                     *
                     * Green, deliberately. Navy is the primary buy action and
                     * red means discount on every other surface — a third
                     * meaning needs a third colour or it competes with Add to
                     * Cart, which is the sale we would rather have.
                     *
                     * Every string is admin-owned (Admin → E-Books) and the
                     * whole block needs the store on, the PDP mark on, AND this
                     * title to carry its own ebook_url. Switching the feature on
                     * shows nothing until books are actually linked.
                     */}
                    {ebookOnPdp && (
                        <a
                            href={ebookHref}
                            target="_blank"
                            rel="noopener noreferrer"
                            onClick={trackEbookExit("cta")}
                                    data-testid="pdp-ebook-cta"
                            /* Out of stock, the eBook is the way to have the book now:
                               on phones it moves up to right under that panel. */
                            className={`${oos ? "order-8" : "order-[14]"} mt-6 group flex items-center gap-4 border border-[#0A7D55] bg-[#0A7D55]/[0.06] p-4 hover:bg-[#0A7D55]/[0.12] transition-colors`}
                        >
                            <BookOpen size={22} strokeWidth={1.5} className="flex-shrink-0 text-[#0A7D55]" />
                            <div className="flex-1">
                                <div className="font-serif text-base text-[#002B5C]">
                                    {ebookTitle}
                                </div>
                                {ebookBody && (
                                    <div className="text-xs text-[#4B5563] mt-0.5">{ebookBody}</div>
                                )}
                            </div>
                            <span className="font-mono text-xs uppercase tracking-widest text-[#0A7D55] border-b border-[#0A7D55] pb-0.5 whitespace-nowrap group-hover:text-[#002B5C] group-hover:border-[#002B5C]">
                                {ebookButton} ↗
                            </span>
                        </a>
                    )}

                    {pdpBadges.length > 0 && (
                        /*
                         * Packed left, not spread across the column.
                         *
                         * These were a 2-column grid, so with two badges each
                         * took half the full width of the buy panel and
                         * "Delivery" was flung to the far right with a hand's
                         * width of nothing between them. They read as two
                         * unrelated facts rather than one shipping summary.
                         *
                         * flex-wrap keeps them adjacent and left-aligned at any
                         * count, and wraps to a second line on narrow screens
                         * instead of crushing the columns — which is what the
                         * grid was there to avoid in the first place.
                         */
                        <div
                            data-testid="pdp-badges"
                            className="order-[17] mt-6 md:mt-10 flex flex-wrap gap-x-8 md:gap-x-12 gap-y-4 text-xs font-mono text-[#4B5563]"
                        >
                            {pdpBadges.map((b, i) => {
                                const Icon = badgeIcon(b.label);
                                return (
                                    <div key={i}>
                                        <div className="overline !text-[10px]">{b.label}</div>
                                        <div className="mt-1 flex items-center gap-2 text-[#002B5C]">
                                            {Icon && (
                                                <Icon
                                                    size={15}
                                                    strokeWidth={1.5}
                                                    className="flex-shrink-0 text-[#4B5563]"
                                                    aria-hidden="true"
                                                />
                                            )}
                                            <span>{b.value}</span>
                                        </div>
                                    </div>
                                );
                            })}
                        </div>
                    )}

                    {/* Tabs */}
                    <div className="order-[19] mt-8 pt-5 md:mt-14 md:pt-10 border-t border-[#E5E7EB]">
                        <div className="flex gap-5 md:gap-8 border-b border-[#E5E7EB]">
                            {[
                                { v: "description", label: "Description" },
                                { v: "specs", label: "Specifications" },
                                /* Hidden when there is nothing to put in it.
                                   A book with no author record and no
                                   author_bio used to render a selectable tab
                                   over an empty bordered box, which reads as a
                                   broken page rather than as absent copy. */
                                ...(bookAuthors.length || book.author_bio
                                    ? [{
                                        v: "author",
                                        label:
                                            bookAuthors.length > 1
                                                ? "About the Authors"
                                                : "About the Author",
                                    }]
                                    : []),
                            ].map((t) => (
                                <button
                                    key={t.v}
                                    onClick={() => setTab(t.v)}
                                    data-testid={`tab-${t.v}`}
                                    className={`pb-3 text-sm font-medium border-b-2 -mb-px transition-colors ${tab === t.v ? "border-[#002B5C] text-[#002B5C]" : "border-transparent text-[#4B5563] hover:text-[#002B5C]"}`}
                                >
                                    {t.label}
                                </button>
                            ))}
                        </div>
                        <div className="py-5 md:py-8 text-[#4B5563] leading-relaxed">
                            {tab === "description" && (
                                <p className="text-base max-w-2xl">{book.description}</p>
                            )}
                            {tab === "specs" && (
                                <>
                                <dl className="grid grid-cols-1 sm:grid-cols-2 gap-x-10 gap-y-4 max-w-2xl">
                                    {[
                                        ["Publisher", book.publisher],
                                        ["Language", book.language],
                                        // For a set this is the sum of the volumes, derived
                                        // server-side. Labelled so the number is not read as
                                        // the length of one book.
                                        [
                                            "Pages",
                                            isVolumeSet
                                                ? `${book.pages} across ${volumes.length} volumes`
                                                : book.pages,
                                        ],
                                        ["Publication Year", book.publication_year],
                                        ["ISBN", book.isbn],
                                        ["Category", book.category],
                                        ["Subject", book.subject],
                                        // Size (trim name + dimensions, e.g. "Royal · 24 × 16 cm")
                                        // replaces the old Grade / Level row, which was empty for
                                        // every title in this catalogue.
                                        ["Size", book.size || "—"],
                                        ...(book.binding ? [["Binding", book.binding]] : []),
                                    ].map(([k, v]) => (
                                        <div
                                            key={k}
                                            className="flex justify-between border-b border-[#E5E7EB] py-2"
                                        >
                                            <dt className="overline !text-[10px]">{k}</dt>
                                            <dd className="font-mono text-xs text-[#002B5C]">
                                                {v}
                                            </dd>
                                        </div>
                                    ))}
                                </dl>

                                {/* The per-volume breakdown. The user's requirement
                                    verbatim: "in specifications the total pages of each
                                    volume will be shown separately, rest the book
                                    description and all will be same". */}
                                {isVolumeSet && volumes.length > 0 && (
                                    <div className="mt-10 max-w-2xl" data-testid="volume-breakdown">
                                        <div className="overline !text-[10px] mb-4">
                                            Volumes in this set
                                        </div>
                                        <ul className="divide-y divide-[#E5E7EB] border-t border-[#E5E7EB]">
                                            {volumes.map((v, i) => (
                                                <li
                                                    key={v.no ?? i}
                                                    className="py-3 flex items-baseline justify-between gap-6"
                                                >
                                                    <div className="min-w-0">
                                                        <span className="text-sm text-[#002B5C]">
                                                            Volume {v.no ?? i + 1}
                                                            {v.title ? ` · ${v.title}` : ""}
                                                        </span>
                                                        {v.blurb && (
                                                            <p className="text-xs text-[#4B5563] mt-1">
                                                                {v.blurb}
                                                            </p>
                                                        )}
                                                    </div>
                                                    <span className="font-mono text-xs text-[#002B5C] whitespace-nowrap shrink-0">
                                                        {v.pages} pages
                                                    </span>
                                                </li>
                                            ))}
                                        </ul>
                                    </div>
                                )}
                                </>
                            )}
                            {tab === "author" && (
                                <div className="max-w-2xl">
                                    {bookAuthors.length > 0 ? (
                                        /* One block per author on the book, each showing the
                                           same bio as that author's own page and linking to
                                           it. Divided rather than boxed so a four-author
                                           title still reads as one section. */
                                        <div className="divide-y divide-[#E5E7EB]">
                                            {bookAuthors.map((a) => (
                                                <div
                                                    key={a.id}
                                                    data-testid={`book-author-${a.id}`}
                                                    className="flex items-start gap-6 py-6 first:pt-0 last:pb-0"
                                                >
                                                    {a.photo && (
                                                        <Link
                                                            to={`/authors/${a.id}`}
                                                            className="flex-shrink-0"
                                                            tabIndex={-1}
                                                            aria-hidden="true"
                                                        >
                                                            <img
                                                                src={mediaUrl(a.photo)}
                                                                alt={a.name}
                                                                data-testid="book-author-photo"
                                                                loading="lazy"
                                                                className="w-24 h-24 object-cover border border-[#E5E7EB]"
                                                            />
                                                        </Link>
                                                    )}
                                                    <div className="min-w-0">
                                                        <Link
                                                            to={`/authors/${a.id}`}
                                                            data-testid="book-author-name"
                                                            className="font-serif text-2xl text-[#002B5C] hover:underline underline-offset-4"
                                                        >
                                                            {a.name}
                                                        </Link>
                                                        {(a.affiliation || a.specialty) && (
                                                            <p className="mt-1 text-xs uppercase tracking-wider text-[#6B7280]">
                                                                {[a.specialty, a.affiliation]
                                                                    .filter(Boolean)
                                                                    .join(" · ")}
                                                            </p>
                                                        )}
                                                        {a.bio && (
                                                            <p
                                                                data-testid="book-author-bio"
                                                                className="mt-3 text-sm whitespace-pre-line"
                                                            >
                                                                {a.bio}
                                                            </p>
                                                        )}
                                                        <Link
                                                            to={`/authors/${a.id}`}
                                                            className="mt-3 inline-block text-xs uppercase tracking-wider text-[#CC0033] hover:underline underline-offset-4"
                                                        >
                                                            All books by {a.name}
                                                        </Link>
                                                    </div>
                                                </div>
                                            ))}
                                        </div>
                                    ) : (
                                        /* Nobody on this book is in the author roster. Fall
                                           back to the copy stored on the book itself.

                                           If that is empty too we render nothing. This used
                                           to print "A distinguished Oakbridge author with
                                           deep subject expertise and years of classroom
                                           experience" under whichever name happened to be
                                           there — a specific claim about a real person that
                                           nobody had checked. An empty tab is better than
                                           an invented biography. */
                                        book.author_bio && (
                                            <div className="flex items-start gap-6">
                                                {book.author_photo && (
                                                    <img
                                                        src={mediaUrl(book.author_photo)}
                                                        alt={book.author}
                                                        data-testid="book-author-photo"
                                                        loading="lazy"
                                                        className="w-24 h-24 object-cover border border-[#E5E7EB] flex-shrink-0"
                                                    />
                                                )}
                                                <div className="min-w-0">
                                                    <p
                                                        data-testid="book-author-name"
                                                        className="font-serif text-2xl text-[#002B5C]"
                                                    >
                                                        {book.author}
                                                    </p>
                                                    <p
                                                        data-testid="book-author-bio"
                                                        className="mt-3 text-sm whitespace-pre-line"
                                                    >
                                                        {book.author_bio}
                                                    </p>
                                                </div>
                                            </div>
                                        )
                                    )}
                                </div>
                            )}
                        </div>
                    </div>

                    {/* Reviews */}
                    {/* Phones: real reviews come before the description; with none
                        yet, the invitation to write one stays at the end. */}
                    <div className={hasRating ? "order-[18]" : "order-[20]"}><ReviewsSection bookId={book.id} /></div>
                </div>
                </div>
            </section>

            {/* Related */}
            {related.length > 0 && (
                <section className="px-6 md:px-12 lg:px-16 2xl:px-24 3xl:px-40 py-20 bg-[#F5F7FA] border-y border-[#E5E7EB]">
                    <div className="flex items-end justify-between mb-10 gap-4">
                        <div>
                            <div className="overline">Readers also explored</div>
                            <h2 className="font-serif text-3xl md:text-4xl mt-3 text-[#002B5C]">
                                More from this shelf
                            </h2>
                        </div>
                        {related.length > 2 && (
                            <div className="flex items-center gap-2 shrink-0">
                                <button type="button" onClick={() => scrollRelated(-1)} aria-label="Scroll left" data-testid="related-scroll-left" className="w-10 h-10 flex items-center justify-center border border-[#002B5C] text-[#002B5C] bg-white hover:bg-[#002B5C] hover:text-white transition-colors">
                                    <ChevronLeft size={18} strokeWidth={1.75} />
                                </button>
                                <button type="button" onClick={() => scrollRelated(1)} aria-label="Scroll right" data-testid="related-scroll-right" className="w-10 h-10 flex items-center justify-center border border-[#002B5C] text-[#002B5C] bg-white hover:bg-[#002B5C] hover:text-white transition-colors">
                                    <ChevronRight size={18} strokeWidth={1.75} />
                                </button>
                            </div>
                        )}
                    </div>
                    {/* pt-6 leaves room for a Star Title ribbon, which reaches
                        21px above a full-size tile. overflow-x-auto forces the
                        other axis to auto too, so without it a starred book's
                        ribbon is clipped here — same trap as the bestseller
                        marquee.
                        px-2, not px-1: the gold frame bleeds 8px sideways, so
                        4px left a starred book at either end of the rail with
                        half its frame edge shaved off. */}
                    <div ref={relatedRef} className="flex gap-6 md:gap-8 overflow-x-auto scroll-smooth snap-x pt-6 pb-2 -mx-2 px-2">
                        {related.map((b, i) => (
                            <div key={b.id} className="flex-none w-[46%] sm:w-[30%] md:w-[23%] lg:w-[18.5%] snap-start">
                                <BookCard book={b} index={i} />
                            </div>
                        ))}
                    </div>
                </section>
            )}

            <BookPreview
                open={previewOpen}
                onClose={() => setPreviewOpen(false)}
                pages={preview.pages || []}
                title={book.title}
                totalPages={preview.total_pages}
                startAt={previewAt}
            />
            {!oos && !preorder.active && !pod && (
                <StickyBuyBar targetId="pdp-add-to-cart" price={activePrice} mrp={book.original_price} onAdd={onAdd} delivery={deliveryText} freeShipping={freeShipping} />
            )}
        </div>
          );
}
