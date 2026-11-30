import React from "react";
import { Link } from "react-router-dom";
import { ArrowRight } from "lucide-react";
import { mediaUrl } from "../lib/api";
import { localise } from "./HeroFullscreen";

/*
 * Homepage hero as a bento grid (Dec 2026) — replaces the full-screen slider
 * by default (Admin → Pages → Homepage → Hero layout; "fullscreen" brings the
 * slider back). Same slides, same admin fields (eyebrow, title with *stars*,
 * subtitle, chips, buttons, cover, image, accent) — nothing to re-enter.
 *
 * WHY: every new book is visible at once (the slider hid three of four), and
 * nothing waits on an animation or on in-browser image processing, which is
 * what made the old hero slow on cheap phones and caused a hydration error.
 *
 * NEVER-BREAKS RULES (the brief: "make sure the text doesn't overlap or break
 * the UI"):
 *   - Text and cover never share space: the cover is a fixed-width,
 *     flex-shrink-0 column beside (or above, on phones) a min-w-0 text column.
 *     Nothing is absolutely positioned over anything else.
 *   - Every text line has a ceiling: titles line-clamp (3 on the big card, 2
 *     on small ones), subtitles clamp to 3, eyebrow / chips truncate, and
 *     long words wrap (break-words) instead of pushing the card wider.
 *   - Cards stretch to their row and push buttons to the bottom (mt-auto), so
 *     a short title and a long one still line up.
 *   - Image-only banners (no cover) show the image in its own box with the
 *     text BELOW it — never text over a photo of unknown brightness.
 * Pure render from props: identical on the prerender and in the browser, so
 * no hydration mismatch.
 */
const HEX = /^#[0-9a-f]{6}$/i;

function Rich({ text }) {
    return String(text || "")
        .split(/(\*[^*]+\*)/g)
        .filter(Boolean)
        .map((p, i) => (p.length > 2 && p.startsWith("*") && p.endsWith("*")
            ? <span key={i} className="text-[#CC0033]">{p.slice(1, -1)}</span>
            : <React.Fragment key={i}>{p}</React.Fragment>));
}

const plain = (t) => String(t || "").replace(/\*/g, "");

function Go({ to, className, children, label }) {
    const href = localise(to);
    if (!href) return <span className={className}>{children}</span>;
    return href.startsWith("/")
        ? <Link to={href} className={className} aria-label={label}>{children}</Link>
        : <a href={href} className={className} aria-label={label} target="_blank" rel="noopener noreferrer">{children}</a>;
}

const coverOf = (s) => {
    const raw = s.cover || s.cover3d;
    return raw ? mediaUrl(raw) || raw : "";
};
const imageOf = (s) => (s.image ? mediaUrl(s.image) || s.image : "");
const chipsOf = (s) => String(s.chips || "").split(/[|\n]/).map((c) => c.trim()).filter(Boolean).slice(0, 3);

function Eyebrow({ s }) {
    const accent = HEX.test(s.accent || "") ? s.accent : "#F59E0B";
    if (!s.eyebrow) return null;
    return (
        <div className="flex items-center gap-2 min-w-0">
            <span className="w-1.5 h-1.5 rounded-full flex-shrink-0" style={{ background: accent }} aria-hidden="true" />
            <span className="font-mono text-[10px] md:text-[11px] uppercase tracking-[0.18em] text-[#4B5563] truncate">{s.eyebrow}</span>
        </div>
    );
}

