import React, { useEffect, useState, useRef } from "react";
import { Link } from "react-router-dom";
import { UploadCloud, ArrowUp, ArrowDown, X, Plus, Eye, EyeOff, GripVertical } from "lucide-react";
import { toast } from "sonner";
import { SECTION_REGISTRY, resolveSectionOrder, HOME_ANCHORS, EVENTS_ANCHORS } from "../../lib/sections";
import {
    fetchSiteContent,
    adminSetSiteContent,
    fetchCategories,
    adminUpdateCategoryImage,
    fetchCollection,
    adminSaveCollection,
    adminUploadMedia,
    fetchSettings,
    adminSetSetting,
    mediaUrl,
} from "../../lib/api";

import CONTENT_DEFAULTS from "../../lib/contentDefaults";
import {
    PageGroup,
    pageGroupId,
    SlotRow,
    TextSlotRow,
    PageCardsEditor,
    ListEditor,
    CollectionEditor,
} from "../../components/admin/ContentEditors";
import MediaListEditor from "../../components/admin/MediaListEditor";
import StoresEditor from "../../components/admin/StoresEditor";
import HeroStyleEditor from "../../components/admin/HeroStyleEditor";

// Tab bar targets — label shown, title must match the PageGroup title exactly.
const PAGE_TABS = [
    { label: "Homepage", title: "Homepage" },
    { label: "Bookstore", title: "Bookstore — Product Listing (PLP)" },
    { label: "Book page", title: "Book pages — Product Detail (PDP)" },
    { label: "What We Do", title: "What We Do" },
    { label: "Digital Solutions", title: "Digital Solutions" },
    { label: "Academy", title: "Academy" },
    { label: "Solutions", title: "Solutions" },
    { label: "About", title: "About" },
    { label: "Authors", title: "Authors" },
    { label: "Events", title: "Events" },
    { label: "Contact", title: "Contact" },
    { label: "Submissions", title: "Author Submissions" },
    { label: "Careers", title: "Careers" },
    { label: "Media", title: "Media & Gallery" },
];

function scrollToGroup(title) {
    const el = document.getElementById(pageGroupId(title));
    if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
}

