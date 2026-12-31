/** The workshop ticket: words and limits (lib/workshopTicket.js) + wiring. Run: node scripts/test-workshop-ticket.mjs */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
const SRC = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "src");
const read = (p) => fs.readFileSync(path.join(SRC, p), "utf8");
const T = await import("data:text/javascript;base64," + Buffer.from(read("lib/workshopTicket.js")).toString("base64"));
let failed = 0;
const check = (c, l) => { console.log((c ? "ok   " : "FAIL ") + l); if (!c) failed++; };

const W = { title: "DPDP Readiness Lab", date: "2027-02-05", time_text: "4 PM", venue: "Club, New Delhi", state: "open", tier: { name: "Early Bird", price: 4500 }, ladder: [{ price: 3500 }, { price: 4500 }, { price: 7500 }],
    trainers: [{ name: "Anghrija Chakraborty", role: "Leader - GRC | Data Privacy & AI Governance", photo: "/a.jpg" }, { name: "Speaker name" }, { name: "Not Sure", tentative: true }] };
const ws = T.ticketFrom(W);
check(ws.price === 4500 && ws.was === 7500 && ws.faculty.length === 1 && ws.faculty[0].role === "Data Privacy & AI Governance", "price, standard price and confirmed faculty from the workshop");
{
    const P = ["Anghrija Chakraborty", "A Krishnamurthy", "B Rao", "C Maheshwari", "D Sen", "E Roy", "F Das"].map((name) => ({ name, role: "R" }));
    const five = T.ticketFrom({ ...W, trainers: P.slice(0, 5) }).faculty;
    check(five.length === 5 && T.facesOf(five).faces.length === 5 && T.facesOf(five).more === 0 && !T.facesOf(five).titles, "five confirmed people: all five on the ticket, names only");
    check(T.facesOf(P).faces.length === 4 && T.facesOf(P).more === 3 && T.facesOf(P.slice(0, 6)).more === 2, "from six: four and '+N more', nobody left out in silence");
    check(T.facesOf(P.slice(0, 3)).titles && !T.facesOf(five).long && T.facesOf([...P.slice(0, 4), { name: "S Lakshminarayanan" }]).long, "titles up to three; a very long surname is noticed");
    check(T.facesOf(undefined).faces.length === 0, "nobody confirmed yet: no Faculty line");
}
check([{ ...W, state: "sold_out" }, { ...W, state: "closed" }, { ...W, tier: null }, null, undefined].every((w) => T.ticketFrom(w) === null), "not on sale: no ticket anywhere");
check(T.ticketFrom({ ...W, tier: { name: "Standard", price: 7500 } }).was === null, "at the standard price nothing is struck out");
check(T.daysBetween("2027-02-05", "2027-05-13") === 97 && T.daysBetween("x", "2027-05-13") === null, "97 days, counted");
let t = T.ticketText({}, ws);
check(t.line1 === "The deadline is booked." && t.gap === "97 days: enough for a 90-day plan" && t.days === 97, "DPDP wording by default");
check(T.ticketText({ home_ticket_deadline: "2027-04-01" }, ws).gap === "" && T.ticketText({ home_ticket_deadline: "2027-04-01" }, ws).days === 55, "deadline moved closer: '90-day' is no longer claimed");
check(T.ticketText({ home_ticket_deadline: "2026-11-13" }, ws).days === null && T.ticketText({ home_ticket_deadline: "-" }, ws).days === null, "deadline passed or hidden: no timeline");
check(T.ticketText({ home_ticket_line2: "-", home_ticket_line1: " Hello " }, ws).line2 === "" && T.ticketText({ home_ticket_line1: " Hello " }, ws).line1 === "Hello", "Admin's words; - hides a line");
check(!/DPDP|deadline|India/.test(Object.values(T.ticketText({}, { title: "Drafting Contracts", date: "2027-06-01" })).join(" ")), "another workshop never gets the DPDP wording");

const store = (() => { const m = {}; return { getItem: (k) => m[k] ?? null, setItem: (k, v) => { m[k] = String(v); } }; })();
const id = T.ticketId(ws);
let shows = 0;
for (let day = 1; day <= 9; day++) for (let visit = 0; visit < 3; visit++) {
    const s = T.readTicket(store, id), d = `2027-01-0${day}`;
    if (T.mayPopUp(s, T.maxShows({}), d)) { shows++; T.writeTicket(store, T.shown(s, d)); }
}
check(shows === 5 && T.readTicket(store, id).n === 5, "27 visits in 9 days: 5 pop-ups, one a day");
check(T.maxShows({ home_ticket_max: "3" }) === 3 && ["0", "abc", "-1", "999", ""].every((v) => T.maxShows({ home_ticket_max: v }) === 5), "limit from Admin; nonsense falls back to 5");
check(T.readTicket(store, "Another|2027-09-01").n === 0, "a new workshop starts afresh");
check(!T.mayPopUp({ ...T.readTicket(store, "z"), booked: true }, 5, "2027-01-20"), "booked here: never again");
const bad = { getItem: () => { throw new Error("x"); }, setItem: () => { throw new Error("x"); } };
T.writeTicket(bad, {});
check(T.readTicket(bad, id).n === 0 && T.readTicket({ getItem: () => "{oops" }, id).n === 0, "private mode or a damaged value: no crash");
check(["/", "/books", "/books/abc", "/events", "/about"].every(T.tabAllowed) && ["/academy", "/academy/register", "/checkout", "/cart", "/login", "/order-confirmation/1", "/account"].every((p) => !T.tabAllowed(p)), "tab on shop pages; not where people pay or sign in, nor on the Academy");
check(T.popupStyle({}, ws) === "ticket" && T.popupStyle({ home_popup_style: "picture" }, ws) === "picture" && T.popupStyle({}, null) === "picture" && !T.popupOn({}), "ticket while a workshop is on sale, else the picture; off unless switched on");

const c = read("components/academy/WorkshopTicket.jsx"), home = read("pages/Home.jsx"), pay = read("pages/WorkshopBooking.jsx");
check(/<div className="wt-fac-l">Faculty<\/div>/.test(c) && !/Speaker/.test(c), "called Faculty on the ticket");
check(/ticketKnown && popupStyle\(site, ticket\) === "picture" \? site : null/.test(home), "never two pop-ups");
{
    const css = read("components/academy/ticket.css");
    check(!/\.wt-more-in\{display:none/.test(css) && /\.is-open \.wt-more-in/.test(css) && /@media\(hover:hover\)\{\.wt-row:hover/.test(css), "small tab: its card opens on a tap, not only on hover (iPhone, 30 Dec 2026)");
    check(/<Link to=\{REG\}.*ticket-tab-book/.test(c), "small tab: Book my seat is a real link");
}
check(/<TicketFollower \/>/.test(read("components/Layout.jsx")) && /booked: true/.test(pay), "in the layout; booking ends it");
console.log(failed ? `\n${failed} FAILED` : "\nALL PASSED");
process.exit(failed ? 1 : 0);