function Feature({ s, priority }) {
    const cover = coverOf(s);
    const image = !cover ? imageOf(s) : "";
    const chips = chipsOf(s);
    const title = plain(s.title) || s.alt || "";
    return (
        <article className="h-full border border-[#E8E1D3] bg-[#FBF8F1] flex flex-col" data-testid="hero-bento-feature">
            {image && (
                <Go to={s.link} className="block bg-[#F1EBDD] aspect-[16/9] overflow-hidden" label={title}>
                    <img src={image} alt={s.alt || title} className="w-full h-full object-cover" loading="eager" fetchpriority={priority ? "high" : undefined} decoding="async" />
                </Go>
            )}
            <div className={`flex-1 flex flex-col-reverse sm:flex-row gap-6 md:gap-8 p-6 md:p-10 ${image && !s.title ? "hidden" : ""}`}>
                <div className="min-w-0 flex-1 flex flex-col">
                    <Eyebrow s={s} />
                    {s.title && (
                        <h2 className="mt-3 font-serif text-[28px] leading-[1.1] md:text-4xl xl:text-5xl xl:leading-[1.05] text-[#002B5C] line-clamp-3 break-words">
                            <Go to={s.link} className="hover:underline decoration-1 underline-offset-4"><Rich text={s.title} /></Go>
                        </h2>
                    )}
                    {s.subtitle && <p className="mt-4 text-sm md:text-base text-[#4B5563] leading-relaxed line-clamp-3 break-words max-w-xl">{s.subtitle}</p>}
                    {chips.length > 0 && <div className="mt-3 text-xs text-[#6B7280] truncate">{chips.join(" · ")}</div>}
                    <div className="mt-auto pt-6 flex flex-wrap items-center gap-x-5 gap-y-3">
                        {s.link && (
                            <Go to={s.link} className="inline-flex items-center gap-2 bg-[#002B5C] text-white text-sm font-medium px-5 py-3 hover:bg-[#CC0033] transition-colors">
                                {s.cta_label || "Order now"} <ArrowRight size={15} strokeWidth={1.5} />
                            </Go>
                        )}
                        {s.cta2_link && s.cta2_label && (
                            <Go to={s.cta2_link} className="text-sm text-[#002B5C] border-b border-[#002B5C] pb-0.5 hover:text-[#CC0033] hover:border-[#CC0033]">{s.cta2_label}</Go>
                        )}
                    </div>
                </div>
                {cover && (
                    <Go to={s.link} className="flex-shrink-0 self-center sm:self-end w-36 sm:w-44 md:w-52 xl:w-60" label={title}>
                        <img src={cover} alt={s.alt || `${title} — cover`} className="w-full h-auto max-h-[340px] object-contain drop-shadow-[0_18px_22px_rgba(0,43,92,0.22)] transition-transform duration-300 hover:-translate-y-1"
                            loading="eager" fetchpriority={priority ? "high" : undefined} decoding="async" />
                    </Go>
                )}
            </div>
        </article>
    );
}

function Small({ s }) {
    const cover = coverOf(s) || imageOf(s);
    const chips = chipsOf(s);
    const title = plain(s.title) || s.alt || "";
    return (
        <article className="h-full border border-[#E8E1D3] bg-white hover:border-[#002B5C] transition-colors flex gap-4 md:gap-5 items-center p-4 md:p-5 min-h-[132px]" data-testid="hero-bento-card">
            {cover && (
                <Go to={s.link} className="flex-shrink-0 w-16 md:w-20" label={title}>
                    <img src={cover} alt={s.alt || `${title} — cover`} className={`w-full ${coverOf(s) ? "h-auto object-contain" : "aspect-[3/4] object-cover"} max-h-[120px] transition-transform duration-300 hover:-translate-y-0.5`} loading="lazy" decoding="async" />
                </Go>
            )}
            <div className="min-w-0 flex-1 flex flex-col">
                <Eyebrow s={s} />
                {title && (
                    <h3 className="mt-1.5 font-serif text-lg leading-snug text-[#002B5C] line-clamp-2 break-words">
                        <Go to={s.link} className="hover:underline decoration-1 underline-offset-2"><Rich text={s.title || s.alt} /></Go>
                    </h3>
                )}
                {chips.length > 0 && <div className="mt-1 text-xs text-[#6B7280] truncate">{chips.join(" · ")}</div>}
                {s.link && (
                    <Go to={s.link} className="mt-2 self-start text-xs font-medium text-[#002B5C] border-b border-current pb-0.5 hover:text-[#CC0033]">
                        {s.cta_label || "Order now"} →
                    </Go>
                )}
            </div>
        </article>
    );
}

export default function HeroBento({ slides = [], priority = false }) {
    const list = slides.slice(0, 4);
    if (!list.length) return null;
    const [first, ...rest] = list;
    return (
        <div className="px-6 md:px-12 lg:px-16 2xl:px-24 3xl:px-40 pt-6 md:pt-10 pb-8 md:pb-14" data-testid="hero-bento">
            <div className={`grid gap-4 md:gap-5 ${rest.length ? "lg:grid-cols-12" : ""}`}>
                <div className={rest.length ? "lg:col-span-7" : ""}>
                    <Feature s={first} priority={priority} />
                </div>
                {rest.length > 0 && (
                    <div className={`lg:col-span-5 grid gap-4 md:gap-5 ${rest.length === 1 ? "" : rest.length === 2 ? "md:grid-cols-2 lg:grid-cols-1" : "md:grid-cols-3 lg:grid-cols-1"} lg:auto-rows-fr`}>
                        {rest.map((s, i) => <Small key={s.id || i} s={s} />)}
                    </div>
                )}
            </div>
        </div>
    );
}
