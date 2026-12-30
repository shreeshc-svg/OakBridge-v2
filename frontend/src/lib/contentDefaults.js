/**
 * Built-in default copy for every admin-editable site_content text slot.
 *
 * WHY THIS EXISTS: the storefront renders `site.<key> || "<default>"`, so when no
 * override is saved the DB holds nothing and the admin field looked EMPTY even
 * though the live page showed text. The admin now uses these values as
 * placeholders, so an empty field visibly means "using the built-in default"
 * rather than "this section has no content".
 *
 * An empty override deliberately falls back to the default, so clearing a field
 * in the admin restores the text below.
 *
 * Keys mirror the site_content keys. Most were extracted from the page
 * components; a handful whose defaults are JSX fragments are transcribed using
 * the *highlight* convention that renderRich understands.
 */
const CONTENT_DEFAULTS = {
    ebook_enabled: "on",
    ebook_url: "https://ebooks.oakbridge.in/",
    ebook_cta_label: "Interested in e-books?",
    ebook_cta_action: "Read on Oakbridge eReader",
    ebook_cta_blurb: "Read Oakbridge titles on any device — searchable, annotatable and always with you.",
    // Per-title eBook edition. These only ever appear on a book that has an
    // ebook_url of its own, so switching them on shows nothing until titles are
    // linked — and unlinking a title removes it everywhere at once.
    ebook_plp_enabled: "on",
    ebook_plp_label: "eBook",
    ebook_pdp_enabled: "on",
    ebook_pdp_title: "Prefer to read it now?",
    ebook_pdp_body: "This title is available on the Oakbridge eReader.",
    ebook_pdp_button: "Read",
    // The eBook price.
    //
    // Off by default — there is nothing to show until a price list is uploaded,
    // and a switch that does nothing when flipped is worse than one that is
    // plainly off. On tiles the price rides inside the existing eBook link, so
    // turning it on changes no layout; on the product page it adds a line.
    ebook_price_plp_enabled: "off",
    ebook_price_pdp_enabled: "off",
    // Book prices are ex-GST on the eReader; the site grosses them up here so
    // one rate change covers every title at once.
    ebook_gst_percent: "5",
    ebook_price_print_label: "Book",
    ebook_price_ebook_label: "eBook",
    about_body1: "Oakbridge Publishing was founded in 2017 by two veteran publishing professionals with leadership experience at some of the world's most respected publishing companies. The premise was simple — India deserves its own scholarly voice, published from within, for the students, educators and practitioners who live here. We publish across five imprints: Academic, Professional, General, Coffee Table and Curated Works. Every manuscript is shepherded by editors with decades of international publishing experience.",
    about_body2: "We remain a privately-held, independent publisher — which means our editorial choices are made by readers and educators, not shareholders.",
    about_overline: "About Oakbridge",
    about_team_overline: "Our Management Team",
    about_team_title: "The people behind\nthe imprint.",
    about_timeline_overline: "Our Timeline",
    // "Eight" was right when it was written. 2017 to 2026 is nine — a number
    // that goes stale every January, so it is worth a diary note.
    about_timeline_title: "Nine years, many firsts,\none standard.",
    about_title: "A modern press\nfor a *country*\nbeing rewritten.",
    authors_overline: "Our Authors",
    authors_title: "The scholars, teachers\nand storytellers\nbehind our list.",
    // Shown above the book grid on a single author's page. {surname} and {name}
    // are substituted per author, so one string serves all 143 of them.
    authors_works_overline: "Selected Works",
    authors_works_title: "Books by {name}",
    careers_body: "We hire editors, salespeople, designers and technologists who believe publishing is a craft of public service. See our open roles, or send us a general application — we're always glad to meet good people.",
    careers_overline: "Careers",
    careers_title: "Build the house that publishes India.",
    contact_body: "Questions about our books, bulk orders for your school, press inquiries, or manuscripts — reach us through the form below or at the addresses to the right.",
    contact_overline: "Get in Touch",
    contact_title: "We read every letter.",
    // Sets expectations so nobody is left wondering whether their message
    // arrived. Kept free of specific times on purpose — deliberately vague is
    // better than precise and wrong, and a stated hour becomes a promise the
    // day someone answers at 7pm or nobody answers at 9am.
    contact_phone_hours: "Available during office hours",
    contact_reply_time: "We usually reply within 1–2 working days. Anything sent outside office hours is picked up the next working day.",
    // The /ebooks comparison page. `eb_` is the page; `ebook_` above is the
    // eReader integration that appears on every OTHER page. Two prefixes on
    // purpose — they are edited in the same admin screen and would otherwise be
    // impossible to tell apart in a settings dump.
    eb_accent: "read it.",
    eb_body:
        "Every Oakbridge title is set for the page first. A growing number are set for the screen as well — the same text, the same edition, carried differently. Pick whichever suits how you actually read.",
    // The book drawn in the /ebooks illustration. Pick one that genuinely has
    // an eBook edition — it is shown on the eBooks page, and a title with no
    // digital edition would be a quiet lie. Page count drives the reading
    // position and the percentage, so the three cannot contradict each other.
    // Motion on the /ebooks page. Content, not code: a launch week may want the
    // page still, and the rhythm is a taste call somebody should be able to make
    // without a deploy. Seconds; blank or nonsense falls back to the design
    // value rather than to zero, which would freeze every drawing.
    eb_anim_beat: "2.6",
    eb_anim_enabled: "on",
    eb_anim_flight: "5.2",
    eb_portal_enabled: "on",
    // Width of the whole /ebooks artwork block, in px. The portal's distance
    // from it is derived from this, so one number moves both.
    eb_art_width: "672",
    eb_art_author: "Sudhir Mishra",
    eb_art_chapter: "Chapter One",
    eb_art_pages: "231",
    eb_art_title: "Climate Justice",
    eb_cloud_body:
        "Buy the eBook once and your library, your highlights and your place in the book follow you — phone on the commute, laptop at the desk, tablet in chambers.",
    eb_cloud_kicker: "Anywhere you read",
    eb_cloud_tagline: "Oakbridge, now on the cloud.",
    eb_cta_headline: "Every book's own page lists both prices side by side.",
    eb_cta_kicker: "Not sure which?",
    eb_ebook_body: "Opens on the Oakbridge eReader, minutes after you buy it.",
    eb_ebook_title: "eBook",
    eb_eyebrow: "Oakbridge · eBooks",
    eb_headline: "One book.\nTwo ways to",
    eb_print_body: "Shipped to you, and yours afterwards.",
    eb_print_title: "Printed book",
    ds_accent: "books you trust.",
    ds_body: "We're building a new line of digital products on top of Oakbridge's scholarly catalogue — semantic search, research copilots and licensed APIs for law firms, universities and Corporate & Judiciary. Launching soon.",
    ds_eyebrow: "Oakbridge · Digital Solutions",
    ds_features_headline: "Three products.\nOne trusted source.",
    ds_features_kicker: "What's coming",
    ds_headline: "AI-powered research,\nbuilt on the",
    events_cta_body: "Whether you're a delegate, a sponsor seeking a high-impact platform, or a thought leader with something to say — there's a place for you at Oakbridge events.",
    events_cta_overline: "Get involved",
    events_cta_title: "Register, partner\nor speak.",
    events_exp_overline: "The Experience",
    events_exp_title: "Experience law & ideas\nlike never before.",
    events_hero_body: "Vidhi Utsav — a celebration of Law & Literature — and the India Law, AI & Tech Summit on the future of legal innovation. Oakbridge curates the country's most influential gatherings convening judges, jurists, general counsels, scholars and technologists.",
    events_hero_overline: "Oakbridge Events",
    events_hero_title: "Two curated\n*flagship events.*",
    events_summit_overline: "Summit Speakers",
    events_summit_title: "The future of law,\non one stage.",
    events_vidhi_overline: "Vidhi Utsav Speakers",
    events_vidhi_title: "Eminent voices on stage.",
    events_who_body: "Oakbridge events are invitation-rich, deliberately small and built for the people shaping legal practice and policy in India and beyond.",
    events_who_overline: "Who attends",
    events_who_title: "A curated gathering\nof luminaries.",
    footer_blurb: "Oakbridge Publishing crafts scholarly and educational titles for classrooms, libraries and curious readers across India and beyond.",
    footer_copyright: "Oakbridge Publishing Pvt. Ltd. — ISBN Registrar 978-81-XXXX.",
    footer_est: "Est. 2017 · New Delhi",
    footer_news_button: "Subscribe",
    footer_news_placeholder: "your@email.com",
    footer_news_success: "Welcome to the Oakbridge reading list.",
    footer_tagline: "Books that teach.\nIdeas that travel.",
    home_asterisk_overline: "New · AI-enabled",
    home_asterisk_title: "Meet Asterisk, our in-house AI agent.",
    home_asterisk_text: "Checks your order status, finds the right book and answers in seconds — day or night.",
    home_reader_feedback_overline: "Reader feedback",
    home_reader_feedback_title: "What our readers tell us.",
    home_bestsellers_overline: "Bestsellers",
    home_bestsellers_title: "What leaders are reading.",
    home_biz_overline: "Our Businesses",
    home_biz_title: "Four complementary lines of business.",
    home_hero_body: "Oakbridge produces authoritative, reliable and opinion-influencing reference titles, legal commentaries, thematic books across various genres, and thought-leadership curated works for students, professionals and curious minds across the globe.",
    home_hero_cta1_label: "Browse the Bookstore",
    home_hero_cta1_link: "/books",
    home_hero_cta2_label: "What We Do",
    home_hero_cta2_link: "/what-we-do",
    home_hero_overline: "Est. 2017 · A Scholarly Press",
    home_hero_title: "A library for the\n*intellectually* restless.",
    home_manifesto_overline: "Manifesto",
    home_manifesto_text: "\"We believe a *book* is a conversation, not a monument. It should change with its readers — and the country they are inheriting.\"",
    home_manifesto_by: "— The Oakbridge Editorial Charter, 2017",
    home_rlists_overline: "Browse by need",
    home_rlists_title: "Reading lists",
    home_hot_overline: "Hot Off the Press",
    home_hot_title: "New this season.",
    home_imprints_overline: "The Catalogue",
    home_imprints_title: "Five imprints.\nOne scholarly standard.",
    home_solutions_body: "We collaborate with professionals and scholars to curate opinion-building books that empower readers and users to gain a competitive edge.",
    home_solutions_overline: "Solutions",
    home_solutions_title: "We work with the institutions shaping tomorrow.",
    home_stat1_label: "Titles in print",
    home_stat1_value: "230+",
    home_stat2_label: "Students served",
    home_stat2_value: "320K",
    home_stat3_label: "Reach",
    home_stat3_value: "Global",
    home_testimonials_overline: "Testimonials",
    home_testimonials_title: "What readers say.",
    media_body: "Photographs and film from our launches, forums and summits — the people and ideas shaping law, policy and scholarship in India.",
    media_events_title: "Events",
    media_launches_title: "Book Launches",
    media_overline: "Media & Gallery",
    media_presentations_title: "Book Presentations",
    media_title: "Moments from the *Oakbridge* stage.",
    plp_stat1_value: "190+",
    plp_stat1_label: "titles",
    plp_stat2_value: "5",
    plp_stat2_label: "imprints",
    plp_hero_body: "Browse authoritative reference titles, legal commentaries, curated thematic works and scholarly editions from Oakbridge Publishing — all in one place.",
    plp_hero_overline: "The Bookstore",
    plp_hero_title: "A library for the\n*intellectually* curious.",
    solutions_cta_label: "Talk to our institutional team",
    solutions_included_label: "What's included",
    solutions_index_overline: "Institutional Solutions",
    solutions_index_title: "Partners to\neducators, schools\nand institutions.",
    sub_body: "Oakbridge is actively commissioning across Academic, Law, Tax, Business and Reference lists. Share your book idea below and our editorial team will respond within four weeks.",
    sub_lookfor_items: "Original, well-structured scholarship\nClear pedagogical intent and audience\nA sample chapter or complete manuscript\nAuthor credentials & teaching experience",
    sub_lookfor_title: "What we look for",
    sub_overline: "Author Submissions",
    sub_title: "We read every\nmanuscript.",
    wwd_body: "Oakbridge started as a publisher. Today we span four complementary businesses — all anchored by the same authoritative content, authors and editorial standards.",
    wwd_highlight: "centre of gravity.",
    wwd_overline: "What We Do",
    wwd_title: "Four businesses.\nOne scholarly",
};

export default CONTENT_DEFAULTS;
