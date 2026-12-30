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
const parts = r("components/academy/formParts.jsx");
const ed = r("components/admin/AcademyPageEditor.jsx");
const ac = r("pages/Academy.jsx");
const adm = r("pages/admin/AdminWorkshops.jsx");

// page
check(!/dangerouslySetInnerHTML/.test(page + modal + parts + ed), "no raw HTML anywhere — admin text is always escaped");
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
check(/data-testid="reg-offer">\{tier\.name\}\{top > tier\.price \? " \| Offer" : ""\}/.test(modal), "register: '<seat> | Offer' badge, 'Offer' only while it's below the standard price");
check(/data-testid="academy-offer-badge"/.test(page) && /w-full flex items-center justify-center gap-2\.5 bg-\[#16A34A\]/.test(page), "price card: offer badge full width, button-sized");
check(/b\.cta2_link === "register" && b\.cta1_link !== "register" \? amber : ghost/.test(page), "intro: the Register button is the mustard one");
// Insights tracking (Dec 2026)
const trk = r("lib/academyTrack.js"), ins = r("components/admin/AcademyInsights.jsx");
check(/navigator\.webdriver \|\| isStaffBrowser\(\)/.test(trk) && /sendBeacon/.test(trk) && /api\.post\("\/academy\/t"/.test(trk) && !/localStorage\.getItem\("oakbridge_token"\)/.test(trk), "tracking: staff/bots skipped; anonymous by beacon; signed-in via the API client (which alone holds the token)");
check(/if \(!preview\) trackAcademyOnce\("visit", "page", isAuthenticated\)/.test(page) && /onClickCapture=\{onClickCapture\}/.test(page), "Academy page: one visit per session + clicks (never in staff preview)");
check(/step === 1\) trackAcademyOnce\("visit", "register", isAuthenticated\)/.test(modal) && /step === 2\) trackAcademyOnce\("step", "books"/.test(modal) && /step === 3\) trackAcademyOnce\("step", "review"/.test(modal) && /trackAcademy\("step", "pay", isAuthenticated\)/.test(modal) && /if \(!open \|\| preview\) return;/.test(modal), "registration steps tracked (not in preview)");
check(/disabled=\{!x\.can_market\}/.test(ins) && /disabled=\{!canMail\(u\) \|\| !!busy\}/.test(ins) && /u\.start_id \? u\.can_remind && !u\.emailed_at : u\.can_market/.test(ins) && /disabled=\{!u\.remind \|\| !!busy\}/.test(ins), "Insights: only people who agreed can be listed / reminded");
check(/if \(!preview\) academyStarted\(/.test(modal) && modal.indexOf('data-testid="reg-save-notice"') > 0 && /useState\(false\);\s*\/\/ step 1/.test(modal), "step 1 is kept only on Continue, never in preview, with the notice shown and the reminder box empty");
check(/\["insights", "Insights"\]/.test(adm), "Admin → Academy workshops → Insights tab");
// routing
check(/if \(academy\?\.page\) return <AcademyPage/.test(ac) && /data-testid="academy-loading"/.test(ac) && !/WorkshopPage|ComingSoon/.test(ac), "/academy: the Academy page only; a quiet placeholder while loading (no old page flash)");
check(!existsSync(join(SRC, "components/academy/WorkshopPage.jsx")), "old single-workshop page removed");
check(ac.includes('previewId !== "page" ? previewId : ""') && /\/admin\/academy-page\/preview/.test(ac), "staff preview: /academy?preview=page (older ?preview=<workshop id> links too)");
check(/useBootState\("academyPage", null\)/.test(ac), "hydrates from boot state (no React #418)");
// pop-up
check(/role: "dialog", "aria-modal": "true"/.test(modal) && /e\.key === "Escape"/.test(modal) && /document\.body\.style\.overflow = "hidden"/.test(modal), "pop-up: real dialog, Esc closes, page locked behind");
check(/hasBooks \? \["You", "Books \(optional\)", "Review & pay"\] : \["You", "Review & pay"\]/.test(modal) && /api\.post\("\/workshops\/book"/.test(modal) && /api\.post\("\/workshops\/verify"/.test(modal), "3 named steps (2 without books); books via the same server booking + verify");
// Registration order (Dec 2026): step 1 = who you are, step 3 = where you live. Each step's own
// source is cut out so a field that drifts back to the wrong step fails here.
const at = (s) => { const i = modal.indexOf(s); if (i < 0) throw new Error(`RegisterModal: "${s}" not found`); return i; };
const step1 = modal.slice(at("{!isOpen && a.name"), at("{step === 2 && ("));
const step3 = modal.slice(at("{step === 3 && ("), at("{/* Back is here on every screen"));
const labels = (s) => [...s.matchAll(/label=(?:"([^"]+)"|\{abroad \? "([^"]+)")/g)].map((m) => m[1] || m[2]);
check(labels(step1).join(" | ") === "Full name * | Email * | WhatsApp number *" && !/<select/.test(step1), "step 1 asks name, email and WhatsApp only");
check(!/street|house|City \*/i.test(step3) && />State \*</.test(step3) && /"Postal code \*" : "PIN code \*"/.test(step3) && /Organisation \/ designation \(optional\)/.test(step3) && /GSTIN \(optional/.test(step3), "step 3 asks state and PIN (required), organisation and GSTIN (optional); no street or city (owner, 28 Dec 2026)");
const fn = (name) => { const s = modal.slice(at(`const ${name} = `)); return s.slice(0, s.search(/\r?\n    \};/)); };
check(!/\.(line|city|state|pin)`\]/.test(fn("checkDetails")) && ["state", "pin"].every((k) => fn("checkAddresses").includes("`${i}." + k + "`")), "step 1 is checked without state and PIN; step 3 checks both");
check(/step === 1 && stopAt\(checkDetails\(\)/.test(fn("next")) && /stopAt\(\{ \.\.\.checkDetails\(\), \.\.\.checkAddresses\(\), \.\.\.checkReview\(\) \}/.test(fn("pay")) && fn("pay").indexOf("stopAt") < fn("pay").indexOf("/workshops/book"), "Continue checks step 1; Pay checks everything before booking");
check(/if \(DETAIL_KEY\.test\(key\)\) \{ setStep\(1\);/.test(fn("stopAt")) && /setJump\(\{ key \}\)/.test(fn("stopAt")) && /scrollIntoView\(\{ block: "center" \}\)/.test(modal), "only a name/email/WhatsApp error goes back to step 1; the first bad field is focused and scrolled to");
// The rule itself, run: which step owns an error key.
const DETAIL = new RegExp(modal.match(/const DETAIL_KEY = \/(.+)\/;/)[1]);
check(["0.name", "9.email", "10.whatsapp"].every((k) => DETAIL.test(k)) && ["0.line", "3.city", "0.state", "10.pin", "gstin", "consent"].every((k) => !DETAIL.test(k)), "error keys: details -> step 1, address / GSTIN / consent -> step 3");
// Same address: the copier, run on real data.
const sameAsFirst = new Function(`return ${modal.match(/const sameAsFirst = (.+);/)[1]}`)();
const three = [{ name: "A", address: { line: "L1", pin: "1" } }, { name: "B", address: { line: "" } }, { name: "C", address: { line: "X" } }];
const copied = sameAsFirst(three);
check(copied.map((a) => a.name + a.address.line).join() === "AL1,BL1,CL1" && copied[1].address !== copied[0].address && three[1].address.line === "", "same address: attendee 1's goes to everyone, as separate copies");
check(!/setPeople\(\(p\)/.test(modal.replace(/const change = .+/, "")) && /i === 0 && n > 1 && \(/.test(modal), "every change to the list keeps the ticked address in step; the tick shows for 2+ attendees");
// The event comes first on the page
check(/asPage && step === 1 \? \(/.test(modal) && at("<EventIntro") < at("{/* form */}") && /<EventLine ws=\{ws\} \/>/.test(modal), "page: the event above the form; pop-up and later steps: one line");
check(["ws.title", "ws.lead", "ws.time_text", "ws.venue", "workshopDate(ws.date)", "(ws.benefits || [])"].every((k) => parts.includes(k)) && /\.slice\(0, 4\)/.test(parts), "event facts and up to 4 benefits come from the workshop data");
check(/ws\.next_tier\?\.price > tier\.price && /.test(modal) && !/tier\.(start|end|until|date)/.test(modal + parts), "next price shown when there is one; never when it changes");
// Phones and accessibility
check(/htmlFor=\{id\}/.test(parts) && /<input id=\{id\}/.test(parts) && /"aria-invalid": true, "aria-describedby"/.test(parts) && !/<Field (?!id=)/.test(modal), "every field: label tied to its box, errors tied to the field");
check(/type="email" inputMode="email"/.test(step1) && /type="tel" inputMode="tel"/.test(step1) && /inputMode=\{abroad \? "text" : "numeric"\}/.test(step3) && ["name", "email", "tel"].every((k) => step1.includes(`"off" : "${k}"`)) && ["address-level1", "postal-code"].every((k) => step3.includes(`"off" : "${k}"`)), "right keyboard and autofill for each field (letters allowed in a foreign postal code)");
check(/input:not\(\[type="checkbox"\]\)[\s\S]{0,200}font-size: max\(16px, 1em\) !important/.test(r("index.css")) && /SCROLL_ROOM = "scroll-mt-\d+ scroll-mb-\d+"/.test(parts), "phones: 16px fields (no iOS zoom); a focused field clears the bottom bar");
check(/asPage \? "sticky z-30 !pr-\[88px\]/.test(modal) && !/z-\[61\]/.test(modal) && /mx-auto md:grid md:grid-cols/.test(modal), "phone bar: clear of the chat button, under the cookie banner and open chat; its parent isn't a grid (or it can't stick)");
check(/const actionLabel = .*"Continue →"/.test(modal) && /Don't need a book\? Just press Continue/.test(modal) && !/Next →/.test(modal), "Continue buttons; the books step says it can be skipped");
check(/attendees: ready \? people : \[\]/.test(parts) && /ready=\{!Object\.keys\(\{ \.\.\.checkDetails\(\), \.\.\.checkAddresses\(\) \}\)\.length\}/.test(modal), "preview test emails use the form only once it is complete (else a sample, and it says so)");
check(/md:grid-cols-\[1fr_340px\]/.test(modal) && /md:hidden flex items-center gap-3/.test(modal), "desktop: breakup beside the form; phone: full-screen with total + Continue fixed at the bottom");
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
