import React, { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { ChevronDown, ChevronUp, Lock, Plus, X } from "lucide-react";
import { api, formatApiError, formatINR } from "../../lib/api";
import { loadRazorpay } from "../../lib/razorpay";
import { attendeeLines, bookingTotal, seatPrice, EMAIL_RE, GSTIN_RE, WA_RE, INDIAN_STATES, OUTSIDE_INDIA, PIN_RE, POSTAL_RE } from "../../lib/workshopPrice";
import { errorProps, EventIntro, EventLine, Field, FieldError, inputClass, Opt, PreviewTools, SCROLL_ROOM } from "./formParts";
import { academyStarted, trackAcademy, trackAcademyOnce } from "../../lib/academyTrack";
import { useAuth } from "../../context/AuthContext";

/*
 * Workshop registration as a pop-up (Academy page v2, Dec 2026). Same rules and
 * the same booking API as the form on today's workshop page (backend/workshops.py):
 * the server prices the booking and Razorpay charges the SERVER total.
 *
 *   1 You (name, email, WhatsApp of each attendee — nothing else) →
 *   2 Books (per attendee, optional; no such step if the workshop has none) →
 *   3 Address & pay (each attendee's address, billing name, GSTIN, T&C, Pay)
 *
 * Only state (it decides CGST+SGST or IGST) and PIN are asked since 28 Dec 2026: books are
 * handed over at the workshop, so nothing is posted and a street address was 2 more boxes
 * per person for no use.
 * They are asked LAST (Dec 2026): of 52 people who opened the form from an
 * email, none got past a first step that wanted eight fields each. It is still
 * required for every attendee — the server refuses a booking without it.
 *
 * Desktop: a centred window with the price breakup beside the form.
 * Phones: a full-screen sheet; total + Continue fixed at the bottom; the breakup is
 * one tap away. Esc, × or a click outside closes it — what was typed is kept
 * (the component stays mounted). `preview`: an admin on a hidden workshop —
 * Pay is off and the test-email tools show instead.
 */
const C = { ind: "#2A2163", ind2: "#3B2F86", lav: "#7C73D9", lavbg: "#EEECFB" };
const EMPTY = () => ({ name: "", email: "", whatsapp: "", org: "", address: { state: "", pin: "" }, books: [], ebooks: [] });

// The address belongs to step 3, everything else about a person to step 1. An error
// key is "<attendee index>.<field>", so this is what decides which step shows it.
const DETAIL_KEY = /^\d+\.(name|email|whatsapp)$/;
const sameAsFirst = (list) => list.map((a, i) => (i ? { ...a, address: { ...list[0].address } } : a));

// asPage (Dec 2026): the same form as a full page at /academy/register — a link people can share.
// It opens with the event itself (EventIntro), because someone arriving from an email or a
// shared link hasn't seen the Academy page. The pop-up opens over that page, so one line does.
export default function RegisterModal({ ws, preview = false, open, onClose, want = 0, asPage = false }) {
    const navigate = useNavigate();
    const tier = ws?.tier;
    const max = ws?.max_per_booking || 10;
    const books = ws?.addons?.books || [];
    const ebooks = ws?.addons?.ebooks || [];
    const hasBooks = books.length > 0;
    const [step, setStep] = useState(1);
    const [people, setPeople] = useState([EMPTY()]);
    const [openIdx, setOpenIdx] = useState(0);
    const [same, setSame] = useState(false);             // "Same address for all attendees"
    const [billing, setBilling] = useState({ name: "", gstin: "" });
    const [consent, setConsent] = useState(false);       // box 1 — required
    const [waOptIn, setWaOptIn] = useState(false);       // box 2 — optional
    const [partnerOptIn, setPartnerOptIn] = useState(false); // box 3 — optional
    const [remind, setRemind] = useState(false);         // step 1 — optional: one reminder if they stop here
    const [errors, setErrors] = useState({});
    const [paying, setPaying] = useState(false);
    const [showSum, setShowSum] = useState(false);
    const [jump, setJump] = useState(null);              // { key } of the field to take the person to
    const held = useRef(null);
    const body = useRef(null);

    // EVERY change to the list goes through here. While "same address" is ticked, attendee 1's
    // address is written into the others rather than worked out when paying, so what is on
    // screen, what is priced and what is sent are one list. It also means adding someone gives
    // them the address, and removing attendee 1 leaves the next person already holding it.
    const change = (fn) => setPeople((p) => (same ? sameAsFirst(fn(p)) : fn(p)));

    // "Book for my team" opens it with that many attendees.
    useEffect(() => {
        if (open && want > people.length) change((p) => [...p, ...Array.from({ length: Math.min(want, max) - p.length }, EMPTY)]);
        if (open) setStep(1);
    }, [open, want]); // eslint-disable-line react-hooks/exhaustive-deps
    // Lock the page behind it; Esc closes.
    useEffect(() => {
        if (!open || asPage) return undefined;
        const prev = document.body.style.overflow;
        document.body.style.overflow = "hidden";
        const onKey = (e) => { if (e.key === "Escape") onClose(); };
        window.addEventListener("keydown", onKey);
        return () => { document.body.style.overflow = prev; window.removeEventListener("keydown", onKey); };
    }, [open, onClose, asPage]);
    // Insights: how far people get (registration page -> Books -> Review & pay -> Pay). Not in staff preview.
    const { isAuthenticated } = useAuth();
    useEffect(() => {
        if (!open || preview) return;
        if (step === 1) trackAcademyOnce("visit", "register", isAuthenticated);
        if (step === 2) trackAcademyOnce("step", "books", isAuthenticated);
        if (step === 3) trackAcademyOnce("step", "review", isAuthenticated);
    }, [open, preview, step, isAuthenticated]);
    useEffect(() => {
        if (asPage) { if (typeof window !== "undefined") window.scrollTo({ top: 0 }); }
        else if (body.current) body.current.scrollTop = 0;
    }, [step, asPage]);
    // Take the person to the first field that needs fixing. An effect, not a call in next()/pay():
    // the field may be on another step or inside a closed attendee, and only exists after the
    // re-render. Declared after the scroll-to-top above so that it wins when the step changes too.
    useEffect(() => {
        const el = jump && document.getElementById(`reg-${jump.key}`);
        if (!el) return;
        el.focus({ preventScroll: true });
        el.scrollIntoView({ block: "center" });
    }, [jump]);

    const n = people.length;
    const total = useMemo(() => (tier ? bookingTotal(ws, tier, people) : 0), [ws, tier, people]);
    if (!open || !ws || !tier) return null;

    // An error goes as soon as its field is edited, or a corrected field stays marked invalid.
    const clear = (...keys) => setErrors((e) => (keys.some((k) => e[k]) ? Object.fromEntries(Object.entries(e).filter(([k]) => !keys.includes(k))) : e));
    const set = (i, patch) => { change((p) => p.map((a, j) => (j === i ? { ...a, ...patch } : a))); clear(...Object.keys(patch).map((k) => `${i}.${k}`)); };
    const setAddr = (i, patch) => {
        change((p) => p.map((a, j) => (j === i ? { ...a, address: { ...a.address, ...patch } } : a)));
        // The state decides what a valid PIN / postal code looks like, so its error goes too.
        clear(...Object.keys(patch).map((k) => `${i}.${k}`), ...("state" in patch ? [`${i}.pin`] : []));
    };
    const tickSame = (on) => {
        setSame(on);
        if (!on) return;   // everyone keeps the copied address as a starting point, now editable
        setPeople(sameAsFirst);
        setErrors((e) => Object.fromEntries(Object.entries(e).filter(([k]) => !/^[1-9]\d*\./.test(k) || DETAIL_KEY.test(k))));
    };
    const add = () => { change((p) => [...p, EMPTY()]); setOpenIdx(n); };
    const remove = (i) => {
        change((p) => p.filter((_, j) => j !== i));
        setOpenIdx((o) => (o === i ? Math.max(0, i - 1) : o > i ? o - 1 : o));   // the open card stays the same person
        setErrors({});   // keyed by position, so they'd point at the wrong person now
    };
    const toggle = (i, key, kind) => change((p) => p.map((a, j) => {
        if (j !== i) return a;
        const has = a[kind].includes(key);
        const nx = { ...a, [kind]: has ? a[kind].filter((k) => k !== key) : [...a[kind], key] };
        if (kind === "books" && has) nx.ebooks = a.ebooks.filter((e) => ebooks.find((x) => x.key === e)?.for !== key);
        return nx;
    }));

    // Step 1's own fields.
    const checkDetails = () => {
        const e = {};
        const seen = new Set();
        people.forEach((a, i) => {
            if (a.name.trim().length < 2) e[`${i}.name`] = "Full name";
            if (!EMAIL_RE.test(a.email.trim())) e[`${i}.email`] = "A valid email";
            else if (seen.has(a.email.trim().toLowerCase())) e[`${i}.email`] = "Each attendee needs their own email";
            seen.add(a.email.trim().toLowerCase());
            if (!WA_RE.test(a.whatsapp.trim())) e[`${i}.whatsapp`] = "A WhatsApp number (10-digit mobile, or + country code)";
        });
        return e;
    };
    // Step 3. The rules are the server's (workshops_core.clean_address): it refuses a booking
    // in which any attendee has no address, so this can move later but not become optional.
    const checkAddresses = () => {
        const e = {};
        people.forEach((a, i) => {
            if (same && i) return;   // a copy of attendee 1's, with no fields of its own to highlight
            const ad = a.address;
            if (!ad.state) e[`${i}.state`] = "Choose the state";
            const pin = ad.pin.replace(/\s/g, "");
            if (ad.state === OUTSIDE_INDIA ? !POSTAL_RE.test(pin) : !PIN_RE.test(pin)) e[`${i}.pin`] = ad.state === OUTSIDE_INDIA ? "Postal code" : "6-digit PIN code";
        });
        return e;
    };
    const checkReview = () => {
        const e = {};
        if (billing.gstin.trim() && !GSTIN_RE.test(billing.gstin.trim().toUpperCase())) e.gstin = "15 characters, e.g. 07ABCDE1234F1Z5";
        if (!consent) e.consent = "Please accept the Terms & Conditions";
        return e;
    };

    const openCheckout = async (r) => {
        if (!(await loadRazorpay()) || !window.Razorpay) {
            toast.error("Payment library did not load. Please refresh and try again.");
            setPaying(false);
            return;
        }
        new window.Razorpay({
            key: r.key_id, amount: r.amount, currency: r.currency || "INR", order_id: r.rzp_order_id,
            name: "Oakbridge Academy", description: `${ws.title} — ${r.number}`, prefill: r.prefill, theme: { color: C.ind },
            handler: async (resp) => {
                try { await api.post("/workshops/verify", { booking_id: r.booking_id, ...resp }); } catch (err) { toast.error(formatApiError(err)); }
                held.current = null;
                onClose();
                navigate(`/academy/booking/${r.booking_id}?t=${r.token}`);
            },
            modal: { ondismiss: () => { setPaying(false); toast("Payment not completed — your seats are held for a few minutes. Press Pay to try again."); } },
        }).open();
    };

    // Show the errors and take the person to the first one — true if there were any. Keys are in
    // the order the fields appear, so the first key is the first bad field on the screen.
    const stopAt = (e, message) => {
        setErrors(e);
        const keys = Object.keys(e);
        if (!keys.length) return false;
        const key = keys.find((k) => DETAIL_KEY.test(k)) || keys[0];
        if (DETAIL_KEY.test(key)) { setStep(1); setOpenIdx(parseInt(key, 10)); }
        setShowSum(false);   // on a phone the breakup covers the form
        setJump({ key });
        toast.error(message);
        return true;
    };

    const pay = async () => {
        if (stopAt({ ...checkDetails(), ...checkAddresses(), ...checkReview() }, "Please check the highlighted details.")) return;
        if (preview) { toast("Preview — payment is switched off. Use the test tools on this step."); return; }
        trackAcademy("step", "pay", isAuthenticated);
        setPaying(true);
        const b = { slug: ws.slug, attendees: people, billing, consent: true, whatsapp_opt_in: waOptIn, partner_opt_in: partnerOptIn };
        const sig = JSON.stringify(b);
        try {
            const r = held.current?.sig === sig
                ? await api.post(`/workshops/pay/${held.current.booking.booking_id}`, null, { params: { t: held.current.booking.token } }).then((x) => x.data)
                : await api.post("/workshops/book", b).then((x) => x.data);
            held.current = { sig, booking: r };
            await openCheckout(r);
        } catch (err) {
            held.current = null;
            toast.error(formatApiError(err));
            setPaying(false);
        }
    };

    const next = () => {
        if (step === 3) { pay(); return; }
        if (step === 1 && stopAt(checkDetails(), "Please complete the highlighted details.")) return;
        setShowSum(false);
        const to = step === 1 && hasBooks ? 2 : 3;
        // Attendee 1 only: they are the one reading the notice below the form.
        const a = people[0];
        if (!preview) academyStarted({ slug: ws.slug, name: a.name.trim(), email: a.email.trim(), whatsapp: a.whatsapp.trim(), seats: n, remind, step: to === 2 ? "books" : "review" }, isAuthenticated);
        setStep(to);
    };
    const back = () => setStep(step === 3 && hasBooks ? 2 : 1);
    const stepNames = hasBooks ? ["You", "Books (optional)", "Review & pay"] : ["You", "Review & pay"];
    const shownStep = hasBooks ? step : step === 3 ? 2 : 1;
    const actionLabel = step === 3 ? (paying ? "Opening secure payment…" : `Pay ${formatINR(total)} securely`) : "Continue →";
    const sp = seatPrice(tier, n);
    const top = Math.max(0, ...(ws.ladder || []).map((x) => Number(x.price || 0)));   // the standard (highest) seat price

    const steps = (
        <ol className="flex flex-wrap gap-1.5 text-xs" data-testid="reg-steps">
            {stepNames.map((s, i) => (
                <li key={s} aria-current={i + 1 === shownStep ? "step" : undefined}
                    className={`px-2.5 py-1 rounded-full ${i + 1 === shownStep ? "text-white" : i + 1 < shownStep ? "" : "bg-[#F3F4F6] text-[#4B5563]"}`}
                    style={i + 1 === shownStep ? { background: C.ind } : i + 1 < shownStep ? { background: C.lavbg, color: C.ind2 } : undefined}>{i + 1} {s}</li>
            ))}
        </ol>
    );

    const summary = (
        <>
            <div className="px-4 py-4 text-white" style={{ background: C.ind }}>
                <div className="text-[11px] tracking-[0.2em] uppercase text-[#FCD34D] font-bold">Price breakup</div>
                <div className="font-serif text-lg mt-1">{n} seat{n === 1 ? "" : "s"} · {tier.name}{sp < tier.price ? ` group price ${formatINR(sp)} each` : ""}</div>
                {n < max && seatPrice(tier, n + 1) < sp && <div className="text-xs text-[#FCD34D] mt-1">Add {n === 1 ? "a 2nd" : "a 3rd"} attendee and every seat drops to {formatINR(seatPrice(tier, n + 1))}</div>}
            </div>
            <div className="px-4 pb-2">
                {people.map((a, i) => (
                    <div key={i}>
                        <div className="text-sm font-semibold pt-3" style={{ color: C.ind }}>{a.name.trim() || `Attendee ${i + 1}`}</div>
                        {attendeeLines(ws, tier, a, n).map((l) => (
                            <React.Fragment key={l.kind}>
                                <div className={`flex justify-between gap-3 text-sm py-1 ${l.kind === "free" ? "text-[#15803D] text-xs" : ""}`}>
                                    <span>{l.label} {l.kind !== "free" && <span className="text-[11px] text-[#6B7280]">({l.gst ? "incl. GST" : "no GST"})</span>}</span><span>{formatINR(l.amount)}</span>
                                </div>
                                {l.saving > 0 && /* The amount above already has it: a "−₹500" on the right read as one more deduction. */ <div className="text-xs text-[#15803D] pb-1">{l.kind === "seat" ? "Group price" : "Bundle price"}: you save {formatINR(l.saving)} (was {formatINR(l.amount + l.saving)})</div>}
                            </React.Fragment>
                        ))}
                    </div>
                ))}
            </div>
            <div className="mx-4 border-t-2 py-3 flex justify-between text-xl font-bold" style={{ borderColor: C.ind, color: C.ind }}><span>Total</span><span data-testid="reg-total">{formatINR(total)}</span></div>
            <div className="px-4 pb-3 text-[11px] text-[#6B7280]">Seat{ebooks.length ? " and eBook" : ""} prices include GST · print books no GST · GST invoice emailed.</div>
        </>
    );

    return (
        <div className={asPage ? "bg-[#FBF8F1] md:py-8" : "fixed inset-0 z-[70] bg-[#110C30]/55 backdrop-blur-[2px] flex items-stretch md:items-center justify-center md:p-6"}
            {...(asPage ? {} : { role: "dialog", "aria-modal": "true", "aria-labelledby": "reg-title", onMouseDown: (e) => { if (e.target === e.currentTarget) onClose(); } })}
            data-testid={asPage ? "register-page" : "register-modal"}>
            {/* The page is a plain block on phones, not a grid: a sticky child can only travel inside
                its grid row, and the bar at the bottom is a row to itself — it would never stick. */}
            <div className={asPage
                ? "relative bg-white w-full md:max-w-[1180px] mx-auto md:grid md:grid-cols-[1fr_300px] lg:grid-cols-[1fr_360px] md:border md:border-[#E5E7EB]"
                : "relative bg-white w-full md:max-w-[980px] h-full md:h-auto md:max-h-[min(860px,calc(100vh-48px))] grid grid-rows-[auto_1fr_auto] md:grid-rows-[auto_1fr] md:grid-cols-[1fr_340px] shadow-2xl overflow-hidden"}>
                {/* header: the whole event on the page's first step, one line of it everywhere else */}
                {asPage && step === 1 ? (
                    <div className="md:col-span-2">
                        <EventIntro ws={ws}><button type="button" onClick={onClose} className="text-xs underline shrink-0 text-white">Workshop details</button></EventIntro>
                    </div>
                ) : (
                    <div className="md:col-span-2 flex items-start gap-3 px-4 md:px-6 py-3 border-b border-[#E5E7EB]">
                        <div className="min-w-0">
                            {asPage
                                ? <h1 id="reg-title" className="font-serif text-lg md:text-xl" style={{ color: C.ind }}>{ws.title}</h1>
                                : <div id="reg-title" className="font-serif text-lg md:text-xl truncate" style={{ color: C.ind }}>Register — {ws.title}</div>}
                            <EventLine ws={ws} />
                            {!asPage && <div className="mt-2">{steps}</div>}
                        </div>
                        {asPage
                            ? <button type="button" onClick={onClose} className="ml-auto mt-1 text-xs underline shrink-0" style={{ color: C.ind }}>Workshop details</button>
                            : <button type="button" onClick={onClose} className="ml-auto w-9 h-9 rounded-full bg-[#F3F4F6] flex items-center justify-center shrink-0" aria-label="Close" style={{ color: C.ind }}><X className="w-4 h-4" /></button>}
                    </div>
                )}

                {/* form */}
                <div ref={body} className={`${asPage ? "" : "overflow-y-auto"} min-w-0 px-4 md:px-6 py-4 bg-[#FCFCFE]`}>
                    {step === 1 && (
                        <div className="mb-4" data-testid="reg-seat">
                            <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
                                {/* "Offer" only while this seat really is below the standard one. */}
                                <span className="bg-[#15803D] text-white text-xs font-bold px-2.5 py-1 rounded-full" data-testid="reg-offer">{tier.name}{top > tier.price ? " | Offer" : ""}</span>
                                <b className="text-2xl" style={{ color: C.ind }}>{formatINR(sp)}</b>
                                {top > sp && <s className="text-[#6B7280]"><span className="sr-only">Standard price </span>{formatINR(top)}</s>}
                                <span className="text-xs text-[#6B7280]">{n > 1 ? `each · ${n} seats · ` : ""}incl. GST</span>
                            </div>
                            {/* What comes next, never when: the store doesn't publish the dates a price ends. */}
                            {ws.next_tier?.price > tier.price && <div className="text-[13px] text-[#92400E] mt-1" data-testid="reg-next-price">Next price: {formatINR(ws.next_tier.price)}</div>}
                        </div>
                    )}
                    {asPage && <div className="mb-3.5">{steps}</div>}

                    {step === 1 && (
                        <>
                            {people.map((a, i) => {
                                // One person: just the fields. The open/close header is for telling several apart.
                                const isOpen = n === 1 || openIdx === i;
                                const bad = Object.keys(errors).some((k) => k.startsWith(`${i}.`) && DETAIL_KEY.test(k));
                                return (
                                    <div key={i} className={`bg-white border mb-3 ${bad ? "border-[#CC0033]" : "border-[#E5E7EB]"}`} data-testid={`reg-attendee-${i}`}>
                                        {n > 1 && (
                                            <div className={`flex items-center gap-2 pr-4 ${isOpen ? "border-b border-[#E5E7EB]" : ""}`}>
                                                <button type="button" onClick={() => setOpenIdx(isOpen ? -1 : i)} aria-expanded={isOpen} className="flex-1 min-w-0 flex items-center gap-2 pl-4 py-3 text-left">
                                                    {isOpen ? <ChevronUp className="w-4 h-4 shrink-0" style={{ color: C.ind }} /> : <ChevronDown className="w-4 h-4 shrink-0" style={{ color: C.ind }} />}
                                                    <b className="whitespace-nowrap" style={{ color: C.ind }}>Attendee {i + 1}</b>
                                                    {!isOpen && a.name && <span className="text-sm text-[#6B7280] truncate">{a.name}</span>}
                                                    {!isOpen && bad && <span className="text-xs text-[#CC0033] whitespace-nowrap">Needs details</span>}
                                                </button>
                                                <button type="button" onClick={() => remove(i)} className="py-3 text-xs text-[#CC0033]" aria-label={`Remove attendee ${i + 1}`}>Remove</button>
                                            </div>
                                        )}
                                        {isOpen && (
                                            <div className="p-4 grid lg:grid-cols-2 gap-3">
                                                <div className="lg:col-span-2"><Field id={`reg-${i}.name`} label="Full name *" err={errors[`${i}.name`]} value={a.name} onChange={(v) => set(i, { name: v })} autoComplete={i ? "off" : "name"} placeholder="As it should appear on the certificate" /></div>
                                                <Field id={`reg-${i}.email`} label="Email *" type="email" inputMode="email" err={errors[`${i}.email`]} value={a.email} onChange={(v) => set(i, { email: v })} autoComplete={i ? "off" : "email"} placeholder="you@company.com" />
                                                <Field id={`reg-${i}.whatsapp`} label="WhatsApp number *" type="tel" inputMode="tel" err={errors[`${i}.whatsapp`]} value={a.whatsapp} onChange={(v) => set(i, { whatsapp: v })} autoComplete={i ? "off" : "tel"} placeholder="10-digit mobile" />
                                            </div>
                                        )}
                                    </div>
                                );
                            })}
                            {n < max && (
                                <button type="button" onClick={add} className="w-full border border-dashed bg-white py-3 text-sm inline-flex items-center justify-center gap-1.5" style={{ borderColor: C.ind, color: C.ind }} data-testid="reg-add">
                                    <Plus className="w-4 h-4" /> Add another attendee (up to {max}){seatPrice(tier, n + 1) < sp ? ` — every seat ${formatINR(seatPrice(tier, n + 1))}` : ""}
                                </button>
                            )}
                            {/* Never pre-ticked. The wording is kept with the answer: academy_insights_core.REMIND_TEXT. */}
                            <label className="flex gap-2.5 text-sm mt-4 text-[#1F2937]">
                                <input type="checkbox" checked={remind} onChange={(e) => setRemind(e.target.checked)} className="mt-1 shrink-0" data-testid="reg-remind" />
                                <span>Remind me by email or WhatsApp if I don&apos;t finish booking. <span className="text-[11px] text-[#6B7280]">(optional)</span></span>
                            </label>
                            <p className="text-xs text-[#4B5563] mt-2" data-testid="reg-save-notice">When you press Continue, we save {n > 1 ? "attendee 1's" : "your"} name, email and WhatsApp number to help with this booking. If you don&apos;t book, we delete them after 30 days. <a href="/privacy" target="_blank" rel="noopener noreferrer" className="underline">Privacy notice</a></p>
                        </>
                    )}

                    {step === 2 && (
                        <>
                            <p className="text-sm text-[#4B5563] mb-3"><b style={{ color: C.ind }}>Don't need a book? Just press Continue.</b> Print books are handed over at the workshop. An eBook needs its print book.</p>
                            {people.map((a, i) => (
                                <div key={i} className="bg-white border border-[#E5E7EB] p-4 mb-3">
                                    <b style={{ color: C.ind }}>{a.name.trim() || `Attendee ${i + 1}`}</b>
                                    {books.map((b) => {
                                        const hasB = a.books.includes(b.key);
                                        return (
                                            <React.Fragment key={b.key}>
                                                <Opt checked={hasB} onChange={() => toggle(i, b.key, "books")} title={b.title} sub={`${b.author ? `${b.author} · ` : ""}Print · collect at the workshop`} price={b.price} list={b.list_price} />
                                                {ebooks.filter((e) => e.for === b.key).map((e) => (
                                                    <Opt key={e.key} indent disabled={!hasB} checked={a.ebooks.includes(e.key)} onChange={() => toggle(i, e.key, "ebooks")} title="+ eBook of this book"
                                                        sub={hasB ? "Access code by email" : "Tick the print book first"} price={e.price} list={e.list_price} plain />
                                                ))}
                                            </React.Fragment>
                                        );
                                    })}
                                </div>
                            ))}
                        </>
                    )}

                    {step === 3 && (
                        <>
                            {people.map((a, i) => {
                                const id = (k) => `reg-${i}.${k}`;
                                const err = (k) => errors[`${i}.${k}`];
                                const abroad = a.address.state === OUTSIDE_INDIA;
                                return (
                                    <React.Fragment key={i}>
                                        <div className="bg-white border border-[#E5E7EB] p-4 mb-3" data-testid={`reg-address-${i}`}>
                                            <div className="flex justify-between gap-3 text-sm">
                                                <div className="min-w-0 break-words"><b style={{ color: C.ind }}>{a.name}</b><div className="text-[#4B5563]">{a.email} · {a.whatsapp}</div></div>
                                                <button type="button" className="text-xs underline shrink-0 self-start" style={{ color: C.ind }} aria-label={`Edit ${a.name}`} onClick={() => { setOpenIdx(i); setStep(1); }}>Edit</button>
                                            </div>
                                            <div className="grid grid-cols-2 lg:grid-cols-3 gap-3 mt-3">
                                                {same && i > 0 ? (
                                                    <p className="col-span-full text-sm text-[#4B5563]">Same state and PIN code as {people[0].name}</p>
                                                ) : (
                                                    <>
                                                        <div className="text-xs text-[#4B5563]">
                                                            <label htmlFor={id("state")}>State *</label>
                                                            <select id={id("state")} value={a.address.state} onChange={(e) => setAddr(i, { state: e.target.value })} autoComplete={i ? "off" : "address-level1"} className={inputClass(err("state"))} {...errorProps(id("state"), err("state"))}>
                                                                <option value="">Select…</option>{INDIAN_STATES.map((s) => <option key={s} value={s}>{s}</option>)}<option value={OUTSIDE_INDIA}>{OUTSIDE_INDIA}</option>
                                                            </select>
                                                            <FieldError id={id("state")} err={err("state")} />
                                                        </div>
                                                        {/* Number pad for an Indian PIN; the full keyboard abroad, where postal codes have letters. */}
                                                        <div><Field id={id("pin")} label={abroad ? "Postal code *" : "PIN code *"} inputMode={abroad ? "text" : "numeric"} err={err("pin")} value={a.address.pin} onChange={(v) => setAddr(i, { pin: v })} autoComplete={i ? "off" : "postal-code"} /></div>
                                                    </>
                                                )}
                                                <div className="col-span-full"><Field id={id("org")} label="Organisation / designation (optional)" value={a.org} onChange={(v) => set(i, { org: v })} autoComplete={i ? "off" : "organization"} /></div>
                                            </div>
                                        </div>
                                        {/* Right under the address it copies, before the ones it saves typing. */}
                                        {i === 0 && n > 1 && (
                                            <label className="flex gap-2.5 text-sm p-3 mb-3 border border-[#E5E7EB] bg-white">
                                                <input type="checkbox" checked={same} onChange={(e) => tickSame(e.target.checked)} className="mt-1 shrink-0" data-testid="reg-same-address" />
                                                <span>Same state and PIN code for all attendees</span>
                                            </label>
                                        )}
                                    </React.Fragment>
                                );
                            })}
                            <div className="bg-white border border-[#E5E7EB] p-4 mb-3">
                                <b style={{ color: C.ind }}>Billing &amp; invoice</b>
                                <div className="grid lg:grid-cols-2 gap-3 mt-2">
                                    <Field id="reg-billing-name" label="Billing name (optional — defaults to attendee 1)" value={billing.name} onChange={(v) => setBilling((x) => ({ ...x, name: v }))} />
                                    <Field id="reg-gstin" label="GSTIN (optional — for your firm's invoice)" err={errors.gstin} value={billing.gstin} onChange={(v) => { setBilling((x) => ({ ...x, gstin: v.toUpperCase() })); clear("gstin"); }} />
                                </div>
                            </div>
                            {/* The three tick boxes (Dec 2026): 1 is required; 2 and 3 are optional and start unticked. */}
                            <div className="space-y-2">
                                <label className={`flex gap-2.5 text-sm p-3 border bg-white ${errors.consent ? "border-[#CC0033] bg-[#FEF2F2]" : "border-[#E5E7EB]"}`}>
                                    <input type="checkbox" id="reg-consent" checked={consent} onChange={(e) => { setConsent(e.target.checked); clear("consent"); }} className={`mt-1 shrink-0 ${SCROLL_ROOM}`} {...errorProps("reg-consent", errors.consent)} data-testid="reg-consent" />
                                    <span><Linked text={ws.consent_text || "I have read and agree to the Terms and Conditions and the Privacy Policy."} /> <span className="text-[#CC0033]">*</span></span>
                                </label>
                                <FieldError id="reg-consent" err={errors.consent} />
                                {ws.whatsapp_consent_text && (
                                    <label className="flex gap-2.5 text-sm p-3 border border-[#E5E7EB] bg-white">
                                        <input type="checkbox" checked={waOptIn} onChange={(e) => setWaOptIn(e.target.checked)} className="mt-1 shrink-0" data-testid="reg-whatsapp" />
                                        <span>{ws.whatsapp_consent_text} <span className="text-[11px] text-[#6B7280]">(optional)</span></span>
                                    </label>
                                )}
                                {ws.partner_consent_text && (
                                    <label className="flex gap-2.5 text-sm p-3 border border-[#E5E7EB] bg-white">
                                        <input type="checkbox" checked={partnerOptIn} onChange={(e) => setPartnerOptIn(e.target.checked)} className="mt-1 shrink-0" data-testid="reg-partners" />
                                        <span>{ws.partner_consent_text} <span className="text-[11px] text-[#6B7280]">(optional)</span></span>
                                    </label>
                                )}
                            </div>
                            {ws.terms && <details className="mt-2 text-xs text-[#4B5563]"><summary className="cursor-pointer underline">Read the Terms &amp; Conditions</summary><p className="whitespace-pre-line mt-2 max-h-64 overflow-y-auto border border-[#E5E7EB] bg-white p-3">{ws.terms}</p></details>}
                            {preview && <div className="mt-3 border border-[#E5E7EB]"><PreviewTools wid={ws.id} people={people} billing={billing} ready={!Object.keys({ ...checkDetails(), ...checkAddresses() }).length} /></div>}
                        </>
                    )}

                    {/* Back is here on every screen; the main action sits under the total (desktop) or in the bar (phone) */}
                    {step > 1 && <button type="button" onClick={back} className="inline-flex mt-4 border px-4 py-2 text-sm" style={{ borderColor: C.ind, color: C.ind }}>← Back</button>}
                </div>

                {/* desktop price breakup — total right under the lines, action right under the total */}
                <aside className={`hidden md:flex flex-col border-l border-[#E5E7EB] bg-white ${asPage ? "md:sticky md:top-24 md:self-start" : "overflow-y-auto"}`}>
                    {summary}
                    <div className="px-4 pb-4">
                        <button type="button" onClick={next} disabled={paying} className="w-full inline-flex justify-center items-center gap-2 bg-[#F59E0B] px-5 py-3.5 font-semibold disabled:opacity-60" style={{ color: C.ind }} data-testid="reg-next">
                            {step === 3 && <Lock className="w-4 h-4" />}{actionLabel}
                        </button>
                        <div className="text-[11px] text-[#6B7280] text-center mt-2">Razorpay · UPI, cards, net banking · seats held 20 minutes while you pay</div>
                    </div>
                </aside>

                {/* phone: breakup on demand + total and Next fixed at the bottom */}
                {showSum && (
                    <div className={asPage ? "md:hidden fixed inset-0 z-[60] bg-white overflow-y-auto" : "md:hidden absolute inset-x-0 top-0 bottom-[69px] z-10 bg-white overflow-y-auto"}>
                        {summary}
                        <div className="px-4 pb-4"><button type="button" onClick={() => setShowSum(false)} className="w-full border py-2.5 text-sm" style={{ borderColor: C.ind, color: C.ind }}>Back to the form</button></div>
                    </div>
                )}
                {/* On the page this bar shares the bottom of the screen with the chat launcher and the cookie
                    banner. As on the book page (StickyBuyBar), it stays BELOW both in z-order and leaves the
                    launcher's corner empty: above them, it hid the banner's buttons and the open chat's text box. */}
                <div className={`md:hidden flex items-center gap-3 px-4 py-3 border-t border-[#E5E7EB] bg-white ${asPage ? "sticky z-30 !pr-[88px] min-h-[68px]" : ""}`} style={asPage ? { bottom: "var(--tray-h, 0px)" } : undefined} data-testid="reg-bar">
                    <div className="flex-1 min-w-0">
                        <button type="button" onClick={() => setShowSum((s) => !s)} className="block text-left text-xs text-[#4B5563] underline">Total · {showSum ? "hide" : "see"} breakup</button>
                        <div className="text-lg leading-tight font-bold" style={{ color: C.ind }}>{formatINR(total)}</div>
                    </div>
                    <button type="button" onClick={next} disabled={paying} className="bg-[#F59E0B] px-4 py-3 text-sm font-semibold disabled:opacity-60 whitespace-nowrap" style={{ color: C.ind }} data-testid="reg-next-mobile">{step === 3 ? (paying ? "Opening…" : `Pay ${formatINR(total)}`) : "Continue →"}</button>
                </div>
            </div>
        </div>
    );
}

/* "Terms and Conditions" / "Privacy Policy" in box 1 become links (the workshop's terms, and /privacy), in a new tab. */
function Linked({ text }) {
    const parts = String(text).split(/(Terms and Conditions|Terms & Conditions|Privacy Policy)/);
    return parts.map((p, i) => {
        if (p === "Privacy Policy") return <a key={i} href="/privacy" target="_blank" rel="noopener noreferrer" className="underline">{p}</a>;
        if (p === "Terms and Conditions" || p === "Terms & Conditions") return <a key={i} href="/academy#workshop-terms" target="_blank" rel="noopener noreferrer" className="underline">{p}</a>;
        return <React.Fragment key={i}>{p}</React.Fragment>;
    });
}
