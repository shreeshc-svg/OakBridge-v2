import React, { useEffect } from "react";
import Seo from "../components/Seo";
import { api } from "../lib/api";
import ReadingListCard from "../components/ReadingListCard";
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
                        <ReadingListCard key={l.slug} l={l} i={i} />
                    ))}
                </div>
            )}
        </div>
    );
}
