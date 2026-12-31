import React, { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { ArrowDown, ArrowUp, Check, Pencil, Plus, Search, Trash2, Upload, User, X } from "lucide-react";
import { adminUploadMedia, api, formatApiError, mediaUrl } from "../../lib/api";

/*
 * Admin → Academy workshops → Speakers and Agenda (28 Dec 2026).
 *
 * Both can be filled in before anything is settled. A speaker stays "Not
 * confirmed" and invisible to customers until someone marks them confirmed; the
 * agenda stays hidden until "Show to customers" is switched on. The server
 * enforces both (workshops_core.real_trainers / public_agenda).
 *
 * Every action saves by itself, only its own list, and is refused if somebody
 * else changed the workshop meanwhile (base_updated_at), so two people can't
 * overwrite each other.
 */
const IN = "w-full border border-[#D1D5DB] px-2.5 py-2 text-sm bg-white";
const BTN = "inline-flex items-center gap-1.5 border border-[#002B5C] text-[#002B5C] bg-white px-3 py-2 text-sm disabled:opacity-50";
const BTN_P = "inline-flex items-center gap-1.5 bg-[#002B5C] text-white px-3 py-2 text-sm disabled:opacity-50";
const ICON = "p-1.5 border border-[#E5E7EB] bg-white disabled:opacity-30";
const has = (q, ...xs) => !q.trim() || xs.some((x) => String(x || "").toLowerCase().includes(q.trim().toLowerCase()));

// Rows saved before these tabs existed have no id; the server keeps the one given here.
const withIds = (w) => ({ ...w, ...Object.fromEntries(["trainers", "agenda"].map((k) => [k, (w[k] || []).map((r, i) => (r.id ? r : { ...r, id: `old-${k}-${i}` }))])) });

function useWorkshopPart(wid, onSaved) {
    const [ws, setWs] = useState(null);
    const [busy, setBusy] = useState(false);
    const load = useCallback(() => api.get(`/admin/workshops/${wid}`).then((r) => setWs(withIds(r.data))).catch((e) => toast.error(formatApiError(e))), [wid]);
    useEffect(() => { load(); }, [load]);
    const save = async (part, message) => {
        setBusy(true);
        try {
            const r = await api.put(`/admin/workshops/${wid}`, { ...part, base_updated_at: ws.updated_at || "" });
            setWs(withIds(r.data));
            if (message) toast.success(message);
            onSaved?.();
            return true;
        } catch (e) { toast.error(formatApiError(e)); return false; } finally { setBusy(false); }
    };
    return { ws, busy, load, save };
}

const move = (rows, id, d) => {
    const i = rows.findIndex((r) => r.id === id);
    const j = i + d;
    if (i < 0 || j < 0 || j >= rows.length) return rows;
    const n = [...rows];
    [n[i], n[j]] = [n[j], n[i]];
    return n;
};

const L = ({ label, children, className = "" }) => <label className={`block text-xs text-[#4B5563] ${className}`}>{label}<div className="mt-1">{children}</div></label>;

/** The add / edit form. Nothing is saved until its own Save button. */
function Panel({ title, onClose, onSave, busy, children, testid }) {
    return (
        <form onSubmit={(e) => { e.preventDefault(); onSave(); }} className="border-2 border-[#002B5C] bg-white p-5 mb-4" data-testid={testid}>
            <div className="flex items-center mb-3"><h3 className="font-semibold text-[#002B5C] mr-auto">{title}</h3>
                <button type="button" onClick={onClose} aria-label="Close"><X className="w-4 h-4" /></button></div>
            {children}
            <div className="flex justify-end gap-2 mt-4">
                <button type="button" className={BTN} onClick={onClose}>Cancel</button>
                <button type="submit" className={BTN_P} disabled={busy}>{busy ? "Saving…" : "Save"}</button>
            </div>
        </form>
    );
}

// ----------------------------------------------------------------- speakers ---
const NEW_SPEAKER = { name: "", role: "", org: "", topic: "", bio: "", photo: "", link: "", contact: "", note: "", signs: false, status: "tentative" };

export function SpeakersTab({ wid, onSaved }) {
    const { ws, busy, load, save } = useWorkshopPart(wid, onSaved);
    const [q, setQ] = useState("");
    const [show, setShow] = useState("all");
    const [sort, setSort] = useState("page");
    const [edit, setEdit] = useState(null);
    const [uploading, setUploading] = useState(false);
    const rows = useMemo(() => ws?.trainers || [], [ws]);
    const list = useMemo(() => {
        const f = rows.filter((r) => (show === "all" || (r.status === "confirmed") === (show === "confirmed")) && has(q, r.name, r.role, r.org, r.topic));
        if (sort === "name") return [...f].sort((a, b) => a.name.localeCompare(b.name));
        if (sort === "status") return [...f].sort((a, b) => (b.status === "confirmed") - (a.status === "confirmed"));
        return f;
    }, [rows, q, show, sort]);
    if (!ws) return <p className="text-sm text-[#4B5563]">Loading…</p>;

    const live = ws.published;
    const confirmed = rows.filter((r) => r.status === "confirmed").length;
    const put = (n, msg) => save({ trainers: n }, msg);
    const set = (k, v) => setEdit((x) => ({ ...x, [k]: v }));
    const willShow = (name) => window.confirm(`${name} has said yes to ${ws.date}?${live ? " They will appear on the Academy page straight away." : ""}`);
    const submit = async () => {
        if (!edit.name.trim()) { toast.error("Enter the speaker's name."); return; }
        const was = rows.find((r) => r.id === edit.id);
        if (edit.status === "confirmed" && was?.status !== "confirmed" && !willShow(edit.name)) return;
        if (await put(edit.id ? rows.map((r) => (r.id === edit.id ? edit : r)) : [...rows, edit], edit.id ? "Speaker saved." : "Speaker added.")) setEdit(null);
    };
    const flip = (r) => {
        const on = r.status !== "confirmed";
        if (on ? !willShow(r.name) : !window.confirm(`Mark ${r.name} as not confirmed? They disappear from the Academy page.`)) return;
        put(rows.map((x) => (x.id === r.id ? { ...x, status: on ? "confirmed" : "tentative" } : x)), on ? "Confirmed." : "Marked not confirmed.");
    };
    const remove = (r) => {
        const used = (ws.agenda || []).filter((a) => a.speaker_id === r.id).length;
        if (!window.confirm(`Delete ${r.name}?${used ? ` ${used} agenda session${used === 1 ? "" : "s"} will have no speaker.` : ""}`)) return;
        save({ trainers: rows.filter((x) => x.id !== r.id), ...(used ? { agenda: ws.agenda.map((a) => (a.speaker_id === r.id ? { ...a, speaker_id: "" } : a)) } : {}) }, "Deleted.");
    };
    const upload = async (file) => {
        setUploading(true);
        try { set("photo", (await adminUploadMedia(file)).url); } catch (e) { toast.error(formatApiError(e)); } finally { setUploading(false); }
    };

    return (
        <div data-testid="ws-speakers">
            <p className="text-sm text-[#4B5563] mb-4 max-w-3xl">Add speakers as soon as you invite them. Customers see only the <b>confirmed</b> ones: on the Academy page, the registration page and in Asterisk&apos;s answers. {rows.length > 0 && <b className="text-[#002B5C]">{confirmed} of {rows.length} confirmed.</b>}</p>
            <SpeakersHead key={JSON.stringify(ws.speakers_head || null)} ws={ws} save={save} busy={busy} />
            <div className="flex flex-wrap gap-2 mb-4">
                <div className="relative"><Search className="w-4 h-4 absolute left-2.5 top-2.5 text-[#9CA3AF]" aria-hidden="true" /><input className={`${IN} !pl-8 w-[240px]`} placeholder="Search name, title, topic" aria-label="Search speakers" value={q} onChange={(e) => setQ(e.target.value)} /></div>
                <select className={`${IN} !w-auto`} aria-label="Status" value={show} onChange={(e) => setShow(e.target.value)}><option value="all">All</option><option value="confirmed">Confirmed</option><option value="tentative">Not confirmed</option></select>
                <select className={`${IN} !w-auto`} aria-label="Sort" value={sort} onChange={(e) => setSort(e.target.value)}><option value="page">Order on the page</option><option value="name">Name A–Z</option><option value="status">Confirmed first</option></select>
                <button type="button" className={BTN} onClick={load}>Reload</button>
                <button type="button" className={`${BTN_P} ml-auto`} onClick={() => setEdit({ ...NEW_SPEAKER })} data-testid="ws-speaker-add"><Plus className="w-4 h-4" />Add speaker</button>
            </div>

            {edit && (
                <Panel title={edit.id ? `Edit ${edit.name}` : "New speaker"} onClose={() => setEdit(null)} onSave={submit} busy={busy || uploading} testid="ws-speaker-form">
                    <div className="grid md:grid-cols-[150px_1fr] gap-5">
                        <div>
                            {edit.photo ? <img src={mediaUrl(edit.photo)} alt="" className="w-[130px] h-[130px] rounded-full object-cover border" /> : <div className="w-[130px] h-[130px] rounded-full bg-[#F3F4F6] flex items-center justify-center text-[#9CA3AF]"><User className="w-10 h-10" /></div>}
                            <label className={`${BTN} mt-2 cursor-pointer`}><Upload className="w-4 h-4" />{uploading ? "Uploading…" : edit.photo ? "Change photo" : "Upload photo"}
                                <input type="file" accept="image/jpeg,image/png,image/webp" className="hidden" onChange={(e) => { if (e.target.files[0]) upload(e.target.files[0]); e.target.value = ""; }} /></label>
                            {edit.photo && <button type="button" className="block text-xs text-[#CC0033] underline mt-1.5" onClick={() => set("photo", "")}>Remove photo</button>}
                            <p className="text-[11px] text-[#6B7280] mt-1.5">Square, 800 px or more. Without one, initials are shown.</p>
                        </div>
                        <div className="grid md:grid-cols-2 gap-3">
                            <L label="Full name, as it should be printed *"><input className={IN} value={edit.name} onChange={(e) => set("name", e.target.value)} maxLength={120} autoFocus /></L>
                            <L label="Title / designation"><input className={IN} value={edit.role} onChange={(e) => set("role", e.target.value)} maxLength={160} placeholder="e.g. Cyber law advocate" /></L>
                            <L label="Organisation"><input className={IN} value={edit.org} onChange={(e) => set("org", e.target.value)} maxLength={160} /></L>
                            <L label="What they will cover"><input className={IN} value={edit.topic} onChange={(e) => set("topic", e.target.value)} maxLength={200} /></L>
                            <L label="One or two lines about them" className="md:col-span-2"><textarea className={IN} rows={2} value={edit.bio} onChange={(e) => set("bio", e.target.value)} maxLength={600} /></L>
                            <L label="Profile link (optional, https://)" className="md:col-span-2"><input className={IN} value={edit.link} onChange={(e) => set("link", e.target.value)} placeholder="https://www.linkedin.com/in/…" /></L>
                            <div className="md:col-span-2 border border-dashed border-[#D1D5DB] bg-[#F9FAFB] p-3 grid md:grid-cols-2 gap-3">
                                <div className="md:col-span-2 text-xs font-semibold text-[#6B7280]">For your team only, never shown to customers</div>
                                <L label="Phone / email"><input className={IN} value={edit.contact} onChange={(e) => set("contact", e.target.value)} maxLength={200} /></L>
                                <L label="Note"><input className={IN} value={edit.note} onChange={(e) => set("note", e.target.value)} maxLength={500} placeholder="e.g. invited 28 Dec, waiting for reply" /></L>
                            </div>
                            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={edit.status === "confirmed"} onChange={(e) => set("status", e.target.checked ? "confirmed" : "tentative")} data-testid="ws-speaker-confirmed" /> <span><b>Confirmed</b>: show to customers</span></label>
                            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!edit.signs} onChange={(e) => set("signs", e.target.checked)} /> Signs the certificate</label>
                        </div>
                    </div>
                </Panel>
            )}

            {!rows.length ? <p className="text-sm text-[#4B5563] border border-dashed p-6 text-center">No speakers yet. Until one is confirmed, the page shows no speaker section at all.</p> : !list.length ? <p className="text-sm text-[#4B5563]">Nobody matches.</p> : (
                <ul className="space-y-2">
                    {list.map((r) => (
                        <li key={r.id || r.name} className="flex flex-wrap items-center gap-3 border border-[#E5E7EB] bg-white p-3" data-testid="ws-speaker-row">
                            {r.photo ? <img src={mediaUrl(r.photo)} alt="" className="w-12 h-12 rounded-full object-cover" /> : <div className="w-12 h-12 rounded-full bg-[#F3F4F6] flex items-center justify-center text-[#9CA3AF]"><User className="w-5 h-5" /></div>}
                            <div className="flex-1 min-w-[200px]"><b className="text-[#002B5C]">{r.name}</b>{r.signs && <span className="ml-2 text-[11px] text-[#6B7280]">signs certificate</span>}
                                <div className="text-xs text-[#4B5563]">{[r.role, r.org].filter(Boolean).join(", ") || <span className="text-[#B45309]">Title missing</span>}{r.topic ? ` · ${r.topic}` : ""}</div>
                                {r.note && <div className="text-xs text-[#6B7280] italic">{r.note}</div>}</div>
                            <button type="button" onClick={() => flip(r)} disabled={busy} className={`text-xs font-semibold px-2.5 py-1.5 rounded-full inline-flex items-center gap-1 ${r.status === "confirmed" ? "bg-[#DCFCE7] text-[#166534]" : "bg-[#FEF3C7] text-[#92400E]"}`} title="Click to change">
                                {r.status === "confirmed" ? <><Check className="w-3.5 h-3.5" />Confirmed</> : "Not confirmed"}</button>
                            <div className="flex gap-1">
                                {sort === "page" && show === "all" && !q && <>
                                    <button type="button" className={ICON} disabled={busy || r === rows[0]} onClick={() => put(move(rows, r.id, -1))} aria-label={`Move ${r.name} up`}><ArrowUp className="w-4 h-4" /></button>
                                    <button type="button" className={ICON} disabled={busy || r === rows[rows.length - 1]} onClick={() => put(move(rows, r.id, 1))} aria-label={`Move ${r.name} down`}><ArrowDown className="w-4 h-4" /></button></>}
                                <button type="button" className={ICON} onClick={() => setEdit({ ...NEW_SPEAKER, ...r })} aria-label={`Edit ${r.name}`}><Pencil className="w-4 h-4" /></button>
                                <button type="button" className={`${ICON} text-[#CC0033]`} disabled={busy} onClick={() => remove(r)} aria-label={`Delete ${r.name}`}><Trash2 className="w-4 h-4" /></button>
                            </div>
                        </li>
                    ))}
                </ul>
            )}
        </div>
    );
}

