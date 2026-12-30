/* The workshop's small tab, used by touch and by mouse. Run: yarn test:hydration */
import { beforeEach, expect, jest, test } from "@jest/globals";
const _u = require("util"); window.TextEncoder = _u.TextEncoder; window.TextDecoder = _u.TextDecoder;
let mouse = false, root;
const wait = (ms = 60) => new Promise((r) => setTimeout(r, ms));
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const tap = async (el, type = "click") => { el.dispatchEvent(new window.MouseEvent(type, { bubbles: true, cancelable: true, detail: 1 })); await wait(); };
const isOpen = () => q("ticket-tab").className.includes("is-open");

beforeEach(async () => {
    window.matchMedia = (m) => ({ matches: mouse && /hover/.test(m), addEventListener() {}, removeEventListener() {} });
    window.localStorage.clear();
    jest.resetModules();
    jest.doMock("../lib/runtime", () => ({ isPrerender: () => false }));   // this test browser looks like the build's
    jest.doMock("../context/CartContext", () => ({ useCart: () => ({ site: {} }) }));
    const lib = require("../lib/api");
    lib.api.defaults.adapter = async (c) => ({ data: { workshop: { title: "DPDP Readiness Lab", date: "2027-02-05", time_text: "4 PM", venue: "Club, New Delhi", state: "open", tier: { name: "Early Bird", price: 4500 }, ladder: [{ price: 7500 }], trainers: [] } }, status: 200, statusText: "OK", headers: {}, config: c });
    const React = require("react"), { MemoryRouter } = require("react-router-dom"), { TicketFollower } = require("../components/academy/WorkshopTicket");
    if (root) root.unmount();
    document.body.innerHTML = '<p id="page">Page</p><div id="root"></div>';
    root = require("react-dom/client").createRoot(document.getElementById("root"));
    root.render(React.createElement(MemoryRouter, { initialEntries: ["/books"] }, React.createElement(TicketFollower)));
    for (let i = 0; i < 60 && !q("ticket-tab"); i++) await wait(50);
}, 30000);

test("touch: a tap opens the card, a tap elsewhere closes it", async () => {
    await tap(q("ticket-tab-face")); expect(isOpen()).toBe(true); expect(q("ticket-popup")).toBeNull();
    expect(q("ticket-tab-book").getAttribute("href")).toBe("/academy/register");
    await tap(q("ticket-tab-book"), "pointerdown"); expect(isOpen()).toBe(true);   // or the link would vanish under the finger
    await tap(document.getElementById("page"), "pointerdown"); expect(isOpen()).toBe(false);
    await tap(q("ticket-tab-face")); await tap(q("ticket-tab-open")); expect(q("ticket-popup")).not.toBeNull(); expect(isOpen()).toBe(false);
});
test("touch: Book my seat goes to the registration page", async () => {
    await tap(q("ticket-tab-face")); await tap(q("ticket-tab-book"));
    expect(q("ticket-tab")).toBeNull();   // the tab stays away from that page
    mouse = true;
});
test("mouse: hover shows the card, so a click opens the ticket", async () => {
    await tap(q("ticket-tab-face")); expect(q("ticket-popup")).not.toBeNull();
});
