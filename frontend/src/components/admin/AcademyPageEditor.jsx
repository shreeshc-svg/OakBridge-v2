import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { ArrowDown, ArrowUp, ChevronDown, ChevronRight, Copy, ExternalLink, Eye, EyeOff, GripVertical, Lock, Plus, Trash2, Upload } from "lucide-react";
import { adminUploadMedia, api, formatApiError, mediaUrl } from "../../lib/api";

/*
 * Admin → Academy workshops → Academy page (Dec 2026; backend/academy_page.py).
 *
 * Every section and every item in it can be added, edited, duplicated, hidden
 * and deleted; sections and items are reordered by drag-and-drop (arrows too,
 * for touch screens and keyboards). The forms are drawn from the server's
 * schema (academy_page_core.SCHEMA) — a field added there appears here with no
 * change to this file. Nothing is live until Save; the page itself stays hidden
 * until a super admin publishes it.
 */
const IN = "w-full border border-[#D1D5DB] px-2.5 py-2 text-sm bg-white";
const BTN = "inline-flex items-center gap-1.5 border border-[#002B5C] text-[#002B5C] bg-white px-3 py-2 text-sm disabled:opacity-50";
const BTN_P = "inline-flex items-center gap-1.5 bg-[#002B5C] text-white px-3 py-2 text-sm disabled:opacity-50";
const uid = () => "b" + Math.random().toString(36).slice(2, 10);

function blankFor(fields) {
    const o = {};
    fields.forEach((f) => { o[f.key] = f.kind === "list" ? [] : f.kind === "bool" ? false : f.kind === "select" ? f.options[0] : ""; });
    return o;
}
const move = (arr, from, to) => {
    if (to < 0 || to >= arr.length || from === to) return arr;
    const n = [...arr];
    const [x] = n.splice(from, 1);
    n.splice(to, 0, x);
    return n;
};

