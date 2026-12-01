import React, { useEffect } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, BookOpen } from "lucide-react";
import Seo from "../components/Seo";
import { api, formatINR, mediaUrl } from "../lib/api";
import { useBootState } from "../lib/boot";

/*
 * /reading-lists — the index of reading lists (backend/reading_lists.py).
 *
 * Dec 2026 redesign, PHONE FIRST (most visitors are on phones):
 *   - Each list is one big tap target (the whole card is the link), with a
 *     full-width "Explore" bar at the bottom on phones — 48px, thumb-sized.
 *   - The shelf sells itself: a fan of up to 4 real covers (books a reader can
 *     buy first) and "from ₹316", instead of a box of text.
 *   - One column on phones, two on tablets, four across a laptop — no empty
 *     half-screen.
 *   - Nothing can overlap or break: covers sit in their own fixed-height
 *     panel above the text; titles clamp to 2 lines and intros to 3.
 * Boot state, so the prerender and the first render match (no #418).
 */
const TINTS = ["bg-[#EEF2F8]", "bg-[#FBF3E4]", "bg-[#EEF6F1]", "bg-[#F8EEF0]"];

function Fan({ covers }) {
    const list = (covers || []).slice(0, 4);
    if (!list.length) return <BookOpen size={36} strokeWidth={1} className="text-[#9CA3AF]" aria-hidden="true" />;
    const n = list.length;
    return (
        <div className="relative h-full w-full" aria-hidden="true">
            {list.map((c, i) => {
                const off = (i - (n - 1) / 2);
                return (
                    <img
                        key={c.id}
                        src={mediaUrl(c.cover)}
                        alt=""
                        loading="lazy"
                        decoding="async"
                        className="absolute bottom-3 left-1/2 h-[78%] w-auto max-w-[42%] object-contain shadow-[0_10px_18px_-10px_rgba(0,43,92,0.55)] transition-transform duration-300 group-hover:-translate-y-1"
                        style={{ transform: `translateX(calc(-50% + ${off * 46}%)) rotate(${off * 5}deg)`, zIndex: n - Math.abs(Math.round(off)) }}
                    />
                );
            })}
        </div>
    );
}

export default function ReadingLists() {
    const [lists, setLists] = useBootState("rlists:index", null);
    useEffect(() => { api.get("/reading-lists").then((r) => setLists(r.data || [])).catch(() => setLists((v) => v || [])); }, [setLists]);
    return (
        <div className="px-5 sm:px-6 md:px-12 lg:px-16 2xl:px-24 3xl:px-40 py-8 md:py-14" data-testid="reading-lists-page">
            <Seo title="Reading lists — Books by subject and audience" description="Hand-picked Oakbridge books for in-house counsel, data protection, commercial contracts and exam preparation." path="/reading-lists" />
            <div className="overline">Reading lists</div>
            <h1 className="font-serif text-[30px] leading-[1.1] sm:text-4xl md:text-5xl text-[#002B5C] mt-2 max-w-3xl">Books by subject and audience</h1>
            <p className="text-[15px] md:text-base text-[#4B5563] mt-3 max-w-2xl">Hand-picked shelves for the work you do and the exams you&rsquo;re preparing for. Free delivery on every order.</p>
            {!lists ? <p className="mt-10 text-sm text-[#4B5563]">Loading…</p> : (
                <div className="mt-8 md:mt-12 grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4 md:gap-6">
                    {lists.map((l, i) => (
                        <Link
                            key={l.slug}
                            to={`/reading-lists/${l.slug}`}
                            className="group flex flex-col border border-[#E5E7EB] bg-white hover:border-[#002B5C] hover:shadow-[0_18px_40px_-24px_rgba(0,43,92,0.45)] transition-all"
                            data-testid={`rl-tile-${l.slug}`}
                        >
                            <div className={`${TINTS[i % TINTS.length]} h-44 sm:h-48 flex items-center justify-center overflow-hidden`}>
                                <Fan covers={l.covers} />
                            </div>
                            <div className="flex-1 flex flex-col p-5">
                                <h2 className="font-serif text-xl md:text-2xl text-[#002B5C] leading-snug line-clamp-2 break-words">{l.title}</h2>
                                <p className="text-sm text-[#4B5563] mt-2 leading-relaxed line-clamp-3 break-words">{l.intro}</p>
                                <div className="mt-auto pt-4 flex items-center justify-between gap-3 text-xs font-mono text-[#6B7280]">
                                    <span>{l.count} book{l.count === 1 ? "" : "s"}</span>
                                    {l.from_price ? <span className="text-[#002B5C]">from <b className="font-sans text-sm">{formatINR(l.from_price)}</b></span> : null}
                                </div>
                                <span className="mt-4 inline-flex items-center justify-center gap-2 min-h-[48px] bg-[#002B5C] text-white text-sm font-medium group-hover:bg-[#CC0033] transition-colors">
                                    Explore the list <ArrowRight size={16} strokeWidth={1.5} />
                                </span>
                            </div>
                        </Link>
                    ))}
                </div>
            )}
        </div>
    );
}
