import React, { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { ArrowDown, ArrowUp, ChevronDown, Copy, ExternalLink, GripVertical, Plus, RotateCcw, Search, Trash2 } from "lucide-react";
import { adminDeletedContent, adminRestoreContent, adminSaveCollection, adminSetSetting, freshCollection, freshSettings } from "../../lib/api";
import { BUNDLE_KEYS, GROUNDS, LAYOUTS, cardsOf, customKey, isCustom } from "../../lib/homeCards";
import { HOME_ANCHORS, HOME_DEFAULT_ORDER, SECTION_REGISTRY, resolveSectionOrder } from "../../lib/sections";
import { Field } from "./MediaListEditor";
import HomeCustomSection from "../HomeCustomSection";
import renderRich from "../StarText";

/**
 * Admin → Pages → Homepage: every section of the homepage in one list, in the
 * order the page shows them (30 Dec 2026). Search, on/off, move, edit; add, copy
 * and delete for the sections the team makes; and what was deleted in the last
 * 30 days.
 *
 * Built-in sections (Asterisk, the workshop ticket …) can be switched off but
 * not deleted: their code would still be there, so "deleted" would be untrue.
 *
 * Every write re-reads the saved value first (freshSettings/freshCollection) and
 * changes only its own part: hidden_sections is shared with every other page, and
 * two people may have this screen open.
 */
const SECTIONS_KEY = BUNDLE_KEYS.sections;
const LABELS = Object.fromEntries(SECTION_REGISTRY.find((g) => g.slug === "home").items.map((x) => [x.key.slice(5), x.label]));
// Which saved words belong to which section, so that Search finds a section by what it says.
const WORDS = {
    main_hero: ["home_hero_"], stores: ["home_stores_"], asterisk: ["home_asterisk_"], workshop_ticket: ["home_ticket_"], businesses: ["home_biz_"], imprints: ["home_imprints_"],
    hot_off_press: ["home_hot_"], solutions: ["home_solutions_"], reading_lists: ["home_rlists_"], bestsellers: ["home_bestsellers_"], reader_feedback: ["home_reader_feedback_"],
    testimonials: ["home_testimonials_"], manifesto: ["home_manifesto_"],
};
const CARDS = { main_hero: "stats", businesses: "biz", solutions: "solutions", imprints: "imprints" };
const LISTS = {   // the saved list -> its name, and the section whose editor shows it
    home_stats: ["Number in the main hero", "main_hero"], home_biz_cards: ["Business card", "businesses"], home_solution_cards: ["Solutions card", "solutions"], home_imprint_tiles: ["Imprint tile", "imprints"],
    home_hero_slides: ["Book banner", "hero_carousel"], home_stores: ["Store logo", "stores"], home_testimonials: ["Testimonial", "testimonials"], [SECTIONS_KEY]: ["Section", null],
};
const options = (rows) => rows.map(([value, label]) => ({ value, label }));
const FIELDS = [
    { key: "name", label: "Name in this list (visitors never see it)" },
    { key: "layout", label: "Layout", type: "select", options: options(LAYOUTS) },
    { key: "overline", label: "Small line above the heading" },
    { key: "background", label: "Background", type: "select", options: options(GROUNDS) },
    { key: "heading", label: "Heading (*word* = red)", type: "textarea" },
    { key: "text", label: "Text", type: "textarea" },
    { key: "image", label: "Picture (wide, at least 1600px)", type: "image" },
    { key: "image_alt", label: "Describe the picture for screen readers" },
    { key: "button_label", label: "Button text (empty = no button)" },
    { key: "button_link", label: "Button opens (/books or https://…)", link: true },
];
const nameOf = (x) => x.name || String(x.heading || "").replace(/\*/g, "").replace(/\s+/g, " ").trim() || "New section";
const btn = "border border-[#E5E7EB] p-1.5 hover:bg-[#F5F7FA] disabled:opacity-30";

function SectionForm({ item, onSave }) {
    const [d, setD] = useState(item);
    const [busy, setBusy] = useState(false);
    const dirty = JSON.stringify(d) !== JSON.stringify(item);
    const empty = !(d.heading || d.text || d.image);
    const save = async () => { setBusy(true); await onSave(d); setBusy(false); };
    return (
        <div>
            <div className="grid sm:grid-cols-2 gap-2">
                {FIELDS.map((f) => <Field key={f.key} field={f} value={d[f.key]} onChange={(v) => setD((x) => ({ ...x, [f.key]: v }))} onMeta={() => {}} />)}
            </div>
            <div className="mt-3 flex items-center gap-3">
                <button onClick={save} disabled={busy || !dirty} className="text-sm bg-[#002B5C] text-white px-4 py-2 hover:bg-[#001F42] disabled:opacity-40" data-testid="custom-section-save">{busy ? "Saving…" : "Save section"}</button>
                {dirty && <span className="text-xs text-[#B45309]" role="status">Not saved yet</span>}
            </div>
            <div className="mt-4 text-xs text-[#4B5563]">{empty ? "A preview appears here once there is a heading, some text or a picture." : "Preview"}</div>
            {!empty && (
                <div className="mt-1 border border-[#E5E7EB] overflow-hidden pointer-events-none" aria-hidden="true">
                    <div style={{ zoom: 0.5 }}><HomeCustomSection s={d} rich={renderRich} /></div>
                </div>
            )}
        </div>
    );
}

function Deleted({ onRestore, at }) {
    const [open, setOpen] = useState(false);
    const [rows, setRows] = useState(null);
    const [busy, setBusy] = useState("");
    useEffect(() => {
        if (open) adminDeletedContent("home_").then((d) => setRows(d.rows || [])).catch(() => { setRows([]); toast.error("Could not load what was deleted."); });
    }, [open, at]);
    const bringBack = async (r) => {
        setBusy(r.id);
        if (await onRestore(r)) setRows((a) => a.filter((x) => x.id !== r.id));
        setBusy("");
    };
    return (
        <div className="mt-4 border border-[#E5E7EB] bg-[#F5F7FA]" data-testid="home-deleted">
            <button onClick={() => setOpen(!open)} aria-expanded={open} className="w-full flex items-center justify-between px-3 py-2.5 text-sm text-[#002B5C]">
                Recently deleted <ChevronDown size={15} className={`transition-transform ${open ? "rotate-180" : ""}`} />
            </button>
            {open && (
                <div className="px-3 pb-3 space-y-1.5">
                    {!rows && <p className="text-sm text-[#4B5563]">Loading…</p>}
                    {rows && !rows.length && <p className="text-sm text-[#4B5563]">Nothing was deleted from the homepage in the last 30 days.</p>}
                    {(rows || []).map((r) => (
                        <div key={r.id} className="flex flex-wrap items-center gap-3 bg-white border border-[#E5E7EB] px-3 py-2 text-sm">
                            <span className="flex-1 min-w-[180px] text-[#002B5C]">{r.name}<span className="block text-xs text-[#4B5563]">{(LISTS[r.key] || ["Item"])[0]} · deleted {new Date(r.at).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}{r.by ? ` by ${r.by}` : ""}</span></span>
                            <button onClick={() => bringBack(r)} disabled={!!busy} className="inline-flex items-center gap-1 border border-[#002B5C] text-[#002B5C] px-3 py-1.5 text-xs hover:bg-[#F5F7FA] disabled:opacity-40"><RotateCcw size={12} /> {busy === r.id ? "Restoring…" : "Restore"}</button>
                        </div>
                    ))}
                    <p className="text-xs text-[#4B5563]">Kept for 30 days, then removed for good.</p>
                </div>
            )}
        </div>
    );
}

export default function HomeSections({ site, editors }) {
    const [st, setSt] = useState(null);       // { order: saved order | null, hidden: Set, bundle }
    const [failed, setFailed] = useState(false);
    const [q, setQ] = useState("");
    const [open, setOpen] = useState({});     // key -> true/false; once opened it stays mounted, so typing isn't lost on closing
    const [ver, setVer] = useState({});       // key -> n; a restored card reloads its section's editor
    const [at, setAt] = useState(0);
    const drag = useRef(null);
    const chain = useRef(Promise.resolve());

    const load = useCallback(() => Promise.all([freshSettings(), freshCollection("home-bundle")]).then(([s, b]) => setSt({
        order: Array.isArray(s?.home_section_order) ? s.home_section_order : null, hidden: new Set(Array.isArray(s?.hidden_sections) ? s.hidden_sections : []), bundle: b?.bundle || {},
    })), []);
    useEffect(() => { load().catch(() => setFailed(true)); }, [load]);

    if (failed) return <p className="text-sm text-[#CC0033] mt-6">Could not load the homepage sections. Reload the page to try again.</p>;
    if (!st) return <p className="text-sm text-[#4B5563] mt-6">Loading…</p>;

    const custom = (st.bundle.sections || []).filter((x) => x && x.id);
    const byKey = Object.fromEntries(custom.map((x) => [customKey(x.id), x]));
    const order = resolveSectionOrder([...HOME_DEFAULT_ORDER, ...Object.keys(byKey)], st.order, [], HOME_ANCHORS);
    const label = (k) => (isCustom(k) ? nameOf(byKey[k]) : LABELS[k] || k);
    const words = (k) => [label(k), isCustom(k) ? Object.values(byKey[k]).join(" ") : "",
        ...Object.entries(site).filter(([sk]) => (WORDS[k] || []).some((p) => sk.startsWith(p))).map(([, v]) => (typeof v === "string" ? v : "")),
        CARDS[k] ? JSON.stringify(cardsOf(CARDS[k], st.bundle, site)) : ""].join(" ").toLowerCase();
    const term = q.trim().toLowerCase();
    const shown = term ? order.filter((k) => words(k).includes(term)) : order;

    // One write at a time, in the order they were clicked. On failure: back to what is really saved.
    const write = (fn, done) => {
        const p = chain.current.then(fn).then(() => { if (done) toast.success(done, { id: "home-sections" }); return true; })
            .catch(() => { toast.error("Could not save.", { id: "home-sections" }); return load().catch(() => {}).then(() => false); });
        chain.current = p;
        return p;
    };
    const setHidden = async (k, off) => {
        const s = await freshSettings();
        const h = new Set(Array.isArray(s?.hidden_sections) ? s.hidden_sections : []);
        if (off) h.add(`home.${k}`); else h.delete(`home.${k}`);
        await adminSetSetting("hidden_sections", [...h]);
        setSt((x) => ({ ...x, hidden: h }));
    };
    // The screen shows the new order at once; setting it again when a save lands would undo a later click.
    const saveOrder = (next) => adminSetSetting("home_section_order", next);
    const saveCustom = async (fn) => {
        const d = await freshCollection(SECTIONS_KEY);
        const next = fn(Array.isArray(d?.items) ? d.items : []);
        await adminSaveCollection(SECTIONS_KEY, next);
        setSt((x) => ({ ...x, bundle: { ...x.bundle, sections: next } }));
    };

    const place = (k, target) => {
        if (k === target) return;
        const next = order.filter((x) => x !== k);
        next.splice(order.indexOf(target), 0, k);
        setSt((x) => ({ ...x, order: next }));
        write(() => saveOrder(next), "Order saved — live on the site.");
    };
    const make = (item, after) => {   // switched off first: nothing half-written is ever live
        const k = customKey(item.id);
        const next = [...order];
        next.splice(after ? order.indexOf(after) + 1 : order.length, 0, k);
        setQ("");
        return write(async () => {
            await setHidden(k, true);
            await saveCustom((a) => [...a, item]);
            await saveOrder(next);
            setSt((x) => ({ ...x, order: next }));
            setOpen((o) => ({ ...o, [k]: true }));
            setTimeout(() => document.getElementById(`hs-${k}`)?.scrollIntoView({ behavior: "smooth", block: "start" }), 60);
        }, "Added, switched off. Fill it in, then switch it on.");
    };
    const newId = () => `s${Date.now().toString(36)}`;
    const remove = (k) => {
        if (!window.confirm(`Delete “${label(k)}” from the homepage? You can restore it for 30 days under “Recently deleted”.`)) return;
        write(async () => {
            await setHidden(k, true);   // so that a restored section comes back switched off
            await saveCustom((a) => a.filter((x) => customKey(x.id) !== k));
            setAt((n) => n + 1);
        }, "Deleted. You can restore it for 30 days.");
    };
    const restore = async (r) => {
        const section = (LISTS[r.key] || [])[1];
        if (section && open[section] && !window.confirm(`“${label(section)}” is open below. Anything not saved in it will be lost. Continue?`)) return false;
        try {
            await adminRestoreContent(r.id);
            await load();
            if (section) setVer((v) => ({ ...v, [section]: (v[section] || 0) + 1 }));
            toast.success(r.key === SECTIONS_KEY ? "Restored, switched off. Switch it on when ready." : "Restored at the end of its list — live on the site.");
            return true;
        } catch (e) {
            toast.error(e?.response?.data?.detail || "Could not restore it.");
            return false;
        }
    };

    return (
        <div className="mt-6" data-testid="home-sections">
            <div className="flex flex-wrap items-end justify-between gap-3">
                <div>
                    <div className="font-serif text-lg text-[#002B5C]">Sections, in the order visitors see them</div>
                    <p className="text-xs text-[#4B5563] mt-0.5">Moving a section and switching it on or off is live at once.</p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                    <label className="flex items-center gap-2 border border-[#E5E7EB] bg-white px-2.5 py-1.5 text-sm">
                        <Search size={14} className="text-[#4B5563]" aria-hidden="true" />
                        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search name or words" aria-label="Search the homepage sections" className="outline-none w-44" data-testid="home-sections-search" />
                    </label>
                    <a href="/" target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-sm border border-[#E5E7EB] bg-white px-3 py-1.5 text-[#002B5C] hover:bg-[#F5F7FA]">View page <ExternalLink size={13} aria-hidden="true" /></a>
                    <button onClick={() => make({ id: newId(), layout: "right", background: "white" })} className="inline-flex items-center gap-1 text-sm bg-[#002B5C] text-white px-3 py-1.5 hover:bg-[#001F42]" data-testid="home-sections-add"><Plus size={14} aria-hidden="true" /> Add a section</button>
                </div>
            </div>

            <div className="mt-3 space-y-1.5">
                {!shown.length && <p className="text-sm text-[#4B5563] border border-dashed border-[#E5E7EB] p-4">No section contains “{q.trim()}”.</p>}
                {shown.map((k) => {
                    const i = order.indexOf(k), off = st.hidden.has(`home.${k}`), mine = isCustom(k), isOpen = !!open[k];
                    const name = label(k);
                    return (
                        <div key={k} id={`hs-${k}`} data-testid={`home-section-${k}`} className="border border-[#E5E7EB] bg-white scroll-mt-20"
                            onDragOver={(e) => { if (drag.current) e.preventDefault(); }} onDrop={(e) => { if (!drag.current) return; e.preventDefault(); place(drag.current, k); drag.current = null; }}>
                            <div className={`flex flex-wrap items-center gap-2 px-3 py-2 ${off ? "bg-[#F5F7FA]" : ""}`}>
                                {/* Only the handle drags: a draggable row would stop text being selected in its editor. */}
                                <span draggable={!term} onDragStart={(e) => { drag.current = k; e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", k); }} onDragEnd={() => { drag.current = null; }}
                                    className={term ? "opacity-30" : "cursor-grab"} title={term ? "Clear the search to move sections" : "Drag to move"}><GripVertical size={16} className="text-[#9CA3AF]" aria-hidden="true" /></span>
                                <span className="text-xs text-[#4B5563] w-5 tabular-nums">{i + 1}</span>
                                <span className={`flex-1 min-w-[160px] text-sm ${off ? "text-[#4B5563]" : "text-[#002B5C] font-medium"}`}>{name}{mine && <span className="ml-2 text-xs font-normal text-[#4B5563]">added by your team</span>}</span>
                                <button role="switch" aria-checked={!off} aria-label={`Show ${name} on the homepage`} onClick={() => write(() => setHidden(k, !off), off ? `${name}: on.` : `${name}: off.`)}
                                    className="inline-flex items-center gap-2 text-xs text-[#4B5563]">
                                    <span className={`relative w-9 h-5 rounded-full transition-colors ${off ? "bg-[#CBD5E1]" : "bg-[#15803D]"}`}><span className={`absolute top-0.5 w-4 h-4 rounded-full bg-white transition-all ${off ? "left-0.5" : "left-[18px]"}`} /></span>
                                    <span className="w-6">{off ? "Off" : "On"}</span>
                                </button>
                                <button onClick={() => place(k, order[i - 1])} disabled={!!term || i === 0} aria-label={`Move ${name} up`} className={btn}><ArrowUp size={13} /></button>
                                <button onClick={() => place(k, order[i + 1])} disabled={!!term || i === order.length - 1} aria-label={`Move ${name} down`} className={btn}><ArrowDown size={13} /></button>
                                {mine && <button onClick={() => make({ ...byKey[k], id: newId(), name: `${name} (copy)` }, k)} aria-label={`Copy ${name}`} className={btn}><Copy size={13} /></button>}
                                {mine && <button onClick={() => remove(k)} aria-label={`Delete ${name}`} className="border border-[#CC0033] text-[#CC0033] p-1.5 hover:bg-[#CC0033]/5"><Trash2 size={13} /></button>}
                                <button onClick={() => setOpen((o) => ({ ...o, [k]: !isOpen }))} aria-expanded={isOpen} className="text-xs border border-[#002B5C] text-[#002B5C] px-3 py-1.5 hover:bg-[#F5F7FA]">{isOpen ? "Close" : "Edit"}</button>
                            </div>
                            {k in open && (
                                <div className={isOpen ? "border-t border-[#E5E7EB] p-4" : "hidden"} key={ver[k] || 0}>
                                    {mine ? <SectionForm item={byKey[k]} onSave={(d) => write(() => saveCustom((a) => a.map((x) => (x.id === d.id ? d : x))), off ? "Saved. Switch the section on to show it." : "Saved — live on the site.")} />
                                        : editors[k] || <p className="text-sm text-[#4B5563]">Nothing to edit here.</p>}
                                </div>
                            )}
                        </div>
                    );
                })}
            </div>
            <Deleted onRestore={restore} at={at} />
        </div>
    );
}
