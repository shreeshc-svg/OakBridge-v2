import React, { useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, Star } from "lucide-react";
import { api } from "../lib/api";
import { isPrerender } from "../lib/runtime";

/*
 * Reader feedback on the book page (Dec 2026; backend/customer_feedback.py).
 *
 * Approved 4–5★ customer feedback, under "Why buy from OakBridge". The API
 * returns feedback from customers who BOUGHT this book when there is any
 * ("From readers of this book"), else the store-wide feedback ("What our
 * readers say"), so every book page carries some reassurance.
 *
 * One card. From 3 it becomes a carousel: one card at a time, moving every
 * 6 s, paused while a finger or the mouse is on it, with arrows and dots.
 *
 * Loaded after mount and never during the prerender: book pages are
 * prerendered, and a card baked into the HTML that the first client render
 * doesn't have would be a hydration mismatch (React #418).
 */
const CAROUSEL_FROM = 3;
const fmtMonth = (ym) => {
    const [y, m] = String(ym || "").split("-").map(Number);
    return y && m ? new Date(Date.UTC(y, m - 1, 1)).toLocaleDateString("en-IN", { month: "short", year: "numeric", timeZone: "UTC" }) : "";
};

export default function BookReaderFeedback({ bookId }) {
    const [d, setD] = useState(null);
    const [i, setI] = useState(0);
    const paused = useRef(false);
    useEffect(() => {
        if (!bookId || isPrerender()) return undefined;
        let live = true;
        setI(0);
        api.get("/reader-feedback", { params: { book: bookId } })
            .then((r) => { if (live) setD(r.data); })
            .catch(() => {});
        return () => { live = false; };
    }, [bookId]);
    const items = (d?.items || []).filter((t) => t && t.quote && t.rating >= 4);
    const moving = items.length >= CAROUSEL_FROM;
    useEffect(() => {
        if (!moving) return undefined;
        const iv = setInterval(() => { if (!paused.current) setI((n) => (n + 1) % items.length); }, 6000);
        return () => clearInterval(iv);
    }, [moving, items.length]);
    if (!items.length) return null;
    const t = items[Math.min(i, items.length - 1)];
    const go = (step) => setI((n) => (n + step + items.length) % items.length);
    return (
        <section className="mt-5 max-w-md border border-[#E5E7EB] bg-white px-4 py-3" data-testid="pdp-reader-feedback"
            onMouseEnter={() => { paused.current = true; }} onMouseLeave={() => { paused.current = false; }}
            onTouchStart={() => { paused.current = true; }} aria-roledescription={moving ? "carousel" : undefined}>
            <div className="flex items-center justify-between gap-2">
                <div className="text-sm font-medium text-[#002B5C]">
                    {d?.scope === "book" ? "From readers of this book" : "What our readers say"}
                </div>
                {moving && (
                    <div className="flex items-center gap-1">
                        <button type="button" onClick={() => go(-1)} aria-label="Previous feedback" className="p-1 border border-[#E5E7EB] hover:border-[#002B5C]">
                            <ChevronLeft size={14} strokeWidth={1.5} />
                        </button>
                        <button type="button" onClick={() => go(1)} aria-label="Next feedback" className="p-1 border border-[#E5E7EB] hover:border-[#002B5C]">
                            <ChevronRight size={14} strokeWidth={1.5} />
                        </button>
                    </div>
                )}
            </div>
            <figure className="mt-2" aria-live={moving ? "polite" : undefined}>
                <div className="flex gap-0.5" aria-label={`${t.rating} out of 5 stars`}>
                    {[1, 2, 3, 4, 5].map((n) => (
                        <Star key={n} size={14} strokeWidth={1.5} className={n <= t.rating ? "fill-[#F59E0B] text-[#F59E0B]" : "text-[#D1D5DB]"} aria-hidden="true" />
                    ))}
                </div>
                <blockquote className="mt-1.5 text-sm text-[#374151] leading-relaxed">“{t.quote}”</blockquote>
                {/* On another book's page (store-wide feedback), say which book it was about. */}
                {t.book?.id && t.book.id !== bookId && (
                    <a href={`/books/${t.book.id}`} className="mt-1 block text-xs text-[#4B5563] hover:underline">on <i>{t.book.title}</i></a>
                )}
                <figcaption className="mt-2 text-xs text-[#6B7280]">
                    <span className="text-[#002B5C] font-medium">{t.name}</span>
                    {/* Reviews the team added (Admin → Catalogue → Reviews → Added reviews):
                        "Verified purchase" only when the original was one; nothing otherwise.
                        Our own customers' feedback: "Bought this book" / "Oakbridge customer". */}
                    {t.added
                        ? (t.verified_purchase && <>{" · "}<span className="text-[#15803D]">Verified purchase</span></>)
                        : <>{" · "}<span className="text-[#15803D]">{t.bought_this ? "Bought this book" : "Oakbridge customer"}</span></>}
                    {t.month ? ` · ${fmtMonth(t.month)}` : ""}
                </figcaption>
            </figure>
            {moving && (
                <div className="mt-2 flex justify-center gap-1.5" aria-hidden="true">
                    {items.map((_, n) => (
                        <span key={n} className={`h-1.5 rounded-full transition-all ${n === i ? "w-4 bg-[#002B5C]" : "w-1.5 bg-[#D1D5DB]"}`} />
                    ))}
                </div>
            )}
        </section>
    );
}
