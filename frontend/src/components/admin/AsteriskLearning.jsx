import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Pencil, Plus, RefreshCw, Trash2, X } from "lucide-react";
import { api, formatApiError } from "../../lib/api";

/*
 * Admin → Asterisk AI → Learning (backend/chat_learn.py, 30 Dec 2026).
 *
 * Questions Asterisk couldn't answer well arrive here by themselves every night.
 * Someone writes the answer and switches it on; from then Asterisk uses it for
 * similar questions. An answer customers mark 👎 three times comes back here.
 */
const IN = "w-full border border-[#D1D5DB] px-2.5 py-2 text-sm bg-white";
const BTN = "inline-flex items-center gap-1.5 border border-[#002B5C] text-[#002B5C] bg-white px-3 py-2 text-sm disabled:opacity-50";
const BTN_P = "inline-flex items-center gap-1.5 bg-[#002B5C] text-white px-3 py-2 text-sm disabled:opacity-50";
const LABEL = { proposed: "Needs an answer", approved: "In use", off: "Off" };
const TONE = { proposed: "bg-[#FEF3C7] text-[#92400E]", approved: "bg-[#DCFCE7] text-[#166534]", off: "bg-[#F1F5F9] text-[#475569]" };
const base = "/admin/asterisk-chats/learning";
const BLANK = { q: "", a: "", alts: [], status: "approved" };

