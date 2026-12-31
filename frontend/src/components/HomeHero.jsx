import React from "react";
import { Link } from "react-router-dom";
import { ArrowUpRight } from "lucide-react";
import { mediaUrl } from "../lib/api";
import { track } from "../lib/analytics";
import { responsiveImage } from "../lib/img";
import { heroHasRoom, heroHeight, safeLink } from "../lib/homeCards";
import HeroTorch from "./HeroTorch";

/*
 * The homepage's main hero: headline and buttons left, the torch-lit shelf right.
 *
 * ~850px tall until 30 Dec 2026, it filled a whole screen by itself and pushed
 * everything after it out of sight; the workshop needed that room. Its height on
 * computers is now a setting (Admin → Pages → Homepage → Main hero, 380–720px,
 * 460 unless changed). It is a MINIMUM: longer words make it taller, never cut.
 * On phones the words decide.
 *
 * The photo carries one message. A second one at its foot returns by itself from
 * 640px up, where there is room for both.
 */
const hidden = (v) => String(v || "").trim() === "-";   // Admin: a single "-" hides a line

function Button({ to, label, main, testId }) {
    const url = safeLink(to);
    if (hidden(label) || !url) return null;
    const cls = `inline-flex items-center gap-2 px-6 py-3.5 text-sm font-medium transition-all ${main ? "bg-[#002B5C] text-[#FFFFFF] hover:bg-[#001F42]" : "border border-[#002B5C] hover:bg-[#F5F7FA]"}`;
    const inside = <>{label}{main && <ArrowUpRight size={16} strokeWidth={1.5} />}</>;
    return url.startsWith("/") ? <Link to={url} data-testid={testId} className={cls}>{inside}</Link>
        : <a href={url} target="_blank" rel="noopener noreferrer" data-testid={testId} className={cls}>{inside}</a>;
}

function Message({ label, text, cta, to, where, className, testId, ctaTestId }) {
    if ([label, text, cta].every(hidden)) return null;
    return (
        <div className={`absolute left-7 right-7 z-[2] text-[#FFFFFF] ${className}`} data-testid={testId}>
            {!hidden(label) && <div className="overline !text-white/70">{label}</div>}
            {!hidden(text) && <div className="font-serif text-xl sm:text-2xl mt-1.5 leading-tight">{text}</div>}
            {!hidden(cta) && (
                <Link to={to} onClick={() => track("hero_bookstore_click", { via: "torch", where })} data-testid={ctaTestId} className="ht-cta mt-4">
                    {cta} <span aria-hidden="true">→</span>
                </Link>
            )}
        </div>
    );
}

export default function HomeHero({ site, stats, priority, rich }) {
    const tall = heroHasRoom(site);
    const inside = safeLink(site.home_hero_bottom_link);
    return (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-0" style={{ "--hero-h": `${heroHeight(site)}px` }} data-testid="home-main-hero">
            <div className="lg:col-span-7 lg:min-h-[var(--hero-h)] px-6 md:px-12 lg:px-16 2xl:px-24 3xl:px-40 py-9 lg:py-10 flex flex-col justify-center">
                {!hidden(site.home_hero_overline) && <div className="overline fade-up">{site.home_hero_overline || "Est. 2017 · A Scholarly Press"}</div>}
                <h1 className="font-serif text-[2.2rem] sm:text-5xl lg:text-[clamp(2.7rem,4.1vw,3.9rem)] leading-[1.03] mt-3 text-[#002B5C] whitespace-pre-line fade-up" style={{ animationDelay: "100ms" }}>
                    {rich(site.home_hero_title || "A library for the\n*intellectually* restless.")}
                </h1>
                {!hidden(site.home_hero_body) && (
                    <p className="mt-4 max-w-xl text-base text-[#4B5563] leading-relaxed whitespace-pre-line fade-up" style={{ animationDelay: "200ms" }}>
                        {site.home_hero_body ||
                            "Oakbridge produces authoritative, reliable and opinion-influencing reference titles, legal commentaries, thematic books across various genres, and thought-leadership curated works for students, professionals and curious minds across the globe."}
                    </p>
                )}
                <div data-keep-clear className="mt-6 flex flex-wrap gap-3 fade-up" style={{ animationDelay: "300ms" }}>
                    <Button main to={site.home_hero_cta1_link || "/books"} label={site.home_hero_cta1_label || "Browse the Bookstore"} testId="hero-browse-books-link" />
                    <Button to={site.home_hero_cta2_link || "/what-we-do"} label={site.home_hero_cta2_label || "What We Do"} testId="hero-solutions-link" />
                </div>
                {stats.length > 0 && (
                    /* Bold, number and words alike (owner, 30 Dec 2026): one line that reads as three facts. */
                    <ul className="mt-7 pt-5 flex flex-wrap gap-x-8 gap-y-2 border-t border-[#002B5C]/15 max-w-2xl text-[#002B5C]" data-testid="hero-stats">
                        {stats.map((x, i) => (
                            <li key={x.id || i} className="flex items-baseline gap-2">
                                <span className="font-serif text-[1.7rem] leading-none font-bold">{x.value}</span>{" "}
                                <span className="text-[15px] font-bold">{x.label}</span>
                            </li>
                        ))}
                    </ul>
                )}
            </div>
            <div className="lg:col-span-5 relative min-h-[240px] sm:min-h-[340px] lg:min-h-[var(--hero-h)] bg-[#002B5C]">
                <img
                    {...responsiveImage(
                        mediaUrl(site.home_hero) || "https://images.unsplash.com/photo-1507842217343-583bb7270b66?auto=format&fit=crop&w=1600&q=85",
                        /* Under-declared on purpose below the split: a phone at DPR 2.6 asking
                           for 100vw fetches the 1200px file for a 390px-wide box, on the slowest
                           connection any visitor has. 60vw picks the 800px one. */
                        "(min-width: 1024px) 42vw, 60vw",
                        /* Priority only while this really is the LCP: with the banner carousel
                           above it, two images claiming it split the bandwidth. */
                        priority,
                    )}
                    /* Decorative: a mood image behind a gradient, and the admin can replace it,
                       so a description here would become a lie. */
                    alt=""
                    className="absolute inset-0 w-full h-full object-cover"
                />
                <div className="absolute inset-0 bg-gradient-to-t from-[#002B5C]/95 via-[#002B5C]/30 to-transparent" />
                <HeroTorch to="/books">
                    {!hidden(site.home_hero_badge) && (
                        <div className="absolute top-5 right-5 z-[2] bg-[#CC0033] text-white font-mono uppercase tracking-widest text-[10px] px-3 py-1.5">{site.home_hero_badge || "Spring 2026 catalogue"}</div>
                    )}
                    <Message className={tall ? "top-16" : "bottom-7"} where="cta" ctaTestId="hero-torch-cta" to="/books"
                        label={site.home_hero_quote_label || "Featured Publication"}
                        text={site.home_hero_quote || "\"A publisher's job is to ask the question the classroom has not yet thought of.\""}
                        cta={site.home_hero_torch_cta || "Find your next read"} />
                    {tall && (
                        <Message className="hidden lg:block bottom-8" where="bottom_cta" testId="hero-torch-bottom" ctaTestId="hero-torch-cta-bottom"
                            to={inside.startsWith("/") ? inside : "/books?new_release=true"}
                            label={site.home_hero_bottom_label || "New this season"}
                            text={site.home_hero_bottom_text || "Fresh titles in Law, Tax and English — straight from the press."}
                            cta={site.home_hero_bottom_cta || "See new releases"} />
                    )}
                </HeroTorch>
            </div>
        </div>
    );
}
