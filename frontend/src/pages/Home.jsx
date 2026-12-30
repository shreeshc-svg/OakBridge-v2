import { PromoBar } from "../components/PromoBits";
import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { bootRead, bootWrite, useBootState } from "../lib/boot";
import { isPrerender } from "../lib/runtime";
import Seo from "../components/Seo";
import HamperBanner from "../components/HamperBanner";
import { Link } from "react-router-dom";
import { ArrowUpRight, ChevronLeft, ChevronRight, ChevronDown, Star } from "lucide-react";
import BestsellerCarousel from "../components/BestsellerCarousel";
import StoreStrip from "../components/StoreStrip";
import HomeHero from "../components/HomeHero";
import HomeIcon from "../components/HomeIcon";
import HomeCustomSection from "../components/HomeCustomSection";
import { cardsOf, customKey, safeLink } from "../lib/homeCards";
import BookRail from "../components/BookRail";
import {
    fetchBooks,
    fetchFeatured,
    fetchNewReleases,
    fetchBestsellers,
    fetchSiteContent,
    fetchSettings,
    fetchCollection,
    mediaUrl,
    api,
} from "../lib/api";
import { hiddenSet, resolveSectionOrder, HOME_DEFAULT_ORDER, HOME_ANCHORS } from "../lib/sections";
import AsteriskStrip from "../components/AsteriskStrip";
import renderRich from "../components/StarText";
import { TicketSection, useTicket } from "../components/academy/WorkshopTicket";
import { popupStyle } from "../lib/workshopTicket";
import ReadingListCard from "../components/ReadingListCard";
import EbookCta from "../components/EbookCta";
import HeroFullscreen, { parseIst } from "../components/HeroFullscreen";
import HeroBento from "../components/HeroBento";
import MarketingPopup from "../components/MarketingPopup";
import { WorkshopBadge } from "../components/academy/WorkshopCallout";
import WhatsNew from "../components/WhatsNew";
import CONTENT_DEFAULTS from "../lib/contentDefaults";

// How many titles the "Hot Off the Press" rail will hold. The API is asked for
// the same number, so raising one without the other quietly does nothing.
// Hot Off the Press loads in batches as the visitor scrolls the row (Dec 2026),
// up to the API's own cap — not everything up front.
const HOT_BATCH = 12;
// Reader feedback shows from the first approved answer; with fewer than 3 the
// cards just sit side by side, from 3 they become a moving carousel (Dec 2026).
const READER_FB_MIN = 1;
const READER_FB_CAROUSEL = 3;
const fmtMonth = (ym) => {
    const [y, m] = String(ym).split("-").map(Number);
    return y && m ? new Date(Date.UTC(y, m - 1, 1)).toLocaleDateString("en-IN", { month: "short", year: "numeric", timeZone: "UTC" }) : "";
};
const HOT_OFF_PRESS_MAX = 60;

// Renders admin copy where *text* becomes the red accent, and \n a line break.
/* A hero highlight with "show from" / "show until" dates (YYYY-MM-DD, or a
   full date-time) is live only inside that window. "Until" is inclusive of the
   whole day. A date that does not parse is ignored rather than hiding the
   slide — a typo must not silently take a banner down. */
function slideLive(s, now = Date.now()) {
    const from = parseIst(s.starts_at);
    const until = parseIst(s.ends_at, true);
    if (Number.isFinite(from) && now < from) return false;
    if (Number.isFinite(until) && now > until) return false;
    return true;
}