export default function AdminPages() {
    const [cats, setCats] = useState([]);
    const [site, setSite] = useState({});

    useEffect(() => {
        fetchCategories().then(setCats).catch(() => {});
        fetchSiteContent().then(setSite).catch(() => {});
    }, []);

    const saveSite = async (key, value) => {
        await adminSetSiteContent(key, value);
        setSite((s) => ({ ...s, [key]: value }));
        toast.success("Saved — live on the site.");
    };
    const saveCat = async (id, image) => {
        await adminUpdateCategoryImage(id, image);
        setCats((cs) => cs.map((c) => (c.id === id ? { ...c, image } : c)));
        toast.success("Category image saved.");
    };

    return (
        <div data-testid="admin-pages">
            <div className="overline">Content</div>
            <h1 className="font-serif text-4xl md:text-5xl mt-2 text-[#002B5C]">Pages</h1>
            <p className="text-sm text-[#4B5563] mt-3 max-w-2xl">
                Everything that appears on your storefront pages — headlines, body copy, cards and
                images. Header and footer links live under Navigation.
            </p>

            {/* Jump-to tabs — click a page to scroll straight to its editor. */}
            <div className="mt-6 sticky top-0 z-20 -mx-2 px-2 py-3 bg-[#F5F7FA]/95 backdrop-blur border-b border-[#E5E7EB]">
                <div className="flex gap-2 overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
                    {PAGE_TABS.map((t) => (
                        <button
                            key={t.title}
                            onClick={() => scrollToGroup(t.title)}
                            data-testid={`page-tab-${t.label.toLowerCase().replace(/\s+/g, "-")}`}
                            className="flex-shrink-0 border border-[#E5E7EB] bg-white px-3 py-1.5 text-xs font-medium text-[#002B5C] hover:border-[#002B5C] hover:bg-[#002B5C] hover:text-white transition-colors"
                        >
                            {t.label}
                        </button>
                    ))}
                </div>
            </div>

            <section className="mt-8">
                <SectionVisibility />
            </section>

            <section className="mt-10">
                <h2 className="font-serif text-2xl text-[#002B5C]">Storefront pages</h2>
                <p className="text-sm text-[#4B5563] mt-1 max-w-2xl">
                    Edit the copy, cards and images on each storefront page. Images can be dragged straight onto a slot, or pasted as a URL from the Media Library. Saves apply instantly.
                </p>

                <PageGroup title="Homepage" path="/">
                    {/* Promotional overlay — first, because it is the first
                        thing a visitor sees when it is switched on. */}
                    <div className="border border-[#E5E7EB] bg-[#F5F7FA] p-4 mb-6">
                        <div className="flex flex-wrap items-center justify-between gap-3">
                            <div>
                                <div className="font-serif text-lg text-[#002B5C]">
                                    Promotional pop-up
                                </div>
                                <p className="text-[11px] text-[#4B5563] mt-0.5 max-w-xl">
                                    Shown over the homepage a moment after it loads, with a close
                                    button. Nothing appears until you switch it on and add a
                                    creative — the image is never cropped, the box fits whatever
                                    you upload.
                                </p>
                            </div>
                            <div className="flex gap-4">
                                {[
                                    { on: "on", label: "On" },
                                    { on: "off", label: "Off" },
                                ].map((opt) => (
                                    <label
                                        key={opt.on}
                                        className="flex items-center gap-2 text-sm cursor-pointer"
                                    >
                                        <input
                                            type="radio"
                                            name="home-popup-enabled"
                                            checked={
                                                String(site.home_popup_enabled || "off").toLowerCase() ===
                                                opt.on
                                            }
                                            onChange={() => saveSite("home_popup_enabled", opt.on)}
                                            data-testid={`home-popup-enabled-${opt.on}`}
                                        />
                                        {opt.label}
                                    </label>
                                ))}
                            </div>
                        </div>
                        <div className="mt-4">
                            <SlotRow
                                label="Creative / banner image"
                                value={site.home_popup_image}
                                onSave={(v) => saveSite("home_popup_image", v)}
                            />
                        </div>
                        <div className="mt-3 space-y-3">
                            <TextSlotRow
                                label="Link when clicked (optional) — e.g. /books?new_release=true"
                                value={site.home_popup_link}
                                defaultValue=""
                                onSave={(v) => saveSite("home_popup_link", v)}
                            />
                            <TextSlotRow
                                label="Describe the image for screen readers (optional)"
                                value={site.home_popup_alt}
                                defaultValue=""
                                onSave={(v) => saveSite("home_popup_alt", v)}
                            />
                            <TextSlotRow
                                label="How often — session (once per visit), day, or always"
                                value={site.home_popup_frequency}
                                defaultValue="session"
                                onSave={(v) => saveSite("home_popup_frequency", v)}
                            />
                        </div>
                        <p className="text-[11px] text-[#4B5563] mt-3">
                            Changing the image shows it again to everyone, including people who
                            already dismissed the previous one — so a new campaign is never
                            silenced by the last.
                        </p>
                    </div>

                    <div className="overline !text-[10px] mt-6 mb-2">Hero banners</div>
                    {/* Layout (Dec 2026): bento grid (all books at once) or the
                        full-screen slider. Same highlights either way. */}
                    <label className="flex flex-wrap items-center gap-3 text-sm mb-3" data-testid="hero-layout">
                        <span className="text-[#4B5563]">Hero layout</span>
                        <select value={site.hero_layout === "fullscreen" ? "fullscreen" : "bento"} onChange={(e) => saveSite("hero_layout", e.target.value)}
                            className="border border-[#E5E7EB] px-2 py-1.5 bg-white">
                            <option value="bento">Bento grid — up to 4 highlights at once (recommended)</option>
                            <option value="fullscreen">Full-screen slider — one highlight at a time</option>
                        </select>
                        <span className="text-[11px] text-[#6B7280]">The first highlight is the big card. The style settings below apply to the full-screen slider.</span>
                    </label>
                    <HeroStyleEditor value={site.hero_style} />
                    <MediaListEditor
                        collectionKey="home_hero_slides"
                        addLabel="Add highlight"
                        max={6}
                        help={
                            "The full-screen highlights at the top of the homepage — they fill the first screen on every " +
                            "phone, tablet and monitor. Type a HEADLINE and the words are shown as real text over your " +
                            "background, so nothing is ever cut off (put *stars* around the word to light up). With no " +
                            "headline, the image is treated as a finished banner and shown whole. Background: a wide photo, " +
                            "at least 2400px across; pick the part that must always stay visible under “Keep in view”. " +
                            "Rotates every 7 seconds; hidden or moved in “Section order & visibility”."
                        }
                        fields={[
                            {
                                key: "bg",
                                label: "Background",
                                type: "select",
                                options: [
                                    { value: "photo", label: "My background image (below)" },
                                    { value: "cover", label: "Glow from the book cover (no photo needed)" },
                                ],
                            },
                            { key: "image", label: "Background image (wide photo, 2400px+; or a finished banner if no headline)", type: "image" },
                            { key: "image_mobile", label: "Phone background (optional — a tall photo for phones)", type: "image" },
                            {
                                key: "focus",
                                label: "Keep in view when cropped",
                                type: "select",
                                options: [
                                    { value: "50% 50%", label: "Centre" },
                                    { value: "50% 20%", label: "Top" },
                                    { value: "50% 80%", label: "Bottom" },
                                    { value: "25% 50%", label: "Left" },
                                    { value: "75% 50%", label: "Right" },
                                    { value: "25% 25%", label: "Top left" },
                                    { value: "75% 25%", label: "Top right" },
                                    { value: "25% 75%", label: "Bottom left" },
                                    { value: "75% 75%", label: "Bottom right" },
                                ],
                            },
                            { key: "eyebrow", label: "Label (e.g. New release, Event · 28 Nov 2026)" },
                            { key: "title", label: "Headline — *stars* light up a word (e.g. Gendering Climate *Futures*)" },
                            { key: "subtitle", label: "Subtitle (one or two sentences)", type: "textarea" },
                            { key: "chips", label: "Info chips, separated by | (e.g. Puneet Bhasin | 2nd edition)" },
                            { key: "cover3d", label: "3D book render (PNG — transparent or white background; white is removed automatically)", type: "image" },
                            { key: "cover", label: "Flat book cover (optional — used for the glow background, and shown in 3D if there is no render)", type: "image" },
                            { key: "cta_label", label: "Main button text (e.g. Order now)" },
                            { key: "link", label: "Main button opens (e.g. /books/…, or a full https:// address)" },
                            { key: "cta2_label", label: "Second button text (optional)" },
                            { key: "cta2_link", label: "Second button opens (optional)" },
                            {
                                key: "accent",
                                label: "Accent colour",
                                type: "select",
                                options: [
                                    { value: "#38bdf8", label: "Sky blue" },
                                    { value: "#F59E0B", label: "Amber" },
                                    { value: "#fb7185", label: "Rose" },
                                    { value: "#34d399", label: "Emerald" },
                                    { value: "#a78bfa", label: "Violet" },
                                    { value: "#22d3ee", label: "Cyan" },
                                ],
                            },
                            { key: "event_date", label: "Event date & time for a countdown (optional, e.g. 2026-11-28 09:30)" },
                            { key: "starts_at", label: "Show from (optional, YYYY-MM-DD)" },
                            { key: "ends_at", label: "Show until (optional, YYYY-MM-DD — hides itself after)" },
                            { key: "alt", label: "Alt text (finished banners only: what the banner says)" },
                        ]}
                    />

                    <div className="mt-6">
                        <StoresEditor />
                        <div className="mt-3 space-y-3">
                            <TextSlotRow
                                label="“Available on” strip heading"
                                value={site.home_stores_title}
                                defaultValue="Also available on"
                                onSave={(v) => saveSite("home_stores_title", v)}
                            />
                            <TextSlotRow
                                label="“Available on” line under the heading"
                                value={site.home_stores_subtitle}
                                defaultValue="Find Oakbridge titles on your favourite store"
                                onSave={(v) => saveSite("home_stores_subtitle", v)}
                            />
                            <TextSlotRow
                                label="Strip scroll speed — pixels per second (default 30; it only scrolls when the logos don't fit)"
                                value={site.home_stores_speed}
                                defaultValue="30"
                                onSave={(v) => saveSite("home_stores_speed", v)}
                            />
                        </div>
                    </div>

                    <div className="overline !text-[10px] mt-6 mb-2">Main hero</div>
                    <SlotRow label="Hero image" value={site.home_hero} onSave={(v) => saveSite("home_hero", v)} />
                    <div className="mt-3">
                        <div className="space-y-3">
                            <TextSlotRow label="Badge on the hero photo (top right) — type - to hide" value={site.home_hero_badge} defaultValue="Spring 2026 catalogue" onSave={(v) => saveSite("home_hero_badge", v)} />
                            <TextSlotRow label="Label above the quote — type - to hide" value={site.home_hero_quote_label} defaultValue="Featured Publication" onSave={(v) => saveSite("home_hero_quote_label", v)} />
                            <TextSlotRow label="Quote on the hero photo — type - to hide" value={site.home_hero_quote} defaultValue={'"A publisher\'s job is to ask the question the classroom has not yet thought of."'} onSave={(v) => saveSite("home_hero_quote", v)} multiline />
                            <TextSlotRow label="Torch button on the hero photo (links to the Bookstore)" value={site.home_hero_torch_cta} defaultValue="Find your next read" onSave={(v) => saveSite("home_hero_torch_cta", v)} />
                            <div className="overline !text-[10px] mt-4">Bottom of the hero photo (desktop) — type - to hide a line</div>
                            <TextSlotRow label="Bottom label" value={site.home_hero_bottom_label} defaultValue="New this season" onSave={(v) => saveSite("home_hero_bottom_label", v)} />
                            <TextSlotRow label="Bottom text" value={site.home_hero_bottom_text} defaultValue="Fresh titles in Law, Tax and English — straight from the press." onSave={(v) => saveSite("home_hero_bottom_text", v)} multiline />
                            <TextSlotRow label="Bottom button" value={site.home_hero_bottom_cta} defaultValue="See new releases" onSave={(v) => saveSite("home_hero_bottom_cta", v)} />
                            <TextSlotRow label="Bottom button link — a page on this site, e.g. /books?category=law" value={site.home_hero_bottom_link} defaultValue="/books?new_release=true" onSave={(v) => saveSite("home_hero_bottom_link", v)} />
                        </div>
                    </div>
                    <div className="overline !text-[10px] mt-6 mb-2">Hero text</div>
                    <div className="space-y-3">
                        <TextSlotRow label="Overline (Est. 2017 · …)" value={site.home_hero_overline} defaultValue={CONTENT_DEFAULTS.home_hero_overline} onSave={(v) => saveSite("home_hero_overline", v)} />
                        <TextSlotRow label="Headline (wrap a word in *stars* for red; use line breaks)" value={site.home_hero_title} defaultValue={CONTENT_DEFAULTS.home_hero_title} onSave={(v) => saveSite("home_hero_title", v)} multiline />
                        <TextSlotRow label="Intro paragraph" value={site.home_hero_body} defaultValue={CONTENT_DEFAULTS.home_hero_body} onSave={(v) => saveSite("home_hero_body", v)} multiline />
                    </div>
                    <div className="overline !text-[10px] mt-6 mb-2">Section headings (tip: *word* = red accent)</div>
                    <div className="space-y-3">
                        <TextSlotRow label="Our Businesses — overline" value={site.home_biz_overline} defaultValue={CONTENT_DEFAULTS.home_biz_overline} onSave={(v) => saveSite("home_biz_overline", v)} />
                        <TextSlotRow label="Our Businesses — heading" value={site.home_biz_title} defaultValue={CONTENT_DEFAULTS.home_biz_title} onSave={(v) => saveSite("home_biz_title", v)} multiline />
                        <TextSlotRow label="Imprints — overline" value={site.home_imprints_overline} defaultValue={CONTENT_DEFAULTS.home_imprints_overline} onSave={(v) => saveSite("home_imprints_overline", v)} />
                        <TextSlotRow label="Imprints — heading" value={site.home_imprints_title} defaultValue={CONTENT_DEFAULTS.home_imprints_title} onSave={(v) => saveSite("home_imprints_title", v)} multiline />
                        <TextSlotRow label="Hot Off the Press — overline" value={site.home_hot_overline} defaultValue={CONTENT_DEFAULTS.home_hot_overline} onSave={(v) => saveSite("home_hot_overline", v)} />
                        <TextSlotRow label="Hot Off the Press — heading" value={site.home_hot_title} defaultValue={CONTENT_DEFAULTS.home_hot_title} onSave={(v) => saveSite("home_hot_title", v)} multiline />
                        <TextSlotRow label="Solutions — overline" value={site.home_solutions_overline} defaultValue={CONTENT_DEFAULTS.home_solutions_overline} onSave={(v) => saveSite("home_solutions_overline", v)} />
                        <TextSlotRow label="Solutions — heading" value={site.home_solutions_title} defaultValue={CONTENT_DEFAULTS.home_solutions_title} onSave={(v) => saveSite("home_solutions_title", v)} multiline />
                        <TextSlotRow label="Solutions — intro paragraph" value={site.home_solutions_body} defaultValue={CONTENT_DEFAULTS.home_solutions_body} onSave={(v) => saveSite("home_solutions_body", v)} multiline />
                        <TextSlotRow label="Bestsellers — overline" value={site.home_bestsellers_overline} defaultValue={CONTENT_DEFAULTS.home_bestsellers_overline} onSave={(v) => saveSite("home_bestsellers_overline", v)} />
                        <TextSlotRow label="Bestsellers — heading" value={site.home_bestsellers_title} defaultValue={CONTENT_DEFAULTS.home_bestsellers_title} onSave={(v) => saveSite("home_bestsellers_title", v)} multiline />
                        <TextSlotRow label="Testimonials — overline" value={site.home_testimonials_overline} defaultValue={CONTENT_DEFAULTS.home_testimonials_overline} onSave={(v) => saveSite("home_testimonials_overline", v)} />
                        <TextSlotRow label="Testimonials — heading" value={site.home_testimonials_title} defaultValue={CONTENT_DEFAULTS.home_testimonials_title} onSave={(v) => saveSite("home_testimonials_title", v)} multiline />
                    </div>
                    <div className="overline !text-[10px] mt-6 mb-2">Hero stats (three)</div>
                    <div className="space-y-3">
                        <TextSlotRow label="Stat 1 — value (e.g. 230+)" value={site.home_stat1_value} defaultValue={CONTENT_DEFAULTS.home_stat1_value} onSave={(v) => saveSite("home_stat1_value", v)} />
                        <TextSlotRow label="Stat 1 — label" value={site.home_stat1_label} defaultValue={CONTENT_DEFAULTS.home_stat1_label} onSave={(v) => saveSite("home_stat1_label", v)} />
                        <TextSlotRow label="Stat 2 — value (e.g. 320K)" value={site.home_stat2_value} defaultValue={CONTENT_DEFAULTS.home_stat2_value} onSave={(v) => saveSite("home_stat2_value", v)} />
                        <TextSlotRow label="Stat 2 — label" value={site.home_stat2_label} defaultValue={CONTENT_DEFAULTS.home_stat2_label} onSave={(v) => saveSite("home_stat2_label", v)} />
                        <TextSlotRow label="Stat 3 — value (e.g. Global)" value={site.home_stat3_value} defaultValue={CONTENT_DEFAULTS.home_stat3_value} onSave={(v) => saveSite("home_stat3_value", v)} />
                        <TextSlotRow label="Stat 3 — label" value={site.home_stat3_label} defaultValue={CONTENT_DEFAULTS.home_stat3_label} onSave={(v) => saveSite("home_stat3_label", v)} />
                    </div>
                    <div className="overline !text-[10px] mt-6 mb-2">Our Businesses cards (Publishing / Events / Digital Solutions / Training)</div>
                    <div className="space-y-6">
                        {[
                            { n: 1, label: "Publishing" },
                            { n: 2, label: "Events" },
                            { n: 3, label: "Digital Solutions" },
                            { n: 4, label: "Training & Certification" },
                        ].map((c) => (
                            <div key={c.n} className="space-y-3 border-b border-[#E5E7EB] pb-5 last:border-0">
                                <div className="overline !text-[10px] !text-[#002B5C]">Card {c.n} — {c.label}</div>
                                <TextSlotRow label="Tagline (small red label)" value={site[`home_biz${c.n}_tagline`]} onSave={(v) => saveSite(`home_biz${c.n}_tagline`, v)} />
                                <TextSlotRow label="Title" value={site[`home_biz${c.n}_title`]} onSave={(v) => saveSite(`home_biz${c.n}_title`, v)} />
                                <TextSlotRow label="Description" value={site[`home_biz${c.n}_lede`]} onSave={(v) => saveSite(`home_biz${c.n}_lede`, v)} multiline />
                                <TextSlotRow label="Button label" value={site[`home_biz${c.n}_cta`]} onSave={(v) => saveSite(`home_biz${c.n}_cta`, v)} />
                            </div>
                        ))}
                    </div>
                    <div className="overline !text-[10px] mt-6 mb-2">Solutions cards (For Firms / Institutions / Professionals / Educators)</div>
                    <div className="space-y-6">
                        {[
                            { n: 1, label: "For Firms" },
                            { n: 2, label: "For Institutions" },
                            { n: 3, label: "For Professionals" },
                            { n: 4, label: "For Educators" },
                        ].map((c) => (
                            <div key={c.n} className="space-y-3 border-b border-[#E5E7EB] pb-5 last:border-0">
                                <div className="overline !text-[10px] !text-[#002B5C]">Card {c.n} — {c.label}</div>
                                <TextSlotRow label="Tagline (small red label)" value={site[`home_sol${c.n}_tagline`]} onSave={(v) => saveSite(`home_sol${c.n}_tagline`, v)} />
                                <TextSlotRow label="Title" value={site[`home_sol${c.n}_title`]} onSave={(v) => saveSite(`home_sol${c.n}_title`, v)} />
                                <TextSlotRow label="Description" value={site[`home_sol${c.n}_text`]} onSave={(v) => saveSite(`home_sol${c.n}_text`, v)} multiline />
                            </div>
                        ))}
                    </div>
                    <div className="overline !text-[10px] mt-6 mb-2">Five Imprint tiles — name, image &amp; link</div>
                    <div className="space-y-6">
                        {[
                            { key: "academic", label: "Academic", imgSlot: "home_imprint_academic_img" },
                            { key: "professional", label: "Professional", imgSlot: "home_imprint_professional_img" },
                            { key: "bgr", label: "Business & General", imgSlot: "home_imprint_bgr_img" },
                            { key: "coffee_table", label: "Coffee Table Books", imgSlot: "home_imprint_coffee_table" },
                            { key: "curated", label: "Bespoke and Curated Works", imgSlot: "home_imprint_curated" },
                        ].map((t, i) => (
                            <div key={t.key} className="space-y-3 border-b border-[#E5E7EB] pb-5 last:border-0">
                                <div className="overline !text-[10px] !text-[#002B5C]">Tile {i + 1} — {t.label}</div>
                                <TextSlotRow label="Name" value={site[`home_imprint_${t.key}_name`]} onSave={(v) => saveSite(`home_imprint_${t.key}_name`, v)} />
                                <TextSlotRow label="Link (e.g. /books?category=academic)" value={site[`home_imprint_${t.key}_link`]} onSave={(v) => saveSite(`home_imprint_${t.key}_link`, v)} />
                                <SlotRow label="Tile image" value={site[t.imgSlot]} onSave={(v) => saveSite(t.imgSlot, v)} />
                            </div>
                        ))}
                    </div>
                    <div className="overline !text-[10px] mb-2 mt-8 pt-8 border-t border-[#E5E7EB]">Testimonials (add / edit / reorder)</div>
                    <ListEditor
                        collectionKey="home_testimonials"
                        defaults={HOME_TESTIMONIALS_DEFAULT}
                        fields={[
                            { key: "quote", label: "Quote", type: "textarea" },
                            { key: "name", label: "Name" },
                            { key: "role", label: "Role / organisation" },
                        ]}
                        blank={{ quote: "", name: "", role: "" }}
                    />
                </PageGroup>

                <PageGroup title="Bookstore — Product Listing (PLP)" path="/books">
                    <p className="text-sm text-[#4B5563] mb-4">
                        Sort options, filters and the homepage carousel live in{" "}
                        <Link to="/admin/page-bookstore" className="text-[#002B5C] border-b border-[#002B5C] hover:text-[#CC0033]">Bookstore page settings</Link>.
                    </p>
                    <SlotRow label="Banner image" value={site.plp_banner} onSave={(v) => saveSite("plp_banner", v)} />
                    <div className="overline !text-[10px] mt-6 mb-2">Hero text (shown on the main bookstore landing)</div>
                    <div className="space-y-3">
                        <TextSlotRow label="Overline" value={site.plp_hero_overline} defaultValue={CONTENT_DEFAULTS.plp_hero_overline} onSave={(v) => saveSite("plp_hero_overline", v)} />
                        <TextSlotRow label="Headline (*word* = amber accent; line breaks allowed)" value={site.plp_hero_title} defaultValue={CONTENT_DEFAULTS.plp_hero_title} onSave={(v) => saveSite("plp_hero_title", v)} multiline />
                        <TextSlotRow label="Description" value={site.plp_hero_body} defaultValue={CONTENT_DEFAULTS.plp_hero_body} onSave={(v) => saveSite("plp_hero_body", v)} multiline />
                        {/* Hero stat strip — was hardcoded "230+ titles / 5 imprints". */}
                        <TextSlotRow label="Hero stat 1 — number (blank hides it)" value={site.plp_stat1_value} defaultValue={CONTENT_DEFAULTS.plp_stat1_value} onSave={(v) => saveSite("plp_stat1_value", v)} />
                        <TextSlotRow label="Hero stat 1 — label" value={site.plp_stat1_label} defaultValue={CONTENT_DEFAULTS.plp_stat1_label} onSave={(v) => saveSite("plp_stat1_label", v)} />
                        <TextSlotRow label="Hero stat 2 — number (blank hides it)" value={site.plp_stat2_value} defaultValue={CONTENT_DEFAULTS.plp_stat2_value} onSave={(v) => saveSite("plp_stat2_value", v)} />
                        <TextSlotRow label="Hero stat 2 — label" value={site.plp_stat2_label} defaultValue={CONTENT_DEFAULTS.plp_stat2_label} onSave={(v) => saveSite("plp_stat2_label", v)} />
                    </div>
                    <div className="overline !text-[10px] mt-6 mb-2">Category images</div>
                    <div className="space-y-3">
                        {cats.map((c) => (
                            <SlotRow key={c.id} label={c.name} value={c.image} onSave={(v) => saveCat(c.id, v)} />
                        ))}
                    </div>
                </PageGroup>

                <PageGroup title="Book pages — Product Detail (PDP)" path="/books/:id">
                    <p className="text-sm text-[#4B5563]">
                        Delivery copy, binding and size options live in{" "}
                        <Link to="/admin/page-book" className="text-[#002B5C] border-b border-[#002B5C] hover:text-[#CC0033]">Book page settings</Link>.
                        Each book's cover is set per title in{" "}
                        <Link to="/admin/books" className="text-[#002B5C] border-b border-[#002B5C] hover:text-[#CC0033]">Books</Link>{" "}
                        — upload it in the Media Library, copy the URL, and paste it into the book's cover field.
                    </p>
                </PageGroup>

                <PageGroup title="What We Do" path="/what-we-do">
                    <div className="overline !text-[10px] mb-2">Hero</div>
                    <div className="space-y-3">
                        <SlotRow label="Hero image (right-hand panel)" value={site.wwd_hero} onSave={(v) => saveSite("wwd_hero", v)} />
                        <TextSlotRow label="Overline" value={site.wwd_overline} defaultValue={CONTENT_DEFAULTS.wwd_overline} onSave={(v) => saveSite("wwd_overline", v)} />
                        <TextSlotRow label="Title (line breaks allowed)" value={site.wwd_title} defaultValue={CONTENT_DEFAULTS.wwd_title} onSave={(v) => saveSite("wwd_title", v)} multiline />
                        <TextSlotRow label="Title highlight (red)" value={site.wwd_highlight} defaultValue={CONTENT_DEFAULTS.wwd_highlight} onSave={(v) => saveSite("wwd_highlight", v)} />
                        <TextSlotRow label="Intro paragraph" value={site.wwd_body} defaultValue={CONTENT_DEFAULTS.wwd_body} onSave={(v) => saveSite("wwd_body", v)} multiline />
                    </div>
                    <div className="overline !text-[10px] mb-2 mt-8 pt-8 border-t border-[#E5E7EB]">Vertical cards (add / edit / reorder)</div>
                    <PageCardsEditor collectionKey="page_verticals" iconOptions={["BookOpen", "Calendar", "Cpu", "GraduationCap"]} defaults={WWD_CARDS_DEFAULT} />
                    <div className="overline !text-[10px] mb-2 mt-8 pt-8 border-t border-[#E5E7EB]">Card images (by id — alternative to per-card upload)</div>
                    <div className="space-y-3">
                        <SlotRow label="Publishing" value={site["verticals_publishing"]} onSave={(v) => saveSite("verticals_publishing", v)} />
                        <SlotRow label="Events" value={site["verticals_events"]} onSave={(v) => saveSite("verticals_events", v)} />
                        <SlotRow label="Digital Solutions" value={site["verticals_digital-solutions"]} onSave={(v) => saveSite("verticals_digital-solutions", v)} />
                        <SlotRow label="Training & Certification" value={site["verticals_training"]} onSave={(v) => saveSite("verticals_training", v)} />
                    </div>
                </PageGroup>

                <PageGroup title="Digital Solutions" path="/digital-solutions">
                    <div className="overline !text-[10px] mb-2">Hero</div>
                    <div className="space-y-3">
                        <TextSlotRow label="Eyebrow" value={site.ds_eyebrow} defaultValue={CONTENT_DEFAULTS.ds_eyebrow} onSave={(v) => saveSite("ds_eyebrow", v)} />
                        <TextSlotRow label="Headline (line breaks allowed)" value={site.ds_headline} defaultValue={CONTENT_DEFAULTS.ds_headline} onSave={(v) => saveSite("ds_headline", v)} multiline />
                        <TextSlotRow label="Headline accent (amber)" value={site.ds_accent} defaultValue={CONTENT_DEFAULTS.ds_accent} onSave={(v) => saveSite("ds_accent", v)} />
                        <TextSlotRow label="Body paragraph" value={site.ds_body} defaultValue={CONTENT_DEFAULTS.ds_body} onSave={(v) => saveSite("ds_body", v)} multiline />
                    </div>
                    <div className="overline !text-[10px] mb-2 mt-8 pt-8 border-t border-[#E5E7EB]">Hero stats</div>
                    <ListEditor collectionKey="page_ds_stats" defaults={DS_STATS_DEFAULT} fields={[{ key: "value", label: "Value (e.g. 500+)" }, { key: "label", label: "Label" }]} blank={{ value: "", label: "" }} />
                    <div className="overline !text-[10px] mb-2 mt-8 pt-8 border-t border-[#E5E7EB]">“What’s coming” section</div>
                    <div className="space-y-3">
                        <TextSlotRow label="Section kicker" value={site.ds_features_kicker} defaultValue={CONTENT_DEFAULTS.ds_features_kicker} onSave={(v) => saveSite("ds_features_kicker", v)} />
                        <TextSlotRow label="Section headline (line breaks allowed)" value={site.ds_features_headline} defaultValue={CONTENT_DEFAULTS.ds_features_headline} onSave={(v) => saveSite("ds_features_headline", v)} multiline />
                    </div>
                    <div className="mt-4">
                        <ListEditor collectionKey="page_ds_features" defaults={DS_FEATURES_DEFAULT} iconOptions={["Sparkles", "Bot", "Database", "Cpu"]} fields={[{ key: "title", label: "Title" }, { key: "text", label: "Text", type: "textarea" }]} blank={{ icon: "Sparkles", title: "", text: "" }} />
                    </div>
                </PageGroup>

                <PageGroup title="Academy" path="/academy">
                    <div className="overline !text-[10px] mb-2">Hero</div>
                    <div className="space-y-3">
                        <TextSlotRow label="Eyebrow" value={site.ac_eyebrow} defaultValue={CONTENT_DEFAULTS.ac_eyebrow} onSave={(v) => saveSite("ac_eyebrow", v)} />
                        <TextSlotRow label="Headline (line breaks allowed)" value={site.ac_headline} defaultValue={CONTENT_DEFAULTS.ac_headline} onSave={(v) => saveSite("ac_headline", v)} multiline />
                        <TextSlotRow label="Headline accent (amber)" value={site.ac_accent} defaultValue={CONTENT_DEFAULTS.ac_accent} onSave={(v) => saveSite("ac_accent", v)} />
                        <TextSlotRow label="Body paragraph" value={site.ac_body} defaultValue={CONTENT_DEFAULTS.ac_body} onSave={(v) => saveSite("ac_body", v)} multiline />
                    </div>
                    <div className="overline !text-[10px] mb-2 mt-8 pt-8 border-t border-[#E5E7EB]">Hero stats</div>
                    <ListEditor collectionKey="page_ac_stats" defaults={AC_STATS_DEFAULT} fields={[{ key: "value", label: "Value (e.g. 12+)" }, { key: "label", label: "Label" }]} blank={{ value: "", label: "" }} />
                    <div className="overline !text-[10px] mb-2 mt-8 pt-8 border-t border-[#E5E7EB]">“What’s coming” section</div>
                    <div className="space-y-3">
                        <TextSlotRow label="Section kicker" value={site.ac_features_kicker} defaultValue={CONTENT_DEFAULTS.ac_features_kicker} onSave={(v) => saveSite("ac_features_kicker", v)} />
                        <TextSlotRow label="Section headline (line breaks allowed)" value={site.ac_features_headline} defaultValue={CONTENT_DEFAULTS.ac_features_headline} onSave={(v) => saveSite("ac_features_headline", v)} multiline />
                    </div>
                    <div className="mt-4">
                        <ListEditor collectionKey="page_ac_features" defaults={AC_FEATURES_DEFAULT} iconOptions={["MonitorPlay", "GraduationCap", "BookOpen", "Award"]} fields={[{ key: "title", label: "Title" }, { key: "text", label: "Text", type: "textarea" }]} blank={{ icon: "GraduationCap", title: "", text: "" }} />
                    </div>
                </PageGroup>

                <PageGroup title="Solutions" path="/solutions/:slug">
                    <div className="overline !text-[10px] mb-2">Index page heading (/solutions)</div>
                    <div className="space-y-3">
                        <TextSlotRow label="Overline" value={site.solutions_index_overline} defaultValue={CONTENT_DEFAULTS.solutions_index_overline} onSave={(v) => saveSite("solutions_index_overline", v)} />
                        <TextSlotRow label="Headline (line breaks allowed)" value={site.solutions_index_title} defaultValue={CONTENT_DEFAULTS.solutions_index_title} onSave={(v) => saveSite("solutions_index_title", v)} multiline />
                    </div>
                    <div className="overline !text-[10px] mb-2 mt-8 pt-8 border-t border-[#E5E7EB]">Shared labels (detail pages)</div>
                    <div className="space-y-3">
                        <TextSlotRow label="&quot;What's included&quot; label" value={site.solutions_included_label} defaultValue={CONTENT_DEFAULTS.solutions_included_label} onSave={(v) => saveSite("solutions_included_label", v)} />
                        <TextSlotRow label="Contact button label" value={site.solutions_cta_label} defaultValue={CONTENT_DEFAULTS.solutions_cta_label} onSave={(v) => saveSite("solutions_cta_label", v)} />
                    </div>
                    <div className="overline !text-[10px] mb-2 mt-8 pt-8 border-t border-[#E5E7EB]">Solution pages — text (one bullet per line in Features)</div>
                    <div className="mt-2">
                        <ListEditor
                            collectionKey="page_solutions"
                            defaults={SOLUTIONS_DEFAULT}
                            fields={[
                                { key: "slug", label: "Slug (schools / higher-ed / educators)" },
                                { key: "kicker", label: "Kicker (small overline)" },
                                { key: "title", label: "Title" },
                                { key: "lede", label: "Intro paragraph", type: "textarea" },
                                { key: "features", label: "Features — one per line", type: "textarea" },
                            ]}
                            blank={{ slug: "", kicker: "", title: "", lede: "", features: "" }}
                        />
                    </div>
                    <div className="overline !text-[10px] mb-2 mt-8 pt-8 border-t border-[#E5E7EB]">Solution images</div>
                    <div className="space-y-3">
                        <SlotRow label="For Schools" value={site["solutions_schools"]} onSave={(v) => saveSite("solutions_schools", v)} />
                        <SlotRow label="For Colleges" value={site["solutions_higher-ed"]} onSave={(v) => saveSite("solutions_higher-ed", v)} />
                        <SlotRow label="For Educators" value={site["solutions_educators"]} onSave={(v) => saveSite("solutions_educators", v)} />
                    </div>
                </PageGroup>

                <PageGroup title="About" path="/about">
                    <div className="overline !text-[10px] mb-2">Hero — wrap a word in *asterisks* to show it in red</div>
                    <div className="space-y-3">
                        <TextSlotRow label="Overline" value={site.about_overline} defaultValue={CONTENT_DEFAULTS.about_overline} onSave={(v) => saveSite("about_overline", v)} />
                        <TextSlotRow label="Headline (line breaks + *highlight*)" value={site.about_title} defaultValue={CONTENT_DEFAULTS.about_title} onSave={(v) => saveSite("about_title", v)} multiline />
                        <TextSlotRow label="Intro paragraph" value={site.about_body1} defaultValue={CONTENT_DEFAULTS.about_body1} onSave={(v) => saveSite("about_body1", v)} multiline />
                        <TextSlotRow label="Second paragraph" value={site.about_body2} defaultValue={CONTENT_DEFAULTS.about_body2} onSave={(v) => saveSite("about_body2", v)} multiline />
                    </div>
                    <div className="overline !text-[10px] mb-2 mt-8 pt-8 border-t border-[#E5E7EB]">Timeline</div>
                    <div className="space-y-3">
                        <TextSlotRow label="Timeline overline" value={site.about_timeline_overline} defaultValue={CONTENT_DEFAULTS.about_timeline_overline} onSave={(v) => saveSite("about_timeline_overline", v)} />
                        <TextSlotRow label="Timeline headline (line breaks allowed)" value={site.about_timeline_title} defaultValue={CONTENT_DEFAULTS.about_timeline_title} onSave={(v) => saveSite("about_timeline_title", v)} multiline />
                    </div>
                    <div className="mt-4">
                        <ListEditor collectionKey="page_about_milestones" defaults={ABOUT_MILESTONES_DEFAULT} fields={[{ key: "year", label: "Year" }, { key: "text", label: "Milestone text", type: "textarea" }]} blank={{ year: "", text: "" }} />
                    </div>
                    <div className="overline !text-[10px] mb-2 mt-8 pt-8 border-t border-[#E5E7EB]">Management team</div>
                    <div className="space-y-3">
                        <TextSlotRow label="Section overline" value={site.about_team_overline} defaultValue={CONTENT_DEFAULTS.about_team_overline} onSave={(v) => saveSite("about_team_overline", v)} />
                        <TextSlotRow label="Section headline (line breaks + *highlight*)" value={site.about_team_title} defaultValue={CONTENT_DEFAULTS.about_team_title} onSave={(v) => saveSite("about_team_title", v)} multiline />
                    </div>
                    <div className="mt-4">
                        <ListEditor
                            collectionKey="page_about_team"
                            defaults={ABOUT_TEAM_DEFAULT}
                            fields={[
                                { key: "name", label: "Name" },
                                { key: "role", label: "Role (e.g. Co-Founder, Director)" },
                                { key: "photo", label: "Photo path or URL (e.g. /team/name.jpg)" },
                                { key: "bio", label: "Bio — blank line for a paragraph break", type: "textarea" },
                            ]}
                            blank={{ name: "", role: "", photo: "", bio: "" }}
                        />
                    </div>

                    <div className="overline !text-[10px] mb-2 mt-8 pt-8 border-t border-[#E5E7EB]">Bottom columns (Careers · Press · Legal)</div>
                    <ListEditor collectionKey="page_about_columns" defaults={ABOUT_COLUMNS_DEFAULT} fields={[{ key: "overline", label: "Overline" }, { key: "title", label: "Title" }, { key: "text", label: "Text", type: "textarea" }, { key: "link_label", label: "Link label (leave blank for no link)" }, { key: "link_to", label: "Link target (/path)" }]} blank={{ overline: "", title: "", text: "", link_label: "", link_to: "/contact" }} />
                </PageGroup>

                <PageGroup title="Authors" path="/authors">
                    <div className="overline !text-[10px] mb-2">Hero</div>
                    <div className="space-y-3">
                        <TextSlotRow label="Overline" value={site.authors_overline} defaultValue={CONTENT_DEFAULTS.authors_overline} onSave={(v) => saveSite("authors_overline", v)} />
                        <TextSlotRow label="Headline (line breaks allowed)" value={site.authors_title} defaultValue={CONTENT_DEFAULTS.authors_title} onSave={(v) => saveSite("authors_title", v)} multiline />
                    </div>
                    <div className="overline !text-[10px] mt-6 mb-2">
                        Individual author page — books section
                    </div>
                    <div className="space-y-3">
                        <TextSlotRow
                            label="Overline"
                            value={site.authors_works_overline}
                            defaultValue={CONTENT_DEFAULTS.authors_works_overline}
                            onSave={(v) => saveSite("authors_works_overline", v)}
                        />
                        <TextSlotRow
                            label="Headline — use {name} or {surname}"
                            value={site.authors_works_title}
                            defaultValue={CONTENT_DEFAULTS.authors_works_title}
                            onSave={(v) => saveSite("authors_works_title", v)}
                        />
                    </div>
                    <p className="text-xs text-[#4B5563] mt-2">
                        Sits above the book grid on each author's own page. One heading serves
                        all of them, so write it with a placeholder:{" "}
                        <span className="font-mono text-[11px] text-[#002B5C]">
                            Books by {"{name}"}
                        </span>{" "}
                        becomes “Books by Dr Justice Shalini Phansalkar Joshi”, and{" "}
                        <span className="font-mono text-[11px] text-[#002B5C]">
                            {"{surname}"}
                        </span>{" "}
                        gives just “Joshi”. Plain text with no placeholder works too.
                    </p>
                    <p className="text-xs text-[#4B5563] mt-4">
                        The author tiles themselves come from your author records — edit those in{" "}
                        <Link to="/admin/books" className="text-[#002B5C] border-b border-[#002B5C] hover:text-[#CC0033]">Admin → Books</Link>.
                    </p>
                </PageGroup>

                <PageGroup title="Events" path="/events">
                    <div className="overline !text-[10px] mb-2">Page section order &amp; visibility</div>
                    <p className="text-xs text-[#4B5563] mb-2">
                        Reorder (drag) or hide sections — including each flagship event individually — in the{" "}
                        <strong>Section order &amp; visibility</strong> panel at the top of this page.
                    </p>
                    <div className="overline !text-[10px] mb-2 mt-8 pt-8 border-t border-[#E5E7EB]">Flagship events (add / edit / reorder)</div>
                    <FlagshipEventsEditor />
                    <div className="overline !text-[10px] mb-2 mt-8 pt-8 border-t border-[#E5E7EB]">Page text (headings &amp; intros — *word* = accent)</div>
                    <div className="space-y-3">
                        <TextSlotRow label="Hero — overline" value={site.events_hero_overline} defaultValue={CONTENT_DEFAULTS.events_hero_overline} onSave={(v) => saveSite("events_hero_overline", v)} />
                        <TextSlotRow label="Hero — heading" value={site.events_hero_title} defaultValue={CONTENT_DEFAULTS.events_hero_title} onSave={(v) => saveSite("events_hero_title", v)} multiline />
                        <TextSlotRow label="Hero — intro" value={site.events_hero_body} defaultValue={CONTENT_DEFAULTS.events_hero_body} onSave={(v) => saveSite("events_hero_body", v)} multiline />
                        <TextSlotRow label="Experience — overline" value={site.events_exp_overline} defaultValue={CONTENT_DEFAULTS.events_exp_overline} onSave={(v) => saveSite("events_exp_overline", v)} />
                        <TextSlotRow label="Experience — heading" value={site.events_exp_title} defaultValue={CONTENT_DEFAULTS.events_exp_title} onSave={(v) => saveSite("events_exp_title", v)} multiline />
                        <TextSlotRow label="Summit Speakers — overline" value={site.events_summit_overline} defaultValue={CONTENT_DEFAULTS.events_summit_overline} onSave={(v) => saveSite("events_summit_overline", v)} />
                        <TextSlotRow label="Summit Speakers — heading" value={site.events_summit_title} defaultValue={CONTENT_DEFAULTS.events_summit_title} onSave={(v) => saveSite("events_summit_title", v)} multiline />
                        <TextSlotRow label="Who Attends — overline" value={site.events_who_overline} defaultValue={CONTENT_DEFAULTS.events_who_overline} onSave={(v) => saveSite("events_who_overline", v)} />
                        <TextSlotRow label="Who Attends — heading" value={site.events_who_title} defaultValue={CONTENT_DEFAULTS.events_who_title} onSave={(v) => saveSite("events_who_title", v)} multiline />
                        <TextSlotRow label="Who Attends — intro" value={site.events_who_body} defaultValue={CONTENT_DEFAULTS.events_who_body} onSave={(v) => saveSite("events_who_body", v)} multiline />
                        <TextSlotRow label="Vidhi Speakers — overline" value={site.events_vidhi_overline} defaultValue={CONTENT_DEFAULTS.events_vidhi_overline} onSave={(v) => saveSite("events_vidhi_overline", v)} />
                        <TextSlotRow label="Vidhi Speakers — heading" value={site.events_vidhi_title} defaultValue={CONTENT_DEFAULTS.events_vidhi_title} onSave={(v) => saveSite("events_vidhi_title", v)} multiline />
                        <TextSlotRow label="Get Involved — overline" value={site.events_cta_overline} defaultValue={CONTENT_DEFAULTS.events_cta_overline} onSave={(v) => saveSite("events_cta_overline", v)} />
                        <TextSlotRow label="Get Involved — heading" value={site.events_cta_title} defaultValue={CONTENT_DEFAULTS.events_cta_title} onSave={(v) => saveSite("events_cta_title", v)} multiline />
                        <TextSlotRow label="Get Involved — intro" value={site.events_cta_body} defaultValue={CONTENT_DEFAULTS.events_cta_body} onSave={(v) => saveSite("events_cta_body", v)} multiline />
                    </div>
                    <div className="overline !text-[10px] mb-2 mt-8 pt-8 border-t border-[#E5E7EB]">Flagship banners (also power the rotating hero)</div>
                    <div className="space-y-3">
                        <SlotRow label="Vidhi Utsav banner" value={site["events_vidhi_banner"]} onSave={(v) => saveSite("events_vidhi_banner", v)} />
                        <SlotRow label="India Law, AI & Tech Summit banner" value={site["events_summit_banner"]} onSave={(v) => saveSite("events_summit_banner", v)} />
                    </div>
                    <CollectionEditor label="Vidhi Utsav speakers" collectionKey="events_vidhi_speakers" />
                    <CollectionEditor label="Summit speakers" collectionKey="events_summit_speakers" />
                </PageGroup>

                <PageGroup title="Contact" path="/contact">
                    <div className="overline !text-[10px] mb-2">Page text</div>
                    <div className="space-y-3">
                        <TextSlotRow label="Overline" value={site.contact_overline} defaultValue={CONTENT_DEFAULTS.contact_overline} onSave={(v) => saveSite("contact_overline", v)} />
                        <TextSlotRow label="Heading" value={site.contact_title} defaultValue={CONTENT_DEFAULTS.contact_title} onSave={(v) => saveSite("contact_title", v)} multiline />
                        <TextSlotRow label="Intro" value={site.contact_body} defaultValue={CONTENT_DEFAULTS.contact_body} onSave={(v) => saveSite("contact_body", v)} multiline />
                    </div>

                    <div className="overline !text-[10px] mt-6 mb-2">What to expect</div>
                    <div className="space-y-3">
                        <TextSlotRow
                            label="Phone availability"
                            value={site.contact_phone_hours}
                            defaultValue={CONTENT_DEFAULTS.contact_phone_hours}
                            onSave={(v) => saveSite("contact_phone_hours", v)}
                        />
                        <TextSlotRow
                            label="Email reply time"
                            value={site.contact_reply_time}
                            defaultValue={CONTENT_DEFAULTS.contact_reply_time}
                            onSave={(v) => saveSite("contact_reply_time", v)}
                            multiline
                        />
                    </div>
                    <p className="text-[11px] text-[#4B5563] mt-2">
                        Shown under the phone number, under the email address, and beside the Send
                        Message button. Clearing a field restores the default text. Say only what
                        you can keep to — a stated turnaround is a promise, and one you miss costs
                        more than having said nothing.
                    </p>

                    <p className="text-[11px] text-[#4B5563] mt-3">Direct-line emails are in <Link to="/admin/settings" className="text-[#002B5C] border-b border-[#002B5C]">Settings</Link>.</p>
                </PageGroup>

                <PageGroup title="Author Submissions" path="/submissions">
                    <div className="space-y-3">
                        <TextSlotRow label="Overline" value={site.sub_overline} defaultValue={CONTENT_DEFAULTS.sub_overline} onSave={(v) => saveSite("sub_overline", v)} />
                        <TextSlotRow label="Heading" value={site.sub_title} defaultValue={CONTENT_DEFAULTS.sub_title} onSave={(v) => saveSite("sub_title", v)} multiline />
                        <TextSlotRow label="Intro" value={site.sub_body} defaultValue={CONTENT_DEFAULTS.sub_body} onSave={(v) => saveSite("sub_body", v)} multiline />
                        <TextSlotRow label="'What we look for' — heading" value={site.sub_lookfor_title} defaultValue={CONTENT_DEFAULTS.sub_lookfor_title} onSave={(v) => saveSite("sub_lookfor_title", v)} />
                        <TextSlotRow label="'What we look for' — list (one item per line)" value={site.sub_lookfor_items} defaultValue={CONTENT_DEFAULTS.sub_lookfor_items} onSave={(v) => saveSite("sub_lookfor_items", v)} multiline />
                    </div>
                </PageGroup>

                <PageGroup title="Careers" path="/careers">
                    <p className="text-sm text-[#4B5563] mb-3">Open roles and applications are managed in <Link to="/admin/careers" className="text-[#002B5C] border-b border-[#002B5C]">Careers</Link>.</p>
                    <div className="space-y-3">
                        <TextSlotRow label="Overline" value={site.careers_overline} defaultValue={CONTENT_DEFAULTS.careers_overline} onSave={(v) => saveSite("careers_overline", v)} />
                        <TextSlotRow label="Heading" value={site.careers_title} defaultValue={CONTENT_DEFAULTS.careers_title} onSave={(v) => saveSite("careers_title", v)} multiline />
                        <TextSlotRow label="Intro" value={site.careers_body} defaultValue={CONTENT_DEFAULTS.careers_body} onSave={(v) => saveSite("careers_body", v)} multiline />
                    </div>
                </PageGroup>

                <PageGroup title="Media & Gallery" path="/media">
                    <p className="text-sm text-[#4B5563] mb-3">Photos and videos are managed in <Link to="/admin/media-gallery" className="text-[#002B5C] border-b border-[#002B5C]">Media &amp; Gallery</Link>.</p>
                    <div className="space-y-3">
                        <TextSlotRow label="Overline" value={site.media_overline} defaultValue={CONTENT_DEFAULTS.media_overline} onSave={(v) => saveSite("media_overline", v)} />
                        <TextSlotRow label="Heading (*word* = accent)" value={site.media_title} defaultValue={CONTENT_DEFAULTS.media_title} onSave={(v) => saveSite("media_title", v)} multiline />
                        <TextSlotRow label="Intro" value={site.media_body} defaultValue={CONTENT_DEFAULTS.media_body} onSave={(v) => saveSite("media_body", v)} multiline />
                    </div>
                    <div className="overline !text-[10px] mb-2 mt-8 pt-8 border-t border-[#E5E7EB]">Gallery section titles</div>
                    <div className="space-y-3">
                        <TextSlotRow label="Section 1 title" value={site.media_launches_title} defaultValue={CONTENT_DEFAULTS.media_launches_title} onSave={(v) => saveSite("media_launches_title", v)} />
                        <TextSlotRow label="Section 2 title" value={site.media_presentations_title} defaultValue={CONTENT_DEFAULTS.media_presentations_title} onSave={(v) => saveSite("media_presentations_title", v)} />
                        <TextSlotRow label="Section 3 title" value={site.media_events_title} defaultValue={CONTENT_DEFAULTS.media_events_title} onSave={(v) => saveSite("media_events_title", v)} />
                    </div>
                </PageGroup>
            </section>
        </div>
    );
}

