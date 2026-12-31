import React, { useCallback, useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { X } from "lucide-react";
import { api, formatINR, mediaUrl } from "../../lib/api";
import { useBootState } from "../../lib/boot";
import { isPrerender } from "../../lib/runtime";
import { trackAcademy } from "../../lib/academyTrack";
import { longDay, shortDay } from "../../lib/workshopDay";
import { useCart } from "../../context/CartContext";
import { facesOf, maxShows, mayPopUp, popupOn, popupStyle, readTicket, shown, tabAllowed, tabOn, ticketFrom, ticketId, ticketText, today, writeTicket } from "../../lib/workshopTicket";
import { covers, whenPageMoves } from "../../lib/keepClear";
import "./ticket.css";

/*
 * The workshop as a ticket (Dec 2026), in three places that are one idea:
 *
 *   TicketSection   Home, under Asterisk: the ticket, large.
 *   TicketFollower  the pop-up on Home, and the small tab on the edge of other
 *                   pages. Closing the pop-up tears the ticket and its stub
 *                   becomes the tab, so "not now" isn't "never".
 *
 * Words and limits: lib/workshopTicket.js. Everything disappears by itself when
 * bookings close. The pop-up and tab are never in the saved (prerendered) page.
 */
const calm = () => typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
const REG = "/academy/register";
const count = (what) => trackAcademy("click", what);   // Admin → Academy workshops → Insights → What people click

/** The workshop on sale; `known` once the server has answered. `name` keys the saved page's copy (lib/boot.js). */
export function useTicket(name) {
    const [ws, setWs] = useBootState(`${name}:ticket`, null);
    const [known, setKnown] = useState(false);
    useEffect(() => {
        let live = true;
        api.get("/workshops/current").then((r) => { if (live) setWs(ticketFrom(r.data?.workshop)); }).catch(() => { /* keep what the page has */ })
            .finally(() => live && setKnown(true));
        return () => { live = false; };
    }, [setWs]);
    return { ws, known };
}

const initials = (n) => String(n).split(/\s+/).filter((w) => /^[A-Za-z]/.test(w) && !/^(dr|mr|ms|mrs|adv|prof)\.?$/i.test(w)).slice(0, 2).map((w) => w[0]).join("");

const Face = ({ p }) => (p.photo ? <img className="wt-f" src={mediaUrl(p.photo)} alt="" loading="lazy" /> : <i className="wt-f" aria-hidden="true">{initials(p.name)}</i>);

/* One person: photo beside name and title. More: a row of portraits, each over its
   own name, or two columns; where the ticket is narrow (phones), the photos overlap
   and every name follows in full. ticket.css decides by the ticket's own width, not the screen's. */
function Faculty({ people }) {
    const { faces, more, titles, long } = facesOf(people);
    if (!faces.length) return null;
    const n = faces.length + (more ? 1 : 0);
    return (
        <div className="wt-fac">
            <div className="wt-fac-l">Faculty</div>
            {n === 1 ? <div className="wt-one"><Face p={faces[0]} /><span><b>{faces[0].name}</b>{faces[0].role}</span></div> : (
                <ul className="wt-ppl" data-n={n} data-long={long || undefined}>
                    {faces.map((p) => <li key={p.name}><Face p={p} /><b>{p.name}</b>{titles && p.role && <span>{p.role}</span>}</li>)}
                    {more > 0 && <li><i className="wt-f" aria-hidden="true">+{more}</i><b>{more} more</b></li>}
                </ul>
            )}
        </div>
    );
}
const many = (ws) => (ws.faculty.length > 1 ? "is-many" : "");

export function Ticket({ ws, includes }) {
    const [d, m] = shortDay(ws.date).split(" ");
    return (
        <>
            <div className="wt-main">
                <div className="wt-title">{ws.title}</div>
                {d && <div className="wt-day">{d}<small>{m}</small></div>}
                <div className="wt-where">{[longDay(ws.date).split(",")[0], ws.time].filter(Boolean).join(", ")}{ws.venue && <div>{ws.venue}</div>}</div>
                <Faculty people={ws.faculty} />
            </div>
            <div className="wt-stub">
                <small>{ws.tier}</small><b>{formatINR(ws.price)}</b>{ws.was ? <s><span className="sr-only">Standard price </span>{formatINR(ws.was)}</s> : null}
                {includes && <p>{includes}</p>}
                <span className="wt-bar" aria-hidden="true" />
            </div>
        </>
    );
}

export function TicketSection({ ws, site, heading, items = [] }) {
    const t = ticketText(site, ws);
    const root = useRef(null);
    const card = useRef(null);
    const [phase, setPhase] = useState("");   // "" as saved: everything visible → wait → go
    useEffect(() => {
        const el = root.current;
        if (!el || isPrerender() || calm() || typeof IntersectionObserver === "undefined" || el.getBoundingClientRect().top < window.innerHeight) return undefined;
        setPhase("wt-wait");
        const io = new IntersectionObserver((es) => { if (es.some((e) => e.isIntersecting)) { setPhase("wt-go"); io.disconnect(); } }, { rootMargin: "0px 0px -25% 0px" });
        io.observe(el);
        return () => io.disconnect();
    }, []);
    // A mouse tilts the ticket and moves the light across it; touch leaves it still.
    const tilt = (e) => {
        const el = card.current;
        if (!el || e.pointerType !== "mouse" || calm()) return;
        const r = el.getBoundingClientRect(), cut = (v) => Math.max(-1, Math.min(1, v));
        const x = cut((e.clientX - r.left) / r.width - 0.5), y = cut((e.clientY - r.top) / r.height - 0.5);
        el.style.transform = `rotate(-4deg) rotateY(${x * 12}deg) rotateX(${-y * 9}deg)`;
        el.style.setProperty("--sx", `${x * 70}%`);
    };
    return (
        <section ref={root} onPointerMove={tilt} className={`wt wt-new ${phase} px-6 md:px-12 lg:px-16 2xl:px-24 3xl:px-40 py-12 md:py-24`} aria-labelledby="wt-h" data-testid="home-workshop-ticket">
            <div className="wt-grid">
                <div>
                    <div className="wt-pre text-sm font-semibold text-[#3B2F86] mb-3.5">{heading || "What's new at Oakbridge"}</div>
                    <h2 id="wt-h" className="wt-h wt-pre"><span>{t.line1} </span>{t.line2 && <span className="wt-2"><em>{t.line2}</em></span>}</h2>
                    {t.body && <p className="wt-lead wt-pre">{t.body}</p>}
                    <div className="wt-pre mt-6">
                        <Link to={REG} className="wt-cta" onClick={() => count("Home ticket: Book my seat")} data-testid="ticket-book">Book my seat, {formatINR(ws.price)}</Link>
                        <Link to="/academy" className="wt-more" onClick={() => count("Home ticket: See what you'll take home")}>See what you&apos;ll take home</Link>
                    </div>
                </div>
                <div className="wt-persp"><div ref={card} className={`wt-t ${many(ws)}`}><Ticket ws={ws} includes={t.includes} /></div></div>
            </div>
            {t.days && (
                <div className="wt-tl">
                    <div className="wt-ln" aria-hidden="true"><i /></div>
                    <div className="wt-pts">
                        <div className="wt-pt"><b>Today</b>You&apos;re reading this</div>
                        <div className="wt-pt is-day"><b>{longDay(ws.date).split(", ")[1]}</b>{t.step_text}</div>
                        {t.gap && <div className="wt-gap">{t.gap}</div>}
                        <div className="wt-pt is-end"><b>{longDay(t.deadline).split(", ")[1]}</b>{t.deadline_text}</div>
                    </div>
                </div>
            )}
            {items.length > 0 && (
                <div className="wt-also">
                    {items.map((it) => {
                        const inside = <><b>{it.title}</b><span>{it.cta_label || "See more"}</span></>;
                        return it.link?.startsWith("/") ? <Link key={it.id} to={it.link}>{inside}</Link> : it.link ? <a key={it.id} href={it.link} target="_blank" rel="noopener noreferrer">{inside}</a> : null;
                    })}
                </div>
            )}
        </section>
    );
}

/** In Layout, on every shop page. Renders nothing until the visitor's own browser has decided. */
export function TicketFollower() {
    const { pathname } = useLocation();
    const { site } = useCart();
    const { ws, known } = useTicket("follow");
    const [mem, setMem] = useState(null);      // this browser's memory; null until read
    const [open, setOpen] = useState(false);
    const [out, setOut] = useState(false);
    const [peek, setPeek] = useState(false);   // the small tab's card, opened by a tap
    const box = useRef(null);
    const tab = useRef(null);
    const closeBtn = useRef(null);
    const back = useRef(null);
    const id = ws ? ticketId(ws) : "";

    const save = useCallback((s) => { writeTicket(window.localStorage, s); setMem(s); }, []);
    useEffect(() => { if (known && id && !isPrerender()) setMem(readTicket(window.localStorage, id)); }, [known, id, pathname]);

    // Home only, 3 seconds in, and never on top of another dialog or somebody typing.
    const wants = !!mem && !!site && pathname === "/" && popupOn(site) && popupStyle(site, ws) === "ticket" && mayPopUp(mem, maxShows(site), today());
    useEffect(() => {
        if (!wants) return undefined;
        const t = setInterval(() => {
            if (document.querySelector('[aria-modal="true"]') || /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName || "")) return;
            clearInterval(t);
            save(shown(readTicket(window.localStorage, id), today()));
            count("Pop-up: shown");
            setOpen(true);
        }, 3000);
        return () => clearInterval(t);
    }, [wants, id, save]);

    // Closing: the stub tears off and lands where the tab is.
    const close = useCallback((how) => {
        count(how === "keep" ? "Pop-up: Not now, keep my stub" : "Pop-up: closed");
        save({ ...readTicket(window.localStorage, id), hidden: false });
        const done = () => { setOpen(false); setOut(false); back.current?.focus?.(); };
        const from = box.current?.querySelector(".wt-stub");
        const to = tab.current;
        if (calm() || !from?.animate || !to) { done(); return; }
        const a = from.getBoundingClientRect(), b = to.getBoundingClientRect();
        const fly = from.cloneNode(true);
        fly.setAttribute("aria-hidden", "true");
        Object.assign(fly.style, { position: "fixed", margin: 0, left: `${a.left}px`, top: `${a.top}px`, width: `${a.width}px`, height: `${a.height}px`, zIndex: 61, transformOrigin: "0 0", pointerEvents: "none" });
        const layer = document.createElement("div");
        layer.className = "wt";
        layer.appendChild(fly);
        document.body.appendChild(layer);
        from.style.visibility = "hidden";
        box.current.querySelector(".wt-main")?.animate([{ transform: "none" }, { transform: "translate(-16px,10px) rotate(-3deg)", opacity: 0 }], { duration: 420, fill: "forwards" });
        setOut(true);
        const an = fly.animate([{ transform: "none" }, { transform: "translate(26px,-10px) rotate(9deg)", offset: 0.28 },
            { transform: `translate(${b.left - a.left}px,${b.top - a.top}px) scale(${b.width / a.width},${b.height / a.height})` }], { duration: 900, easing: "cubic-bezier(.5,0,.2,1)" });
        const end = () => { layer.remove(); done(); };
        an.onfinish = end;
        an.oncancel = end;
    }, [id, save]);

    useEffect(() => {
        if (!open) return undefined;
        back.current = document.activeElement;
        closeBtn.current?.focus();
        const prev = document.body.style.overflow;
        document.body.style.overflow = "hidden";
        const key = (e) => {
            if (e.key === "Escape") { close("x"); return; }
            if (e.key !== "Tab") return;   // keep the keyboard inside the dialog
            const f = [...(box.current?.querySelectorAll("a,button") || [])];
            const at = f.indexOf(document.activeElement);
            if (f.length && (at === -1 || (e.shiftKey ? at === 0 : at === f.length - 1))) { e.preventDefault(); f[e.shiftKey ? f.length - 1 : 0].focus(); }
        };
        document.addEventListener("keydown", key);
        return () => { document.removeEventListener("keydown", key); document.body.style.overflow = prev; };
    }, [open, close]);

    /*
     * The tab's card slid out on hover only, and a phone has no hover: on an
     * iPhone it never opened, and "Book my seat" on it was a picture of a link
     * (30 Dec 2026). A tap opens it now; a tap elsewhere, Escape or a new page closes it.
     */
    useEffect(() => setPeek(false), [pathname]);
    useEffect(() => {
        if (!peek) return undefined;
        const away = (e) => { if (!tab.current?.contains(e.target)) setPeek(false); };
        const key = (e) => e.key === "Escape" && setPeek(false);
        document.addEventListener("pointerdown", away);
        document.addEventListener("keydown", key);
        return () => { document.removeEventListener("pointerdown", away); document.removeEventListener("keydown", key); };
    }, [peek]);
    // Steps aside while it would cover a price, a buy button or the page's own buttons.
    const [aside, setAside] = useState(false);
    useEffect(() => (mem && !isPrerender() ? whenPageMoves(() => setAside(covers(tab.current?.firstChild) || covers(tab.current?.lastChild))) : undefined), [mem, pathname]);
    const openTicket = () => { count("Small tab: opened"); setPeek(false); setOpen(true); };
    // A mouse already sees the card on hover, so its click goes on to the ticket. Touch and keyboard (detail 0) open the card.
    const face = (e) => { if (e.detail > 0 && window.matchMedia?.("(hover: hover) and (pointer: fine)").matches) openTicket(); else setPeek((v) => !v); };

    if (!ws || !mem || mem.booked) return null;
    const t = ticketText(site, ws);
    const showTab = tabOn(site) && tabAllowed(pathname) && (open || (!mem.hidden && !wants));
    const [d, m] = shortDay(ws.date).split(" ");
    const name = ws.title.split(/\s+/)[0];
    return (
        <div className="wt">
            {showTab && (
                <div ref={tab} className={`wt-tab bottom-above-tray md:!bottom-auto ${peek ? "is-open" : aside ? "is-aside" : ""}`} style={open ? { visibility: "hidden" } : undefined} data-testid="ticket-tab">
                    <div className="wt-row">
                        <button type="button" className="wt-face" onClick={face} aria-expanded={peek} aria-label={`${ws.title}, ${shortDay(ws.date)}`} data-testid="ticket-tab-face"><b>{d}</b><small>{m}</small><em>{name.length <= 6 ? name : "Workshop"}</em></button>
                        <div className="wt-more-in"><div>
                            <b>{ws.title}</b>{[ws.time, ws.venue.split(",").pop().trim()].filter(Boolean).join(" · ")}
                            <Link to={REG} onClick={() => count("Small tab: Book my seat")} data-testid="ticket-tab-book">Book my seat, {formatINR(ws.price)}</Link>
                            <button type="button" onClick={openTicket} data-testid="ticket-tab-open">See the ticket</button>
                        </div></div>
                    </div>
                    <button type="button" className="wt-hide" onClick={() => { count("Small tab: hidden"); save({ ...readTicket(window.localStorage, id), hidden: true }); }} data-testid="ticket-hide">Hide</button>
                </div>
            )}
            {open && (
                <div className={`wt-ov ${out ? "is-out" : ""}`} onClick={(e) => e.target === e.currentTarget && close("x")} data-testid="ticket-popup">
                    <div ref={box} className={`wt-pop ${many(ws)}`} role="dialog" aria-modal="true" aria-labelledby="wt-pop-h">
                        <h2 id="wt-pop-h">{t.line1} {t.line2 && <span>{t.line2}</span>}</h2>
                        <div className={`wt-t ${many(ws)}`}><Ticket ws={ws} includes={t.includes} /></div>
                        <div className="mt-6"><Link to={REG} className="wt-cta" onClick={() => { count("Pop-up: Book my seat"); setOpen(false); }} data-testid="ticket-popup-book">Book my seat, {formatINR(ws.price)}</Link></div>
                        <button type="button" className="wt-no" onClick={() => close("keep")}>Not now, keep my stub</button>
                        <button ref={closeBtn} type="button" className="wt-x" onClick={() => close("x")} aria-label="Close" data-testid="ticket-popup-close"><X size={20} /></button>
                    </div>
                </div>
            )}
        </div>
    );
}
