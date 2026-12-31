/**
 * What the floating things (Asterisk's button and card, the workshop tab) must
 * never sit on top of. Until 31 Dec 2026 they covered "Order now", the price
 * after the offer and the cart total on phones.
 *
 * BUY: every button that takes an order. Anything else that must stay readable
 * carries data-keep-clear (hero buttons, the offer's price, delivery dates,
 * cart totals, the bookstore's filters).
 */
export const BUY = [
    '[data-testid="add-to-cart-main-button"]', '[data-testid="buy-now-button"]', '[data-testid="preorder-button"]',
    '[data-testid="cart-checkout-button"]', '[data-testid="cart-page-checkout-button"]', '[data-testid="place-order-button"]',
    '[data-testid^="add-to-cart-"]', '[data-testid^="preorder-"]',
].join(",");
const KEEP = `${BUY},[data-keep-clear]`;

export const overlaps = (a, b) => Boolean(a && b && a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top);

export const boxCovers = (box) => {
    for (const el of document.querySelectorAll(KEEP)) {
        const r = el.getBoundingClientRect();
        if (r.width && r.height && overlaps(box, r)) return true;
    }
    return false;
};
export const covers = (el, pad = 8) => {
    if (!el) return false;
    const r = el.getBoundingClientRect();
    return Boolean(r.width) && boxCovers({ left: r.left - pad, right: r.right + pad, top: r.top - pad, bottom: r.bottom + pad });
};

/** Calls `check` as the page moves (once a frame at most) and a few times while it is still filling in. */
export function whenPageMoves(check) {
    let raf = 0;
    const run = () => { raf = 0; check(); };
    const soon = () => { if (!raf) raf = requestAnimationFrame(run); };
    window.addEventListener("scroll", soon, { passive: true });
    window.addEventListener("resize", soon);
    const ts = [600, 1800, 4000].map((ms) => setTimeout(soon, ms));
    return () => {
        window.removeEventListener("scroll", soon);
        window.removeEventListener("resize", soon);
        if (raf) cancelAnimationFrame(raf);
        ts.forEach(clearTimeout);
    };
}
