/**
 * The /ebooks page and its header nav entry.
 *
 *     node frontend/scripts/test-ebooks-page.mjs
 *
 * A new customer-facing route has to be registered in five separate places, and
 * four of the five fail silently. Miss the prerenderer and crawlers get the
 * empty shell. Miss the backend sitemap list and the page is never volunteered
 * to Google — which is exactly how /solutions, /careers, /media and
 * /cookie-policy all shipped live and invisible. Miss the header and nobody
 * finds it at all.
 *
 * sanity-check's route-parity check catches the prerender/sitemap pair. Nothing
 * catches the rest, so it is caught here.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath, pathToFileURL } from "node:url";
import { dirname, join } from "node:path";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, "..", "..");
const SRC = join(HERE, "..", "src");

const DEFAULTS = (await import(pathToFileURL(join(SRC, "lib", "contentDefaults.js")).href)).default;

let failed = 0;
const check = (cond, label) => {
    console.log(cond ? "ok   " : "FAIL ", label);
    if (!cond) failed++;
};

/* Comments stripped: every file below explains this feature in prose that
   quotes the very strings being matched. Four assertions in this suite's
   history have passed against a comment. */
const code = (abs) =>
    readFileSync(abs, "utf8")
        .replace(/\/\*[\s\S]*?\*\//g, "")
        .replace(/"""[\s\S]*?"""/g, '""')
        .split("\n")
        .filter((l) => {
            const t = l.trim();
            return !t.startsWith("//") && !t.startsWith("#") && !t.startsWith("*");
        })
        .join("\n");

const page = code(join(SRC, "pages", "Ebooks.jsx"));
const app = code(join(SRC, "App.js"));
const header = code(join(SRC, "components", "Header.jsx"));
const adminNav = code(join(SRC, "pages", "admin", "AdminNavigation.jsx"));
const adminEbooks = code(join(SRC, "pages", "admin", "AdminEbooks.jsx"));
const pre = code(join(HERE, "prerender.js"));
const server = code(join(ROOT, "backend", "server.py"));
const catalog = code(join(SRC, "pages", "Catalog.jsx"));

console.log("-- the route is registered everywhere it has to be --");
check(/path="\/ebooks" element=\{<Ebooks \/>\}/.test(app), "App.js declares the route");
check(/import Ebooks from "@\/pages\/Ebooks"/.test(app), "and imports the page");
check(/"\/ebooks"/.test(pre), "prerender.js will render it, so crawlers get HTML and not the empty shell");
check(/"\/ebooks"/.test(server), "backend sitemap lists it, so Google is told it exists rather than having to stumble on it");
check(page.includes('path="/ebooks"'),
      "the canonical matches the route — sanity-check fails the build if a <Seo path> has no matching route");
check(page.includes("<Seo"), "and the page has a Seo block at all, which every route needs to pass checkRouteTitles");

console.log("\n-- it is reachable from the header --");
check(/\{ to: "\/ebooks", label: "eBooks" \}/.test(header),
      "DEFAULT_NAV carries an eBooks row, so an install with no saved menu shows it");
check(/\{ to: "\/ebooks", label: "eBooks", hidden: false \}/.test(adminNav),
      "and Admin -> Navigation offers the same row — a site WITH a saved menu replaces DEFAULT_NAV wholesale, "
      + "so the link has to exist on both sides or it never appears");
check(header.indexOf('"/ebooks"') > header.indexOf('"/books"'),
      "it sits after the Bookstore, since it is the same shelf in another format");

console.log("\n-- it honours the one eBook switch --");
check(page.includes('String(site?.ebook_enabled ?? "on").toLowerCase() !== "off"'),
      "read exactly the way every other eBook surface reads it, character for character");
check(catalog.includes('String(site?.ebook_enabled ?? "on").toLowerCase() !== "off"'),
      "the same literal the bookstore uses — one switch, not two implementations of one switch");
check(/canGoToReader \?/.test(page) && page.includes("ebooks-reader-off"),
      "with the switch off it says so instead of rendering a button that goes nowhere");
check(page.includes('site?.ebook_url ?? EREADER_FALLBACK'),
      "and the destination comes from ebook_url, so it moves without a deploy");

console.log("\n-- it claims no discount it cannot back --");
/* CSS carries percentages that are not claims — gradient stops, widths,
   opacities. Strip the style values first, then look at what is left, which is
   prose. Without this the hero's radial-gradient stop positions read as a "20%
   off" claim, which is how this assertion failed on its first run. */
const prose = page
    .replace(/radial-gradient\([^)]*\)/g, "")
    .replace(/\b\d+(\.\d+)?%\s*[,)]/g, "");