function SectionVisibility() {
    const [pages, setPages] = useState(null);
    const [saving, setSaving] = useState(false);
    const drag = useRef(null); // { p: pageIndex, i: rowIndex }

    useEffect(() => {
        Promise.all([
            fetchSettings().catch(() => ({})),
            fetchCollection("events_flagship").catch(() => ({ items: [] })),
        ]).then(([s, fc]) => {
            const flag = fc && fc.items && fc.items.length ? fc.items : DEFAULT_FLAGSHIP;
            const flagKeys = flag.map((ev) => `flagship:${ev.id}`);
            const hidden = new Set(Array.isArray(s.hidden_sections) ? s.hidden_sections : []);
            const built = SECTION_REGISTRY.map((g) => {
                const rows = [];
                g.items.forEach((it) => {
                    if (it.key === "events.flagship") {
                        flag.forEach((ev) =>
                            rows.push({ key: `events.flagship:${ev.id}`, bare: `flagship:${ev.id}`, label: `Flagship — ${ev.title}` }),
                        );
                    } else {
                        rows.push({ key: it.key, bare: it.key.split(".").slice(1).join("."), label: it.label });
                    }
                });
                const savedRaw = Array.isArray(s[`${g.slug}_section_order`]) ? s[`${g.slug}_section_order`] : [];
                /*
                 * The SAME resolver the storefront uses, deliberately.
                 *
                 * This used to sort by index in the saved order and push
                 * anything unknown to the bottom, while the live page inserts a
                 * newly shipped section at its default position instead. So the
                 * moment a section was added, the panel showed it last and the
                 * site showed it where it belonged — and because Save writes
                 * every row's position, the first Save after a release silently
                 * dragged the new section to the bottom of the page.
                 */
                // Same anchors as the homepage, so the panel shows what the site shows.
                const resolved = resolveSectionOrder(rows.map((r) => r.bare), savedRaw, flagKeys, g.slug === "home" ? HOME_ANCHORS : g.slug === "events" ? EVENTS_ANCHORS : {});
                rows.sort((a, b) => resolved.indexOf(a.bare) - resolved.indexOf(b.bare));
                return { slug: g.slug, label: g.page, rows: rows.map((r) => ({ ...r, hidden: hidden.has(r.key) })) };
            });
            setPages(built);
        });
    }, []);

    if (!pages) return <div className="font-mono text-xs text-[#4B5563]">Loading…</div>;

    const toggle = (p, i) =>
        setPages((ps) => ps.map((pg, pi) => (pi !== p ? pg : { ...pg, rows: pg.rows.map((r, ri) => (ri !== i ? r : { ...r, hidden: !r.hidden })) })));
    const onDrop = (p, i) => {
        const src = drag.current;
        drag.current = null;
        if (!src || src.p !== p || src.i === i) return;
        setPages((ps) =>
            ps.map((pg, pi) => {
                if (pi !== p) return pg;
                const rows = [...pg.rows];
                const [moved] = rows.splice(src.i, 1);
                rows.splice(i, 0, moved);
                return { ...pg, rows };
            }),
        );
    };
    const save = async () => {
        setSaving(true);
        try {
            const hidden = [];
            pages.forEach((pg) => pg.rows.forEach((r) => { if (r.hidden) hidden.push(r.key); }));
            await adminSetSetting("hidden_sections", hidden);
            for (const pg of pages) {
                await adminSetSetting(`${pg.slug}_section_order`, pg.rows.map((r) => r.bare));
            }
            toast.success("Order & visibility saved — live on the site.");
        } catch {
            toast.error("Could not save.");
        } finally {
            setSaving(false);
        }
    };

    return (
        <div className="border border-[#E5E7EB] bg-white p-6 mb-8" data-testid="section-visibility">
            <div className="flex items-center justify-between">
                <h2 className="font-serif text-xl text-[#002B5C]">Section order &amp; visibility</h2>
                <button onClick={save} disabled={saving} className="text-sm bg-[#002B5C] text-white px-4 py-1.5 hover:bg-[#001F42] disabled:opacity-60">
                    {saving ? "Saving…" : "Save changes"}
                </button>
            </div>
            <p className="text-[11px] text-[#4B5563] mt-1">
                Drag the handle to reorder sections — the order shows on the live page. Click the eye to hide a
                section without deleting it. Then Save.
            </p>
            <div className="mt-4 grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-6">
                {pages.map((pg, p) => (
                    <div key={pg.slug}>
                        <div className="overline !text-[10px] mb-2">{pg.label}</div>
                        <div className="space-y-1.5">
                            {pg.rows.map((r, i) => (
                                <div
                                    key={r.key}
                                    draggable
                                    onDragStart={() => { drag.current = { p, i }; }}
                                    onDragOver={(e) => e.preventDefault()}
                                    onDrop={(e) => { e.preventDefault(); onDrop(p, i); }}
                                    data-testid={`vis-${r.key}`}
                                    className={`flex items-center gap-2 border px-3 py-1.5 text-sm ${r.hidden ? "border-[#E5E7EB] bg-[#F5F7FA] text-[#4B5563]" : "border-[#E5E7EB] bg-white text-[#002B5C]"}`}
                                >
                                    <GripVertical size={14} strokeWidth={1.5} className="cursor-grab text-[#9CA3AF] flex-shrink-0" />
                                    <span className="flex-1">{r.label}</span>
                                    <button onClick={() => toggle(p, i)} aria-label="Toggle visibility" className="flex items-center gap-1 flex-shrink-0">
                                        {r.hidden ? <EyeOff size={14} strokeWidth={1.5} /> : <Eye size={14} strokeWidth={1.5} className="text-[#002B5C]" />}
                                        <span className="font-mono text-[10px] uppercase tracking-widest">{r.hidden ? "Hidden" : "Shown"}</span>
                                    </button>
                                </div>
                            ))}
                        </div>
                    </div>
                ))}
            </div>
        </div>
    );
}

