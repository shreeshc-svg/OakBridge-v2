import React from "react";
import { Link } from "react-router-dom";
import { ArrowUpRight } from "lucide-react";
import { mediaUrl } from "../lib/api";
import { track } from "../lib/analytics";

/**
 * "What's new at Oakbridge" — the latest additions, above the hero (Dec 2026).
 *
 * Data: GET /api/whats-new (backend/whats_new.py), already filtered to what
 * should show today and cut to admin's "show 1–3". Edited in Admin → Pages →
 * Homepage → What's new.
 *
 * An entry linked to the live workshop carries `live` (date, current price,
 * the standard price to strike through, seats left) straight from the
 * workshop, so it can never advertise a price the checkout won't charge. It
 * disappears on the server once the workshop is off sale.
 *
 * One entry: a single wide card. Two or three: cards side by side from `md`,
 * a swipeable row on phones (each card 85% wide so the next one peeks in and
 * says "there's more").
 */
const inr = (n) => `₹${Number(n).toLocaleString("en-IN")}`;

// Date-only strings ("2027-01-17") parse as UTC midnight; formatting in UTC
// keeps the prerendered HTML and the browser's first render identical (#418).
const fmtDate = (d) => {
    const t = Date.parse(d);
    return Number.isNaN(t) ? d : new Date(t).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
};

function Go({ to, children, className, id, testId }) {
    if (!to) return null;
    const onClick = () => track("whats_new_click", { id, to });
    // Links are checked on the server (whats_new_core.clean_link): a path on
    // this site or an https:// address, nothing else.
    return to.startsWith("/")
        ? <Link to={to} className={className} onClick={onClick} data-testid={testId}>{children}</Link>
        : <a href={to} target="_blank" rel="noopener noreferrer" className={className} onClick={onClick} data-testid={testId}>{children}</a>;
}

function Card({ it, wide }) {
    const live = it.live;
    const soldOut = live?.state === "sold_out";
    // The workshop entry falls back to the Academy logo, so it never shows an empty frame.
    const img = it.image || (live ? "/academy-logo.svg" : "");
    const isLogo = !it.image && !!live;
    const alt = it.image_alt || (live ? "Oakbridge Academy" : it.title);
    return (
        <article className={`bg-white border border-[#002B5C]/15 flex ${wide ? "flex-col md:flex-row" : "flex-col"} h-full`} data-testid="whats-new-card">
            {img && (
                <div className={`${wide ? "md:w-[38%] lg:w-[32%]" : ""} flex-shrink-0 ${isLogo ? "bg-[#F3F0FA] flex items-center justify-center p-6" : "bg-[#F5F7FA]"}`}>
                    <picture>
                        {it.image_mobile && <source media="(max-width: 767px)" srcSet={mediaUrl(it.image_mobile)} />}
                        <img src={isLogo ? img : mediaUrl(img)} alt={alt} loading="eager"
                            className={isLogo ? "w-[110px] md:w-[150px] h-auto" : "w-full h-full object-cover aspect-[16/9] md:aspect-auto"} />
                    </picture>
                </div>
            )}
            <div className="p-5 md:p-7 flex flex-col gap-3 flex-1">
                {(it.badge || soldOut) && (
                    <span className={`self-start text-[11px] font-semibold uppercase tracking-[0.14em] px-2 py-1 ${soldOut ? "bg-[#4B5563] text-white" : "bg-[#CC0033] text-white"}`}>
                        {soldOut ? "Sold out" : it.badge}
                    </span>
                )}
                <h3 className={`font-serif text-[#002B5C] leading-tight ${wide ? "text-2xl md:text-3xl" : "text-xl md:text-2xl"}`}>{it.title}</h3>
                {it.text && <p className="text-sm md:text-base text-[#4B5563] leading-relaxed whitespace-pre-line">{it.text}</p>}
                {live && (
                    <div className="text-sm text-[#1F2937] space-y-1" data-testid="whats-new-live">
                        {(live.date || live.venue) && (
                            <div>{[live.date && fmtDate(live.date), live.time_text, live.venue].filter(Boolean).join(" · ")}</div>
                        )}
                        {!soldOut && live.price != null && (
                            <div className="flex flex-wrap items-baseline gap-x-2">
                                {live.tier_name && <span className="font-medium">{live.tier_name}:</span>}
                                <span className="text-lg font-semibold text-[#002B5C]">{inr(live.price)}</span>
                                {live.was && <s className="text-[#6B7280]">{inr(live.was)}</s>}
                                <span className="text-xs text-[#6B7280]">per seat</span>
                            </div>
                        )}
                        {!soldOut && live.few_left && <div className="text-[#CC0033] font-medium">Only {live.few_left} seats left</div>}
                    </div>
                )}
                <div className="flex flex-wrap gap-3 mt-auto pt-2">
                    {!soldOut && it.cta_label && (
                        <Go to={it.link} id={it.id} testId="whats-new-cta"
                            className="inline-flex items-center gap-2 bg-[#002B5C] text-white px-5 py-2.5 text-sm font-medium hover:bg-[#CC0033] transition-colors">
                            {it.cta_label} <ArrowUpRight size={14} strokeWidth={1.5} />
                        </Go>
                    )}
                    {it.cta2_label && (
                        <Go to={it.link2} id={it.id} testId="whats-new-cta2"
                            className="inline-flex items-center gap-2 border border-[#002B5C] text-[#002B5C] px-5 py-2.5 text-sm font-medium hover:bg-[#002B5C] hover:text-white transition-colors">
                            {it.cta2_label}
                        </Go>
                    )}
                </div>
            </div>
        </article>
    );
}

export default function WhatsNew({ data }) {
    const items = data?.items || [];
    if (!items.length) return null;
    const one = items.length === 1;
    return (
        <section className="bg-[#F5F7FA] border-b border-[#002B5C]/10 px-6 md:px-12 lg:px-16 2xl:px-24 py-6 md:py-8" aria-labelledby="whats-new-h" data-testid="whats-new">
            <h2 id="whats-new-h" className="overline mb-3 md:mb-4">{data.heading || "What's new at Oakbridge"}</h2>
            {one ? (
                <Card it={items[0]} wide />
            ) : (
                <div className={`flex gap-4 overflow-x-auto snap-x snap-mandatory -mx-6 px-6 pb-2 md:mx-0 md:px-0 md:pb-0 md:overflow-visible md:grid ${items.length === 2 ? "md:grid-cols-2" : "md:grid-cols-3"}`}>
                    {items.map((it) => (
                        <div key={it.id} className="snap-start flex-shrink-0 w-[85%] md:w-auto">
                            <Card it={it} />
                        </div>
                    ))}
                </div>
            )}
        </section>
    );
}
