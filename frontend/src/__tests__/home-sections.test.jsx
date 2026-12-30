/* eslint-disable */
/* Admin → Pages → Homepage, used as a person would, against a pretend server. Run: yarn test:hydration */
import { beforeEach, expect, jest, test } from "@jest/globals";
const _u = require("util"); window.TextEncoder = _u.TextEncoder; window.TextDecoder = _u.TextDecoder; const _w = require("stream/web"); window.ReadableStream = _w.ReadableStream; window.WritableStream = _w.WritableStream; window.TransformStream = _w.TransformStream; window.MessageChannel = undefined;
const LIVE = ["hero_carousel", "asterisk", "hot_off_press", "reading_lists", "stores", "reader_feedback", "bestsellers", "businesses", "gifting_banner", "imprints", "solutions", "manifesto", "testimonials"];
let db, fail, root;
const wait = (ms = 60) => new Promise((r) => setTimeout(r, ms));
const adapter = async (c) => {
    const u = String(c.url), body = c.data ? JSON.parse(c.data) : null, m = c.method;
    const send = (data) => ({ data, status: 200, statusText: "OK", headers: {}, config: c });
    if (fail && fail(m, u)) throw Object.assign(new Error("down"), { response: { status: 500, data: {} } });
    if (m === "get") {
        if (/collections\/deleted/.test(u)) return send({ rows: db.trash.map(({ item, ...r }) => r) });
        if (/home-bundle/.test(u)) return send({ bundle: { stats: db.cols.home_stats || null, biz: null, solutions: null, imprints: null, sections: db.cols.home_custom_sections || null } });
        const k = (u.match(/collections\/([^/?]+)/) || [])[1];
        if (k) return send({ items: db.cols[k] || [], configured: k in db.cols });
        if (/settings/.test(u)) return send(JSON.parse(JSON.stringify(db.settings)));
        if (/site-content/.test(u)) return send({ home_stat1_value: "530+", home_biz_title: "Four *lines* of work" });
        return send(/categories/.test(u) ? [] : {});
    }
    if (m === "put" && /settings/.test(u)) { db.settings[body.key] = body.value; return send({ ok: true }); }
    if (m === "put") {
        const k = u.split("/").pop(), ids = body.items.map((x) => x.id);
        (db.cols[k] || []).filter((x) => !ids.includes(x.id)).forEach((item) => db.trash.push({ id: "t" + db.trash.length, key: k, name: item.name || item.title || item.label || "x", at: "2026-12-30T05:00:00Z", by: "a@b.in", item }));
        db.cols[k] = body.items; return send({ ok: true });
    }
    if (/restore/.test(u)) { const i = db.trash.findIndex((x) => u.includes(`/${x.id}/`)); const [x] = db.trash.splice(i, 1); db.cols[x.key].push(x.item); return send({ ok: true }); }
    return send({});
};
const q = (s) => document.querySelector(s);
const click = async (el) => { if (!el) throw new Error("nothing to click"); el.click(); await wait(); };
const type = async (el, v) => { const P = el.tagName === "TEXTAREA" ? window.HTMLTextAreaElement : window.HTMLInputElement; Object.getOwnPropertyDescriptor(P.prototype, "value").set.call(el, v); el.dispatchEvent(new window.Event("input", { bubbles: true })); await wait(20); };
const rows = () => [...document.querySelectorAll('[data-testid^="home-section-"]')].map((x) => x.dataset.testid.replace("home-section-", ""));
const row = (k) => q(`[data-testid="home-section-${k}"]`);
const button = (el, text) => [...el.querySelectorAll("button")].find((b) => b.textContent.trim() === text);

beforeEach(async () => {
    window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} });
    window.Element.prototype.scrollIntoView = () => {}; window.confirm = () => true;
    fail = null;
    db = { settings: { hidden_sections: ["home.testimonials", "media.gallery"], home_section_order: LIVE }, cols: {}, trash: [] };
    jest.resetModules();
    const lib = require("../lib/api"); lib.api.defaults.adapter = adapter;
    const React = require("react"), { MemoryRouter } = require("react-router-dom"), Page = require("../pages/admin/AdminPages").default;
    if (root) root.unmount();
    document.body.innerHTML = '<div id="root"></div>';
    root = require("react-dom/client").createRoot(q("#root"));
    root.render(React.createElement(MemoryRouter, null, React.createElement(Page)));
    for (let i = 0; i < 100 && !rows().length; i++) await wait(50);   // the first one is slow to start
    await wait(100);
}, 60000);