const DEFAULT_FLAGSHIP = [
    {
        id: "vidhi-utsav",
        eyebrow: "An Oakbridge Initiative · 4th Edition",
        title: "Vidhi Utsav 2027",
        subtitle: "The Legal Literature Festival",
        tagline: "Kanoon aur Kala ka Utsav, ek Naye Rang Mein.",
        description:
            "A unique festival that celebrates Law, Legal Literature and Legal Luminaries — a confluence of eminent judges, jurists, writers, lawyers, corporate counsels, leaders and artists.",
        date: "Coming soon · Feb – Mar 2027",
        venue: "New Delhi",
        time: "Two-day premium festival",
        href: "https://www.vidhiutsav.com",
        cta: "Visit vidhiutsav.com",
        image: "",
        chips: ["Law", "Literature", "Luminaries", "Awards", "Music", "Comedy"],
    },
    {
        id: "law-ai-tech-summit",
        eyebrow: "An Oakbridge Initiative",
        title: "India Law, AI & Tech Summit",
        subtitle: "Forging the Future of Law, AI & Tech",
        tagline: "Where Law meets Innovation.",
        description:
            "India's premier annual forum for legal innovation — a dynamic experience designed for maximum engagement and unparalleled access, celebrating Law, AI & Tech pioneers, leaders and innovators.",
        date: "Coming soon · Next edition 2026",
        venue: "New Delhi",
        time: "Full-day premium summit",
        href: "https://www.oakbridge.events",
        cta: "Visit oakbridge.events",
        image: "",
        chips: ["Legal Tech", "AI", "Innovation", "Networking"],
    },
];