export default function AcademyPageEditor({ sa }) {
    const [doc, setDoc] = useState(null);
    const [schema, setSchema] = useState(null);
    const [blocks, setBlocks] = useState([]);
    const [strip, setStrip] = useState(true);
    const [openId, setOpenId] = useState("");
    const [dirty, setDirty] = useState(false);
    const [saving, setSaving] = useState(false);
    const [drag, setDrag] = useState(null);
    const [over, setOver] = useState(null);
    const [adding, setAdding] = useState("");

    const load = useCallback(async () => {
        try {
            const [d, s] = await Promise.all([api.get("/admin/academy-page").then((r) => r.data), api.get("/admin/academy-page/schema").then((r) => r.data)]);
            setDoc(d); setSchema(s); setBlocks(d.blocks || []); setStrip(d.strip_on !== false); setDirty(false);
        } catch (e) { toast.error(formatApiError(e)); }
    }, []);
    useEffect(() => { load(); }, [load]);
    useEffect(() => {
        if (!dirty) return undefined;
        const h = (e) => { e.preventDefault(); e.returnValue = ""; };
        window.addEventListener("beforeunload", h);
        return () => window.removeEventListener("beforeunload", h);
    }, [dirty]);

    const change = (next) => { setBlocks(next); setDirty(true); };
    const upd = (id, patch) => change(blocks.map((b) => (b.id === id ? { ...b, ...patch } : b)));
    const types = schema?.types || {};

    const save = async () => {
        setSaving(true);
        try {
            // base_updated_at: the server refuses (409) if someone saved since this editor loaded.
            const d = await api.put("/admin/academy-page", { blocks, strip_on: strip, base_updated_at: doc.updated_at || "" }).then((r) => r.data);
            setDoc(d); setBlocks(d.blocks); setDirty(false);
            toast.success("Saved." + (d.published ? " Live on /academy." : " The page is still hidden — Preview to check it."));
        } catch (e) { toast.error(formatApiError(e)); }
        setSaving(false);
    };
    const publish = async (on) => {
        if (dirty) { toast.error("Save your changes first."); return; }
        if (!window.confirm(on ? "Publish the Academy page? It replaces what /academy shows today." : "Hide the Academy page? /academy goes back to today's page.")) return;
        try { await api.post("/admin/academy-page/publish", { on }); toast.success(on ? "Live on /academy." : "Hidden."); load(); } catch (e) { toast.error(formatApiError(e)); }
    };
    const reset = async () => {
        if (window.prompt("Replace EVERY section with the approved default design? Your edits are lost. Type RESET to confirm.") !== "RESET") return;
        try { const d = await api.post("/admin/academy-page/reset").then((r) => r.data); setDoc(d); setBlocks(d.blocks); setDirty(false); toast.success("Reset to the default design."); } catch (e) { toast.error(formatApiError(e)); }
    };
    const addSection = async (type) => {
        if (!type) return;
        if (type.startsWith("tpl:")) {
            const tplType = type.slice(4);
            try {
                const t = await api.get("/admin/academy-page/template").then((r) => r.data.blocks);
                const src = t.find((x) => `${x.type}:${x.nav || x.title || x.eyebrow}` === tplType);
                if (src) { const b = { ...src, id: uid() }; change([...blocks, b]); setOpenId(b.id); }
            } catch (e) { toast.error(formatApiError(e)); }
        } else {
            const b = { id: uid(), type, on: true, nav: "", ...blankFor(types[type].fields) };
            change([...blocks, b]); setOpenId(b.id);
        }
        setAdding("");
    };
    const [tpl, setTpl] = useState([]);
    useEffect(() => { api.get("/admin/academy-page/template").then((r) => setTpl(r.data.blocks || [])).catch(() => {}); }, []);

    if (!doc || !schema) return <p className="text-sm text-[#4B5563]">Loading…</p>;
    const singleUsed = (t) => types[t]?.single && blocks.some((b) => b.type === t);
    const titleOf = (b) => b.nav || b.title || b.eyebrow || b.text?.slice(0, 40) || "";

    return (
        <div data-testid="academy-page-editor">
            <div className={`flex flex-wrap items-center gap-3 border px-4 py-3 mb-4 ${doc.published ? "border-[#BBF7D0] bg-[#F0FDF4]" : "border-[#FDE68A] bg-[#FFFBEB]"}`}>
                <span className={`text-xs font-bold tracking-wider px-2 py-1 rounded-full ${doc.published ? "bg-[#16A34A] text-white" : "bg-[#F59E0B] text-[#002B5C]"}`}>{doc.published ? "LIVE" : "HIDDEN"}</span>
                <span className="text-sm">{doc.published ? "This page is what /academy shows." : "Customers still see today's /academy until a super admin publishes this."}{doc.unsaved ? " Not saved yet — this is the approved default." : ""}</span>
                <a href="/academy?preview=page" target="_blank" rel="noreferrer" className={`${BTN} ml-auto`}><ExternalLink className="w-4 h-4" />Preview page</a>
                {sa && <button type="button" className={doc.published ? BTN : BTN_P} onClick={() => publish(!doc.published)} data-testid="ap-publish">{doc.published ? "Hide" : "Publish"}</button>}
                {sa && <button type="button" className={BTN} onClick={reset}>Reset to default</button>}
            </div>

            <div className="border border-[#E5E7EB] bg-white p-4 mb-4">
                <div className="flex flex-wrap items-baseline gap-2 mb-1"><b className="text-[#002B5C]">Page layout</b><span className="text-xs text-[#6B7280]">Drag ⠿ (or use the arrows) to reorder · eye to show/hide · click a section to edit it. Workshop prices, benefits, agenda and FAQs come from the workshop (Workshops tab).</span></div>
                <label className="flex items-center gap-2 text-sm my-2"><input type="checkbox" checked={strip} onChange={(e) => { setStrip(e.target.checked); setDirty(true); }} /> Show the sticky "Now enrolling" strip / Register bar</label>
                <ol className="space-y-1.5" data-testid="ap-layout">
                    {blocks.map((b, i) => {
                        const t = types[b.type] || { label: b.type, fields: [] };
                        const locked = t.locked;
                        const isOpen = openId === b.id;
                        return (
                            <li key={b.id}
                                draggable={!locked && !isOpen}
                                onDragStart={(e) => { setDrag(i); e.dataTransfer.effectAllowed = "move"; }}
                                onDragOver={(e) => { if (locked) return; e.preventDefault(); setOver(i); }}
                                onDragLeave={() => setOver((o) => (o === i ? null : o))}
                                onDrop={(e) => { e.preventDefault(); if (!locked && drag !== null && drag !== 0) change(move(blocks, drag, Math.max(1, i))); setDrag(null); setOver(null); }}
                                onDragEnd={() => { setDrag(null); setOver(null); }}
                                className={`border bg-white ${over === i && drag !== i ? "border-[#002B5C] shadow-[0_-3px_0_#002B5C]" : "border-[#E5E7EB]"} ${drag === i ? "opacity-40" : ""} ${b.on ? "" : "bg-[#F9FAFB]"}`}
                                data-testid={`ap-block-${i}`}>
                                <div className="flex items-center gap-2 px-3 py-2.5 text-sm">
                                    {locked ? <Lock className="w-4 h-4 text-[#9CA3AF]" /> : <GripVertical className="w-4 h-4 text-[#9CA3AF] cursor-grab" />}
                                    <button type="button" onClick={() => setOpenId(isOpen ? "" : b.id)} className="flex items-center gap-1.5 min-w-0 text-left flex-1">
                                        {isOpen ? <ChevronDown className="w-4 h-4 shrink-0" /> : <ChevronRight className="w-4 h-4 shrink-0" />}
                                        <span className={`font-medium ${b.on ? "text-[#002B5C]" : "text-[#9CA3AF] line-through"}`}>{t.label}</span>
                                        <span className="text-xs text-[#6B7280] truncate">{titleOf(b)}</span>
                                        {b.nav && <span className="text-[10px] bg-[#EEECFB] text-[#3B2F86] px-1.5 py-0.5 rounded-full whitespace-nowrap">menu</span>}
                                    </button>
                                    {!locked && (
                                        <span className="flex items-center gap-0.5 shrink-0">
                                            <button type="button" disabled={i <= 1} onClick={() => change(move(blocks, i, i - 1))} className="p-1 disabled:opacity-30" aria-label="Move up"><ArrowUp className="w-4 h-4" /></button>
                                            <button type="button" disabled={i === blocks.length - 1} onClick={() => change(move(blocks, i, i + 1))} className="p-1 disabled:opacity-30" aria-label="Move down"><ArrowDown className="w-4 h-4" /></button>
                                            <button type="button" onClick={() => upd(b.id, { on: !b.on })} className="p-1" aria-label={b.on ? "Hide" : "Show"} title={b.on ? "Shown — click to hide" : "Hidden — click to show"}>{b.on ? <Eye className="w-4 h-4 text-[#15803D]" /> : <EyeOff className="w-4 h-4 text-[#9CA3AF]" />}</button>
                                            {!t.single && <button type="button" onClick={() => { const c = { ...JSON.parse(JSON.stringify(b)), id: uid() }; const n = [...blocks]; n.splice(i + 1, 0, c); change(n); }} className="p-1" aria-label="Duplicate" title="Duplicate"><Copy className="w-4 h-4" /></button>}
                                            <button type="button" onClick={() => { if (window.confirm(`Delete "${t.label}${titleOf(b) ? ` — ${titleOf(b)}` : ""}"? (Nothing is lost until you Save; hiding keeps the content.)`)) change(blocks.filter((x) => x.id !== b.id)); }} className="p-1 text-[#CC0033]" aria-label="Delete"><Trash2 className="w-4 h-4" /></button>
                                        </span>
                                    )}
                                </div>
                                {isOpen && (
                                    <div className="border-t border-[#E5E7EB] p-3 md:p-4 bg-[#FCFCFE]">
                                        {!locked && (
                                            <label className="block text-xs text-[#4B5563] mb-3 max-w-[360px]">Sticky menu label (empty = not in the menu)
                                                <input className={`${IN} mt-1`} maxLength={30} value={b.nav || ""} onChange={(e) => upd(b.id, { nav: e.target.value })} />
                                            </label>
                                        )}
                                        <Fields fields={t.fields} value={b} onChange={(patch) => upd(b.id, patch)} blocks={blocks} />
                                    </div>
                                )}
                            </li>
                        );
                    })}
                </ol>
                <div className="flex flex-wrap gap-2 mt-3">
                    <select className={`${IN} w-auto`} value={adding} onChange={(e) => addSection(e.target.value)} data-testid="ap-add">
                        <option value="">+ Add a section…</option>
                        <optgroup label="Blank">
                            {Object.entries(types).filter(([k, v]) => !v.locked).map(([k, v]) => <option key={k} value={k} disabled={singleUsed(k)}>{v.label}{singleUsed(k) ? " (already on the page)" : ""}</option>)}
                        </optgroup>
                        <optgroup label="From the approved design">
                            {tpl.filter((x) => x.type !== "intro").map((x) => {
                                const key = `${x.type}:${x.nav || x.title || x.eyebrow}`;
                                return <option key={key} value={`tpl:${key}`} disabled={singleUsed(x.type)}>{types[x.type]?.label} — {x.nav || x.title || x.eyebrow}</option>;
                            })}
                        </optgroup>
                    </select>
                </div>
            </div>

            <div className="sticky bottom-0 bg-white/95 border-t border-[#E5E7EB] py-3 flex items-center gap-3 justify-end">
                {dirty && <span className="text-sm text-[#92400E]">Unsaved changes</span>}
                <button type="button" className={BTN} disabled={!dirty || saving} onClick={() => { if (window.confirm("Discard your unsaved changes?")) load(); }}>Discard</button>
                <button type="button" className={BTN_P} disabled={!dirty || saving} onClick={save} data-testid="ap-save">{saving ? "Saving…" : "Save changes"}</button>
            </div>
        </div>
    );
}

