import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Plus, Printer, Trash2 } from "lucide-react";
import { oos, fmtDate } from "../../lib/oos";
import { BookPicker, Empty, Label, Sheet, btnGhost, btnPrimary, card, errText, input } from "./OosBits";

/* Reprint notices: "gone for reprint" / "not reprinting" — a notification for
   Sales and the team, not a project. Everyone in OOS sees open notices (here
   and on My tasks); Sales, Fulfilment, Production and Management get an email.
   A reprint notice closes itself when the warehouse confirms the printer's bill. */
export default function OosReprints({ me }) {
    const [data, setData] = useState(null);
    const [adding, setAdding] = useState(false);
    const load = useCallback(() => oos.reprints().then(setData).catch((e) => { toast.error(errText(e)); setData({ open: [], closed: [] }); }), []);
    useEffect(() => { load(); }, [load]);
    const canRaise = me.superadmin || me.areas?.production === "update" || me.areas?.management === "update";
    const close = async (r) => { try { await oos.closeReprint(r.id); load(); } catch (e) { toast.error(errText(e)); } };
    const del = async (r) => {
        if (!window.confirm("Delete this notice? It's hidden from everyone (kept in the records).")) return;
        try { await oos.deleteReprint(r.id); load(); } catch (e) { toast.error(errText(e)); }
    };
    return (
        <div className="space-y-4" data-testid="oos-reprints">
            <div className="flex items-center justify-between gap-3">
                <h1 className="font-serif text-2xl text-[#002B5C]">Reprints</h1>
                {canRaise && <button type="button" onClick={() => setAdding(true)} className={btnPrimary}><Plus size={16} />New notice</button>}
            </div>
            {!data ? <p className="text-sm text-[#6B7280]">Loading…</p> : data.open.length === 0 ? <Empty>No open reprint notices.</Empty> : (
                <ul className="space-y-2">
                    {data.open.map((r) => (
                        <li key={r.id} className={`${card} p-3 flex gap-3 ${r.kind === "reprint" ? "border-l-4 !border-l-[#F5B841]" : ""}`}>
                            <Printer size={20} className="shrink-0 mt-0.5 text-[#8A5A00]" aria-hidden="true" />
                            <div className="flex-1 min-w-0 text-sm">
                                <div className="font-medium text-[#002B5C]">{r.kind === "reprint" ? "Gone for reprint" : "Not reprinting"}: {r.book_title}</div>
                                {r.kind === "reprint" && <div>{r.qty} copies · expected at the warehouse {fmtDate(r.expected_on)}</div>}
                                {r.note && <div className="text-[#4B5563]">{r.note}</div>}
                                <div className="text-xs text-[#6B7280] mt-1">By {r.created_by}, {fmtDate(r.created_at)}</div>
                                <div className="flex gap-2 mt-2">
                                    {canRaise && <button type="button" onClick={() => close(r)} className={btnGhost}>Close</button>}
                                    {me.superadmin && <button type="button" onClick={() => del(r)} className={btnGhost} aria-label="Delete"><Trash2 size={16} /></button>}
                                </div>
                            </div>
                        </li>
                    ))}
                </ul>
            )}
            {data && data.closed.length > 0 && (
                <details className="text-sm"><summary className="cursor-pointer min-h-[44px] flex items-center text-[#002B5C]">Recently closed ({data.closed.length})</summary>
                    <ul className="space-y-1 text-[#4B5563]">{data.closed.map((r) => <li key={r.id}>{r.book_title} — {r.closed_reason} {fmtDate(r.closed_at)}</li>)}</ul>
                </details>
            )}
            {adding && <NewNotice onClose={() => setAdding(false)} onDone={() => { setAdding(false); load(); }} />}
        </div>
    );
}

function NewNotice({ onClose, onDone }) {
    const [book, setBook] = useState(null);
    const [f, setF] = useState({ kind: "reprint", qty: "", expected_on: "", note: "" });
    const [busy, setBusy] = useState(false);
    const set = (k, v) => setF((x) => ({ ...x, [k]: v }));
    const save = async () => {
        if (!book) { toast.error("Pick the book."); return; }
        setBusy(true);
        try {
            await oos.createReprint({ book_id: book.id, kind: f.kind, qty: f.kind === "reprint" ? Number(f.qty) || null : null,
                expected_on: f.kind === "reprint" ? f.expected_on || null : null, note: f.note });
            toast.success("Notice sent to the team.");
            onDone();
        } catch (e) { toast.error(errText(e)); } finally { setBusy(false); }
    };
    return (
        <Sheet title="Reprint notice" onClose={onClose}
            footer={<><button type="button" onClick={onClose} className={`${btnGhost} flex-1`}>Cancel</button><button type="button" disabled={busy} onClick={save} className={`${btnPrimary} flex-1`}>{busy ? "Sending…" : "Send notice"}</button></>}>
            <div><Label>Book</Label><BookPicker value={book} onPick={setBook} /></div>
            <div className="grid grid-cols-2 gap-2">
                {[["reprint", "Gone for reprint"], ["not_reprinting", "Not reprinting"]].map(([k, l]) => (
                    <button key={k} type="button" aria-pressed={f.kind === k} onClick={() => set("kind", k)}
                        className={`min-h-[48px] text-sm border ${f.kind === k ? "border-[#002B5C] bg-[#002B5C] text-white" : "border-[#CBD5E1] bg-white"}`}>{l}</button>
                ))}
            </div>
            {f.kind === "reprint" && (
                <div className="grid grid-cols-2 gap-2">
                    <label className="block"><Label>Copies</Label><input type="number" inputMode="numeric" min="1" value={f.qty} onChange={(e) => set("qty", e.target.value)} className={input} /></label>
                    <label className="block"><Label>Expected on</Label><input type="date" value={f.expected_on} onChange={(e) => set("expected_on", e.target.value)} className={input} /></label>
                </div>
            )}
            <label className="block"><Label hint="optional">Note for the team</Label><textarea rows={2} value={f.note} onChange={(e) => set("note", e.target.value)} className={`${input} py-2`} /></label>
        </Sheet>
    );
}
