import React, { useState, useRef, useEffect, useLayoutEffect } from "react";
import { useNavigate, useLocation, Link } from "react-router-dom";
import { X, Send, ArrowRight, ThumbsUp, ThumbsDown, Sparkles, Package, Search, PenLine, CalendarDays } from "lucide-react";
import { sendChat, sendChatFeedback } from "../lib/api";
import { parseGo, labelFor } from "../lib/chatRoutes";
import { isPrerender } from "../lib/runtime";
import Aster from "./Aster";

/*
 * Wording (Dec 2026): Asterisk is Oakbridge's IN-HOUSE AI AGENT — we built the
 * agent (its instructions, order lookup, navigation, link checks, chat
 * analysis); the language model underneath is an outside provider's. So "built
 * in-house", never "our own AI model" or "trained in-house" — that would be a
 * claim we can't stand behind.
 */
const GREETING =
    "Hi! I'm Asterisk — Oakbridge's AI agent, built in-house. I can check where your order is, help you find the right book, and answer questions about shipping, returns, publishing and events. Ask me anything, any time.";
// Welcome tiles: the four things people come to Asterisk for most.
const TILES = [
    [Package, "Track my order", "Where is my order?"],
    [Search, "Find a book", "Help me find the right book"],
    [PenLine, "Publish with us", "I want my work to be published"],
    [CalendarDays, "Events", "Tell me about your upcoming events"],
];
const SUGGESTIONS = [
    "What are your shipping charges?",
    "What's your return policy?",
];
const orderGreeting = (ref) =>
    `Hi! I'm Asterisk, Oakbridge's AI assistant. I can see your order ${ref} — ask me where it is, when it'll arrive, or anything else about it.`;

/* One id per browser tab (Dec 2026): the conversation is saved under it
   (masked, kept a year — backend/chat_log.py), and 👍/👎 point back at it. */
function sessionId() {
    try {
        let v = sessionStorage.getItem("asterisk_sid");
        if (!v) {
            v = (window.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(36).slice(2)}`).replace(/[^A-Za-z0-9_-]/g, "");
            sessionStorage.setItem("asterisk_sid", v);
        }
        return v;
    } catch { return null; }
}

/* An order opened from the "Ask Asterisk about this order" button in our
   emails: ?asterisk=1&order=OAK-…&ot=<token>. Kept for this tab only. */
function readOrderLink() {
    try {
        const p = new URLSearchParams(window.location.search);
        if (p.get("asterisk") === "1") {
            const v = { ref: (p.get("order") || "").slice(0, 40), token: (p.get("ot") || "").slice(0, 64) };
            if (v.ref && v.token) sessionStorage.setItem("asterisk_order", JSON.stringify(v));
            return { open: true, order: v.ref && v.token ? v : null, fromLink: true };
        }
        const saved = JSON.parse(sessionStorage.getItem("asterisk_order") || "null");
        return { open: false, order: saved, fromLink: false };
    } catch { return { open: false, order: null, fromLink: false }; }
}

// Where Asterisk may send people: lib/chatRoutes.js (shared with Admin → Asterisk chats).

/*
 * SMART NUDGE (Oct 2026, replaces the homepage-only greeting).
 *
 * Plenty of people never notice a floating chat button, so Asterisk speaks up
 * ONCE per visit with a card that fits the page they are on — a book page
 * gets "Which edition is this?", the cart gets "Need help checking out?" —
 * and 2–3 questions they can tap instead of typing. Rules:
 *   - at most once per visit (sessionStorage), and never again once the
 *     visitor closes a card or opens the chat (localStorage "done");
 *   - not before the page has settled (NUDGE_DELAY), never in the prerender;
 *   - never on top of a buy button: it waits while Add to Cart / Buy Now /
 *     checkout is in the corner it would cover, and hides if one scrolls there.
 * Nothing here is a cookie or tracks anyone: two flags on this device.
 */
const NUDGE_KEY = "oakbridge_oaky_nudges";
const NUDGE_SESSION = "oakbridge_asterisk_nudged";
const NUDGE_DELAY = { book: 12000, cart: 6000, default: 8000 };

const pageTitle = () => (document.title || "").split(" · ")[0].split(" | ")[0].trim().slice(0, 90);

function nudgeFor(pathname) {
    if (/^\/books\/[^/]+$/.test(pathname)) {
        const t = pageTitle();
        const about = t ? `About “${t}”: ` : "";
        return { kind: "book", title: "Questions about this book?", short: "Questions about this book?",
            chips: [["Which edition is this?", `${about}which edition is this, and what's new in it?`],
                ["When will it reach me?", "How long does delivery take, and what does shipping cost?"],
                ["Bulk / institutional order", `${about}I'd like to order several copies for an institution.`]] };
    }
    if (pathname === "/cart" || pathname === "/checkout") {
        return { kind: "cart", title: "Need help before you check out?", short: "Help with checkout?",
            chips: [["Shipping charges", "What are your shipping charges?"], ["Delivery time", "How long does delivery take?"],
                ["Payment options", "Which payment methods can I use?"]] };
    }
    if (pathname === "/books" || pathname === "/ebooks") {
        return { kind: "browse", title: "Can't find the right book?", short: "Can't find a book?",
            chips: [["Help me find a book", "Help me find a book"], ["New releases", "Show me your new releases"],
                ["Books for UPSC", "Which books do you have for UPSC preparation?"]] };
    }
    if (pathname === "/") {
        return { kind: "home", title: "Hi, I'm Asterisk — how can I help?", short: "Hi, I'm Asterisk",
            chips: [["Take me to the bookstore", "Take me to the bookstore"], ["Shipping charges", "What are your shipping charges?"],
                ["Return policy", "What's your return policy?"]] };
    }
    return null;
}

