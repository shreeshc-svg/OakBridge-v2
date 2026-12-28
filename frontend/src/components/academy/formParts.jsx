import React, { useState } from "react";
import { toast } from "sonner";
import { CalendarDays, Check, MapPin, Users } from "lucide-react";
import { api, formatApiError, formatINR } from "../../lib/api";
import { longDay } from "../../lib/workshopDay";
import { EMAIL_RE } from "../../lib/workshopPrice";

/*
 * Form parts shared by the workshop registration (RegisterModal: pop-up in staff
 * preview, full page at /academy/register). Moved here from the old
 * single-workshop page (WorkshopPage.jsx), removed in Dec 2026 when the Academy
 * page became the one place for everything Academy.
 */

// The struck original price (MRP) — only when it's really higher than ours.
export const Was = ({ list, price, className = "" }) =>
    Number(list) > Number(price) ? <span className={`text-[#9CA3AF] line-through font-normal mr-1.5 ${className}`}>{formatINR(list)}</span> : null;

/*
 * Admin-only test tools on the preview page: send what a real booking sends —
 * each attendee's confirmation (codes, books, WhatsApp note), the GST invoice
 * PDF and the team alert — ONLY to the address typed here, marked TEST. Uses
 * the attendees filled in above, or one sample attendee.
 * Takes no seats or codes and makes no booking (backend/workshops.py).
 *
 * `ready` = every attendee's details AND address pass the form's own checks.
 * The addresses are typed on this same step (Dec 2026), so the form is often
 * half filled when someone presses Send. The server quietly swaps an incomplete
 * attendee for the sample one; sending the sample on purpose, and saying so
 * here, means nobody mistakes the sample's email for a test of their own form.
 */
export function PreviewTools({ wid, people, billing, ready }) {
    const [to, setTo] = useState("");
    const [busy, setBusy] = useState("");
    const body = () => ({ to: to.trim(), attendees: ready ? people : [], billing });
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
            <p className="text-xs text-[#7A4B00] mt-1">Sends the attendee confirmation{ready && people.length > 1 ? "s" : ""}, the invoice and the team alert {ready ? "for the attendees above" : "for a sample attendee (complete every address above to test with yours)"} — only to this address, marked TEST. No seats, codes or bookings are used.</p>
            <div className="flex gap-2 mt-2">
                <input type="email" value={to} onChange={(e) => setTo(e.target.value)} placeholder="you@oakbridge.in" aria-label="Email address for the test" className="flex-1 min-w-0 px-3 py-2 border border-[#D1D5DB] text-sm bg-white" data-testid="workshop-test-to" />
                <button type="button" onClick={send} disabled={!!busy} className="bg-[#002B5C] text-white px-3 py-2 text-sm disabled:opacity-60" data-testid="workshop-test-send">{busy === "mail" ? "Sending…" : "Send test emails"}</button>
            </div>
            <button type="button" onClick={invoice} disabled={!!busy} className="mt-2 text-sm text-[#002B5C] underline disabled:opacity-60" data-testid="workshop-test-invoice">{busy === "pdf" ? "Making invoice…" : "Open test invoice (PDF)"}</button>
        </div>
    );
}

/*
 * One labelled input. `id` is required and does three jobs: it ties the label to
 * the box, it ties the error to the box (aria-describedby), and it is how
 * RegisterModal finds the first bad field to scroll to (`reg-<error key>`).
 *
 * The error sits OUTSIDE the <label>: inside it, a screen reader reads the error
 * as part of the field's name every time. It has no role="alert" of its own —
 * one press of Continue can flag a dozen fields and each would be read out in
 * turn. The form moves focus to the first bad field instead, which reads that
 * field's name, "invalid" and its error, once.
 *
 * SCROLL_ROOM keeps a focused field clear of the sticky header above it and, on
 * phones, of the page's bottom tray + total/Continue bar below it (64 + 68 px):
 * the browser honours scroll-margin when it brings a focused field into view.
 * The 16px minimum that stops iOS zooming is a site-wide rule in index.css.
 */
