import React, { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import AcademyPage from "../components/academy/AcademyPage";
import Seo from "../components/Seo";
import { api } from "../lib/api";
import { useBootState } from "../lib/boot";
import { useAuth } from "../context/AuthContext";

/*
 * /academy — the Academy page (Admin → Academy workshops → Academy page;
 * backend/academy_page.py) is the one page for everything Academy (Dec 2026).
 *
 * The old single-workshop page and the old "coming soon" page are gone: they
 * were what flashed for a moment on refresh before this page loaded. Now the
 * page arrives with the prerendered markup (useBootState — the first client
 * render matches it, no React #418), is refreshed for live prices/seats, and
 * shows only a quiet placeholder while it loads — never a different page.
 *
 * ?preview=page (staff) — the draft, payment off; &ws=<id> previews it with that
 * workshop even while hidden (the workshop's own Preview button sends this).
 * Older ?preview=<workshop id> links are treated the same way.
 */
export default function Academy() {
    const [sp] = useSearchParams();
    const previewId = sp.get("preview") || "";
    const { isAdmin } = useAuth();
    const [academy, setAcademy] = useBootState("academyPage", null);   // { page, workshop } when published
    const [loaded, setLoaded] = useState(() => academy !== null);
    const [pagePreview, setPagePreview] = useState(null);

    useEffect(() => {
        api.get("/academy/page")
            .then((r) => setAcademy(r.data?.page ? r.data : null))
            .catch(() => {})
            .finally(() => setLoaded(true));
    }, [setAcademy]);
    useEffect(() => {
        if (!previewId || !isAdmin) return;
        const ws = sp.get("ws") || (previewId !== "page" ? previewId : "");
        api.get("/admin/academy-page/preview", { params: ws ? { ws } : {} }).then((r) => setPagePreview(r.data || null)).catch(() => {});
    }, [previewId, isAdmin, sp]);

    if (pagePreview?.page) return <AcademyPage page={pagePreview.page} ws={pagePreview.workshop} preview />;
    if (academy?.page) return <AcademyPage page={academy.page} ws={academy.workshop} />;
    if (!loaded) return <div className="min-h-[70vh]" style={{ background: "#FBF8F1" }} aria-busy="true" data-testid="academy-loading" />;
    // Only if a super admin has hidden the Academy page.
    return (
        <div className="px-6 py-28 text-center" style={{ background: "#FBF8F1" }} data-testid="academy-hidden">
            <Seo title="Oakbridge Academy" path="/academy" />
            <img src="/academy-logo.svg" alt="Oakbridge Academy" className="h-28 w-auto mx-auto mb-5" />
            <h1 className="font-serif text-3xl md:text-4xl text-[#2A2163] mb-3">Oakbridge Academy</h1>
            <p className="text-[#4B5563] mb-6">New programmes are on the way — please check back soon.</p>
            <Link to="/books" className="inline-block bg-[#2A2163] text-white px-5 py-3 font-semibold">Browse our books</Link>
        </div>
    );
}