// Buttons the launcher and the card must never sit on top of.
const BUY_BUTTONS = [
    '[data-testid="add-to-cart-main-button"]', '[data-testid="buy-now-button"]', '[data-testid="preorder-button"]',
    '[data-testid="cart-checkout-button"]', '[data-testid="cart-page-checkout-button"]', '[data-testid="place-order-button"]',
    '[data-testid^="add-to-cart-"]', '[data-testid^="preorder-"]',
].join(",");
const overlaps = (a, b) => a && b && a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top;
const boxCoversBuyButton = (box) => {
    for (const b of document.querySelectorAll(BUY_BUTTONS)) {
        if (overlaps(box, b.getBoundingClientRect())) return true;
    }
    return false;
};
const coversBuyButton = (el, pad = 8) => {
    if (!el) return false;
    const r = el.getBoundingClientRect();
    return boxCoversBuyButton({ left: r.left - pad, right: r.right + pad, top: r.top - pad, bottom: r.bottom + pad });
};
// Where the card WILL sit: to the left of the launcher (so it never covers
// the back-to-top button stacked above it), up to 18rem wide, ~10rem tall.
const nudgeZoneCoversBuy = (launcher) => {
    if (!launcher) return false;
    const r = launcher.getBoundingClientRect();
    return boxCoversBuyButton({ left: r.left - 300, right: r.right + 8, top: r.bottom - 170, bottom: r.bottom + 8 });
};

const readNudges = () => {
    try {
        const v = JSON.parse(localStorage.getItem(NUDGE_KEY) || "{}");
        let session = false;
        try { session = sessionStorage.getItem(NUDGE_SESSION) === "1"; } catch { /* private mode */ }
        return { count: Number(v.count) || 0, done: Boolean(v.done), session };
    } catch {
        return { count: 0, done: false, session: false };
    }
};
const markShownThisVisit = () => {
    try { sessionStorage.setItem(NUDGE_SESSION, "1"); } catch { /* private mode */ }
};
const writeNudges = (v) => {
    try {
        localStorage.setItem(NUDGE_KEY, JSON.stringify({ count: v.count || 0, done: Boolean(v.done) }));
    } catch {
        /* private mode — the nudge simply shows again next time */
    }
};

