import React from "react";
import { BookCheck, Receipt, RotateCcw, Lock, PackageCheck, Truck, BadgeCheck } from "lucide-react";

/*
 * "Why buy from OakBridge" — under Buy Now on every in-stock book page (Dec 2026).
 *
 * WHY: the Growth funnel (19 Oct – 9 Dec 2026) showed 218 book-page viewers
 * and 9 add-to-carts (4%), while every cart that reached checkout paid. The
 * same titles are on Amazon and Flipkart, so the page has to say why buying
 * here is better. Every line must be TRUE for the book it sits on:
 *   * "Straight from the publisher" only on our own imprint's books
 *     (publisher_only) — on a title from another publisher it would be false.
 *   * No GST line: printed books are nil-rated, the store charges 0% tax and
 *     checkout takes no buyer GSTIN, so there is no input credit to promise.
 *   * "Invoice emailed" is real: the receipt email attaches the tax invoice
 *     (emailer.send_order_receipt).
 *   * "Damaged? Replaced or refunded" is section 3 of the live Refund Policy
 *     (31 Dec 2026): items that arrive damaged, defective or incorrect, told to
 *     us within 7 days, and nothing else. "14-day returns" stood here before
 *     and was never true. Change the policy and this line together.
 * On phones the same lines are a small row of icons with their titles (Dec
 * 2026): it sits right under Buy Now, and a boxed list pushed everything after
 * it a screen down. One DOM for both — the row is only different classes.
 * Admin → Book Page edits the title and lines (setting "pdp_why_buy") and can
 * switch the block off. Compare the funnel month on month — at ~30 book views
 * a week a split test can't reach an answer.
 */
export const DEFAULT_WHY_BUY = {
    enabled: true,
    title: "Why buy from OakBridge",
    items: [
        { title: "Straight from the publisher", text: "the current edition, never old stock", publisher_only: true, enabled: true },
        { title: "Invoice emailed", text: "with every order, ready for reimbursement", enabled: true },
        { title: "Damaged? Replaced or refunded", text: "tell us within 7 days of delivery", enabled: true },
        { title: "Secure payment", text: "UPI, cards, net banking", enabled: true },
    ],
};

// Picked from the words, like the trust badges: no match, no icon.
const ICONS = [
    [/publisher|edition|authentic|genuine/i, BookCheck],
    [/invoice|receipt|bill/i, Receipt],
    [/return|refund|exchange/i, RotateCcw],
    [/secure|payment|upi|safe/i, Lock],
    [/ship/i, PackageCheck],
    [/deliver|dispatch/i, Truck],
    [/original|quality/i, BadgeCheck],
];
const iconFor = (t) => (ICONS.find(([re]) => re.test(t || "")) || [])[1] || null;

// Our own imprint — the only books "straight from the publisher" may be said of.
export const isOwnImprint = (book) => /oakbridge/i.test(book?.publisher || "");

export function whyBuyItems(setting, book) {
    const s = setting && typeof setting === "object" ? setting : DEFAULT_WHY_BUY;
    if (s.enabled === false) return [];
    const own = isOwnImprint(book);
    return (Array.isArray(s.items) ? s.items : [])
        .filter((it) => it && it.enabled !== false && (it.title || it.text) && (!it.publisher_only || own))
        .slice(0, 6);
}

// Phones: one row for up to four lines, two rows of three for five or six.
// Spelled out so Tailwind's JIT keeps them.
const COLS = { 1: "grid-cols-1", 2: "grid-cols-2", 3: "grid-cols-3", 4: "grid-cols-4" };

export default function WhyBuyHere({ setting, book }) {
    const items = whyBuyItems(setting, book);
    if (!items.length) return null;
    const title = (setting && typeof setting === "object" ? setting.title : DEFAULT_WHY_BUY.title) ?? DEFAULT_WHY_BUY.title;
    return (
        <div className="mt-4 md:mt-5 md:max-w-md md:border md:border-[#E5E7EB] md:bg-[#F8FAFC] md:px-4 md:py-3" data-testid="pdp-why-buy">
            {title && <div className="hidden md:block text-sm font-medium text-[#002B5C]">{title}</div>}
            <ul className={`grid ${COLS[items.length] || "grid-cols-3"} gap-x-2 gap-y-3 text-center text-[11px] leading-tight text-[#374151] md:block md:mt-2 md:space-y-2 md:text-left md:text-sm`}>
                {items.map((it, i) => {
                    const Icon = iconFor(`${it.title} ${it.text}`);
                    return (
                        <li key={i} className="flex flex-col items-center gap-1 md:flex-row md:items-start md:gap-2.5">
                            {Icon ? <Icon size={16} strokeWidth={1.5} className="mt-0.5 flex-shrink-0 text-[#002B5C]" aria-hidden="true" />
                                : <span className="hidden md:block w-4 flex-shrink-0" aria-hidden="true" />}
                            <span>
                                {it.title && <span className="font-medium text-[#002B5C]">{it.title}</span>}
                                {/* A line with a title keeps only the title on phones. */}
                                {it.text && <span className={it.title ? "hidden md:inline" : undefined}>{it.title ? " — " : ""}{it.text}</span>}
                            </span>
                        </li>
                    );
                })}
            </ul>
        </div>
    );
}
