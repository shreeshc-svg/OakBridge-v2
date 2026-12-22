/**
 * Which link brought this visitor, remembered until they buy.
 *
 * WHY IT IS STORED RATHER THAN READ AT CHECKOUT
 *
 * The UTM tags are on the landing URL — the email link, the ad, the post. By
 * the time somebody reaches /checkout they have clicked through four pages and
 * the query string is long gone, so reading it there returns nothing and every
 * order looks like it came from nowhere.
 *
 * WHY sessionStorage AND NOT A COOKIE
 *
 * This is not consent-gated, so it has to be defensible without consent: it is
 * first-party, it holds no identifier and nothing about the person, it dies
 * when the tab closes, and it exists only to attach a campaign name to an order
 * the visitor is placing anyway. A persistent cookie doing cross-visit
 * attribution would be a different thing and would need asking about.
 *
 * FIRST TOUCH WINS
 *
 * Once a source is recorded it is not overwritten. Somebody who arrives from
 * the nudge email, wanders off, and comes back through a Google search is still
 * a sale the email produced; letting the last click claim it would quietly
 * credit organic for work the campaign did.
 */

import { allows } from "./consent";

const KEY = "oakbridge_attribution";
// 30-day memory of the first source — ONLY for visitors who accepted analytics
// cookies (Oct 2026). Without it, someone who came from an email, left, and
// bought the next day was credited to "Direct". Everyone else keeps the
// session-only behaviour described above.
const PERSIST_KEY = "oakbridge_attribution_30d";
const PERSIST_MS = 30 * 86400000;
// Set on any browser where a staff account has signed in: their own browsing
// is not a customer visit. Not personal data — just "this is a staff device".
const STAFF_KEY = "oakbridge_staff";

function persisted() {
    try {
        if (!allows("analytics")) {
            localStorage.removeItem(PERSIST_KEY); // consent withdrawn: forget it
            return null;
        }
        const p = JSON.parse(localStorage.getItem(PERSIST_KEY) || "null");
        if (!p || !p.value || !(Number(p.expires) > Date.now())) {
            localStorage.removeItem(PERSIST_KEY);
            return null;
        }
        return p.value;
    } catch {
        return null;
    }
}

function persist(value) {
    try {
        if (allows("analytics") && !persisted()) {
            localStorage.setItem(PERSIST_KEY, JSON.stringify({ value, expires: Date.now() + PERSIST_MS }));
        }
    } catch {
        /* storage full / private mode: session-only, as before */
    }
}

// What THIS session has counted so far — see "PEOPLE, NOT MACHINES" below.
const COUNTED_KEY = "oakbridge_counted";

/**
 * Called by AuthContext when a staff account is signed in on this browser.
 * Marks the browser so it is never counted again. If this session had not been
 * counted yet, whatever was waiting is thrown away and it never will be. If it
 * had, the counted visit (and its steps) is returned so the caller can take it
 * back with the signed-in POST /t/unvisit — the "first visit from a staff
 * browser" gap. Returns null when there is nothing to undo (or it was undone).
 */
export function markStaffBrowser() {
    try {
        localStorage.setItem(STAFF_KEY, "1");
    } catch {
        /* storage blocked: this page load is still stopped below */
    }
    try {
        // The saved copy matters too: marked staff in ANOTHER tab, this tab's
        // reload never starts counting, but its earlier visit still needs undoing.
        const was = session || savedSession();
        if (!was) return null;
        const counted = was.state === "person";
        session = { ...was, state: "staff" };
        saveSession();
        stopWatching();
        queue = [];
        return counted ? { ...sourceOf(was), path: was.path, at: was.at, steps: was.steps, proven: 1 } : null;
    } catch {
        return null;
    }
}

export const isStaffBrowser = () => {
    try {
        return localStorage.getItem(STAFF_KEY) === "1";
    } catch {
        return false;
    }
};