// Auto-rotating testimonials carousel. Advances one card per tick, loops at the
// end, pauses on hover/touch. Arrows for manual control.
function TestimonialsCarousel({ items, overline, title, testid = "testimonials", carouselFrom = 2 }) {
    // Fewer than `carouselFrom` cards: a still row — no arrows, no auto-scroll.
    const moving = items.length >= carouselFrom;
    const railRef = useRef(null);

    const scroll = (dir) => {
        const el = railRef.current;
        if (!el) return;
        const first = el.children[0];
        const step = first ? first.getBoundingClientRect().width + 24 : el.clientWidth * 0.8;
        el.scrollBy({ left: dir * step, behavior: "smooth" });
    };

    useEffect(() => {
        const el = railRef.current;
        if (!el || !moving) return undefined;
        let paused = false;
        const pause = () => { paused = true; };
        const resume = () => { paused = false; };
        el.addEventListener("mouseenter", pause);
        el.addEventListener("mouseleave", resume);
        el.addEventListener("touchstart", pause, { passive: true });
        const iv = setInterval(() => {
            if (paused) return;
            const first = el.children[0];
            const step = first ? first.getBoundingClientRect().width + 24 : el.clientWidth * 0.8;
            const atEnd = el.scrollLeft + el.clientWidth >= el.scrollWidth - 8;
            el.scrollTo({ left: atEnd ? 0 : el.scrollLeft + step, behavior: "smooth" });
        }, 5000);
        return () => {
            clearInterval(iv);
            el.removeEventListener("mouseenter", pause);
            el.removeEventListener("mouseleave", resume);
            el.removeEventListener("touchstart", pause);
        };
    }, [items.length, moving]);

    return (
        <section data-testid={testid} className="px-6 md:px-12 lg:px-16 2xl:px-24 3xl:px-40 py-12 md:py-28 bg-[#F5F7FA] border-y border-[#E5E7EB]">
            <div className="flex items-end justify-between gap-4 mb-6 md:mb-10">
                <div className="max-w-2xl">
                    <div className="overline">{overline || "Testimonials"}</div>
                    <h2 className="font-serif text-3xl md:text-5xl mt-2 md:mt-3 text-[#002B5C] leading-tight whitespace-pre-line">
                        {renderRich(title || "Trusted by the people we publish for.")}
                    </h2>
                </div>
                <div className={moving ? "hidden md:flex items-center gap-2" : "hidden"}>
                    <button onClick={() => scroll(-1)} aria-label="Previous" className="p-2 border border-[#E5E7EB] bg-white hover:border-[#002B5C] transition-colors">
                        <ChevronLeft size={16} strokeWidth={1.5} />
                    </button>
                    <button onClick={() => scroll(1)} aria-label="Next" className="p-2 border border-[#E5E7EB] bg-white hover:border-[#002B5C] transition-colors">
                        <ChevronRight size={16} strokeWidth={1.5} />
                    </button>
                </div>
            </div>
            <div
                ref={railRef}
                className="flex gap-6 overflow-x-auto snap-x scroll-smooth pb-4 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
            >
                {items.map((t, i) => (
                    <figure
                        key={t.id || i}
                        data-testid={`testimonial-${i}`}
                        className="snap-start flex-shrink-0 w-[85%] sm:w-[46%] lg:w-[31%] bg-white border border-[#E5E7EB] p-7 flex flex-col"
                    >
                        {/* Reader feedback carries its stars (only 4–5★ is ever shown);
                            the editorial testimonials have none. */}
                        {t.rating ? (
                            <div className="flex gap-0.5" aria-label={`${t.rating} out of 5 stars`}>
                                {[1, 2, 3, 4, 5].map((n) => (
                                    <Star key={n} size={16} strokeWidth={1.5} className={n <= t.rating ? "fill-[#F59E0B] text-[#F59E0B]" : "text-[#D1D5DB]"} aria-hidden="true" />
                                ))}
                            </div>
                        ) : (
                            <div className="font-serif text-5xl text-[#F59E0B] leading-none">“</div>
                        )}
                        <blockquote className="mt-2 flex-1 text-[#002B5C] leading-relaxed">{t.quote}</blockquote>
                        {/* Reader feedback: which book it's about, linked (Dec 2026). */}
                        {t.book?.id && (
                            <Link to={`/books/${t.book.id}`} className="mt-3 text-xs text-[#4B5563] hover:text-[#002B5C] underline-offset-2 hover:underline line-clamp-2"
                                data-testid="reader-feedback-book">
                                on <span className="italic">{t.book.title}</span>
                            </Link>
                        )}
                        <figcaption className="mt-6 pt-4 border-t border-[#E5E7EB]">
                            <div className="font-medium text-[#002B5C] text-sm">{t.name}</div>
                            {t.role && <div className="text-xs font-mono uppercase tracking-widest text-[#4B5563] mt-1">{t.role}</div>}
                            {/* Our customers' feedback: "Oakbridge customer". Reviews the team added:
                                "Verified purchase" only when the original was one, else just the month. */}
                            {t.verified && (
                                <div className="text-xs text-[#15803D] mt-1">
                                    {[t.added ? (t.verifiedPurchase ? "Verified purchase" : "") : "Oakbridge customer", t.month ? fmtMonth(t.month) : ""]
                                        .filter(Boolean).join(" · ")}
                                </div>
                            )}
                        </figcaption>
                    </figure>
                ))}
            </div>
        </section>
    );
}

