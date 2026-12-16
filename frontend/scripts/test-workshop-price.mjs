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
const HOT = { name: "Hot Seat", price: 3500 };
const sum = (picks) => P.attendeeLines(WS, HOT, picks).reduce((s, l) => s + l.amount, 0);
check(sum({ books: ["b1", "b2"], ebooks: ["e1", "e2"] }) === 5500, "seat + both books (1400) + both eBooks (600) = 5500");
check(sum({ books: ["b1"], ebooks: ["e1", "e2"] }) === 3500 + 550 + 300, "an eBook needs its print book");
check(sum({ books: ["b2"], ebooks: ["e2", "zz"] }) === 3500 + 1000 + 500, "single items at their own prices; unknown keys ignored");
check(sum({ books: [], ebooks: [] }) === 3500, "seat only");
const lines = P.attendeeLines(WS, HOT, { books: ["b1", "b2"], ebooks: ["e1", "e2"] });
check(lines.find((l) => l.kind === "books").saving === 150 && lines.find((l) => l.kind === "ebooks").saving === 200, "bundle savings 150 / 200");
check(lines.find((l) => l.kind === "free").amount === 0, "free eBook line at ₹0");
check(P.bookingTotal(WS, HOT, [{ books: ["b1", "b2"], ebooks: ["e1", "e2"] }, { books: ["b1"], ebooks: ["e1"] }]) === 5500 + 4350, "two attendees add up");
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
console.log(failed ? `\n${failed} FAILED` : "\nALL PASSED");
process.exit(failed ? 1 : 0);
