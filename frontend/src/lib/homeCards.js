/**
 * The homepage's lists — numbers in the main hero, Business cards, Solutions
 * cards, Imprint tiles, and sections the team adds (Dec 2026).
 *
 * All five are saved in Admin → Pages → Homepage as collections and arrive in
 * one request (GET /collections/home-bundle). `null` = never saved: then the
 * cards are today's defaults with the older one-field-at-a-time edits
 * (home_biz1_title …) still applied, so nothing changes on the page until
 * somebody saves the new list. Once saved, the list is used exactly as it is,
 * an empty one included: a cleared section stays cleared.
 *
 * Icons are names, not components, so this file has no React and is tested by
 * scripts/test-home-sections.mjs. The names are drawn by components/HomeIcon.jsx.
 */
export const BUNDLE_KEYS = { stats: "home_stats", biz: "home_biz_cards", solutions: "home_solution_cards", imprints: "home_imprint_tiles", sections: "home_custom_sections" };
export const ICONS = ["BookOpen", "Calendar", "Cpu", "GraduationCap", "Briefcase", "Building2", "Users", "Scale", "Gift", "Mic", "Globe", "Sparkles"];

const BIZ = [
    { id: "publishing", icon: "BookOpen", title: "Publishing", tagline: "Scholarly & professional books", text: "Authoritative titles across Academic, Professional, General, Coffee Table and Bespoke Works programmes.", link: "/books", cta: "Browse bookstore" },
    { id: "events", icon: "Calendar", title: "Events", tagline: "Seminars and conferences", text: "India Legal Tech & AI Summit, Vidhi Utsav, book launches and roundtables with scholars and policymakers.", link: "/what-we-do#events", cta: "Upcoming events" },
    { id: "digital-solutions", icon: "Cpu", title: "Digital Solutions", tagline: "AI-powered knowledge products", text: "Semantic search, research copilots and licensed APIs built on our scholarly content for law firms, universities and Corporate & Judiciary.", link: "/digital-solutions", cta: "Get early access", coming_soon: "yes" },
    { id: "training", icon: "GraduationCap", title: "Training & Certification", tagline: "Training programmes for practitioners", text: "Certification tracks and in-house workshops in Law, Tax and Corporate Governance — delivered by our authors and Subject Matter experts.", link: "/academy", cta: "See the Academy" },
];
const SOLUTIONS = [
    { id: "for-firms", icon: "Briefcase", title: "For Firms", tagline: "Bespoke & branded", text: "Bespoke handbooks, corporate histories and practitioner references — co-created with your in-house teams for training, compliance and brand building." },
    { id: "for-institutions", icon: "Building2", title: "For Institutions", tagline: "Adoption & licensing", text: "Whole-campus adoption programmes, library-grade editions and custom imprints for schools, universities and research bodies." },
    { id: "for-professionals", icon: "Users", title: "For Professionals", tagline: "Practice references", text: "Authoritative Law, Tax, Business and Technology titles — ready-reckoners and updates written by leading practitioners." },
    { id: "for-educators", icon: "GraduationCap", title: "For Educators", tagline: "Classroom-ready", text: "Instructor review copies, lesson plans and classroom-ready ancillaries mapped to current curricula, plus customized bundle offerings." },
];
const photo = (id) => `https://images.unsplash.com/${id}?auto=format&fit=crop&w=800&q=80`;
// Coffee Table and Curated point at the whole shop until their categories have titles:
// an "Explore" that lands on an empty shelf is worse than none (Home hides it for /books).
const IMPRINTS = [
    { id: "academic", slot: "home_imprint_academic_img", title: "Academic", link: "/books?category=academic", image: photo("photo-1456513080510-7bf3a84b82f8") },
    { id: "professional", slot: "home_imprint_professional_img", title: "Law & Tax", link: "/books?category=professional", image: photo("photo-1589994965851-a8f479c573a9") },
    { id: "bgr", slot: "home_imprint_bgr_img", title: "Business & General", link: "/books?category=bgr", image: photo("photo-1507842217343-583bb7270b66") },
    { id: "coffee_table", slot: "home_imprint_coffee_table", title: "Coffee Table Books", link: "/books", image: photo("photo-1544716278-ca5e3f4abd8c") },
    { id: "curated", slot: "home_imprint_curated", title: "Bespoke and Curated Works", link: "/books", image: photo("photo-1512820790803-83ca734da794") },
];
const STATS = [["1", "230+", "Titles in print"], ["2", "320K", "Students served"], ["3", "Global", "Reach"]];

// What the list was before anybody saved it (also what the Admin editor opens with).
export const defaultsFor = {
    stats: (s) => STATS.map(([n, value, label]) => ({ id: `stat-${n}`, value: s?.[`home_stat${n}_value`] || value, label: s?.[`home_stat${n}_label`] || label })),
    biz: (s) => BIZ.map((c, i) => ({ ...c, tagline: s?.[`home_biz${i + 1}_tagline`] || c.tagline, title: s?.[`home_biz${i + 1}_title`] || c.title, text: s?.[`home_biz${i + 1}_lede`] || c.text, cta: s?.[`home_biz${i + 1}_cta`] || c.cta })),
    solutions: (s) => SOLUTIONS.map((c, i) => ({ ...c, tagline: s?.[`home_sol${i + 1}_tagline`] || c.tagline, title: s?.[`home_sol${i + 1}_title`] || c.title, text: s?.[`home_sol${i + 1}_text`] || c.text })),
    imprints: (s) => IMPRINTS.map(({ slot, ...c }) => ({ ...c, title: s?.[`home_imprint_${c.id}_name`] || c.title, link: s?.[`home_imprint_${c.id}_link`] || c.link, image: s?.[slot] || c.image })),
    sections: () => [],
};
const usable = { stats: (x) => x.value || x.label, biz: (x) => x.title, solutions: (x) => x.title, imprints: (x) => x.title, sections: (x) => x.id && (x.heading || x.text || x.image) };

/** The cards to show. bundle: the server's answer ({stats: [...] | null, …}). */
export const cardsOf = (kind, bundle, site) => {
    const saved = bundle?.[kind];
    return (Array.isArray(saved) ? saved : defaultsFor[kind](site)).filter((x) => x && x.enabled !== false && usable[kind](x));
};

/** A page on this site or an https:// address; anything else (javascript:, //evil) is no link. */
export const safeLink = (v) => { const s = String(v || "").trim(); return /^\/(?![/\\])[^\s\\]*$/.test(s) || /^https:\/\/[^\s"'<>\\]+$/i.test(s) ? s : ""; };

// ------------------------------------------------------------- main hero ---
export const HERO_MIN = 380, HERO_MAX = 720, HERO_DEFAULT = 460;
/** Its height on computers, from Admin's slider. */
export const heroHeight = (site) => { const n = Math.round(Number(site?.home_hero_height)); return Number.isFinite(n) && n > 0 ? Math.min(HERO_MAX, Math.max(HERO_MIN, n)) : HERO_DEFAULT; };
/** The photo has room for its second message only when tall. */
export const heroHasRoom = (site) => heroHeight(site) >= 640;

// ------------------------------------------------- sections the team adds ---
export const customKey = (id) => `custom:${id}`;
export const isCustom = (key) => String(key).startsWith("custom:");
export const LAYOUTS = [["right", "Picture on the right"], ["left", "Picture on the left"], ["centre", "Centred text, no picture"], ["cover", "Text over a full-width picture"]];
export const GROUNDS = [["white", "White"], ["grey", "Light grey"], ["cream", "Cream"], ["navy", "Navy"]];