/* One block's (or one item's) fields, drawn from the schema. */
function Fields({ fields, value, onChange, blocks }) {
    return (
        <div className="grid md:grid-cols-2 gap-3">
            {fields.map((f) => {
                const v = value[f.key];
                const set = (x) => onChange({ [f.key]: x });
                const wide = ["area", "list", "image"].includes(f.kind) || /title|text|headline/i.test(f.label);
                const lbl = <span>{f.label}</span>;
                let input;
                if (f.kind === "area") input = <textarea className={`${IN} mt-1`} rows={3} value={v || ""} onChange={(e) => set(e.target.value)} />;
                else if (f.kind === "bool") return <label key={f.key} className="flex items-center gap-2 text-sm md:col-span-2"><input type="checkbox" checked={!!v} onChange={(e) => set(e.target.checked)} />{f.label}</label>;
                else if (f.kind === "select") input = <select className={`${IN} mt-1`} value={v || f.options[0]} onChange={(e) => set(e.target.value)}>{f.options.map((o) => <option key={o} value={o}>{optLabel(f.key, o)}</option>)}</select>;
                else if (f.kind === "link") input = <LinkInput value={v || ""} onChange={set} blocks={blocks} />;
                else if (f.kind === "image") input = <ImageInput value={v || ""} onChange={set} />;
                else if (f.kind === "list") return <div key={f.key} className="md:col-span-2"><ItemList label={f.label} fields={f.item} items={v || []} onChange={set} blocks={blocks} /></div>;
                else input = <input className={`${IN} mt-1`} value={v || ""} onChange={(e) => set(e.target.value)} />;
                return <label key={f.key} className={`block text-xs text-[#4B5563] ${wide ? "md:col-span-2" : ""}`}>{lbl}{input}</label>;
            })}
        </div>
    );
}
const optLabel = (key, o) => ({ interval: { 0: "Don't rotate", 4: "4 seconds", 6: "6 seconds", 8: "8 seconds", 10: "10 seconds" }[o], badge: { none: "None", live: "{Tier} | Offer (green)", soon: "COMING SOON" }[o] }[key] || o);

