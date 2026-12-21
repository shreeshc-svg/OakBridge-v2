import React, { useState } from "react";
import { toast } from "sonner";
import { Check } from "lucide-react";
import { api, formatApiError, formatINR } from "../../lib/api";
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
