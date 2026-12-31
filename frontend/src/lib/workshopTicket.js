/**
 * The workshop "ticket" (Dec 2026): its words, and how often it may interrupt.
 * Used by components/academy/WorkshopTicket.jsx. Pure: tested by
 * scripts/test-workshop-ticket.mjs.
 *
 * WORDS: Admin → Pages → Homepage → Workshop ticket. Dates, price and faculty
 * always come from the live workshop. The DPDP wording is a default only for a
 * DPDP workshop; another one starts with neutral lines, never someone else's.
 *
 * HOW OFTEN: at most once a day and `max` times ever per browser (5 unless Admin
 * says otherwise), never again once they have booked here. India's 2023 dark-
 * pattern guidelines name repeated interruption ("nagging"), so the limit is in
 * code. The small tab is the always-there part: it covers nothing and can be hidden.
 */
export const TICKET_KEY = "oakbridge_ticket";
export const MAX_SHOWS = 5;

const on = (v) => v && v.state === "open" && v.tier;

/** The few things the ticket shows, from GET /workshops/current. null = not on sale. */
export function ticketFrom(w) {
    if (!on(w)) return null;
    const top = Math.max(0, ...(w.ladder || []).map((x) => Number(x.price || 0)));
    return {
        title: w.title || "", date: w.date || "", time: w.time_text || "", venue: w.venue || "",
        tier: w.tier.name || "", price: w.tier.price, was: top > w.tier.price ? top : null,
        faculty: (w.trainers || []).filter((p) => p?.name && !p.tentative && !/^(speaker|faculty|trainer) name$/i.test(p.name.trim()))
            .map((p) => ({ name: p.name, role: shortRole(p.role || p.org), photo: p.photo || "" })),
    };
}

/**
 * Who fits on the ticket: up to five faces; from six, four and "+2 more". (Until
 * 31 Dec 2026 it kept the first three and said nothing about the others.)
 * Titles only up to three people: with more, there is room for names alone, and
 * the Academy page has the rest. The order is the one in Admin → Speakers.
 */
export const MAX_FACES = 5;
export function facesOf(people) {
    const all = people || [];
    const faces = all.length > MAX_FACES ? all.slice(0, MAX_FACES - 1) : all;
    // A single word too long for a fifth of the row (ticket.css): never cut a name in two.
    const long = faces.some((p) => p.name.split(/[\s-]+/).some((w) => w.length > 13));
    return { faces, more: all.length - faces.length, titles: all.length <= 3, long };
}

/** "Leader - GRC | Data Privacy & AI Governance" is two titles; a ticket has room for the last. */
export const shortRole = (s) => String(s || "").split("|").pop().trim();

const DAY = 86400000;
const utc = (d) => { const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(d || "").trim()); return m ? Date.UTC(+m[1], +m[2] - 1, +m[3]) : NaN; };
export const daysBetween = (a, b) => { const n = Math.round((utc(b) - utc(a)) / DAY); return Number.isFinite(n) ? n : null; };

const DPDP = {
    line1: "The deadline is booked.", line2: "Your seat isn't.",
    body: "India's main data protection duties begin on 13 May 2027. Spend one afternoon with people who do this work, and leave with a draft 90-day plan.",
    includes: "Dinner, eBook and certificate included",
    deadline: "2027-05-13", deadline_text: "Main DPDP duties begin", step_text: "You leave with your plan", gap_text: "{days} days: enough for a 90-day plan",
};
const PLAIN = { line1: "A new workshop is open.", line2: "Save your seat.", body: "", includes: "", deadline: "", deadline_text: "", step_text: "The workshop", gap_text: "" };
export const TICKET_FIELDS = Object.keys(DPDP);
export const ticketDefaults = (ws) => (/dpdp|data protection/i.test(ws?.title || "") ? DPDP : PLAIN);

/** Admin's words over the defaults; "-" hides a line (the convention on that page). */
export function ticketText(site, ws) {
    const d = ticketDefaults(ws);
    const out = Object.fromEntries(TICKET_FIELDS.map((k) => {
        const v = String(site?.[`home_ticket_${k}`] ?? "").trim();
        return [k, v === "-" ? "" : v || d[k]];
    }));
    // The line to the deadline only while it is ahead of the workshop, and the promise
    // of time only while it is true: move either date and the words follow, or go.
    const days = daysBetween(ws?.date, out.deadline);
    out.days = days !== null && days > 0 ? days : null;
    out.gap = out.days && !(/90-day/.test(out.gap_text) && out.days < 90) ? out.gap_text.replace("{days}", out.days) : "";
    return out;
}

// ---------------------------------------------------------- how often ---
export const ticketId = (ws) => `${ws?.title || ""}|${ws?.date || ""}`;
export const maxShows = (site) => { const n = parseInt(site?.home_ticket_max, 10); return n >= 1 && n <= 20 ? n : MAX_SHOWS; };
export const today = (d = new Date()) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

/** What this browser remembers about THIS workshop (another one starts afresh). */
export function readTicket(store, id) {
    try {
        const s = JSON.parse(store.getItem(TICKET_KEY) || "null");
        if (s && s.id === id) return { id, n: Number(s.n) || 0, day: s.day || "", hidden: !!s.hidden, booked: !!s.booked };
    } catch { /* private mode, or not ours */ }
    return { id, n: 0, day: "", hidden: false, booked: false };
}
export function writeTicket(store, s) {
    try { store.setItem(TICKET_KEY, JSON.stringify(s)); } catch { /* private mode: at worst it shows again next visit */ }
}
export const mayPopUp = (s, max, day) => !s.booked && s.n < max && s.day !== day;
export const shown = (s, day) => ({ ...s, n: s.n + 1, day });

/** Pages where the tab would be in the way (paying, signing in) or say what the page already says. */
export const tabAllowed = (path) => !/^\/(academy|checkout|cart|login|register|forgot-password|reset-password|order|resume|pay|account|admin|hrm|oos|warehouse)(\/|-|$)/.test(path || "");

/** Which pop-up Home shows: the ticket while a workshop is on sale, unless Admin prefers the picture. */
export const popupOn = (site) => String(site?.home_popup_enabled ?? "off").toLowerCase() === "on";
export const popupStyle = (site, ws) => (ws && String(site?.home_popup_style || "ticket").toLowerCase() !== "picture" ? "ticket" : "picture");
export const tabOn = (site) => String(site?.home_ticket_tab ?? "on").toLowerCase() !== "off";