/* Where a button goes: our actions, a section on this page, a site page, or a web address. */
function LinkInput({ value, onChange, blocks }) {
    const kind = value === "register" ? "register" : value === "waitlist" ? "waitlist" : value.startsWith("#") ? "section" : value.startsWith("/") ? "path" : value.startsWith("https://") ? "url" : value ? "url" : "none";
    return (
        <div className="flex gap-2 mt-1">
            <select className={`${IN} w-[46%]`} value={kind} onChange={(e) => {
                const k = e.target.value;
                onChange({ register: "register", waitlist: "waitlist", section: `#${blocks.find((b) => b.type !== "intro")?.id || ""}`, path: "/", url: "https://", none: "" }[k]);
            }}>
                <option value="register">Open registration</option><option value="waitlist">Notify-me sign-up</option><option value="section">A section on this page</option>
                <option value="path">A page on this site</option><option value="url">A web address</option><option value="none">Nothing</option>
            </select>
            {kind === "section" && <select className={IN} value={value} onChange={(e) => onChange(e.target.value)}>{blocks.filter((b) => b.type !== "intro").map((b) => <option key={b.id} value={`#${b.id}`}>{b.nav || b.title || b.eyebrow || b.type}</option>)}</select>}
            {(kind === "path" || kind === "url") && <input className={IN} value={value} onChange={(e) => onChange(e.target.value)} placeholder={kind === "path" ? "/books" : "https://…"} />}
        </div>
    );
}

