/*
 * Wishlist heart + free-delivery strip wiring (Dec 2026). Run: node scripts/test-wishlist.mjs
 */
import { readFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
const SRC = join(dirname(fileURLToPath(import.meta.url)), "..", "src");
const read = (f) => readFileSync(join(SRC, f), "utf8");
const code = (f) => read(f).replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
let failed = 0;
const check = (c, l) => { console.log((c ? "ok   " : "FAIL ") + l); if (!c) failed++; };
const heart = code("components/WishlistHeart.jsx");
check(/const on = hydrated && list\.includes\(book\.id\)/.test(heart), "heart empty on the prerender + hydrating render (no #418)");
check(/e\.preventDefault\(\);\s*e\.stopPropagation\(\)/.test(heart) && /aria-pressed=\{on\}/.test(heart), "a tap doesn't follow the card link; screen readers hear the state");
const wl = code("lib/wishlist.js");
check(/localStorage\.setItem\(KEY/.test(wl) && /api\.post\("\/my\/wishlist\/merge"/.test(wl), "guests: browser list; sign-in: merged into the account");
check(/else if \(signedIn\) \{\s*signedIn = false;\s*save\(\[\]\)/.test(wl), "sign-out clears the browser copy (shared computers)");
check(/syncWishlist\(user \|\| null\)/.test(code("components/Layout.jsx")), "Layout syncs on sign-in / sign-out");
check(/<WishlistHeart book=\{book\}/.test(code("components/BookCard.jsx")) && /<WishlistHeart book=\{book\} size=\{18\} withLabel/.test(code("pages/BookDetail.jsx")), "heart on cards and the book page");
check(/const wishCount = hydrated \? wishIds\.length : 0/.test(code("components/Header.jsx")) && /to="\/wishlist"/.test(code("components/Header.jsx")), "header heart with count -> /wishlist");
const app = code("App.js");
check(/path="\/wishlist"[\s\S]{0,200}<NoIndex title="Your wishlist" \/>/.test(app) && /path="marketing\/wishlists"/.test(app), "/wishlist (noindex) and Admin → Marketing → Wishlists routes");
const ea = code("components/EditionAlert.jsx");
check(/useState\(false\)/.test(ea) && /\/edition-alerts/.test(ea) && /className="hidden" aria-hidden="true"/.test(ea), "edition alert: starts off, separate opt-in, honeypot for guests");
const pb = code("components/PromoBits.jsx");
check(/thr <= 0 \? "Free delivery on every order" : `Free delivery on orders over/.test(pb), "strip says only what checkout does (threshold aware)");
check(/if \(!text \|\| \(promo && promo\.banner && !closed\)\) return null/.test(pb) && /freeLine\(settings, true\)/.test(pb), "one strip: a promotion carries the free-delivery line");
check(/<FreeDeliveryStrip \/>/.test(code("components/Layout.jsx")), "strip on every page");
console.log(failed ? `\n${failed} FAILED` : "\nALL PASSED");
process.exit(failed ? 1 : 0);