const EVENT_FIELDS = [
    { key: "eyebrow", label: "Eyebrow (small label above title)" },
    { key: "title", label: "Title" },
    { key: "subtitle", label: "Subtitle" },
    { key: "tagline", label: "Tagline (shown in quotes)" },
    { key: "date", label: "Dates" },
    { key: "venue", label: "Venue" },
    { key: "time", label: "Format" },
    { key: "cta", label: "Button label" },
    { key: "href", label: "Button link (URL)" },
];


const WWD_CARDS_DEFAULT = [
    { id: "publishing", icon: "BookOpen", kicker: "01 · Publishing", title: "Scholarly & Professional Books", lede: "Our flagship business — authoritative books across Academic, Law, Tax, Business, General, Coffee Table and Curated Works.", bullets: ["200+ titles across 5 publishing programs", "Distribution across India and 18 international markets", "Print, eBook and institutional licensing"], cta_label: "Browse the bookstore", cta_to: "/books", coming_soon: false, image: "" },
    { id: "events", icon: "Calendar", kicker: "02 · Events", title: "Forums, Launches & Conferences", lede: "Book launches, thought-leadership forums and policy roundtables — convening the scholars, practitioners and policymakers shaping India.", bullets: ["Flagship India Law Forum and annual Tax Conclave", "Intimate book launches with senior authors", "Curated meet-and-greet series with Supreme Court jurists"], cta_label: "Partner on an event", cta_to: "/contact", coming_soon: false, image: "" },
    { id: "digital-solutions", icon: "Cpu", kicker: "03 · Digital Solutions", title: "AI-Powered Knowledge Products", lede: "Next-generation digital platforms built on our scholarly content — semantic search, research assistants, subscription databases and institutional APIs.", bullets: ["Semantic search across our full legal and tax list", "AI research copilots for practitioners", "Licensed APIs for law firms, universities and fintechs"], cta_label: "Get early access", cta_to: "/contact", coming_soon: true, image: "" },
    { id: "training", icon: "GraduationCap", kicker: "04 · Training & Certification", title: "Programs for Practitioners", lede: "Training programmes, certification courses and in-house workshops — drawing from the same authors that write our books.", bullets: ["Programmes for Advocates and Chartered Accountants", "In-house workshops for law firms and corporates", "Certification tracks in Tax, Corporate Law and Governance"], cta_label: "See upcoming cohorts", cta_to: "/contact", coming_soon: false, image: "" },
];