test("the list matches the page; search finds sections by their words", async () => {
    expect(rows().slice(0, 4)).toEqual(["hero_carousel", "main_hero", "asterisk", "workshop_ticket"]);
    expect(rows().length).toBe(15);
    expect(row("testimonials").querySelector('[role="switch"]').getAttribute("aria-checked")).toBe("false");
    await type(q('[data-testid="home-sections-search"]'), "lines* of work"); expect(rows()).toEqual(["businesses"]);
    await type(q('[data-testid="home-sections-search"]'), "530+"); expect(rows()).toEqual(["main_hero"]);
    await type(q('[data-testid="home-sections-search"]'), "zzz"); expect(rows()).toEqual([]);
    expect(document.body.textContent).toContain("No section contains");
});

test("on/off and moving: other pages' settings are kept, quick clicks all count", async () => {
    await click(row("main_hero").querySelector('[role="switch"]'));
    expect(db.settings.hidden_sections.sort()).toEqual(["home.main_hero", "home.testimonials", "media.gallery"]);
    await click(row("main_hero").querySelector('[role="switch"]'));
    expect(db.settings.hidden_sections).not.toContain("home.main_hero");
    const down = () => row("main_hero").querySelector('[aria-label$=" down"]');
    down().click(); await wait(0); down().click(); await wait(150);
    expect(rows().slice(0, 4)).toEqual(["hero_carousel", "asterisk", "workshop_ticket", "main_hero"]);
    expect(db.settings.home_section_order.slice(0, 4)).toEqual(["hero_carousel", "asterisk", "workshop_ticket", "main_hero"]);
    // The other pages' panel saves the same setting.
    db.settings.hidden_sections = ["home.asterisk", "home.custom:x", "media.gallery"];
    await click(button(q('[data-testid="section-visibility"]'), "Save changes"));
    expect(db.settings.hidden_sections.sort()).toEqual(["home.asterisk", "home.custom:x", "media.gallery"]);
    expect(q('[data-testid="section-visibility"]').textContent).not.toContain("Manifesto");
    expect(db.settings.home_section_order[3]).toBe("main_hero");
});

test("add, fill in, copy, delete and restore a section", async () => {
    await click(q('[data-testid="home-sections-add"]')); await wait(120);
    const k = rows()[15];
    expect(k).toMatch(/^custom:/);
    expect(db.settings.hidden_sections).toContain(`home.${k}`);
    await type(row(k).querySelectorAll("textarea")[0], "Read the *Act*");
    await click(q('[data-testid="custom-section-save"]'));
    expect(db.cols.home_custom_sections[0].heading).toBe("Read the *Act*");
    expect(row(k).textContent).toContain("Read the Act");
    await click(row(k).querySelector('[role="switch"]'));
    expect(db.settings.hidden_sections).not.toContain(`home.${k}`);
    await click(row(k).querySelector('[aria-label^="Copy"]')); await wait(120);
    expect(db.cols.home_custom_sections.length).toBe(2);
    expect(rows()[15]).toBe(k); expect(row(rows()[16]).textContent).toContain("(copy)");
    await click(row(k).querySelector('[aria-label^="Delete"]')); await wait(120);
    expect(rows()).not.toContain(k);
    expect(row("asterisk").querySelector('[aria-label^="Delete"]')).toBeNull();
    await click(button(q('[data-testid="home-deleted"]'), "Recently deleted"));
    await click(button(q('[data-testid="home-deleted"]'), "Restore")); await wait(120);
    expect(rows()).toContain(k);
    expect(row(k).querySelector('[role="switch"]').getAttribute("aria-checked")).toBe("false");
});

test("the numbers: start from today's, add and remove, restore", async () => {
    await click(button(row("main_hero"), "Edit"));
    const vals = () => [...row("main_hero").querySelectorAll("input")].map((x) => x.value);
    const saveList = () => button(button(row("main_hero"), "Add a number").parentElement, "Save");
    expect(vals()).toContain("530+");
    const list = [...row("main_hero").querySelectorAll('[aria-label="Remove"]')]; expect(list.length).toBe(3);
    await click(list[2]); expect(row("main_hero").textContent).toContain("Not saved yet");
    await click(saveList());
    expect(db.cols.home_stats.map((x) => x.value)).toEqual(["530+", "320K"]);
    await click([...row("main_hero").querySelectorAll('[aria-label="Remove"]')][1]); await click(saveList());
    await click(button(q('[data-testid="home-deleted"]'), "Recently deleted")); await click(button(q('[data-testid="home-deleted"]'), "Restore")); await wait(150);
    expect(db.cols.home_stats.map((x) => x.value)).toEqual(["530+", "320K"]);
    expect(vals()).toContain("320K");
});

test("a failed save shows what is really saved; a list that won't load can't be saved over", async () => {
    fail = (m, u) => m === "put" && /settings/.test(u);
    await click(row("asterisk").querySelector('[aria-label$=" up"]')); await wait(150);
    expect(rows()[1]).toBe("main_hero");
    fail = (m, u) => m === "get" && /home_testimonials/.test(u);
    await click(button(row("testimonials"), "Edit"));
    expect(row("testimonials").textContent).toContain("Could not load this list");
});