// "ref" = a partner's code from a share link (?ref=KANNAN10). Kept with the
// order, credits the partner, and pre-fills their discount at checkout.
const FIELDS = ["utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "ref"];

/** Read the tags off the current URL, once, and keep them for the session. */
export function captureAttribution() {
    try {
        const params = new URLSearchParams(window.location.search);
        const found = {};
        for (const f of FIELDS) {
            let v = (params.get(f) || "").trim().slice(0, 120);
            if (f === "ref") v = v.toUpperCase().replace(/[^A-Z0-9_-]/g, "").slice(0, 24);
            if (v) found[f] = v;
        }
        // A referrer is worth keeping even with no tags on the URL — it is how
        // an untagged link from a blog or a forum still gets credited.
        const ref = (document.referrer || "").trim();
        if (ref && !ref.startsWith(window.location.origin)) {
            found.referrer = ref.slice(0, 200);
        }
        if (sessionStorage.getItem(KEY)) return readAttribution(); // first touch wins
        if (!Object.keys(found).length) {
            // A plain return visit (typed URL, bookmark): with consent, carry
            // the source remembered from the first visit, as analytics tools do
            // for "direct" sessions.
            const back = persisted();
            if (!back) return null;
            const value = { ...back, returning: true };
            sessionStorage.setItem(KEY, JSON.stringify(value));
            return value;
        }
        const value = persisted() ? { ...persisted(), returning: true } : { ...found, landed_at: new Date().toISOString() };
        sessionStorage.setItem(KEY, JSON.stringify(value));
        persist(value);
        return value;
    } catch {
        return null; // private mode, or a URL we cannot parse
    }
}

export function readAttribution() {
    try {
        const raw = sessionStorage.getItem(KEY);
        return raw ? JSON.parse(raw) : null;
    } catch {
        return null;
    }
}

/*
 * PEOPLE, NOT MACHINES (Dec 2026)
 *
 * Company mail-security scanners open every link of a campaign in a real,
 * headful browser seconds after it is sent, and crawlers with ordinary user
 * agents open hundreds of pages, one page per "session". All of that was being
 * counted as visits. So arriving is no longer enough: a session counts once
 * someone behaves like a person —
 *
 *   - they scroll, tap, click or type (PROOF_EVENTS, browser-made events only), or
 *   - the site has been VISIBLE for 5 seconds in total (PROOF_MS). Background
 *     time does not count; moving between pages of the site does not reset it.
 *     NOT for a visit from a campaign email: some scanners keep the page open
 *     longer than that (22 Dec 2026: 19 "people" from about 8 real clicks), so
 *     there only a scroll, tap, click or key will do.
 *
 * Until then the visit, the shopping steps and the Academy counts wait in
 * memory. Proof sends them in the order they happened; no proof, and they are
 * dropped. What is sent describes the ARRIVAL page and source, noted at arrival.
 *
 * ONE VERDICT PER SESSION, decided when the page goes away
 *
 * An unproven session tells the server "machine" on `pagehide` — not when the
 * tab is hidden. On a phone people switch apps and come back all the time, so
 * hidden is not an ending. The price: a tab the phone kills in the background
 * is counted as nothing at all, so "Machines, left out" is a floor, never an
 * exaggeration.
 *
 * `pagehide` is not always an ending either: back/forward cache (every browser,
 * iPhones most of all) brings the page back to life, and Forward after a quick
 * Back loads it again in the same tab. So proof is still watched for after the
 * machine message, and if it comes, the visit carries `machine_at` and the
 * server takes that machine back. Whatever the order, one session ends up
 * counted once.
 *
 * session.state:
 *   waiting  no proof yet
 *   machine  left without proof (server told at machine_at); may still prove it
 *   scanner  the server had already judged this click automatic (?oak_auto=1);
 *            final — nothing in this session counts
 *   person   proven, visit sent
 *   staff    a staff account signed in; nothing (more) counts
 *
 * It lives in sessionStorage, holds no identifier, and dies with the tab. Where
 * storage is blocked it lives in memory instead: one page load is then the session.
 */
const PROOF_MS = 5000;
// `scroll` is deliberately not here: browsers mark a scroll made by a SCRIPT as
// trusted too, and this site scrolls itself (route changes, restored position).
// A person's scroll always starts with one of these — wheel, finger, scrollbar
// or key. Mouse MOVES are out for the same reason: a window opening under a
// resting pointer gets one without anybody there. `click` covers assistive
// technology, which clicks without a pointer.
const PROOF_EVENTS = ["pointerdown", "touchstart", "wheel", "keydown", "click"];
const LISTEN = { passive: true, capture: true };
const QUEUE_MAX = 40; // far more than a page produces before anybody has touched it

let base = ""; // API address, set by sendVisitBeacon
let session = null; // null = not counting (staff, automated browser, not started)
let queue = []; // jobs waiting for proof, oldest first
const asked = new Set(); // oncePerSession flags already waiting or sent on this page load
let visibleMs = 0;
let visibleFrom = null; // performance.now() while the page is on screen
let timer = null;

const memory = new Map();
const read = (k) => {
    if (memory.has(k)) return memory.get(k);
    try {
        return sessionStorage.getItem(k);
    } catch {
        return null;
    }
};
const write = (k, v) => {
    try {
        sessionStorage.setItem(k, v);
    } catch {
        memory.set(k, v);
    }
};

function savedSession() {
    try {
        const c = JSON.parse(read(COUNTED_KEY) || "null");
        // No `state` = left by the version before this rule, in a tab that has
        // since reloaded: start over, so the session is judged by the new rule.
        return c && c.state ? c : null;
    } catch {
        return null;
    }
}

const saveSession = () => write(COUNTED_KEY, JSON.stringify(session));
const sourceOf = ({ utm_source, utm_medium, utm_campaign, ref, referrer }) => ({ utm_source, utm_medium, utm_campaign, ref, referrer });

/**
 * Note where this session arrived, once. False while there is no arrival to
 * note: the page an email's "unsubscribe" link opens is not a visit to the shop
 * (scanners open it for every recipient). Someone who goes on from there
 * arrives at the page they went on to, and their 5 seconds start there.
 */
function noteArrival() {
    if (session.path) return true;
    const path = window.location.pathname;
    if (/^\/unsubscribe\/?$/i.test(path)) return false;
    const { search } = window.location;
    const mail = /[?&]utm_source=email(&|$)/.test(search) && /[?&]utm_medium=campaign(&|$)/.test(search);
    session = { ...session, ...beaconFields(), path: path.slice(0, 120), ...(mail ? { mail: 1 } : {}) };
    saveSession();
    visibleMs = 0;
    if (visibleFrom !== null) visibleFrom = performance.now();
    return true;
}

function startClock() {
    if (session?.mail) return; // time is no proof there (see above)
    if (visibleFrom !== null || document.visibilityState === "hidden") return;
    visibleFrom = performance.now();
    timer = setTimeout(onTimer, Math.ceil(PROOF_MS - visibleMs));
}

function stopClock() {
    clearTimeout(timer);
    if (visibleFrom !== null) visibleMs += performance.now() - visibleFrom;
    visibleFrom = null;
}

function onTimer() {
    try {
        stopClock();
        if (!noteArrival()) visibleMs = 0; // still on /unsubscribe: look again in 5 s
        if (visibleMs >= PROOF_MS && !session.mail) prove();
        else startClock();
    } catch {
        /* counting must never break the page */
    }
}

function onAct(e) {
    try {
        if (e.isTrusted && noteArrival()) prove();
    } catch {
        /* as above */
    }
}

const onVisibility = () => (document.visibilityState === "hidden" ? stopClock() : startClock());

function onLeave() {
    try {
        stopClock();
        if (session.state !== "waiting" || !session.path) return;
        if (visibleMs >= PROOF_MS && !session.mail) {
            prove(); // the 5 seconds were up, the browser was just late with the timer
            return;
        }
        session = { ...session, state: "machine", machine_at: new Date().toISOString() };
        saveSession();
        sendMachine();
    } catch {
        /* as above */
    }
}

function watch() {
    PROOF_EVENTS.forEach((n) => window.addEventListener(n, onAct, LISTEN));
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("pagehide", onLeave);
    window.addEventListener("pageshow", startClock); // back from the back/forward cache
    startClock();
}

function stopWatching() {
    stopClock();
    PROOF_EVENTS.forEach((n) => window.removeEventListener(n, onAct, LISTEN));
    document.removeEventListener("visibilitychange", onVisibility);
    window.removeEventListener("pagehide", onLeave);
    window.removeEventListener("pageshow", startClock);
}

const sendMachine = () => send(`${base}/t/visit`, { machine: 1, path: session.path });

/** A person: count the visit, then everything that was waiting, in order. */
function prove() {
    stopWatching();
    const jobs = queue;
    queue = [];
    if (isStaffBrowser()) { // signed in from another tab while this one waited
        session = { ...session, state: "staff" };
        saveSession();
        return;
    }
    const tookBack = session.machine_at ? { machine_at: session.machine_at } : {};
    session = { ...session, state: "person", at: new Date().toISOString(), steps: [] };
    saveSession();
    send(`${base}/t/visit`, { ...sourceOf(session), path: session.path, proven: 1, ...tookBack });
    jobs.forEach((job) => {
        try {
            job();
        } catch {
            /* one failed count must not lose the ones after it */
        }
    });
}

/** Run a count now if this session is a person's, else when it proves to be, else never. */
export function whenPerson(job) {
    if (!session) return;
    if (session.state === "person") {
        job();
        return;
    }
    if (session.state !== "waiting" && session.state !== "machine") return;
    noteArrival();
    if (queue.length < QUEUE_MAX) queue.push(job);
}

/** whenPerson, at most once per session. Marked as done when it is SENT, so a count dropped with an unproven page load isn't lost to the next one. */
export function oncePerSession(flag, job) {
    if (asked.has(flag) || read(flag)) return;
    asked.add(flag);
    whenPerson(() => {
        write(flag, "1");
        job();
    });
}

/**
 * The campaign click redirect (backend/marketing.py) adds oak_auto=1 when it
 * has already judged the click to be a scanner's. Read it and take it off the
 * address bar, so a link copied from there doesn't switch counting off for
 * whoever opens it. The rest of the URL is kept exactly as it was, not re-encoded.
 */
function takeAutoFlag() {
    const { pathname, search, hash } = window.location;
    const parts = search.slice(1).split("&");
    const rest = parts.filter((p) => !/^oak_auto(=|$)/.test(p));
    if (rest.length === parts.length) return false;
    try {
        window.history.replaceState(window.history.state, "", `${pathname}${rest.length ? `?${rest.join("&")}` : ""}${hash || ""}`);
    } catch {
        /* the address keeps the flag; counting still obeys it */
    }
    return parts.includes("oak_auto=1");
}

/**
 * Start counting this session, for Marketing → Growth (visits → checkouts →
 * paid, by channel). Called once per page load, by App.js, before anything
 * navigates. One cookie-free visit per browser session, sent when a person is
 * proven (above). Sends only the tags, partner code, referring SITE (host) and
 * landing path — nothing that identifies a person — so, like the attribution
 * above, it needs no consent. text/plain + sendBeacon means no CORS preflight
 * and it never delays the page. Skipped for automated browsers (our own
 * prerenderer runs this code too) and staff.
 */
export function sendVisitBeacon(apiBase) {
    try {
        const auto = takeAutoFlag();
        if (!apiBase || session || navigator.webdriver || isStaffBrowser()) return;
        base = apiBase;
        session = savedSession() || { state: "waiting" };
        if (session.state !== "waiting" && session.state !== "machine") return; // already decided
        const arrived = noteArrival();
        if (auto) {
            const told = session.state === "machine";
            session = { ...session, state: "scanner" };
            saveSession();
            if (arrived && !told) sendMachine();
            return;
        }
        watch();
    } catch {
        /* old browser: no count, nothing breaks */
    }
}

/** Source fields every counter sends (the server works out the channel). */
function beaconFields() {
    const params = new URLSearchParams(window.location.search);
    const a = readAttribution() || {};
    // The remembered referrer first (a returning visitor's original source),
    // then this page load's. Origin only — never the full URL.
    const origin = (u) => {
        try { return u ? new URL(u).origin : ""; } catch { return ""; }
    };
    return {
        utm_source: a.utm_source || params.get("utm_source") || "",
        utm_medium: a.utm_medium || params.get("utm_medium") || "",
        utm_campaign: a.utm_campaign || params.get("utm_campaign") || "",
        ref: a.ref || (params.get("ref") || "").toUpperCase().replace(/[^A-Z0-9_-]/g, "").slice(0, 24),
        referrer: origin(a.referrer) || origin(document.referrer),
    };
}

function send(url, body) {
    const blob = new Blob([JSON.stringify(body)], { type: "text/plain" });
    if (!(navigator.sendBeacon && navigator.sendBeacon(url, blob))) {
        fetch(url, { method: "POST", body: JSON.stringify(body), keepalive: true,
            headers: { "Content-Type": "text/plain" } }).catch(() => {});
    }
}

/**
 * One count per session per shopping step — "view_item" (a book page),
 * "add_to_cart", "checkout" (checkout page), "payment" (Razorpay opened) — so
 * Marketing → Growth shows where buyers drop out. Same rules as the visit
 * count: people only, no cookies, nothing personal, never for staff or
 * automated browsers. Each step carries the ARRIVAL's source, so a channel's
 * steps always belong to that channel's visits.
 */
export function trackStep(apiBase, step) {
    try {
        if (!apiBase || navigator.webdriver || isStaffBrowser()) return;
        oncePerSession(`oakbridge_step_${step}`, () => {
            send(`${apiBase}/t/step`, { ...sourceOf(session), step, proven: 1 });
            session = { ...session, steps: [...(session.steps || []), step] };
            saveSession();
        });
    } catch {
        /* nothing breaks */
    }
}
