import React, { useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { ArrowRight, Check, Lock, Plus, X } from "lucide-react";
import Seo from "../Seo";
import { api, formatApiError, formatINR, mediaUrl } from "../../lib/api";
import { loadRazorpay } from "../../lib/razorpay";
import { attendeeLines, bookingTotal, fillCard, seatPrice, EMAIL_RE, GSTIN_RE, WA_RE, INDIAN_STATES, OUTSIDE_INDIA, PIN_RE, POSTAL_RE } from "../../lib/workshopPrice";

/*
 * The Academy workshop page (Dec 2026; backend/workshops.py) — the design
 * approved as docs/mockups/academy-workshop-mockup.html, with the store's
 * edits: NO seat board, NO tier dates (only names, prices and which is on /
 * next), a vague "price goes up soon" instead of a countdown, and the seat
 * count shown only when it is true and small ("Only 7 seats left", ≤ few_left).
 *
 * Everything on it is edited in Admin → Academy workshops. Prices here are for
 * display; the server prices the booking itself and Razorpay charges that.
 *
 * `preview`: an admin looking at a hidden workshop — the price breakup comes
 * from the admin quote endpoint and Pay is switched off.
 */
const EMPTY = () => ({ name: "", email: "", whatsapp: "", org: "", address: { line: "", city: "", state: "", pin: "" }, books: [], ebooks: [] });
const initials = (n) => String(n || "").split(/\s+/).filter((w) => /^[A-Za-z]/.test(w) && !/^(dr|mr|ms|mrs|prof)\.?$/i.test(w)).slice(0, 2).map((w) => w[0].toUpperCase()).join("") || "+";
const fmtDate = (d) => { try { return new Date(`${d}T00:00:00+05:30`).toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "long", year: "numeric", timeZone: "Asia/Kolkata" }); } catch { return d; } };

function Eyebrow({ children, className = "" }) {
    return <div className={`text-[11px] tracking-[0.2em] uppercase text-[#B45309] ${className}`}>{children}</div>;
}

