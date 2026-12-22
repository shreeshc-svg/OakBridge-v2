import { FestiveLogo, FooterSnow, FooterGreeting } from "./Festive";
import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { subscribeNewsletter, fetchSiteContent, fetchCollection } from "../lib/api";
import { toast } from "sonner";
import { useFormShield, HoneypotField } from "../lib/formShield";
import { socialIcon, socialLabel, visibleSocials } from "../lib/socials";
import { useBootState } from "../lib/boot";
import { isComingSoon } from "../lib/comingSoon";
import PaymentMethods from "./PaymentMethods";

const DEFAULT_COLUMNS = [
    {
        title: "Shop",
        links: [
            // Category ids must match the catalogue: law | tax | academic | bgr |
            // coffee-table | bespoke. "business" and "general-reference" were
            // invented and returned an empty shelf on every click.
            //
            // Law and Tax were sub-filters of `professional` until they became
            // categories of their own; these are the plain category links now,
            // and the old ?category=professional&subject=Law form still resolves
            // for anything published before the change.
            { to: "/books?category=law", label: "Law" },
            { to: "/books?category=tax", label: "Taxation" },
            { to: "/books?category=academic", label: "Academic" },
            { to: "/books?category=bgr", label: "Business & General" },
            { to: "/books", label: "All Titles" },
            { to: "/catalogues", label: "Catalogues (PDF)" },
        ],
    },
    {
        title: "Verticals",
        links: [
            { to: "/what-we-do", label: "Publishing" },
            { to: "/what-we-do#events", label: "Events" },
            { to: "/digital-solutions", label: "Digital Solutions" },
            { to: "/academy", label: "Training & Certification" },
            { to: "/submissions", label: "Author Submissions" },
        ],
    },
    {
        title: "Solutions",
        links: [
            { to: "/solutions/higher-ed", label: "For Colleges" },
            { to: "/solutions/educators", label: "For Educators" },
            { to: "/submissions", label: "Author Submissions" },
            { to: "/contact", label: "Contact Sales" },
        ],
    },
    {
        title: "Company",
        links: [
            { to: "/about", label: "Our Story" },
            { to: "/authors", label: "Authors" },
            { to: "/contact", label: "Contact" },
            { to: "/careers", label: "Careers" },
            { to: "/about#press", label: "Press" },
        ],
    },
];

const DEFAULT_LEGAL = [
    { to: "/privacy", label: "Privacy" },
    { to: "/terms", label: "Terms" },
    { to: "/shipping-policy", label: "Shipping" },
    { to: "/cookie-policy", label: "Cookies" },
    { to: "/contact", label: "Contact" },
];

const DEFAULTS = {
    est: "Est. 2017 · New Delhi",
    tagline: "Books that teach.\nIdeas that travel.",
    blurb: "Oakbridge Publishing crafts scholarly and educational titles for classrooms, libraries and curious readers across India and beyond.",
    news_placeholder: "your@email.com",
    news_button: "Subscribe",
    news_success: "Welcome to the Oakbridge reading list.",
    copyright: "Oakbridge Publishing Pvt. Ltd. — ISBN Registrar 978-81-XXXX.",
};

