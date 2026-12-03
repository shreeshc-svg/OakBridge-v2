import React, { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { Plus, Search } from "lucide-react";
import { oos } from "../../lib/oos";
import { BookPicker, Due, Empty, Label, Sheet, btnGhost, btnPrimary, card, errText, input } from "./OosBits";

/* Pipeline: every title by stage. Phone: one stage at a time (chip row at the
   top, scrolls sideways); md+: the board, one column per stage. */
export default function OosPipeline({ me, meta, go }) {
    const [rows, setRows] = useState(null);
    const [status, setStatus] = useState("active");
    const [q, setQ] = useState("");
    const [type, setType] = useState("");
    const [stage, setStage] = useState("");
    const [adding, setAdding] = useState(false);
    const load = useCallback(() => oos.titles(status).then(setRows).catch((e) => { toast.error(errText(e)); setRows([]); }), [status]);
    useEffect(() => { load(); }, [load]);
    const canStart = me.superadmin || me.areas?.editorial === "update" || me.areas?.management === "update";

    const shown = useMemo(() => {
        const t = q.trim().toLowerCase();
        return (rows || []).filter((r) => (!type || r.type === type) && (!t || `${r.title} ${r.authors}`.toLowerCase().includes(t)));
    }, [rows, q, type]);
    const by = useMemo(() => {
        const m = {};
        shown.forEach((r) => { (m[r.current || "_"] = m[r.current || "_"] || []).push(r); });
        return m;
    }, [shown]);
    const firstWith = meta.stages.find((s) => (by[s.key] || []).length)?.key || meta.stages[0].key;
    const phoneStage = stage || firstWith;

    return (
        <div className="space-y-4" data-testid="oos-pipeline">
            <div className="flex items-center justify-between gap-3">
                <h1 className="font-serif text-2xl text-[#002B5C]">Pipeline</h1>
                {canStart && <button type="button" onClick={() => setAdding(true)} className={btnPrimary}><Plus size={16} />New title</button>}
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-[1fr_auto_auto] gap-2">
                <div className="relative">
                    <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-[#6B7280]" aria-hidden="true" />
                    <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search title or author" className={`${input} pl-9`} aria-label="Search titles" />
                </div>
                <select value={type} onChange={(e) => setType(e.target.value)} className={input} aria-label="Type">
                    <option value="">All types</option>
                    {Object.entries(meta.types).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
                </select>
                <select value={status} onChange={(e) => setStatus(e.target.value)} className={input} aria-label="Status">
                    <option value="active">In progress</option><option value="done">Completed</option><option value="stopped">Stopped</option>
                </select>
            </div>

            {!rows ? <p className="text-sm text-[#6B7280]">Loading…</p> : shown.length === 0 ? (
                <Empty>{status === "active" ? "No titles in progress." : "None here."}{canStart && status === "active" ? " Start one with New title." : ""}</Empty>
            ) : status !== "active" ? (
                <ul className={`${card} divide-y divide-[#E5E7EB]`}>
                    {shown.map((r) => <Card key={r.id} r={r} meta={meta} onOpen={() => go("pipeline", r.id)} flat />)}
                </ul>
            ) : (
                <>
                    {/* Phone */}
                    <div className="md:hidden">
                        <div className="flex gap-2 overflow-x-auto -mx-4 px-4 pb-2 snap-x" role="tablist" aria-label="Stages">
                            {meta.stages.map((s, i) => {
                                const n = (by[s.key] || []).length;
                                return (
                                    <button key={s.key} type="button" role="tab" aria-selected={phoneStage === s.key} onClick={() => setStage(s.key)}
                                        className={`snap-start shrink-0 px-3 min-h-[40px] text-sm border ${phoneStage === s.key ? "bg-[#002B5C] text-white border-[#002B5C]" : n ? "bg-white border-[#CBD5E1] text-[#002B5C]" : "bg-white border-[#E5E7EB] text-[#9CA3AF]"}`}>
                                        {i + 1}. {s.label} {n > 0 && <span className="ml-1 font-medium">{n}</span>}
                                    </button>
                                );
                            })}
                        </div>
                        <div className="space-y-2 mt-2">
                            {(by[phoneStage] || []).length === 0 ? <Empty>No titles at this stage.</Empty>
                                : by[phoneStage].map((r) => <Card key={r.id} r={r} meta={meta} onOpen={() => go("pipeline", r.id)} />)}
                        </div>
                    </div>
                    {/* Desktop board */}
                    <div className="hidden md:flex gap-3 overflow-x-auto pb-3">
                        {meta.stages.map((s, i) => (
                            <div key={s.key} className="w-60 shrink-0">
                                <div className="text-xs font-medium text-[#002B5C] mb-2 uppercase tracking-wide">{i + 1}. {s.label} <span className="text-[#6B7280]">({(by[s.key] || []).length})</span></div>
                                <div className="space-y-2">{(by[s.key] || []).map((r) => <Card key={r.id} r={r} meta={meta} onOpen={() => go("pipeline", r.id)} />)}</div>
                            </div>
                        ))}
                    </div>
                </>
            )}
            {adding && <NewTitle meta={meta} onClose={() => setAdding(false)} onDone={(t) => { setAdding(false); go("pipeline", t.id); }} />}
        </div>
    );
}

function Card({ r, meta, onOpen, flat }) {
    return (
        <button type="button" onClick={onOpen} className={`w-full text-left px-3 py-3 min-h-[60px] ${flat ? "hover:bg-[#F8FAFC]" : `${card} hover:border-[#002B5C] ${r.urgency === "overdue" ? "border-l-4 !border-l-[#CC0033]" : ""}`}`}>
            <div className="text-sm text-[#002B5C] font-medium">{r.title}
                {r.type === "new_edition" && <span className="ml-1.5 text-[10px] uppercase tracking-wider bg-[#EEF2F7] text-[#334155] px-1.5 py-0.5">New ed.</span>}
                {r.trial && <span className="ml-1.5 text-[10px] uppercase tracking-wider bg-[#FFF4D6] text-[#8A5A00] px-1.5 py-0.5">Trial</span>}
            </div>
            {r.authors && <div className="text-xs text-[#6B7280] truncate">{r.authors}</div>}
            <div className="mt-1.5 flex items-center gap-2 flex-wrap text-xs text-[#4B5563]">
                {r.status === "active" ? <><Due due={r.due} urgency={r.urgency} /><span>{r.assignee || "Unassigned"}</span></>
                    : <span>{r.status === "done" ? "Completed" : "Stopped"}{r.current ? ` at ${meta.stages.find((s) => s.key === r.current)?.label}` : ""}</span>}
            </div>
        </button>
    );
}

function NewTitle({ meta, onClose, onDone }) {
    const [f, setF] = useState({ type: "new_title", title: "", authors: "", category: "", formats: ["print"], notes: "" });
    const [prev, setPrev] = useState(null);
    const [busy, setBusy] = useState(false);
    const set = (k, v) => setF((x) => ({ ...x, [k]: v }));
    const toggleFmt = (k) => set("formats", f.formats.includes(k) ? f.formats.filter((x) => x !== k) : [...f.formats, k]);
    const save = async () => {
        if (f.title.trim().length < 2) { toast.error("Give the book a working title."); return; }
        if (f.type === "new_edition" && !prev) { toast.error("Pick the current edition on the website."); return; }
        setBusy(true);
        try {
            const t = await oos.createTitle({ ...f, previous_book_id: prev?.id || null });
            toast.success("Title started.");
            onDone(t);
        } catch (e) { toast.error(errText(e)); } finally { setBusy(false); }
    };
    return (
        <Sheet title="New title" onClose={onClose}
            footer={<><button type="button" onClick={onClose} className={`${btnGhost} flex-1`}>Cancel</button><button type="button" disabled={busy} onClick={save} className={`${btnPrimary} flex-1`}>{busy ? "Starting…" : "Start"}</button></>}>
            <div className="grid grid-cols-2 gap-2" role="radiogroup" aria-label="Type">
                {Object.entries(meta.types).map(([k, v]) => (
                    <button key={k} type="button" role="radio" aria-checked={f.type === k} onClick={() => set("type", k)}
                        className={`min-h-[56px] px-3 text-sm border text-left ${f.type === k ? "border-[#002B5C] bg-[#EEF2F7] text-[#002B5C] font-medium" : "border-[#CBD5E1] bg-white"}`}>
                        {v.label}<span className="block text-xs font-normal text-[#6B7280]">{k === "new_title" ? "All 13 stages" : "Starts at review"}</span>
                    </button>
                ))}
            </div>
            {f.type === "new_edition" && <div><Label>Current edition on the website</Label><BookPicker value={prev} onPick={setPrev} /></div>}
            <label className="block"><Label>Working title</Label><input value={f.title} onChange={(e) => set("title", e.target.value)} className={input} /></label>
            <label className="block"><Label hint="optional">Author(s)</Label><input value={f.authors} onChange={(e) => set("authors", e.target.value)} className={input} /></label>
            <label className="block"><Label hint="optional">Category</Label><input value={f.category} onChange={(e) => set("category", e.target.value)} placeholder="Law, Tax, Academic…" className={input} /></label>
            <div><Label>Formats</Label>
                <div className="flex gap-2">{[["print", "Print"], ["ebook", "eBook"], ["kindle", "Kindle"]].map(([k, l]) => (
                    <button key={k} type="button" aria-pressed={f.formats.includes(k)} onClick={() => toggleFmt(k)}
                        className={`flex-1 min-h-[44px] text-sm border ${f.formats.includes(k) ? "border-[#002B5C] bg-[#002B5C] text-white" : "border-[#CBD5E1] bg-white"}`}>{l}</button>
                ))}</div>
            </div>
            <label className="block"><Label hint="optional">Notes</Label><textarea value={f.notes} onChange={(e) => set("notes", e.target.value)} rows={3} className={`${input} py-2`} /></label>
        </Sheet>
    );
}
