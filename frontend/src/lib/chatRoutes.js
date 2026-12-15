/*
 * Where Asterisk may send people — [[go:/path]] directives in its answers
 * (backend/features.py system prompt). Shared by the chat widget (turns the
 * directive into a "Go to …" button) and Admin → Asterisk chats (shows the
 * same button text instead of the raw directive, and marks a path the widget
 * can't open as broken). backend/chat_insights_core.KNOWN_PATHS must list the
 * same pages: tests/test_chat_insights.py compares them.
 */
// Only these destinations may be auto-navigated to.
export const ROUTES = {
    "/": "Home",
    "/books": "Bookstore",
    "/events": "Events",
    "/academy": "Academy",
    "/digital-solutions": "Digital Solutions",
    "/authors": "Authors",
    "/about": "About",
    "/contact": "Contact",
    "/submissions": "Submissions",
    "/cart": "Cart",
    "/terms": "Terms",
    "/privacy": "Privacy",
    "/shipping-policy": "Shipping Policy",
    "/what-we-do": "What We Do",
};

export function parseGo(reply) {
    const m = (reply || "").match(/\[\[go:(\/[^\]\s]*)\]\]/i);
    if (!m) return { text: reply, go: null };
    const text = reply.replace(m[0], "").trim();
    let path = m[1];
    // allow /books?... variants; otherwise must be an exact known route
    const base = path.split("?")[0];
    const ok = base === "/books" || Object.prototype.hasOwnProperty.call(ROUTES, base);
    return { text, go: ok ? path : null };
}

export const labelFor = (path) => ROUTES[path.split("?")[0]] || "the page";

// Admin view: a saved answer with its directive taken out, as {text, go, broken}.
// broken = the widget would not have offered a button for it.
export function readGo(answer) {
    const m = (answer || "").match(/\[\[go:([^\]]*)\]\]/i);
    if (!m) return { text: answer || "", go: null, broken: false };
    const path = m[1].trim();
    const base = path.split("?")[0];
    const ok = path.startsWith("/") && !/\s/.test(path) && (base === "/books" || Object.prototype.hasOwnProperty.call(ROUTES, base));
    return { text: answer.replace(m[0], "").trim(), go: path, broken: !ok };
}