// ------------------------------------------------------------------- agenda ---
const NEW_SESSION = { start: "", end: "", time: "", title: "", text: "", speaker_id: "", speaker: "" };
const clock = (hm) => { const [h, m] = hm.split(":"); return `${h % 12 || 12}:${m} ${h < 12 ? "AM" : "PM"}`; };
const when = (r) => (r.start ? `${clock(r.start)}${r.end ? ` – ${clock(r.end)}` : ""}` : r.time || "");

/* The two lines above the speaker cards on the Academy page. */
const HEAD = { title: "Your speakers", text: "Learn from people who work with the DPDP Act" };   // workshops_core.DEFAULT_WORKSHOP
function SpeakersHead({ ws, save, busy }) {
    const was = ws.speakers_head || HEAD;
    const [f, setF] = useState({ title: was.title || "", text: was.text || "" });
    const dirty = f.title.trim() !== (was.title || "") || f.text.trim() !== (was.text || "");
    return (
        <div className="border border-[#E5E7EB] bg-white p-4 mb-4" data-testid="ws-speakers-head">
            <b className="text-[#002B5C]">Heading above the speakers</b>
            <div className="grid md:grid-cols-[1fr_1.6fr_auto] gap-3 mt-2 items-end">
                <label className="block text-xs text-[#4B5563]">Heading<input className={`${IN} mt-1`} maxLength={80} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} data-testid="ws-speakers-title" /></label>
                <label className="block text-xs text-[#4B5563]">Line below it<input className={`${IN} mt-1`} maxLength={160} value={f.text} onChange={(e) => setF({ ...f, text: e.target.value })} data-testid="ws-speakers-text" /></label>
                <button type="button" className={BTN_P} disabled={busy || !dirty} onClick={() => save({ speakers_head: { title: f.title.trim(), text: f.text.trim() } }, ws.published ? "Saved. It's on the Academy page now." : "Saved.")} data-testid="ws-speakers-head-save">Save</button>
            </div>
            <p className="text-xs text-[#6B7280] mt-2">Leave a line empty to hide it. Customers see this only when at least one speaker is confirmed.</p>
        </div>
    );
}