export default function Home() {
    /*
     * Hydration snapshot (lib/boot.js). `/` is prerendered with all of this
     * loaded, so the first client render has to start from the same data or
     * React discards the markup and the page visibly rebuilds (CLS, NO_LCP).
     *
     * The book lists are NOT snapshotted raw — /books?limit=100 alone is
     * ~220 KB, and the page already carries the cards it shows. Only what is
     * rendered goes in: the Hot Off the Press row (seeded into `newRel`, which
     * is what builds that row) and the carousel's resolved books (`bootPool`,
     * a lookup pool only). Both are replaced by the live responses below.
     */
    const [featured, setFeatured] = useState([]);
    const [newRel, setNewRel] = useState(() => bootRead("home:newRow") || []);
    // The books an admin picked for "What leaders are reading" (bestseller=true
    // returns exactly that curated list) — was the first 100 books of the
    // catalogue just to look ~10 up (Dec 2026).
    const [curated, setCurated] = useState([]);
    const [hotMore, setHotMore] = useState(true);
    const [hotLoading, setHotLoading] = useState(false);
    const [bestsellers, setBestsellers] = useState([]);
    const [bootPool, setBootPool] = useState(() => bootRead("home:carousel") || []);
    const [site, setSite] = useBootState("home:site", {});
    const [settings, setSettings] = useBootState("home:settings", null);
    const [testimonials, setTestimonials] = useBootState("home:testimonials", []);
    // Reader feedback (backend/customer_feedback.py): approved 4–5★ answers from
    // customers who agreed to be quoted. Boot state, like testimonials: `/` is
    // prerendered and the first client render must match it (#418).
    const [readerFb, setReaderFb] = useBootState("home:readerFeedback", []);
    const [stores, setStores] = useBootState("home:stores", []);
    const [heroSlides, setHeroSlides] = useBootState("home:heroSlides", []);
    // Reading lists on the homepage (Dec 2026): on phones the menu hides behind
    // the hamburger, so most visitors never saw them. Boot state: prerendered.
    const [rlists, setRlists] = useBootState("home:rlists", []);
    // What's new at Oakbridge (Dec 2026, components/WhatsNew.jsx): above the
    // hero. Boot state, so the prerendered cards hydrate without a jump.
    const [whatsNew, setWhatsNew] = useBootState("home:whatsNew", null);
    // Numbers, Business / Solutions / Imprint cards and the team's own sections
    // (lib/homeCards.js). null inside = never saved: today's defaults.
    const [bundle, setBundle] = useBootState("home:bundle", null);
    const cards = (kind) => cardsOf(kind, bundle, site);
    /*
     * Which business descriptions are expanded, on mobile only.
     *
     * Per card rather than one-at-a-time: these are four parallel things a
     * visitor may want to compare, and closing one to read another turns a
     * comparison into a memory test. Nothing here is persisted — an expander
     * is a reading position, not a preference.
     */
    const [openBiz, setOpenBiz] = useState({});

    useEffect(() => {
        fetchSiteContent().then(setSite).catch(() => {});
        fetchFeatured().then(setFeatured).catch(() => {});
        // The row may already have asked for its second batch: refresh the first one and
        // keep the rest. Replacing the row took those books away and fetched them again.
        fetchNewReleases(HOT_BATCH).then((d) => {
            const fresh = new Set(d.map((b) => b.id));
            setNewRel((cur) => [...d, ...cur.slice(d.length).filter((b) => !fresh.has(b.id))]);
            setHotMore((more) => more && d.length === HOT_BATCH);
        }).catch(() => {});
        fetchBestsellers(12).then(setBestsellers).catch(() => {});
        fetchSettings().then(setSettings).catch(() => {});
        fetchCollection("home_testimonials").then((d) => setTestimonials((d?.items || []).filter((t) => t && t.enabled !== false && t.quote))).catch(() => {});
        api.get("/reader-feedback").then((r) => setReaderFb((r.data?.items || []).filter((t) => t && t.quote && t.rating >= 4)
            .map((t) => ({ quote: t.quote, name: t.name, rating: t.rating, month: t.month, verified: true,
                added: !!t.added, verifiedPurchase: !!t.verified_purchase, book: t.book || null })))).catch(() => {});
        fetchCollection("home-bundle").then((d) => setBundle(d?.bundle || null)).catch(() => {});
        api.get("/whats-new").then((r) => setWhatsNew(r.data || null)).catch(() => {});
        api.get("/reading-lists").then((r) => setRlists(Array.isArray(r.data) ? r.data : [])).catch(() => {});
        fetchCollection("home_stores").then((d) => setStores((d?.items || []).filter((x) => x && x.enabled !== false && x.logo))).catch(() => {});
        // A slide with no image would render an empty coloured frame at the very
        // top of the site, so an unfinished row is dropped rather than reserved.
        //
        // Show-from / until dates are applied HERE, where the slides arrive,
        // never while rendering: the boot snapshot then holds exactly what the
        // prerender showed, and the first client render matches it (#418).
        fetchCollection("home_hero_slides")
            .then((d) => setHeroSlides((d?.items || []).filter((s) => s && s.enabled !== false && (s.image || (s.title && (s.cover || s.cover3d))) && slideLive(s))))
            .catch(() => {});
        // The carousel's books, live. Once they're here the build-time copies
        // step aside, so a price or stock change since the deploy never shows.
        fetchBooks({ bestseller: true, limit: 40 })
            .then((d) => {
                setCurated(d);
                setBootPool([]);
            })
            .catch(() => {});
    }, [setSite, setSettings, setTestimonials, setReaderFb, setStores, setHeroSlides, setRlists, setWhatsNew, setBundle]);

    // "What leaders are reading" shows ONLY the books the admin has explicitly
    // selected (home_bestsellers), in the admin's order — never the whole catalogue.
    // If nothing is selected (or the carousel is disabled), it doesn't render.
    const carouselBooks = (() => {
        const ids = Array.isArray(settings?.home_bestsellers) ? settings.home_bestsellers : [];
        if (!ids.length) return [];
        const pool = new Map(
            // bootPool first: a Map keeps the LAST value per id, so any live
            // copy of the same book overrides the build-time one.
            [...bootPool, ...bestsellers, ...featured, ...newRel, ...curated].map((b) => [b.id, b]),
        );
        return ids.map((id) => pool.get(id)).filter(Boolean);
    })();
    const bestsellersEnabled = settings?.home_bestsellers_enabled !== false; // default on
    const bestsellersSpeed = Number(settings?.home_bestsellers_speed) || 40; // px/sec
    const hidden = hiddenSet(settings); // admin section show/hide
    const custom = cards("sections");
    const homeOrder = resolveSectionOrder([...HOME_DEFAULT_ORDER, ...custom.map((x) => customKey(x.id))], settings?.home_section_order, [], HOME_ANCHORS);
    const homeOrd = (k) => { const i = homeOrder.indexOf(k); return i === -1 ? 99 : i; };

    /*
     * First in the order, the carousel renders at -3: ahead of the gift hamper
     * banner's "above hero" -2. Anywhere else it is a section like the others.
     * (The main hero was pinned at -1 until Dec 2026; now it has its own place.)
     */
    const heroCarouselOrd = homeOrder[0] === "hero_carousel" ? -3 : homeOrd("hero_carousel");
    // While a workshop is on sale its ticket is the news: the section sits under Asterisk
    // and carries the other entries. Otherwise What's new is above the hero, as before.
    const { ws: ticket, known: ticketKnown } = useTicket("home");
    const showTicket = !!ticket && !hidden.has("home.workshop_ticket");
    const hasWhatsNew = !showTicket && (whatsNew?.items || []).length > 0;
    const showHeroCarousel = !hidden.has("home.hero_carousel") && heroSlides.length > 0;

    // "Hot Off the Press" = strictly the most recently PUBLISHED titles, in
    // publication-date order (the API sorts by release_rank, rank 1 = newest).
    //
    // This used to compose new releases + featured + any-other-book, minus a
    // hidden "bestsellerRow" that was itself built from the newest titles. With
    // almost no book carrying the `bestseller` flag, that row silently swallowed
    // the 5 newest titles and the carousel began at rank 6. No dedup, no
    // backfill: the row now shows exactly what the catalogue says is newest.
    // Was capped at 7 — exactly one desktop row of the old grid. Now that the
    // row scrolls, the cap is only there to stop a very large catalogue putting
    // hundreds of cards and their covers into the DOM for a section nobody
    // scrolls to the end of.
    const newReleasesRow = newRel.slice(0, HOT_OFF_PRESS_MAX);
    // Next batch of Hot Off the Press, asked for by the row as it nears its end.
    const loadMoreHot = useCallback(() => {
        if (!hotMore || hotLoading || newRel.length >= HOT_OFF_PRESS_MAX) return;
        setHotLoading(true);
        fetchNewReleases(HOT_BATCH, newRel.length)
            .then((d) => {
                setNewRel((cur) => {
                    const seen = new Set(cur.map((b) => b.id));
                    return [...cur, ...d.filter((b) => !seen.has(b.id))];
                });
                setHotMore(d.length === HOT_BATCH);
            })
            .catch(() => setHotMore(false))
            .finally(() => setHotLoading(false));
    }, [hotMore, hotLoading, newRel.length]);

    // Record exactly what this render shows, for the snapshot (prerender only;
    // a no-op in every real browser). Layout effect, so it lands in the same
    // task as the DOM it describes.
    useLayoutEffect(() => {
        // Coming back to the homepage starts with the first batch, as a fresh visit does.
        bootWrite("home:newRow", isPrerender() ? newReleasesRow : newReleasesRow.slice(0, HOT_BATCH));
        bootWrite("home:carousel", carouselBooks);
    });

    return (
        <div data-testid="home-page" className="flex flex-col">
            {/* Homepage only, by design: an overlay on every route would meet
                people mid-task — on a product page, or in the middle of
                checkout. It renders nothing unless an admin has switched it on
                and saved a creative. */}
            {/* The ticket pop-up lives in Layout; the picture waits until we know it isn't needed. */}
            <MarketingPopup site={ticketKnown && popupStyle(site, ticket) === "picture" ? site : null} />
            <Seo
                /* Kept inside Google's limits on purpose.
                 *
                 * Seo appends " · Oakbridge Publishing" (22 chars), and Google
                 * cuts the title around 60 and the description around 155. The
                 * previous title measured exactly 60 and showed as "… ·
                 * Oakbridge …"; the description ran to 231, so the whole of
                 * "AI-powered digital solutions for students, professionals and
                 * institutions" — the newest part of the business — never
                 * reached a single search result. Anything added here should be
                 * measured, not eyeballed. */
                title="Law, Tax & Academic Books"
                description="Independent Indian publisher of authoritative law, tax, business and academic titles — with events, training and AI-powered research tools."
                path="/"
            />
            {/* ============== HERO BANNER CAROUSEL ==============
                Admin-managed promotional banners (collection `home_hero_slides`,
                edited in Admin → Pages → Homepage). Renders nothing at all until
                a slide with an image exists, so the page is unchanged until the
                team uploads one. Placed first in the DOM as well as by `order`
                so that ties break in its favour. */}
            {/* ============== WHAT'S NEW ==============
                Above everything, hero included (order -4; the carousel's
                highest is -3). While it shows, the carousel is no longer the
                first thing on the page, so it must not take hx-top (which
                slides it up under the header — it would slide over this). */}
            {hasWhatsNew && (
                <div style={{ order: -4 }}><WhatsNew data={whatsNew} /></div>
            )}
            {showHeroCarousel && (
                /* hx-top: the hero is the first thing on the page, so it slides up
                   under the header, which turns transparent over it (index.css). */
                /* Bento grid by default (Dec 2026, components/HeroBento.jsx); the
                   full-screen slider stays one setting away (Admin → Pages →
                   Homepage → Hero layout). The bento sits below the header, so
                   it never takes hx-top (which slides the hero under it). */
                <section style={{ order: heroCarouselOrd }} data-testid="home-hero-carousel" className={heroCarouselOrd === -3 && site.hero_layout === "fullscreen" && !hasWhatsNew ? "hx-top" : undefined}>
                    {site.hero_layout === "fullscreen"
                        ? <HeroFullscreen slides={heroSlides} testId="home-hero-carousel-frame" priority look={site.hero_style} />
                        : <HeroBento slides={heroSlides} priority />}
                </section>
            )}

            {/* ============== MAIN HERO (components/HomeHero.jsx) ==============
                Its own place in the order since Dec 2026; it was pinned to the top. */}
            {hidden.has("home.main_hero") ? <h1 className="sr-only">Oakbridge Publishing</h1> : (
                <section style={{ order: homeOrd("main_hero") }} className="relative overflow-hidden border-b border-[#002B5C]/10">
                    <HomeHero site={site} stats={cards("stats")} rich={renderRich} priority={!showHeroCarousel} />
                </section>
            )}

            {/* ============== BUSINESS VERTICALS (prominent, directly after hero) ============== */}
            {!hidden.has("home.businesses") && (
            <section
                data-testid="home-verticals"
                style={{ order: homeOrd("businesses") }}
                className="px-6 md:px-12 lg:px-16 2xl:px-24 3xl:px-40 py-12 md:py-24 border-b border-[#E5E7EB]"
            >
                <div className="flex flex-wrap items-end justify-between gap-3 md:gap-4 mb-7 md:mb-12">
                    <div>
                        <div className="overline">{site.home_biz_overline || "Our Businesses"}</div>
                        <h2 className="font-serif text-3xl md:text-5xl mt-2 md:mt-3 text-[#002B5C] max-w-2xl leading-tight whitespace-pre-line">
                            {renderRich(site.home_biz_title || "Four complementary lines of business.")}
                        </h2>
                    </div>
                    <Link
                        to="/what-we-do"
                        data-testid="verticals-view-all"
                        className="inline-flex items-center gap-1 text-sm font-medium border-b border-[#002B5C] pb-0.5 hover:text-[#CC0033] hover:border-[#CC0033] transition-colors"
                    >
                        Learn more about what we do <ArrowUpRight size={14} strokeWidth={1.5} />
                    </Link>
                </div>

                <div className={`grid grid-cols-2 ${cards("biz").length % 3 === 0 ? "lg:grid-cols-3" : "lg:grid-cols-4"} gap-3 md:gap-5`}>
                    {cards("biz").map((v, i) => {
                        const { tagline, title, text: lede, cta } = v;
                        const open = !!openBiz[v.id];
                        return (
                        <article
                            key={v.id}
                            data-testid={`home-vertical-${v.id}`}
                            className="group relative bg-white border border-[#E5E7EB] p-4 pt-5 md:p-8 md:pt-9 flex flex-col overflow-hidden transition-all duration-300 hover:-translate-y-1 hover:border-[#002B5C] hover:shadow-[0_24px_48px_-20px_rgba(0,43,92,0.25)] focus-within:border-[#002B5C] fade-up"
                            style={{ animationDelay: `${i * 80}ms` }}
                        >
                            {/* Top accent bar — red, scales on hover */}
                            <span
                                aria-hidden="true"
                                className="absolute top-0 left-0 h-[3px] w-12 bg-[#CC0033] transition-all duration-500 ease-out group-hover:w-full"
                            />

                            {/* Watermark numeral. Scaled down on mobile: at 64px
                                it was two thirds the width of a half-screen card. */}
                            <span
                                aria-hidden="true"
                                className="absolute top-2 right-3 md:top-3 md:right-5 font-mono text-[40px] md:text-[64px] leading-none font-semibold text-[#002B5C]/[0.04] group-hover:text-[#002B5C]/[0.07] transition-colors select-none"
                            >
                                {String(i + 1).padStart(2, "0")}
                            </span>

                            {/* Stacked on mobile, side by side from md.
                                Two columns leave ~130px of content width, and a
                                30-character tagline set beside a 44px icon in
                                that space wraps to four lines. */}
                            <div className="relative flex flex-col gap-2 md:flex-row md:items-start md:gap-4">
                                <div className="w-9 h-9 md:w-11 md:h-11 bg-[#002B5C] text-white flex items-center justify-center flex-shrink-0 transition-colors duration-300 group-hover:bg-[#CC0033]">
                                    <HomeIcon name={v.icon} size={20} strokeWidth={1.75} />
                                </div>
                                <div className="overline !text-[10px] !text-[#CC0033] md:mt-1">
                                    {tagline}
                                </div>
                            </div>

                            {/*
                             * The link is on the heading, and its ::after covers
                             * the whole card — so the entire tile is still one
                             * click target, from one anchor, with one thing for
                             * a screen reader to announce.
                             *
                             * It has to be built this way now the card holds a
                             * button: a <button> inside an <a> is invalid HTML,
                             * and browsers recover from it by dropping one of
                             * the two — usually the one you needed.
                             */}
                            <h3 className="relative font-sans font-bold text-lg md:text-2xl text-[#002B5C] mt-4 md:mt-7 tracking-tight leading-tight">
                                <Link
                                    to={safeLink(v.link) || "/what-we-do"}
                                    className="after:absolute after:inset-0 after:content-[''] hover:text-[#CC0033] transition-colors"
                                >
                                    {title}
                                </Link>
                            </h3>

                            {v.coming_soon === "yes" && (
                                <span
                                    data-testid={`home-vertical-coming-soon-${v.id}`}
                                    className="relative mt-2 md:mt-3 inline-flex items-center gap-1.5 bg-[#F59E0B] text-[#002B5C] font-mono uppercase tracking-widest text-[10px] px-2 py-1 self-start"
                                >
                                    <span className="w-1.5 h-1.5 bg-[#002B5C] rounded-full animate-pulse" />
                                    Coming Soon
                                </span>
                            )}

                            {v.id === "training" && <WorkshopBadge name="home" className="relative mt-2 md:mt-3 self-start" />}

                            {/*
                             * The description is collapsed on mobile, never cut.
                             *
                             * Four of these paragraphs are what made this one
                             * section two screens tall. Truncating them would
                             * have hidden the same words with no way to read
                             * them; behind a control, the whole sentence is one
                             * tap away and the default view stays short.
                             *
                             * z-10 lifts the button above the heading's overlay,
                             * or the card's own link would swallow the tap.
                             */}
                            <button
                                type="button"
                                onClick={() => setOpenBiz((o) => ({ ...o, [v.id]: !o[v.id] }))}
                                aria-expanded={open}
                                aria-controls={`biz-lede-${v.id}`}
                                data-testid={`home-vertical-toggle-${v.id}`}
                                className="md:hidden relative z-10 mt-3 -ml-1 self-start inline-flex items-center gap-1 px-1 py-1.5 text-[11px] font-mono uppercase tracking-widest text-[#4B5563] hover:text-[#002B5C]"
                            >
                                {open ? "Less" : "What this is"}
                                <ChevronDown
                                    size={13}
                                    strokeWidth={1.75}
                                    aria-hidden="true"
                                    className={`transition-transform duration-200 ${open ? "rotate-180" : ""}`}
                                />
                            </button>

                            <p
                                id={`biz-lede-${v.id}`}
                                className={`relative text-sm text-[#4B5563] mt-2 md:mt-3 leading-relaxed flex-1 ${open ? "" : "hidden"} md:block`}
                            >
                                {lede}
                            </p>

                            <span className="relative mt-4 md:mt-7 inline-flex items-center gap-1 text-[10px] md:text-xs font-mono uppercase tracking-[0.18em] text-[#002B5C] group-hover:text-[#CC0033] transition-colors self-start">
                                {cta}
                                <ArrowUpRight
                                    size={14}
                                    strokeWidth={2}
                                    className="transition-transform duration-300 group-hover:translate-x-1 group-hover:-translate-y-1"
                                />
                            </span>
                        </article>
                        );
                    })}
                </div>
            </section>
            )}

            {/* E-book platform band — directly below Our Businesses (Oct 2026;
                it used to sit right under the hero). It takes the businesses
                section's `order` and comes after it in the DOM, so the tie keeps
                it beneath wherever the admin drags Our Businesses, and it stays
                in that slot when Our Businesses is hidden. Hidden until an
                `ebook_url` is set in admin. */}
            <div style={{ order: homeOrd("businesses") }}>
                <EbookCta variant="banner" site={site} />
            </div>

            {/* ============== CATEGORIES BENTO (Imprints) ============== */}
            {!hidden.has("home.imprints") && (
            <section style={{ order: homeOrd("imprints") }} className="px-6 md:px-12 lg:px-16 2xl:px-24 3xl:px-40 py-14 md:py-32">
                <div className="flex items-end justify-between mb-7 md:mb-12">
                    <div>
                        <div className="overline">{site.home_imprints_overline || "The Catalogue"}</div>
                        <h2 className="font-serif text-3xl md:text-5xl mt-2 md:mt-3 text-[#002B5C] max-w-2xl leading-tight whitespace-pre-line">
                            {renderRich(site.home_imprints_title || "Five imprints.\nOne scholarly standard.")}
                        </h2>
                    </div>
                    <Link
                        to="/books"
                        data-testid="categories-view-all-link"
                        className="hidden md:inline-flex items-center gap-1 text-sm font-medium border-b border-[#002B5C] pb-0.5 hover:text-[#CC0033] hover:border-[#CC0033] transition-colors"
                    >
                        Browse all <ArrowUpRight size={14} strokeWidth={1.5} />
                    </Link>
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-4 md:gap-5">
                    {cards("imprints").map((imp) => {
                        const name = imp.title;
                        const link = safeLink(imp.link) || "/books";
                        const image = mediaUrl(imp.image) || imp.image;
                        return (
                            <Link
                                key={imp.id || name}
                                to={link}
                                data-testid={`imprint-tile-${imp.id}`}
                                className="group relative block overflow-hidden bg-[#002B5C] border border-[#E5E7EB] aspect-[3/4] hover:border-[#002B5C] transition-colors"
                            >
                                {image && <img
                                    src={image}
                                    alt={name}
                                    className="absolute inset-0 w-full h-full object-cover transition-transform duration-500 group-hover:scale-105"
                                />}
                                <div className="absolute inset-0 bg-gradient-to-t from-[#002B5C]/90 via-[#002B5C]/30 to-transparent" />
                                {/* Titles and Explore links line up across all five tiles:
                                    the title box reserves two lines and bottom-aligns its text
                                    (so one- and two-line names share a baseline), and the tiles
                                    without an Explore link keep the row as invisible spacing
                                    rather than collapsing and riding lower than their neighbours. */}
                                <div className="absolute inset-0 p-5 flex flex-col justify-between text-[#FFFFFF]">
                                    <span className="overline !text-[9px] !text-[#F59E0B]">Imprint</span>
                                    <div>
                                        <h3 className="font-serif text-xl leading-tight min-h-[3.25rem] flex items-end">
                                            {name}
                                        </h3>
                                        <div
                                            /* Hidden while the tile has nowhere
                                               of its own to go. Driven by the
                                               resolved link rather than a list of
                                               keys, so pointing Coffee Table at
                                               its category from Admin reveals the
                                               Explore label with no code change. */
                                            aria-hidden={link === "/books"}
                                            className={`mt-3 inline-flex items-center gap-1 text-[11px] font-mono uppercase tracking-widest border-b border-[#F59E0B] pb-0.5 text-[#F59E0B] ${link === "/books" ? "invisible" : ""}`}
                                        >
                                            Explore
                                            <ArrowUpRight size={11} strokeWidth={1.5} />
                                        </div>
                                    </div>
                                </div>
                            </Link>
                        );
                    })}
                </div>
            </section>
            )}

            {/* ============== GIFTING BANNER ==============
                A photograph the admin uploads. Sits in the ordinary section
                order, so it can be dragged anywhere on the page or hidden from
                Admin → Pages like any other block, and it renders nothing at
                all until an image is uploaded and the switch is on. */}
            {/* order -2 puts it ahead of the hero, which sits at -1. That is the
                most prominent slot on the site and a marketing decision, so it
                is a setting rather than a constant. */}
            {!hidden.has("home.gifting_banner") && (
                <section
                    style={{
                        order:
                            site?.hamper_banner?.position === "above_hero"
                                ? -2
                                : homeOrd("gifting_banner"),
                    }}
                >
                    <HamperBanner banner={site?.hamper_banner} />
                </section>
            )}

            {/* ============== MEET ASTERISK (AI agent strip) ============== */}
            {!hidden.has("home.asterisk") && (
                <div style={{ order: homeOrd("asterisk") }}>
                    <AsteriskStrip site={site} />
                </div>
            )}

            {/* ============== SECTIONS THE TEAM ADDED (Admin → Pages → Homepage) ============== */}
            {custom.map((x) => (hidden.has(`home.${customKey(x.id)}`) ? null : (
                <div key={x.id} style={{ order: homeOrd(customKey(x.id)) }}><HomeCustomSection s={x} rich={renderRich} /></div>
            )))}

            {/* ============== WORKSHOP TICKET + WHAT'S NEW ============== */}
            {showTicket && (
                <div style={{ order: homeOrd("workshop_ticket") }}>
                    <TicketSection ws={ticket} site={site} heading={whatsNew?.heading} items={(whatsNew?.items || []).filter((x) => !x.live)} />
                </div>
            )}

            {/* ============== HOT OFF PRESS (new releases) ============== */}
            {!hidden.has("home.hot_off_press") && newReleasesRow.length > 0 && (
            <section style={{ order: homeOrd("hot_off_press") }} className="px-6 md:px-12 lg:px-16 2xl:px-24 3xl:px-40 py-12 md:py-28 bg-[#F5F7FA] border-y border-[#E5E7EB]">
                <div className="flex items-end justify-between mb-7 md:mb-12">
                    <div>
                        <div className="overline">{site.home_hot_overline || "Hot Off the Press"}</div>
                        <h2 className="font-serif text-3xl md:text-5xl mt-2 md:mt-3 text-[#002B5C] leading-tight whitespace-pre-line">
                            {renderRich(site.home_hot_title || "New this season.")}
                        </h2>
                    </div>
                    <Link
                        to="/books?new_release=true"
                        data-testid="new-releases-view-all-link"
                        className="hidden md:inline-flex items-center gap-1 text-sm font-medium border-b border-[#002B5C] pb-0.5 hover:text-[#CC0033] hover:border-[#CC0033] transition-colors"
                    >
                        View all new titles <ArrowUpRight size={14} strokeWidth={1.5} />
                    </Link>
                </div>
                {/* Festive offer, when one is live — right above the new books. */}
                <PromoBar className="mb-6 md:mb-8" />
                <BookRail books={newReleasesRow} label="New this season" onNearEnd={loadMoreHot} loadingMore={hotLoading} />
            </section>
            )}

            {/* ============== SOLUTIONS ============== */}
            {!hidden.has("home.solutions") && (
            <section style={{ order: homeOrd("solutions") }} className="px-6 md:px-12 lg:px-16 2xl:px-24 3xl:px-40 py-14 md:py-32">
                <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 md:gap-10">
                    <div className="lg:col-span-4">
                        <div className="overline">{site.home_solutions_overline || "Solutions"}</div>
                        <h2 className="font-serif text-3xl md:text-5xl mt-2 md:mt-3 text-[#002B5C] leading-tight whitespace-pre-line">
                            {renderRich(site.home_solutions_title || "We work with the institutions shaping tomorrow.")}
                        </h2>
                        <p className="mt-6 text-[#4B5563] text-sm leading-relaxed whitespace-pre-line">
                            {site.home_solutions_body ||
                                "We collaborate with professionals and scholars to curate opinion-building books that empower readers and users to gain a competitive edge."}
                        </p>
                        <Link
                            to="/contact"
                            data-testid="solutions-contact-link"
                            className="mt-8 inline-flex items-center gap-2 border-b border-[#002B5C] pb-0.5 text-sm font-medium hover:text-[#CC0033] hover:border-[#CC0033] transition-colors"
                        >
                            Talk to our institutional team
                            <ArrowUpRight size={14} strokeWidth={1.5} />
                        </Link>
                    </div>
                    <div className="lg:col-span-8 grid grid-cols-1 md:grid-cols-2 gap-5">
                        {cards("solutions").map((s, i) => {
                            const n = i + 1;
                            const { tagline, title, text } = s;
                            return (
                            <div
                                key={s.id || s.title}
                                data-testid={`solution-card-${s.title.toLowerCase().replace(/\s+/g, "-")}`}
                                className="group relative bg-white border border-[#E5E7EB] p-8 pt-9 flex flex-col overflow-hidden transition-all duration-300 hover:-translate-y-1 hover:border-[#002B5C] hover:shadow-[0_24px_48px_-20px_rgba(0,43,92,0.25)] fade-up"
                                style={{ animationDelay: `${i * 80}ms` }}
                            >
                                <span
                                    aria-hidden="true"
                                    className="absolute top-0 left-0 h-[3px] w-12 bg-[#CC0033] transition-all duration-500 ease-out group-hover:w-full"
                                />
                                <span
                                    aria-hidden="true"
                                    className="absolute top-3 right-5 font-mono text-[64px] leading-none font-semibold text-[#002B5C]/[0.04] group-hover:text-[#002B5C]/[0.07] transition-colors select-none"
                                >
                                    {String(n).padStart(2, "0")}
                                </span>

                                <div className="relative flex items-start gap-4">
                                    <div className="w-11 h-11 bg-[#002B5C] text-white flex items-center justify-center transition-colors duration-300 group-hover:bg-[#CC0033]">
                                        <HomeIcon name={s.icon} size={20} strokeWidth={1.75} />
                                    </div>
                                    <div className="overline !text-[10px] !text-[#CC0033] mt-1">
                                        {tagline}
                                    </div>
                                </div>

                                <h3 className="relative font-sans font-bold text-2xl text-[#002B5C] mt-7 tracking-tight leading-tight">
                                    {title}
                                </h3>
                                <p className="relative text-sm text-[#4B5563] mt-3 leading-relaxed flex-1">
                                    {text}
                                </p>
                            </div>
                            );
                        })}
                    </div>
                </div>
            </section>
            )}

            {/* ============== READING LISTS (Browse by need) ==============
                Phones: one swipeable row (82% wide cards, snap), so four tall
                cards don't push Bestsellers a screen and a half down. Laptops:
                four across. Same card as /reading-lists. */}
            {!hidden.has("home.reading_lists") && rlists.length > 0 && (
                <section style={{ order: homeOrd("reading_lists") }} className="py-10 md:py-20 border-t border-[#E5E7EB]" data-testid="home-reading-lists">
                    <div className="px-6 md:px-12 lg:px-16 2xl:px-24 3xl:px-40 flex items-end justify-between gap-4 mb-6 md:mb-10">
                        <div>
                            <div className="overline">{site.home_rlists_overline || "Browse by need"}</div>
                            <h2 className="font-serif text-3xl md:text-5xl text-[#002B5C] mt-2 leading-tight">{site.home_rlists_title || "Reading lists"}</h2>
                        </div>
                        <Link to="/reading-lists" className="hidden md:inline-flex items-center gap-1 text-sm font-medium border-b border-[#002B5C] pb-0.5 hover:text-[#CC0033] hover:border-[#CC0033]">
                            All reading lists <ArrowUpRight size={14} strokeWidth={1.5} />
                        </Link>
                    </div>
                    <div className="flex md:grid md:grid-cols-2 xl:grid-cols-4 gap-4 md:gap-6 overflow-x-auto md:overflow-visible snap-x snap-mandatory scroll-px-6 px-6 md:px-12 lg:px-16 2xl:px-24 3xl:px-40 pb-2 [scrollbar-width:none]">
                        {rlists.map((l, i) => (
                            <ReadingListCard key={l.slug} l={l} i={i} headingLevel={3} className="snap-start flex-shrink-0 w-[82%] sm:w-[60%] md:w-auto" />
                        ))}
                    </div>
                    <div className="md:hidden px-6 mt-4">
                        <Link to="/reading-lists" className="text-sm font-medium border-b border-[#002B5C] pb-0.5">All reading lists →</Link>
                    </div>
                </section>
            )}

            {/* ============== BESTSELLERS ============== */}
            {!hidden.has("home.bestsellers") && bestsellersEnabled && carouselBooks.length > 0 && (
                <section style={{ order: homeOrd("bestsellers") }} className="px-6 md:px-12 lg:px-16 2xl:px-24 3xl:px-40 py-12 md:py-28 border-t border-[#E5E7EB]">
                    <div className="flex items-end justify-between mb-7 md:mb-12">
                        <div>
                            <div className="overline">{site.home_bestsellers_overline || "Bestsellers"}</div>
                            <h2 className="font-serif text-3xl md:text-5xl mt-2 md:mt-3 text-[#002B5C] leading-tight whitespace-pre-line">
                                {renderRich(site.home_bestsellers_title || "What leaders are reading.")}
                            </h2>
                        </div>
                        <Link
                            to="/books?bestseller=true"
                            data-testid="bestsellers-view-all-link"
                            className="hidden md:inline-flex items-center gap-1 text-sm font-medium border-b border-[#002B5C] pb-0.5 hover:text-[#CC0033] hover:border-[#CC0033] transition-colors"
                        >
                            View all bestsellers <ArrowUpRight size={14} strokeWidth={1.5} />
                        </Link>
                    </div>
                    <BestsellerCarousel books={carouselBooks} speed={bestsellersSpeed} />
                </section>
            )}

            {/* ============== TESTIMONIALS (carousel) ============== */}
            {!hidden.has("home.stores") && stores.length > 0 && (
                <div style={{ order: homeOrd("stores") }}>
                    <StoreStrip stores={stores} title={site.home_stores_title || "Also available on"} subtitle={site.home_stores_subtitle || "Find Oakbridge titles on your favourite store"} speed={Number(site.home_stores_speed) || 30} />
                </div>
            )}
            {/* ============== READER FEEDBACK ==============
                From the first approved answer; a carousel from three. */}
            {!hidden.has("home.reader_feedback") && readerFb.length >= READER_FB_MIN && (
                <div style={{ order: homeOrd("reader_feedback") }}>
                    <TestimonialsCarousel
                        items={readerFb}
                        overline={site.home_reader_feedback_overline || "Reader feedback"}
                        title={site.home_reader_feedback_title || "What our readers tell us."}
                        testid="reader-feedback"
                        carouselFrom={READER_FB_CAROUSEL}
                    />
                </div>
            )}
            {!hidden.has("home.testimonials") && testimonials.length > 0 && (
                <div style={{ order: homeOrd("testimonials") }}>
                    <TestimonialsCarousel
                        items={testimonials}
                        overline={site.home_testimonials_overline}
                        title={site.home_testimonials_title}
                    />
                </div>
            )}

            {/* ============== EDITORIAL CTA (Manifesto) ============== */}
            {!hidden.has("home.manifesto") && (
            /* Bottom padding is deliberately lighter than the top.
             *
             * This section is navy and the footer directly beneath it is the
             * same navy, so nothing marks the join — the two paddings simply
             * add up into one tall column of empty colour. It was pb-32 here
             * plus pt-20 on the footer: 208px of nothing on a desktop screen,
             * reading as a gap in the page rather than as breathing room.
             *
             * Not zero, and not asymmetric only when last: the admin can
             * reorder home sections, so this may sit above a light section
             * instead, where it needs real space beneath it. 64px works in
             * both places. */
            <section style={{ order: homeOrd("manifesto") }} className="relative px-6 md:px-12 lg:px-16 2xl:px-24 3xl:px-40 pt-14 pb-10 md:pt-32 md:pb-16 bg-[#002B5C] text-[#FFFFFF] overflow-hidden">
                <div className="relative z-10 max-w-3xl">
                    <div className="overline !text-white/50">{site.home_manifesto_overline || "Manifesto"}</div>
                    {/* *word* lights up amber here, red elsewhere: red on navy is unreadable. */}
                    <p className="font-serif text-2xl md:text-5xl mt-4 md:mt-6 leading-tight whitespace-pre-line">
                        {renderRich(site.home_manifesto_text || CONTENT_DEFAULTS.home_manifesto_text, "text-[#F59E0B] not-italic")}
                    </p>
                    <div className="mt-5 md:mt-8 font-mono text-sm text-white/60">{site.home_manifesto_by || CONTENT_DEFAULTS.home_manifesto_by}</div>
                </div>
                <div className="absolute inset-0 opacity-20 pointer-events-none">
                    <div className="grid grid-cols-12 h-full">
                        {Array.from({ length: 12 }).map((_, i) => (
                            <div key={`grid-col-${i}`} className="border-l border-white/20" />
                        ))}
                    </div>
                </div>
            </section>
            )}
        </div>
    );
}
