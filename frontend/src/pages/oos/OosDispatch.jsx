import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Plus, Trash2, X } from "lucide-react";
import { oos, fmtDate } from "../../lib/oos";
import { BookPicker, Empty, Label, PersonSelect, Sheet, btnGhost, btnPrimary, card, errText, input } from "./OosBits";

/* Dispatch requests raised by Sales. B2B / bulk and website requests move
   Requested → Approved → Packed → Dispatched → Delivered. Amazon / Flipkart
   are records only. OOS never changes stock — that stays with the warehouse
   flow and the orders, exactly as before. */
const NEXT = { requested: "approved", approved: "packed", packed: "dispatched", dispatched: "delivered" };
const VERB = { approved: "Approve", packed: "Mark packed", dispatched: "Mark dispatched", delivered: "Mark delivered" };
const AREA = { approved: "management", packed: "fulfilment", dispatched: "fulfilment", delivered: "fulfilment" };
const TONE = { requested: "bg-[#EEF2F7] text-[#334155]", approved: "bg-[#FFF4D6] text-[#8A5A00]", packed: "bg-[#EEF2F7] text-[#002B5C]",
    dispatched: "bg-[#E7F6EC] text-[#166534]", delivered: "bg-[#E7F6EC] text-[#166534]", cancelled: "bg-[#F3F4F6] text-[#6B7280]" };

export default function OosDispatch({ me, meta, people }) {
    const [status, setStatus] = useState("open");
    const [channel, setChannel] = useState("");
    const [rows, setRows] = useState(null);
    const [adding, setAdding] = useState(false);
    const load = useCallback(() => oos.dispatch(status).then(setRows).catch((e) => { toast.error(errText(e)); setRows([]); }), [status]);
    useEffect(() => { load(); }, [load]);
    const can = (area) => me.superadmin || me.areas?.[area] === "update";
    const shown = (rows || []).filter((r) => !channel || r.channel === channel);

    const move = async (r, to) => {
        if (to === "cancelled" && !window.confirm("Cancel this dispatch request?")) return;
        try { await oos.patchDispatch(r.id, { status: to }); toast.success("Updated."); load(); } catch (e) { toast.error(errText(e)); }
    };
    const assign = async (r, v) => { try { await oos.patchDispatch(r.id, { assignee_id: v || "" }); load(); } catch (e) { toast.error(errText(e)); } };
    const note = async (r) => {
        const text = window.prompt("Add a note to this request");
        if (!text) return;
        try { await oos.patchDispatch(r.id, { note: text }); load(); } catch (e) { toast.error(errText(e)); }
    };
    const del = async (r) => {
        if (!window.confirm("Delete this request? It's hidden from everyone (kept in the records).")) return;
        try { await oos.deleteDispatch(r.id); load(); } catch (e) { toast.error(errText(e)); }
    };

    return (
        <div className="space-y-4" data-testid="oos-dispatch">
            <div className="flex items-center justify-between gap-3">
                <h1 className="font-serif text-2xl text-[#002B5C]">Dispatch</h1>
                {can("sales") && <button type="button" onClick={() => setAdding(true)} className={btnPrimary}><Plus size={16} />New request</button>}
            </div>
            <div className="flex gap-2 overflow-x-auto -mx-4 px-4 pb-1">
                {[["", "All"], ...Object.entries(meta.channels)].map(([k, l]) => (
                    <button key={k || "all"} type="button" onClick={() => setChannel(k)} aria-pressed={channel === k}
                        className={`shrink-0 px-3 min-h-[40px] text-sm border ${channel === k ? "bg-[#002B5C] text-white border-[#002B5C]" : "bg-white border-[#CBD5E1] text-[#002B5C]"}`}>{l}</button>
                ))}
                <select value={status} onChange={(e) => setStatus(e.target.value)} className="shrink-0 border border-[#CBD5E1] bg-white px-2 min-h-[40px] text-sm" aria-label="Status">
                    <option value="open">Open</option>
                    {[...meta.flow, "cancelled"].map((s) => <option key={s} value={s}>{s[0].toUpperCase() + s.slice(1)}</option>)}
                </select>
            </div>

            {!rows ? <p className="text-sm text-[#6B7280]">Loading…</p> : shown.length === 0 ? <Empty>No dispatch requests here.</Empty> : (
                <ul className="space-y-2">
                    {shown.map((r) => {
                        const nx = NEXT[r.status];
                        const late = r.needed_by && !["delivered", "cancelled"].includes(r.status) && r.needed_by < new Date().toISOString().slice(0, 10);
                        return (
                            <li key={r.id} className={`${card} p-3 space-y-2 ${late ? "border-l-4 !border-l-[#CC0033]" : ""}`}>
                                <div className="flex items-start justify-between gap-2">
                                    <div className="min-w-0">
                                        <div className="text-xs text-[#6B7280]">{meta.channels[r.channel]}{r.ref ? ` · ${r.ref}` : ""}{r.record_only ? " · record only" : ""}</div>
                                        <div className="text-[15px] text-[#002B5C] font-medium">{r.customer || r.ref}</div>
                                    </div>
                                    <span className={`text-[11px] px-2 py-0.5 rounded-full whitespace-nowrap ${TONE[r.status]}`}>{r.status}</span>
                                </div>
                                <ul className="text-sm text-[#374151]">{r.items.map((i) => <li key={i.book_id}>{i.title} × {i.qty}</li>)}</ul>
                                <div className="text-xs text-[#6B7280]">
                                    {r.needed_by && <span className={late ? "text-[#A61B1B] font-medium" : ""}>Needed by {fmtDate(r.needed_by)} · </span>}
                                    Raised by {r.created_by}, {fmtDate(r.created_at)}
                                    {r.history?.filter((h) => h.note).slice(-1).map((h) => <div key={h.at} className="text-[#374151]">“{h.note}” — {h.by}</div>)}
                                </div>
                                {!r.record_only && !["delivered", "cancelled"].includes(r.status) && (can("fulfilment") || can("management")) && (
                                    <PersonSelect people={people} area="fulfilment" value={r.assignee_id} onChange={(v) => assign(r, v)} label="Packed by" />
                                )}
                                <div className="flex flex-wrap gap-2">
                                    {nx && (can(AREA[nx]) || can("management")) && <button type="button" onClick={() => move(r, nx)} className={`${btnPrimary} flex-1`}>{VERB[nx]}</button>}
                                    {nx && (can("sales") || can("management")) && <button type="button" onClick={() => move(r, "cancelled")} className={btnGhost}><X size={16} />Cancel</button>}
                                    {(can("sales") || can("fulfilment") || can("management")) && <button type="button" onClick={() => note(r)} className={btnGhost}>Note</button>}
                                    {me.superadmin && <button type="button" onClick={() => del(r)} className={btnGhost} aria-label="Delete"><Trash2 size={16} /></button>}
                                </div>
                            </li>
                        );
                    })}
                </ul>
            )}
            {adding && <NewDispatch meta={meta} people={people} onClose={() => setAdding(false)} onDone={() => { setAdding(false); load(); }} />}
        </div>
    );
}