export default function WorkshopPage({ ws, preview = false }) {
    const navigate = useNavigate();
    const tier = ws.tier;
    const top = Math.max(0, ...(ws.ladder || []).map((t) => Number(t.price || 0)));   // the standard (last, highest) seat price
    const open = ws.state === "open" || preview;
    const max = ws.max_per_booking || 10;
    const books = ws.addons?.books || [];
    const ebooks = ws.addons?.ebooks || [];
    const [people, setPeople] = useState([EMPTY()]);
    const [billing, setBilling] = useState({ name: "", gstin: "" });
    const [consent, setConsent] = useState(false);
    const [paying, setPaying] = useState(false);
    const [errors, setErrors] = useState({});
    const held = useRef(null);   // { sig, booking } — reuse the held seats if the form is unchanged

    const total = useMemo(() => (tier ? bookingTotal(ws, tier, people) : 0), [ws, tier, people]);
    const set = (i, patch) => setPeople((p) => p.map((a, j) => (j === i ? { ...a, ...patch } : a)));
    const setAddr = (i, patch) => setPeople((p) => p.map((a, j) => (j === i ? { ...a, address: { ...a.address, ...patch } } : a)));
    const toggle = (i, key, kind) => setPeople((p) => p.map((a, j) => {
        if (j !== i) return a;
        const has = a[kind].includes(key);
        const next = { ...a, [kind]: has ? a[kind].filter((k) => k !== key) : [...a[kind], key] };
        // Untick a print book -> its eBook goes too (an eBook needs its print book).
        if (kind === "books" && has) next.ebooks = a.ebooks.filter((e) => ebooks.find((x) => x.key === e)?.for !== key);
        return next;
    }));

    const validate = () => {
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
        if (billing.gstin.trim() && !GSTIN_RE.test(billing.gstin.trim().toUpperCase())) e.gstin = "15 characters, e.g. 07ABCDE1234F1Z5";
        if (!consent) e.consent = "Please accept the Terms & Conditions";
        setErrors(e);
        return !Object.keys(e).length;
    };

    const openCheckout = async (r) => {
        if (!(await loadRazorpay()) || !window.Razorpay) {
            toast.error("Payment library did not load. Please refresh and try again.");
            setPaying(false);
            return;
        }
        new window.Razorpay({
            key: r.key_id, amount: r.amount, currency: r.currency || "INR", order_id: r.rzp_order_id,
            name: "Oakbridge Academy", description: `${ws.title} — ${r.number}`,
            prefill: r.prefill, theme: { color: "#002B5C" },
            handler: async (resp) => {
                try {
                    await api.post("/workshops/verify", { booking_id: r.booking_id, ...resp });
                } catch (err) {
                    // The webhook still confirms a real payment; the booking page waits for it.
                    toast.error(formatApiError(err));
                }
                held.current = null;
                navigate(`/academy/booking/${r.booking_id}?t=${r.token}`);
            },
            modal: { ondismiss: () => { setPaying(false); toast("Payment not completed — your seats are held for a few minutes. Press Pay to try again."); } },
        }).open();
    };

    const pay = async () => {
        if (!validate()) { toast.error("Please check the highlighted details."); return; }
        if (preview) { toast("Preview — payment is switched off. Use the test tools below the Pay button."); return; }
        setPaying(true);
        const body = { slug: ws.slug, attendees: people, billing, consent: true };
        const sig = JSON.stringify(body);
        try {
            let r;
            if (held.current?.sig === sig) {
                const b = held.current.booking;
                r = await api.post(`/workshops/pay/${b.booking_id}`, null, { params: { t: b.token } }).then((x) => x.data);
            } else {
                r = await api.post("/workshops/book", body).then((x) => x.data);
            }
            held.current = { sig, booking: r };
            await openCheckout(r);
        } catch (err) {
            held.current = null;
            toast.error(formatApiError(err));
            setPaying(false);
        }
    };

    const has = {
        seats: (ws.ladder || []).length > 0,
        benefits: (ws.benefits || []).length > 0,
        addons: books.length > 0,
        agenda: (ws.agenda || []).length > 0 || (ws.trainers || []).length > 0,
        register: true,
        faq: (ws.faqs || []).length > 0 || !!ws.terms,
    };
    const sections = (ws.layout || [{ key: "seats" }, { key: "benefits" }, { key: "addons" }, { key: "agenda" }, { key: "register" }, { key: "faq" }])
        // Agenda & trainers hidden -> an "Agenda coming soon" block in its place (store's rule, Dec 2026).
        .map((x) => (x.key === "agenda" && x.on === false ? { key: "agenda_soon", on: !!ws.agenda_soon?.title } : x))
        .filter((x) => x.on !== false && (x.key === "agenda_soon" || has[x.key])).map((x) => x.key);
    const facts = [["Date", fmtDate(ws.date)], ["Time", ws.time_text], ["Venue", ws.venue], ["Seats", String(ws.seats_text ?? "Limited to {seats}").replace("{seats}", ws.capacity)]].filter((f) => f[1]);
    // Price card wording from Admin (workshops_core.PRICE_CARD_DEFAULT); prices stay live.
    const pc = ws.price_card || {};
    const vars = tier ? {
        tier: tier.name, price: formatINR(tier.price), standard: formatINR(top),
        saving: top > tier.price ? formatINR(top - tier.price) : "",
        next_tier: ws.next_tier?.name || "", next_price: ws.next_tier ? formatINR(ws.next_tier.price) : "",
        price2: tier.price2 ? formatINR(tier.price2) : "", price3: tier.price3 ? formatINR(tier.price3) : "",
    } : {};
    const fill = (text) => fillCard(text, vars);
    const stateText = { sold_out: "Sold out", closed: "Bookings closed", not_published: "Not open yet" }[ws.state];

    const BLOCKS = {
        seats: (bg) => (
            <section id="seats" className={`${bg} py-14 scroll-mt-24`}>
                <div className="max-w-[860px] mx-auto px-5 md:px-7">
                    <Eyebrow>Seat prices</Eyebrow>
                    <h2 className="font-serif text-[30px] md:text-[34px] text-[#002B5C] mt-2 mb-1.5">The earlier you book, the less you pay.</h2>
                    <p className="text-[#4B5563] mb-6">Every seat is the same seat — only the price changes as the workshop gets closer. Limited to {ws.capacity} seats.</p>
                    <div className="bg-white border border-[#E5E7EB]" data-testid="workshop-ladder">
                        {(ws.ladder || []).map((t, i) => (
                            <div key={t.key} className={`grid grid-cols-[44px_1fr_auto] gap-3.5 items-center px-4 py-4 ${i ? "border-t border-[#E5E7EB]" : ""} ${t.state === "on" ? "bg-[#F0FDF4] shadow-[inset_4px_0_0_#16A34A]" : ""} ${t.state === "past" ? "opacity-45" : ""}`}>
                                <div className={`w-9 h-9 rounded-full flex items-center justify-center font-bold ${t.state === "on" ? "bg-[#16A34A] text-white" : "bg-[#F5F7FA] text-[#002B5C]"}`}>{i + 1}</div>
                                <div>
                                    <div className="font-semibold text-[#002B5C]">{t.name}
                                        {t.state === "on" && <span className="ml-1.5 text-[10px] font-bold tracking-wider px-2 py-0.5 rounded-full bg-[#16A34A] text-white align-middle">ON NOW</span>}
                                        {t.state === "next" && <span className="ml-1.5 text-[10px] font-bold tracking-wider px-2 py-0.5 rounded-full bg-[#FEF3C7] text-[#92400E] align-middle">NEXT</span>}
                                        {t.state === "past" && <span className="ml-1.5 text-[10px] font-bold tracking-wider px-2 py-0.5 rounded-full bg-[#F3F4F6] text-[#6B7280] align-middle">CLOSED</span>}
                                    </div>
                                    {t.blurb && <div className="text-[13px] text-[#4B5563]">{t.blurb}</div>}
                                    {(t.price2 || t.price3) ? (
                                        <div className="text-[12px] text-[#15803D] mt-0.5">Group price:{t.price2 ? ` 2 attendees ${formatINR(t.price2)} each` : ""}{t.price2 && t.price3 ? " ·" : ""}{t.price3 ? ` 3+ ${formatINR(t.price3)} each` : ""}</div>
                                    ) : null}
                                </div>
                                {/* The standard (highest) price struck beside every cheaper seat type, like the price card above. */}
                                <div className="text-right">
                                    {top > t.price && <span className="block sm:inline text-sm text-[#9CA3AF] line-through sm:mr-2" data-testid="workshop-ladder-strike">{formatINR(top)}</span>}
                                    <span className="font-serif text-[22px] text-[#002B5C]">{formatINR(t.price)}</span>
                                    {top > t.price && <span className="block text-[11px] text-[#15803D]">Save {formatINR(top - t.price)}</span>}
                                </div>
                            </div>
                        ))}
                        <div className="px-4 py-3 text-xs text-[#4B5563] border-t border-[#E5E7EB]">All seat prices include GST.</div>
                    </div>
                </div>
            </section>
        ),
        benefits: (bg) => (
            <section className={`${bg} py-14`}>
                <div className="max-w-[1180px] mx-auto px-5 md:px-7">
                    <Eyebrow>What you get</Eyebrow>
                    <h2 className="font-serif text-[30px] md:text-[34px] text-[#002B5C] mt-2 mb-1.5">More than a day in the room.</h2>
                    <p className="text-[#4B5563] mb-6">Every paying participant gets these — whatever the seat price.</p>
                    {/* Seven by default: 2 columns on tablets, 4 on desktop (4 + 3) — 3 columns left one card alone. */}
                    <div className={`grid md:grid-cols-2 gap-4 ${ws.benefits.length > 6 ? "lg:grid-cols-4" : "lg:grid-cols-3"}`}>
                        {ws.benefits.map((b, i) => (
                            <div key={i} className={`border p-5 ${b.badge ? "border-[#16A34A] bg-[#F0FDF4]" : "border-[#E5E7EB] bg-white"}`}>
                                {b.badge && <div className="text-[11px] font-bold tracking-wider text-[#15803D] uppercase">{b.badge}</div>}
                                <h3 className="mt-2 mb-1.5 text-[#002B5C] text-[17px] font-semibold">{b.title}</h3>
                                <p className="text-[#4B5563] text-sm leading-relaxed">{b.text}</p>
                            </div>
                        ))}
                    </div>
                </div>
            </section>
        ),
        addons: (bg) => (
            <section className={`${bg} py-14`}>
                <div className="max-w-[1180px] mx-auto px-5 md:px-7">
                    <Eyebrow>Add the books</Eyebrow>
                    <h2 className="font-serif text-[30px] md:text-[34px] text-[#002B5C] mt-2 mb-1.5">Take the books home.</h2>
                    <p className="text-[#4B5563] mb-6">Handed to you at the workshop — at workshop-only prices.{ebooks.length ? " Add the eBook too, for reading anywhere." : ""}</p>
                    <div className="grid md:grid-cols-2 gap-5">
                        <AddonTable head="Print book (collect at the workshop)" rows={books.map((b) => [b.title, b.author, b.price, b.list_price])}
                            bundle={addonBundle(books, ws.addons?.books_bundle_price, "Both books together", "All books together")} />
                        {ebooks.length > 0 && (
                            <AddonTable head="eBook add-on (Oakbridge eReader)" rows={ebooks.map((e) => [e.title, "with the print book", e.price, e.list_price])}
                                bundle={addonBundle(ebooks, ws.addons?.ebooks_bundle_price, "Both eBooks together", "All eBooks together")} />
                        )}
                    </div>
                    <p className="text-xs text-[#4B5563] mt-3">{ebooks.length ? "eBooks are available only with the matching print book. " : ""}Print books carry no GST{ebooks.length ? "; eBook prices include GST" : ""}.</p>
                </div>
            </section>
        ),
        agenda: (bg) => (
            <section className={`${bg} py-14`}>
                <div className="max-w-[1180px] mx-auto px-5 md:px-7 grid md:grid-cols-2 gap-12">
                    {(ws.agenda || []).length > 0 && (
                        <div>
                            <Eyebrow>Agenda</Eyebrow>
                            <h2 className="font-serif text-[30px] md:text-[34px] text-[#002B5C] mt-2">The day</h2>
                            <div className="border-l-2 border-[#F59E0B] ml-2 mt-5">
                                {ws.agenda.map((s, i) => (
                                    <div key={i} className="relative pl-6 pb-5">
                                        <span className="absolute -left-[7px] top-1 w-3 h-3 rounded-full bg-[#F59E0B]" />
                                        <span className="text-xs text-[#B45309] font-bold">{s.time}</span>
                                        <b className="block text-[#002B5C] my-0.5">{s.title}</b>
                                        {s.speaker && <span className="text-sm text-[#4B5563]">{s.speaker}</span>}
                                    </div>
                                ))}
                            </div>
                        </div>
                    )}
                    {(ws.trainers || []).length > 0 && (
                        <div>
                            <Eyebrow>Your trainers</Eyebrow>
                            <h2 className="font-serif text-[30px] md:text-[34px] text-[#002B5C] mt-2">Learn from the authors</h2>
                            <div className="grid grid-cols-2 gap-4 mt-5">
                                {ws.trainers.map((p, i) => (
                                    <div key={i} className="bg-white border border-[#E5E7EB] p-5 text-center">
                                        {p.photo
                                            ? <img src={mediaUrl(p.photo)} alt={p.name} className="w-[84px] h-[84px] rounded-full mx-auto mb-3 object-cover" loading="lazy" />
                                            : <div className="w-[84px] h-[84px] rounded-full mx-auto mb-3 bg-gradient-to-br from-[#002B5C] to-[#0B4A8B] text-[#F5B841] flex items-center justify-center font-serif text-2xl">{initials(p.name)}</div>}
                                        <b className="text-[#002B5C]">{p.name}</b>
                                        {p.role && <div className="text-[13px] text-[#4B5563]">{p.role}</div>}
                                    </div>
                                ))}
                            </div>
                        </div>
                    )}
                </div>
            </section>
        ),
        register: (bg) => (
            <section id="register" className={`${bg} py-14 scroll-mt-24`}>
                <div className="max-w-[1180px] mx-auto px-5 md:px-7">
                    <Eyebrow>Register</Eyebrow>
                    <h2 className="font-serif text-[30px] md:text-[34px] text-[#002B5C] mt-2 mb-1.5">Book your seats</h2>
                    {!open ? (
                        <p className="text-[#4B5563]" data-testid="workshop-closed">{stateText || "Bookings are closed."}</p>
                    ) : (
                        <>
                            <p className="text-[#4B5563] mb-6">Up to {max} attendees per booking{(tier?.price2 || tier?.price3) ? " — add colleagues and every seat drops to the group price" : ""}. No account needed — fill in the details, check the price breakup, pay securely.</p>
                            <div className="grid lg:grid-cols-[1.35fr_.85fr] gap-7 items-start">
                                <div>
                                    {/* Which seat they are buying — the seat type on sale today and its per-seat price at this group size. */}
                                    {tier && (
                                        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border border-[#16A34A] bg-[#F0FDF4] px-4 py-3 mb-3.5" data-testid="workshop-booking-seat">
                                            <span className="inline-flex items-center gap-1.5 bg-[#16A34A] text-white text-[11px] font-bold tracking-wider px-2.5 py-1 rounded-full uppercase">
                                                <span className="w-[7px] h-[7px] rounded-full bg-white animate-pulse" />{tier.name}
                                            </span>
                                            <span className="text-sm text-[#002B5C]">You're booking <b>{people.length} {tier.name} seat{people.length === 1 ? "" : "s"}</b> at <b>{formatINR(seatPrice(tier, people.length))}</b>{people.length > 1 ? " each" : ""}
                                                {seatPrice(tier, people.length) < tier.price && <span className="text-[#9CA3AF] line-through ml-1.5 text-xs">{formatINR(tier.price)}</span>}
                                                <span className="text-xs text-[#4B5563]"> · incl. GST</span>
                                            </span>
                                        </div>
                                    )}
                                    {people.map((a, i) => (
                                        <div key={i} className="bg-white border border-[#E5E7EB] p-4 md:p-5 mb-3.5" data-testid={`workshop-attendee-${i}`}>
                                            <h4 className="flex justify-between items-center gap-2 text-[#002B5C] font-semibold mb-3">
                                                <span>Attendee {i + 1}{tier && <span className="ml-2 align-middle text-[11px] font-semibold tracking-wide px-2 py-0.5 rounded-full bg-[#F0FDF4] text-[#15803D] border border-[#BBF7D0]">{tier.name} seat · {formatINR(seatPrice(tier, people.length))}</span>}</span>
                                                {i > 0 && <button type="button" onClick={() => setPeople((p) => p.filter((_, j) => j !== i))} className="text-xs text-[#CC0033] font-normal inline-flex items-center gap-1"><X className="w-3 h-3" />Remove</button>}
                                            </h4>
                                            <div className="grid md:grid-cols-2 gap-3">
                                                <Field label="Full name *" err={errors[`${i}.name`]} value={a.name} onChange={(v) => set(i, { name: v })} autoComplete={i ? "off" : "name"} />
                                                <Field label="Active email ID *" type="email" err={errors[`${i}.email`]} value={a.email} onChange={(v) => set(i, { email: v })} autoComplete={i ? "off" : "email"} />
                                                <Field label="WhatsApp number *" type="tel" err={errors[`${i}.whatsapp`]} value={a.whatsapp} onChange={(v) => set(i, { whatsapp: v })} autoComplete={i ? "off" : "tel"}
                                                    hint="Must be active on WhatsApp — we'll add this number to the 30-day expert support group" />
                                                <Field label="Organisation / designation (optional)" value={a.org} onChange={(v) => set(i, { org: v })} />
                                            </div>
                                            {/* Address — required for every attendee (certificates, delegate kit). */}
                                            <div className="grid md:grid-cols-6 gap-3 mt-3" data-testid={`workshop-address-${i}`}>
                                                <div className="md:col-span-6"><Field label="Address — house / flat, street, area *" err={errors[`${i}.line`]} value={a.address.line} onChange={(v) => setAddr(i, { line: v })} autoComplete={i ? "off" : "street-address"} /></div>
                                                <div className="md:col-span-2"><Field label="City *" err={errors[`${i}.city`]} value={a.address.city} onChange={(v) => setAddr(i, { city: v })} autoComplete={i ? "off" : "address-level2"} /></div>
                                                <label className="block text-xs text-[#4B5563] md:col-span-2">State *
                                                    <select value={a.address.state} onChange={(e) => setAddr(i, { state: e.target.value })}
                                                        className={`w-full mt-1 px-3 py-2.5 border text-sm bg-white text-[#1F2937] ${errors[`${i}.state`] ? "border-[#CC0033]" : "border-[#D1D5DB]"}`}>
                                                        <option value="">Select…</option>
                                                        {INDIAN_STATES.map((st) => <option key={st} value={st}>{st}</option>)}
                                                        <option value={OUTSIDE_INDIA}>{OUTSIDE_INDIA}</option>
                                                    </select>
                                                    {errors[`${i}.state`] && <div className="text-[11px] text-[#CC0033] mt-1">{errors[`${i}.state`]}</div>}
                                                </label>
                                                <div className="md:col-span-2"><Field label={a.address.state === OUTSIDE_INDIA ? "Postal code *" : "PIN code *"} type="text" err={errors[`${i}.pin`]} value={a.address.pin} onChange={(v) => setAddr(i, { pin: v })} autoComplete={i ? "off" : "postal-code"} /></div>
                                            </div>
                                            {books.length > 0 && (
                                                <div className="mt-3.5 border-t border-dashed border-[#E5E7EB] pt-3">
                                                    <div className="text-[13px] font-semibold text-[#002B5C]">Add books{a.name.trim() ? ` for ${a.name.trim().split(" ")[0]}` : ""} (collect at the workshop)</div>
                                                    {books.map((b) => {
                                                        const eb = ebooks.filter((e) => e.for === b.key);
                                                        const hasB = a.books.includes(b.key);
                                                        return (
                                                            <React.Fragment key={b.key}>
                                                                <Opt checked={hasB} onChange={() => toggle(i, b.key, "books")} title={b.title} sub={`${b.author ? `${b.author} · ` : ""}Print · collect at the workshop`} price={b.price} list={b.list_price} />
                                                                {eb.map((e) => (
                                                                    <Opt key={e.key} indent disabled={!hasB} checked={a.ebooks.includes(e.key)} onChange={() => toggle(i, e.key, "ebooks")}
                                                                        title="+ eBook of this book" sub={hasB ? "Access code by email" : "Tick the print book first"} price={e.price} list={e.list_price} plain />
                                                                ))}
                                                            </React.Fragment>
                                                        );
                                                    })}
                                                </div>
                                            )}
                                        </div>
                                    ))}
                                    {people.length < max && (
                                        <button type="button" onClick={() => setPeople((p) => [...p, EMPTY()])} className="w-full border border-dashed border-[#002B5C] bg-white text-[#002B5C] py-3 text-sm inline-flex items-center justify-center gap-1.5" data-testid="workshop-add-attendee">
                                            <Plus className="w-4 h-4" /> Add another attendee (up to {max})
                                        </button>
                                    )}
                                    <div className="bg-white border border-[#E5E7EB] p-4 md:p-5 mt-3.5">
                                        <h4 className="text-[#002B5C] font-semibold mb-3">Billing &amp; invoice</h4>
                                        <div className="grid md:grid-cols-2 gap-3">
                                            <Field label="Billing name (optional — defaults to attendee 1)" value={billing.name} onChange={(v) => setBilling((b) => ({ ...b, name: v }))} />
                                            <Field label="GSTIN (optional — for your firm's invoice)" err={errors.gstin} value={billing.gstin} onChange={(v) => setBilling((b) => ({ ...b, gstin: v.toUpperCase() }))} />
                                        </div>
                                    </div>
                                </div>

                                <div className="bg-white border border-[#E5E7EB] lg:sticky lg:top-24" data-testid="workshop-summary">
                                    <div className="bg-[#002B5C] text-white px-4 py-4">
                                        <Eyebrow className="!text-[#F5B841]">Price breakup</Eyebrow>
                                        <div className="font-serif text-xl mt-1">{people.length} seat{people.length === 1 ? "" : "s"} · {tier?.name}{tier && seatPrice(tier, people.length) < tier.price ? ` group price ${formatINR(seatPrice(tier, people.length))} each` : " price"}</div>
                                        {tier && people.length < max && (tier.price2 || tier.price3) && seatPrice(tier, people.length + 1) < seatPrice(tier, people.length) && (
                                            <div className="text-xs text-[#F5B841] mt-1">Add {people.length === 1 ? "a 2nd" : "a 3rd"} attendee and every seat drops to {formatINR(seatPrice(tier, people.length + 1))}</div>
                                        )}
                                    </div>
                                    {people.map((a, i) => (
                                        <div key={i} className="px-4 pt-3">
                                            <div className="text-sm font-semibold text-[#002B5C]">{a.name.trim() || `Attendee ${i + 1}`}</div>
                                            {attendeeLines(ws, tier, a, people.length).map((l) => (
                                                <React.Fragment key={l.kind}>
                                                    <div className={`flex justify-between text-sm py-1 ${l.kind === "free" ? "text-[#15803D] text-xs" : ""}`}>
                                                        <span>{l.label} {l.kind !== "free" && <span className="text-[11px] text-[#4B5563]">({l.gst ? "incl. GST" : "no GST"})</span>}</span>
                                                        <span>{formatINR(l.amount)}</span>
                                                    </div>
                                                    {l.saving > 0 && <div className="flex justify-between text-xs text-[#15803D] pb-1"><span>{l.kind === "seat" ? `Group price (was ${formatINR(l.amount + l.saving)})` : "Bundle price"}</span><span>−{formatINR(l.saving)}</span></div>}
                                                </React.Fragment>
                                            ))}
                                        </div>
                                    ))}
                                    <div className="border-t-2 border-[#002B5C] mt-2 px-4 py-3.5 flex justify-between text-xl font-bold text-[#002B5C]"><span>Total</span><span data-testid="workshop-total">{formatINR(total)}</span></div>
                                    <div className="text-[11px] text-[#4B5563] px-4 pb-3">Seat{ebooks.length ? " and eBook" : ""} prices include GST · print books carry no GST. A GST invoice is emailed with your confirmation.</div>
                                    <label className={`flex gap-2 text-xs px-4 py-3 border-t border-[#E5E7EB] ${errors.consent ? "bg-[#FEF2F2]" : ""}`}>
                                        <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} className="mt-0.5" data-testid="workshop-consent" />
                                        <span>{ws.consent_text || "I agree to the Terms & Conditions — no refunds once paid."} {ws.terms && <a href="#workshop-terms" className="underline">Read the terms</a>}</span>
                                    </label>
                                    <div className="px-4 pb-4">
                                        <button type="button" onClick={pay} disabled={paying} className="w-full inline-flex justify-center items-center gap-2 bg-[#F59E0B] text-[#002B5C] px-5 py-3.5 font-semibold disabled:opacity-60" data-testid="workshop-pay">
                                            <Lock className="w-4 h-4" />{paying ? "Opening secure payment…" : `Pay ${formatINR(total)} securely`}
                                        </button>
                                        <div className="text-[11px] text-[#4B5563] text-center mt-2">Razorpay · UPI, cards, net banking · seats held for 20 minutes while you pay</div>
                                    </div>
                                    {preview && <PreviewTools wid={ws.id} people={people} billing={billing} />}
                                </div>
                            </div>
                        </>
                    )}
                </div>
            </section>
        ),
        agenda_soon: (bg) => (
            <section className={`${bg} py-14`} data-testid="workshop-agenda-soon">
                <div className="max-w-[860px] mx-auto px-5 md:px-7 text-center">
                    <Eyebrow>Agenda</Eyebrow>
                    <h2 className="font-serif text-[30px] md:text-[34px] text-[#002B5C] mt-2 mb-2">{ws.agenda_soon.title}</h2>
                    {ws.agenda_soon.text && <p className="text-[#4B5563] max-w-[620px] mx-auto">{ws.agenda_soon.text}</p>}
                </div>
            </section>
        ),
        faq: (bg) => (
            <section className={`${bg} py-14`}>
                <div className="max-w-[860px] mx-auto px-5 md:px-7">
                    <Eyebrow>Questions</Eyebrow>
                    <h2 className="font-serif text-[30px] md:text-[34px] text-[#002B5C] mt-2 mb-5">Good to know</h2>
                    {(ws.faqs || []).map((f, i) => (
                        <details key={i} open={i === 0} className="bg-white border border-[#E5E7EB] px-4 py-3.5 mb-2.5">
                            <summary className="cursor-pointer font-semibold text-[#002B5C]">{f.q}</summary>
                            <p className="text-[#4B5563] mt-2.5 whitespace-pre-line">{f.a}</p>
                        </details>
                    ))}
                    {ws.terms && (
                        <details id="workshop-terms" className="bg-white border border-[#E5E7EB] px-4 py-3.5 mb-2.5 scroll-mt-24">
                            <summary className="cursor-pointer font-semibold text-[#002B5C]">Terms &amp; Conditions</summary>
                            <p className="text-[#4B5563] mt-2.5 whitespace-pre-line text-sm">{ws.terms}</p>
                        </details>
                    )}
                </div>
            </section>
        ),
    };

    return (
        <div className="bg-[#FBF8F1] text-[#1F2937]" data-testid="workshop-page">
            <Seo title={`${ws.title} — Oakbridge Academy`} description={ws.lead} path="/academy" />
            {preview && (
                <div className="bg-[#FFF7E6] border-b border-dashed border-[#F59E0B] text-[#7A4B00] text-sm text-center px-4 py-2" data-testid="workshop-preview-banner">
                    <b>Preview</b> — hidden from customers until a super admin publishes it in Admin → Academy workshops. Payment is switched off here.
                </div>
            )}

            {/* HERO */}
            <div className="max-w-[1180px] mx-auto px-5 md:px-7 pt-10 md:pt-14 pb-10 grid lg:grid-cols-[1.25fr_.9fr] gap-10 items-start">
                <div>
                    <Eyebrow>Oakbridge Academy · Workshop</Eyebrow>
                    <h1 className="font-serif text-[34px] md:text-[46px] leading-[1.08] text-[#002B5C] mt-3 mb-4">{ws.title}</h1>
                    {ws.lead && <p className="text-[17px] leading-relaxed text-[#4B5563] max-w-[640px]">{ws.lead}</p>}
                    <div className="flex flex-wrap gap-2.5 my-5">
                        {facts.map(([k, v]) => (
                            <div key={k} className="bg-white border border-[#E5E7EB] px-3.5 py-2.5 text-sm">{k}<b className="block text-[#002B5C] text-[15px]">{v}</b></div>
                        ))}
                    </div>
                    <div className="flex flex-wrap gap-2">
                        {open && <a href="#register" className="inline-flex items-center gap-2 bg-[#002B5C] text-white px-5 py-3.5 font-semibold">Register now <ArrowRight className="w-4 h-4" /></a>}
                        {sections.includes("seats") && <a href="#seats" className="inline-flex items-center gap-2 bg-white text-[#002B5C] border border-[#002B5C] px-5 py-3.5 font-semibold">See seats &amp; prices</a>}
                    </div>
                </div>
                <div className="bg-[#002B5C] text-white p-6" data-testid="workshop-price-card">
                    {tier && ws.state !== "sold_out" ? (
                        <>
                            {fill(pc.badge) && (
                                <span className="inline-flex items-center gap-1.5 bg-[#16A34A] text-white text-[11px] font-bold tracking-wider px-2.5 py-1 rounded-full uppercase">
                                    <span className="w-[7px] h-[7px] rounded-full bg-white animate-pulse" />{fill(pc.badge)}
                                </span>
                            )}
                            <div className="font-serif text-[52px] leading-none mt-3.5 mb-1">
                                {formatINR(tier.price)}
                                {pc.show_strike && top > tier.price && <span className="text-[#93A4BF] line-through text-lg ml-2">{formatINR(top)}</span>}
                            </div>
                            {fill(pc.save_text) && <div className="text-[#F5B841] text-sm">{fill(pc.save_text)}</div>}
                            {fill(pc.group_text) && <div className="mt-3 text-sm text-[#C7D2FE]" data-testid="workshop-group-offer">{fill(pc.group_text)}</div>}
                            {(fill(pc.soon_title) || fill(pc.soon_text)) && (
                                <div className="my-4 px-3.5 py-3 border border-[#F5B841]/50 bg-[#F5B841]/10 text-sm">
                                    {fill(pc.soon_title) && <b>{fill(pc.soon_title)}</b>} {fill(pc.soon_text) && <span className="text-[#C7D2FE]">{fill(pc.soon_text)}</span>}
                                </div>
                            )}
                            {ws.few_left ? <div className="mb-3 inline-block bg-[#FEF2F2] text-[#B91C1C] text-xs font-semibold px-2.5 py-1 rounded-full" data-testid="workshop-few-left">Only {ws.few_left} seat{ws.few_left === 1 ? "" : "s"} left</div> : null}
                            {open && fill(pc.button) && <a href="#register" className="mt-1 flex justify-center items-center gap-2 bg-[#F59E0B] text-[#002B5C] px-5 py-3.5 font-semibold">{fill(pc.button)}</a>}
                        </>
                    ) : (
                        <div className="font-serif text-3xl py-6">{(ws.state === "sold_out" ? pc.sold_out : pc.closed) || stateText || "Bookings closed"}</div>
                    )}
                    {(pc.perks || []).length > 0 && (
                        <div className="text-xs text-[#C7D2FE] mt-3 flex flex-wrap gap-x-3 gap-y-1">
                            {pc.perks.map((x, i) => <span key={i}>✓ {x}</span>)}
                        </div>
                    )}
                </div>
            </div>

            {/* Everything below the banner, in the order dragged in Admin (ws.layout). Hidden
                sections and sections with nothing in them are skipped, and the white /
                cream bands alternate by position so any order still reads as stripes. */}
            {sections.map((key, i) => <React.Fragment key={key}>{BLOCKS[key](i % 2 === 0 ? "bg-white border-y border-[#E5E7EB]" : "")}</React.Fragment>)}

            {/* Mobile: the price and a way to the form, above the bottom tray, clear of the chat button */}
            {open && tier && (
                <div className="md:hidden fixed left-2 right-[84px] z-30 bg-white border border-[#002B5C] shadow-lg flex items-center gap-2 px-3 py-2"
                    style={{ bottom: "calc(var(--tray-h, 0px) + 0.5rem)" }} data-testid="workshop-sticky-bar">
                    <div className="flex-1 min-w-0"><b className="text-[#002B5C]">{formatINR(tier.price)}</b> <span className="text-xs text-[#4B5563]">{tier.name} · on now</span></div>
                    <a href="#register" className="bg-[#002B5C] text-white px-3 py-2 text-sm font-medium">Register</a>
                </div>
            )}
        </div>
    );
}

