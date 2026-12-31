import React, { useEffect, useState } from "react";
import { X, Truck } from "lucide-react";
import { useCart } from "../context/CartContext";
import { formatINR } from "../lib/api";
import { promoDiscount, stripLook } from "../lib/promotion";

// Christmas (components/Festive.jsx): evergreen, gold and berry instead of navy and amber.
const xmas = (promo) => promo?.theme === "christmas";
const boxTone = (promo) => (xmas(promo) ? "border-[#14532D] bg-[#F3FAF5]" : "border-[#F59E0B] bg-[#FFF8EB]");
const nameTone = (promo) => (xmas(promo) ? "text-[#B3122A]" : "text-[#B45309]");

/**
 * Festive promotion on the storefront (Admin → Coupons & Promotions).
 *
 *   PromoStrip      thin banner above the header on every page
 *   PromoBadge      under the price on a book page
 *   PromoCartLine   "Diwali Sale −₹120" in cart / checkout totals, or the
 *                   coupon line when the coupon saves more
 *   PromoHint       "Add ₹150 more for the Diwali Sale" below the minimum
 *
 * All read the one promotion CartContext loaded after the first render, so
 * nothing here exists in the prerendered page (an offer starts and ends
 * between builds) and none of it can disagree with the cart's totals.
 */
const DISMISS = "oakbridge_promo_strip_closed";
const endsOn = (iso) => {
    try {
        return new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short", timeZone: "Asia/Kolkata" });
    } catch {
        return "";
    }
};

/**
 * "Free delivery on every order" — Dec 2026. Read from the live settings
 * (free_ship_threshold, pdp_delivery) so it can never promise what checkout
 * doesn't do: a threshold > 0 says "over ₹X"; the days follow Settings.
 * Settings are boot state (CartContext), so the prerender and the first
 * render agree.
 */
export function freeLine(settings, short = false) {
    if (!settings) return "";
    const thr = Number(settings.free_ship_threshold ?? 0);
    const days = String(settings.pdp_delivery || "").trim();
    const what = !Number.isFinite(thr) || thr <= 0 ? "Free delivery on every order" : `Free delivery on orders over ${formatINR(thr)}`;
    if (short) return what;
    return `${what}, anywhere in India${days ? ` · ${days}` : ""}`;
}

/*
 * Which strip shows, decided in the render itself so one replaces the other in a
 * single step. The promotion's strip used to wait for an effect: the free-delivery
 * strip left, the page moved up, the promotion's strip came, the page moved down
 * (layout shift 0.10 on a phone, 28 Dec 2026). Reading sessionStorage while
 * rendering is safe here: `promo` is always null on the first render.
 * Both strips keep the same least height for the same reason.
 */
const STRIP_EVENT = "oakbridge:strip";
const STRIP_BOX = "min-h-[55px] md:min-h-[37px] flex items-center justify-center text-center leading-snug";
let closedId = null; // for browsers that block storage
function useStripClosed(id) {
    const [, again] = useState(0);
    useEffect(() => {
        const f = () => again((n) => n + 1);
        window.addEventListener(STRIP_EVENT, f);
        return () => window.removeEventListener(STRIP_EVENT, f);
    }, []);
    if (!id) return false;
    if (closedId === id) return true;
    try { return sessionStorage.getItem(DISMISS) === id; } catch { return false; }
}
const closeStrip = (id) => {
    closedId = id;
    try { sessionStorage.setItem(DISMISS, id); } catch { /* this page only */ }
    window.dispatchEvent(new Event(STRIP_EVENT));
};

export function FreeDeliveryStrip() {
    const { promo, settings } = useCart();
    const closed = useStripClosed(promo?.id);
    const text = freeLine(settings);
    // A running promotion shows its own strip, with this line appended to it.
    if (!text || (promo && promo.banner && !closed)) return null;
    return (
        <div data-testid="free-delivery-strip" className={`bg-[#002B5C] text-white text-[12px] md:text-[13px] px-4 py-1.5 ${STRIP_BOX}`}>
            <span><Truck size={14} strokeWidth={1.5} className="inline -mt-0.5 mr-1.5 text-[#F59E0B]" aria-hidden="true" />
            {text}</span>
        </div>
    );
}

