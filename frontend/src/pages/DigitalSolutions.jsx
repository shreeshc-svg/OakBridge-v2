import React, { useEffect } from "react";
import { Sparkles, Database, Bot, Cpu } from "lucide-react";
import ComingSoon from "./ComingSoon";
import { fetchSiteContent, fetchCollection, resolveCollection } from "../lib/api";
import { useBootState } from "../lib/boot";

// Icons referenced by name so admin-editable features can pick one.
const ICONS = { Sparkles, Database, Bot, Cpu };

const DEFAULTS = {
    eyebrow: "Oakbridge · Digital Solutions",
    headline: "AI-powered research,\nbuilt on the",
    accent: "books you trust.",
    body: "We're building a new line of digital products on top of Oakbridge's scholarly catalogue — semantic search, research copilots and licensed APIs for law firms, universities and Corporate & Judiciary. Launching soon.",
    features_kicker: "What's coming",
    features_headline: "Three products.\nOne trusted source.",
};

// Offerings intentionally not listed yet — the page is a pure "coming soon" +
// waitlist. Add cards via Admin -> Pages -> Digital Solutions when ready.
const DEFAULT_FEATURES = [];

const DEFAULT_STATS = [
    { value: "200+", label: "Titles indexed" },
    { value: "Q3", label: "Beta launch target" },
    { value: "Q4", label: "General availability" },
];

export default function DigitalSolutions() {
    const [site, setSite] = useBootState("ds:site", {});
    const [featData, setFeatData] = useBootState("ds:features", null);
    const [statsData, setStatsData] = useBootState("ds:stats", null);

    useEffect(() => {
        fetchSiteContent().then(setSite).catch(() => {});
        fetchCollection("page_ds_features").then(setFeatData).catch(() => {});
        fetchCollection("page_ds_stats").then(setStatsData).catch(() => {});
    }, [setSite, setFeatData, setStatsData]);

    const resolvedFeatures = resolveCollection(featData, DEFAULT_FEATURES).map((f) => ({
        ...f,
        icon: ICONS[f.icon] || Sparkles,
    }));

    return (
        <ComingSoon
            pageTestId="coming-soon-page"
            seoTitle="Digital Solutions — AI Legal Research & Licensed APIs"
            seoDescription="AI-powered legal research built on Oakbridge's scholarly catalogue — semantic search, research copilots and licensed content APIs for law firms, universities, corporates and the judiciary. Join the waitlist."
            seoPath="/digital-solutions"
            eyebrow={site.ds_eyebrow || DEFAULTS.eyebrow}
            headline={site.ds_headline || DEFAULTS.headline}
            headlineAccent={site.ds_accent ?? DEFAULTS.accent}
            body={site.ds_body || DEFAULTS.body}
            waitlistSource="digital-solutions-waitlist"
            emailPlaceholder="you@firm.com"
            stats={resolveCollection(statsData, DEFAULT_STATS)}
            featuresKicker={site.ds_features_kicker || DEFAULTS.features_kicker}
            featuresHeadline={site.ds_features_headline || DEFAULTS.features_headline}
            features={resolvedFeatures}
        />
    );
}
