import React, { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { useCart } from "../context/CartContext";

/**
 * The Christmas look (Dec 2026): snow, a snowman and snow on the logo, fairy
 * lights under the header, snow on the footer and on book covers.
 *
 * WHAT SWITCHES IT ON: the running promotion's "Site look" (Admin → Coupons &
 * Promotions), so one switch and one pair of dates start and end both the offer
 * and the decorations. Nobody has to remember to take the snow down.
 *
 * WHY NOTHING HERE IS IN THE PRERENDERED PAGE: CartContext loads the promotion
 * after the first render and never while prerendering, so there is no hydration
 * mismatch and no page saved with snow in January. For the same reason every
 * piece except the footer's greeting is absolutely positioned: it arrives after
 * the page has been drawn, and must not push anything down.
 *
 * All of it is decoration: aria-hidden, no pointer events.
 */
const OFF_KEY = "oakbridge_snow_off";
const OFF_EVENT = "oakbridge:snow";

export function useChristmas() {
    const { promo } = useCart();
    return promo?.theme === "christmas";
}

function useSnowOff() {
    const [off, setOff] = useState(false);
    useEffect(() => {
        const read = () => {
            try { setOff(localStorage.getItem(OFF_KEY) === "1"); } catch { /* storage blocked: snow stays on */ }
        };
        read();
        window.addEventListener(OFF_EVENT, read);
        return () => window.removeEventListener(OFF_EVENT, read);
    }, []);
    return off;
}

/*
 * Plain elements moved by a CSS transform, not a canvas: the browser animates
 * them off the main thread, so taps stay quick on cheap phones (Search Console
 * flagged this site for slow taps before), and it stops by itself in a
 * background tab. Phones show half of them (index.css). Pale blue, because most
 * pages here are white. The spread comes from the index, not from random
 * numbers, so a re-render never makes the snow jump.
 */
const FLAKES = Array.from({ length: 44 }, (_, i) => {
    const secs = 11 + ((i * 7) % 10);
    return {
        left: `${(i * 37 + 5) % 100}%`,
        width: `${4 + ((i * 5) % 6)}px`,
        height: `${4 + ((i * 5) % 6)}px`,
        opacity: 0.55 + ((i * 3) % 4) / 10,
        "--dx": `${((i * 29) % 90) - 45}px`,
        animationDuration: `${secs}s`,
        animationDelay: `-${(i * 1.7) % secs}s`,
    };
});
// Nothing moves where someone is paying, signing in or filling a form.
const QUIET = /^\/(checkout|cart|order|pay|login|signup|register|forgot|reset|verify|unsubscribe|account|academy\/(register|booking))/i;

export function Snowfall() {
    const on = useChristmas();
    const off = useSnowOff();
    const { pathname } = useLocation();
    if (!on || off || QUIET.test(pathname)) return null;
    return (
        <div className="snow" aria-hidden="true" data-testid="snowfall">
            {FLAKES.map((s, i) => <i key={i} style={s} />)}
        </div>
    );
}

/** Movement that lasts needs an off switch (WCAG 2.2.2); this browser remembers it. */
export function FooterGreeting() {
    const on = useChristmas();
    const off = useSnowOff();
    if (!on) return null;
    const toggle = () => {
        try { off ? localStorage.removeItem(OFF_KEY) : localStorage.setItem(OFF_KEY, "1"); } catch { /* nothing to remember it in */ }
        window.dispatchEvent(new Event(OFF_EVENT));
    };
    return (
        <p className="mb-6 text-sm text-white/80" data-testid="festive-greeting">
            <span className="text-[#F5C451]">Merry Christmas</span> and a happy new year from all of us at OakBridge.{" "}
            <button type="button" onClick={toggle} className="underline underline-offset-4 hover:text-white motion-reduce:hidden" data-testid="snow-toggle">
                {off ? "Let it snow" : "Stop the snow"}
            </button>
        </p>
    );
}

/**
 * Wraps the logo: snow settled along its top edge, and a snowman in a cap
 * standing at its corner. (A red Santa hat came first; on our red logo nobody
 * could see it — owner, 22 Dec 2026. Hence the green cap and gold scarf, and an
 * outline, because half of him stands on red and half on the white header.)
 *
 * Sized in % of the logo, so he fits every logo on every screen without a
 * breakpoint: he reaches 56% down, just above the word "OakBridge", and sticks
 * out by 17% — less than the gap before the menu.
 */
export function FestiveLogo({ children }) {
    const on = useChristmas();
    return (
        <span className="relative inline-block">
            {children}
            {on && (
                <>
                    <svg aria-hidden="true" viewBox="0 0 120 14" preserveAspectRatio="none" className="absolute inset-x-0 -top-[2px] w-full h-[13%] pointer-events-none" data-testid="logo-snow">
                        <path d="M0 0H120V7C116 13 110 12 107 7 104 11 97 12 94 6 90 10 85 9 82 5 77 14 67 14 63 6 58 11 52 10 49 6 45 13 36 13 32 6 28 10 23 9 20 5 15 13 5 14 0 7Z" fill="#fff" stroke="#D6E6F5" strokeWidth=".8" />
                    </svg>
                    <svg aria-hidden="true" viewBox="0 0 64 90" className="absolute w-[38%] h-auto -right-[17%] -top-[12%] pointer-events-none" data-testid="logo-snowman">
                        <g stroke="#6B4423" strokeWidth="2.6" strokeLinecap="round" fill="none">
                            <path d="M14 62 3 52M6.5 55 3 59" />
                            <path d="M50 62 61 52M57.5 55 61 59" />
                        </g>
                        <circle cx="32" cy="68" r="20" fill="#F4F9FF" stroke="#7C9DBF" strokeWidth="2" />
                        <circle cx="32" cy="37" r="15.5" fill="#F4F9FF" stroke="#7C9DBF" strokeWidth="2" />
                        <circle cx="32" cy="66" r="2.3" fill="#1F2937" />
                        <circle cx="32" cy="75" r="2.3" fill="#1F2937" />
                        <path d="M37 52 46 67 39 70 32 54Z" fill="#E0A21B" />
                        <rect x="16" y="47.5" width="32" height="8" rx="4" fill="#F5B82E" stroke="#B97F0C" />
                        <circle cx="26" cy="36" r="2.4" fill="#1F2937" />
                        <circle cx="38" cy="36" r="2.4" fill="#1F2937" />
                        <path d="M31 39 44 42 31 44Z" fill="#F97316" />
                        <path d="M17 26C18 9 32 2 44 7 51 10 56 16 58 23L50 25C49 20 47 18 45 17 47 20 47 23 47 26Z" fill="#157A43" stroke="#0E5A31" strokeWidth="1.5" strokeLinejoin="round" />
                        <rect x="13.5" y="23" width="37" height="8" rx="4" fill="#fff" stroke="#7C9DBF" strokeWidth="1.5" />
                        <circle cx="55" cy="26" r="5" fill="#fff" stroke="#7C9DBF" strokeWidth="1.5" />
                    </svg>
                </>
            )}
        </span>
    );
}

/* One 160 px length of wire with four bulbs, repeated across. Behind the
   header's own menus (-z-10 inside the header's stacking context). */
const BULBS = [[20, 9.6, "#E11D2E"], [60, 9.6, "#F5C451"], [100, 9.6, "#1F9D61"], [140, 9.6, "#3B82F6"]];
export function HeaderLights() {
    if (!useChristmas()) return null;
    return (
        <svg aria-hidden="true" className="absolute left-0 top-full w-full h-[22px] -z-10 pointer-events-none" data-testid="header-lights">
            <defs>
                <pattern id="xmas-lights" width="160" height="22" patternUnits="userSpaceOnUse">
                    <path d="M0 1Q20 13 40 1T80 1M80 1Q100 13 120 1T160 1" fill="none" stroke="#14532D" strokeWidth="1.3" />
                    {BULBS.map(([x, y, c], i) => (
                        <g key={x} className={i % 2 ? "xmas-bulb xmas-bulb-b" : "xmas-bulb"}>
                            <rect x={x - 2} y={y - 4} width="4" height="3.5" fill="#14532D" />
                            <ellipse cx={x} cy={y + 4} rx="3.4" ry="5" fill={c} />
                        </g>
                    ))}
                </pattern>
            </defs>
            <rect width="100%" height="22" fill="url(#xmas-lights)" />
        </svg>
    );
}

/** Snow lying along the footer's top edge. The footer must be `relative`. */
export function FooterSnow() {
    if (!useChristmas()) return null;
    return (
        <svg aria-hidden="true" viewBox="0 0 1200 40" preserveAspectRatio="none" className="absolute inset-x-0 -top-px w-full h-6 md:h-9 pointer-events-none" data-testid="footer-snow">
            <path d="M0 0H1200V20C1150 34 1110 8 1050 18 990 30 950 38 890 22 840 9 800 14 740 26 680 38 640 12 580 16 520 20 490 36 420 28 360 21 330 8 270 16 210 25 170 38 110 28 70 21 40 12 0 20Z" fill="#fff" />
        </svg>
    );
}

/** On a book's cover: snow along the top and a gift tag with the saving. The box must be `relative`. */
export function CoverTrim({ show = true }) {
    const on = useChristmas();
    const { promo } = useCart();
    if (!on) return null;
    return (
        <>
            <svg aria-hidden="true" viewBox="0 0 240 18" preserveAspectRatio="none" className="absolute z-[1] inset-x-0 top-0 w-full h-2.5 md:h-4 pointer-events-none" data-testid="cover-snow">
                <path d="M0 0H240V8C232 15 222 13 214 7 206 14 192 17 182 8 172 13 160 12 152 7 142 17 124 17 114 8 104 14 92 13 84 7 74 16 56 17 46 8 38 13 24 13 16 7 10 11 4 11 0 9Z" fill="#fff" stroke="#C9DDEF" strokeWidth=".8" />
            </svg>
            {show && promo.kind === "percent" && !(promo.min_order > 0) && (
                <span className="absolute z-[1] bottom-0 left-0 bg-[#14532D] text-white text-[10px] md:text-xs font-semibold px-2 py-1 border-t-2 border-r-2 border-[#F5C451] pointer-events-none" data-testid="cover-gift-tag">
                    Additional {promo.value}% off
                </span>
            )}
        </>
    );
}