// The bundle row strikes the sum of the ORIGINAL prices when every item has one
// (else the sum of the workshop prices), and "save" is against whatever is struck.
function addonBundle(items, price, two, many) {
    if (!price || items.length < 2) return null;
    const allList = items.every((x) => Number(x.list_price) > Number(x.price));
    const full = items.reduce((s, x) => s + Number((allList ? x.list_price : x.price) || 0), 0);
    return { label: items.length === 2 ? two : many, price, was: full > price ? full : 0, saving: full - price };
}

// The struck original price (MRP) — only when it's really higher than ours.
export const Was = ({ list, price, className = "" }) =>
    Number(list) > Number(price) ? <span className={`text-[#9CA3AF] line-through font-normal mr-1.5 ${className}`}>{formatINR(list)}</span> : null;

function AddonTable({ head, rows, bundle }) {
    return (
        <table className="w-full bg-white border border-[#E5E7EB] text-sm">
            <thead><tr><th className="bg-[#F5F7FA] text-[11px] tracking-widest uppercase text-[#4B5563] text-left px-4 py-3">{head}</th><th className="bg-[#F5F7FA] text-[11px] tracking-widest uppercase text-[#4B5563] text-right px-4 py-3">Price</th></tr></thead>
            <tbody>
                {rows.map(([t, s, p, list]) => (
                    <tr key={t} className="border-t border-[#E5E7EB]"><td className="px-4 py-3"><b>{t}</b>{s && <><br /><span className="text-[#4B5563] text-xs">{s}</span></>}</td>
                        <td className="px-4 py-3 text-right whitespace-nowrap"><Was list={list} price={p} className="text-xs" />{formatINR(p)}</td></tr>
                ))}
                {bundle && (
                    <tr className="border-t border-[#E5E7EB] text-[#15803D] font-semibold"><td className="px-4 py-3">{bundle.label}</td>
                        <td className="px-4 py-3 text-right"><span className="whitespace-nowrap"><Was list={bundle.was} price={bundle.price} className="text-xs" />{formatINR(bundle.price)}</span>{bundle.saving > 0 && <span className="block font-normal text-xs">save {formatINR(bundle.saving)}</span>}</td></tr>
                )}
            </tbody>
        </table>
    );
}

