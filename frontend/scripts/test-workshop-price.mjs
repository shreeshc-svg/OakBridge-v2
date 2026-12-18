/*
 * The workshop price breakup on /academy (src/lib/workshopPrice.js) must say
 * what the server charges (backend/workshops_core.py attendee_lines). Figures
 * are the agreed ones (Dec 2026) — the same as backend/tests/test_workshops.py.
 * Also: the page and admin screen keep the store's decisions (no tier dates,
 * no seat board, seat count only when few). Run: node scripts/test-workshop-price.mjs
 */
import { readFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
const SRC = join(dirname(fileURLToPath(import.meta.url)), "..", "src");
const P = await import(pathToFileURL(join(SRC, "lib", "workshopPrice.js")).href);
let failed = 0;
const check = (c, l) => { console.log((c ? "ok   " : "FAIL ") + l); if (!c) failed++; };

const WS = {
    addons: {
        books: [{ key: "b1", price: 550 }, { key: "b2", price: 1000 }], books_bundle_price: 1400,
        ebooks: [{ key: "e1", for: "b1", price: 300 }, { key: "e2", for: "b2", price: 500 }], ebooks_bundle_price: 600,
    },
    free_ebook: { title: "Who Controls Your Mind?" },
};
const HOT = { name: "Hot Seat", price: 3500, price2: 3200, price3: 3000 };
const sum = (picks) => P.attendeeLines(WS, HOT, picks).reduce((s, l) => s + l.amount, 0);
check(sum({ books: ["b1", "b2"], ebooks: ["e1", "e2"] }) === 5500, "seat + both books (1400) + both eBooks (600) = 5500");
check(sum({ books: ["b1"], ebooks: ["e1", "e2"] }) === 3500 + 550 + 300, "an eBook needs its print book");
check(sum({ books: ["b2"], ebooks: ["e2", "zz"] }) === 3500 + 1000 + 500, "single items at their own prices; unknown keys ignored");
check(sum({ books: [], ebooks: [] }) === 3500, "seat only");
const lines = P.attendeeLines(WS, HOT, { books: ["b1", "b2"], ebooks: ["e1", "e2"] });
check(lines.find((l) => l.kind === "books").saving === 150 && lines.find((l) => l.kind === "ebooks").saving === 200, "bundle savings 150 / 200");
check(lines.find((l) => l.kind === "free").amount === 0, "free eBook line at ₹0");
check(P.bookingTotal(WS, HOT, [{ books: ["b1", "b2"], ebooks: ["e1", "e2"] }, { books: ["b1"], ebooks: ["e1"] }]) === 2 * 3200 + 2000 + 850, "two attendees add up (both seats at 3,200)");
for (const [t, one, two, three] of [[HOT, 3500, 3200, 3000], [{ price: 4500, price2: 4200, price3: 4000 }, 4500, 4200, 4000],
    [{ price: 5500, price2: 5200, price3: 5000 }, 5500, 5200, 5000], [{ price: 7500, price2: 7250, price3: 7000 }, 7500, 7250, 7000]]) {
    const tot = (n) => P.bookingTotal(WS, t, Array.from({ length: n }, () => ({ books: [], ebooks: [] })));
    check(tot(1) === one && tot(2) === 2 * two && tot(3) === 3 * three && tot(10) === 10 * three, `group price ${one}: 2 = ${two} each, 3–10 = ${three} each`);
}
check(P.seatPrice({ price: 3500 }, 4) === 3500 && P.seatPrice({ price: 3500, price2: 3200 }, 5) === 3200, "no group price -> plain / 2-attendee price");
check(P.WA_RE.test("98765 43210") && P.WA_RE.test("+91 98765 43210") && P.WA_RE.test("+44 7911 123456") && !P.WA_RE.test("12345") && !P.WA_RE.test("5876543210"), "WhatsApp format (same idea as the server)");
check(P.GSTIN_RE.test("07ABCDE1234F1Z5") && !P.GSTIN_RE.test("BAD"), "GSTIN format");

const page = readFileSync(join(SRC, "components/academy/WorkshopPage.jsx"), "utf8");
check(!/\.start\b|\.end\b/.test(page), "the page never reads tier dates");
check(!/seatgrid|seat board/i.test(page.replace(/NO seat board/, "")), "no seat board");
check(/ws\.few_left \?/.test(page), "seat count only when the server says few are left");
check(/if \(preview\) \{ toast/.test(page), "preview never takes payment");
check(/api\.post\("\/workshops\/verify"/.test(page) && /order_id: r\.rzp_order_id/.test(page), "pays the server's Razorpay order and verifies on the server");
const ac = readFileSync(join(SRC, "pages/Academy.jsx"), "utf8");
check(/useBootState\("academyWorkshop", null\)/.test(ac), "/academy hydrates from boot state (no React #418)");
// Price card wording (admin-edited, Dec 2026)
const V = { tier: "Hot Seat", price: "₹3,500", saving: "₹4,000", next_price: "", next_tier: "", price2: "₹3,200", price3: "" };
check(P.fillCard("Book my seat at {price}", V) === "Book my seat at ₹3,500" && P.fillCard("{tier} · ON NOW", V) === "Hot Seat · ON NOW", "placeholders filled");
check(P.fillCard("Next price: {next_price}", V) === null && P.fillCard("2 for {price2}, 3+ for {price3}", V) === null, "a line with a missing value is hidden (last seat type / no 3+ price)");
check(P.fillCard("", V) === null && P.fillCard("  ", V) === null && P.fillCard("Plain {unknown}", V) === "Plain {unknown}", "empty line removed; unknown {words} left as typed");
check(/pc\.show_strike && top > tier\.price/.test(page) && !/Book my seat at \{formatINR/.test(page), "the card uses the admin's wording (no hard-coded button text)");
check(/<Was list=\{list\} price=\{p\}/.test(page) && /Number\(list\) > Number\(price\)/.test(page), "add-on tables strike the original price, only when higher");
check(/x\.list_price\) > Number\(x\.price\)/.test(page), "bundle strikes the sum of originals only when every item has one");
check(/data-testid="workshop-booking-seat"/.test(page) && /\{tier\.name\} seat · \{formatINR\(seatPrice\(tier, people\.length\)\)\}/.test(page), "the form says which seat type is being booked, at what price");
check(/x\.key === "agenda" && x\.on === false \? \{ key: "agenda_soon"/.test(page) && /agenda_soon: \(bg\) =>/.test(page), "hidden Agenda -> 'Agenda coming soon' in its place");
// Address (mandatory, Dec 2026) — same states and PIN rule as the server
const py = readFileSync(join(SRC, "..", "..", "backend", "workshops_core.py"), "utf8");
const pyStates = [...py.slice(py.indexOf("INDIAN_STATES = ("), py.indexOf(")\n", py.indexOf("INDIAN_STATES = ("))).matchAll(/"([^"]+)"/g)].map((m) => m[1]);
check(JSON.stringify(pyStates) === JSON.stringify(P.INDIAN_STATES) && P.INDIAN_STATES.length === 36, "state list matches the server (36)");
check(P.PIN_RE.test("122001") && !P.PIN_RE.test("022001") && !P.PIN_RE.test("12345"), "PIN: 6 digits, not starting 0");
check(/Active email ID \*/.test(page) && /WhatsApp number \*/.test(page) && /City \*/.test(page) && /data-testid=\{`workshop-address-\$\{i\}`\}/.test(page), "email, WhatsApp and address marked required on every attendee");
check(/\{preview && <PreviewTools/.test(page) && /\/test-email`/.test(page), "preview page has the test-email tools (staff only)");
// Page layout (drag-and-drop order, Dec 2026)
check(/sections\.map\(\(key, i\) => <React\.Fragment key=\{key\}>\{BLOCKS\[key\]/.test(page) && /\.filter\(\(x\) => x\.on !== false && \(x\.key === "agenda_soon" \|\| has\[x\.key\]\)\)/.test(page),
    "the page renders sections in the saved order, skipping hidden / empty ones");
check(["seats", "benefits", "addons", "agenda", "register", "faq"].every((k) => new RegExp(`\\b${k}: \\(bg\\) =>`).test(page)), "every section is a movable block");
const adm = readFileSync(join(SRC, "pages/admin/AdminWorkshops.jsx"), "utf8");
check(/draggable/.test(adm) && /onDrop=/.test(adm) && /aria-label="Move up"/.test(adm), "admin: drag-and-drop with arrow fallback (touch / keyboard)");
check(/x\.key === "register" \? true/.test(adm) && /"partner_consent_text", "layout", "price_card", "agenda_soon"\];/.test(adm), "admin: Register can't be hidden; layout is saved");
console.log(failed ? `\n${failed} FAILED` : "\nALL PASSED");
process.exit(failed ? 1 : 0);
