import React, { useEffect, useState } from "react";
import { ShoppingBag } from "lucide-react";
import { formatINR } from "../lib/api";

/*
 * Phones only: price + Add to Cart within thumb reach whenever the page's own
 * Add to Cart button is OFF SCREEN — below the fold as well as scrolled past.
 *
 * Dec 2026: it used to appear only once the button had scrolled ABOVE the
 * screen. On a phone the button sits ~1,500 px down (measured on an 812 px
 * screen: the whole first screen is the cover), so a reader who looked at the
 * cover and the price never saw a way to buy without scrolling two screens —
 * while the funnel showed 96% of book viewers leaving without adding to cart.
 * Now it shows from the first screen and hides while the real button is
 * visible, so the two never sit on screen together.
 *
 * It sits just above the bottom tray and stops short of the chat button on
 * the right, so it covers neither.
 */
// No "Free delivery" here: at 375 px it truncated to "Free de…" beside the
// price (seen live 10 Dec 2026); the site-wide top bar already says it.
export default function StickyBuyBar({ targetId, title, price, mrp, onAdd }) {
    const [show, setShow] = useState(false);
    useEffect(() => {
        // Looked up on every scroll, not observed once: on the live site the
        // button is re-created after first paint (prerendered HTML replaced on
        // hydration, loading -> loaded), and an IntersectionObserver set up at
        // mount kept watching the detached first copy — so the bar never
        // appeared (seen live 27 Nov 2026). One getElementById per frame of
        // scrolling is negligible.
        let raf = 0;
        const check = () => {
            raf = 0;
            const el = document.getElementById(targetId);
            if (!el) return setShow(false);
            const r = el.getBoundingClientRect();
            setShow(r.bottom < 0 || r.top > window.innerHeight);
        };
        const onScroll = () => { if (!raf) raf = requestAnimationFrame(check); };
        check();
        // The button can arrive after mount (loading -> loaded); check again shortly.
        const late = setTimeout(check, 600);
        window.addEventListener("scroll", onScroll, { passive: true });
        window.addEventListener("resize", onScroll);
        return () => {
            window.removeEventListener("scroll", onScroll);
            window.removeEventListener("resize", onScroll);
            clearTimeout(late);
            if (raf) cancelAnimationFrame(raf);
        };
    }, [targetId]);
    if (!show) return null;
    const struck = Number(mrp) > Number(price) ? Number(mrp) : null;
    return (
        <div className="md:hidden fixed left-2 right-[84px] z-30 bg-white border border-[#002B5C] shadow-lg flex items-center gap-2 px-3 py-2"
            style={{ bottom: "calc(var(--tray-h) + 0.5rem)" }} data-testid="sticky-buy-bar">
            <div className="min-w-0 flex-1">
                <div className="text-[11px] text-[#4B5563] truncate">{title}</div>
                <div className="flex items-baseline gap-1.5 leading-tight">
                    <span className="font-serif text-lg text-[#002B5C]">{formatINR(price)}</span>
                    {struck && <span className="text-[11px] text-[#6B7280] line-through">{formatINR(struck)}</span>}
                </div>
            </div>
            <button type="button" onClick={onAdd} className="inline-flex items-center gap-1.5 bg-[#002B5C] text-white px-3 py-2 text-sm font-medium whitespace-nowrap" data-testid="sticky-add-to-cart">
                <ShoppingBag size={15} strokeWidth={1.5} /> Add to cart
            </button>
        </div>
    );
}
