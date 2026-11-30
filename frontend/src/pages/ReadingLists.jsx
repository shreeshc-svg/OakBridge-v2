import React, { useEffect } from "react";
import { Link } from "react-router-dom";
import Seo from "../components/Seo";
import { api } from "../lib/api";
import { useBootState } from "../lib/boot";

/* /reading-lists — the index of reading lists (backend/reading_lists.py). */
export default function ReadingLists() {
    const [lists, setLists] = useBootState("rlists:index", null);
    useEffect(() => { api.get("/reading-lists").then((r) => setLists(r.data || [])).catch(() => setLists((v) => v || [])); }, [setLists]);
    return (
        <div className="px-6 md:px-12 lg:px-16 2xl:px-24 3xl:px-40 py-10 md:py-16" data-testid="reading-lists-page">
            <Seo title="Reading lists — Books by subject and audience" description="Hand-picked Oakbridge books for in-house counsel, data protection, commercial contracts and exam preparation." path="/reading-lists" />
            <div className="overline">Reading lists</div>
            <h1 className="font-serif text-3xl md:text-5xl text-[#002B5C] mt-2">Books by subject and audience</h1>
            <p className="text-[#4B5563] mt-4 max-w-2xl">Hand-picked shelves for the work you do and the exams you&rsquo;re preparing for.</p>
            {!lists ? <p className="mt-10 text-sm text-[#4B5563]">Loading…</p> : (
                <div className="mt-10 grid sm:grid-cols-2 gap-4 max-w-4xl">
                    {lists.map((l) => (
                        <Link key={l.slug} to={`/reading-lists/${l.slug}`} className="border border-[#E5E7EB] p-6 hover:border-[#002B5C] transition-colors" data-testid={`rl-tile-${l.slug}`}>
                            <div className="font-serif text-2xl text-[#002B5C]">{l.title}</div>
                            <p className="text-sm text-[#4B5563] mt-2 leading-relaxed">{l.intro}</p>
                            <div className="font-mono text-xs text-[#6B7280] mt-3">{l.count} books →</div>
                        </Link>
                    ))}
                </div>
            )}
        </div>
    );
}