function NewDispatch({ meta, people, onClose, onDone }) {
    const [f, setF] = useState({ channel: "b2b", ref: "", customer: "", needed_by: "", assignee_id: null, note: "" });
    const [items, setItems] = useState([]);
    const [busy, setBusy] = useState(false);
    const set = (k, v) => setF((x) => ({ ...x, [k]: v }));
    const addBook = (b) => b && !items.some((i) => i.book.id === b.id) && setItems([...items, { book: b, qty: 1 }]);
    const save = async () => {
        setBusy(true);
        try {
            await oos.createDispatch({ ...f, needed_by: f.needed_by || null, items: items.map((i) => ({ book_id: i.book.id, qty: Number(i.qty) || 0 })) });
            toast.success("Dispatch request raised.");
            onDone();
        } catch (e) { toast.error(errText(e)); } finally { setBusy(false); }
    };
    const recordOnly = ["amazon", "flipkart"].includes(f.channel);
    return (
        <Sheet title="New dispatch request" onClose={onClose}
            footer={<><button type="button" onClick={onClose} className={`${btnGhost} flex-1`}>Cancel</button><button type="button" disabled={busy || !items.length} onClick={save} className={`${btnPrimary} flex-1`}>{busy ? "Saving…" : "Raise request"}</button></>}>
            <div className="grid grid-cols-2 gap-2">
                {Object.entries(meta.channels).map(([k, l]) => (
                    <button key={k} type="button" aria-pressed={f.channel === k} onClick={() => set("channel", k)}
                        className={`min-h-[48px] text-sm border ${f.channel === k ? "border-[#002B5C] bg-[#002B5C] text-white" : "border-[#CBD5E1] bg-white"}`}>{l}</button>
                ))}
            </div>
            {recordOnly && <p className="text-xs bg-[#F3F4F6] p-2 text-[#4B5563]">Record only: kept for reference; no task is created and stock isn't touched.</p>}
            {f.channel === "b2b"
                ? <label className="block"><Label>Customer / institution</Label><input value={f.customer} onChange={(e) => set("customer", e.target.value)} placeholder="NLU Delhi library" className={input} /></label>
                : <label className="block"><Label>Order number</Label><input value={f.ref} onChange={(e) => set("ref", e.target.value)} className={input} /></label>}
            {f.channel === "b2b" && <label className="block"><Label hint="optional">PO / reference</Label><input value={f.ref} onChange={(e) => set("ref", e.target.value)} className={input} /></label>}
            <div><Label>Books</Label>
                <BookPicker value={null} onPick={addBook} placeholder="Add a book: title or ISBN" />
                <ul className="mt-2 space-y-2">
                    {items.map((i, n) => (
                        <li key={i.book.id} className="flex items-center gap-2">
                            <span className="flex-1 text-sm">{i.book.title}</span>
                            <input type="number" inputMode="numeric" min="1" value={i.qty} aria-label="Quantity"
                                onChange={(e) => setItems(items.map((x, j) => (j === n ? { ...x, qty: e.target.value } : x)))} className={`${input} !w-20`} />
                            <button type="button" onClick={() => setItems(items.filter((_, j) => j !== n))} aria-label="Remove" className="p-2.5"><X size={18} /></button>
                        </li>
                    ))}
                </ul>
            </div>
            {!recordOnly && <label className="block"><Label hint="optional">Needed by</Label><input type="date" value={f.needed_by} onChange={(e) => set("needed_by", e.target.value)} className={input} /></label>}
            {!recordOnly && <div><Label hint="optional">Packed by</Label><PersonSelect people={people} area="fulfilment" value={f.assignee_id} onChange={(v) => set("assignee_id", v)} /></div>}
            <label className="block"><Label hint="optional">Note</Label><textarea rows={2} value={f.note} onChange={(e) => set("note", e.target.value)} className={`${input} py-2`} /></label>
        </Sheet>
    );
}