function ImageInput({ value, onChange }) {
    const [busy, setBusy] = useState(false);
    const up = async (file) => {
        setBusy(true);
        try { const m = await adminUploadMedia(file); onChange(m.url); } catch (e) { toast.error(formatApiError(e)); }
        setBusy(false);
    };
    return (
        <div className="flex items-center gap-2 mt-1">
            {value && <img src={mediaUrl(value)} alt="" className="h-12 w-12 object-cover border border-[#E5E7EB]" />}
            <input className={IN} value={value} onChange={(e) => onChange(e.target.value)} placeholder="Upload, or paste an https:// link" />
            <label className={`${BTN} cursor-pointer whitespace-nowrap`}><Upload className="w-4 h-4" />{busy ? "Uploading…" : "Upload"}<input type="file" accept="image/*" className="hidden" onChange={(e) => e.target.files[0] && up(e.target.files[0])} /></label>
            {value && <button type="button" className="text-xs text-[#CC0033]" onClick={() => onChange("")}>Remove</button>}
        </div>
    );
}

/* Items inside a section (slides, rows, cards, FAQs…): add, edit, duplicate, delete, drag/arrow to reorder. */
function ItemList({ label, fields, items, onChange, blocks }) {
    const [open, setOpen] = useState(-1);
    const [drag, setDrag] = useState(null);
    const short = fields.filter((f) => ["text", "area"].includes(f.kind)).slice(0, 2).map((f) => f.key);
    return (
        <div className="border border-[#E5E7EB] bg-white">
            <div className="px-3 py-2 text-xs font-semibold text-[#002B5C] bg-[#F5F7FA] flex items-center">{label} <span className="ml-1.5 font-normal text-[#6B7280]">({items.length})</span></div>
            {items.map((it, i) => (
                <div key={i} draggable={open !== i} onDragStart={() => setDrag(i)} onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); if (drag !== null) onChange(move(items, drag, i)); setDrag(null); }}
                    className={`border-t border-[#F1F5F9] ${drag === i ? "opacity-40" : ""}`}>
                    <div className="flex items-center gap-2 px-3 py-2 text-sm">
                        <GripVertical className="w-4 h-4 text-[#9CA3AF] cursor-grab shrink-0" />
                        <button type="button" onClick={() => setOpen(open === i ? -1 : i)} className="flex-1 min-w-0 text-left truncate text-[#1F2937]">
                            <span className="text-[#6B7280] mr-1.5">{i + 1}.</span>{short.map((k) => it[k]).filter(Boolean).join(" — ").slice(0, 90) || <i className="text-[#9CA3AF]">empty</i>}
                        </button>
                        <button type="button" disabled={!i} onClick={() => onChange(move(items, i, i - 1))} className="p-1 disabled:opacity-30" aria-label="Move up"><ArrowUp className="w-3.5 h-3.5" /></button>
                        <button type="button" disabled={i === items.length - 1} onClick={() => onChange(move(items, i, i + 1))} className="p-1 disabled:opacity-30" aria-label="Move down"><ArrowDown className="w-3.5 h-3.5" /></button>
                        <button type="button" onClick={() => { const n = [...items]; n.splice(i + 1, 0, JSON.parse(JSON.stringify(it))); onChange(n); }} className="p-1" aria-label="Duplicate"><Copy className="w-3.5 h-3.5" /></button>
                        <button type="button" onClick={() => { if (window.confirm("Delete this item?")) { onChange(items.filter((_, j) => j !== i)); setOpen(-1); } }} className="p-1 text-[#CC0033]" aria-label="Delete"><Trash2 className="w-3.5 h-3.5" /></button>
                    </div>
                    {open === i && <div className="px-3 pb-3"><Fields fields={fields} value={it} onChange={(patch) => onChange(items.map((x, j) => (j === i ? { ...x, ...patch } : x)))} blocks={blocks} /></div>}
                </div>
            ))}
            <button type="button" onClick={() => { onChange([...items, blankFor(fields)]); setOpen(items.length); }} className="w-full border-t border-[#F1F5F9] px-3 py-2 text-sm text-left text-[#002B5C] inline-flex items-center gap-1"><Plus className="w-4 h-4" />Add</button>
        </div>
    );
}
