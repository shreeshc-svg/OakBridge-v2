// Central registry of hideable page sections. Keys are "page.section".
// Used by the admin visibility panel and checked by each page at render time.
export const SECTION_REGISTRY = [
    {
        page: "Homepage",
        slug: "home",
        // This list must stay in the same order as HOME_DEFAULT_ORDER, just
        // below. It is what the admin panel shows on a site that has never
        // saved an order, and the storefront reads the other one — so when they
        // disagree, the panel lies about the live page. They disagreed until
        // September 2026: the registry led with the gift hamper banner and the
        // page led with Our Businesses. test-section-order.mjs now asserts it.
        items: [
            { key: "home.hero_carousel", label: "Book banner (hero highlights)" },
            { key: "home.main_hero", label: "Main hero (headline, photo, numbers)" },
            { key: "home.stores", label: "Available on — store logos" },
            { key: "home.asterisk", label: "Meet Asterisk — AI agent strip" },
            { key: "home.workshop_ticket", label: "Workshop ticket + What's new (while a workshop is on sale)" },
            { key: "home.businesses", label: "Our Businesses" },
            { key: "home.gifting_banner", label: "Gift Hamper Banner" },
            { key: "home.imprints", label: "Imprints (Five Imprints)" },
            { key: "home.hot_off_press", label: "Hot Off the Press" },
            { key: "home.solutions", label: "Solutions" },
            { key: "home.reading_lists", label: "Reading lists (Browse by need)" },
            { key: "home.bestsellers", label: "Bestsellers" },
            { key: "home.reader_feedback", label: "Reader feedback (approved 4–5★ customer feedback)" },
            { key: "home.testimonials", label: "Testimonials" },
            { key: "home.manifesto", label: "Manifesto quote" },
        ],
    },
    {
        page: "Events",
        slug: "events",
        items: [
            { key: "events.flagship", label: "Flagship Events" },
            { key: "events.experiences", label: "The Experience" },
            { key: "events.summit_highlights", label: "Summit Highlights (photos & videos)" },
            { key: "events.summit_speakers", label: "Summit Speakers" },
            { key: "events.who_attends", label: "Who Attends" },
            { key: "events.vidhi_highlights", label: "Vidhi Utsav Highlights (photos & videos)" },
            { key: "events.vidhi_speakers", label: "Vidhi Utsav Speakers" },
            { key: "events.cta", label: "Get Involved (CTA)" },
        ],
    },
    {
        page: "Careers",
        slug: "careers",
        items: [
            { key: "careers.roles", label: "Open roles list" },
            { key: "careers.form", label: "Application form" },
        ],
    },
    {
        page: "Author Submissions",
        slug: "submissions",
        items: [{ key: "submissions.guidelines", label: "‘What we look for’ sidebar" }],
    },
    {
        page: "Contact",
        slug: "contact",
        items: [
            { key: "contact.form", label: "Contact form" },
            { key: "contact.details", label: "Address & direct lines" },
        ],
    },
    {
        page: "Media & Gallery",
        slug: "media",
        items: [{ key: "media.gallery", label: "Gallery grid" }],
    },
    // "Book Page" used to live here. Its only hideable section was the desk-copy
    // CTA, and desk copies were retired in August 2026, so the whole group went
    // with it rather than leaving an empty page in the visibility panel.
    {
        page: "About",
        slug: "about",
        items: [{ key: "about.timeline", label: "Timeline (the mountain road)" }],
    },
];

/*
 * Default top-to-bottom order of the reorderable homepage sections. Admin can
 * override it via Admin → Pages → Section order & visibility, which saves
 * `home_section_order`.
 *
 * This used to live in Home.jsx, with a third hand-copied duplicate inside
 * test-section-order.mjs — so the test that was meant to prove the registry and
 * the page agree was really comparing the registry against a copy of itself.
 * One exported constant, imported by all three.
 */
export const HOME_DEFAULT_ORDER = [
    "hero_carousel",
    "main_hero",
    "stores",
    "asterisk",
    "workshop_ticket",
    "businesses",
    "gifting_banner",
    "imprints",
    "hot_off_press",
    "solutions",
    "reading_lists",
    "bestsellers",
    "reader_feedback",
    "testimonials",
    "manifesto",
];

// Resolve a page's section order for the storefront. `saved` is the page's
// <slug>_section_order setting (bare keys, e.g. "imprints"). Returns the ordered
// list of bare keys, appending any new/missing sections in their default order.
// The legacy single "flagship" key expands to the provided flagshipKeys.
/*
 * Where a section added later should land in an order saved BEFORE it existed,
 * when "after its earlier neighbour in the defaults" would be wrong. Reading
 * lists (Dec 2026) belong directly above Bestsellers; the live saved order puts
 * Solutions near the bottom, so the default rule would have buried them there.
 */
// Meet Asterisk (Dec 2026): straight under the hero on a site whose saved order
// predates it — the live order puts Hot Off the Press second.
export const HOME_ANCHORS = { reading_lists: { before: "bestsellers" }, asterisk: { before: "hot_off_press" },
    // The main hero was pinned right under a leading carousel, else on top (until Dec 2026).
    // An order saved before it could be moved must keep showing exactly that.
    main_hero: { top: "hero_carousel" } };
/*
 * Events (Dec 2026): each event's highlights sit directly ABOVE its speakers,
 * i.e. below that event's listing card. The live saved order runs
 * "flagship:<event>, <event>_speakers", so without the anchor the "nearest
 * earlier default" rule would put the highlights after the speakers.
 */
export const EVENTS_ANCHORS = {
    summit_highlights: { before: "summit_speakers" },
    vidhi_highlights: { before: "vidhi_speakers" },
};

export function resolveSectionOrder(defaultBareKeys, saved, flagshipKeys = [], anchors = {}) {
    const expand = (k) => (k === "flagship" && flagshipKeys.length ? flagshipKeys : [k]);
    const savedExp = (Array.isArray(saved) ? saved : []).flatMap(expand);
    const known = new Set(defaultBareKeys);
    const order = savedExp.filter((k) => known.has(k));

    /*
     * A section added to the code AFTER someone saved an order for this page is
     * not in `saved`. Appending it — which is what this did — drops every new
     * section at the very bottom of the page, below the footer-adjacent blocks,
     * which is the worst position on the page and the least likely one intended.
     * The gifting banner landed there: added second in the defaults, rendered
     * last, because the stored order predated it.
     *
     * Instead, put it back where the defaults say it belongs, relative to the
     * neighbours that ARE in the saved order. The admin's arrangement of the
     * sections they know about is untouched; only the new one is placed.
     */
    for (const key of defaultBareKeys) {
        if (order.includes(key)) continue;
        const lead = anchors[key]?.top;
        if (lead) {
            order.splice(order[0] === lead ? 1 : 0, 0, key);
            continue;
        }
        const before = anchors[key]?.before;
        if (before && order.includes(before)) {
            order.splice(order.indexOf(before), 0, key);
            continue;
        }
        const want = defaultBareKeys.indexOf(key);
        // The nearest earlier default that survived into the saved order tells us
        // who this should sit after.
        let at = 0;
        for (let i = want - 1; i >= 0; i--) {
            const idx = order.indexOf(defaultBareKeys[i]);
            if (idx !== -1) {
                at = idx + 1;
                break;
            }
        }
        order.splice(at, 0, key);
    }
    return order;
}

// A Set of hidden section keys from the settings object.
export function hiddenSet(settings) {
    return new Set(Array.isArray(settings?.hidden_sections) ? settings.hidden_sections : []);
}
