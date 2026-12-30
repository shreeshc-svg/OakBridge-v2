/* eslint-disable */
/*
 * Does a saved page survive being opened? Run: yarn test:hydration
 *
 * Each page is rendered as the build does (prerender on, data loaded), then its
 * HTML + snapshot are opened as a visitor's browser does. If React finds a
 * difference it throws the page away and draws it again: the flicker (#418).
 * A pattern check over the source passed /events while the live page still
 * failed (29 Dec 2026), so this one really renders. lib/boot.js has the why.
 */
import { beforeAll, expect, jest, test } from "@jest/globals";
const _u = require("util"); window.TextEncoder = _u.TextEncoder; window.TextDecoder = _u.TextDecoder; const _w = require("stream/web"); window.ReadableStream = _w.ReadableStream; window.WritableStream = _w.WritableStream; window.TransformStream = _w.TransformStream; window.MessageChannel = undefined;
const items = [1, 2, 3].map((n) => ({ id: "i" + n, title: "Item " + n, name: "Name " + n, body: "Body", text: "T", enabled: true, image: "/x.jpg", slug: "s" + n, date: "2026-01-0" + n, kind: "photo", thumb: "/t.jpg", caption: "Cap " + n, url: "https://a.b/" + n, quote: "q", location: "Delhi", description: "D", price: "10", cover: "/c.jpg", photo: "/p.jpg", role: "R" }));
const book = (n) => ({ id: "b" + n, title: "Book " + n, author: "A", price: 100 * n, original_price: 200 * n, stock: 5, category: "law", cover_image: "/c.jpg", ebook_url: "https://ebooks.oakbridge.in/book/" + n, ebook_price: 90 * n, enabled: true, publication_year: 2026, product_type: "book", isbn: "97", description: "d" });
const reply = (u) => {
    if (/highlights/.test(u)) return { items };
    if (/site-content/.test(u)) return { eb_headline: "Live headline", wwd_title: "Live title", gifting_page: { title: "Live gifting" }, careers_title: "Live careers", ds_title: "Live DS", media_title: "Live media", events_title: "Live events" };
    if (/legal/.test(u)) return { slug: "terms", title: "Terms & Conditions", body: "<p>Hello</p>", content: "Hello", updated_at: "2026-12-01T00:00:00Z", sections: [] };
    if (/home-bundle/.test(u)) return { bundle: { stats: [{ id: "a", value: "530+", label: "Titles in print" }], biz: null, solutions: [], imprints: null, sections: [{ id: "s1", heading: "A *new* section", text: "Hello", layout: "right", image: "/x.jpg", button_label: "Go", button_link: "/books" }] } };
    if (/collection/.test(u)) return { items };
    if (/hampers\/|gifting\//.test(u)) return { ...book(1), product_type: "hamper", hamper_items: [], hamper_copy: {} };
    if (/hampers/.test(u)) return [{ ...book(1), product_type: "hamper", hamper_items: [] }];
    if (/categories/.test(u)) return [{ id: "law", name: "Law", book_count: 3 }];
    if (/authors|reading-lists/.test(u)) return items;
    if (/workshops\/current/.test(u)) return { workshop: { title: "DPDP Readiness Lab", date: "2027-02-05", time_text: "4 PM", venue: "Club, New Delhi", state: "open", tier: { name: "Early Bird", price: 4500 }, ladder: [{ price: 7500 }], trainers: [{ name: "A Rao", role: "Advocate" }], benefits: [], agenda: [], faqs: [] } };
    if (/whats-new/.test(u)) return { heading: "What's new", items: [{ id: "n1", title: "News", link: "/books", cta_label: "See" }] };
    if (/pod/.test(u)) return { show_new: true, explore_strip: true, holidays: [] };
    if (/books/.test(u)) return [book(1), book(2), book(3)];
    if (/settings/.test(u)) return { hidden_sections: [] };
    return { items: [] };
};
const PAGES = [["Events", "/events"], ["Ebooks", "/ebooks"], ["Gifting", "/gifting"], ["Careers", "/careers"], ["DigitalSolutions", "/digital-solutions"], ["Verticals", "/what-we-do"], ["MediaGallery", "/media"], ["LegalPage", "/terms"], ["Solutions", "/solutions"], ["Submissions", "/submissions"], ["Catalog", "/books"], ["Home", "/"], ["About", "/about"], ["Authors", "/authors"], ["Contact", "/contact"], ["ReadingLists", "/reading-lists"], ["Catalogues", "/catalogues"]];
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
function load(pre, Page) {
    jest.resetModules();
    jest.doMock("@/lib/runtime", () => ({ isPrerender: () => pre }));
    jest.doMock("../lib/runtime", () => ({ isPrerender: () => pre }));
    const axios = require("axios"); const ax = axios.default || axios;
    const adapter = async (c) => ({ data: reply(String(c.url)), status: 200, statusText: "OK", headers: {}, config: c });
    ax.defaults.adapter = adapter;
    const lib = require("../lib/api"); if (lib.api) lib.api.defaults.adapter = adapter;
    const React = require("react"); const { MemoryRouter } = require("react-router-dom"); const { AuthProvider } = require("../context/AuthContext"); const { CartProvider } = require("../context/CartContext");
    const P = require("../pages/" + Page[0]).default;
    return { React, el: React.createElement(MemoryRouter, { initialEntries: [Page[1]] }, React.createElement(AuthProvider, null, React.createElement(CartProvider, null, React.createElement(P, { slug: "terms" })))), dom: require("react-dom/client") };
}
beforeAll(() => {
    const none = () => {}; const Watcher = function Watcher() { return { observe: none, disconnect: none, unobserve: none }; };
    window.IntersectionObserver = Watcher;
    window.ResizeObserver = Watcher;
    window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} }); window.scrollTo = () => {}; window.Element.prototype.scrollTo = () => {}; window.Element.prototype.scrollIntoView = () => {};
});
test.each(PAGES)("%s", async (...Page) => {
    document.head.innerHTML = ""; document.body.innerHTML = '<div id="root"></div>'; delete window.__BOOT_DATA__;
    let m = load(true, Page); let root = m.dom.createRoot(document.getElementById("root")); root.render(m.el); await wait(500);
    const tw = document.createTreeWalker(document.getElementById("root"), 4); const prs = []; let n; while ((n = tw.nextNode())) if (n.nextSibling && n.nextSibling.nodeType === 3) prs.push(n); prs.forEach((x) => x.parentNode.insertBefore(document.createComment(" "), x.nextSibling));
    const html = document.getElementById("root").innerHTML, boot = JSON.stringify(window.__BOOT_DATA__ || {}), text = document.getElementById("root").textContent;
    root.unmount();
    document.head.innerHTML = ""; document.body.innerHTML = `<div id="root">${html}</div>`; const s = document.createElement("script"); s.id = "__BOOT__"; s.type = "application/json"; s.textContent = boot; document.body.appendChild(s);
    m = load(false, Page); const errs = []; const el = document.getElementById("root"); let lost = 0; const len = text.length;
    const mo = new MutationObserver(() => { if (el.textContent.length < len * 0.9) lost++; }); mo.observe(el, { childList: true, subtree: true });
    root = m.dom.hydrateRoot(el, m.el, { onRecoverableError: (e) => errs.push(String(e.message).slice(0, 160)), onUncaughtError: (e) => errs.push("UNCAUGHT " + String(e.message).slice(0, 160)) });
    await wait(500); mo.disconnect(); root.unmount();
    expect(errs).toEqual([]); expect(lost).toBe(0);
}, 20000);
