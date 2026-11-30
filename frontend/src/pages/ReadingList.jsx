import React, { useEffect, useRef } from "react";
import { Link, useParams } from "react-router-dom";
import Seo from "../components/Seo";
import NoIndex from "../components/NoIndex";
import BookCard from "../components/BookCard";
import { api } from "../lib/api";
import { bootHas, useBootState } from "../lib/boot";
import { breadcrumbLd, itemListLd, metaDescription } from "../lib/schema";

/*
 * Reading lists (Dec 2026; backend/reading_lists.py): a page per subject or
 * audience — /reading-lists/in-house-counsel — that Google can rank and an ad
 * can land on. Prerendered; boot state so the first render is the loaded page
 * (no hydration mismatch). Books come in the admin's order, buyable first.
 */
export default function ReadingList() {
    const { slug } = useParams();
    const k = `rlist:${slug}`;
    const [list, setList] = useBootState(`${k}:list`, null);
    const [state, setState] = useBootState(`${k}:state`, "loading");
    const warm = useRef(bootHas(`${k}:list`));
    useEffect(() => {
        const quiet = warm.current;
        warm.current = false;
        if (!quiet) setState("loading");
        api.get(`/reading-lists/${encodeURIComponent(slug)}`)
            .then((r) => { setList(r.data); setState("ok"); })
            .catch((e) => { if (!quiet) setState(e?.response?.status === 404 ? "missing" : "error"); });
    }, [slug, setList, setState]);
    if (state === "missing") {
        return (
            <div className="px-6 md:px-12 lg:px-16 py-24 text-center">
                <NoIndex title="Reading list not found" />
                <h1 className="font-serif text-3xl text-[#002B5C]">Page not found</h1>
                <Link to="/reading-lists" className="inline-block mt-6 border-b border-[#002B5C]">All reading lists →</Link>
            </div>
        );
    }
    if (!list) return <div className="px-6 md:px-12 lg:px-16 py-24 text-sm text-[#4B5563]">Loading…</div>;
    const path = `/reading-lists/${list.slug}`;
    const books = list.books || [];
    return (
        <div className="px-6 md:px-12 lg:px-16 2xl:px-24 3xl:px-40 py-10 md:py-16" data-testid="reading-list-page">
            <Seo
                title={list.seo_title || `${list.heading} — Books`}
                description={metaDescription(list.seo_description || list.intro || list.heading)}
                path={path}
                jsonLd={[itemListLd(books, { name: list.heading, path }), breadcrumbLd([{ name: "Reading lists", path: "/reading-lists" }, { name: list.title }])]}
            />
            <nav className="text-xs text-[#6B7280]" aria-label="Breadcrumb">
                <Link to="/" className="hover:underline">Home</Link> / <Link to="/reading-lists" className="hover:underline">Reading lists</Link> / {list.title}
            </nav>
            <div className="overline mt-6">Reading list</div>
            <h1 className="font-serif text-3xl md:text-5xl text-[#002B5C] mt-2 max-w-4xl leading-tight">{list.heading}</h1>
            {list.intro && <p className="text-[#4B5563] mt-4 max-w-2xl leading-relaxed">{list.intro}</p>}
            <div className="font-mono text-xs text-[#6B7280] mt-3">{books.length} book{books.length === 1 ? "" : "s"} · in stock first · free delivery on every order</div>
            <div className="mt-10 grid grid-cols-2 md:grid-cols-3 xl:grid-cols-4 gap-4 md:gap-10">
                {books.map((b, i) => <BookCard key={b.id} book={b} index={i} />)}
            </div>
            <div className="mt-14 border-t border-[#E5E7EB] pt-6"><Link to="/reading-lists" className="text-sm border-b border-[#002B5C]">More reading lists →</Link></div>
        </div>
    );
}
