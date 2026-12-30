/**
 * Hydration snapshot wiring (src/lib/boot.js + scripts/prerender.js).
 *
 * Live symptom this guards: React error #418 on every prerendered route, the
 * page blanking and rebuilding on load, CLS 0.36–0.5 and NO_LCP in PageSpeed.
 * The runtime proof is the browser console on www.oakbridge.in after a deploy;
 * this test pins the wiring so a later edit cannot quietly undo it.
 *
 * Run: node scripts/test-boot-hydration.mjs
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (p) => fs.readFileSync(path.join(ROOT, p), "utf8");
// Strip comments so a check can never pass by matching the prose that
// explains the code (see CLAUDE.md G10 — self-referential tests).
const code = (p) =>
    read(p)
        .replace(/\/\*[\s\S]*?\*\//g, "")
        .replace(/(^|[^:"'`])\/\/.*$/gm, "$1");

let failed = 0;
const ok = (cond, msg) => {
    console.log(`${cond ? "PASS" : "FAIL"}  ${msg}`);
    if (!cond) failed++;
};

// ── 1. prerender embeds the snapshot in the same evaluate() as outerHTML ─────
const pre = code("scripts/prerender.js");
const evalBlock = pre.match(/page\.evaluate\(\(\) => \{[\s\S]*?return document\.documentElement\.outerHTML;\s*\}\)/);
ok(!!evalBlock, "prerender: snapshot + outerHTML read in one evaluate()");
if (evalBlock) {
    const b = evalBlock[0];
    ok(/window\.__BOOT_DATA__/.test(b), "prerender: reads window.__BOOT_DATA__");
    ok(/s\.id = "__BOOT__"/.test(b) && /application\/json/.test(b), 'prerender: writes <script id="__BOOT__" type="application/json">');
    ok(/\.replace\(\/<\/g, "\\\\u003c"\)/.test(b), "prerender: escapes < in the JSON");
}
ok(!/page\.evaluate\(\(\) => document\.documentElement\.outerHTML\)/.test(pre), "prerender: old snapshot-less capture is gone");

// ── 2. The escape round-trips and cannot close the script tag ────────────────
const sample = { t: "a </script><script>alert(1)</script> b", n: 3, arr: ["<b>", "₹1,295"] };
const enc = JSON.stringify(sample).replace(/</g, "\\u003c");
ok(!enc.includes("<"), "escape: no raw < survives");
ok(JSON.stringify(JSON.parse(enc)) === JSON.stringify(sample), "escape: JSON.parse restores the exact value");

// ── 3. boot.js: reads the element, writes only while prerendering ────────────
const boot = code("src/lib/boot.js");
ok(/getElementById\("__BOOT__"\)/.test(boot), "boot: reads #__BOOT__");
ok(/window\.__BOOT_DATA__ = window\.__BOOT_DATA__ \|\| \{\}/.test(boot) && /if \(!isPrerender\(\)\) \{ remember\(key, value\); return; \}/.test(boot), "boot: only the prerender writes window.__BOOT_DATA__");
ok(/useLayoutEffect\(\(\) => \{\s*if \(last\.current === key \|\| isPrerender\(\)\) bootWrite\(key, value\);/.test(boot), "boot: useBootState records in a layout effect");
ok(/catch \{\s*snapshot = \{\};/.test(boot), "boot: a corrupt snapshot falls back to empty");

// ── 4. Every consumer, with a unique key per consumer ────────────────────────
const consumers = {
    "src/context/CartContext.jsx": ["cart:settings", "cart:site"],
    "src/components/Header.jsx": ["header:nav"],
    "src/components/Footer.jsx": ["footer:site", "footer:columns", "footer:legal", "footer:socials"],
    "src/components/CategoryFlyout.jsx": ["nav:cats", "nav:best"],
    "src/components/GiftingFlyout.jsx": ["nav:hampers"],
    "src/pages/Home.jsx": ["home:site", "home:settings", "home:testimonials", "home:heroSlides"],
};
const owner = new Map();
for (const [file, keys] of Object.entries(consumers)) {
    const src = code(file);
    for (const k of keys) {
        ok(src.includes(`useBootState("${k}"`), `${path.basename(file)}: useBootState("${k}")`);
        ok(!owner.has(k) || owner.get(k) === file, `key "${k}" owned by one file only`);
        owner.set(k, file);
    }
}
// Nothing else may reuse a key under a different owner.
const allSrc = [];
const walk = (d) => {
    for (const e of fs.readdirSync(path.join(ROOT, d), { withFileTypes: true })) {
        const p = path.join(d, e.name);
        if (e.isDirectory()) walk(p);
        else if (/\.(jsx?|mjs)$/.test(e.name)) allSrc.push(p);
    }
};
walk("src");
for (const f of allSrc) {
    for (const m of code(f).matchAll(/useBootState\("([^"]+)"/g)) {
        const want = owner.get(m[1]);
        ok(want === undefined || want === f.replace(/\\/g, "/"), `${f}: key "${m[1]}" not shared across consumers`);
    }
}

// ── 5. Home records exactly what it reads for the derived book rows ──────────
const home = code("src/pages/Home.jsx");
for (const k of ["home:newRow", "home:carousel"]) {
    ok(home.includes(`bootRead("${k}")`) && home.includes(`bootWrite("${k}"`), `Home: reads and writes "${k}"`);
}
ok(/bootWrite\("home:newRow", isPrerender\(\) \? newReleasesRow : newReleasesRow\.slice\(0, HOT_BATCH\)\)/.test(home), "Home: newRow snapshot is the rendered row");
ok(/bootWrite\("home:carousel", carouselBooks\)/.test(home), "Home: carousel snapshot is the rendered carousel");
ok(/\[\.\.\.bootPool, \.\.\.bestsellers/.test(home), "Home: bootPool first so live copies override it");
ok(/setCurated\(d\);\s*setBootPool\(\[\]\);/.test(home), "Home: bootPool dropped once the live pool arrives");
ok(!/limit: 100/.test(home) && /fetchBooks\(\{ bestseller: true, limit: 40 \}\)/.test(home),
   "Home: the carousel pool is the curated list, not the first 100 books (Dec 2026)");
ok(/fetchNewReleases\(HOT_BATCH, newRel\.length\)/.test(home) && /onNearEnd=\{loadMoreHot\}/.test(home),
   "Home: Hot Off the Press loads more as the row is scrolled");
ok(!/\.then\(setCurated\)/.test(home), "Home: no path sets the pool without clearing bootPool");
ok(!/bootWrite\("home:fallback"/.test(home), "Home: the 220 KB fallback list is not snapshotted");

// ── 6. Per-visitor cart count is gated until after hydration ─────────────────
const header = code("src/components/Header.jsx");
ok(/const badgeCount = hydrated \? count : 0;/.test(header), "Header: badge uses the hydration-gated count");
ok(/\{badgeCount > 0 && \(/.test(header) && /\{badgeCount\}/.test(header), "Header: badge renders badgeCount");
ok(!/\{count > 0 &&/.test(header), "Header: no ungated count left in markup");
const tray = code("src/components/BottomTray.jsx");
ok(/const count = useHydrated\(\) \? liveCount : 0;/.test(tray), "BottomTray: badge count gated");

// ── 7. Other build-vs-visit differences found on the live homepage ───────────
if (evalBlock) {
    const b = evalBlock[0];
    ok(/createTreeWalker\(rootEl, NodeFilter\.SHOW_TEXT\)/.test(b) && /createComment\(" "\)/.test(b),
        "prerender: separates adjacent text nodes with a comment");
    ok(b.indexOf("createComment") < b.indexOf("return document.documentElement.outerHTML"),
        "prerender: separators inserted before the markup is read");
}
const chat = code("src/components/ChatWidget.jsx");
ok(/if \(isPrerender\(\)\) return;\s*const v = readNudges\(\);/.test(chat), "ChatWidget: no nudge bubble baked into the build");
const consent = code("src/components/CookieConsent.jsx");
ok(/if \(isPrerender\(\)\) return;\s*const saved = readConsent\(\);/.test(consent), "CookieConsent: banner not baked into the build");
const pre2 = code("src/lib/preorder.js");
ok(/const \[left, setLeft\] = useState\(null\);/.test(pre2), "useCountdown: no clock computed during the first render");
ok(/if \(left === null \|\| isPrerender\(\)\) return PENDING;/.test(pre2), "useCountdown: placeholder on first render and in the build");
ok(!/useState\(ms\)/.test(pre2), "useCountdown: old render-time clock is gone");

// ── 8. Page-level snapshots (book, bookstore, about, authors) ────────────────
// Search Console: 64 poor mobile URLs from mid-August, when every route began
// to be prerendered. Each page below started at loading/empty and so failed
// hydration on every visit.
const pdp = code("src/pages/BookDetail.jsx");
ok(/const \[book, setBook\] = useBootState\(`\$\{k\}:book`, null\)/.test(pdp), "BookDetail: book from the snapshot");
ok(/const \[loading, setLoading\] = useBootState\(`\$\{k\}:loading`, true\)/.test(pdp), "BookDetail: loading from the snapshot, not a hard-coded true");
ok(/if \(!quiet\) setLoading\(true\);/.test(pdp), "BookDetail: no Loading… flash on the hydrating mount");
ok(/if \(!quiet\) setBook\(null\);/.test(pdp), "BookDetail: a failed quiet refresh keeps the page, not 'not found'");
ok(pdp.lastIndexOf("warm.current = false") > pdp.indexOf("fetchBookPreview(id)"), "BookDetail: warm cleared only after every fetch effect has read it");
const plp = code("src/pages/Catalog.jsx");
ok(/const listKey = `plp:\$\{pageQuery\(sp\.toString\(\)\)\}`;/.test(plp), "Catalog: list snapshot keyed by query string (a filtered URL never hydrates the unfiltered list)");
ok(/\}, \[paramsKey\]\);/.test(plp) && !/\}, \[sp, settings\]\);/.test(plp), "Catalog: first-page fetch keyed on the request, not on the settings object");
ok(/if \(!quiet\) \{\s*setLoading\(true\);\s*setBooks\(\[\]\);/.test(plp), "Catalog: no grid reset on the hydrating mount");
ok(/const skipRef = useRef\(books\.length\);/.test(plp), "Catalog: infinite scroll continues after the snapshot's books");
const about = code("src/pages/About.jsx");
for (const k of ["about:site", "about:settings", "about:milestones", "about:columns", "about:team"]) {
    ok(about.includes(`useBootState("${k}"`), `About: ${k}`);
}
const authorsPg = code("src/pages/Authors.jsx");
ok(/useBootState\(`\$\{k\}:author`, null\)/.test(authorsPg) && /if \(!quiet\) setLoading\(true\);/.test(authorsPg), "AuthorDetail: snapshot + quiet refresh");
ok(authorsPg.includes('useBootState("authors:list"'), "AuthorsIndex: roster from the snapshot");
const reviews = code("src/components/ReviewsSection.jsx");
ok(/useBootState\(`reviews:\$\{bookId\}`, \[\]\)/.test(reviews) && /if \(!quiet\) setLoading\(true\);/.test(reviews), "ReviewsSection: snapshot + quiet first load");
const ebook = code("src/components/EbookCta.jsx");
ok(/useBootState\(`ebookcta:\$\{variant\}`/.test(ebook), "EbookCta: snapshot per placement");

// ── 9. Coming back to a page shows its LATEST data, not the last deploy's ────
// boot.js run for real, with React's hooks reduced to what one component needs.
{
    const src = read("src/lib/boot.js").replace(/^import .*$/gm, "").replace(/^export /gm, "");
    const rt = { prerender: false, slots: [], i: 0, fx: [] };
    const hook = (init) => { const n = rt.i++; if (!(n in rt.slots)) rt.slots[n] = init(); return n; };
    const env = {
        useState: (v) => { const n = hook(() => (typeof v === "function" ? v() : v)); return [rt.slots[n], (x) => { rt.slots[n] = typeof x === "function" ? x(rt.slots[n]) : x; }]; },
        useRef: (v) => { const n = hook(() => ({ current: v })); return rt.slots[n]; },
        useLayoutEffect: (fn, deps) => { const n = hook(() => null); const was = rt.slots[n]; if (!was || deps.some((d, k) => d !== was[k])) rt.fx.push(fn); rt.slots[n] = deps; },
        useEffect: () => {}, isPrerender: () => rt.prerender,
        window: {}, document: { getElementById: () => ({ textContent: JSON.stringify({ "p:title": "Old title", "book:A": { n: "A" } }) }) },
    };
    const m = new Function(...Object.keys(env), `${src}; return { useBootState, bootHas, bootRead };`)(...Object.values(env));
    const mount = () => { rt.slots = []; };
    const render = (key, init) => { rt.i = 0; rt.fx = []; const r = m.useBootState(key, init); rt.fx.forEach((f) => f()); return r; };
    mount(); let [v, set] = render("p:title", "");
    ok(v === "Old title", "first visit: exactly what the saved page shows (hydration)");
    set("New title"); render("p:title", "");
    mount(); ok(render("p:title", "")[0] === "New title", "back again: today's version, not the last deploy's");
    mount(); render("list:x", []);
    ok(!m.bootHas("list:x"), "nothing loaded yet is not remembered as loaded");
    mount(); [v, set] = render("book:A", null); [v, set] = render("book:B", null);
    ok(m.bootRead("book:B") === undefined, "book A's data is never filed under book B");
    set({ n: "B" }); render("book:B", null);
    ok(m.bootRead("book:B").n === "B" && m.bootRead("book:A").n === "A", "each book keeps its own");
}
// Any page saved at build time that loads into plain useState is drawn twice (#418).
{
    const pages = ["Home", "Catalog", "Authors", "Events", "About", "Contact", "Submissions", "Academy", "DigitalSolutions", "Verticals", "Ebooks", "Catalogues",
        "Solutions", "Gifting", "Careers", "MediaGallery", "LegalPage", "ReadingLists", "ReadingList", "BookDetail", "HamperDetail"].map((p) => `src/pages/${p}.jsx`);
    for (const f of [...pages, "src/components/EventHighlights.jsx", "src/components/EbookCta.jsx", "src/components/ReviewsSection.jsx"]) {
        // The bookstore's search box loads its suggestion index: a drop-down, not page content.
        const c = code(f).replace(/function CatalogSearch\([\s\S]*?\n\}\n/, "");
        const plain = [...c.matchAll(/const \[\w+, (set\w+)\] = useState\(/g)].map((x) => x[1]);
        const late = plain.filter((s) => new RegExp(`\\.then\\(${s}\\)`).test(c) && !["setFeatured", "setBestsellers"].includes(s));   // Home feeds these two into the saved carousel
        ok(late.length === 0, `${path.basename(f)}: everything it loads starts from the saved page${late.length ? ` (${late.join(", ")})` : ""}`);
    }
}

// Events, and the bookstore opened with a query (29 Dec 2026).
const ev = code("src/pages/Events.jsx");
ok(["site", "vidhi", "summit", "flagship", "settings", "hero"].every((k) => ev.includes(`useBootState("events:${k}"`)), "Events: everything it draws first comes from the snapshot");
const bootSrc = read("src/lib/boot.js");
const cut = bootSrc.slice(bootSrc.indexOf("const TRACKING"), bootSrc.indexOf("/** The value the prerenderer rendered"));
const B = await import("data:text/javascript;base64," + Buffer.from(cut).toString("base64"));
const at = (u) => { const x = new URL(u, "https://www.oakbridge.in"); return B.servedForAnotherQuery({ pathname: x.pathname, search: x.search }); };
ok(!at("/books") && !at("/books?utm_source=email&utm_medium=campaign") && !at("/books?srsltid=AfmB") && !at("/books/abc?x=1") && !at("/?search=a"), "email and Google links to the plain bookstore keep its saved page");
ok(at("/books?search=dpdp") && at("/books?category=law&utm_source=email") && at("/books?new_release=true"), "a search or filter is drawn from scratch, once");
ok(/!servedForAnotherQuery\(window\.location\)/.test(read("src/index.js")), "index.js asks before hydrating");
const page = read("public/index.html");
ok(/\.plp-query \[data-plp-results\]\{visibility:hidden;animation:plp-show 0s 4s forwards\}/.test(page) && /data-plp-results/.test(plp) && /classList\.remove\("plp-query"\)/.test(plp), "the wrong list never flashes, and shows itself if scripts fail");

console.log(failed ?`\n${failed} FAILED` : "\nAll boot-hydration checks passed.");
process.exit(failed ? 1 : 0);