/*
 * Admin-only test tools on the preview page: send what a real booking sends —
 * each attendee's confirmation (codes, books, WhatsApp note), the GST invoice
 * PDF and the team alert — ONLY to the address typed here, marked TEST. Uses
 * the attendees filled in above, or one sample attendee if the form is empty.
 * Takes no seats or codes and makes no booking (backend/workshops.py).
 */
export function PreviewTools({ wid, people, billing }) {
    const [to, setTo] = useState("");
    const [busy, setBusy] = useState("");
    const filled = people.some((a) => a.name.trim() || a.email.trim());
    const body = () => ({ to: to.trim(), attendees: filled ? people : [], billing });
    const send = async () => {
        if (!EMAIL_RE.test(to.trim())) { toast.error("Type the email address to send the test to."); return; }
        setBusy("mail");
        try {
            const r = await api.post(`/admin/workshops/${wid}/test-email`, body()).then((x) => x.data);
            toast.success(`Sent ${r.sent} of ${r.expected} test emails to ${to.trim()} (${r.used === "form" ? "your form" : "a sample attendee"}, ₹${Number(r.total).toLocaleString("en-IN")}, ${r.tax_split === "igst" ? "IGST" : "CGST + SGST"}).`);
        } catch (e) { toast.error(formatApiError(e)); }
        setBusy("");
    };
    const invoice = async () => {
        setBusy("pdf");
        try {
            const r = await api.post(`/admin/workshops/${wid}/test-invoice`, body(), { responseType: "blob" });
            window.open(URL.createObjectURL(r.data), "_blank", "noopener");
        } catch (e) { toast.error(formatApiError(e)); }
        setBusy("");
    };
    return (
        <div className="border-t border-dashed border-[#F59E0B] bg-[#FFFBEB] px-4 py-4" data-testid="workshop-preview-tools">
            <div className="text-[11px] font-bold tracking-wider uppercase text-[#92400E]">Preview test tools · staff only</div>
            <p className="text-xs text-[#7A4B00] mt-1">Sends the attendee confirmation{people.length > 1 ? "s" : ""}, the invoice and the team alert {filled ? "for the attendees above" : "for a sample attendee (the form is empty)"} — only to this address, marked TEST. No seats, codes or bookings are used.</p>
            <div className="flex gap-2 mt-2">
                <input type="email" value={to} onChange={(e) => setTo(e.target.value)} placeholder="you@oakbridge.in" className="flex-1 min-w-0 px-3 py-2 border border-[#D1D5DB] text-sm bg-white" data-testid="workshop-test-to" />
                <button type="button" onClick={send} disabled={!!busy} className="bg-[#002B5C] text-white px-3 py-2 text-sm disabled:opacity-60" data-testid="workshop-test-send">{busy === "mail" ? "Sending…" : "Send test emails"}</button>
            </div>
            <button type="button" onClick={invoice} disabled={!!busy} className="mt-2 text-sm text-[#002B5C] underline disabled:opacity-60" data-testid="workshop-test-invoice">{busy === "pdf" ? "Making invoice…" : "Open test invoice (PDF)"}</button>
        </div>
    );
}