const nums = prose.match(/\b\d{1,2}%/g) || [];
check(nums.length === 0,
      `no discount percentage in the copy ${nums.join(", ")} — there is no discount arithmetic anywhere in this `
      + "codebase, the print badge is derived per title from original_price and ebook_price is uploaded absolutely, "
      + "so a number written here would be a promise the code cannot keep");
/*
 * The on-site "Titles with an eBook" button was removed on request, so every
 * eBook call to action on this page now leaves for the eReader. That is a
 * deliberate choice, not an oversight — asserted here so it stays one, and so
 * that the tracking below stays the only thing standing between us and a
 * visitor we cannot follow.
 */
check(!page.includes("/books?ebook=true"),
      "the on-site filtered-catalogue button is gone, as asked");
check(page.includes("ebook_cta_clicked"),
      "leaving for the eReader is tracked, because that click is the last thing we can see before the visitor is on another site");

console.log("\n-- storefront-first (Nov 2026 redesign) --");
/* Real covers sell; illustrations explained. The three animated drawings this
   page used to carry were taken off it here and deleted in Dec 2026, along with
   their CSS and the checks that measured them. */
check(page.includes('fetchBooks({ limit: 1000 })') && page.includes('ebookEdition(b, site, "plp")') && /\.filter\(\(x\) => x\.ed\.linked\)/.test(page),
      "the shelf is the real catalogue, filtered by the SAME eBook rules as the bookstore cards (lib/ebook.js) — switch, link and price gates in one place");
check(page.includes('data-testid="ebooks-shelf"') && page.includes('data-testid="ebooks-card"') && page.includes('data-testid="ebooks-search"'),
      "hero search, the shelf and its cards are all on the page");
check(/ed\.price != null && print && ed\.price < print \? print - ed\.price : 0/.test(page),
      "'Save ₹X vs print' is worked out per title from its own two prices, and only when the eBook really is cheaper — no blanket claim");
check(page.includes('onLeave("ebooks_shelf", ed.url, b)'), "every per-title exit to the eReader is tracked too, with the title");
check(page.includes("prefers-reduced-motion"), "the hover tilt and float stop for people who asked for less motion");
console.log("\n-- the copy is admin-editable --");
for (const key of ["eb_eyebrow", "eb_headline", "eb_accent", "eb_body",
                   "eb_print_title", "eb_ebook_title", "eb_cta_headline",
                   "eb_cloud_kicker", "eb_cloud_tagline", "eb_cloud_body",
                   "eb_art_title", "eb_art_author", "eb_art_chapter", "eb_art_pages"]) {
    check(typeof DEFAULTS[key] === "string" && DEFAULTS[key].length > 0,
          `${key} has a default, so an unset key never renders blank`);
    check(adminEbooks.includes(`"${key}"`), `${key} is editable in Admin -> E-Books`);
}
check(adminEbooks.includes('collectionKey="page_eb_print"') && adminEbooks.includes('collectionKey="page_eb_ebook"'),
      "both bullet lists are editable collections");
check(page.includes('fetchCollection("page_eb_print")') && page.includes('fetchCollection("page_eb_ebook")'),
      "and the page reads those same two keys");
check(page.includes("resolveCollection("),
      "through resolveCollection, so a list an admin deliberately emptied stays empty instead of springing back to the defaults");

/*
 * These four, and the eb_art_* keys in the list above, drove the deleted
 * drawings, and nothing on the page reads them any more. The Admin fields are
 * still there, so the field and its default are still checked as a pair; remove
 * both sides and these checks together if the fields are ever retired.
 */
console.log("\n-- the leftover motion settings still match between Admin and the defaults --");
for (const key of ["eb_anim_enabled", "eb_portal_enabled", "eb_anim_beat", "eb_anim_flight"]) {
    check(typeof DEFAULTS[key] === "string" && DEFAULTS[key].length > 0, `${key} has a default`);
    check(adminEbooks.includes(`"${key}"`), `${key} is editable in Admin -> E-Books`);
}

console.log();
if (failed) {
    console.log(`${failed} assertion(s) failed`);
    process.exit(1);
}
console.log("all assertions passed");
