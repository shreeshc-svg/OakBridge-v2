/**
 * lib/attribution.js + lib/academyTrack.js, run in a fake browser.
 *
 *     node frontend/scripts/test-growth-tracking.mjs
 *
 * Oct 2026: staff browsers send nothing; the first source is remembered 30 days
 * ONLY with analytics consent; steps are sent once per session.
 *
 * Dec 2026, people not machines: nothing counts until the visitor behaves like
 * a person or the site has been on screen for 5 seconds; a session that never
 * does is one "machine"; and a session is only ever counted once, whatever
 * order hiding, leaving and coming back happen in.
 *
 * The fake browser has its own clock, so "5 seconds on screen" is exact and
 * instant. Each page load is a fresh copy of the modules, as in a real browser;
 * the tab's sessionStorage is what carries over.
 */
import { fileURLToPath, pathToFileURL } from "node:url";
import { dirname, join } from "node:path";
import { readFileSync, writeFileSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";

const HERE = dirname(fileURLToPath(import.meta.url));
const LIB = join(HERE, "..", "src", "lib");
const SITE = "https://www.oakbridge.in";
const API = "https://api.oakbridge.in/api";
let failed = 0;
const check = (c, l) => { console.log((c ? "ok   " : "FAIL ") + l); if (!c) failed += 1; };

/* ---------------------------------------------------------- fake browser --- */
class Store {
    constructor() { this.m = new Map(); this.blocked = false; }
    ok() { if (this.blocked) throw new Error("SecurityError"); }
    getItem(k) { this.ok(); return this.m.has(k) ? this.m.get(k) : null; }
    setItem(k, v) { this.ok(); this.m.set(k, String(v)); }
    removeItem(k) { this.ok(); this.m.delete(k); }
    clear() { this.m.clear(); }
}
class Target {
    constructor() { this.l = []; }
    addEventListener(n, f, o) { this.l.push({ n, f, o }); }
    removeEventListener(n, f) { this.l = this.l.filter((x) => !(x.n === n && x.f === f)); }
    fire(n, e = {}) { this.l.filter((x) => x.n === n).forEach((x) => x.f({ type: n, isTrusted: true, ...e })); }
}
const sent = []; // { to: "visit" | "step" | "academy", via: "beacon" | "api", ...body }
const name = (u) => (u.includes("/academy/t") ? "academy" : u.split("/t/")[1]);
globalThis.__sentByApi = (u, body) => sent.push({ to: name(u), via: "api", ...JSON.parse(body) });
globalThis.sessionStorage = new Store();
globalThis.localStorage = new Store();
globalThis.Blob = class { constructor(parts) { this.text = parts.join(""); } };
Object.defineProperty(globalThis, "navigator", { configurable: true, value: {
    webdriver: false, sendBeacon: (u, b) => { sent.push({ to: name(u), via: "beacon", ...JSON.parse(b.text) }); return true; } } });

let clock = 0;
let timers = [];
let timerId = 0;
Object.defineProperty(globalThis, "performance", { configurable: true, value: { now: () => clock } });
const realTimeout = globalThis.setTimeout;
/** Let time pass; due timers run in order, unless the page is frozen in the back/forward cache. */
const pass = (ms, frozen = false) => {
    const until = clock + ms;
    for (;;) {
        const next = frozen ? null : timers.filter((t) => t.at <= until).sort((a, b) => a.at - b.at)[0];
        if (!next) break;
        timers = timers.filter((t) => t !== next);
        clock = Math.max(clock, next.at);
        next.f();
    }
    clock = until;
};

/* The modules, copied so their imports resolve in Node (CRA needs no extension)
 * and so each page load can have its own instance. lib/api is replaced: what
 * matters here is that signed-in counts go through it, not what axios does. */
const dir = mkdtempSync(join(tmpdir(), "attr-"));
const src = (f) => readFileSync(join(LIB, f), "utf8");
writeFileSync(join(dir, "consent.mjs"), src("consent.js"));
writeFileSync(join(dir, "api.mjs"), `export const API = "${API}"; export const api = { post: async (u, b) => { globalThis.__sentByApi(u, b); } };`);
const C = await import(pathToFileURL(join(dir, "consent.mjs")).href);
let copy = 0;

/** A page load in this tab. `url` is path + query + hash. */
async function load(url = "/", { referrer = "", hidden = false } = {}) {
    copy += 1;
    timers = []; // the previous page's timers died with it
    const u = new URL(url, SITE);
    globalThis.window = Object.assign(new Target(), {
        location: { origin: SITE, pathname: u.pathname, search: u.search, hash: u.hash },
        history: { state: { idx: 0 }, replaceState(state, _t, to) { this.state = state; go(to); } },
    });
    globalThis.document = Object.assign(new Target(), { referrer, visibilityState: hidden ? "hidden" : "visible" });
    globalThis.setTimeout = (f, ms) => { timerId += 1; timers.push({ id: timerId, f, at: clock + ms }); return timerId; };
    globalThis.clearTimeout = (id) => { timers = timers.filter((t) => t.id !== id); };
    writeFileSync(join(dir, `attribution${copy}.mjs`), src("attribution.js").replace('from "./consent"', 'from "./consent.mjs"'));
    writeFileSync(join(dir, `academy${copy}.mjs`), src("academyTrack.js").replace('from "./api"', 'from "./api.mjs"').replace('from "./attribution"', `from "./attribution${copy}.mjs"`));
    const A = await import(pathToFileURL(join(dir, `attribution${copy}.mjs`)).href);
    const T = await import(pathToFileURL(join(dir, `academy${copy}.mjs`)).href);
    A.captureAttribution(); // what App.js does, in this order
    A.sendVisitBeacon(API);
    return { ...A, ...T };
}
/** Client-side navigation: the address changes, nothing reloads. */
const go = (to) => { const u = new URL(to, SITE); Object.assign(window.location, { pathname: u.pathname, search: u.search, hash: u.hash }); };
/** A new tab: nothing carried over (localStorage is the browser's, so it stays). */
const newTab = () => { sessionStorage.clear(); sessionStorage.blocked = false; sent.length = 0; };
const newBrowser = () => { newTab(); localStorage.clear(); };
const hide = () => { document.visibilityState = "hidden"; document.fire("visibilitychange"); };
const show = () => { document.visibilityState = "visible"; document.fire("visibilitychange"); };
const leave = () => { window.fire("pagehide"); document.visibilityState = "hidden"; document.fire("visibilitychange"); };
const act = (n = "wheel") => window.fire(n);
const visits = () => sent.filter((x) => x.to === "visit" && x.proven);
const machines = () => sent.filter((x) => x.to === "visit" && x.machine);
const listeners = () => window.l.length + document.l.length;

/* ---------------------------------------------------------------- proof --- */
console.log("-- what proves a person --");
for (const n of ["wheel", "pointerdown", "touchstart", "keydown", "click"]) {
    newBrowser();
    await load("/books/b1?utm_source=email", { referrer: "https://mail.google.com/mail/u/0" });
    const before = sent.length;
    act(n);
    act(n);
    leave();
    check(before === 0 && sent.length === 1 && visits().length === 1 && listeners() === 0 && timers.length === 0, `${n}: nothing before it, one visit after it, no listener or timer left behind`);
}
check(visits()[0].path === "/books/b1" && visits()[0].utm_source === "email" && visits()[0].referrer === "https://mail.google.com" && !("machine_at" in visits()[0]), "the visit carries the landing page, tag and referring site (host only)");
newBrowser();
await load("/");
check([...window.l, ...document.l].filter((x) => ["wheel", "pointerdown", "touchstart", "keydown", "click"].includes(x.n)).every((x) => x.o?.passive), "listeners are passive: they can't slow scrolling");
window.fire("click", { isTrusted: false });
window.fire("scroll");
window.fire("mousemove");
leave();
check(visits().length === 0 && machines().length === 1, "a script's click, a scroll nobody made and a resting mouse prove nothing");

console.log("-- 5 seconds on screen --");
newBrowser();
await load("/");
pass(4900);
check(sent.length === 0, "4.9 s: not yet");
pass(200);
check(visits().length === 1, "5 s: a visit");
newBrowser();
await load("/", { hidden: true });
pass(60000);
check(sent.length === 0, "a minute in a background tab counts for nothing");
show(); pass(3000); hide(); pass(60000); show(); pass(1900);
check(sent.length === 0, "3 s + (hidden a minute) + 1.9 s: not yet");
pass(200);
check(visits().length === 1, "…and 5 s in total: a visit");
newBrowser();
await load("/books?utm_source=email");
pass(3000); go("/books/b1"); pass(2100);
check(visits().length === 1 && visits()[0].path === "/books" && visits()[0].utm_source === "email", "moving between pages keeps the time; the visit is still the ARRIVAL page's");

console.log("-- from a campaign email, staying is not enough --");
const MAIL = "/books/b1?utm_source=email&utm_medium=campaign&utm_campaign=mk-1";
newBrowser();
await load(MAIL);
pass(120000);
check(visits().length === 0, "two minutes open without a touch: nobody (scanners wait too)");
leave();
check(machines().length === 1 && visits().length === 0, "…leaves as a machine");
newBrowser();
await load(MAIL);
pass(20000);
act("wheel");
check(visits().length === 1 && visits()[0].utm_campaign === "mk-1", "someone who scrolls: a visit, credited to the campaign");

/* ------------------------------------------------------------- machines --- */
console.log("-- never proven: one machine --");
newBrowser();
let m = await load("/books/b1?utm_source=email");
m.trackStep(API, "view_item");
m.trackAcademyOnce("visit", "page");
pass(2000);
leave();
window.fire("pagehide");
check(sent.length === 1 && machines().length === 1 && machines()[0].path === "/books/b1" && Object.keys(machines()[0]).sort().join() === "machine,path,to,via", "one machine, with its landing page only; its steps are never sent");
newBrowser();
await load("/");
hide(); pass(60000);
check(sent.length === 0, "only hidden (switched apps): undecided, nothing sent");
show(); act();
check(visits().length === 1 && machines().length === 0, "…comes back and scrolls: a visit, never a machine");
newBrowser();
await load("/");
pass(1000);
clock += 6000; // a busy page: the 5 s are up but the timer hasn't run
leave();
check(visits().length === 1 && machines().length === 0, "left after 5 s with the timer running late: a person");

console.log("-- gone, reported, then back: still one --");
newBrowser();
m = await load("/books/b1");
m.trackStep(API, "view_item");
pass(2000);
leave(); // into the back/forward cache
check(machines().length === 1, "leaving quickly: a machine");
pass(60000, true);
document.visibilityState = "visible";
window.fire("pageshow", { persisted: true });
document.fire("visibilitychange"); // some browsers fire both, some only one
pass(2900);
check(visits().length === 0, "the minute in the cache is not time on screen");
pass(200);
check(visits().length === 1 && !!visits()[0].machine_at && sent.at(-1).to === "step", "back for the rest of the 5 s: a visit that takes the machine back, then its step");
leave();
check(sent.length === 3, "…and leaving again adds nothing");
newBrowser();
await load("/books/b1?utm_source=email");
leave();
await load("/contact"); // Forward, or a link elsewhere: the page loads again in this tab
check(machines().length === 1 && visits().length === 0, "a second page load in the same tab: still that one machine");
leave();
check(machines().length === 1, "…left again without proof: not a second machine");
await load("/contact");
act("touchstart");
check(visits().length === 1 && !!visits()[0].machine_at && visits()[0].path === "/books/b1" && visits()[0].utm_source === "email", "…proved on the third: one visit, with the first page and source, machine taken back");
await load("/");
act();
pass(9000);
leave();
check(sent.length === 2, "a proven session's later page loads send nothing");

console.log("-- links a scanner opened (oak_auto=1) --");
newBrowser();
m = await load("/books/b1?utm_source=email&oak_auto=1&q=a%20b+c#reviews");
check(window.location.search === "?utm_source=email&q=a%20b+c" && window.location.hash === "#reviews" && window.history.state.idx === 0, "the flag leaves the address bar; everything else stays exactly as it was");
check(machines().length === 1 && m.readAttribution().utm_source === "email", "one machine, straight away; the order source rule is untouched");
m.trackStep(API, "view_item");
m.trackAcademyOnce("visit", "page");
act(); pass(9000);
m.trackAcademy("click", "Register");
leave();
await load("/");
act();
check(sent.length === 1, "…and nothing in that session ever counts, whatever happens next");
newBrowser();
await load("/?oak_auto=1");
check(window.location.search === "" && machines().length === 1, "the only parameter: no dangling '?'");
newBrowser();
await load("/books");
act();
await load("/academy?oak_auto=1");
check(sent.length === 1 && visits().length === 1, "a session already proven stays a person");
newBrowser();
await load("/?oak_auto=0");
act();
check(window.location.search === "" && visits().length === 1, "only =1 means scanner");

console.log("-- the unsubscribe page --");
for (const p of ["/unsubscribe?s=1&t=2", "/unsubscribe/", "/unsubscribe?s=1&oak_auto=1"]) {
    newBrowser();
    await load(p);
    act(); pass(20000); act("keydown");
    leave();
    check(sent.length === 0, `${p}: neither a visit nor a machine`);
}
newBrowser();
m = await load("/unsubscribe?s=1&t=2", { referrer: "https://mail.google.com/" });
pass(4000);
act("click"); // the "browse books" link, pressed while still on the unsubscribe page
go("/books/b1");
m.trackStep(API, "view_item");
pass(4900);
check(sent.length === 0, "going on to a book: their 5 seconds start there");
pass(5100);
check(visits().length === 1 && visits()[0].path === "/books/b1" && visits()[0].referrer === "https://mail.google.com" && sent[1].step === "view_item", "…then a visit that arrived at the book");
newBrowser();
await load("/unsubscribe");
act("click");
go("/books");
act("wheel");
check(visits().length === 1 && visits()[0].path === "/books", "or straight away when they scroll there");

/* ------------------------------------------------------- steps + academy --- */
console.log("-- steps and Academy counts wait, then go in order --");
newBrowser();
m = await load("/academy/register?utm_source=email");
m.trackAcademyOnce("visit", "register");
m.trackAcademyOnce("visit", "register", true); // the page asks again once sign-in is known
m.trackStep(API, "view_item");
m.trackAcademyOnce("step", "books", true);
go("/checkout");
check(sent.length === 0, "nothing goes out before proof");
act("pointerdown");
check(sent.map((x) => `${x.to}:${x.step || x.key || x.path}`).join(" ") === "visit:/academy/register academy:register step:view_item academy:books", "the visit first, then each count in the order it happened, once");
check(sent.slice(1).every((x) => x.proven === 1) && sent[1].via === "beacon" && sent[3].via === "api", "all marked proven; signed-in ones through the API client");
check(sent[1].path === "/academy/register" && sent[1].utm_source === "email" && sent[2].utm_source === "email", "with the page and source of when they happened, not of the proof");
m.trackAcademy("click", "Pay");
m.trackAcademy("click", "Pay");
m.trackStep(API, "checkout");
m.trackStep(API, "checkout");
check(sent.length === 7 && sent.filter((x) => x.step === "checkout").length === 1, "after proof: at once; clicks every time, steps once");
await load("/checkout");
sent.length = 0;
m = await load("/checkout");
m.trackStep(API, "checkout");
m.trackAcademyOnce("visit", "register");
check(sent.length === 0, "…and once per session across page loads");
m.trackStep(API, "payment");
check(sent.length === 1 && sent[0].utm_source === "email", "a later step still carries the arrival's source");
newBrowser();
m = await load("/books/b1");
m.trackStep(API, "view_item");
leave();
m = await load("/books/b1");
m.trackStep(API, "view_item");
act();
check(sent.filter((x) => x.to === "step").length === 1, "a step that died unproven with its page isn't lost to the next one");
newBrowser();
m = await load("/");
for (let i = 0; i < 500; i += 1) m.trackAcademy("click", `scripted ${i}`);
act();
check(sent.length < 60, "a script clicking away can't build an endless queue");

/* ---------------------------------------------------------------- staff --- */
console.log("-- staff --");
newBrowser();
m = await load("/login");
m.trackStep(API, "view_item");
check(m.markStaffBrowser() === null, "signed in BEFORE proof: nothing to take back");
act(); pass(9000); m.trackStep(API, "checkout"); leave();
await load("/"); act(); leave();
check(sent.length === 0, "…and nothing is ever sent: no visit, no step, no machine");
newBrowser();
m = await load("/login?utm_source=email");
m.trackStep(API, "view_item");
act("keydown"); // typing the password proves a person
const undo = m.markStaffBrowser();
check(undo && undo.proven === 1 && undo.path === "/login" && undo.utm_source === "email" && !!undo.at && undo.steps.join() === "view_item", "signed in AFTER proof: the visit and its steps are handed back to undo");
check(m.markStaffBrowser() === null, "…only once");
const n0 = sent.length;
m.trackStep(API, "checkout");
m.trackAcademy("click", "x");
check(sent.length === n0, "…and nothing more is sent");
newTab();
await load("/books", { referrer: "https://www.google.com/" });
act(); leave();
check(sent.length === 0, "a staff browser's next tab: no visit, no machine");
newBrowser();
m = await load("/books");
act();
localStorage.setItem("oakbridge_staff", "1"); // signed in from another tab
m = await load("/books");
check(m.markStaffBrowser()?.path === "/books", "signed in from another tab: this tab's counted visit is still handed back");
newBrowser();
m = await load("/books");
m.trackStep(API, "view_item");
localStorage.setItem("oakbridge_staff", "1");
act();
check(sent.length === 0, "signed in from another tab while this one waited: not counted");
newBrowser();
navigator.webdriver = true;
m = await load("/books?oak_auto=1");
m.trackStep(API, "view_item"); m.trackAcademy("visit", "page"); act(); leave();
navigator.webdriver = false;
check(sent.length === 0, "our prerenderer never counts, not even as a machine");

/* ------------------------------------------------------- blocked storage --- */
console.log("-- storage blocked (private mode) --");
newBrowser();
sessionStorage.blocked = true;
localStorage.blocked = true;
m = await load("/academy?utm_source=email");
m.trackAcademyOnce("visit", "page"); m.trackAcademyOnce("visit", "page");
m.trackStep(API, "view_item");
check(sent.length === 0, "waits for proof all the same");
act();
m.trackStep(API, "view_item"); m.trackAcademyOnce("visit", "page");
leave();
check(sent.length === 3 && visits()[0].utm_source === "email", "one visit, one step, one Academy visit; nothing throws");
sent.length = 0;
await load("/academy");
leave();
check(machines().length === 1, "never proven: one machine");
check(m.markStaffBrowser() !== undefined, "staff sign-in doesn't throw either");
localStorage.blocked = false;
sessionStorage.blocked = false;

console.log("-- a tab left over from the version before --");
newBrowser();
sessionStorage.setItem("oakbridge_visit_sent", "1");
sessionStorage.setItem("oakbridge_counted", JSON.stringify({ utm_source: "email", path: "/", at: new Date().toISOString(), steps: [] }));
await load("/books");
act();
check(visits().length === 1 && visits()[0].path === "/books", "judged by the new rule (its old count is not read from the switch day on)");

/* ---------------------------------------------------------- attribution --- */
console.log("-- where an order came from (unchanged, never waits for proof) --");
newBrowser();
m = await load("/?utm_source=email&utm_medium=lifecycle&utm_campaign=receipt");
check(m.readAttribution()?.utm_campaign === "receipt" && sent.length === 0, "noted at arrival, before any proof");
check(!localStorage.getItem("oakbridge_attribution_30d"), "no 30-day memory without consent");
newTab();
m = await load("/");
check(m.readAttribution() === null, "next session (no consent): source not carried over");
C.writeConsent({ analytics: true });
newTab();
await load("/?utm_source=email&utm_medium=lifecycle&utm_campaign=receipt");
check(!!localStorage.getItem("oakbridge_attribution_30d"), "first source remembered with analytics consent");
newTab();
m = await load("/"); // came back by typing the URL
check(m.readAttribution()?.utm_source === "email" && m.readAttribution().returning === true, "return visit inherits the remembered source");
act();
check(visits()[0].utm_source === "email", "the visit carries it");
newTab();
m = await load("/", { referrer: "https://www.google.com/" });
check(m.readAttribution().utm_source === "email", "first touch still wins over a later Google visit");
C.writeConsent({ analytics: false });
newTab();
m = await load("/");
check(m.readAttribution() === null && !localStorage.getItem("oakbridge_attribution_30d"), "memory erased once consent is withdrawn");

globalThis.setTimeout = realTimeout;
console.log();
if (failed) { console.log(`${failed} check(s) failed`); process.exit(1); }
console.log("all checks passed");
