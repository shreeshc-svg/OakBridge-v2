import React, { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { GraduationCap, BookOpen, Award, MonitorPlay } from "lucide-react";
import ComingSoon from "./ComingSoon";
import WorkshopPage from "../components/academy/WorkshopPage";
import AcademyPage from "../components/academy/AcademyPage";
import { api, fetchSiteContent, fetchCollection, resolveCollection } from "../lib/api";
import { useBootState } from "../lib/boot";
import { useAuth } from "../context/AuthContext";

// Icons referenced by name so admin-editable features can pick one.
const ICONS = { MonitorPlay, GraduationCap, BookOpen, Award };

const DEFAULTS = {
    eyebrow: "Oakbridge · Academy",
    headline: "Practitioner training,\ntaught by the",
    accent: "authors you read.",
    body: "The Oakbridge Academy is a new home for self-paced e-learning, certification programmes and in-house workshops — drawing from the same practitioner-authors who write our reference titles. Cohorts open soon.",
    features_kicker: "What's coming",
    features_headline: "Three formats.\nOne goal — Learn.",
};

const DEFAULT_FEATURES = [
    { icon: "MonitorPlay", title: "Self-paced e-learning programmes", text: "Structured online modules you can work through on your own schedule — built from the same practitioner-authors who write our reference titles." },
    { icon: "GraduationCap", title: "Certification tracks", text: "Multi-week certification programmes in Tax, Corporate Law, GST and Governance — taught by leading practitioners and our authors." },
    { icon: "BookOpen", title: "In-house workshops", text: "Bespoke training delivered on-site for law firms, in-house legal teams and corporates — built around your priorities." },
];

const DEFAULT_STATS = [
    { value: "12+", label: "Tracks in development" },
    { value: "Online", label: "Self-paced & live" },
    { value: "Q4", label: "First cohort target" },
];

/*
 * /academy shows the published workshop (Admin → Academy workshops,
 * backend/workshops.py) and falls back to the "coming soon" page when none is
 * live. The workshop comes through useBootState so the prerendered markup and
 * the first client render agree (React #418 otherwise), then is re-fetched for
 * the live price and seats. ?preview=<id> lets an admin see a hidden workshop.
 */
export default function Academy() {
    const [sp] = useSearchParams();
    const previewId = sp.get("preview") || "";
    const { isAdmin } = useAuth();
    const [workshop, setWorkshop] = useBootState("academyWorkshop", null);
    // Academy page v2 (academy_page.py): { page, workshop } once a super admin publishes it.
    const [academy, setAcademy] = useBootState("academyPage", null);
    const [preview, setPreview] = useState(null);
    const [pagePreview, setPagePreview] = useState(null);

    useEffect(() => {
        api.get("/workshops/current").then((r) => setWorkshop(r.data?.workshop || null)).catch(() => {});
        api.get("/academy/page").then((r) => setAcademy(r.data?.page ? r.data : null)).catch(() => {});
    }, [setWorkshop, setAcademy]);
    useEffect(() => {
        if (!previewId || !isAdmin) return;
        if (previewId === "page") {
            // &ws=<id>: preview with the workshop being edited (its Preview button sends it).
            api.get("/admin/academy-page/preview", { params: sp.get("ws") ? { ws: sp.get("ws") } : {} }).then((r) => setPagePreview(r.data || null)).catch(() => {});
            return;
        }
        api.get(`/admin/workshops/${previewId}/preview`).then((r) => setPreview(r.data?.workshop || null)).catch(() => {});
    }, [previewId, isAdmin, sp]);

    // ?preview=page (staff): the Academy page draft, with the workshop even if it's hidden.
    if (pagePreview?.page) return <AcademyPage page={pagePreview.page} ws={pagePreview.workshop} preview />;
    if (preview) return <WorkshopPage ws={preview} preview />;
    // Published Academy page takes over /academy; until then, today's page stays.
    if (academy?.page) return <AcademyPage page={academy.page} ws={academy.workshop} />;
    if (workshop) return <WorkshopPage ws={workshop} />;
    return <AcademyComingSoon />;
}

function AcademyComingSoon() {
    const [site, setSite] = useState({});
    const [featData, setFeatData] = useState(null);
    const [statsData, setStatsData] = useState(null);

    useEffect(() => {
        fetchSiteContent().then(setSite).catch(() => {});
        fetchCollection("page_ac_features").then(setFeatData).catch(() => {});
        fetchCollection("page_ac_stats").then(setStatsData).catch(() => {});
    }, []);

    const resolvedFeatures = resolveCollection(featData, DEFAULT_FEATURES).map((f) => ({
        ...f,
        icon: ICONS[f.icon] || MonitorPlay,
    }));

    return (
        <ComingSoon
            pageTestId="coming-soon-page"
            seoTitle="Academy — Legal & Tax Training Programmes"
            seoDescription="Oakbridge Academy: self-paced e-learning, certification tracks in Tax, Corporate Law, GST and Governance, and in-house workshops for law firms and corporate legal teams. Join the waitlist."
            seoPath="/academy"
            eyebrow={site.ac_eyebrow || DEFAULTS.eyebrow}
            headline={site.ac_headline || DEFAULTS.headline}
            headlineAccent={site.ac_accent ?? DEFAULTS.accent}
            body={site.ac_body || DEFAULTS.body}
            waitlistSource="academy-waitlist"
            emailPlaceholder="you@firm.com"
            stats={resolveCollection(statsData, DEFAULT_STATS)}
            featuresKicker={site.ac_features_kicker || DEFAULTS.features_kicker}
            featuresHeadline={site.ac_features_headline || DEFAULTS.features_headline}
            features={resolvedFeatures}
        />
    );
}
