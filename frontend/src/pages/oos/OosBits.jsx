import React, { useCallback, useEffect, useRef, useState } from "react";
import { Mail, Clock, BellOff, X } from "lucide-react";
import { toast } from "sonner";
import { oos, URGENCY, fmtDate, daysLate } from "../../lib/oos";
import { formatApiError } from "../../lib/api";

/* Shared pieces for the OOS screens. Phone first: 44px+ tap targets, full-width
   controls, sheets that cover the screen on a phone and centre on a desktop. */

export const btn = "inline-flex items-center justify-center gap-1.5 min-h-[44px] px-4 text-sm font-medium transition-colors disabled:opacity-50";
export const btnPrimary = `${btn} bg-[#002B5C] text-white hover:bg-[#0B4A8B]`;
export const btnGhost = `${btn} border border-[#CBD5E1] bg-white text-[#002B5C] hover:border-[#002B5C]`;
export const input = "w-full min-h-[44px] border border-[#CBD5E1] bg-white px-3 text-[15px] focus:outline-none focus:border-[#002B5C]";
export const card = "bg-white border border-[#E5E7EB]";

export function Due({ due, urgency, lateDays }) {
    const u = URGENCY[urgency || "none"];
    // lateDays from the server counts WORKING days (HRM calendar) when that's on.
    const late = urgency === "overdue" ? (lateDays ?? daysLate(due)) : 0;
    return (
        <span className={`inline-block text-[11px] font-medium px-2 py-0.5 rounded-full whitespace-nowrap ${u.cls}`}>
            {urgency === "overdue" ? `${late} day${late === 1 ? "" : "s"} late` : urgency === "today" ? "Due today" : due ? `Due ${fmtDate(due)}` : u.label}
        </span>
    );
}

export function Sheet({ title, onClose, children, footer }) {
    useEffect(() => {
        const k = (e) => e.key === "Escape" && onClose();
        window.addEventListener("keydown", k);
        const prev = document.body.style.overflow;
        document.body.style.overflow = "hidden";
        return () => { window.removeEventListener("keydown", k); document.body.style.overflow = prev; };
    }, [onClose]);
    return (
        <div className="fixed inset-0 z-50 bg-black/40 flex md:items-center md:justify-center" role="dialog" aria-modal="true" aria-label={title}>
            <div className="bg-white w-full h-full md:h-auto md:max-h-[88vh] md:max-w-lg flex flex-col">
                <div className="flex items-center justify-between px-4 py-3 border-b border-[#E5E7EB]">
                    <h2 className="font-serif text-xl text-[#002B5C]">{title}</h2>
                    <button type="button" onClick={onClose} aria-label="Close" className="p-2.5 -m-2.5"><X size={22} /></button>
                </div>
                <div className="flex-1 overflow-y-auto p-4 space-y-4">{children}</div>
                {footer && <div className="p-4 border-t border-[#E5E7EB] flex gap-2 [padding-bottom:max(1rem,env(safe-area-inset-bottom))]">{footer}</div>}
            </div>
        </div>
    );
}

export function Label({ children, hint }) {
    return (
        <span className="block text-sm font-medium text-[#002B5C] mb-1">
            {children}{hint && <span className="font-normal text-[#6B7280]"> · {hint}</span>}
        </span>
    );
}

/** Search the catalogue by title / ISBN / author and pick one book. */
export function BookPicker({ value, onPick, placeholder = "Search title or ISBN" }) {
    const [q, setQ] = useState("");
    const [rows, setRows] = useState([]);
    useEffect(() => {
        if (q.trim().length < 2) { setRows([]); return undefined; }
        const t = setTimeout(() => oos.books(q).then(setRows).catch(() => setRows([])), 250);
        return () => clearTimeout(t);
    }, [q]);
    if (value) {
        return (
            <div className="flex items-center gap-2 border border-[#CBD5E1] px-3 py-2 bg-[#F8FAFC]">
                <span className="flex-1 text-sm">{value.title}<span className="text-[#6B7280]"> · MRP ₹{value.original_price || value.price || "—"}</span></span>
                <button type="button" onClick={() => onPick(null)} className="text-sm underline p-2 -m-2">Change</button>
            </div>
        );
    }
    return (
        <div>
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={placeholder} className={input} aria-label="Search books" />
            {rows.length > 0 && (
                <ul className="border border-t-0 border-[#CBD5E1] divide-y divide-[#E5E7EB] bg-white">
                    {rows.map((b) => (
                        <li key={b.id}>
                            <button type="button" onClick={() => { onPick(b); setQ(""); }} className="w-full text-left px-3 py-2.5 min-h-[44px] hover:bg-[#F5F7FA]">
                                <span className="block text-sm text-[#002B5C]">{b.title}</span>
                                <span className="block text-xs text-[#6B7280]">{[b.author, b.isbn, `MRP ₹${b.original_price || b.price || "—"}`, `stock ${b.stock ?? "—"}`].filter(Boolean).join(" · ")}</span>
                            </button>
                        </li>
                    ))}
                </ul>
            )}
        </div>
    );
}

