import React, { useEffect, useState } from "react";
import { ShoppingBag } from "lucide-react";
import { formatINR } from "../lib/api";
import { deliveryWindow, fmtRange } from "../lib/delivery";
import { isPrerender } from "../lib/runtime";

/*
 * Phones only: price, delivery date and Add to Cart within thumb reach
 * whenever the page's own Add to Cart button is OFF SCREEN — below the fold as
 * well as scrolled past — and gone while that button is visible, so the two
 * never sit on screen together.
 *
 * Dec 2026: full width, directly on top of the bottom tray. It used to be a
 * small card that stopped 84px short of the right edge to leave room for the
 * chat button; that left a ~110px button. Now the chat button (and back-to-top,
 * and the cookie notice) move UP instead: while the bar shows it sets
 * --buybar-h on <html>, which the .bottom-above-tray rules in index.css add to
 * their offset. Cleared when the bar hides or the page is left.
 *
 * The bar runs to the bottom of the screen and is padded by --tray-h: the tray
 * (z-40, above it) is a few px shorter than --tray-h, and a bar that merely
 * sat at bottom: var(--tray-h) showed a sliver of page between the two.
 */
const BAR_H = "3.75rem";
// The tray covers the bottom 4rem of the screen, so a button that is only
// "on screen" behind it is not one the reader can see or press.
const TRAY_PX = 64;

export default function StickyBuyBar({ targetId, price, mrp, onAdd, delivery, freeShipping = false }) {
    const [show, setShow] = useState(false);
    useEffect(() => {
        // Never in the prerender: the build runs effects too, and a bar baked
        // into the HTML is a node the first client render doesn't have
        // (React #418, see DeliveryEstimate).
        if (isPrerender()) return undefined;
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
            setShow(r.bottom < 0 || r.top > window.innerHeight - TRAY_PX);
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
    useEffect(() => {
        if (!show) return undefined;
        const root = document.documentElement;
        root.style.setProperty("--buybar-h", BAR_H);
        return () => { root.style.removeProperty("--buybar-h"); };
    }, [show]);
    if (!show) return null;
    const struck = Number(mrp) > Number(price) ? Number(mrp) : null;
    // Same promise and same dates as the line on the page (lib/delivery.js).
    const w = freeShipping ? deliveryWindow(delivery) : null;
    return (
        <div className="md:hidden fixed inset-x-0 bottom-0 z-30 bg-white border-t border-[#002B5C] shadow-[0_-4px_14px_rgba(0,30,70,0.12)]"
            style={{ paddingBottom: "var(--tray-h)" }} data-testid="sticky-buy-bar">
            <div className="flex items-center gap-3 px-4" style={{ height: BAR_H }}>
                <div className="flex-shrink-0 leading-tight whitespace-nowrap">
                    <div className="flex items-baseline gap-1.5">
                        <span className="font-serif text-xl leading-6 text-[#002B5C]">{formatINR(price)}</span>
                        {struck && <span className="text-[11px] text-[#6B7280] line-through">{formatINR(struck)}</span>}
                    </div>
                    {w && <div className="text-[11px] font-semibold text-[#15803D]" data-testid="sticky-delivery">Free · by {fmtRange(w)}</div>}
                </div>
                <button type="button" onClick={onAdd} className="flex-1 min-w-0 h-11 inline-flex items-center justify-center gap-2 bg-[#002B5C] text-white px-3 text-base font-medium whitespace-nowrap" data-testid="sticky-add-to-cart">
                    <ShoppingBag size={17} strokeWidth={1.5} /> Add to cart
                </button>
            </div>
        </div>
    );
}
