/**
 * The cart's festive-offer preview (lib/promotion.js) must agree with the
 * server (backend/promotions_core.py) — same cases as test_promotions.py.
 *
 *     node frontend/scripts/test-promotion.mjs
 */
import { readFileSync } from "node:fs";
import { fileURLToPath, pathToFileURL } from "node:url";
import { dirname, join } from "node:path";

const SRC = join(dirname(fileURLToPath(import.meta.url)), "..", "src");
const { promoDiscount, eligibleSubtotal, stripLook, contrast } = await import(pathToFileURL(join(SRC, "lib", "promotion.js")).href);
let failed = 0;
const check = (c, l) => { console.log((c ? "ok   " : "FAIL ") + l); if (!c) failed += 1; };

const d = { kind: "percent", value: 10, max_discount: 500, min_order: 999 };
const items = [{ price: 600, quantity: 2 }, { price: 649, quantity: 1, product_type: "hamper" },
    { price: 476, quantity: 1, preorder: true }, { price: 1756, quantity: 1, product_type: "pack" }];
check(eligibleSubtotal(items) === 2956, "hampers and pre-orders excluded, packs included");
check(promoDiscount(d, items, 4081) === 296, "10% of eligible, whole rupees");
check(promoDiscount(d, [{ price: 9000, quantity: 1 }], 9000) === 500, "capped");
check(promoDiscount(d, [{ price: 800, quantity: 1 }], 800) === 0, "below minimum: nothing");
check(promoDiscount({ ...d, kind: "flat", value: 150, max_discount: 0 }, [{ price: 100, quantity: 1 }], 1200) === 100, "flat never more than eligible");
check(promoDiscount(null, items, 4081) === 0, "no promotion");

console.log("-- storefront wiring --");
const strip = (s) => s.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
const ctx = strip(readFileSync(join(SRC, "context", "CartContext.jsx"), "utf8"));
check(/promoOff >= couponOff \? "promo" : "coupon"/.test(ctx), "better of coupon / promotion, tie to the promotion (as the server)");
check(/if \(isPrerender\(\)\) return;\s*try \{\s*const c = JSON\.parse\(localStorage\.getItem\(PROMO_KEY\)/.test(ctx), "never baked into the prerender");
const layout = readFileSync(join(SRC, "components", "Layout.jsx"), "utf8");
check(/<PromoStrip \/>\s*(<FreeDeliveryStrip \/>\s*)?<Header \/>/.test(layout), "banner strip above the header on every page (the free-delivery strip sits beside it, Dec 2026)");
const co = readFileSync(join(SRC, "pages", "Checkout.jsx"), "utf8");
check(co.includes("<PromoCartLine coupon={coupon} onRemoveCoupon={clearCoupon} />"), "checkout shows the occasion's line");
check(readFileSync(join(SRC, "pages", "BookDetail.jsx"), "utf8").includes("<PromoBadge book={book} price={activePrice} />"), "book page badge");
check(readFileSync(join(SRC, "lib", "adminNav.js"), "utf8").includes('label: "Coupons & Promotions"'), "admin menu renamed");

console.log("-- the strip's colours and size --");
check(stripLook({ theme: "christmas" }).bg === "#14532D" && stripLook({}).bg === "#002B5C" && stripLook({}).size.includes("text-[12px]"), "nothing set: the standard look, as before");
const own = stripLook({ theme: "christmas", strip_bg: "#a80f1d", strip_text: "#ffffff", strip_accent: "#ffe08a", strip_size: "large" });
check(own.bg === "#a80f1d" && own.accent === "#ffe08a" && own.size.includes("text-[16px]"), "the team's own colours and size win");
check(Math.round(contrast("#000000", "#ffffff")) === 21 && contrast("#14532D", "#FFFFFF") > 4.5 && contrast("#ffff00", "#ffffff") < 4.5, "hard-to-read pairs are caught");

console.log("-- the Christmas look --");
const fx = strip(readFileSync(join(SRC, "components", "Festive.jsx"), "utf8"));
const css = readFileSync(join(SRC, "index.css"), "utf8");
check(/return promo\?\.theme === "christmas"/.test(fx) && !/new Date\(|isPrerender/.test(fx), "switched on by the running promotion only, so never in the prerendered page");
check(["Snowfall", "HeaderLights", "FooterSnow", "FooterGreeting", "CoverTrim"].every((n) => new RegExp(`function ${n}\\([^)]*\\) \\{[\\s\\S]*?(if \\(!on|if \\(!useChristmas)`).test(fx)), "every piece checks it");
const QUIET = new RegExp(fx.match(/const QUIET = \/(.*)\/i;/)[1], "i");
check(["/checkout", "/cart", "/pay/1", "/payment-failed/1", "/order-confirmation/1", "/login", "/academy/register", "/account"].every((p) => QUIET.test(p)) && !["/", "/books", "/books/1", "/academy", "/authors"].some((p) => QUIET.test(p)), "no snow while paying, signing in or filling a form");
check(/\.snow\{[^}]*pointer-events:none/.test(css) && /prefers-reduced-motion: reduce\)\{ \.snow\{display:none\}/.test(css), "snow never catches a tap; off for people who ask for less motion");
check(/data-testid="snow-toggle"/.test(fx), "visitors can stop it");

console.log();
if (failed) { console.log(`${failed} check(s) failed`); process.exit(1); }
console.log("all checks passed");
