import React, { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { ChevronDown, ChevronUp, Lock, Plus, X } from "lucide-react";
import { api, formatApiError, formatINR } from "../../lib/api";
import { loadRazorpay } from "../../lib/razorpay";
import { attendeeLines, bookingTotal, seatPrice, EMAIL_RE, GSTIN_RE, WA_RE, INDIAN_STATES, OUTSIDE_INDIA, PIN_RE, POSTAL_RE } from "../../lib/workshopPrice";
import { Field, Opt, PreviewTools } from "./formParts";
import { trackAcademy, trackAcademyOnce } from "../../lib/academyTrack";
import { useAuth } from "../../context/AuthContext";

/*
 * Workshop registration as a pop-up (Academy page v2, Dec 2026). Same rules and
 * the same booking API as the form on today's workshop page (backend/workshops.py):
 * the server prices the booking and Razorpay charges the SERVER total.
 *
 *   1 Attendees (name, email, WhatsApp, address — all required) →
 *   2 Books (per attendee; skipped if the workshop has none) →
 *   3 Review & pay (billing name, GSTIN, T&C, Pay)
 *
 * Desktop: a centred window with the price breakup beside the form.
 * Phones: a full-screen sheet; total + Next fixed at the bottom; the breakup is
 * one tap away. Esc, × or a click outside closes it — what was typed is kept
 * (the component stays mounted). `preview`: an admin on a hidden workshop —
 * Pay is off and the test-email tools show instead.
 */
const C = { ind: "#2A2163", ind2: "#3B2F86", lav: "#7C73D9", lavbg: "#EEECFB" };
const EMPTY = () => ({ name: "", email: "", whatsapp: "", org: "", address: { line: "", city: "", state: "", pin: "" }, books: [], ebooks: [] });

// asPage (Dec 2026): the same form as a full page at /academy/register — a link people can share.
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
    const [billing, setBilling] = useState({ name: "", gstin: "" });
    const [consent, setConsent] = useState(false);       // box 1 — required
    const [waOptIn, setWaOptIn] = useState(false);       // box 2 — optional
    const [partnerOptIn, setPartnerOptIn] = useState(false); // box 3 — optional
    const [errors, setErrors] = useState({});
    const [paying, setPaying] = useState(false);
    const [showSum, setShowSum] = useState(false);
    const held = useRef(null);
    const body = useRef(null);

    // "Book for my team" opens it with that many attendees.
    useEffect(() => {
        if (open && want > people.length) setPeople((p) => [...p, ...Array.from({ length: Math.min(want, max) - p.length }, EMPTY)]);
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

    const n = people.length;
    const total = useMemo(() => (tier ? bookingTotal(ws, tier, people) : 0), [ws, tier, people]);
    if (!open || !ws || !tier) return null;

    const set = (i, patch) => setPeople((p) => p.map((a, j) => (j === i ? { ...a, ...patch } : a)));
    const setAddr = (i, patch) => setPeople((p) => p.map((a, j) => (j === i ? { ...a, address: { ...a.address, ...patch } } : a)));
    const toggle = (i, key, kind) => setPeople((p) => p.map((a, j) => {
        if (j !== i) return a;
        const has = a[kind].includes(key);
        const nx = { ...a, [kind]: has ? a[kind].filter((k) => k !== key) : [...a[kind], key] };
        if (kind === "books" && has) nx.ebooks = a.ebooks.filter((e) => ebooks.find((x) => x.key === e)?.for !== key);
        return nx;
    }));

    const checkPeople = () => {
        const e = {};
        const seen = new Set();
        people.forEach((a, i) => {
            if (a.name.trim().length < 2) e[`${i}.name`] = "Full name";
            if (!EMAIL_RE.test(a.email.trim())) e[`${i}.email`] = "A valid email";
            else if (seen.has(a.email.trim().toLowerCase())) e[`${i}.email`] = "Each attendee needs their own email";
            seen.add(a.email.trim().toLowerCase());
            if (!WA_RE.test(a.whatsapp.trim())) e[`${i}.whatsapp`] = "A WhatsApp number (10-digit mobile, or + country code)";
            const ad = a.address || {};
            if ((ad.line || "").trim().length < 5) e[`${i}.line`] = "House / flat, street and area";
            if ((ad.city || "").trim().length < 2) e[`${i}.city`] = "City";
            if (!ad.state) e[`${i}.state`] = "Choose the state";
            const pin = (ad.pin || "").replace(/\s/g, "");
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

    const pay = async () => {
        const e = { ...checkPeople(), ...checkReview() };
        setErrors(e);
        if (Object.keys(e).length) {
            if (Object.keys(e).some((k) => /^\d/.test(k))) setStep(1);
            toast.error("Please check the highlighted details.");
            return;
        }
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
        if (step === 1) {
            const e = checkPeople();
            setErrors(e);
            if (Object.keys(e).length) {
                const firstBad = Number(Object.keys(e)[0].split(".")[0]);
                setOpenIdx(firstBad);
                toast.error("Please complete the highlighted details.");
                return;
            }
            setStep(hasBooks ? 2 : 3);
        } else if (step === 2) setStep(3);
        else pay();
    };
    const back = () => setStep(step === 3 && !hasBooks ? 1 : Math.max(1, step - 1));
    const stepNames = hasBooks ? ["Attendees", "Books", "Review & pay"] : ["Attendees", "Review & pay"];
    const shownStep = hasBooks ? step : step === 3 ? 2 : 1;
    const actionLabel = step === 3 ? (paying ? "Opening secure payment…" : `Pay ${formatINR(total)} securely`) : "Next →";
    const sp = seatPrice(tier, n);
    const top = Math.max(0, ...(ws.ladder || []).map((x) => Number(x.price || 0)));   // the standard (highest) seat price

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
                                {l.saving > 0 && <div className="flex justify-between text-xs text-[#15803D] pb-1"><span>{l.kind === "seat" ? `Group price (was ${formatINR(l.amount + l.saving)})` : "Bundle price"}</span><span>−{formatINR(l.saving)}</span></div>}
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
            <div className={asPage
                ? "relative bg-white w-full md:max-w-[1180px] mx-auto grid grid-rows-[auto_1fr_auto] md:grid-rows-[auto_1fr] md:grid-cols-[1fr_360px] md:border md:border-[#E5E7EB]"
                : "relative bg-white w-full md:max-w-[980px] h-full md:h-auto md:max-h-[min(860px,calc(100vh-48px))] grid grid-rows-[auto_1fr_auto] md:grid-rows-[auto_1fr] md:grid-cols-[1fr_340px] shadow-2xl overflow-hidden"}>
                {/* header */}
                <div className="md:col-span-2 flex items-center gap-3 px-4 md:px-6 py-3 border-b border-[#E5E7EB]">
                    <div className="min-w-0">
                        <div id="reg-title" className="font-serif text-lg md:text-xl truncate" style={{ color: C.ind }}>Register — {ws.title}</div>
                        <div className="flex gap-1.5 text-xs mt-1">
                            {stepNames.map((s, i) => (
                                <span key={s} className={`px-2.5 py-1 rounded-full ${i + 1 === shownStep ? "text-white" : i + 1 < shownStep ? "" : "bg-[#F3F4F6] text-[#6B7280] hidden md:inline"} ${i + 1 < shownStep ? "hidden md:inline" : ""}`}
                                    style={i + 1 === shownStep ? { background: C.ind } : i + 1 < shownStep ? { background: C.lavbg, color: C.ind2 } : undefined}>{i + 1} · {s}</span>
                            ))}
                        </div>
                    </div>
                    {asPage
                        ? <button type="button" onClick={onClose} className="ml-auto text-sm underline shrink-0" style={{ color: C.ind }}>← Workshop details</button>
                        : <button type="button" onClick={onClose} className="ml-auto w-9 h-9 rounded-full bg-[#F3F4F6] flex items-center justify-center shrink-0" aria-label="Close" style={{ color: C.ind }}><X className="w-4 h-4" /></button>}
                </div>

                {/* form */}
                <div ref={body} className={`${asPage ? "" : "overflow-y-auto"} px-4 md:px-6 py-4 bg-[#FCFCFE]`}>
                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border border-[#16A34A] bg-[#F0FDF4] px-3 py-2.5 mb-3.5 text-sm" style={{ color: C.ind }} data-testid="reg-seat">
                        <span className="inline-flex items-center gap-2 bg-[#16A34A] text-white text-xs font-bold tracking-wider px-3 py-1.5 rounded-full uppercase"><span className="w-2 h-2 rounded-full bg-white animate-pulse" />{tier.name}</span>
                        {/* The offer, said plainly next to the badge: this price vs the standard seat. */}
                        {top > tier.price && <span className="text-xs font-semibold text-[#B45309] bg-[#FEF3C7] border border-[#FDE68A] px-2 py-1 rounded" data-testid="reg-offer">{tier.name} offer · save {formatINR(top - tier.price)} on the standard {formatINR(top)} seat</span>}
                        <span>You're booking <b>{n} seat{n === 1 ? "" : "s"}</b> at <b>{formatINR(sp)}</b>{n > 1 ? " each" : ""}{sp < tier.price && <span className="line-through text-[#9CA3AF] text-xs ml-1.5">{formatINR(tier.price)}</span>} <span className="text-xs text-[#6B7280]">· incl. GST</span></span>
                    </div>

                    {step === 1 && (
                        <>
                            {people.map((a, i) => {
                                const isOpen = openIdx === i;
                                const bad = Object.keys(errors).some((k) => k.startsWith(`${i}.`));
                                return (
                                    <div key={i} className={`bg-white border mb-3 ${bad ? "border-[#CC0033]" : "border-[#E5E7EB]"}`} data-testid={`reg-attendee-${i}`}>
                                        <div className="flex items-center gap-2 px-4 py-3 cursor-pointer" onClick={() => setOpenIdx(isOpen ? -1 : i)}>
                                            <b style={{ color: C.ind }}>Attendee {i + 1}</b>
                                            {!isOpen && a.name && <span className="text-sm text-[#6B7280] truncate">{a.name}</span>}
                                            <span className="text-[11px] text-[#15803D] bg-[#F0FDF4] border border-[#BBF7D0] px-2 py-0.5 rounded-full whitespace-nowrap">{formatINR(sp)}</span>
                                            {i > 0 && <button type="button" onClick={(e) => { e.stopPropagation(); setPeople((p) => p.filter((_, j) => j !== i)); setErrors({}); }} className="ml-auto text-xs text-[#CC0033]">Remove</button>}
                                            <span className={i > 0 ? "" : "ml-auto"} style={{ color: C.ind }}>{isOpen ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}</span>
                                        </div>
                                        {isOpen && (
                                            <div className="px-4 pb-4 border-t border-[#E5E7EB] grid grid-cols-2 md:grid-cols-6 gap-3 pt-3">
                                                <div className="col-span-2 md:col-span-3"><Field label="Full name *" err={errors[`${i}.name`]} value={a.name} onChange={(v) => set(i, { name: v })} autoComplete={i ? "off" : "name"} /></div>
                                                <div className="col-span-2 md:col-span-3"><Field label="Active email ID *" type="email" err={errors[`${i}.email`]} value={a.email} onChange={(v) => set(i, { email: v })} autoComplete={i ? "off" : "email"} /></div>
                                                <div className="col-span-2 md:col-span-3"><Field label="WhatsApp number *" type="tel" err={errors[`${i}.whatsapp`]} value={a.whatsapp} onChange={(v) => set(i, { whatsapp: v })} autoComplete={i ? "off" : "tel"} hint="We'll add this number to the 30-day support group" /></div>
                                                <div className="col-span-2 md:col-span-3"><Field label="Organisation / designation" value={a.org} onChange={(v) => set(i, { org: v })} /></div>
                                                <div className="col-span-2 md:col-span-6"><Field label="Address — house / flat, street, area *" err={errors[`${i}.line`]} value={a.address.line} onChange={(v) => setAddr(i, { line: v })} autoComplete={i ? "off" : "street-address"} /></div>
                                                <div className="col-span-1 md:col-span-2"><Field label="City *" err={errors[`${i}.city`]} value={a.address.city} onChange={(v) => setAddr(i, { city: v })} autoComplete={i ? "off" : "address-level2"} /></div>
                                                <label className="block text-xs text-[#4B5563] col-span-1 md:col-span-2">State *
                                                    <select value={a.address.state} onChange={(e) => setAddr(i, { state: e.target.value })} className={`w-full mt-1 px-3 py-2.5 border text-sm bg-white text-[#1F2937] ${errors[`${i}.state`] ? "border-[#CC0033]" : "border-[#D1D5DB]"}`}>
                                                        <option value="">Select…</option>{INDIAN_STATES.map((s) => <option key={s} value={s}>{s}</option>)}<option value={OUTSIDE_INDIA}>{OUTSIDE_INDIA}</option>
                                                    </select>
                                                    {errors[`${i}.state`] && <div className="text-[11px] text-[#CC0033] mt-1">{errors[`${i}.state`]}</div>}
                                                </label>
                                                <div className="col-span-2 md:col-span-2"><Field label={a.address.state === OUTSIDE_INDIA ? "Postal code *" : "PIN code *"} err={errors[`${i}.pin`]} value={a.address.pin} onChange={(v) => setAddr(i, { pin: v })} autoComplete={i ? "off" : "postal-code"} /></div>
                                            </div>
                                        )}
                                    </div>
                                );
                            })}
                            {n < max && (
                                <button type="button" onClick={() => { setPeople((p) => [...p, EMPTY()]); setOpenIdx(n); }} className="w-full border border-dashed bg-white py-3 text-sm inline-flex items-center justify-center gap-1.5" style={{ borderColor: C.ind, color: C.ind }} data-testid="reg-add">
                                    <Plus className="w-4 h-4" /> Add another attendee (up to {max}){seatPrice(tier, n + 1) < sp ? ` — every seat ${formatINR(seatPrice(tier, n + 1))}` : ""}
                                </button>
                            )}
                        </>
                    )}

                    {step === 2 && (
                        <>
                            <p className="text-sm text-[#4B5563] mb-3">Optional — print books are handed over at the workshop. An eBook needs its print book.</p>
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
                            <div className="bg-white border border-[#E5E7EB] p-4 mb-3">
                                <b style={{ color: C.ind }}>Billing &amp; invoice</b>
                                <div className="grid md:grid-cols-2 gap-3 mt-2">
                                    <Field label="Billing name (optional — defaults to attendee 1)" value={billing.name} onChange={(v) => setBilling((x) => ({ ...x, name: v }))} />
                                    <Field label="GSTIN (optional — for your firm's invoice)" err={errors.gstin} value={billing.gstin} onChange={(v) => setBilling((x) => ({ ...x, gstin: v.toUpperCase() }))} />
                                </div>
                            </div>
                            <div className="bg-white border border-[#E5E7EB] p-4 mb-3 text-sm">
                                <div className="flex justify-between"><b style={{ color: C.ind }}>Attendees</b><button type="button" className="text-xs underline" style={{ color: C.ind }} onClick={() => setStep(1)}>Edit</button></div>
                                {people.map((a, i) => (
                                    <div key={i} className={`py-1.5 ${i ? "border-t border-[#F1F5F9]" : ""}`}>{i + 1}. <b>{a.name}</b> · {a.email} · {a.whatsapp}
                                        <div className="text-xs text-[#6B7280]">{[a.address.line, a.address.city, a.address.state, a.address.pin].filter(Boolean).join(", ")}</div></div>
                                ))}
                            </div>
                            {/* The three tick boxes (Dec 2026): 1 is required; 2 and 3 are optional and start unticked. */}
                            <div className="space-y-2">
                                <label className={`flex gap-2.5 text-sm p-3 border bg-white ${errors.consent ? "border-[#CC0033] bg-[#FEF2F2]" : "border-[#E5E7EB]"}`}>
                                    <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} className="mt-1 shrink-0" data-testid="reg-consent" />
                                    <span><Linked text={ws.consent_text || "I have read and agree to the Terms and Conditions and the Privacy Policy."} /> <span className="text-[#CC0033]">*</span></span>
                                </label>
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
                            {preview && <div className="mt-3 border border-[#E5E7EB]"><PreviewTools wid={ws.id} people={people} billing={billing} /></div>}
                        </>
                    )}

                    {/* desktop: Back here; the main action sits under the total */}
                    {step > 1 && <button type="button" onClick={back} className="hidden md:inline-flex mt-4 border px-4 py-2 text-sm" style={{ borderColor: C.ind, color: C.ind }}>← Back</button>}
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
                    <div className={asPage ? "md:hidden fixed inset-0 z-[60] bg-white overflow-y-auto pb-24" : "md:hidden absolute inset-x-0 top-[60px] bottom-[64px] z-10 bg-white overflow-y-auto border-t border-[#E5E7EB]"}>
                        {summary}
                        <div className="px-4 pb-4"><button type="button" onClick={() => setShowSum(false)} className="w-full border py-2.5 text-sm" style={{ borderColor: C.ind, color: C.ind }}>Back to the form</button></div>
                    </div>
                )}
                <div className={`md:hidden flex items-center gap-3 px-4 py-3 border-t border-[#E5E7EB] bg-white ${asPage ? "sticky z-[61]" : ""}`} style={asPage ? { bottom: "var(--tray-h, 0px)" } : undefined}>
                    {step > 1 && <button type="button" onClick={back} className="border px-3 py-2.5 text-sm" style={{ borderColor: C.ind, color: C.ind }} aria-label="Back">←</button>}
                    <div className="flex-1 min-w-0">
                        <button type="button" onClick={() => setShowSum((s) => !s)} className="text-xs text-[#6B7280] underline">Total · {showSum ? "hide" : "see"} breakup</button>
                        <div className="text-lg font-bold" style={{ color: C.ind }}>{formatINR(total)}</div>
                    </div>
                    <button type="button" onClick={next} disabled={paying} className="bg-[#F59E0B] px-4 py-2.5 text-sm font-semibold disabled:opacity-60 whitespace-nowrap" style={{ color: C.ind }} data-testid="reg-next-mobile">{step === 3 ? (paying ? "Opening…" : `Pay ${formatINR(total)}`) : "Next →"}</button>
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