export function Field({ label, value, onChange, err, hint, type = "text", autoComplete }) {
    return (
        <label className="block text-xs text-[#4B5563]">{label}
            <input type={type} value={value} onChange={(e) => onChange(e.target.value)} autoComplete={autoComplete}
                className={`w-full mt-1 px-3 py-2.5 border text-sm bg-white text-[#1F2937] ${err ? "border-[#CC0033]" : "border-[#D1D5DB]"}`} />
            {err ? <div className="text-[11px] text-[#CC0033] mt-1">{err}</div> : hint ? <div className="text-[11px] text-[#15803D] mt-1 flex gap-1"><Check className="w-3 h-3 mt-0.5 shrink-0" />{hint}</div> : null}
        </label>
    );
}

export function Opt({ checked, onChange, title, sub, price, list, disabled, indent, plain }) {
    return (
        <label className={`flex items-start gap-2.5 px-2.5 py-2 border border-[#E5E7EB] mt-2 bg-[#FCFCFD] ${indent ? "ml-6" : ""} ${disabled ? "opacity-45 cursor-not-allowed" : "cursor-pointer"}`}>
            <input type="checkbox" checked={checked} disabled={disabled} onChange={onChange} className="mt-1" />
            <span className="text-sm">{plain ? title : <b>{title}</b>}<small className="block text-[#4B5563]">{sub}</small></span>
            <span className="ml-auto font-semibold text-[#002B5C] whitespace-nowrap text-sm"><Was list={list} price={price} className="text-xs" />{formatINR(price)}</span>
        </label>
    );
}