export function AgendaTab({ wid, onSaved }) {
    const { ws, busy, load, save } = useWorkshopPart(wid, onSaved);
    const [q, setQ] = useState("");
    const [edit, setEdit] = useState(null);
    if (!ws) return <p className="text-sm text-[#4B5563]">Loading…</p>;
    const rows = ws.agenda || [];
    const people = ws.trainers || [];
    const who = (r) => people.find((p) => p.id === r.speaker_id);
    const list = rows.filter((r) => has(q, r.title, r.text, r.speaker, who(r)?.name));
    const put = (n, msg) => save({ agenda: n }, msg);
    const set = (k, v) => setEdit((x) => ({ ...x, [k]: v }));
    const submit = async () => {
        if (!edit.title.trim()) { toast.error("Enter the session's title."); return; }
        if (await put(edit.id ? rows.map((r) => (r.id === edit.id ? edit : r)) : [...rows, edit], edit.id ? "Session saved." : "Session added.")) setEdit(null);
    };
    const toggle = () => {
        const on = !ws.agenda_live;
        if (on && ws.published && !window.confirm("Show the agenda to customers now? It appears on the Academy page straight away.")) return;
        save({ agenda_live: on }, on ? "Customers can see the agenda." : "Agenda hidden.");
    };
    // Sessions without a time keep their place after the timed ones.
    const byTime = () => put([...rows].sort((a, b) => (a.start || "99").localeCompare(b.start || "99")), "Sorted by time.");
    const hiddenInLayout = (ws.layout || []).some((x) => x.key === "agenda" && x.on === false);

    return (
        <div data-testid="ws-agenda">
            <div className={`flex flex-wrap items-center gap-3 border px-4 py-3 mb-4 text-sm ${ws.agenda_live ? "border-[#BBF7D0] bg-[#F0FDF4]" : "border-[#FDE68A] bg-[#FFFBEB]"}`}>
                <span className="mr-auto">{ws.agenda_live ? <><b>Customers can see this agenda</b> on the Academy page.</> : <><b>Draft.</b> Customers don&apos;t see it until you switch it on.</>}</span>
                <button type="button" className={ws.agenda_live ? BTN : BTN_P} disabled={busy || (!ws.agenda_live && !rows.length)} onClick={toggle} data-testid="ws-agenda-live">{ws.agenda_live ? "Hide from customers" : "Show to customers"}</button>
            </div>
            {ws.agenda_live && hiddenInLayout && <p className="text-sm text-[#B45309] mb-3">The Agenda section is switched off in Details → Page layout, so it still isn&apos;t shown.</p>}
            <div className="flex flex-wrap gap-2 mb-4">
                <div className="relative"><Search className="w-4 h-4 absolute left-2.5 top-2.5 text-[#9CA3AF]" aria-hidden="true" /><input className={`${IN} !pl-8 w-[240px]`} placeholder="Search session or speaker" aria-label="Search sessions" value={q} onChange={(e) => setQ(e.target.value)} /></div>
                <button type="button" className={BTN} disabled={busy || rows.length < 2} onClick={byTime}>Sort by time</button>
                <button type="button" className={BTN} onClick={load}>Reload</button>
                <button type="button" className={`${BTN_P} ml-auto`} onClick={() => setEdit({ ...NEW_SESSION })} data-testid="ws-session-add"><Plus className="w-4 h-4" />Add session</button>
            </div>

            {edit && (
                <Panel title={edit.id ? "Edit session" : "New session"} onClose={() => setEdit(null)} onSave={submit} busy={busy} testid="ws-session-form">
                    <div className="grid md:grid-cols-4 gap-3">
                        <L label="Starts"><input type="time" className={IN} value={edit.start} onChange={(e) => set("start", e.target.value)} /></L>
                        <L label="Ends (optional)"><input type="time" className={IN} value={edit.end} onChange={(e) => set("end", e.target.value)} /></L>
                        <L label="Or a time in words, if not fixed" className="md:col-span-2"><input className={IN} value={edit.time} onChange={(e) => set("time", e.target.value)} placeholder="e.g. After dinner" disabled={!!edit.start} maxLength={60} /></L>
                        <L label="Session title *" className="md:col-span-4"><input className={IN} value={edit.title} onChange={(e) => set("title", e.target.value)} maxLength={200} autoFocus /></L>
                        <L label="What it covers (optional)" className="md:col-span-4"><textarea className={IN} rows={2} value={edit.text} onChange={(e) => set("text", e.target.value)} maxLength={500} /></L>
                        <L label="Speaker" className="md:col-span-2"><select className={IN} value={edit.speaker_id} onChange={(e) => set("speaker_id", e.target.value)}>
                            <option value="">None / type a name →</option>{people.map((p) => <option key={p.id} value={p.id}>{p.name}{p.status === "confirmed" ? "" : " (not confirmed: name stays hidden)"}</option>)}</select></L>
                        <L label="Or in words, e.g. “All speakers”" className="md:col-span-2"><input className={IN} value={edit.speaker} disabled={!!edit.speaker_id} onChange={(e) => set("speaker", e.target.value)} maxLength={120} /></L>
                    </div>
                </Panel>
            )}

            {!rows.length ? <p className="text-sm text-[#4B5563] border border-dashed p-6 text-center">No sessions yet. The workshop is on {ws.date}{ws.time_text ? `, ${ws.time_text}` : ""}.</p> : !list.length ? <p className="text-sm text-[#4B5563]">Nothing matches.</p> : (
                <ol className="space-y-2">
                    {list.map((r) => {
                        const p = who(r);
                        return (
                            <li key={r.id || r.title} className="flex flex-wrap items-center gap-3 border border-[#E5E7EB] bg-white p-3" data-testid="ws-session-row">
                                <span className="w-[150px] text-sm font-semibold text-[#3B2F86]">{when(r) || <span className="text-[#B45309] font-normal">No time</span>}</span>
                                <div className="flex-1 min-w-[220px]"><b className="text-[#002B5C]">{r.title}</b>{r.text && <div className="text-xs text-[#4B5563]">{r.text}</div>}
                                    {(p || r.speaker) && <div className="text-xs text-[#6B7280]">{p ? p.name : r.speaker}{p && p.status !== "confirmed" && <span className="text-[#B45309]"> · not confirmed, name hidden</span>}</div>}</div>
                                <div className="flex gap-1">
                                    {!q && <>
                                        <button type="button" className={ICON} disabled={busy || r === rows[0]} onClick={() => put(move(rows, r.id, -1))} aria-label={`Move ${r.title} up`}><ArrowUp className="w-4 h-4" /></button>
                                        <button type="button" className={ICON} disabled={busy || r === rows[rows.length - 1]} onClick={() => put(move(rows, r.id, 1))} aria-label={`Move ${r.title} down`}><ArrowDown className="w-4 h-4" /></button></>}
                                    <button type="button" className={ICON} onClick={() => setEdit({ ...NEW_SESSION, ...r })} aria-label={`Edit ${r.title}`}><Pencil className="w-4 h-4" /></button>
                                    <button type="button" className={`${ICON} text-[#CC0033]`} disabled={busy} onClick={() => window.confirm(`Delete “${r.title}”?${rows.length === 1 && ws.agenda_live ? " It is the last session, so the agenda is hidden too." : ""}`) && put(rows.filter((x) => x.id !== r.id), "Deleted.")} aria-label={`Delete ${r.title}`}><Trash2 className="w-4 h-4" /></button>
                                </div>
                            </li>
                        );
                    })}
                </ol>
            )}
        </div>
    );
}

