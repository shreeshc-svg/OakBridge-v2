import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { ArrowDown, ArrowUp, ChevronDown, ChevronRight, Copy, ExternalLink, Eye, EyeOff, GripVertical, Plus, Trash2, Upload } from "lucide-react";
import { adminUploadMedia, api, formatApiError, mediaUrl } from "../../lib/api";

/**
 * Admin → Pages → Homepage → What's new (backend/whats_new.py).
 *
 * Every entry in one list: add (new ones go to the top — the newest first),
 * edit, duplicate, delete, switch on/off, drag or arrow to reorder. The
 * homepage shows the first N switched-on entries inside their dates, N = 1–3.
 * Saved with the updated_at it loaded, so an older tab can't overwrite newer
 * work (409 -> reload).
 */
const IN = "w-full border border-[#D1D5DB] px-3 py-2 text-sm bg-white focus:outline-none focus:border-[#002B5C]";
const BTN = "inline-flex items-center gap-1.5 border border-[#D1D5DB] px-3 py-1.5 text-sm hover:border-[#002B5C]";
const WS_HINT = { badge: "{tier} | Offer", cta_label: "Register now", link: "/academy/register", cta2_label: "About the workshop", link2: "/academy" };

const newId = () => (window.crypto?.randomUUID ? window.crypto.randomUUID() : `wn-${Date.now()}-${Math.random().toString(36).slice(2)}`);
const blank = () => ({ id: newId(), on: true, workshop: false, badge: "New", title: "", text: "", image: "", image_mobile: "", image_alt: "",
    cta_label: "", link: "", cta2_label: "", link2: "", show_from: "", show_until: "" });
const move = (arr, from, to) => { const a = [...arr]; const [x] = a.splice(from, 1); a.splice(to, 0, x); return a; };

function ImageInput({ value, onChange, testId }) {
    const [busy, setBusy] = useState(false);
    const up = async (file) => {
        setBusy(true);
        try { const m = await adminUploadMedia(file); onChange(m.url); } catch (e) { toast.error(formatApiError(e)); }
        setBusy(false);
    };
    return (
        <div className="flex items-center gap-2 mt-1">
            {value && <img src={mediaUrl(value)} alt="" className="h-12 w-12 object-cover border border-[#E5E7EB]" />}
            <input className={IN} value={value} onChange={(e) => onChange(e.target.value)} placeholder="Upload, or paste an https:// link" data-testid={testId} />
            <label className={`${BTN} cursor-pointer whitespace-nowrap`}><Upload className="w-4 h-4" />{busy ? "Uploading…" : "Upload"}
                <input type="file" accept="image/*" className="hidden" onChange={(e) => e.target.files[0] && up(e.target.files[0])} /></label>
            {value && <button type="button" className="text-xs text-[#CC0033]" onClick={() => onChange("")}>Remove</button>}
        </div>
    );
}

function Field({ label, hint, children }) {
    return (
        <label className="block text-sm">
            <span className="font-medium text-[#1F2937]">{label}</span>
            {hint && <span className="block text-[11px] text-[#6B7280]">{hint}</span>}
            {children}
        </label>
    );
}

