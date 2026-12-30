/** Homepage hero, cards and the team's own sections (lib/homeCards.js) + wiring. Run: node scripts/test-home-sections.mjs */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
const SRC = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "src");
const read = (p) => fs.readFileSync(path.join(SRC, p), "utf8");
const H = await import("data:text/javascript;base64," + Buffer.from(read("lib/homeCards.js")).toString("base64"));
let failed = 0;
const check = (c, l) => { console.log((c ? "ok   " : "FAIL ") + l); if (!c) failed++; };

check(H.cardsOf("stats", null, { home_stat1_value: "530+" }).map((x) => x.value).join() === "530+,320K,Global", "never saved: today's numbers, earlier edits included");
check(H.cardsOf("biz", { biz: null }, { home_biz2_title: "Forums" })[1].title === "Forums" && H.cardsOf("biz", {}, {}).length === 4, "cards: the older one-by-one edits still count");
check(H.cardsOf("biz", { biz: [] }, {}).length === 0, "cleared on purpose stays cleared");
check(H.cardsOf("imprints", { imprints: [{ title: "A" }, { title: "B", enabled: false }, { title: "" }, null] }, {}).length === 1, "switched-off, empty and broken rows are left out");
check(H.cardsOf("sections", { sections: [{ id: "a" }, { id: "b", heading: "x" }, { heading: "no id" }] }, {}).map((x) => x.id).join() === "b", "a section with nothing in it isn't shown");
check([undefined, "", "abc", "-5", 0].every((v) => H.heroHeight({ home_hero_height: v }) === 460) && H.heroHeight({ home_hero_height: "90" }) === 380 && H.heroHeight({ home_hero_height: "5000" }) === 720 && H.heroHeight({ home_hero_height: "520" }) === 520, "hero height: 460 unless set, 380 to 720");
check(!H.heroHasRoom({}) && H.heroHasRoom({ home_hero_height: "640" }), "the photo's second message only from 640px");
check(["/books", "/books?category=law#x", "https://a.in/b"].every((v) => H.safeLink(v) === v) && ["javascript:alert(1)", "//evil.in", "/\\evil.in", "http://a.in", "books", "", null, "https://a b"].every((v) => H.safeLink(v) === ""), "links: this site or https only");
const icons = read("components/HomeIcon.jsx");
check(H.ICONS.every((n) => new RegExp(`MAP = \\{[^}]*\\b${n}\\b`).test(icons)), "every icon offered in Admin can be drawn");

const home = read("pages/Home.jsx"), hero = read("components/HomeHero.jsx"), admin = read("pages/admin/AdminPages.jsx"), list = read("components/admin/HomeSections.jsx"), editor = read("components/admin/MediaListEditor.jsx");
check(/useBootState\("home:bundle"/.test(home) && /fetchCollection\("home-bundle"\)/.test(home) && !/const (VERTICALS|IMPRINT_TILES)/.test(home), "one request for all five lists, in the saved page too");
check(/hero-stats/.test(hero) && (hero.match(/font-bold/g) || []).length >= 2, "numbers and their words are bold");
check(/hidden\.has\("home\.main_hero"\) \? <h1 className="sr-only">/.test(home), "hero switched off: the page still has its h1");
const { SECTION_REGISTRY } = await import("data:text/javascript;base64," + Buffer.from(read("lib/sections.js")).toString("base64"));
const keys = SECTION_REGISTRY.find((g) => g.slug === "home").items.map((x) => x.key.slice(5));
const eds = admin.slice(admin.indexOf("const homeEditors = {"), admin.indexOf('data-testid="admin-pages"'));
check(keys.every((k) => new RegExp(`^ {8}${k}: `, "m").test(eds)), "every homepage section has an editor in Admin");
// Any home_ text the page reads must have a box in Admin: words nobody can change are how this list began.
const used = new Set([home, hero, read("components/AsteriskStrip.jsx")].join("\n").match(/\bhome_[a-z0-9_]+\b/g));
const lists = new Set([...Object.values(H.BUNDLE_KEYS), "home_hero_slides", "home_stores", "home_testimonials", "home_section_order", "home_bestsellers", "home_bestsellers_enabled", "home_bestsellers_speed"]);
const missing = [...used].filter((k) => !lists.has(k) && !admin.includes(`"${k}"`) && !admin.includes(`site.${k}`));
check(missing.length === 0, `every text of the homepage can be edited ${missing.join(", ")}`);
check(/freshSettings\(\)/.test(list) && /freshCollection\(SECTIONS_KEY\)/.test(list) && /freshCollection\(collectionKey\)/.test(editor), "Admin never saves on top of a minute-old copy");
check(/siteOk && <HomeSections/.test(admin), "lists wait for the saved texts, so a Save can't bring old defaults back");
console.log(failed ? `\n${failed} FAILED` : "\nALL PASSED");
process.exit(failed ? 1 : 0);
