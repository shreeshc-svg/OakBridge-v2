/* Buying without an account, from the cart to the payment window. Run: yarn test:hydration */
import { beforeEach, expect, jest, test } from "@jest/globals";
const _u = require("util"); window.TextEncoder = _u.TextEncoder; window.TextDecoder = _u.TextDecoder; const _w = require("stream/web"); window.ReadableStream = _w.ReadableStream; window.WritableStream = _w.WritableStream; window.TransformStream = _w.TransformStream; window.MessageChannel = undefined;
let sent, root, paid;
const wait = (ms = 80) => new Promise((r) => setTimeout(r, ms));
const q = (id) => document.querySelector(`[data-testid="${id}"]`);
const type = (el, v) => { Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set.call(el, v); el.dispatchEvent(new window.Event("input", { bubbles: true })); };
const BOOK = { book_id: "b1", title: "Practical Guide to Digital Personal Data Protection Act, 2023 – Law and Compliance", author: "Puneet Bhasin", price: 716, quantity: 1, cover_image: "/c.jpg" };
const open = async (path) => {
    jest.resetModules();
    jest.doMock("../lib/runtime", () => ({ isPrerender: () => false }));
    jest.doMock("../lib/razorpay", () => ({ loadRazorpay: async () => true }));
    const lib = require("../lib/api");
    lib.api.defaults.adapter = async (c) => {
        const u = String(c.url); if (c.method === "post") sent.push([u, c.data ? JSON.parse(c.data) : null, c.headers.Authorization]);
        const data = /payments\/create-order/.test(u) ? { rzp_order_id: "r1", amount: 64400, currency: "INR", key_id: "k", order_number: "OAK-1" } : /payments\/verify/.test(u) ? { ok: true }
            : /\/orders/.test(u) ? { id: "long-id", order_number: "OAK-1", full_name: "Asha Rao", email: "asha@x.in", items: [BOOK], subtotal: 716, shipping: 0, tax: 0, total: 716, address_line1: "1", city: "Delhi", state: "Delhi", pincode: "110001", phone: "98" }
            : /books/.test(u) ? [] : /settings/.test(u) ? { tax_percent: 0, free_ship_threshold: 0 } : {};
        return { data, status: 200, statusText: "OK", headers: {}, config: c };
    };
    const React = require("react"), R = require("react-router-dom"), { AuthProvider } = require("../context/AuthContext"), { CartProvider } = require("../context/CartContext");
    const h = React.createElement, page = (p) => h(require("../pages/" + p).default);
    if (root) root.unmount();
    document.body.innerHTML = '<div id="root"></div>';
    root = require("react-dom/client").createRoot(document.getElementById("root"));
    root.render(h(R.MemoryRouter, { initialEntries: [path] }, h(AuthProvider, null, h(CartProvider, null, h(R.Routes, null,
        h(R.Route, { path: "/cart", element: page("Cart") }), h(R.Route, { path: "/checkout", element: page("Checkout") }), h(R.Route, { path: "/order-confirmation/:id", element: page("OrderConfirmation") }),
        h(R.Route, { path: "/payment-failed/:id", element: page("PaymentFailed") }), h(R.Route, { path: "*", element: h("p", { "data-testid": "elsewhere" }, "elsewhere") }))))));
    for (let i = 0; i < 80 && !document.querySelector("[data-testid]"); i++) await wait(50);
    await wait(200);
};
const fill = async () => { for (const [k, v] of Object.entries({ "full-name": "Asha Rao", email: "asha@x.in", phone: "9811112222", "address-line1": "1 Road", city: "Delhi", state: "Delhi", pincode: "110001" })) type(q(`checkout-${k}`), v); q("checkout-consent").click(); await wait(); };
const pay = async () => { q("place-order-button").closest("form").dispatchEvent(new window.Event("submit", { bubbles: true, cancelable: true })); await wait(300); };
beforeEach(() => {
    window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} }); window.scrollTo = () => {};
    window.localStorage.clear(); window.sessionStorage.clear(); sent = []; paid = null;
    window.localStorage.setItem("oakbridge_cart_v1", JSON.stringify([BOOK])); window.localStorage.setItem("oakbridge_cart", JSON.stringify([BOOK]));
    window.Razorpay = function Rzp(o) { paid = o; this.fail = null; this.on = (e, fn) => { o.fail = fn; }; this.open = () => {}; };
});

test("cart → checkout → paid, never asked to sign in", async () => {
    await open("/cart");
    expect(q("cart-row-b1")).not.toBeNull();
    q("cart-page-checkout-button").click(); await wait(250);
    expect(q("checkout-page")).not.toBeNull(); expect(q("checkout-guest").textContent).toContain("No account needed");
    expect(document.body.textContent).not.toMatch(/4111|test (card|transactions)/i);
    await fill(); await pay();
    const order = sent.find((x) => /\/orders$/.test(x[0]));
    expect(order[1].email).toBe("asha@x.in"); expect(order[1].consent_terms).toBe(true); expect(order[2]).toBeUndefined();
    await paid.handler({ razorpay_order_id: "r1", razorpay_payment_id: "p", razorpay_signature: "s" }); await wait(300);
    expect(q("order-number").textContent).toContain("OAK-1"); expect(q("guest-order-note")).not.toBeNull();
    expect(window.sessionStorage.getItem("oakbridge_checkout")).toBeNull();
}, 60000);

test("a failed payment keeps the address for the retry", async () => {
    await open("/checkout"); await fill(); await pay();
    paid.fail({ error: { description: "declined" } }); await wait(300);
    q("retry-payment-link").click(); await wait(250);
    expect(q("checkout-address-line1").value).toBe("1 Road"); expect(q("checkout-email").value).toBe("asha@x.in");
}, 60000);
