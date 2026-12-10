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
 * Admin → Book Page edits the title and lines (setting "pdp_why_buy") and can
 * switch the block off. Compare the funnel month on month — at ~30 book views
 * a week a split test can't reach an answer.
 */
export const DEFAULT_WHY_BUY = {
    enabled: true,
    title: "Why buy from OakBridge",
    items: [
        { title: "Straight from the publisher", text: "the current edition, never old stock", publisher_only: true, enabled: true },
        { title: "Invoice emailed", text: "with every order — ready for reimbursement", enabled: true },
        { title: "14-day returns", text: "", enabled: true },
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

export default function WhyBuyHere({ setting, book }) {
    const items = whyBuyItems(setting, book);
    if (!items.length) return null;
    const title = (setting && typeof setting === "object" ? setting.title : DEFAULT_WHY_BUY.title) ?? DEFAULT_WHY_BUY.title;
    return (
        <div className="mt-5 max-w-md border border-[#E5E7EB] bg-[#F8FAFC] px-4 py-3" data-testid="pdp-why-buy">
            {title && <div className="text-sm font-medium text-[#002B5C]">{title}</div>}
            <ul className="mt-2 space-y-2 text-sm text-[#374151]">
                {items.map((it, i) => {
                    const Icon = iconFor(`${it.title} ${it.text}`);
                    return (
                        <li key={i} className="flex items-start gap-2.5">
                            {Icon ? <Icon size={16} strokeWidth={1.5} className="mt-0.5 flex-shrink-0 text-[#002B5C]" aria-hidden="true" />
                                : <span className="w-4 flex-shrink-0" aria-hidden="true" />}
                            <span>
                                {it.title && <span className="font-medium text-[#002B5C]">{it.title}</span>}
                                {it.title && it.text ? " — " : ""}
                                {it.text}
                            </span>
                        </li>
                    );
                })}
            </ul>
        </div>
    );
}
