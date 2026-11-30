import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";

/* "Featured in: In-house counsel · Commercial contracts" on a book page —
   links into the reading lists (reading_lists.lists_for_book). Loaded after
   mount, so it is never part of the prerender (no hydration mismatch). */
export default function FeaturedIn({ bookId }) {
    const [lists, setLists] = useState([]);
    useEffect(() => {
        let live = true;
        api.get(`/books/${encodeURIComponent(bookId)}/reading-lists`).then((r) => live && setLists(r.data || [])).catch(() => {});
        return () => { live = false; };
    }, [bookId]);
    if (!lists.length) return null;
    return (
        <div className="mt-4 text-xs text-[#4B5563]" data-testid="pdp-featured-in">
            Featured in:{" "}
            {lists.map((l, i) => (
                <React.Fragment key={l.slug}>
                    {i > 0 && " · "}
                    <Link to={`/reading-lists/${l.slug}`} className="text-[#002B5C] border-b border-[#002B5C]/40 hover:border-[#002B5C]">{l.title}</Link>
                </React.Fragment>
            ))}
        </div>
    );
}