function EntryForm({ it, set, limits }) {
    const ws = it.workshop;
    const txt = (k, label, ph, hint) => (
        <Field label={label} hint={hint}>
            <input className={`${IN} mt-1`} value={it[k] || ""} maxLength={limits?.[k] || 300} placeholder={ph} onChange={(e) => set({ [k]: e.target.value })} />
        </Field>
    );
    return (
        <div className="grid md:grid-cols-2 gap-4 p-4 border-t border-[#E5E7EB] bg-[#FAFAFA]">
            <label className="md:col-span-2 flex items-start gap-2 text-sm">
                <input type="checkbox" className="mt-1" checked={ws} onChange={(e) => set({ workshop: e.target.checked })} data-testid="wn-workshop" />
                <span><b>Linked to the live Academy workshop.</b> Date, current price (standard price struck through) and “only N seats left” come from the workshop.
                    Buttons default to Register (/academy/register) and About (/academy). Hides itself when the workshop is off sale; says “Sold out” when it is.</span>
            </label>
            {txt("badge", "Badge", ws ? WS_HINT.badge : "New", ws ? "Small red label. {tier} = the price on now, e.g. Hot Seat | Offer" : "Small red label, e.g. New · Just launched")}
            {txt("title", "Title", ws ? "Blank = the workshop's title" : "", "")}
            <div className="md:col-span-2">
                <Field label="Text" hint={ws ? "Blank = the workshop's lead line" : "One or two sentences"}>
                    <textarea rows={3} className={`${IN} mt-1`} maxLength={limits?.text || 400} value={it.text || ""} onChange={(e) => set({ text: e.target.value })} />
                </Field>
            </div>
            <Field label="Image (desktop)" hint={ws ? "Optional — blank shows the Academy logo. Wide card: about 1200×800." : "Optional. About 1200×800 (one entry) or 1200×675 (2–3 entries)."}>
                <ImageInput value={it.image || ""} onChange={(v) => set({ image: v })} testId="wn-image" />
            </Field>
            <Field label="Image (phones)" hint="Optional — blank uses the desktop image. About 800×450.">
                <ImageInput value={it.image_mobile || ""} onChange={(v) => set({ image_mobile: v })} />
            </Field>
            {txt("image_alt", "Image description (for screen readers)", ws ? "Oakbridge Academy" : "")}
            <div />
            {txt("cta_label", "Button 1 — label", ws ? WS_HINT.cta_label : "e.g. Read more")}
            {txt("link", "Button 1 — link", ws ? WS_HINT.link : "/books/… or https://…", "A page on this site (starts with /) or an https:// address")}
            {txt("cta2_label", "Button 2 — label (optional)", ws ? WS_HINT.cta2_label : "")}
            {txt("link2", "Button 2 — link", ws ? WS_HINT.link2 : "")}
            <Field label="Show from (optional)"><input type="date" className={`${IN} mt-1`} value={it.show_from || ""} onChange={(e) => set({ show_from: e.target.value })} /></Field>
            <Field label="Show until (optional)"><input type="date" className={`${IN} mt-1`} value={it.show_until || ""} onChange={(e) => set({ show_until: e.target.value })} /></Field>
        </div>
    );
}