export default function AsteriskLearning({ onOpen, mayDelete }) {
    const [d, setD] = useState(null);
    const [q, setQ] = useState("");
    const [status, setStatus] = useState("");
    const [edit, setEdit] = useState(null);
    const [busy, setBusy] = useState(false);
    const load = useCallback(() => api.get(`${base}/list`, { params: { q: q.trim() || undefined, status: status || undefined } }).then((r) => setD(r.data))
        .catch((e) => { toast.error(formatApiError(e)); setD({ rows: [], counts: {} }); }), [q, status]);
    useEffect(() => { const t = setTimeout(load, 250); return () => clearTimeout(t); }, [load]);

    const run = async (fn, ok) => {
        setBusy(true);
        try { const r = await fn(); toast.success(typeof ok === "function" ? ok(r.data) : ok); await load(); return true; } catch (e) { toast.error(formatApiError(e)); return false; } finally { setBusy(false); }
    };
    const put = (r, patch, ok) => run(() => api.put(`${base}/item/${r.id}`, { q: r.q, a: r.a, alts: r.alts || [], status: r.status, ...patch }), ok);
    const save = async (e) => {
        e.preventDefault();
        const body = { q: edit.q, a: edit.a, status: edit.status, alts: String(edit.altText || "").split("\n") };
        if (await run(() => (edit.id ? api.put(`${base}/item/${edit.id}`, body) : api.post(`${base}/item`, body)), edit.status === "approved" ? "Saved. Asterisk uses it within a minute." : "Saved.")) setEdit(null);
    };
    const open = (r) => setEdit({ ...r, status: r.status === "proposed" ? "approved" : r.status, altText: (r.alts || []).join("\n") });
    const c = d?.counts || {};

    return (
        <div className="space-y-4" data-testid="asterisk-learning">
            <p className="text-sm text-[#4B5563] max-w-3xl">Every night, questions Asterisk couldn&apos;t answer well are added here. Write the answer once and Asterisk uses it whenever someone asks something similar. Nothing is used until you switch it on, and an answer customers keep marking 👎 is taken out by itself.</p>
            <div className="flex flex-wrap gap-2">
                {[["", "All"], ["proposed", `Needs an answer (${c.proposed ?? 0})`], ["approved", `In use (${c.approved ?? 0})`], ["off", `Off (${c.off ?? 0})`]].map(([k, l]) => (
                    <button key={k || "all"} type="button" onClick={() => setStatus(k)} className={`px-3 py-1.5 text-sm border ${status === k ? "bg-[#002B5C] text-white border-[#002B5C]" : "bg-white border-[#E5E7EB] text-[#002B5C]"}`}>{l}</button>
                ))}
                <input className={`${IN} !w-64`} placeholder="Search question or answer" aria-label="Search answers" value={q} onChange={(e) => setQ(e.target.value)} />
                <button type="button" className={`${BTN} ml-auto`} disabled={busy} onClick={() => run(() => api.post(`${base}/suggest`), (r) => (r.proposed ? `${r.proposed} new question${r.proposed === 1 ? "" : "s"} to answer.` : "Nothing new in recent chats."))}><RefreshCw size={14} />Look through recent chats</button>
                <button type="button" className={BTN_P} onClick={() => setEdit({ ...BLANK, altText: "" })} data-testid="asterisk-learn-add"><Plus size={14} />Add an answer</button>
            </div>

            {edit && (
                <form onSubmit={save} className="border-2 border-[#002B5C] bg-white p-5 space-y-3" data-testid="asterisk-learn-form">
                    <div className="flex items-center"><b className="text-[#002B5C] mr-auto">{edit.id ? "Edit answer" : "New answer"}</b><button type="button" onClick={() => setEdit(null)} aria-label="Close"><X size={16} /></button></div>
                    {edit.said && <div className="text-xs bg-[#F9FAFB] border border-[#E5E7EB] p-2.5"><b>What Asterisk said:</b> {edit.said}</div>}
                    <label className="block text-xs text-[#4B5563]">Question, as a customer would ask it<input className={`${IN} mt-1`} value={edit.q} onChange={(e) => setEdit({ ...edit, q: e.target.value })} maxLength={200} required /></label>
                    <label className="block text-xs text-[#4B5563]">Answer. Plain text; leave out prices and stock, which Asterisk reads live<textarea className={`${IN} mt-1`} rows={4} value={edit.a} onChange={(e) => setEdit({ ...edit, a: e.target.value })} maxLength={900} autoFocus={!!edit.id} /></label>
                    <label className="block text-xs text-[#4B5563]">Other ways people ask it, one per line (optional)<textarea className={`${IN} mt-1`} rows={2} value={edit.altText} onChange={(e) => setEdit({ ...edit, altText: e.target.value })} /></label>
                    <div className="flex flex-wrap items-center gap-3">
                        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={edit.status === "approved"} onChange={(e) => setEdit({ ...edit, status: e.target.checked ? "approved" : edit.a.trim() ? "off" : "proposed" })} />Asterisk may use this answer</label>
                        <button type="submit" className={`${BTN_P} ml-auto`} disabled={busy}>Save</button>
                    </div>
                </form>
            )}

            {!d ? <p className="text-sm text-[#6B7280]">Loading…</p> : !d.rows.length ? <p className="text-sm text-[#6B7280] border border-dashed p-6 text-center">{q || status ? "Nothing matches." : "Nothing yet. Press “Look through recent chats”, or add an answer you want Asterisk to know."}</p> : (
                <ul className="space-y-2">
                    {d.rows.map((r) => (
                        <li key={r.id} className="border border-[#E5E7EB] bg-white p-4 flex flex-wrap gap-3" data-testid="asterisk-learn-row">
                            <div className="flex-1 min-w-[240px]">
                                <div className="flex flex-wrap items-center gap-2"><span className={`text-[11px] font-semibold px-2 py-0.5 rounded-full ${TONE[r.status]}`}>{LABEL[r.status]}</span>
                                    {r.asked > 1 && <span className="text-xs text-[#6B7280]">asked {r.asked} times</span>}
                                    {(r.used > 0 || r.up > 0 || r.down > 0) && <span className="text-xs text-[#6B7280]">used {r.used || 0}× · 👍 {r.up || 0} · 👎 {r.down || 0}</span>}</div>
                                <b className="block text-[#002B5C] mt-1">{r.q}</b>
                                {r.a ? <p className="text-sm text-[#374151] whitespace-pre-line mt-0.5">{r.a}</p> : r.said && <p className="text-xs text-[#6B7280] mt-0.5">Asterisk said: {r.said}</p>}
                                {r.why && <p className="text-xs text-[#B45309] mt-1">{r.why}</p>}
                                {r.chat_id && <button type="button" className="text-xs underline text-[#002B5C] mt-1" onClick={() => onOpen(r.chat_id)}>See the chat</button>}
                            </div>
                            <div className="flex items-start gap-1.5">
                                {r.a && r.status !== "proposed" && <button type="button" className={`${BTN} !py-1.5`} disabled={busy} onClick={() => put(r, { status: r.status === "approved" ? "off" : "approved" }, r.status === "approved" ? "Switched off." : "In use.")}>{r.status === "approved" ? "Switch off" : "Switch on"}</button>}
                                <button type="button" className={`${BTN} !py-1.5`} onClick={() => open(r)}><Pencil size={14} />{r.a ? "Edit" : "Write answer"}</button>
                                {mayDelete && <button type="button" className={`${BTN} !py-1.5 !border-[#CC0033] !text-[#CC0033]`} disabled={busy} aria-label="Delete" onClick={() => window.confirm(`Delete “${r.q}”? It won't be suggested again.`) && run(() => api.delete(`${base}/item/${r.id}`), "Deleted.")}><Trash2 size={14} /></button>}
                            </div>
                        </li>
                    ))}
                </ul>
            )}
        </div>
    );
}