export default function ChatWidget() {
    const nav = useNavigate();
    const loc = useLocation();
    const [open, setOpen] = useState(false);
    const [nudge, setNudge] = useState(null);      // the smart-nudge card for this page, or null
    const [yieldBtn, setYieldBtn] = useState(false); // launcher steps aside from a buy button
    const [msgs, setMsgs] = useState([{ role: "assistant", content: GREETING }]);
    const [input, setInput] = useState("");
    const [busy, setBusy] = useState(false);
    const [order, setOrder] = useState(null);       // {ref, token} from an order email link
    const [source, setSource] = useState("");
    const endRef = useRef(null);
    const sendRef = useRef(null);   // the latest send(), for the "asterisk:open" event
    const inputRef = useRef(null);
    const panelRef = useRef(null);
    const launcherRef = useRef(null);
    /*
     * Fitting the VISIBLE screen on every device (Dec 2026).
     *
     * The chat used to be one floating box pinned to the bottom of the layout
     * viewport. iOS / iPadOS Safari — and Chrome on Android since 2022 — don't
     * shrink the layout viewport when the on-screen keyboard opens, so the
     * typing box went under the keyboard and the header rode up over the page
     * (seen live on an iPhone, 16 Dec 2026). window.visualViewport is the part
     * of the page actually on screen; everything below follows it while the
     * keyboard, a split-screen or a rotation changes it.
     *
     *   sheet  phones, and any screen under 520 px tall (a phone on its side):
     *          full screen, exactly the visible height.
     *   card   tablets and desktops: the floating card, lifted above the
     *          keyboard when there is one and never taller than what's visible.
     */
    const [vv, setVv] = useState(null);   // {sheet, h, top, kb, lift} while open; null when closed
    const listRef = useRef(null);
    // Layout effect: measured before the first paint, so a phone never flashes
    // the desktop card for one frame.
    useLayoutEffect(() => {
        if (!open || typeof window === "undefined") return undefined;
        const v = window.visualViewport;
        const update = () => {
            const full = window.innerHeight;
            const h = v ? v.height : full;
            const top = v ? v.offsetTop : 0;
            const sheet = window.matchMedia("(max-width: 767px), (max-height: 520px)").matches;
            // How much of the layout viewport's bottom is hidden (keyboard, toolbar).
            const lift = Math.max(0, Math.round(full - (top + h)));
            setVv({ sheet, h: Math.round(h), top: Math.round(top), kb: lift > 80 || h < full * 0.8, lift });
        };
        update();
        v?.addEventListener("resize", update);
        v?.addEventListener("scroll", update);
        window.addEventListener("resize", update);
        window.addEventListener("orientationchange", update);
        /*
         * Full-screen sheet: the page behind must not move. overflow:hidden on
         * <body> is not enough on iOS (Safari or Chrome — both WebKit): a drag
         * that reaches the end of the message list carries on and pans the page,
         * and the keyboard scrolls it "to make room". So the page is pinned
         * where it was (position: fixed at -scrollY, put back on close), and a
         * drag is only allowed to move the message list — never past its ends.
         */
        const lock = window.matchMedia("(max-width: 767px), (max-height: 520px)").matches;
        const body = document.body;
        const y = window.scrollY;
        const saved = { position: body.style.position, top: body.style.top, width: body.style.width, overflow: body.style.overflow };
        let startY = 0;
        let startX = 0;
        const onStart = (e) => { startY = e.touches?.[0]?.clientY ?? 0; startX = e.touches?.[0]?.clientX ?? 0; };
        const onMove = (e) => {
            const dy = (e.touches?.[0]?.clientY ?? 0) - startY;
            const dx = (e.touches?.[0]?.clientX ?? 0) - startX;
            // A sideways swipe on a row that scrolls sideways (the header chips) is fine.
            if (Math.abs(dx) > Math.abs(dy) && e.target.closest?.("[data-scroll-x]")) return;
            const list = listRef.current;
            if (!list || !list.contains(e.target)) { e.preventDefault(); return; }   // header, input, backdrop: nothing to scroll
            const atTop = list.scrollTop <= 0;
            const atEnd = Math.ceil(list.scrollTop + list.clientHeight) >= list.scrollHeight;
            if ((dy > 0 && atTop) || (dy < 0 && atEnd) || list.scrollHeight <= list.clientHeight) e.preventDefault();
        };
        if (lock) {
            Object.assign(body.style, { position: "fixed", top: `-${y}px`, width: "100%", overflow: "hidden" });
            document.addEventListener("touchstart", onStart, { passive: true });
            document.addEventListener("touchmove", onMove, { passive: false });
        }
        return () => {
            v?.removeEventListener("resize", update);
            v?.removeEventListener("scroll", update);
            window.removeEventListener("resize", update);
            window.removeEventListener("orientationchange", update);
            if (lock) {
                Object.assign(body.style, saved);
                window.scrollTo(0, y);
                document.removeEventListener("touchstart", onStart);
                document.removeEventListener("touchmove", onMove);
            }
            setVv(null);
        };
    }, [open]);
    // Card (tablet / desktop): 6rem above the bottom edge of what's visible,
    // no taller than the visible height minus room for the header bar.
    const cardStyle = vv && !vv.sheet
        ? { bottom: vv.lift + 96, maxHeight: Math.min(600, Math.max(260, vv.h - 120)) }
        : undefined;

    // Keyboard opening or closing: keep the newest message in view (list only).
    const kbUp = vv?.kb;
    useEffect(() => {
        const el = listRef.current;
        if (el && kbUp !== undefined) el.scrollTop = el.scrollHeight;
    }, [kbUp]);

    // The phone sheet: an opaque layer over the whole page holding the chat.
    const wrapSheet = (panel) => (vv?.sheet
        ? <div ref={panelRef} data-testid="chat-sheet" className="fixed inset-0 z-[60] bg-[#F5F7FA]">{panel}</div>
        : panel);

    // "Ask AI" label beside the launcher (desktop) until the chat has been
    // opened once. After mount only: it depends on this browser's storage, and
    // the prerendered HTML must match the first client render (#418).
    const [label, setLabel] = useState(false);
    useEffect(() => {
        if (isPrerender()) return undefined;
        let seen = false;
        try { seen = localStorage.getItem("asterisk_opened") === "1"; } catch { /* private mode */ }
        if (seen) return undefined;
        const t = setTimeout(() => setLabel(true), 2500);
        return () => clearTimeout(t);
    }, []);
    useEffect(() => {
        if (!open) return;
        setLabel(false);
        try { localStorage.setItem("asterisk_opened", "1"); } catch { /* private mode */ }
    }, [open]);
    const nudgeRef = useRef(null);

    // The page-aware nudge: once per visit, after the page has settled.
    useEffect(() => {
        setNudge(null);
        const cfg = nudgeFor(loc.pathname);
        if (!cfg) return;
        // Never during the build: the prerender waits long enough for the
        // timer, which baked the bubble into index.html while every real
        // visitor's first render has no bubble — a hydration mismatch (#418)
        // that made React rebuild the whole homepage. See lib/boot.js.
        if (isPrerender()) return;
        const v = readNudges();
        if (v.done || v.session) return;
        let t;
        const tryShow = () => {
            // Wait while a buy button is in the launcher's corner; try again shortly.
            if (nudgeZoneCoversBuy(launcherRef.current)) {
                t = setTimeout(tryShow, 4000);
                return;
            }
            markShownThisVisit();
            writeNudges({ ...v, count: v.count + 1 });
            setNudge(cfg);
        };
        t = setTimeout(tryShow, NUDGE_DELAY[cfg.kind] || NUDGE_DELAY.default);
        return () => clearTimeout(t);
    }, [loc.pathname]);

    // Opened from an order email (?asterisk=1&order=…&ot=…) or from an "Ask
    // Asterisk" button anywhere on the site (window "asterisk:open" event).
    useEffect(() => {
        if (isPrerender()) return undefined;
        const link = readOrderLink();
        if (link.order) setOrder(link.order);
        if (link.open) {
            setSource("order-email");
            if (link.order) setMsgs([{ role: "assistant", content: orderGreeting(link.order.ref) }]);
            setOpen(true);
            // Take the token out of the address bar (it shouldn't be shared or bookmarked).
            const url = new URL(window.location.href);
            ["asterisk", "order", "ot"].forEach((k) => url.searchParams.delete(k));
            window.history.replaceState(window.history.state, "", url.pathname + (url.search || "") + url.hash);
        }
        const onOpen = (e) => {
            setSource((e.detail && e.detail.source) || "button");
            setOpen(true);
            if (e.detail && e.detail.prompt) setTimeout(() => sendRef.current && sendRef.current(e.detail.prompt), 50);
        };
        window.addEventListener("asterisk:open", onOpen);
        return () => window.removeEventListener("asterisk:open", onOpen);
    }, []);

    // Opening the chat means the nudge did its job — never show it again.
    useEffect(() => {
        if (open && nudge) {
            setNudge(null);
            writeNudges({ ...readNudges(), done: true });
        }
    }, [open, nudge]);

    // Never cover a buy button: while one passes under the launcher (or the
    // card) as the page scrolls, the launcher fades out of the way and the
    // card closes for this visit. Checked once per frame at most.
    useEffect(() => {
        if (isPrerender()) return undefined;
        let raf = 0;
        const check = () => {
            raf = 0;
            setYieldBtn(!open && coversBuyButton(launcherRef.current));
            if (nudgeRef.current && coversBuyButton(nudgeRef.current)) setNudge(null);
        };
        const onScroll = () => { if (!raf) raf = requestAnimationFrame(check); };
        window.addEventListener("scroll", onScroll, { passive: true });
        window.addEventListener("resize", onScroll);
        const t = setTimeout(check, 600);
        return () => {
            window.removeEventListener("scroll", onScroll);
            window.removeEventListener("resize", onScroll);
            if (raf) cancelAnimationFrame(raf);
            clearTimeout(t);
        };
    }, [open, loc.pathname]);

    const closeNudge = () => {
        setNudge(null);
        writeNudges({ ...readNudges(), done: true });
    };
    const askFromNudge = (question) => {
        closeNudge();
        setOpen(true);
        send(question);
    };

    // Close the flyout when the user clicks / taps outside it (but not on the launcher).
    useEffect(() => {
        if (!open) return;
        const onOutside = (e) => {
            if (
                panelRef.current &&
                !panelRef.current.contains(e.target) &&
                launcherRef.current &&
                !launcherRef.current.contains(e.target)
            ) {
                setOpen(false);
            }
        };
        document.addEventListener("pointerdown", onOutside);
        return () => document.removeEventListener("pointerdown", onOutside);
    }, [open]);

    // Newest message into view by scrolling ONLY the message list. Not
    // scrollIntoView: on iOS that also scrolls the page / visual viewport, which
    // moved the whole sheet and slid text under the header (16 Dec 2026).
    useEffect(() => {
        if (!open) return;
        const el = listRef.current;
        if (el) el.scrollTo({ top: el.scrollHeight, behavior: "smooth" });
    }, [msgs, open, busy]);

    // Cursor in the typing box straight away only where there's a real
    // keyboard (mouse / trackpad). On a phone or tablet that would pop the
    // on-screen keyboard over the welcome tiles the moment the chat opens.
    useEffect(() => {
        if (open && window.matchMedia("(pointer: fine)").matches) inputRef.current?.focus();
    }, [open]);

    const send = async (text) => {
        const message = (text ?? input).trim();
        if (!message || busy) return;
        setInput("");
        const nextMsgs = [...msgs, { role: "user", content: message }];
        setMsgs(nextMsgs);
        setBusy(true);
        try {
            const history = nextMsgs
                .slice(1, -1)
                .map((m) => ({ role: m.role, content: m.content }));
            const res = await sendChat(message, history, {
                session_id: sessionId(), source: source || undefined,
                order_ref: order?.ref || undefined, order_token: order?.token || undefined,
            });
            const { text: clean, go } = parseGo(res.reply);
            setMsgs((cur) => [
                ...cur,
                { role: "assistant", content: clean || (go ? `Taking you to ${labelFor(go)}…` : ""), go, turn: res.turn },
            ]);
            if (go) setTimeout(() => nav(go), 600); // widget lives in Layout, so chat stays open
        } catch (err) {
            const detail = err?.response?.data?.detail;
            setMsgs((cur) => [
                ...cur,
                {
                    role: "assistant",
                    content:
                        detail ||
                        "Sorry, I'm having trouble right now. Please email info@oakbridge.in and we'll help.",
                },
            ]);
        } finally {
            setBusy(false);
        }
    };
    sendRef.current = send;
    const vote = (i, v) => {
        const m = msgs[i];
        const sid = sessionId();
        if (m?.turn == null || !sid || m.vote) return;
        setMsgs((cur) => cur.map((x, j) => (j === i ? { ...x, vote: v } : x)));
        sendChatFeedback(sid, m.turn, v).catch(() => {});
    };

    return (
        <>
            {/* Smart nudge: page-aware, once per visit (see nudgeFor above) */}
            {nudge && !open && (
                <div
                    ref={nudgeRef}
                    data-testid="oaky-nudge"
                    role="status"
                    // Beside the launcher, not above it: the back-to-top button
                    // lives in the column above. Narrower on phones (iPhone SE: 320 px).
                    className="asterisk-nudge fixed z-50 bottom-above-tray right-[4.75rem] md:right-[5.5rem] md:bottom-5 w-[min(16rem,calc(100vw-6rem))] md:w-[17rem] bg-white border border-[#E5E7EB] shadow-lg p-3 md:p-4 fade-up rounded-xl"
                >
                    <button
                        onClick={closeNudge}
                        aria-label="Dismiss"
                        className="absolute top-1 right-1 w-9 h-9 flex items-center justify-center text-[#4B5563] hover:text-[#CC0033]"
                    >
                        <X size={14} strokeWidth={1.75} />
                    </button>
                    <div className="overline !text-[9px] !text-[#CC0033]">Asterisk</div>
                    <p className="text-sm text-[#002B5C] mt-1 leading-snug pr-6 font-medium">
                        <span className="md:hidden">{nudge.short}</span>
                        <span className="hidden md:inline">{nudge.title}</span>
                    </p>
                    <div className="mt-2 flex flex-wrap gap-1.5">
                        {nudge.chips.map(([label, q], i) => (
                            <button
                                key={label}
                                type="button"
                                onClick={() => askFromNudge(q)}
                                className={`text-xs text-[#002B5C] border border-[#F59E0B]/60 bg-[#FFF8EB] rounded-full px-2.5 py-1.5 min-h-[32px] hover:bg-[#F59E0B] ${i === 2 ? "hidden md:inline-flex" : "inline-flex"} items-center`}
                            >
                                {label}
                            </button>
                        ))}
                    </div>
                    {/* little pointer toward the launcher (to the right) */}
                    <span className="absolute bottom-5 -right-[7px] w-3 h-3 bg-white border-r border-t border-[#E5E7EB] rotate-45" />
                </div>
            )}

            {/* "Ask AI" label (desktop, until first opened) — not while the nudge card sits there. */}
            {label && !open && !nudge && !yieldBtn && (
                <button type="button" onClick={() => setOpen(true)} data-testid="chat-launcher-label"
                    className="asterisk-label hidden md:inline-flex fixed z-50 bottom-[1.85rem] right-[5.4rem] items-center gap-1.5 bg-white border border-[#E5E7EB] shadow-md rounded-full pl-3 pr-3.5 py-1.5 text-sm text-[#002B5C] hover:border-[#F59E0B]">
                    <Sparkles size={14} className="text-[#F59E0B]" aria-hidden="true" /> Ask AI
                </button>
            )}

            {/* Launcher */}
            <button
                ref={launcherRef}
                onClick={() => setOpen((o) => !o)}
                data-testid="chat-launcher"
                aria-label={open ? "Close chat" : "Open Asterisk, Oakbridge's AI agent"}
                className={`asterisk-launcher ${open ? "is-open" : ""} ${yieldBtn ? "is-yielding" : ""} fixed z-50 bottom-above-tray right-5 md:bottom-5 fixed-stable w-14 h-14 rounded-full bg-[#F59E0B] text-[#002B5C] ring-[3px] ring-[#002B5C] shadow-lg flex items-center justify-center hover:bg-[#E08E00] transition-[background-color,opacity] duration-300`}
            >
                {/* .asterisk-launcher (index.css): breathing amber rings; Aster blinks and turns. */}
                <span className="asterisk-face flex items-center justify-center">
                    {open ? <X size={22} strokeWidth={1.75} /> : <Aster />}
                </span>
                {!open && (
                    <span className="absolute -top-1.5 -right-2 bg-[#002B5C] text-[#F59E0B] text-[9px] font-semibold tracking-wider rounded-full px-1.5 py-0.5 leading-none" aria-hidden="true">AI</span>
                )}
            </button>

            {/* Panel.
                Phone (sheet): an opaque layer over the WHOLE page (nothing behind
                shows through — iOS leaves a strip between the visible area and the
                keyboard for its password/card bar), and inside it the chat, exactly
                the visible part of the screen (vv.top / vv.h). Tablet / desktop
                (card): the floating card, lifted above any keyboard. */}
            {open && wrapSheet(
                <div
                    ref={vv?.sheet ? undefined : panelRef}
                    data-testid="chat-panel"
                    role="dialog"
                    aria-label="Asterisk, Oakbridge's AI agent"
                    style={vv?.sheet ? { top: vv.top, height: vv.h } : cardStyle}
                    className={`asterisk-panel bg-white flex flex-col overflow-hidden ${vv?.sheet
                        ? "absolute inset-x-0 w-full"
                        : "fixed z-[60] bottom-above-tray-2 right-5 md:bottom-24 w-[92vw] max-w-[390px] h-[72vh] max-h-[600px] border border-[#E5E7EB] shadow-2xl rounded-2xl"}`}
                >
                    <div className="bg-[#002B5C] text-white px-4 pt-4 pb-3.5">
                        <div className="flex items-center gap-3">
                            <span className="relative flex-none w-11 h-11 rounded-full bg-[#F59E0B] flex items-center justify-center">
                                <Aster size={30} />
                                <span className="absolute -right-0.5 -bottom-0.5 w-3 h-3 rounded-full bg-[#22C55E] border-2 border-[#002B5C]" aria-hidden="true" />
                            </span>
                            <div className="flex-1 min-w-0">
                                <div className="font-serif text-xl leading-tight flex items-center gap-2">
                                    Asterisk
                                    <span className="font-sans text-[10px] font-semibold tracking-wider bg-[#F59E0B] text-[#002B5C] rounded-full px-1.5 py-0.5 leading-none">AI</span>
                                </div>
                                <div className="text-xs text-[#C7D2FE] mt-0.5 truncate">Oakbridge's in-house AI agent · online</div>
                            </div>
                            <button type="button" onClick={() => setOpen(false)} aria-label="Close chat" className="p-1.5 -mr-1 text-white/80 hover:text-white">
                                <X size={18} strokeWidth={1.75} />
                            </button>
                        </div>
                        {/* One scrolling row (never wraps into a tall header), and hidden on a
                            phone while the keyboard is up — the conversation needs the room. */}
                        <div data-scroll-x className={`mt-3 flex gap-1.5 text-[11px] overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden whitespace-nowrap ${vv?.kb ? "hidden" : ""}`}>
                            {["Order status & tracking", "Book finder", "Answers 24×7"].map((c) => (
                                <span key={c} className="flex-none inline-flex items-center gap-1 border border-white/25 rounded-full px-2 py-0.5 text-white/90">
                                    <Sparkles size={10} className="text-[#F59E0B]" aria-hidden="true" />{c}
                                </span>
                            ))}
                        </div>
                    </div>

                    <div ref={listRef} data-testid="chat-list"
                        className="flex-1 min-h-0 overflow-y-auto overscroll-contain [-webkit-overflow-scrolling:touch] px-3.5 py-4 space-y-3 bg-[#F5F7FA]">
                        {msgs.map((m, i) => (
                            <div key={i} className={`flex ${m.role === "user" ? "justify-end" : "justify-start gap-2"}`}>
                                {m.role === "assistant" && (
                                    <span className="flex-none mt-0.5 w-7 h-7 rounded-full bg-[#F59E0B] flex items-center justify-center" aria-hidden="true">
                                        <Aster size={20} />
                                    </span>
                                )}
                                <div className={`flex flex-col max-w-[84%] ${m.role === "user" ? "items-end" : "items-start"}`}>
                                    <div
                                        className={`px-3.5 py-2.5 text-sm leading-relaxed whitespace-pre-line ${
                                            m.role === "user"
                                                ? "bg-[#002B5C] text-white rounded-2xl rounded-br-md"
                                                : "bg-white border border-[#E5E7EB] text-[#002B5C] rounded-2xl rounded-tl-md"
                                        }`}
                                    >
                                        {m.content}
                                    </div>
                                    {m.go && (
                                        <button
                                            onClick={() => nav(m.go)}
                                            data-testid="chat-go"
                                            className="mt-1.5 inline-flex items-center gap-1.5 text-xs font-medium bg-[#F59E0B] text-[#002B5C] rounded-full px-3 py-1.5 hover:bg-[#E08E00]"
                                        >
                                            Go to {labelFor(m.go)} <ArrowRight size={12} strokeWidth={2} />
                                        </button>
                                    )}
                                    {m.role === "assistant" && m.turn != null && (
                                        <div className="mt-0.5 flex items-center gap-1 text-[#9CA3AF]" data-testid="chat-feedback">
                                            {m.vote ? <span className="text-[10px]">{m.vote === "up" ? "Thanks!" : "Thanks — we'll use this to improve."}</span> : <>
                                                <button type="button" onClick={() => vote(i, "up")} aria-label="Helpful" className="p-1.5 hover:text-[#16A34A]"><ThumbsUp size={13} /></button>
                                                <button type="button" onClick={() => vote(i, "down")} aria-label="Not helpful" className="p-1.5 hover:text-[#CC0033]"><ThumbsDown size={13} /></button>
                                            </>}
                                        </div>
                                    )}
                                </div>
                            </div>
                        ))}
                        {busy && (
                            <div className="flex justify-start gap-2" data-testid="chat-thinking">
                                <span className="flex-none w-7 h-7 rounded-full bg-[#F59E0B] flex items-center justify-center" aria-hidden="true">
                                    <Aster size={20} />
                                </span>
                                <div className="asterisk-thinking inline-flex items-center gap-1.5 bg-white border border-[#E5E7EB] rounded-full px-3 py-1.5 text-xs text-[#4B5563]">
                                    <Sparkles size={12} className="text-[#F59E0B]" aria-hidden="true" /> Asterisk is thinking…
                                </div>
                            </div>
                        )}
                        {msgs.length === 1 && !busy && (
                            <div className="pt-1 pl-9">
                                <div className="grid grid-cols-2 gap-2">
                                    {TILES.map(([Icon, l, q]) => (
                                        <button key={l} type="button" onClick={() => send(q)} data-testid="chat-tile"
                                            className="text-left bg-white border border-[#E5E7EB] rounded-xl px-3 py-2.5 hover:border-[#F59E0B] hover:shadow-sm transition-[border-color,box-shadow]">
                                            <Icon size={16} strokeWidth={1.75} className="text-[#F59E0B]" aria-hidden="true" />
                                            <div className="mt-1 text-xs font-medium text-[#002B5C]">{l}</div>
                                        </button>
                                    ))}
                                </div>
                                <div className="mt-2 flex flex-wrap gap-1.5">
                                    {SUGGESTIONS.map((q) => (
                                        <button key={q} type="button" onClick={() => send(q)}
                                            className="text-[11px] text-[#002B5C] border border-[#E5E7EB] bg-white rounded-full px-2.5 py-1 hover:border-[#F59E0B]">
                                            {q}
                                        </button>
                                    ))}
                                </div>
                            </div>
                        )}
                        <div ref={endRef} />
                    </div>

                    <div className="border-t border-[#E5E7EB] px-3 pt-3 pb-1.5 flex items-center gap-2 bg-white">
                        <div className="flex-1 flex items-center gap-2 border border-[#D1D5DB] rounded-full pl-3 pr-1 focus-within:border-[#F59E0B]">
                            <Sparkles size={14} className="text-[#F59E0B] flex-none" aria-hidden="true" />
                            <input
                                ref={inputRef}
                                value={input}
                                onChange={(e) => setInput(e.target.value)}
                                onKeyDown={(e) => {
                                    if (e.key === "Enter") {
                                        e.preventDefault();
                                        send();
                                    }
                                }}
                                placeholder="Ask Asterisk anything…"
                                aria-label="Ask Asterisk"
                                data-testid="chat-input"
                                className="flex-1 min-w-0 py-2 text-base md:text-sm outline-none bg-transparent"
                            />
                        </div>
                        <button
                            onClick={() => send()}
                            disabled={busy || !input.trim()}
                            data-testid="chat-send"
                            aria-label="Send"
                            className="flex-none w-10 h-10 rounded-full bg-[#002B5C] text-white flex items-center justify-center hover:bg-[#0B4A8B] disabled:opacity-40"
                        >
                            <Send size={16} strokeWidth={1.75} />
                        </button>
                    </div>
                    <div className={`px-4 text-[10px] text-[#6B7280] bg-white ${vv?.kb ? "hidden" : "pb-2.5 [padding-bottom:max(0.625rem,env(safe-area-inset-bottom))]"}`}>
                        AI agent built in-house by Oakbridge — may be imperfect. Chats are saved to improve it (contact details masked) —{" "}
                        <Link to="/privacy" className="underline">privacy</Link>.
                    </div>
                </div>
            )}
        </>
    );
}
