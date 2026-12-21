/*
 * Academy page v2 (Dec 2026): the page (components/academy/AcademyPage.jsx),
 * the registration pop-up (RegisterModal.jsx) and the Admin editor
 * (components/admin/AcademyPageEditor.jsx). Source checks for the rules the
 * store asked for. Run: node scripts/test-academy-page.mjs
 */
import { readFileSync, existsSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const SRC = join(ROOT, "src");
const r = (p) => readFileSync(join(SRC, p), "utf8");
let failed = 0;
const check = (c, l) => { console.log((c ? "ok   " : "FAIL ") + l); if (!c) failed++; };

const page = r("components/academy/AcademyPage.jsx");
const modal = r("components/academy/RegisterModal.jsx");
const ed = r("components/admin/AcademyPageEditor.jsx");
const ac = r("pages/Academy.jsx");
const adm = r("pages/admin/AdminWorkshops.jsx");

// page
check(!/dangerouslySetInnerHTML/.test(page + modal + ed), "no raw HTML anywhere — admin text is always escaped");
check(/if \(link === "register"\) \{\s*if \(!ctx\.canBook\) return null;/.test(page), "register buttons only when bookings are open (or staff preview)");
check(/target="_blank" rel="noopener noreferrer"/.test(page), "outside links open safely in a new tab");
check(/prefers-reduced-motion: reduce/.test(page) && /paused\.current = true/.test(page) && /onTouchEnd/.test(page), "carousel: pauses on hover/touch, swipe, still under reduce-motion");
check(/rest\.map\(\(b, i\) =>/.test(page) && /b\.id === firstNav && <SubNav/.test(page), "sections drawn in the admin's order; sticky menu from the sections' menu labels");
check(/const items = ctx\.ws\?\.benefits/.test(page) && /pc\.show_strike !== false/.test(page), "workshop facts (benefits, price card) come live from the workshop, not the page text");
check(!/case "seats"|case "addons"/.test(page), "no seat-prices ladder or books table on the page (as asked)");
check(/hidden md:flex fixed inset-x-0 bottom-0/.test(page) && /md:hidden fixed left-2 right-\[84px\]/.test(page), "desktop sticky strip + phone Register bar (clear of the chat button)");
check(/const DEFAULT_LOGO = "\/academy-logo\.svg"/.test(page) && existsSync(join(ROOT, "public", "academy-logo.svg")) && existsSync(join(ROOT, "public", "academy-logo.png")), "Academy logo: SVG on the site, PNG for emails");
check(/navigate\(`\/academy\/register\$\{qs \? `\?\$\{qs\}` : ""\}`, \{ replace: true \}\)/.test(page) && /if \(!canBook/.test(page), "old ?register=1 links forward to /academy/register (replace — Back doesn't loop)");
const regPage = r("pages/WorkshopRegister.jsx"), app = r("App.js");
check(/<Route path="\/academy\/register"/.test(app) && /<RegisterModal ws=\{ws\} open asPage/.test(regPage) && /ws\.state === "open"/.test(regPage), "/academy/register: full-page form, only while bookings are open");
check(/if \(preview\) \{ setReg\(\{ open: true, want \}\); return; \}/.test(page) && /navigate\(`\/academy\/register/.test(page), "Register buttons go to the page; staff preview keeps the pop-up");
check(/if \(!open \|\| asPage\) return undefined;/.test(modal), "full-page form doesn't lock scrolling or close on Esc");
check(/<source media="\(max-width: 767px\)" srcSet=\{img\(s\.image_mobile\)\} \/>/.test(page) && /block w-full h-auto md:absolute/.test(page), "carousel: separate phone picture; phones show it whole (no crop)");
check(/data-testid="reg-offer"/.test(modal), "register: offer line next to the seat badge");
check(/data-testid="academy-offer-badge"/.test(page) && /w-full flex items-center justify-center gap-2\.5 bg-\[#16A34A\]/.test(page), "price card: offer badge full width, button-sized");
check(/b\.cta2_link === "register" && b\.cta1_link !== "register" \? amber : ghost/.test(page), "intro: the Register button is the mustard one");
// Insights tracking (Dec 2026)
const trk = r("lib/academyTrack.js"), ins = r("components/admin/AcademyInsights.jsx");
check(/navigator\.webdriver \|\| isStaffBrowser\(\)/.test(trk) && /sendBeacon/.test(trk) && /api\.post\("\/academy\/t"/.test(trk) && !/localStorage\.getItem\("oakbridge_token"\)/.test(trk), "tracking: staff/bots skipped; anonymous by beacon; signed-in via the API client (which alone holds the token)");
check(/if \(!preview\) trackAcademyOnce\("visit", "page", isAuthenticated\)/.test(page) && /onClickCapture=\{onClickCapture\}/.test(page), "Academy page: one visit per session + clicks (never in staff preview)");
check(/trackAcademyOnce\("visit", "register", isAuthenticated\)/.test(modal) && /trackAcademy\("step", "pay", isAuthenticated\)/.test(modal) && /if \(!open \|\| preview\) return;/.test(modal), "registration steps tracked (not in preview)");
check(/disabled=\{!x\.can_market\}/.test(ins) && /disabled=\{!u\.can_market\}/.test(ins), "Insights: only leads with marketing consent can be listed / reminded");
check(/\["insights", "Insights"\]/.test(adm), "Admin → Academy workshops → Insights tab");
// routing
check(/if \(academy\?\.page\) return <AcademyPage/.test(ac) && /data-testid="academy-loading"/.test(ac) && !/WorkshopPage|ComingSoon/.test(ac), "/academy: the Academy page only; a quiet placeholder while loading (no old page flash)");
check(!existsSync(join(SRC, "components/academy/WorkshopPage.jsx")), "old single-workshop page removed");
check(ac.includes('previewId !== "page" ? previewId : ""') && /\/admin\/academy-page\/preview/.test(ac), "staff preview: /academy?preview=page (older ?preview=<workshop id> links too)");
check(/useBootState\("academyPage", null\)/.test(ac), "hydrates from boot state (no React #418)");
// pop-up
check(/role: "dialog", "aria-modal": "true"/.test(modal) && /e\.key === "Escape"/.test(modal) && /document\.body\.style\.overflow = "hidden"/.test(modal), "pop-up: real dialog, Esc closes, page locked behind");
check(/\["Attendees", "Books", "Review & pay"\]/.test(modal) && /api\.post\("\/workshops\/book"/.test(modal) && /api\.post\("\/workshops\/verify"/.test(modal), "3 steps; books via the same server booking + verify");
check(/Active email ID \*/.test(modal) && /WhatsApp number \*/.test(modal) && /PIN code \*/.test(modal) && /State \*/.test(modal), "email, WhatsApp and full address required");
check(/md:grid-cols-\[1fr_340px\]/.test(modal) && /md:hidden flex items-center gap-3/.test(modal), "desktop: breakup beside the form; phone: full-screen with total + Next fixed at the bottom");
check(/if \(preview\) \{ toast/.test(modal) && /<PreviewTools/.test(modal), "preview: no payment, test-email tools instead");
// editor
check(/\/admin\/academy-page\/schema/.test(ed) && /function Fields\(/.test(ed), "editor forms are drawn from the server schema (new fields appear automatically)");
check(/draggable=/.test(ed) && /onDrop=/.test(ed) && /aria-label="Move up"/.test(ed) && /aria-label="Duplicate"/.test(ed) && /aria-label="Delete"/.test(ed), "sections + items: drag-and-drop, arrows, duplicate, delete");
check(/aria-label=\{b\.on \? "Hide" : "Show"\}/.test(ed), "show / hide without deleting");
check(/\{sa && <button[^>]*publish/.test(ed) && /\{sa && <button[^>]*reset/i.test(ed), "publish + reset for super admins only (the server enforces it too)");
check(/beforeunload/.test(ed), "warns before leaving with unsaved changes");
check(/<AcademyPageEditor sa=\{sa\} \/>/.test(adm), "Admin → Academy workshops → Academy page tab");
console.log(failed ? `\n${failed} FAILED` : "\nALL PASSED");
process.exit(failed ? 1 : 0);
