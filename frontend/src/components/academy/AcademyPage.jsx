import React, { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { ChevronLeft, ChevronRight } from "lucide-react";
import Seo from "../Seo";
import RegisterModal from "./RegisterModal";
import { formatINR, mediaUrl, subscribeNewsletter } from "../../lib/api";
import { longDay } from "../../lib/workshopDay";
import { fillCard, seatPrice } from "../../lib/workshopPrice";
import { useFormShield, HoneypotField } from "../../lib/formShield";
import { trackAcademy, trackAcademyOnce, clickLabel } from "../../lib/academyTrack";
import { useAuth } from "../../context/AuthContext";

/*
 * Academy page v2 (Dec 2026; backend/academy_page.py) — the approved design
 * docs/mockups/academy-page-design-v2.html. The page is the admin's list of
 * sections (blocks), in the admin's order; each type is drawn by one component
 * below. Workshop facts (price, seats, benefits, agenda, FAQs, terms) come live
 * from the published workshop (backend/workshops.py public_view), never from
 * the page text, so prices can't go stale.
 *
 * Links typed in Admin are limited by the server (academy_page_core.clean_link)
 * to: register (opens the pop-up) · waitlist (jumps to the sign-up) · #section ·
 * /site-path · https://… — see <Act>.
 */
const C = { ind: "#2A2163", ind2: "#3B2F86", lav: "#7C73D9", lavbg: "#EEECFB", lav2: "#D9D5F8", cream: "#FBF8F1" };
const DEFAULT_LOGO = "/academy-logo.svg";
const fmtDate = (d) => longDay(d) || d;
// "Speaker name" / "Faculty name" are the template's own placeholders, not people.
const realPeople = (list) => (list || []).filter((p) => (p?.name || "").trim() && !/^(speaker|faculty|trainer) name$/i.test(p.name.trim()));
const initials = (name) => String(name || "").split(/\s+/).filter((w) => /^[A-Za-z]/.test(w) && !/^(dr|mr|ms|mrs|adv|prof)\.?$/i.test(w)).slice(0, 2).map((w) => w[0]).join("");
const lines = (s) => String(s || "").split("\n").map((x) => x.trim()).filter(Boolean);
const split = (s) => { const m = String(s).split(/\s+[—–-]\s+/); return [m[0], m.slice(1).join(" — ")]; };
// "**bold** rest" -> <b>bold</b> rest (the only formatting admins get; everything else is plain text)
const Rich = ({ text }) => String(text || "").split(/(\*\*[^*]+\*\*)/).map((p, i) => (p.startsWith("**") && p.endsWith("**") ? <b key={i}>{p.slice(2, -2)}</b> : <React.Fragment key={i}>{p}</React.Fragment>));
const img = (u) => (u ? mediaUrl(u) : "");

/*
 * Heading levels (store's request, Dec 2026): each section's "small heading"
 * (eyebrow field) is the section's MAIN heading, large; its "headline" (title
 * field) sits under it as the sub-heading. Field names in Admin are unchanged.
 */
function Eyebrow({ children, light, className = "" }) {
    return children ? <h2 className={`font-serif text-[30px] md:text-[42px] leading-tight ${className}`} style={{ color: light ? "#fff" : C.ind }}>{children}</h2> : null;
}
function H2({ children, light, className = "" }) {
    return children ? <h3 className={`text-lg md:text-2xl font-semibold leading-snug mt-2 mb-2 ${className}`} style={{ color: light ? C.lav2 : C.ind2 }}>{children}</h3> : null;
}

export default function AcademyPage({ page, ws, preview = false }) {
    const [reg, setReg] = useState({ open: false, want: 0 });
    const blocks = page?.blocks || [];
    const intro = blocks.find((b) => b.type === "intro") || {};
    const canBook = !!ws && !!ws.tier && (ws.state === "open" || preview);
    const waitId = blocks.find((b) => b.type === "waitlist")?.id;
    const navigate = useNavigate();
    // Register buttons go to the full-page form at /academy/register (shareable); the staff
    // preview keeps the pop-up (payment off, test tools) because that page needs a live workshop.
    const openReg = useCallback((want = 0) => {
        if (preview) { setReg({ open: true, want }); return; }
        const q = new URLSearchParams(typeof window !== "undefined" ? window.location.search : "");
        q.delete("register");
        if (want) q.set("seats", String(want)); else q.delete("seats");
        const qs = q.toString();
        navigate(`/academy/register${qs ? `?${qs}` : ""}`, { replace: false });
    }, [preview, navigate]);
    // Older shared links: /academy?register=1 (or #register) -> the register page, replacing
    // this entry so Back doesn't bounce straight back to the form. &seats / utm_* carried over.
    useEffect(() => {
        if (!canBook || typeof window === "undefined") return;
        const q = new URLSearchParams(window.location.search);
        if (!q.has("register") && window.location.hash !== "#register") return;
        const n = Math.min(Math.max(parseInt(q.get("seats") || "0", 10) || 0, 0), ws?.max_per_booking || 10);
        if (preview) { setReg({ open: true, want: n }); return; }
        q.delete("register");
        const qs = q.toString();
        navigate(`/academy/register${qs ? `?${qs}` : ""}`, { replace: true });
    }, [canBook, preview, navigate, ws?.max_per_booking]);
    // The agenda shows under the speakers unless the page has its own Agenda section.
    const ctx = { ws, canBook, openReg, waitId, agendaBlock: blocks.some((b) => b.type === "agenda"), logo: img(intro.logo) || DEFAULT_LOGO };
    // Insights (Dec 2026): one visit per session + every button/link click on the page.
    // Never in the staff preview; staff browsers are skipped inside trackAcademy.
    const { isAuthenticated } = useAuth();
    useEffect(() => { if (!preview) trackAcademyOnce("visit", "page", isAuthenticated); }, [preview, isAuthenticated]);
    const onClickCapture = (e) => { if (preview) return; const k = clickLabel(e.target); if (k) trackAcademy("click", k, isAuthenticated); };

    const rest = blocks.filter((b) => b.type !== "intro" && (b.type !== "workshop" || ws));
    const navItems = rest.filter((b) => b.nav);
    const firstNav = navItems[0]?.id;

    return (
        <div style={{ background: C.cream }} className="text-[#1F2937]" data-testid="academy-page" onClickCapture={onClickCapture}>
            {/* Tab / Google title: the main heading (+ the sub-heading if different), never "Oakbridge Academy — Oakbridge Academy". */}
            <Seo title={[intro.eyebrow || "Oakbridge Academy", intro.title].filter((x, i, arr) => x && arr.indexOf(x) === i).join(" — ")} description={intro.text} path="/academy" />
            {preview && (
                <div className="bg-[#FFF7E6] border-b border-dashed border-[#F59E0B] text-[#7A4B00] text-sm text-center px-4 py-2" data-testid="academy-preview-banner">
                    <b>Preview</b> — the Academy page is hidden from customers until a super admin publishes it (Admin → Academy workshops → Academy page). Payment is off here.
                </div>
            )}
            <Intro b={intro} ctx={ctx} />
            {rest.map((b, i) => (
                <React.Fragment key={b.id}>
                    {b.id === firstNav && <SubNav items={navItems} ctx={ctx} />}
                    <Block b={b} ctx={ctx} band={i % 2 === 0 ? "white" : "cream"} />
                </React.Fragment>
            ))}
            {canBook && page?.strip_on !== false && <StickyStrip ws={ws} onRegister={() => openReg()} hidden={reg.open} />}
            {canBook && <RegisterModal ws={ws} preview={preview} open={reg.open} want={reg.want} onClose={() => setReg({ open: false, want: 0 })} />}
        </div>
    );
}

/* A button/link from Admin: register · waitlist · #section · /path · https://… */
function Act({ label, link, ctx, className, style, want }) {
    if (!label) return null;
    if (link === "register") {
        if (!ctx.canBook) return null;
        return <button type="button" onClick={() => ctx.openReg(want || 0)} className={className} style={style}>{label}</button>;
    }
    if (link === "waitlist") return ctx.waitId ? <a href={`#${ctx.waitId}`} className={className} style={style}>{label}</a> : null;
    if (!link || link.startsWith("#")) return <a href={link || "#"} className={className} style={style}>{label}</a>;
    if (link.startsWith("/")) return <Link to={link} className={className} style={style}>{label}</Link>;
    return <a href={link} target="_blank" rel="noopener noreferrer" className={className} style={style}>{label}</a>;
}
const BTN = "inline-flex items-center justify-center gap-2 px-5 py-3.5 font-semibold text-[15px]";
const amber = { className: `${BTN} bg-[#F59E0B]`, style: { color: C.ind } };
const solid = { className: `${BTN} text-white`, style: { background: C.ind } };
const ghost = { className: `${BTN} border bg-transparent`, style: { borderColor: C.ind, color: C.ind } };

function Section({ id, band, children, className = "", style }) {
    const bg = band === "white" ? "bg-white border-y border-[#E5E7EB]" : "";
    return <section id={id} className={`py-12 md:py-16 scroll-mt-36 ${bg} ${className}`} style={style}>{children}</section>;
}
const Wrap = ({ children, narrow, className = "" }) => <div className={`${narrow ? "max-w-[900px]" : "max-w-[1180px]"} mx-auto px-5 md:px-7 ${className}`}>{children}</div>;

function Block({ b, ctx, band }) {
    const P = { b, ctx, band };
    switch (b.type) {
        case "carousel": return <Carousel {...P} />;
        case "workshop": return <><WorkshopCard {...P} /><Speakers ctx={ctx} />{!ctx.agendaBlock && (ctx.ws?.agenda || []).length > 0 && <Agenda b={{ id: "agenda", eyebrow: "Agenda", title: "What happens on the day" }} ctx={ctx} />}</>;
        case "comparison": return <Comparison {...P} />;
        case "list": return <ListBlock {...P} />;
        case "benefits": return <Benefits {...P} />;
        case "certificate": return <Certificate {...P} />;
        case "agenda": return <Agenda {...P} />;
        case "faq": return <Faq {...P} />;
        case "cta": return <Cta {...P} />;
        case "waitlist": return <Waitlist {...P} />;
        case "text": return <Section id={b.id} band={band}><Wrap narrow><Eyebrow>{b.eyebrow}</Eyebrow><H2>{b.title}</H2><p className="text-[#4B5563] text-base leading-relaxed whitespace-pre-line">{b.text}</p></Wrap></Section>;
        case "image": return <ImageBlock {...P} />;
        case "quote": return <Section id={b.id} band={band}><Wrap narrow><blockquote className="font-serif text-2xl md:text-3xl leading-snug pl-5 border-l-4" style={{ color: C.ind, borderColor: C.lav }}>"{b.text}"{b.by && <footer className="font-sans text-sm text-[#6B7280] mt-3 not-italic">— {b.by}</footer>}</blockquote></Wrap></Section>;
        default: return null;
    }
}

/* 1 — what the Academy is. Right column: the admin banner if one is uploaded,
   otherwise the Academy logo, large, on a white panel (store's request, Dec 2026). */
function Intro({ b, ctx }) {
    const banner = img(b.banner);
    return (
        <div className="pt-10 pb-12 md:pt-14 md:pb-14" style={{ background: `radial-gradient(1100px 420px at 90% 0%, ${C.lavbg} 0, transparent 60%)` }}>
            <Wrap className="grid md:grid-cols-[1.15fr_.85fr] gap-8 md:gap-12 items-center">
                <div className="order-2 md:order-1">
                    {banner && <img src={ctx.logo} alt="" className="h-16 md:h-20 w-auto mb-3" />}
                    {b.eyebrow && <h1 className="font-serif text-[36px] md:text-[56px] leading-[1.05]" style={{ color: C.ind }}>{b.eyebrow}</h1>}
                    {b.title && <p className="font-serif text-2xl md:text-[32px] leading-snug mt-3 mb-4" style={{ color: C.ind2 }}>{b.title}</p>}
                    {b.text && <p className="text-[17px] md:text-lg leading-relaxed text-[#4B5563] max-w-[620px] whitespace-pre-line">{b.text}</p>}
                    <div className="flex flex-wrap gap-2.5 mt-6">
                        {/* The button that opens registration is the mustard one; the other is outlined. Order as set in Admin. */}
                        <Act label={b.cta1_label} link={b.cta1_link} ctx={ctx} {...(b.cta2_link === "register" && b.cta1_link !== "register" ? ghost : amber)} />
                        <Act label={b.cta2_label} link={b.cta2_link} ctx={ctx} {...(b.cta2_link === "register" && b.cta1_link !== "register" ? amber : ghost)} />
                    </div>
                    {(b.facts || []).length > 0 && (
                        <div className="flex flex-wrap gap-x-7 gap-y-3 mt-7 text-sm text-[#4B5563]">
                            {b.facts.map((f, i) => <div key={i}><b className="block font-serif text-2xl" style={{ color: C.ind }}>{f.big}</b>{f.small}</div>)}
                        </div>
                    )}
                </div>
                {banner ? (
                    <Act label={<img src={banner} alt={b.banner_alt || ""} className="w-full h-full object-cover" />} link={b.banner_link || "#"} ctx={ctx}
                        className="order-1 md:order-2 block aspect-[4/5] w-full md:max-w-[500px] md:justify-self-end overflow-hidden shadow-[0_18px_40px_rgba(42,33,99,.18)]" />
                ) : (
                    <div className="order-1 md:order-2 md:justify-self-end w-full flex justify-center" data-testid="academy-hero-logo">
                        <div className="bg-white rounded-2xl border border-[#E7E5F7] shadow-[0_18px_48px_rgba(42,33,99,.16)] p-4 md:p-6 w-[140px] sm:w-[170px] md:w-[260px] aspect-square flex items-center justify-center">
                            <img src={ctx.logo} alt="Oakbridge Academy" className="w-full h-full object-contain scale-[1.15]" />
                        </div>
                    </div>
                )}
            </Wrap>
        </div>
    );
}

/* 2 — rotating carousel: auto every N s, pauses on hover/touch/focus, swipe, tabs, dots, arrows; still under "reduce motion" */
function Carousel({ b, ctx, band }) {
    const slides = b.slides || [];
    const [cur, setCur] = useState(0);
    const paused = useRef(false);
    const sx = useRef(null);
    const go = useCallback((i) => setCur(((i % slides.length) + slides.length) % slides.length), [slides.length]);
    useEffect(() => {
        const secs = Number(b.interval || 0);
        if (!secs || slides.length < 2) return undefined;
        if (typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return undefined;
        const t = setInterval(() => { if (!paused.current) setCur((c) => (c + 1) % slides.length); }, secs * 1000);
        return () => clearInterval(t);
    }, [b.interval, slides.length]);
    if (!slides.length) return null;
    const THEME = { indigo: { bg: C.ind, dark: true }, gradient: { bg: `linear-gradient(135deg, ${C.ind}, #4A3FA8)`, dark: true }, white: { bg: "#fff" }, lavender: { bg: C.lavbg } };
    return (
        <Section id={b.id} band={band} className="!pt-10">
            <Wrap>
                <div onMouseEnter={() => { paused.current = true; }} onMouseLeave={() => { paused.current = false; }} onFocus={() => { paused.current = true; }}
                    onTouchStart={(e) => { sx.current = e.touches[0].clientX; paused.current = true; }}
                    onTouchEnd={(e) => { if (sx.current === null) return; const dx = e.changedTouches[0].clientX - sx.current; if (Math.abs(dx) > 40) go(cur + (dx < 0 ? 1 : -1)); sx.current = null; }}
                    aria-roledescription="carousel" data-testid="academy-carousel">
                    {slides.length > 1 && (
                        <div className="flex flex-wrap justify-center gap-2 mb-4" role="tablist">
                            {slides.map((s, i) => (
                                <button key={i} type="button" role="tab" aria-selected={i === cur} onClick={() => { go(i); paused.current = true; }}
                                    className={`px-3.5 py-2 text-[13px] border ${i === cur ? "text-white" : "bg-white text-[#4B5563] border-[#E5E7EB]"}`}
                                    style={i === cur ? { background: C.ind, borderColor: C.ind } : undefined}>{s.tab || `Slide ${i + 1}`}</button>
                            ))}
                        </div>
                    )}
                    {/* Purple frame round the slides (store's request — white slides were lost on the white band). */}
                    <div className="overflow-hidden border-2 shadow-[0_10px_30px_rgba(42,33,99,.10)]" style={{ borderColor: C.lav }}>
                        <div className="flex transition-transform duration-[600ms] ease-[cubic-bezier(.2,.7,.2,1)]" style={{ transform: `translateX(-${cur * 100}%)` }}>
                            {slides.map((s, i) => {
                                const th = THEME[s.theme] || THEME.white;
                                const pts = lines(s.points);
                                return (
                                    <div key={i} className="shrink-0 w-full min-h-[300px] md:min-h-[280px] grid md:grid-cols-[1.1fr_.9fr] items-stretch"
                                        style={{ background: th.bg, color: th.dark ? "#fff" : C.ind }} aria-hidden={i !== cur} role="group" aria-label={`${i + 1} of ${slides.length}`}>
                                        {/* Uploaded photo / banner: fills the right half edge to edge (top of the slide on phones). */}
                                        {/* Picture: desktop fills the right half (cropped to fit); phones show the
                                            phone picture if one is uploaded, else the desktop one — WHOLE, never
                                            cropped, so words on a banner stay readable (Dec 2026). */}
                                        {(s.image || s.image_mobile) && (
                                            <div className="relative order-1 md:order-2 md:min-h-full overflow-hidden">
                                                <picture>
                                                    {s.image_mobile && <source media="(max-width: 767px)" srcSet={img(s.image_mobile)} />}
                                                    <img src={img(s.image || s.image_mobile)} alt={s.image_alt || ""} loading={i ? "lazy" : "eager"}
                                                        className="block w-full h-auto md:absolute md:inset-0 md:h-full md:object-cover" />
                                                </picture>
                                            </div>
                                        )}
                                        <div className="order-2 md:order-1 self-center px-6 py-7 md:px-12 md:py-9">
                                            <div className="flex flex-wrap items-center gap-2 text-[11px] tracking-[0.2em] uppercase font-bold" style={{ color: th.dark ? C.lav2 : C.lav }}>
                                                {s.badge === "live" && <span className="inline-flex items-center gap-1.5 bg-[#16A34A] text-white text-[10px] tracking-wider px-2 py-1 rounded-full"><span className="w-1.5 h-1.5 rounded-full bg-white animate-pulse" />{ctx.ws?.tier?.name ? `${ctx.ws.tier.name} | Offer` : "Offer"}</span>}
                                                {s.badge === "soon" && <span className="text-[10px] tracking-wider px-2 py-1 rounded-full" style={{ background: C.lavbg, color: C.ind2 }}>COMING SOON</span>}
                                                {s.kicker}
                                            </div>
                                            {s.title && (s.quote
                                                ? <p className="font-serif text-2xl md:text-[32px] leading-snug mt-3">{s.title}</p>
                                                : <h3 className="font-serif text-2xl md:text-[30px] leading-tight mt-3 mb-2">{s.title}</h3>)}
                                            {s.text && <p className="text-base leading-relaxed whitespace-pre-line" style={{ color: th.dark ? C.lav2 : "#4B5563" }}>{s.text}</p>}
                                            {s.button_label && (
                                                <div className="mt-5"><Act label={s.button_label} link={s.button_link} ctx={ctx} {...(s.button_link === "register" ? amber : th.dark ? { className: `${BTN} border text-white`, style: { borderColor: "rgba(255,255,255,.5)" } } : ghost)} /></div>
                                            )}
                                        </div>
                                        {(s.image || s.image_mobile) ? null : pts.length > 0 ? (
                                            <div className="order-3 md:order-2 self-center grid gap-2 px-6 pb-7 md:px-12 md:py-9 md:pl-0">
                                                {pts.map((p, j) => {
                                                    const [t, d] = split(p);
                                                    return (
                                                        <div key={j} className="flex gap-3 p-3.5 border" style={th.dark ? { background: "rgba(255,255,255,.07)", borderColor: "rgba(255,255,255,.14)" } : { background: C.cream, borderColor: "#E5E7EB" }}>
                                                            <span className="font-bold" style={{ color: th.dark ? C.lav2 : C.lav }}>✓</span>
                                                            <div><b className="block" style={{ color: th.dark ? "#fff" : C.ind }}>{t}</b>{d && <span className="text-[13px]" style={{ color: th.dark ? C.lav2 : "#4B5563" }}>{d}</span>}</div>
                                                        </div>
                                                    );
                                                })}
                                            </div>
                                        ) : s.icon ? (
                                            <div className="hidden md:flex md:order-2 items-center justify-center text-[96px]" aria-hidden>{s.icon}</div>
                                        ) : <div className="hidden md:block" />}
                                    </div>
                                );
                            })}
                        </div>
                    </div>
                    {slides.length > 1 && (
                        <div className="flex items-center justify-center gap-3.5 mt-4">
                            <button type="button" onClick={() => { go(cur - 1); paused.current = true; }} className="w-9 h-9 rounded-full border border-[#E5E7EB] bg-white flex items-center justify-center" aria-label="Previous" style={{ color: C.ind }}><ChevronLeft className="w-4 h-4" /></button>
                            <div className="flex gap-2">{slides.map((_, i) => <button key={i} type="button" onClick={() => { go(i); paused.current = true; }} aria-label={`Slide ${i + 1}`} className={`h-2.5 rounded-full transition-all ${i === cur ? "w-7" : "w-2.5"}`} style={{ background: i === cur ? C.ind : "#C9C4F5" }} />)}</div>
                            <button type="button" onClick={() => { go(cur + 1); paused.current = true; }} className="w-9 h-9 rounded-full border border-[#E5E7EB] bg-white flex items-center justify-center" aria-label="Next" style={{ color: C.ind }}><ChevronRight className="w-4 h-4" /></button>
                        </div>
                    )}
                </div>
            </Wrap>
        </Section>
    );
}

/* 3 — the live workshop: facts + price card (words from the workshop's Price card settings) */
function WorkshopCard({ b, ctx, band }) {
    const ws = ctx.ws;
    if (!ws) return null;
    const t = ws.tier;
    const top = Math.max(0, ...(ws.ladder || []).map((x) => Number(x.price || 0)));
    const pc = ws.price_card || {};
    const vars = t ? { tier: t.name, price: formatINR(t.price), standard: formatINR(top), saving: top > t.price ? formatINR(top - t.price) : "",
        next_tier: ws.next_tier?.name || "", next_price: ws.next_tier ? formatINR(ws.next_tier.price) : "",
        price2: t.price2 ? formatINR(t.price2) : "", price3: t.price3 ? formatINR(t.price3) : "" } : {};
    const fill = (x) => fillCard(x, vars);
    const facts = [["Date", fmtDate(ws.date)], ["Time", ws.time_text], ["Venue", ws.venue], ["Seats", String(ws.seats_text ?? "Limited to {seats}").replace("{seats}", ws.capacity)]].filter((f) => f[1]);
    const stateText = { sold_out: pc.sold_out || "Sold out", closed: pc.closed || "Bookings closed", not_published: "Not open yet" }[ws.state];
    return (
        <Section id={b.id} band={band}>
            <Wrap>
                <Eyebrow className="text-center">{b.eyebrow}</Eyebrow>
                <H2 className="text-center !mb-6">{b.title}</H2>
                <div className="grid md:grid-cols-[1.25fr_.9fr] border-2 bg-white shadow-[0_24px_60px_rgba(42,33,99,.16)]" style={{ borderColor: C.ind }} data-testid="academy-workshop-card">
                    <div className="p-6 md:p-9">
                        <span className="inline-flex items-center gap-1.5 bg-[#16A34A] text-white text-[10px] font-bold tracking-wider px-2.5 py-1 rounded-full"><span className="w-1.5 h-1.5 rounded-full bg-white animate-pulse" />{ws.state === "open" ? "LIVE · ENROLLING NOW" : "COMING UP"}</span>
                        <h3 className="font-serif text-[26px] md:text-[34px] leading-tight mt-3 mb-2" style={{ color: C.ind }}>{ws.title}</h3>
                        {ws.lead && <p className="text-base leading-relaxed text-[#4B5563]">{ws.lead}</p>}
                        <div className="grid grid-cols-2 gap-2.5 mt-5">
                            {facts.map(([k, v]) => <div key={k} className="border border-[#E5E7EB] px-3.5 py-2.5 text-[13px] text-[#6B7280]" style={{ background: C.cream }}>{k}<b className="block text-[15px] mt-0.5" style={{ color: C.ind }}>{v}</b></div>)}
                        </div>
                        {b.details_label && <a href={`#${b.id}-details`} onClick={(e) => { e.preventDefault(); document.querySelector("[data-academy-subnav]")?.scrollIntoView({ behavior: "smooth" }); }} className={`${BTN} border mt-5 !py-2.5 text-sm`} style={{ borderColor: C.ind, color: C.ind }}>{b.details_label} ↓</a>}
                    </div>
                    <div className="p-6 md:p-8 text-white flex flex-col" style={{ background: C.ind }}>
                        {t && ws.state !== "sold_out" ? (
                            <>
                                {/* The seat offer, as big as the Book button (store's request, Dec 2026). */}
                                {fill(pc.badge) && <span className="w-full flex items-center justify-center gap-2.5 bg-[#16A34A] text-white text-[15px] md:text-base font-bold tracking-wider px-5 py-3.5 uppercase" data-testid="academy-offer-badge"><span className="w-2.5 h-2.5 rounded-full bg-white animate-pulse" />{fill(pc.badge)}</span>}
                                <div className="font-serif text-[48px] md:text-[54px] leading-none mt-3.5 mb-1">{formatINR(t.price)}{pc.show_strike !== false && top > t.price && <span className="text-lg line-through ml-2" style={{ color: "#A9A3D9" }}>{formatINR(top)}</span>}</div>
                                {fill(pc.save_text) && <div className="text-sm text-[#FCD34D]">{fill(pc.save_text)}</div>}
                                {fill(pc.group_text) && <div className="mt-3 pt-3 border-t border-white/15 text-sm" style={{ color: C.lav2 }}>{fill(pc.group_text)}</div>}
                                {(fill(pc.soon_title) || fill(pc.soon_text)) && <div className="my-4 px-3.5 py-3 border border-[#FCD34D]/45 bg-[#FCD34D]/[.08] text-sm">{fill(pc.soon_title) && <b>{fill(pc.soon_title)}</b>} {fill(pc.soon_text) && <span style={{ color: C.lav2 }}>{fill(pc.soon_text)}</span>}</div>}
                                {ws.few_left ? <span className="self-start mb-3 bg-[#FEF2F2] text-[#B91C1C] text-xs font-bold px-2.5 py-1 rounded-full" data-testid="academy-few-left">Only {ws.few_left} seat{ws.few_left === 1 ? "" : "s"} left</span> : null}
                                {ctx.canBook && <button type="button" onClick={() => ctx.openReg()} className={`${BTN} bg-[#F59E0B] mt-auto w-full`} style={{ color: C.ind }} data-testid="academy-register">{fill(pc.button) || "Register now"}</button>}
                                {fill(pc.swap_text) && <div className="text-sm text-center mt-2.5" data-testid="academy-swap">{fill(pc.swap_text)}</div>}
                                <div className="text-xs text-center mt-2.5" style={{ color: C.lav2 }}>Up to {ws.max_per_booking || 10} attendees per booking · pay securely by Razorpay</div>
                            </>
                        ) : <div className="font-serif text-3xl py-6">{stateText || "Bookings closed"}</div>}
                    </div>
                </div>
            </Wrap>
        </Section>
    );
}

/* Photo beside the name, bio cut at three lines: a tall card per speaker pushed
   the rest of the page away, on phones most of all (29 Dec 2026). The whole bio
   stays in the page's HTML, for search engines and screen readers. */
function SpeakerCard({ p }) {
    const [open, setOpen] = useState(false);
    const long = (p.bio || "").length > 200;
    return (
        <div className="w-full sm:w-[400px] border-2 p-5 self-start text-left shadow-[0_14px_34px_rgba(42,33,99,.16)]" style={{ background: `linear-gradient(180deg, ${C.lavbg} 0, #FFFFFF 110px)`, borderColor: C.ind }}>
            <div className="flex items-center gap-4">
                {p.photo ? <img src={img(p.photo)} alt={p.name} className="w-20 h-20 rounded-full shrink-0 object-cover border-[3px] border-white" style={{ boxShadow: `0 0 0 2px ${C.lav}` }} loading="lazy" />
                    : <div className="w-20 h-20 rounded-full shrink-0 flex items-center justify-center font-serif text-2xl text-white border-[3px] border-white" style={{ background: C.ind, boxShadow: `0 0 0 2px ${C.lav}` }} aria-hidden="true">{initials(p.name)}</div>}
                <div className="min-w-0">
                    <b className="text-[18px] leading-tight" style={{ color: C.ind }}>{p.name}</b>
                    {p.tentative && <div className="text-xs font-semibold text-[#B45309]">Not confirmed: only staff see this</div>}
                    {(p.role || p.org) && <div className="text-[13px] leading-snug text-[#4B5563] mt-0.5">{[p.role, p.org].filter(Boolean).join(", ")}</div>}
                </div>
            </div>
            {p.topic && <div className="text-sm mt-2" style={{ color: C.ind2 }}>{p.topic}</div>}
            {p.bio && <p className={`text-sm text-[#374151] mt-3 leading-relaxed ${long && !open ? "line-clamp-3" : ""}`}>{p.bio}</p>}
            {(long || p.link) && (
                <div className="flex gap-4 mt-2 text-sm font-semibold" style={{ color: C.ind2 }}>
                    {long && <button type="button" className="underline py-1" aria-expanded={open} onClick={() => setOpen(!open)} data-testid="academy-speaker-more">{open ? "Show less" : "Read more"}</button>}
                    {p.link && <a href={p.link} target="_blank" rel="noopener noreferrer" className="underline py-1">View profile</a>}
                </div>
            )}
        </div>
    );
}

/* Who teaches it, right under the price: Admin → Academy workshops → Speakers.
   Nothing until a name is entered there, so no placeholder can reach a customer. */
function Speakers({ ctx }) {
    const people = realPeople(ctx.ws?.trainers);
    if (!people.length) return null;
    // Editable above the list in Admin → Speakers; a line left empty is not shown.
    const head = ctx.ws.speakers_head || { title: "Your speakers", text: "Learn from people who work with the DPDP Act" };
    return (
        <Section id="speakers" band="white">
            <Wrap>
                {head.title && <Eyebrow className="text-center">{head.title}</Eyebrow>}
                {head.text && <H2 className="text-center">{head.text}</H2>}
                <div className="flex flex-wrap justify-center gap-4 mt-6" data-testid="academy-speakers">
                    {people.map((p, i) => <SpeakerCard key={i} p={p} />)}
                </div>
            </Wrap>
        </Section>
    );
}

/* the sticky section menu (from sections that have a menu label) */
function SubNav({ items, ctx }) {
    const [on, setOn] = useState(items[0]?.id);
    useEffect(() => {
        if (typeof IntersectionObserver === "undefined") return undefined;
        const obs = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) setOn(e.target.id); }), { rootMargin: "-40% 0px -55% 0px" });
        items.forEach((it) => { const el = document.getElementById(it.id); if (el) obs.observe(el); });
        return () => obs.disconnect();
    }, [items]);
    return (
        <div data-academy-subnav className="sticky top-20 z-30 bg-white/95 backdrop-blur border-b border-[#E5E7EB]">
            <div className="max-w-[1180px] mx-auto px-3 md:px-7 flex items-center gap-1 overflow-x-auto [scrollbar-width:none]">
                {items.map((it) => (
                    <a key={it.id} href={`#${it.id}`} className="whitespace-nowrap px-3 py-3.5 text-sm border-b-2" style={on === it.id ? { color: C.ind, borderColor: C.ind, fontWeight: 600 } : { color: "#4B5563", borderColor: "transparent" }}>{it.nav}</a>
                ))}
                {ctx.canBook && <button type="button" onClick={() => ctx.openReg()} className="ml-auto shrink-0 bg-[#F59E0B] px-4 py-2 text-sm font-semibold my-1.5" style={{ color: C.ind }}>Register</button>}
            </div>
        </div>
    );
}