export const SCROLL_ROOM = "scroll-mt-28 scroll-mb-40";
export const inputClass = (err) => `block w-full mt-1 px-3 py-2.5 border text-sm bg-white text-[#1F2937] ${SCROLL_ROOM} ${err ? "border-[#CC0033]" : "border-[#D1D5DB]"}`;
export const errorProps = (id, err) => (err ? { "aria-invalid": true, "aria-describedby": `${id}-err` } : {});
export const FieldError = ({ id, err }) => (err ? <div id={`${id}-err`} className="text-xs text-[#CC0033] mt-1">{err}</div> : null);

export function Field({ id, label, value, onChange, err, type = "text", inputMode, autoComplete, placeholder }) {
    return (
        <div className="text-xs text-[#4B5563]">
            <label htmlFor={id}>{label}</label>
            <input id={id} type={type} inputMode={inputMode} value={value} onChange={(e) => onChange(e.target.value)} autoComplete={autoComplete} placeholder={placeholder}
                className={inputClass(err)} {...errorProps(id, err)} />
            <FieldError id={id} err={err} />
        </div>
    );
}

/*
 * What the event is, above the registration form (/academy/register, step 1).
 * 52 people opened that page from an email and none got past step 1: on a phone
 * it opened on a price and eight empty boxes, with no date, venue or reason to
 * come. Everything here is the workshop's own data, so an edit in Admin shows
 * without a deploy; an empty value drops its line rather than showing a gap.
 */
export const workshopDate = longDay;

/* One line — the pop-up, and steps 2 and 3 of the page, where the visitor already knows the event. */
export const EventLine = ({ ws }) => {
    const text = [workshopDate(ws.date), ws.venue].filter(Boolean).join(" · ");
    return text ? <div className="text-xs md:text-sm text-[#4B5563] mt-0.5" data-testid="reg-event-line">{text}</div> : null;
};

export function EventIntro({ ws, children }) {
    const date = workshopDate(ws.date);
    // Titles only, and four at most: the form has to stay within reach on a phone.
    const benefits = (ws.benefits || []).map((b) => b?.title).filter(Boolean).slice(0, 4);
    return (
        <section aria-labelledby="reg-title" className="md:grid md:grid-cols-2 bg-[#2A2163] text-white" data-testid="reg-event">
            <div className="px-4 md:px-6 py-5 md:py-7">
                <div className="flex items-start justify-between gap-3">
                    <div className="text-xs font-bold tracking-[0.12em] uppercase text-[#D9D5F8]">OakBridge Academy workshop</div>
                    {children}
                </div>
                <h1 id="reg-title" className="font-serif text-[26px] md:text-3xl leading-tight mt-1">{ws.title}</h1>
                {ws.lead && <p className="text-sm text-[#E5E2FA] mt-1.5 line-clamp-4 md:line-clamp-none">{ws.lead}</p>}
                <div className="mt-3 space-y-1.5 text-sm">
                    {(date || ws.time_text) && <div className="flex gap-2"><CalendarDays className="w-4 h-4 mt-0.5 shrink-0" aria-hidden="true" /><span>{date && <b>{date}</b>}{date && ws.time_text ? " · " : ""}{ws.time_text}</span></div>}
                    {ws.venue && <div className="flex gap-2"><MapPin className="w-4 h-4 mt-0.5 shrink-0" aria-hidden="true" /><span>{ws.venue}</span></div>}
                    {/* Named speakers are the strongest reason to book (Admin → Academy workshops → Speakers). */}
                    {(ws.trainers || []).some((p) => p?.name && !/^(speaker|faculty|trainer) name$/i.test(p.name)) && <div className="flex gap-2"><Users className="w-4 h-4 mt-0.5 shrink-0" aria-hidden="true" /><span>With {ws.trainers.map((p) => p.name).filter((x) => x && !/^(speaker|faculty|trainer) name$/i.test(x)).join(", ")}</span></div>}
                </div>
            </div>
            {benefits.length > 0 && (
                <ul className="px-4 md:px-6 py-3.5 md:py-7 space-y-1.5 md:space-y-2.5 text-sm text-[#2A2163] bg-[#F6F5FD] md:flex md:flex-col md:justify-center" data-testid="reg-benefits">
                    {benefits.map((t, i) => <li key={i} className="flex gap-2"><Check className="w-4 h-4 mt-0.5 shrink-0 text-[#16A34A]" aria-hidden="true" />{t}</li>)}
                </ul>
            )}
        </section>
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