// Generic list editor for simple repeating content (features, stats, sections…).

// Empty by design — Digital Solutions is a pure "coming soon" page for now.
// Add cards here when the offerings are ready to announce.
const DS_FEATURES_DEFAULT = [];

const DS_STATS_DEFAULT = [
    { value: "200+", label: "Titles indexed" },
    { value: "Q3", label: "Beta launch target" },
    { value: "Q4", label: "General availability" },
];

const HOME_TESTIMONIALS_DEFAULT = [
    { quote: "Oakbridge's commentaries are now the first reference on our shelves.", name: "Placeholder Name", role: "Designation, Organisation" },
    { quote: "Rigorous, current and genuinely practitioner-first — a rare combination in Indian legal publishing.", name: "Placeholder Name", role: "Designation, Organisation" },
    { quote: "Our faculty adopted three Oakbridge titles this year, and the students noticed the difference at once.", name: "Placeholder Name", role: "Designation, Organisation" },
    { quote: "The editorial quality stands with the best international houses, and the pricing makes it reachable.", name: "Placeholder Name", role: "Designation, Organisation" },
    { quote: "Clear, authoritative and beautifully produced — exactly what the profession needed.", name: "Placeholder Name", role: "Designation, Organisation" },
];

const AC_FEATURES_DEFAULT = [
    { icon: "MonitorPlay", title: "Self-paced e-learning programmes", text: "Structured online modules you can work through on your own schedule — built from the same practitioner-authors who write our reference titles." },
    { icon: "GraduationCap", title: "Certification tracks", text: "Multi-week certification programmes in Tax, Corporate Law, GST and Governance — taught by leading practitioners and our authors." },
    { icon: "BookOpen", title: "In-house workshops", text: "Bespoke training delivered on-site for law firms, in-house legal teams and corporates — built around your priorities." },
];

