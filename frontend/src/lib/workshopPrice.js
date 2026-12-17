/*
 * The workshop price breakup shown while the form is filled in — a copy of
 * backend/workshops_core.py attendee_lines(). Display only: the server prices
 * the booking again from its own data and Razorpay charges the SERVER total,
 * so a drift here can mislead a customer but can never under-charge.
 * scripts/test-workshop-price.mjs keeps the two in step on the agreed figures.
 */
export const WA_RE = /^(\+?91[\s-]?)?0?[6-9]\d{4}[\s-]?\d{5}$|^\+(?!91)\d[\d\s-]{6,17}$/;
export const EMAIL_RE = /^[^@\s,;<>]+@[^@\s,;<>]+\.[A-Za-z]{2,}$/;
// Same list and rules as workshops_core.INDIAN_STATES / clean_address (test-workshop-price.mjs compares).
export const INDIAN_STATES = [
    "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Goa", "Gujarat", "Haryana", "Himachal Pradesh", "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand", "West Bengal", "Andaman and Nicobar Islands", "Chandigarh", "Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Jammu and Kashmir", "Ladakh", "Lakshadweep", "Puducherry",
];
export const OUTSIDE_INDIA = "Outside India";
export const PIN_RE = /^[1-9]\d{5}$/;
export const POSTAL_RE = /^[A-Za-z0-9-]{3,10}$/;
export const GSTIN_RE = /^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$/;

// Group seat price (Dec 2026): EVERY seat in a booking of 2 gets price2, of 3+ gets
// price3 (empty/0 = none). Same as workshops_core.seat_price().
export const seatPrice = (tier, n) =>
    (n >= 3 && Number(tier?.price3)) || (n >= 2 && Number(tier?.price2)) || Number(tier?.price || 0);

export function attendeeLines(ws, tier, picks, n = 1) {
    const addons = ws?.addons || {};
    const books = addons.books || [];
    const ebooks = addons.ebooks || [];
    const seat = seatPrice(tier, n);
    const group = seat < Number(tier?.price || 0);
    const lines = [{ kind: "seat", label: `Seat · ${tier?.name || ""}${group ? ` (group of ${n})` : ""}`, amount: seat, gst: true, saving: Number(tier?.price || 0) - seat }];
    const chosenB = books.filter((b) => (picks.books || []).includes(b.key));
    if (chosenB.length) {
        const full = chosenB.reduce((s, b) => s + Number(b.price || 0), 0);
        const all = addons.books_bundle_price && chosenB.length === books.length && books.length > 1;
        const amount = all ? Number(addons.books_bundle_price) : full;
        lines.push({ kind: "books", label: all ? "Print books (both)" : "Print book", amount, gst: false, saving: full - amount });
    }
    const bkeys = chosenB.map((b) => b.key);
    const chosenE = ebooks.filter((e) => (picks.ebooks || []).includes(e.key) && bkeys.includes(e.for));
    if (chosenE.length) {
        const full = chosenE.reduce((s, e) => s + Number(e.price || 0), 0);
        const all = addons.ebooks_bundle_price && chosenE.length === ebooks.length && ebooks.length > 1;
        const amount = all ? Number(addons.ebooks_bundle_price) : full;
        lines.push({ kind: "ebooks", label: all ? "eBooks (both)" : "eBook", amount, gst: true, saving: full - amount });
    }
    if (ws?.free_ebook?.title) lines.push({ kind: "free", label: `Free eBook · ${ws.free_ebook.title}`, amount: 0 });
    return lines;
}

export const bookingTotal = (ws, tier, attendees) =>
    attendees.reduce((s, a) => s + attendeeLines(ws, tier, a, attendees.length).reduce((t, l) => t + l.amount, 0), 0);

/** Fill {placeholders}; a line using one with no value (no saving, no next
 * price, no group price) is dropped (null) rather than shown half-empty. */
export function fillCard(text, vars) {
    if (!text || !String(text).trim()) return null;
    let missing = false;
    const out = String(text).replace(/\{(\w+)\}/g, (m, k) => {
        if (!(k in vars)) return m;
        if (!vars[k]) missing = true;
        return vars[k];
    });
    return missing ? null : out;
}
