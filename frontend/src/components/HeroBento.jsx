import React, { useEffect } from "react";
import { Link } from "react-router-dom";
import { ArrowRight } from "lucide-react";
import { api, mediaUrl } from "../lib/api";
import { useBootState } from "../lib/boot";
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

/*
 * COVERS: the linked book's own cover first. A slide's "cover" upload is
 * usually a wide 3D render on a white canvas — the full-screen slider cut the
 * white away in the browser (slow on phones); on a light bento card it simply
 * vanished, and on a small card it shrank to 80×61 (seen live, Dec 2026). The
 * book's catalogue cover is portrait, clean and already on the CDN. Slides
 * that don't link to a book keep their uploaded cover, blended so its white
 * background disappears into the card.
 */
const bookIdOf = (s) => {
    const m = String(localise(s.link) || "").match(/^\/books\/([A-Za-z0-9-]+)/);
    return m ? m[1] : "";
};
const coverOf = (s, books) => {
    const b = books && books[bookIdOf(s)];
    if (b && b.cover_image) return { src: mediaUrl(b.cover_image) || b.cover_image, book: true };
    const raw = s.cover || s.cover3d;
    return raw ? { src: mediaUrl(raw) || raw, book: false } : null;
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

function Feature({ s, priority, books }) {
    const cover = coverOf(s, books);
    const image = !cover ? imageOf(s) : "";
    const chips = chipsOf(s);
    const title = plain(s.title) || s.alt || "";
    return (
        <article className="h-full border border-[#E8E1D3] bg-[#FBF8F1] flex flex-col lg:overflow-hidden" data-testid="hero-bento-feature">
            {image && (
                <Go to={s.link} className="block bg-[#F1EBDD] aspect-[16/9] overflow-hidden" label={title}>
                    <img src={image} alt={s.alt || title} className="w-full h-full object-cover" loading="eager" fetchpriority={priority ? "high" : undefined} decoding="async" />
                </Go>
            )}
            <div className={`flex-1 flex flex-col-reverse sm:flex-row gap-6 md:gap-8 p-6 md:p-10 ${image && !s.title ? "hidden" : ""}`}>
                <div className="min-w-0 flex-1 flex flex-col">
                    <Eyebrow s={s} />
                    {s.title && (
                        <h2 className="mt-3 font-serif text-[28px] leading-[1.1] md:text-4xl lg:text-[34px] xl:text-[40px] 2xl:text-5xl 2xl:leading-[1.05] text-[#002B5C] line-clamp-3 break-words">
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
                    <Go to={s.link} className="flex-shrink-0 self-center sm:self-end w-32 sm:w-40 lg:w-44 xl:w-52" label={title}>
                        <img src={cover.src} alt={s.alt || `${title} — cover`} className={`w-full h-auto max-h-[340px] lg:max-h-[44svh] object-contain transition-transform duration-300 hover:-translate-y-1 ${cover.book ? "shadow-[0_18px_30px_-14px_rgba(0,43,92,0.45)]" : "mix-blend-multiply"}`}
                            loading="eager" fetchpriority={priority ? "high" : undefined} decoding="async" />
                    </Go>
                )}
            </div>
        </article>
    );
}

function Small({ s, books }) {
    const c = coverOf(s, books);
    const cover = c ? c.src : imageOf(s);
    const chips = chipsOf(s);
    const title = plain(s.title) || s.alt || "";
    return (
        <article className="h-full border border-[#E8E1D3] bg-white hover:border-[#002B5C] transition-colors flex gap-4 md:gap-5 items-center p-4 md:p-5 min-h-[132px] lg:min-h-0 lg:overflow-hidden" data-testid="hero-bento-card">
            {cover && (
                <Go to={s.link} className="flex-shrink-0 w-16 md:w-20" label={title}>
                    <img src={cover} alt={s.alt || `${title} — cover`} className={`w-full ${c ? `h-auto object-contain ${c.book ? "shadow-[0_8px_14px_-8px_rgba(0,43,92,0.45)]" : "mix-blend-multiply"}` : "aspect-[3/4] object-cover"} max-h-[120px] transition-transform duration-300 hover:-translate-y-0.5`} loading="lazy" decoding="async" />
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
    // The linked books' covers. Boot state: the prerender waits for this and
    // records it, so the browser's first render matches (no #418).
    const ids = list.map(bookIdOf).filter(Boolean).join(",");
    const [books, setBooks] = useBootState(`hero:books:${ids}`, null);
    useEffect(() => {
        if (!ids) return;
        api.get("/wishlist/books", { params: { ids } })
            .then((r) => setBooks(Object.fromEntries((r.data || []).map((b) => [b.id, b]))))
            .catch(() => {});
    }, [ids, setBooks]);
    if (!list.length) return null;
    const [first, ...rest] = list;
    return (
        <div className="px-6 md:px-12 lg:px-16 2xl:px-24 3xl:px-40 pt-6 md:pt-8 pb-8 md:pb-12" data-testid="hero-bento">
            {/* Fits the first screen on load (laptops and up): the grid takes
                the window height minus the header and the free-delivery strip
                (~112px) and the top padding, within 520–780px so it never
                gets cramped on a short window or stretched on a tall one.
                Cards fill it; nothing inside can overflow (clamps above +
                overflow-hidden). Phones and tablets keep their natural height
                — a fixed height there would cut text. CSS only: no measuring
                script, so nothing jumps after load. */}
            <div className={`grid gap-4 md:gap-5 ${rest.length ? "lg:grid-cols-12" : ""} lg:h-[calc(100svh-144px)] lg:min-h-[520px] lg:max-h-[780px]`}>
                <div className={`${rest.length ? "lg:col-span-7" : ""} lg:h-full lg:min-h-0`}>
                    <Feature s={first} priority={priority} books={books} />
                </div>
                {rest.length > 0 && (
                    <div className={`lg:col-span-5 grid gap-4 md:gap-5 ${rest.length === 1 ? "" : rest.length === 2 ? "md:grid-cols-2 lg:grid-cols-1" : "md:grid-cols-3 lg:grid-cols-1"} lg:auto-rows-fr lg:h-full lg:min-h-0`}>
                        {rest.map((s, i) => <Small key={s.id || i} s={s} books={books} />)}
                    </div>
                )}
            </div>
        </div>
    );
}