const AC_STATS_DEFAULT = [
    { value: "12+", label: "Tracks in development" },
    { value: "Online", label: "Self-paced & live" },
    { value: "Q4", label: "First cohort target" },
];


const ABOUT_TEAM_DEFAULT = [
    { id: "shreesh-chandra", name: "Shreesh Chandra", role: "Co-Founder, Director", photo: "/team/shreesh-chandra.jpg", bio: "" },
    { id: "vikesh-dhyani", name: "Vikesh Dhyani", role: "Co-Founder, Director", photo: "/team/vikesh-dhyani.jpg", bio: "" },
];

const ABOUT_MILESTONES_DEFAULT = [
    { year: "2017", text: "Oakbridge Publishing founded in New Delhi by two veteran publishing professionals with leadership experience at some of the world's most respected publishing houses." },
    { year: "2019", text: "First School list rolled out across 120 schools in four states." },
    { year: "2022", text: "Launch of the Higher Education and Professional lists — including our flagship Law and Tax titles." },
    { year: "2024", text: "Coffee Table & Curated Works imprints added, serving corporations, institutions and estates." },
    { year: "2025", text: "Oakbridge Digital — a companion platform for interactive learning — goes live." },
];

const ABOUT_COLUMNS_DEFAULT = [
    { id: "careers", overline: "Careers", title: "Join our list.", text: "We hire editors, designers, and field specialists who believe publishing is a craft of public service. Send us your work.", link_label: "careers@oakbridge.in", link_to: "/contact" },
    { id: "press", overline: "Press", title: "Media inquiries.", text: "For review copies, interviews with our authors or editorial briefings, reach out to our press team.", link_label: "press@oakbridge.in", link_to: "/contact" },
];