/** People who can UPDATE this area (the only ones a task can go to). */
export function PersonSelect({ people, area, value, onChange, allowNone = true, label = "Assigned to" }) {
    const opts = (people || []).filter((p) => p.can_update.includes(area));
    return (
        <select value={value || ""} onChange={(e) => onChange(e.target.value || null)} className={input} aria-label={label}>
            {allowNone && <option value="">Unassigned</option>}
            {opts.map((p) => <option key={p.id} value={p.id}>{p.name}{p.designation ? ` · ${p.designation}` : ""}</option>)}
        </select>
    );
}

export function Empty({ children }) {
    return <p className="text-sm text-[#6B7280] border border-dashed border-[#CBD5E1] bg-white p-6 text-center">{children}</p>;
}

export const errText = formatApiError;

/** "Ask for more time": a later date and why. The person's manager / the task's
 *  creator / Management decide in My tasks. */
export function MoreTimeSheet({ kind, refId, currentDue, label, onClose, onDone }) {
    const [due, setDue] = useState("");
    const [reason, setReason] = useState("");
    const [busy, setBusy] = useState(false);
    const send = async () => {
        if (!due) { toast.error("Pick the new date."); return; }
        if (reason.trim().length < 3) { toast.error("Say why you need more time."); return; }
        setBusy(true);
        try { await oos.requestMoreTime({ kind, ref_id: refId, new_due: due, reason: reason.trim() }); toast.success("Asked — you'll get an email with the answer."); onDone(); }
        catch (e) { toast.error(formatApiError(e)); } finally { setBusy(false); }
    };
    return (
        <Sheet title="Ask for more time" onClose={onClose}
            footer={<><button type="button" onClick={onClose} className={`${btnGhost} flex-1`}>Cancel</button><button type="button" disabled={busy} onClick={send} className={`${btnPrimary} flex-1`}>{busy ? "Sending…" : "Send request"}</button></>}>
            <p className="text-sm text-[#4B5563]">{label} · due now {fmtDate(currentDue)}</p>
            <label className="block"><Label>New due date</Label><input type="date" min={currentDue || undefined} value={due} onChange={(e) => setDue(e.target.value)} className={input} /></label>
            <label className="block"><Label>Why</Label><textarea rows={3} value={reason} onChange={(e) => setReason(e.target.value)} className={`${input} py-2`} placeholder="Waiting for the author's corrections" /></label>
        </Sheet>
    );
}

/** A due-date change needs a reason (it's kept and shown in Reports). */
export function askReason(from, to) {
    const r = window.prompt(`Why is the due date moving${from ? ` from ${fmtDate(from)}` : ""} to ${fmtDate(to)}?`);
    if (r === null) return null;
    if (r.trim().length < 3) { toast.error("Say why the date is moving."); return null; }
    return r.trim();
}

/**
 * The "how should we tell them?" pop-up (Dec 2026). Shown before an
 * assignment, a due-date change, a new task or an access change reaches
 * someone: email now (urgent), put it in their 10 am mail, or don't email.
 *   const [ask, notifyUi] = useNotifyAsk();
 *   const when = await ask({ name: "Ravi", urgent: false });   // null = cancelled
 *   …render {notifyUi} somewhere in the component.
 */
export function useNotifyAsk() {
    const [q, setQ] = useState(null);
    const resolver = useRef(null);
    const ask = useCallback((opts) => new Promise((resolve) => { resolver.current = resolve; setQ(opts || {}); }), []);
    const done = (v) => { setQ(null); const r = resolver.current; resolver.current = null; if (r) r(v); };
    const ui = q ? (
        <Sheet title={`Tell ${q.name || "them"}?`} onClose={() => done(null)}>
            <p className="text-sm text-[#4B5563]">{q.what || "They'll get an email about this."}</p>
            {[["now", Mail, "Email now", "Urgent — they get it straight away."],
              ["digest", Clock, "In the 10 am mail", "Bundled with their tasks tomorrow morning (or today, if before 10)."],
              ["none", BellOff, "Don't email", "They'll still see it in OOS."]].map(([k, I, l, d]) => (
                <button key={k} type="button" onClick={() => done(k)} data-testid={`notify-${k}`}
                    className={`w-full text-left flex items-start gap-3 p-3 border min-h-[60px] ${(q.urgent ? "now" : "digest") === k ? "border-[#002B5C] bg-[#EEF2F7]" : "border-[#CBD5E1] bg-white"}`}>
                    <I size={18} className="mt-0.5 text-[#002B5C] shrink-0" aria-hidden="true" />
                    <span className="text-sm"><b className="font-medium text-[#002B5C]">{l}</b><span className="block text-xs text-[#6B7280]">{d}</span></span>
                </button>
            ))}
        </Sheet>
    ) : null;
    return [ask, ui];
}

/** A due date you change on purpose: pick the date, then "Move date". (Typing a
 *  date with the keyboard passes through several valid dates; acting on each
 *  would ask "why?" again and again.) */
export function DueEditor({ value, onMove }) {
    const [v, setV] = useState(value || "");
    useEffect(() => { setV(value || ""); }, [value]);
    const changed = v && v !== (value || "");
    return (
        <div className="flex gap-2">
            <input type="date" value={v} onChange={(e) => setV(e.target.value)} className={input} aria-label="Due date" />
            {changed && <button type="button" onClick={() => onMove(v)} className={`${btnPrimary} shrink-0`}>Move date</button>}
        </div>
    );
}
