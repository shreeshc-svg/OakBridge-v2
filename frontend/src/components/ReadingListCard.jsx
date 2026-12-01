import React from "react";
import { Link } from "react-router-dom";
import { ArrowRight, BookOpen } from "lucide-react";
import { formatINR, mediaUrl } from "../lib/api";

/*
 * One reading-list card (Dec 2026): a fan of real covers, title, intro,
 * "N books · from ₹X" and a 48px "Explore the list" bar. Used by
 * /reading-lists and the homepage "Browse by need" row, so both look the
 * same. Covers sit in their own fixed-height panel; text clamps — nothing
 * can overlap.
 */
export const TINTS = ["bg-[#EEF2F8]", "bg-[#FBF3E4]", "bg-[#EEF6F1]", "bg-[#F8EEF0]"];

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


export default function ReadingListCard({ l, i = 0, className = "", headingLevel = 2 }) {
    const H = headingLevel === 3 ? "h3" : "h2";
    return (
        <Link
            to={`/reading-lists/${l.slug}`}
            className={`group flex flex-col border border-[#E5E7EB] bg-white hover:border-[#002B5C] hover:shadow-[0_18px_40px_-24px_rgba(0,43,92,0.45)] transition-all ${className}`}
            data-testid={`rl-tile-${l.slug}`}
        >
            <div className={`${TINTS[i % TINTS.length]} h-44 sm:h-48 flex items-center justify-center overflow-hidden`}>
                <Fan covers={l.covers} />
            </div>
            <div className="flex-1 flex flex-col p-5">
                <H className="font-serif text-xl md:text-2xl text-[#002B5C] leading-snug line-clamp-2 break-words">{l.title}</H>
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
    );
}