// One item per solution page. "slug" must match the URL (/solutions/<slug>) and
// the image slot (solutions_<slug>). Features: one bullet per line.
const SOLUTIONS_DEFAULT = [
    { slug: "schools", kicker: "K-12 Programmes", title: "For Schools", lede: "Whole-school textbook adoption programmes aligned with CBSE, ICSE and State Boards — with teacher training, digital supplements and periodic curriculum updates.", features: "CBSE, ICSE & NEP 2020 aligned editions\nTeacher's manuals and lesson plans included\nQuarterly in-service training workshops\nDigital companion: practice bank + video lessons\nVolume discounts for district-wide adoption" },
    { slug: "higher-ed", kicker: "Higher Education", title: "For Colleges", lede: "Rigorous course texts for undergraduate and postgraduate programmes — including custom courseware developed in partnership with your faculty.", features: "Custom courseware bundled for your syllabus\nIndian case studies across business, law & tech\nDigital lab manuals with live datasets\nInstructor review copies within 5 working days\nDedicated campus account manager" },
    { slug: "educators", kicker: "Teacher Resources", title: "For Educators", lede: "We equip educators with the tools to teach better — review copies, lesson plans, assessment banks and a growing community of practice. We also provide our educators with customized bundles.", features: "Free instructor review copies for adoption consideration\nDownloadable lesson plans and rubrics\nPrivate educator community and quarterly meet-ups\nEarly access to new editions\nCo-authoring invitations for subject experts" },
];


function FlagshipEventsEditor() {
    const [items, setItems] = useState(null);
    const [saving, setSaving] = useState(false);
    const norm = (arr) =>
        arr.map((it) => ({ ...it, chips: Array.isArray(it.chips) ? it.chips.join(", ") : it.chips || "" }));
    useEffect(() => {
        fetchCollection("events_flagship")
            .then((d) => setItems(norm(d?.items?.length ? d.items : DEFAULT_FLAGSHIP)))
            .catch(() => setItems(norm(DEFAULT_FLAGSHIP)));
    }, []);
    if (!items) return null;

    const update = (i, key, val) => setItems((arr) => arr.map((it, idx) => (idx === i ? { ...it, [key]: val } : it)));
    const move = (i, dir) =>
        setItems((arr) => {
            const j = i + dir;
            if (j < 0 || j >= arr.length) return arr;
            const c = [...arr];
            [c[i], c[j]] = [c[j], c[i]];
            return c;
        });
    const add = () =>
        setItems((arr) => [
            ...arr,
            { id: "event-" + Date.now(), eyebrow: "", title: "New event", subtitle: "", tagline: "", description: "", date: "", venue: "", time: "", href: "", cta: "Learn more", image: "", chips: "" },
        ]);
    const remove = (i) => setItems((arr) => arr.filter((_, idx) => idx !== i));
    const uploadImg = async (i, fileList) => {
        const file = Array.from(fileList || []).find((x) => x.type.startsWith("image/"));
        if (!file) return;
        try {
            const m = await adminUploadMedia(file);
            update(i, "image", m.url);
            toast.success("Image uploaded — click Save all to publish.");
        } catch {
            toast.error("Upload failed — object storage (S3) may not be configured.");
        }
    };
    const save = async () => {
        setSaving(true);
        try {
            const payload = items.map((it) => ({
                ...it,
                chips: String(it.chips || "").split(",").map((c) => c.trim()).filter(Boolean),
            }));
            await adminSaveCollection("events_flagship", payload);
            toast.success("Events saved — live on the site.");
        } catch {
            toast.error("Could not save.");
        } finally {
            setSaving(false);
        }
    };

    return (
        <div className="mb-2">
            <div className="flex items-center justify-between flex-wrap gap-3">
                <div>
                    <div className="overline !text-[10px]">Flagship events ({items.length})</div>
                    <p className="text-xs text-[#4B5563] mt-1">The top event shows first on the page — move the next upcoming event to the top.</p>
                </div>
                <div className="flex gap-2">
                    <button onClick={add} className="inline-flex items-center gap-1 text-xs border border-[#E5E7EB] px-3 py-1 hover:bg-[#F5F7FA]"><Plus size={12} strokeWidth={1.5} /> Add event</button>
                    <button onClick={save} disabled={saving} className="text-xs font-medium border border-[#002B5C] px-3 py-1 hover:bg-[#F5F7FA] disabled:opacity-40">{saving ? "…" : "Save all"}</button>
                </div>
            </div>
            <div className="mt-4 space-y-4">
                {items.map((it, i) => (
                    <div key={i} className="border border-[#E5E7EB] bg-white p-4">
                        <div className="flex items-center justify-between mb-3">
                            <div className="overline !text-[10px] !text-[#002B5C]">
                                #{i + 1}{i === 0 ? <span className="text-[#CC0033]"> · shows first</span> : null}
                            </div>
                            <div className="flex gap-1">
                                <button onClick={() => move(i, -1)} disabled={i === 0} className="border border-[#E5E7EB] p-1 hover:bg-[#F5F7FA] disabled:opacity-30" aria-label="Move up"><ArrowUp size={12} /></button>
                                <button onClick={() => move(i, 1)} disabled={i === items.length - 1} className="border border-[#E5E7EB] p-1 hover:bg-[#F5F7FA] disabled:opacity-30" aria-label="Move down"><ArrowDown size={12} /></button>
                                <button onClick={() => remove(i)} className="border border-[#CC0033] text-[#CC0033] p-1 hover:bg-[#CC0033]/5" aria-label="Remove"><X size={12} /></button>
                            </div>
                        </div>
                        <div className="flex gap-3">
                            <label
                                onDragOver={(e) => e.preventDefault()}
                                onDrop={(e) => { e.preventDefault(); uploadImg(i, e.dataTransfer.files); }}
                                title="Drag & drop or click to upload banner"
                                className="w-28 h-20 bg-[#F5F7FA] border border-[#E5E7EB] overflow-hidden flex-shrink-0 cursor-pointer flex items-center justify-center"
                            >
                                {it.image ? <img src={mediaUrl(it.image)} alt="" className="w-full h-full object-cover" /> : <UploadCloud size={16} strokeWidth={1.5} className="text-[#4B5563]" />}
                                <input type="file" accept="image/*" onChange={(e) => uploadImg(i, e.target.files)} className="hidden" />
                            </label>
                            <div className="flex-1 min-w-0 grid grid-cols-1 sm:grid-cols-2 gap-2">
                                {EVENT_FIELDS.slice(0, 4).map((fl) => (
                                    <input key={fl.key} value={it[fl.key] || ""} onChange={(e) => update(i, fl.key, e.target.value)} placeholder={fl.label} className="border border-[#E5E7EB] bg-white px-2 py-1.5 text-sm outline-none focus:border-[#002B5C]" />
                                ))}
                            </div>
                        </div>
                        <textarea value={it.description || ""} onChange={(e) => update(i, "description", e.target.value)} placeholder="Description" rows={3} className="mt-2 w-full border border-[#E5E7EB] bg-white px-2 py-1.5 text-sm outline-none focus:border-[#002B5C]" />
                        <div className="mt-2 grid grid-cols-1 sm:grid-cols-3 gap-2">
                            {EVENT_FIELDS.slice(4, 7).map((fl) => (
                                <input key={fl.key} value={it[fl.key] || ""} onChange={(e) => update(i, fl.key, e.target.value)} placeholder={fl.label} className="border border-[#E5E7EB] bg-white px-2 py-1.5 text-sm outline-none focus:border-[#002B5C]" />
                            ))}
                        </div>
                        <input value={it.chips || ""} onChange={(e) => update(i, "chips", e.target.value)} placeholder="Tags (comma-separated) — e.g. Law, AI, Innovation" className="mt-2 w-full border border-[#E5E7EB] bg-white px-2 py-1.5 text-sm outline-none focus:border-[#002B5C]" />
                        <div className="mt-2 grid grid-cols-1 sm:grid-cols-2 gap-2">
                            {EVENT_FIELDS.slice(7).map((fl) => (
                                <input key={fl.key} value={it[fl.key] || ""} onChange={(e) => update(i, fl.key, e.target.value)} placeholder={fl.label} className="border border-[#E5E7EB] bg-white px-2 py-1.5 text-sm outline-none focus:border-[#002B5C]" />
                            ))}
                        </div>
                    </div>
                ))}
            </div>
        </div>
    );
}

