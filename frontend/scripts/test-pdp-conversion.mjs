/**
 * Book page conversion pieces (Nov 2026): delivery dates, sticky buy bar,
 * "Save ₹X", out-of-stock -> other format in stock.
 *     node frontend/scripts/test-pdp-conversion.mjs
 */
import { readFileSync } from "node:fs";
import { fileURLToPath, pathToFileURL } from "node:url";
import { dirname, join } from "node:path";
const SRC = join(dirname(fileURLToPath(import.meta.url)), "..", "src");
const D = await import(pathToFileURL(join(SRC, "lib", "delivery.js")).href);
let failed = 0;
const check = (c, l) => { console.log((c ? "ok   " : "FAIL ") + l); if (!c) failed += 1; };
check(JSON.stringify(D.parseDays("3–7 business days")) === "[3,7]" && JSON.stringify(D.parseDays("3 to 5 days")) === "[3,5]"
    && JSON.stringify(D.parseDays("Ships in 2 days")) === "[2,2]" && D.parseDays("Fast delivery") === null, "reads the admin's delivery text; no numbers -> no promise");
const iso = (d) => d.toISOString().slice(0, 10);
// Fri 27 Nov 2026, 10:00 IST: before the cut-off -> counted from today; Sundays skipped.
let w = D.deliveryWindow("3–7 business days", Date.UTC(2026, 10, 27, 4, 30));
check(iso(w[0]) === "2026-12-01" && iso(w[1]) === "2026-12-05", "Fri morning: 3 days -> Tue 1 Dec (Sun 29 skipped), 7 days -> Sat 5 Dec");
// Same day 15:00 IST: after the 2 pm cut-off -> counted from Sat.
w = D.deliveryWindow("3–7 business days", Date.UTC(2026, 10, 27, 9, 30));
check(iso(w[0]) === "2026-12-02" && iso(w[1]) === "2026-12-07", "after 2 pm IST counts from the next day");
// Sunday order counts from Monday.
w = D.deliveryWindow("1-2 days", Date.UTC(2026, 10, 29, 4, 0));
check(iso(w[0]) === "2026-12-01", "a Sunday order starts Monday");
const pdp = readFileSync(join(SRC, "pages/BookDetail.jsx"), "utf8");
check(/const deliveryText = settings\?\.pdp_delivery/.test(pdp) && /!oos && !preorder\.active && !pod && \(\s*<DeliveryEstimate text=\{deliveryText\}/.test(pdp), "dates shown only for an in-stock book, from the admin's own text");
check(/<StickyBuyBar targetId="pdp-add-to-cart"/.test(pdp) && /id="pdp-add-to-cart"/.test(pdp), "sticky bar tracks the real Add to Cart button");
check(/pdp-you-save/.test(pdp) && /pdp-other-format-in-stock/.test(pdp), "'Save ₹X (N%)' and 'The Hardback is in stock' link");
const bar = readFileSync(join(SRC, "components/StickyBuyBar.jsx"), "utf8");
const css = readFileSync(join(SRC, "index.css"), "utf8");
check(/md:hidden fixed inset-x-0/.test(bar) && /paddingBottom: "var\(--tray-h\)"/.test(bar), "phones only, full width, above the bottom tray");
check(/setProperty\("--buybar-h", BAR_H\)/.test(bar) && /removeProperty\("--buybar-h"\)/.test(bar)
    && ["", "-2", "-3"].every((n) => new RegExp(`\\.bottom-above-tray${n} \\{ bottom: calc\\(var\\(--tray-h\\) \\+ var\\(--buybar-h, 0px\\)`).test(css))
    && /chat-launcher[\s\S]{0,400}bottom-above-tray right-5/.test(readFileSync(join(SRC, "components/ChatWidget.jsx"), "utf8")),
    "clear of the chat button: it steps up while the bar shows, and back down after");
const code = bar.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
check(/document\.getElementById\(targetId\)/.test(code.slice(code.indexOf("const check"))) && !/new IntersectionObserver/.test(code),
    "re-finds the button on each scroll (a mount-time observer watched a detached copy live)");
check(/r\.bottom < 0 \|\| r\.top > window\.innerHeight/.test(code), "sticky bar shows while the real button is off screen BELOW as well as above (Dec 2026: it sat ~1,500 px down on phones)");
check(/<StickyBuyBar[^>]*mrp=\{book\.original_price\}/.test(pdp), "sticky bar shows the struck MRP like the page does");
check(/if \(isPrerender\(\)\) return undefined;/.test(code), "never baked into the prerendered page (a node the first client render lacks is React #418)");
check(/freeShipping \? deliveryWindow\(delivery\) : null/.test(code) && /delivery=\{deliveryText\} freeShipping=\{freeShipping\}/.test(pdp), "bar's \"Free · by …\" uses the page's own promise, and only when delivery is free");
const rng = (a, b) => D.fmtRange([new Date(a), new Date(b)]);
check(rng("2026-12-26", "2026-12-30") === "26–30 Dec" && /^30 Dec – 3 Jan$/.test(rng("2026-12-30", "2027-01-03")) && rng("2026-12-26", "2026-12-26") === "26 Dec", "short date range: same month, across months, one day");

console.log("\n-- first screen on phones --");
const pdpCode = pdp.replace(/\/\*[\s\S]*?\*\//g, "");
const at = (s) => { const i = pdpCode.indexOf(s); if (i < 0) throw new Error(`not found: ${s}`); return i; };
// The phone order of the part holding `marker`: the last order-* before it, or its own.
const orderOf = (marker) => {
    const i = at(marker);
    const line = pdpCode.slice(pdpCode.lastIndexOf("<", i), pdpCode.indexOf(">", i));
    const own = [...line.matchAll(/\border-\[?(\d+)/g)].pop();
    return Number((own || [...pdpCode.slice(0, i).matchAll(/\border-\[?(\d+)/g)].pop())[1]);
};
const phone = ["<FormatSwitcher", 'data-testid="book-price"', 'data-testid="preorder-panel"', "<DeliveryEstimate", 'id="pdp-add-to-cart"',
    'data-testid="pod-info"', "<WhyBuyHere", 'data-testid="look-inside-strip"', 'data-testid="pdp-endorsements"', 'data-testid="pdp-wishlist"'].map(orderOf);
check(phone.every((n, i) => i === 0 || n > phone[i - 1]), `phones: formats, price, countdown, delivery, buttons, terms, trust row, look inside, readers, the rest (${phone.join(" ")})`);
check(/grid-cols-\[auto_minmax\(0,1fr\)\][^"]*md:grid-cols-1 lg:grid-cols-12/.test(pdpCode) && /className="contents md:block lg:col-span-7"/.test(pdpCode), "phones: cover beside the title; desktop columns unchanged");
check((pdpCode.match(/data-testid="book-title"/g) || []).length === 1 && (pdpCode.match(/id="pdp-add-to-cart"/g) || []).length === 1
    && (pdpCode.match(/"buy-now-button"/g) || []).length === 1, "one title and one of each buy button, not a second copy for phones");
check(!/innerWidth|matchMedia|useMediaQuery/.test(pdpCode), "no window-width check (the page is prerendered)");
check(/<div className="hidden md:block">\s*<Breadcrumbs/.test(pdpCode) && /"@type": "BreadcrumbList"/.test(pdpCode), "breadcrumb trail off phones, its structured data on every page");
check(/preview\.page_count > 0 && \(\s*<div className="order-11 md:hidden[^"]*" data-testid="look-inside-strip"/.test(pdpCode) && /onClick=\{\(\) => openPreview\(i\)\}/.test(pdpCode), "look-inside strip only when pages exist; a page opens the viewer there");
check(/const hasRating = Number\(book\.review_count\) > 0 && Number\(book\.rating_avg\) > 0;/.test(pdpCode) && !/book\.rating\b/.test(pdpCode), "stars only from real reviews, never the default rating");

console.log("\n-- why buy from OakBridge --");
const why = readFileSync(join(SRC, "components/WhyBuyHere.jsx"), "utf8");
const whyCode = why.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
check(/!oos && !preorder\.active && !pod && <WhyBuyHere setting=\{settings\?\.pdp_why_buy\} book=\{book\} \/>/.test(pdp),
    "block only on in-stock books you can order now (not pre-order / print-on-demand / out of stock)");
check(/\(!it\.publisher_only \|\| own\)/.test(whyCode) && /isOwnImprint = \(book\) => \/oakbridge\/i\.test\(book\?\.publisher/.test(whyCode),
    "'Straight from the publisher' only on Oakbridge Publishing books");
check(/s\.enabled === false\) return \[\]/.test(whyCode), "admin can switch the block off");
const be = readFileSync(join(SRC, "..", "..", "backend", "features.py"), "utf8");
const beWhy = be.slice(be.indexOf('"pdp_why_buy": {'), be.indexOf('"pdp_why_buy": {') + 900);
const titles = ["Straight from the publisher", "Invoice emailed", "Damaged? Replaced or refunded", "Secure payment"];
check(titles.every((t) => whyCode.includes(`title: "${t}"`) && beWhy.includes(`"title": "${t}"`)), "frontend and backend defaults name the same four lines");
check(!/14-day returns/.test(whyCode + be), "no '14-day returns' promise: the Refund Policy doesn't offer it");
check(!/GST/i.test(whyCode) && !/GST/i.test(beWhy), "no GST promise (printed books are nil-rated; no buyer GSTIN is taken)");
const adm = readFileSync(join(SRC, "pages/admin/AdminPDP.jsx"), "utf8");
check(/adminSetSetting\("pdp_why_buy", cleanWhy\)/.test(adm) && /\.slice\(0, 6\)/.test(adm), "Admin → Book Page saves the block (trimmed, at most six lines)");

const de = readFileSync(join(SRC, "components/DeliveryEstimate.jsx"), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
check(/useState\(null\)/.test(de) && /useEffect\(\(\) => \{ if \(!isPrerender\(\)\) setNow\(Date\.now\(\)\); \}, \[\]\)/.test(de) && /now \? deliveryWindow\(text, now\) : null/.test(de),
    "dates only after mount (a number — Date + offset would be a string): the prerender (build day) and first render match — no stale dates, no hydration mismatch");
console.log(failed ? `\n${failed} FAILED` : "\nALL PASSED");
process.exit(failed ? 1 : 0);