// Pages that aren't live yet: one shared list (lib/comingSoon.js) so the
// footer's "Coming soon" tag and the pages' noindex can't disagree. Matched on
// destination rather than a flag in the link data, because the footer columns
// are admin-overridable (site_footer_columns).
export default function Footer() {
    const { website, setWebsite, shield } = useFormShield();
    const [email, setEmail] = useState("");
    const [loading, setLoading] = useState(false);
    // Boot state: the footer is on every prerendered page, so starting these
    // from their defaults broke hydration site-wide. See lib/boot.js.
    const [site, setSite] = useBootState("footer:site", {});
    const [columns, setColumns] = useBootState("footer:columns", DEFAULT_COLUMNS);
    const [legal, setLegal] = useBootState("footer:legal", DEFAULT_LEGAL);
    // Starts empty rather than with defaults: the defaults carry no URLs, so
    // seeding them here would render nothing anyway, and an empty array keeps
    // the "have we loaded yet" question out of the markup below.
    const [socials, setSocials] = useBootState("footer:socials", []);

    useEffect(() => {
        fetchSiteContent().then(setSite).catch(() => {});
        fetchCollection("site_footer_columns")
            .then((d) => {
                const items = (d?.items || []).filter((c) => c && c.title);
                if (items.length) setColumns(items);
            })
            .catch(() => {});
        fetchCollection("site_footer_legal")
            .then((d) => {
                const items = (d?.items || []).filter((l) => l && l.label && l.to);
                if (items.length) setLegal(items);
            })
            .catch(() => {});
        fetchCollection("site_footer_socials")
            .then((d) => setSocials(visibleSocials(d?.items)))
            .catch(() => {});
    }, [setSite, setColumns, setLegal, setSocials]);

    const c = {
        est: site.footer_est || DEFAULTS.est,
        tagline: site.footer_tagline || DEFAULTS.tagline,
        blurb: site.footer_blurb || DEFAULTS.blurb,
        news_placeholder: site.footer_news_placeholder || DEFAULTS.news_placeholder,
        news_button: site.footer_news_button || DEFAULTS.news_button,
        news_success: site.footer_news_success || DEFAULTS.news_success,
        copyright: site.footer_copyright || DEFAULTS.copyright,
    };

    const handleSubscribe = async (e) => {
        e.preventDefault();
        if (!email) return;
        setLoading(true);
        try {
            await subscribeNewsletter(email, undefined, shield());
            toast.success(c.news_success);
            setEmail("");
        } catch (err) {
            toast.error("Could not subscribe. Try again in a moment.");
        } finally {
            setLoading(false);
        }
    };

    return (
        <footer
            data-testid="site-footer"
            className="relative bg-[#002B5C] text-[#FFFFFF]"
        >
            <FooterSnow />
            {/* pt-14, down from pt-20.
             *
             * 80px of top padding made sense when every page above ended in
             * white — the gap did the separating. But the homepage ends on a
             * navy manifesto, so that padding merged with the section's own and
             * produced one continuous void. The colour change already separates
             * the footer everywhere else, so it does not need 80px to announce
             * itself; 56px still breathes above the logo. */}
            <div className="px-6 md:px-12 lg:px-16 2xl:px-24 3xl:px-40 pt-14 pb-10">
                {/* Top grid */}
                <div className="grid grid-cols-1 md:grid-cols-12 gap-10 border-b border-white/10 pb-16">
                    <div className="md:col-span-4">
                        <div className="mb-6">
                            <FestiveLogo hat="w-14 -top-5 -right-6">
                                <img
                                    src="/logo.jpg"
                                    alt="Oakbridge Publishing"
                                    className="h-28 w-auto"
                                />
                            </FestiveLogo>
                        </div>
                        <FooterGreeting />
                        <div className="overline !text-white/50">{c.est}</div>
                        <h3 className="font-serif text-4xl md:text-5xl mt-4 leading-none whitespace-pre-line">
                            {c.tagline}
                        </h3>
                        <p className="mt-6 text-white/70 text-sm max-w-md leading-relaxed whitespace-pre-line">
                            {c.blurb}
                        </p>

                        {/*
                         * ABOVE THE NEWSLETTER, NOT BELOW IT.
                         *
                         * These sat under the sign-up form, which put them last
                         * in the tallest column — and on a phone, where this
                         * column stacks first, that is a long scroll past a
                         * form before you reach them. Following on LinkedIn is
                         * a lower-commitment act than handing over an email
                         * address, so it belongs in front of it.
                         *
                         * They also belong with the identity block rather than
                         * the sign-up: logo, tagline, what we publish, where to
                         * find us. That reads as one thought; the newsletter is
                         * the ask that follows it.
                         *
                         * Managed in Admin → Navigation → Footer social links.
                         * Renders nothing at all until a real address is saved,
                         * so the block never appears as a row of dead icons.
                         */}
                        {socials.length > 0 && (
                            <div className="mt-8" data-testid="footer-socials">
                                <div className="overline !text-white/50">Follow us</div>
                                <div className="mt-4 flex items-center gap-3">
                                    {socials.map((s) => {
                                        const Icon = socialIcon(s.platform);
                                        const label = socialLabel(s.platform);
                                        return (
                                            <a
                                                key={s.platform + s.url}
                                                href={s.url}
                                                target="_blank"
                                                /* noopener is the security half: without
                                                   it the opened page can reach back
                                                   through window.opener. noreferrer also
                                                   covers older browsers that ignore it. */
                                                rel="noopener noreferrer"
                                                data-testid={`footer-social-${s.platform}`}
                                                aria-label={`Oakbridge Publishing on ${label}`}
                                                title={label}
                                                /* 40px box: comfortably past the 24px WCAG
                                                   2.2 minimum for a tap target, which a
                                                   bare 16px icon would fail. */
                                                className="flex h-10 w-10 items-center justify-center border border-white/20 text-white/80 hover:text-[#002B5C] hover:bg-[#F59E0B] hover:border-[#F59E0B] transition-colors"
                                            >
                                                <Icon size={17} strokeWidth={1.5} aria-hidden="true" />
                                            </a>
                                        );
                                    })}
                                </div>
                            </div>
                        )}

                        <form
                            onSubmit={handleSubscribe}
                            data-testid="newsletter-form"
                            className="mt-8 flex border border-white/20"
                        >
                            <HoneypotField value={website} onChange={setWebsite} />
                            <input
                                data-testid="newsletter-email-input"
                                type="email"
                                required
                                value={email}
                                onChange={(e) => setEmail(e.target.value)}
                                placeholder={c.news_placeholder}
                                className="bg-transparent text-sm px-4 py-3 w-full outline-none placeholder:text-white/40"
                            />
                            <button
                                type="submit"
                                disabled={loading}
                                data-testid="newsletter-submit-button"
                                className="px-5 text-sm font-medium bg-[#F59E0B] text-[#002B5C] hover:bg-[#F59E0B] transition-colors disabled:opacity-50"
                            >
                                {loading ? "…" : c.news_button}
                            </button>
                        </form>
                        {/* DPDP notice at the point of consent: what this is for, how
                            to withdraw, where the full notice is. Static text, so the
                            prerendered footer and the hydrated one match. */}
                        <p className="mt-2 text-[11px] leading-snug text-white/50" data-testid="newsletter-notice">
                            Our newsletter: new books, events and offers by email. We&apos;ll ask you to confirm by email;
                            unsubscribe anytime. See our <Link to="/privacy" className="underline hover:text-white">Privacy Policy</Link>.
                        </p>
                    </div>

                    <div className="md:col-span-8 grid grid-cols-2 lg:grid-cols-4 gap-x-8 gap-y-10">
                        {columns.map((col) => (
                            <div key={col.title}>
                                <div className="overline !text-white/50">
                                    {col.title}
                                </div>
                                <ul className="mt-5 space-y-3">
                                    {(col.links || []).map((l) => (
                                        <li key={l.label}>
                                            <Link
                                                to={l.to}
                                                data-testid={`footer-link-${l.label.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`}
                                                className="text-sm text-white/80 hover:text-[#F59E0B] transition-colors inline-flex items-center gap-2 flex-wrap"
                                            >
                                                {l.label}
                                                {(l.soon || isComingSoon(l.to)) && (
                                                    <span className="font-mono text-[9px] uppercase tracking-widest text-[#F59E0B] border border-[#F59E0B]/40 px-1.5 py-0.5 leading-none whitespace-nowrap">
                                                        Coming soon
                                                    </span>
                                                )}
                                            </Link>
                                        </li>
                                    ))}
                                </ul>
                            </div>
                        ))}
                    </div>
                </div>

                <PaymentMethods />

                {/* Bottom bar — extra right padding on desktop reserves the corner
                    where the floating chat + back-to-top widgets sit, so the legal
                    links (esp. "Contact") never render underneath them. */}
                <div className="pt-10 md:pr-20 2xl:pr-0 flex flex-col md:flex-row items-start md:items-center justify-between gap-4 text-xs text-white/50 font-mono">
                    <div>
                        © {new Date().getFullYear()} {c.copyright}
                    </div>
                    <div className="flex gap-6 flex-wrap">
                        {legal.map((l) => (
                            <Link key={l.to + l.label} to={l.to} className="hover:text-white">
                                {l.label}
                            </Link>
                        ))}
                        {/*
                          * Reopens the cookie banner. Withdrawing consent has to
                          * be as easy as giving it, and "clear your browser
                          * storage" is not that. Sits with the legal links
                          * rather than inside the policy page, because this is
                          * where people look for it and because a link that only
                          * exists on one page is a link nobody finds.
                          *
                          * A button, not a Link: it changes nothing about the
                          * page you are on, and announcing it as navigation
                          * would be a lie to a screen reader.
                          */}
                        <button
                            type="button"
                            onClick={() =>
                                window.dispatchEvent(new Event("oakbridge:cookie-preferences"))
                            }
                            data-testid="footer-cookie-preferences"
                            className="hover:text-white underline-offset-2 hover:underline"
                        >
                            Cookie preferences
                        </button>
                    </div>
                </div>
            </div>
        </footer>
    );
}