// ----------------------------------------------------- one attendee, corrected ---
export function AttendeeEditor({ base, booking, index, onDone }) {
    const a = booking.attendees[index];
    const [f, setF] = useState({ name: a.name || "", email: a.email || "", whatsapp: a.whatsapp || "", org: a.org || "" });
    const [swap, setSwap] = useState(false);   // a colleague takes the seat (the terms allow it, free)
    const [busy, setBusy] = useState(false);
    const save = async () => {
        setBusy(true);
        try {
            const r = await api.put(`${base}/bookings/${booking.id}/attendee`, { attendee: index, ...f, replace: swap });
            if (swap) {
                toast.success(r.data.emailed ? `${f.name} has the seat now. Their confirmation is sent.` : `${f.name} has the seat now, but the email didn't go. Use “Resend confirmation”.`);
                onDone(true);
                return;
            }
            toast.success(r.data.new_codes ? "Saved. Their eBook codes were for the old address, so new ones are being made and emailed." : r.data.changed.length ? "Saved. Use “Resend confirmation” if they need the email again." : "Nothing changed.");
            onDone(true);
        } catch (e) { toast.error(formatApiError(e)); } finally { setBusy(false); }
    };
    return (
        <Panel title={swap ? `Give ${a.name}'s seat to a colleague` : `Correct ${a.name}`} onClose={() => onDone(false)} onSave={save} busy={busy} testid="ws-attendee-form">
            {!a.checked_in_at && (
                <label className="flex items-center gap-2 text-sm mb-3 cursor-pointer">
                    <input type="checkbox" checked={swap} data-testid="ws-attendee-swap"
                        onChange={(e) => { setSwap(e.target.checked); setF(e.target.checked ? { name: "", email: "", whatsapp: "", org: a.org || "" } : { name: a.name || "", email: a.email || "", whatsapp: a.whatsapp || "", org: a.org || "" }); }} />
                    A colleague is coming instead
                </label>
            )}
            <div className="grid md:grid-cols-4 gap-3">
                {[["name", "Name (on the certificate)"], ["email", "Email"], ["whatsapp", "WhatsApp"], ["org", "Organisation"]].map(([k, l]) => <L key={k} label={l}><input className={IN} value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} /></L>)}
            </div>
            <p className="text-xs text-[#6B7280] mt-2">State, billing name, GSTIN and price can&apos;t be changed here: they are on a GST invoice already issued.{swap ? " Saving emails the colleague their own confirmation and any eBook code. They are left out of the WhatsApp group and the partner list unless they ask." : ""}</p>
        </Panel>
    );
}