/* Why DPDP · why now — headline + side box + one comparison table (one column at a time on phones) */
function Comparison({ b, ctx, band }) {
    const rows = b.rows || [];
    // No row uses the first ("Aspect") column -> don't draw it (it left a wide empty column).
    const hasAspect = rows.some((r) => (r.aspect || "").trim());
    return (
        <Section id={b.id} band={band}>
            <Wrap>
                <div className="grid md:grid-cols-[1.3fr_.9fr] gap-5 md:gap-8 items-start mb-6">
                    <div><Eyebrow>{b.eyebrow}</Eyebrow><H2>{b.title}</H2>{b.text && <p className="text-[#4B5563] leading-relaxed">{b.text}</p>}</div>
                    {(b.now_title || (b.timeline || []).length || b.penalty) && (
                        <div className="border border-[#FECACA] bg-[#FEF2F2] p-4 md:p-5">
                            <div className="text-[11px] tracking-[0.2em] uppercase font-bold text-[#B91C1C]">{b.now_title}</div>
                            {(b.timeline || []).length > 0 && (
                                <div className="flex my-2.5 border border-[#FECACA] bg-white">
                                    {b.timeline.map((x, i) => <span key={i} className={`flex-1 px-2.5 py-2 text-xs text-[#6B7280] ${i ? "border-l border-[#FECACA]" : ""} ${x.hot ? "bg-[#FFF7ED]" : ""}`}><b className="block text-[15px]" style={{ color: x.hot ? "#B91C1C" : C.ind }}>{x.big}</b>{x.small}</span>)}
                                </div>
                            )}
                            {b.penalty && <div className="text-sm [&_b]:text-[#B91C1C]"><Rich text={b.penalty} /></div>}
                            {b.note && <div className="text-xs text-[#6B7280] mt-1">{b.note}</div>}
                        </div>
                    )}
                </div>
                {rows.length > 0 && (
                    <>
                        {/* Phones: each row stacked, before then after. It was two tabs opening on
                            "Before", so what people LEARN was behind a tap only 4 made (Dec 2026). */}
                        <table className="w-full border-collapse bg-white border border-[#E5E7EB] text-sm" data-testid="academy-comparison">
                            <thead className="hidden md:table-header-group"><tr className="bg-[#F5F7FA]" style={{ color: C.ind }}>
                                {hasAspect && <th className="p-3 text-left" />}
                                <th className="p-3 text-left">{b.before_label}<small className="block font-normal text-[11px] text-[#6B7280]">{b.before_sub}</small></th>
                                <th className="p-3 text-left">{b.after_label}<small className="block font-normal text-[11px] text-[#6B7280]">{b.after_sub}</small></th>
                            </tr></thead>
                            <tbody>
                                {rows.map((r, i) => (
                                    <tr key={i} className="border-t border-[#E5E7EB] align-top block md:table-row">
                                        {hasAspect && <td className="block md:table-cell p-3 pb-0 md:pb-3 font-semibold md:w-[16%]" style={{ color: C.ind }}>{r.aspect}</td>}
                                        <td className={`block md:table-cell px-3 pt-3 pb-2 md:p-3 text-[#6B7280] md:text-inherit ${hasAspect ? "" : "md:w-[38%]"}`}><span className="md:hidden block text-[11px] font-semibold uppercase tracking-wide">{b.before_label}</span><span className="text-[#DC2626]">✕ </span>{r.before}</td>
                                        <td className="block md:table-cell p-3 bg-[#F0FDF4]"><span className="md:hidden block text-[11px] font-semibold uppercase tracking-wide text-[#15803D]">{b.after_label}</span><span className="text-[#15803D] font-bold">✓ </span>{r.after}</td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </>
                )}
                <CtaBox b={b} ctx={ctx} />
            </Wrap>
        </Section>
    );
}

function CtaBox({ b, ctx }) {
    const act = <Act label={b.cta_label} link={b.cta_link} ctx={ctx} want={/team/i.test(b.cta_label || "") ? 3 : 0} {...(b.cta_link === "register" ? amber : solid)} />;
    if (!b.cta_title && !b.cta_label) return null;
    return (
        <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 bg-white border border-[#E5E7EB] border-l-4 px-5 py-4 mt-7" style={{ borderLeftColor: C.lav }}>
            <div><b className="text-[17px]" style={{ color: C.ind }}>{b.cta_title}</b>{b.cta_text && <div className="text-sm text-[#4B5563]">{b.cta_text}</div>}</div>
            {act}
        </div>
    );
}

/* Cards / list — numbered (outcomes), cards (who), tiles */
function ListBlock({ b, ctx, band }) {
    const items = b.items || [];
    const cols = { 2: "md:grid-cols-2", 3: "md:grid-cols-3", 4: "md:grid-cols-4" }[b.columns] || "md:grid-cols-3";
    return (
        <Section id={b.id} band={band}>
            <Wrap>
                <Eyebrow>{b.eyebrow}</Eyebrow><H2>{b.title}</H2>{b.text && <p className="text-[#4B5563] mb-6 max-w-[720px] whitespace-pre-line">{b.text}</p>}
                <div className={`grid ${b.style === "numbered" ? "grid-cols-1" : "grid-cols-2"} ${cols} gap-3 md:gap-4 ${b.text ? "" : "mt-5"}`}>
                    {items.map((it, i) => b.style === "numbered" ? (
                        <div key={i} className="relative bg-white border border-[#E5E7EB] py-4 pr-4 pl-16">
                            <span className="absolute left-4 top-4 w-8 h-8 rounded-full text-white text-sm font-bold flex items-center justify-center" style={{ background: C.ind }}>{i + 1}</span>
                            <b className="block mb-0.5" style={{ color: C.ind }}>{it.title}</b><span className="text-sm text-[#4B5563]">{it.text}</span>
                        </div>
                    ) : (
                        <div key={i} className={`bg-white border p-3.5 md:p-5 flex ${b.style === "tiles" ? "flex-col" : "flex-col md:flex-row"} gap-2 md:gap-3.5 items-start`} style={{ borderColor: C.lav }}>
                            {it.icon && <span className="w-10 h-10 rounded-full flex items-center justify-center text-lg shrink-0" style={{ background: C.lavbg }}>{it.icon}</span>}
                            <div>
                                {it.badge && <div className="text-[10px] font-bold tracking-wider uppercase text-[#15803D]">{it.badge}</div>}
                                <h3 className="font-semibold text-[15px] md:text-base mb-1" style={{ color: C.ind }}>{it.title}</h3>
                                {it.text && <p className="hidden md:block text-sm text-[#4B5563] leading-relaxed">{it.text}</p>}
                            </div>
                        </div>
                    ))}
                </div>
                <CtaBox b={b} ctx={ctx} />
            </Wrap>
        </Section>
    );
}

/* What you get — the workshop's own benefits list */
function Benefits({ b, ctx, band }) {
    const items = ctx.ws?.benefits || [];
    if (!items.length) return null;
    return (
        <Section id={b.id} band={band}>
            <Wrap>
                <Eyebrow>{b.eyebrow}</Eyebrow><H2>{b.title}</H2>{b.text && <p className="text-[#4B5563] mb-6">{b.text}</p>}
                <div className={`grid grid-cols-2 gap-2.5 md:gap-3.5 ${items.length > 6 ? "lg:grid-cols-4" : "md:grid-cols-3"}`}>
                    {items.map((x, i) => (
                        <div key={i} className={`border p-3.5 md:p-5 ${x.badge ? "border-[#16A34A] bg-[#F0FDF4]" : "border-[#E5E7EB] bg-white"}`}>
                            {x.badge && <div className="text-[10px] font-bold tracking-wider uppercase text-[#15803D]">{x.badge}</div>}
                            <h4 className="font-semibold text-[15px] mt-1 mb-1" style={{ color: C.ind }}>{x.title}</h4>
                            <p className="hidden md:block text-[13px] text-[#4B5563] leading-relaxed">{x.text}</p>
                        </div>
                    ))}
                </div>
            </Wrap>
        </Section>
    );
}

/* Certificate — design shown in text, with the Academy logo */
function Certificate({ b, ctx, band }) {
    const ws = ctx.ws || {};
    // Empty "Faculty" lines are filled with the confirmed speakers ticked "Signs the certificate".
    const signing = realPeople(ws.trainers).filter((p) => p.signs && !p.tentative).map((p) => p.name);
    const signatories = (b.signatories || []).map((s) => (/^faculty name$/i.test(s.name || "") ? { ...s, name: "" } : s))
        .map((s) => (!s.name && /faculty|speaker|trainer/i.test(s.role || "") && signing.length ? { ...s, name: signing.shift() } : s));
    const body = String(b.cert_body || "").replace("{workshop}", ws.title || "").replace("{date}", ws.date ? fmtDate(ws.date) : "").replace("{venue}", ws.venue || "");
    return (
        <Section id={b.id} band={band}>
            <Wrap className="grid md:grid-cols-[1.2fr_.8fr] gap-8 md:gap-10 items-center">
                <div className="relative bg-white text-center p-6 md:px-11 md:py-10 border-[7px] md:border-[10px] shadow-[0_20px_50px_rgba(0,0,0,.14)]" style={{ borderColor: C.ind, outline: `1px solid ${C.lav}`, outlineOffset: -16, color: C.ind }} data-testid="academy-certificate">
                    <img src={ctx.logo} alt="" className="h-14 md:h-16 w-auto mx-auto mb-1" />
                    <div className="font-serif text-2xl md:text-[32px] mt-2">{b.cert_title}</div>
                    <div className="text-[13px] text-[#6B7280]">This is to certify that</div>
                    <div className="font-serif italic text-[22px] md:text-[28px] border-b border-[#CBD5E1] inline-block px-7 pb-1 my-3">{b.sample_name}</div>
                    <div className="text-sm leading-relaxed max-w-[500px] mx-auto">{body}</div>
                    {/* Signatures: first on the left, last on the right, any between spaced evenly. */}
                    {(b.signatories || []).length > 0 && (
                        <div className="flex flex-col md:flex-row md:justify-between gap-4 mt-7 text-xs">
                            {signatories.map((s, j) => <div key={j} className="md:w-[30%] border-t border-[#94A3B8] pt-1.5"><b>{s.name || "\u00a0"}</b>{s.role && <><br />{s.role}</>}</div>)}
                        </div>
                    )}
                </div>
                <div>
                    <Eyebrow>{b.eyebrow}</Eyebrow><H2>{b.title}</H2>
                    <ul className="my-4">{lines(b.points).map((p, i) => <li key={i} className="relative pl-6 py-1.5 text-[15px]"><span className="absolute left-0 text-[#15803D] font-bold">✓</span>{p}</li>)}</ul>
                    <Act label={b.cta_label} link={b.cta_link} ctx={ctx} {...amber} />
                </div>
            </Wrap>
        </Section>
    );
}

/* Agenda from the workshop (speakers have their own section, Speakers) — "coming soon" while there's none (or it's hidden on the workshop) */
function Agenda({ b, ctx, band }) {
    const ws = ctx.ws || {};
    const hidden = (ws.layout || []).some((x) => x.key === "agenda" && x.on === false);
    const agenda = hidden ? [] : ws.agenda || [];
    if (!agenda.length) {
        if (!b.soon_title) return null;
        return (
            <Section id={b.id} band={band}><Wrap narrow><div className="bg-white border border-dashed p-8 text-center" style={{ borderColor: C.lav }}>
                <Eyebrow>{b.eyebrow}</Eyebrow><H2>{b.soon_title}</H2>{b.soon_text && <p className="text-[#4B5563] max-w-[620px] mx-auto">{b.soon_text}</p>}
            </div></Wrap></Section>
        );
    }
    return (
        <Section id={b.id} band={band}>
            <Wrap narrow>
                {agenda.length > 0 && (
                    <div><Eyebrow>{b.eyebrow}</Eyebrow><H2>{b.title}</H2>
                        <div className="border-l-2 ml-2 mt-5" style={{ borderColor: C.lav }}>
                            {agenda.map((s, i) => <div key={i} className="relative pl-6 pb-5"><span className="absolute -left-[7px] top-1 w-3 h-3 rounded-full" style={{ background: C.lav }} /><span className="text-xs font-bold" style={{ color: C.lav }}>{s.time}</span><b className="block my-0.5" style={{ color: C.ind }}>{s.title}</b>{s.text && <p className="text-sm text-[#4B5563]">{s.text}</p>}{s.speaker && <span className="text-sm text-[#4B5563]">{s.speaker}</span>}</div>)}
                        </div>
                    </div>
                )}
            </Wrap>
        </Section>
    );
}

function Faq({ b, ctx, band }) {
    const ws = ctx.ws || {};
    const hidden = (ws.layout || []).some((x) => x.key === "faq" && x.on === false);
    const qs = [...(b.items || []), ...(b.include_workshop && !hidden ? ws.faqs || [] : [])];
    const terms = b.show_terms && !hidden ? ws.terms : "";
    if (!qs.length && !terms) return null;
    return (
        <Section id={b.id} band={band}>
            <Wrap narrow>
                <Eyebrow>{b.eyebrow}</Eyebrow><H2 className="mb-5">{b.title}</H2>
                {qs.map((f, i) => <details key={i} open={i === 0} className="bg-white border border-[#E5E7EB] px-4 py-3.5 mb-2.5"><summary className="cursor-pointer font-semibold" style={{ color: C.ind }}>{f.q}</summary><p className="text-[#4B5563] mt-2.5 whitespace-pre-line">{f.a}</p></details>)}
                {terms && <details id="workshop-terms" className="bg-white border border-[#E5E7EB] px-4 py-3.5 scroll-mt-36"><summary className="cursor-pointer font-semibold" style={{ color: C.ind }}>Terms &amp; Conditions</summary><p className="text-[#4B5563] mt-2.5 whitespace-pre-line text-sm">{terms}</p></details>}
            </Wrap>
        </Section>
    );
}

function Cta({ b, ctx }) {
    const dark = b.theme !== "white";
    return (
        <section id={b.id} className={`py-14 md:py-16 text-center scroll-mt-36 ${dark ? "text-white" : "bg-white border-y border-[#E5E7EB]"}`} style={dark ? { background: `linear-gradient(135deg, ${C.ind}, #4A3FA8)` } : undefined}>
            <Wrap narrow>
                <Eyebrow light={dark}>{b.eyebrow}</Eyebrow>
                <H2 light={dark}>{b.title}</H2>
                {b.text && <p className="text-base md:text-lg mt-3 mb-6 max-w-[640px] mx-auto" style={{ color: dark ? C.lav2 : "#4B5563" }}>{b.text}</p>}
                <Act label={b.button_label} link={b.button_link} ctx={ctx} {...amber} />
            </Wrap>
        </section>
    );
}

function Waitlist({ b, band }) {
    const { website, setWebsite, shield } = useFormShield();
    const { user } = useAuth();
    const [email, setEmail] = useState("");
    // Signed-in: their email is filled in, so opting in to Academy news is one click
    // (it goes through the normal newsletter sign-up and its confirmation — that IS the consent).
    useEffect(() => { if (user?.email && !email) setEmail(user.email); }, [user?.email]); // eslint-disable-line react-hooks/exhaustive-deps
    const [state, setState] = useState("");
    const submit = async (e) => {
        e.preventDefault();
        if (!email) return;
        setState("busy");
        try { await subscribeNewsletter(email, "academy-waitlist", shield()); setState("done"); toast.success("You're on the list — we'll email you when enrolment opens."); }
        catch { setState(""); toast.error("Could not sign you up. Please try again."); }
    };
    return (
        <Section id={b.id} band={band}>
            <Wrap className="grid md:grid-cols-2 gap-6 items-center">
                <div><Eyebrow>{b.eyebrow}</Eyebrow><H2>{b.title}</H2>{b.text && <p className="text-[#4B5563]">{b.text}</p>}</div>
                {state === "done" ? <p className="text-[#15803D] font-semibold">✓ You're on the list.</p> : (
                    <form onSubmit={submit} className="flex gap-2 max-w-[460px]">
                        <HoneypotField value={website} onChange={setWebsite} />
                        <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@firm.com" className="flex-1 min-w-0 px-3 py-3 border border-[#D1D5DB] text-sm" aria-label="Email" />
                        <button type="submit" disabled={state === "busy"} className={`${BTN} text-white !py-3 disabled:opacity-60`} style={{ background: C.ind }}>{b.button_label || "Notify me"}</button>
                    </form>
                )}
            </Wrap>
        </Section>
    );
}

function ImageBlock({ b, ctx, band }) {
    if (!b.image) return null;
    const w = { full: "max-w-none px-0", narrow: "max-w-[700px]", wide: "" }[b.width] || "";
    const pic = <img src={img(b.image)} alt={b.alt || ""} className="w-full h-auto" loading="lazy" />;
    return (
        <Section id={b.id} band={band}>
            <div className={b.width === "full" ? "" : `${w || "max-w-[1180px]"} mx-auto px-5 md:px-7`}>
                {b.link ? <Act label={pic} link={b.link} ctx={ctx} className="block" /> : pic}
                {b.caption && <p className="text-sm text-[#6B7280] mt-2 text-center">{b.caption}</p>}
            </div>
        </Section>
    );
}

/* desktop: the indigo strip at the bottom with the highlighted price; phones: the Register bar above the bottom tray */
function StickyStrip({ ws, onRegister, hidden }) {
    const [closed, setClosed] = useState(false);
    if (hidden || closed || !ws.tier || ws.state === "sold_out") return null;
    const t = ws.tier;
    const top = Math.max(0, ...(ws.ladder || []).map((x) => Number(x.price || 0)));
    return (
        <>
            <div className="hidden md:flex fixed inset-x-0 bottom-0 z-30 items-center justify-center gap-4 pl-6 pr-28 py-2.5 border-t shadow-[0_-6px_20px_rgba(42,33,99,.12)]" style={{ background: C.lavbg, borderColor: C.lav2, color: C.ind }} data-testid="academy-strip">
                <span className="text-[15px]" style={{ color: C.ind2 }}>🎓 <b style={{ color: C.ind }}>Now enrolling</b> · {ws.title.split("—")[0].trim()} · {fmtDate(ws.date)} · {t.name}</span>
                <span className="bg-[#F59E0B] font-extrabold text-xl px-3 py-0.5 rounded" style={{ color: C.ind }}>{formatINR(t.price)}</span>
                {top > t.price && <><span className="line-through text-[#8B85C9]">{formatINR(top)}</span><span className="bg-[#16A34A] text-white text-[11px] font-bold px-2 py-1 rounded-full">SAVE {formatINR(top - t.price)}</span></>}
                <button type="button" onClick={onRegister} className="font-bold px-4 py-2 text-sm text-white" style={{ background: C.ind }}>Register →</button>
                <button type="button" onClick={() => setClosed(true)} className="absolute right-[86px] text-lg" style={{ color: C.ind2 }} aria-label="Hide">×</button>
            </div>
            <div className="md:hidden fixed left-2 right-[84px] z-30 border shadow-lg flex items-center gap-2 px-3 py-2" style={{ bottom: "calc(var(--tray-h, 0px) + 0.5rem)", background: C.lavbg, borderColor: C.lav2 }} data-testid="academy-mbar">
                <div className="flex-1 min-w-0 leading-tight"><b className="text-lg" style={{ color: C.ind }}>{formatINR(t.price)}</b>{top > t.price && <span className="text-xs line-through text-[#9CA3AF] ml-1.5">{formatINR(top)}</span>}<div className="text-[11px] text-[#6B7280]">{t.name} · {seatPrice(t, 3) < t.price ? `3+: ${formatINR(seatPrice(t, 3))} each` : "on now"}</div></div>
                <button type="button" onClick={onRegister} className="bg-[#F59E0B] px-3.5 py-2 text-sm font-semibold" style={{ color: C.ind }}>Register</button>
            </div>
        </>
    );
}