export function PromoStrip() {
    const { promo, settings } = useCart();
    const closed = useStripClosed(promo?.id);
    if (!promo || !promo.banner || closed) return null;
    const look = stripLook(promo);
    return (
        <div data-testid="promo-strip" role="region" aria-label={promo.label}
            style={{ backgroundColor: look.bg, color: look.text }}
            className={`promo-strip relative ${look.size} px-10 py-2 ${STRIP_BOX}`}>
            <div><span className="font-semibold" style={{ color: look.accent }}>{promo.label}</span>
            <span className="mx-1.5 opacity-60">·</span>
            <span>{promo.message ? <><span className="hidden md:inline">{promo.message} — </span>{promo.offer}</> : promo.offer}</span>
            <span className="hidden sm:inline opacity-70"> · ends {endsOn(promo.ends_at)}</span>
            {/* One line, not two strips: the free-delivery promise rides along. */}
            {freeLine(settings) && <span className="hidden lg:inline opacity-80"> · {freeLine(settings, true)}</span>}</div>
            <button type="button" aria-label="Close" onClick={() => closeStrip(promo.id)}
                className="absolute right-1 top-1/2 -translate-y-1/2 w-8 h-8 flex items-center justify-center opacity-70 hover:opacity-100">
                <X size={14} />
            </button>
        </div>
    );
}

export function PromoBadge({ book, price = 0 }) {
    const { promo } = useCart();
    if (!promo || !book || book.product_type === "hamper") return null;
    // What ONE copy comes to, by the cart's own rule (cap, minimum order). 0 =
    // one copy alone doesn't earn it, so no figure is shown.
    const off = promoDiscount(promo, [{ price, quantity: 1, product_type: book.product_type }], Number(price) || 0);
    return (
        <div data-testid="promo-badge" data-keep-clear className={`mt-3 inline-flex flex-wrap items-center gap-x-2 gap-y-0.5 border ${boxTone(promo)} px-3 py-1.5 text-sm text-[#002B5C]`}>
            <span className={`font-semibold ${nameTone(promo)}`}>{promo.label}</span>
            <span>{promo.offer} — taken off at checkout</span>
            {off > 0 && <span className="font-semibold" data-testid="promo-badge-price">You pay {formatINR(Number(price) - off)}</span>}
        </div>
    );
}

// Bookstore (and any listing): the same badge as the book page, as a full
// row above the grid, so the offer is seen before a book is opened.
export function PromoBar({ className = "" }) {
    const { promo } = useCart();
    if (!promo) return null;
    return (
        <div data-testid="promo-bar" className={`flex flex-wrap items-center gap-x-3 gap-y-1 border ${boxTone(promo)} px-4 py-3 text-sm text-[#002B5C] ${className}`}>
            <span className={`font-semibold ${nameTone(promo)}`}>{promo.label}</span>
            <span>{promo.offer} — taken off at checkout</span>
            <span className="text-xs text-[#6B7280] sm:ml-auto">Ends {endsOn(promo.ends_at)}</span>
        </div>
    );
}

export function PromoCartLine({ coupon, onRemoveCoupon, className = "" }) {
    const { promo, discount, discountSource, couponOff } = useCart();
    if (!(discount > 0)) return null;
    const isPromo = discountSource === "promo";
    return (
        <>
            <div data-testid={isPromo ? "promo-discount-line" : "checkout-discount-line"} className={`flex justify-between text-[#CC0033] ${className}`}>
                <dt className="flex items-center gap-2">
                    {isPromo ? <span><b>{promo.label}</b></span> : <span>{coupon?.code}</span>}
                    {!isPromo && onRemoveCoupon && (
                        <button type="button" onClick={onRemoveCoupon} data-testid="checkout-coupon-remove" className="text-[#4B5563] hover:text-[#CC0033]" aria-label="Remove coupon">
                            <X size={12} strokeWidth={1.5} />
                        </button>
                    )}
                </dt>
                <dd className="font-mono">−{formatINR(discount)}</dd>
            </div>
            {isPromo && coupon && couponOff > 0 && (
                <p className="text-[11px] text-[#4B5563]" data-testid="promo-beats-coupon">
                    The {promo.label} saves you more than {coupon.code}, so it's applied instead (offers don't combine).
                </p>
            )}
        </>
    );
}

export function PromoHint({ className = "" }) {
    const { promo, promoShort, discountSource } = useCart();
    if (!promo || !(promoShort > 0) || discountSource === "promo") return null;
    return (
        <p data-testid="promo-hint" className={`text-xs text-[#B45309] ${className}`}>
            Add {formatINR(promoShort)} more for the <b>{promo.label}</b>: {promo.offer}.
        </p>
    );
}
