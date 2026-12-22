/**
 * Festive promotion — the browser's preview of backend/promotions_core.py.
 *
 * Same rules, so the cart shows what the order will charge: hampers and live
 * pre-orders don't earn the discount (but count towards the minimum order);
 * % off is rounded to whole rupees and capped; flat off is never more than
 * the eligible books are worth. The server recomputes it at order time — this
 * is only what the customer sees beforehand.
 */
export const PROMO_KEY = "oakbridge_promo_v1";

/**
 * How the strip above the header looks: the colours and size set on the
 * promotion, else the look's own (Christmas evergreen, otherwise navy). Shared
 * by the site and the preview in Admin, so the preview is what customers get.
 */
const STRIP_TEXT = {
    "": "text-[12px] md:text-[13px]",
    medium: "text-[14px] md:text-[15px]",
    large: "text-[16px] md:text-[18px]",
};
export function stripLook(promo) {
    const xmas = promo?.theme === "christmas";
    return {
        size: STRIP_TEXT[promo?.strip_size] || STRIP_TEXT[""],
        bg: promo?.strip_bg || (xmas ? "#14532D" : "#002B5C"),
        text: promo?.strip_text || "#FFFFFF",
        accent: promo?.strip_accent || (xmas ? "#F5C451" : "#F59E0B"),
    };
}

/** WCAG contrast between two #rrggbb colours, 1–21. Below 4.5 small text is hard to read. */
export function contrast(a, b) {
    const lum = (hex) => {
        const [r, g, bl] = [1, 3, 5].map((i) => {
            const c = parseInt(hex.slice(i, i + 2), 16) / 255;
            return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
        });
        return 0.2126 * r + 0.7152 * g + 0.0722 * bl;
    };
    const [x, y] = [lum(a), lum(b)].sort((m, n) => n - m);
    return (x + 0.05) / (y + 0.05);
}

export const eligibleSubtotal = (items) =>
    (items || []).reduce((n, i) => ((i.product_type || "book") === "hamper" || i.preorder ? n
        : n + Number(i.price || 0) * Number(i.quantity || 0)), 0);

export function promoDiscount(promo, items, subtotal) {
    if (!promo) return 0;
    const eligible = eligibleSubtotal(items);
    if (eligible <= 0 || subtotal < Number(promo.min_order || 0)) return 0;
    let d = promo.kind === "percent" ? Math.round((eligible * Number(promo.value)) / 100) : Number(promo.value);
    if (promo.kind === "percent" && Number(promo.max_discount) > 0) d = Math.min(d, Number(promo.max_discount));
    return Math.min(d, eligible);
}
