import React, { useCallback, useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, Play, X } from "lucide-react";
import { api, mediaUrl } from "../lib/api";
import { useBootState } from "../lib/boot";

/*
 * Photos and YouTube videos from an event (Dec 2026; backend/event_highlights.py).
 *
 * Phones (most of our visitors): one swipeable row, a tile ~78% wide so the
 * next one peeks in and says "swipe". From md up: a grid.
 *
 * Fast taps matter here (Search Console INP, Dec 2026), so:
 *   - tiles are the 640 px thumbnails, lazy-loaded; full photos load only in
 *     the viewer, and only the one on screen;
 *   - a video is a still image until tapped — the YouTube player (≈1 MB of
 *     script) is created only inside the viewer, then removed on close;
 *   - youtube-nocookie.com: YouTube sets no cookies until the visitor presses
 *     play, so the page stays within our consent rules.
 *
 * Renders nothing until loaded and nothing when there are no highlights, so
 * the prerendered HTML and the first client render match (no React #418).
 */
const ytThumb = (id) => `https://i.ytimg.com/vi/${id}/hqdefault.jpg`;

function Viewer({ items, at, onClose, onMove }) {
    const it = items[at];
    const touch = useRef(null);
    const closeRef = useRef(null);
    useEffect(() => {
        const key = (e) => {
            if (e.key === "Escape") onClose();
            else if (e.key === "ArrowRight") onMove(1);
            else if (e.key === "ArrowLeft") onMove(-1);
        };
        window.addEventListener("keydown", key);
        const prev = document.body.style.overflow;
        document.body.style.overflow = "hidden";
        closeRef.current?.focus();
        return () => { window.removeEventListener("keydown", key); document.body.style.overflow = prev; };
    }, [onClose, onMove]);
    if (!it) return null;
    const many = items.length > 1;
    return (
        <div
            role="dialog"
            aria-modal="true"
            aria-label={it.caption || "Event highlight"}
            data-testid="highlight-viewer"
            className="fixed inset-0 z-[60] bg-black/95 flex flex-col"
            onTouchStart={(e) => { touch.current = e.touches[0].clientX; }}
            onTouchEnd={(e) => {
                if (touch.current == null) return;
                const dx = e.changedTouches[0].clientX - touch.current;
                touch.current = null;
                if (Math.abs(dx) > 50) onMove(dx < 0 ? 1 : -1);
            }}
        >
            <div className="flex items-center justify-between px-4 py-3 text-white/80 text-sm">
                <span className="font-mono">{at + 1} / {items.length}</span>
                <button ref={closeRef} type="button" onClick={onClose} aria-label="Close" className="p-2.5 -m-2.5 hover:text-white">
                    <X size={24} />
                </button>
            </div>
            <div className="relative flex-1 min-h-0 flex items-center justify-center px-2 md:px-16">
                {it.kind === "video" ? (
                    <div className="w-full max-w-5xl aspect-video">
                        <iframe
                            key={it.youtube_id}
                            className="w-full h-full"
                            src={`https://www.youtube-nocookie.com/embed/${encodeURIComponent(it.youtube_id)}?autoplay=1&rel=0&modestbranding=1&playsinline=1`}
                            title={it.caption || "Event video"}
                            allow="autoplay; encrypted-media; picture-in-picture; fullscreen"
                            allowFullScreen
                        />
                    </div>
                ) : (
                    <img key={it.id} src={mediaUrl(it.src)} alt={it.caption || "Event photo"} className="max-w-full max-h-full object-contain" decoding="async" />
                )}
                {many && (
                    <>
                        <button type="button" onClick={() => onMove(-1)} aria-label="Previous" className="hidden md:flex absolute left-3 top-1/2 -translate-y-1/2 w-11 h-11 items-center justify-center rounded-full bg-white/10 text-white hover:bg-white/20">
                            <ChevronLeft size={22} />
                        </button>
                        <button type="button" onClick={() => onMove(1)} aria-label="Next" className="hidden md:flex absolute right-3 top-1/2 -translate-y-1/2 w-11 h-11 items-center justify-center rounded-full bg-white/10 text-white hover:bg-white/20">
                            <ChevronRight size={22} />
                        </button>
                    </>
                )}
            </div>
            <div className="px-4 py-4 min-h-[56px] text-center text-white/90 text-sm">
                {it.caption}
                {many && <span className="md:hidden block mt-1 text-white/50 text-xs">Swipe for more</span>}
            </div>
        </div>
    );
}

export default function EventHighlights({ event = "law-ai-tech-summit", overline = "Highlights", title = "Moments from the summit." }) {
    const [items, setItems] = useBootState(`highlights:${event}`, null);   // prerendered on /events: the first render must have them
    const [open, setOpen] = useState(-1);
    useEffect(() => {
        let live = true;
        api.get(`/events/${event}/highlights`).then((r) => live && setItems(r.data.items || [])).catch(() => live && setItems((x) => x || []));   // a blip keeps what is on screen
        return () => { live = false; };
    }, [event, setItems]);
    const close = useCallback(() => setOpen(-1), []);
    const n = items?.length || 0;
    const move = useCallback((d) => setOpen((i) => (i < 0 || !n ? i : (i + d + n) % n)), [n]);
    if (!n) return null;
    return (
        <section data-testid="event-highlights" className="px-6 md:px-12 lg:px-16 2xl:px-24 3xl:px-40 py-16 md:py-24 border-b border-[#E5E7EB]">
            <div className="mb-8 md:mb-12">
                <div className="overline">{overline}</div>
                <h2 className="font-serif text-4xl md:text-5xl mt-4 text-[#002B5C] leading-[1.05]">{title}</h2>
            </div>
            <ul className="flex md:grid md:grid-cols-3 lg:grid-cols-4 gap-3 md:gap-4 overflow-x-auto md:overflow-visible snap-x snap-mandatory -mx-6 px-6 md:mx-0 md:px-0 pb-2 [scrollbar-width:none]">
                {items.map((it, i) => (
                    <li key={it.id} className="snap-start shrink-0 w-[78%] sm:w-[45%] md:w-auto">
                        <button
                            type="button"
                            onClick={() => setOpen(i)}
                            data-testid={`highlight-${it.kind}`}
                            aria-label={`${it.kind === "video" ? "Play video" : "Open photo"}${it.caption ? `: ${it.caption}` : ""}`}
                            className="group relative block w-full aspect-[4/3] overflow-hidden bg-[#F5F7FA] border border-[#E5E7EB]"
                        >
                            <img
                                src={it.kind === "video" ? ytThumb(it.youtube_id) : mediaUrl(it.thumb)}
                                alt=""
                                loading="lazy"
                                decoding="async"
                                className="absolute inset-0 w-full h-full object-cover transition-transform duration-500 group-hover:scale-[1.03]"
                            />
                            {it.kind === "video" && (
                                <span className="absolute inset-0 flex items-center justify-center">
                                    <span className="w-14 h-14 rounded-full bg-[#CC0033] text-white flex items-center justify-center shadow-lg">
                                        <Play size={24} fill="currentColor" className="ml-0.5" />
                                    </span>
                                </span>
                            )}
                            {it.caption && (
                                <span className="absolute inset-x-0 bottom-0 p-3 pt-8 text-left text-white text-sm leading-snug bg-gradient-to-t from-black/70 to-transparent line-clamp-2">
                                    {it.caption}
                                </span>
                            )}
                        </button>
                    </li>
                ))}
            </ul>
            {open >= 0 && <Viewer items={items} at={open} onClose={close} onMove={move} />}
        </section>
    );
}