export default function WhatsNewEditor() {
    const [doc, setDoc] = useState(null);
    const [items, setItems] = useState([]);
    const [head, setHead] = useState({ heading: "", show: 1, on: true });
    const [open, setOpen] = useState("");
    const [dirty, setDirty] = useState(false);
    const [saving, setSaving] = useState(false);
    const [drag, setDrag] = useState(null);

    const load = useCallback(async () => {
        try {
            const d = (await api.get("/admin/whats-new")).data;
            setDoc(d); setItems(d.items || []); setHead({ heading: d.heading || "", show: d.show || 1, on: d.on !== false }); setDirty(false);
        } catch (e) { toast.error(formatApiError(e)); }
    }, []);
    useEffect(() => { load(); }, [load]);
    useEffect(() => {
        if (!dirty) return undefined;
        const h = (e) => { e.preventDefault(); e.returnValue = ""; };
        window.addEventListener("beforeunload", h);
        return () => window.removeEventListener("beforeunload", h);
    }, [dirty]);

    const change = (next) => { setItems(next); setDirty(true); };
    const setItem = (i, patch) => change(items.map((x, j) => (j === i ? { ...x, ...patch } : x)));
    const setH = (patch) => { setHead({ ...head, ...patch }); setDirty(true); };

    const save = async () => {
        setSaving(true);
        try {
            const d = (await api.put("/admin/whats-new", { ...head, show: Number(head.show) || 1, items, base_updated_at: doc?.updated_at ?? null })).data;
            setDoc(d); setItems(d.items || []); setDirty(false);
            toast.success("Saved — live on the homepage now.");
        } catch (e) { toast.error(formatApiError(e)); } finally { setSaving(false); }
    };

    if (!doc) return <div className="text-sm text-[#6B7280]">Loading…</div>;
    // Same rule as the server (whats_new_core.public_items), less the workshop's sale state.
    const today = new Date().toISOString().slice(0, 10);
    const showing = items.filter((x) => x.on && (!x.show_from || x.show_from <= today) && (!x.show_until || today <= x.show_until))
        .slice(0, Number(head.show) || 1).map((x) => x.id);
    return (
        <div className="border border-[#E5E7EB] bg-white p-4 mb-6" data-testid="whats-new-editor">
            <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                    <div className="font-serif text-lg text-[#002B5C]">What&apos;s new at Oakbridge</div>
                    <p className="text-[11px] text-[#4B5563] mt-0.5 max-w-xl">
                        Cards above the hero announcing the latest addition. The homepage shows the first entries that are switched on and inside
                        their dates, top to bottom. Drag to reorder.{doc.unsaved ? " Not saved yet — the homepage shows the workshop entry below until you save." : ""}
                    </p>
                </div>
                <div className="flex flex-wrap gap-2">
                    <a href="/" target="_blank" rel="noopener noreferrer" className={BTN}><ExternalLink className="w-4 h-4" />View homepage</a>
                    <button type="button" className={`${BTN} bg-[#002B5C] text-white border-[#002B5C] disabled:opacity-50`} disabled={!dirty || saving} onClick={save} data-testid="wn-save">
                        {saving ? "Saving…" : dirty ? "Save" : "Saved"}</button>
                </div>
            </div>

            <div className="grid sm:grid-cols-3 gap-3 mt-4">
                <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={head.on} onChange={(e) => setH({ on: e.target.checked })} data-testid="wn-on" />
                    Show on the homepage</label>
                <Field label="Heading"><input className={`${IN} mt-1`} maxLength={80} value={head.heading} onChange={(e) => setH({ heading: e.target.value })} /></Field>
                <Field label="How many at once">
                    <select className={`${IN} mt-1`} value={head.show} onChange={(e) => setH({ show: Number(e.target.value) })} data-testid="wn-show">
                        <option value={1}>1 — one wide card</option><option value={2}>2 — side by side (swipe on phones)</option><option value={3}>3 — side by side (swipe on phones)</option>
                    </select>
                </Field>
            </div>

            <div className="mt-4 flex justify-between items-center">
                <div className="text-sm font-medium text-[#1F2937]">Entries ({items.length}/{doc.max_items || 20})</div>
                <button type="button" className={BTN} disabled={items.length >= (doc.max_items || 20)} data-testid="wn-add"
                    onClick={() => { const b = blank(); change([b, ...items]); setOpen(b.id); }}><Plus className="w-4 h-4" />Add entry</button>
            </div>
            <div className="mt-2 border border-[#E5E7EB] divide-y divide-[#E5E7EB]">
                {items.length === 0 && <div className="p-4 text-sm text-[#6B7280]">No entries — nothing shows on the homepage.</div>}
                {items.map((it, i) => {
                    const isOpen = open === it.id;
                    const live = showing.includes(it.id) && head.on;
                    return (
                        <div key={it.id} draggable={!isOpen} onDragStart={(e) => { setDrag(i); e.dataTransfer.effectAllowed = "move"; }}
                            onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); if (drag !== null && drag !== i) change(move(items, drag, i)); setDrag(null); }}
                            data-testid="wn-entry">
                            <div className="flex items-center gap-2 px-3 py-2">
                                <GripVertical className="w-4 h-4 text-[#9CA3AF] cursor-grab" aria-hidden="true" />
                                <button type="button" className="flex items-center gap-1 flex-1 text-left text-sm min-w-0" onClick={() => setOpen(isOpen ? "" : it.id)}>
                                    {isOpen ? <ChevronDown className="w-4 h-4 flex-shrink-0" /> : <ChevronRight className="w-4 h-4 flex-shrink-0" />}
                                    <span className={`truncate ${it.on ? "text-[#1F2937]" : "text-[#9CA3AF] line-through"}`}>
                                        {it.title || (it.workshop ? "Academy workshop (live details)" : "Untitled entry")}</span>
                                    {it.workshop && <span className="text-[10px] uppercase tracking-wide bg-[#F3F0FA] text-[#5B3FA0] px-1.5 py-0.5 flex-shrink-0">Workshop</span>}
                                    {live && <span className="text-[10px] uppercase tracking-wide bg-[#DCFCE7] text-[#15803D] px-1.5 py-0.5 flex-shrink-0">On homepage</span>}
                                    {(it.show_from || it.show_until) && <span className="text-[11px] text-[#6B7280] flex-shrink-0">{it.show_from || "…"} → {it.show_until || "…"}</span>}
                                </button>
                                <button type="button" title={it.on ? "Switch off" : "Switch on"} onClick={() => setItem(i, { on: !it.on })}>{it.on ? <Eye className="w-4 h-4" /> : <EyeOff className="w-4 h-4 text-[#9CA3AF]" />}</button>
                                <button type="button" title="Move up" disabled={i === 0} onClick={() => change(move(items, i, i - 1))}><ArrowUp className="w-4 h-4" /></button>
                                <button type="button" title="Move down" disabled={i === items.length - 1} onClick={() => change(move(items, i, i + 1))}><ArrowDown className="w-4 h-4" /></button>
                                <button type="button" title="Duplicate" onClick={() => change([...items.slice(0, i + 1), { ...it, id: newId(), on: false }, ...items.slice(i + 1)])}><Copy className="w-4 h-4" /></button>
                                <button type="button" title="Delete" className="text-[#CC0033]" data-testid="wn-delete"
                                    onClick={() => { if (window.confirm(`Delete “${it.title || "this entry"}”? It goes when you press Save.`)) change(items.filter((_, j) => j !== i)); }}><Trash2 className="w-4 h-4" /></button>
                            </div>
                            {isOpen && <EntryForm it={it} set={(p) => setItem(i, p)} limits={doc.limits} />}
                        </div>
                    );
                })}
            </div>
        </div>
    );
}
