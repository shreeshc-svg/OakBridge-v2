import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { isPrerender } from "./runtime";

/**
 * Build-time data snapshot, so hydration matches the prerendered HTML.
 *
 * THE BUG THIS FIXES (measured on www.oakbridge.in, 2026-09-29)
 *
 * Every public route is rendered to static HTML by scripts/prerender.js AFTER
 * its API calls have returned, and the browser then calls hydrateRoot() on that
 * markup. But every component started from EMPTY state (`useState([])`, then a
 * fetch in useEffect), so React's first client render had no nav items, no
 * footer columns, no hero slides, no books — and did not match the markup it
 * was handed. React 19 answers that with error #418 (logged on /, /about and
 * /books alike), throws the server HTML away and re-renders the whole page from
 * the empty state, and the data then pours back in. Visitors saw the page
 * blank out and rebuild; PageSpeed saw it as CLS 0.36–0.5 and, on desktop,
 * NO_LCP (the largest element was removed and replaced mid-load).
 *
 * THE MECHANISM
 *
 *   1. While prerendering, useBootState() records each value it renders into
 *      window.__BOOT_DATA__ — in a LAYOUT effect, i.e. in the same task as the
 *      DOM commit, so the snapshot and the markup can never be captured out of
 *      step with each other.
 *   2. prerender.js serialises that object into
 *      <script id="__BOOT__" type="application/json"> in the SAME evaluate()
 *      call that reads outerHTML, for the same reason.
 *   3. In the browser, useBootState() starts from that snapshot, so the first
 *      client render is the prerendered page, hydration succeeds, and nothing
 *      moves. The component's own fetch still runs and replaces the snapshot
 *      with live data a moment later — the snapshot is never the final word.
 *
 * KEYS ARE PER CONSUMER ("footer:site", "cart:site", "home:site"), not shared.
 * Three components each fetch /site-content on their own schedule; a shared key
 * would hold whichever wrote last, and a component whose own fetch had failed
 * would then hydrate with data it never rendered. Duplicate JSON compresses to
 * almost nothing under gzip; a wrong snapshot costs the whole fix.
 *
 * A page without a snapshot (app-shell.html, or any key this page's prerender
 * didn't record) gets `undefined` back and falls through to the component's
 * normal default — exactly the behaviour before this file existed.
 */

let snapshot;

function readSnapshot() {
    if (snapshot !== undefined) return snapshot;
    snapshot = {};
    if (typeof document === "undefined") return snapshot;
    try {
        const el = document.getElementById("__BOOT__");
        if (el) snapshot = JSON.parse(el.textContent) || {};
    } catch {
        // A corrupt snapshot must never break the page — it only costs the
        // hydration match, which is where every page was before this existed.
        snapshot = {};
    }
    return snapshot;
}

/*
 * Address parts that say where a visitor came from, not what they asked for:
 * /books?utm_source=email (every "Choose your books" button in our emails) and
 * /books?srsltid=… (Google's free listings) are the plain bookstore.
 */
const TRACKING = /^(utm_\w+|gclid|gbraid|wbraid|fbclid|msclkid|srsltid|_gl|ref|oak_auto|mc_cid|mc_eid)$/i;
export function pageQuery(search) {
    const p = new URLSearchParams(search || "");
    [...p.keys()].forEach((k) => { if (TRACKING.test(k)) p.delete(k); });
    return p.toString();
}

/**
 * The host serves the same prerendered /books file for /books?search=tax. That
 * markup is the whole shop, not what was asked for, so there is nothing to
 * hydrate: index.js draws such a page from scratch instead (it was hydrated,
 * failed, and was drawn twice — React #418). public/index.html hides the wrong
 * list until then.
 */
export const servedForAnotherQuery = (loc) => /^\/books\/?$/.test(loc.pathname) && pageQuery(loc.search) !== "";

/** The value the prerenderer rendered for `key`, or undefined. */
export function bootRead(key) {
    return readSnapshot()[key];
}

/**
 * True when this page arrived with a snapshot for `key` — i.e. the data is
 * already on screen and this mount is a hydration, not a fresh load.
 *
 * Pages use it to skip the "reset and show Loading…" step their fetch effect
 * normally starts with. Without that, a correct hydration was immediately
 * followed by the page blanking itself to refetch what it already had — the
 * same layout shift by another route. The fetch itself still runs, quietly,
 * so live prices and stock replace the build-time copy.
 */
export function bootHas(key) {
    return bootRead(key) !== undefined;
}

/*
 * In a real browser the snapshot is kept UP TO DATE with what is on screen.
 *
 * It used to stay as the last deploy left it. So Home → a book → back to Home
 * started again from build-time content and swapped to today's a moment later:
 * every return visit to a page flickered through an older version of it
 * (reported 30 Dec 2026). Now a page reopens with what it last showed.
 *
 * Empty values are forgotten, not remembered: "nothing yet" recorded under a
 * key would make bootHas() say the data is already on screen.
 */
const isEmpty = (v) => v === undefined || v === null || (typeof v === "object" && Object.keys(v).length === 0);
function remember(key, value) {
    const s = readSnapshot();
    if (isEmpty(value)) delete s[key];
    else s[key] = value;
}

/** Record `value` for `key`: into the page being prerendered, or (browser) for the next visit to this page. */
export function bootWrite(key, value) {
    if (typeof window === "undefined") return;
    if (!isPrerender()) { remember(key, value); return; }
    const store = (window.__BOOT_DATA__ = window.__BOOT_DATA__ || {});
    if (value === undefined) delete store[key];
    else store[key] = value;
}

/**
 * useState that starts from the prerender snapshot and records what it renders.
 * Drop-in: same [value, setValue] pair, same default when there is no snapshot.
 */
export function useBootState(key, initial) {
    const [value, setValue] = useState(() => {
        const b = bootRead(key);
        if (b !== undefined) return b;
        return typeof initial === "function" ? initial() : initial;
    });
    // When only the KEY changed (book A's page becoming book B's), `value` is
    // still A's: writing it would file A under B. Wait for B's own value.
    const last = useRef(key);
    useLayoutEffect(() => {
        if (last.current === key || isPrerender()) bootWrite(key, value);
        last.current = key;
    }, [key, value]);
    return [value, setValue];
}

/**
 * False on the render that hydrates, true from the next one on.
 *
 * For per-visitor state that the build can never know — the cart badge reads
 * localStorage, and the prerendered page was captured with an empty cart. The
 * first render must show what the markup shows; the real value follows one
 * frame later.
 */
export function useHydrated() {
    const [hydrated, setHydrated] = useState(false);
    useEffect(() => setHydrated(true), []);
    return hydrated;
}
