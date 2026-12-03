import React, { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { ArrowDown, ArrowUp, ExternalLink, GripVertical, ImagePlus, Play, Trash2, Youtube } from "lucide-react";
import { api, formatApiError, mediaUrl } from "../../lib/api";
import { useAuth } from "../../context/AuthContext";
import { isSuperadmin } from "../../lib/rbac";

/*
 * Admin → Website → Event highlights (Dec 2026; backend/event_highlights.py).
 * Shown on /events above each event's speakers (Summit, Vidhi Utsav).
 *
 *   Add photos: drop several onto the box (or tap it on a phone and pick from
 *     the gallery). They upload one at a time — one request each, so a slow
 *     phone connection fails one photo, not the batch — and are shrunk and
 *     stripped of location data on the server.
 *   Add a video: paste a YouTube link. Nothing is uploaded; the site plays it
 *     from YouTube.
 *   Arrange: drag the grip (desktop) or the arrows (phone). The order saves
 *     when you drop.
 *   Caption saves when you leave the box; the eye switch hides an item
 *     without deleting it. Delete is super admin only (the API enforces it).
 */
const ytThumb = (id) => `https://i.ytimg.com/vi/${id}/hqdefault.jpg`;
const isImage = (f) => /^image\/(jpeg|png|webp)$/.test(f.type) || /\.(jpe?g|png|webp)$/i.test(f.name);

export default function AdminEventHighlights() {
    const { user } = useAuth();
    const canDelete = isSuperadmin(user?.role);
    const [events, setEvents] = useState([]);
    const [event, setEvent] = useState("law-ai-tech-summit");
    const [rows, setRows] = useState(null);
    const [queue, setQueue] = useState({ done: 0, total: 0 });
    const [over, setOver] = useState(false);
    const [yt, setYt] = useState({ url: "", caption: "" });
    const drag = useRef(null);
    const fileRef = useRef(null);

    const load = useCallback(() => {
        api.get("/admin/event-highlights", { params: { event } })
            .then((r) => { setEvents(r.data.events || []); setRows(r.data.rows || []); })
            .catch((e) => { toast.error(formatApiError(e)); setRows([]); });
    }, [event]);
    useEffect(() => { load(); }, [load]);

    const upload = async (files) => {
        const list = Array.from(files || []);
        const ok = list.filter(isImage);
        if (ok.length < list.length) toast.error(`${list.length - ok.length} file(s) skipped — only JPG, PNG or WebP photos. For videos, paste a YouTube link.`);
        if (!ok.length) return;
        setQueue({ done: 0, total: ok.length });
        let failed = 0;
        for (let i = 0; i < ok.length; i++) {
            const fd = new FormData();
            fd.append("file", ok[i]);
            try {
                const r = await api.post(`/admin/event-highlights/${event}/photos`, fd);
                setRows((rs) => [...(rs || []), r.data.item]);
            } catch (e) {
                failed++;
                toast.error(`${ok[i].name}: ${formatApiError(e)}`);
            }
            setQueue({ done: i + 1, total: ok.length });
        }
        setQueue({ done: 0, total: 0 });
        if (ok.length - failed) toast.success(`${ok.length - failed} photo(s) added — live on the Events page now.`);
    };

    const addVideo = async (e) => {
        e.preventDefault();
        try {
            const r = await api.post(`/admin/event-highlights/${event}/videos`, yt);
            setRows((rs) => [...(rs || []), r.data.item]);
            setYt({ url: "", caption: "" });
            toast.success("Video added — live on the Events page now.");
        } catch (err) { toast.error(formatApiError(err)); }
    };

    const patch = async (id, body) => {
        try {
            await api.patch(`/admin/event-highlights/items/${id}`, body);
            setRows((rs) => rs.map((r) => (r.id === id ? { ...r, ...body } : r)));
            return true;
        } catch (e) { toast.error(formatApiError(e)); return false; }
    };

    const saveOrder = async (next) => {
        const prev = rows;
        setRows(next);
        try { await api.put(`/admin/event-highlights/${event}/order`, { ids: next.map((r) => r.id) }); }
        catch (e) { toast.error(formatApiError(e)); setRows(prev); load(); }
    };
    const move = (from, to) => {
        if (to < 0 || to >= rows.length || from === to) return;
        const next = [...rows];
        const [it] = next.splice(from, 1);
        next.splice(to, 0, it);
        saveOrder(next);
    };

    const del = async (r) => {
        if (!window.confirm(`Delete this ${r.kind}${r.caption ? ` (“${r.caption}”)` : ""}? ${r.kind === "photo" ? "The photo file is removed and" : "It"} can't be brought back.`)) return;
        try {
            await api.delete(`/admin/event-highlights/items/${r.id}`);
            setRows((rs) => rs.filter((x) => x.id !== r.id));
            toast.success("Deleted.");
        } catch (e) { toast.error(formatApiError(e)); }
    };

    const busy = queue.total > 0;
    const live = (rows || []).filter((r) => r.enabled).length;

    return (
        <div className="space-y-6" data-testid="admin-event-highlights">
            <div className="flex flex-wrap items-end justify-between gap-3">
                <div>
                    <h1 className="font-serif text-3xl text-[#002B5C]">Event highlights</h1>
                    <p className="text-sm text-[#4B5563] mt-1">Photos and YouTube videos shown on the Events page. {rows ? `${live} live, ${rows.length - live} hidden.` : ""}</p>
                </div>
                <div className="flex items-center gap-3">
                    {events.length > 1 && (
                        <select value={event} onChange={(e) => setEvent(e.target.value)} className="border border-[#E5E7EB] px-3 py-2 text-sm bg-white">
                            {events.map((ev) => <option key={ev.key} value={ev.key}>{ev.label}</option>)}
                        </select>
                    )}
                    <a href="/events" target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-sm border-b border-[#002B5C] pb-0.5">
                        View on site <ExternalLink size={14} />
                    </a>
                </div>
            </div>

            <div className="grid md:grid-cols-2 gap-4">
                <button
                    type="button"
                    disabled={busy}
                    onClick={() => fileRef.current?.click()}
                    onDragOver={(e) => { if (e.dataTransfer.types.includes("Files")) { e.preventDefault(); setOver(true); } }}
                    onDragLeave={() => setOver(false)}
                    onDrop={(e) => { if (!e.dataTransfer.files?.length) return; e.preventDefault(); setOver(false); upload(e.dataTransfer.files); }}
                    data-testid="highlight-dropzone"
                    className={`min-h-[148px] border-2 border-dashed flex flex-col items-center justify-center gap-2 p-6 text-center transition-colors ${over ? "border-[#CC0033] bg-[#CC0033]/5" : "border-[#CBD5E1] bg-white hover:border-[#002B5C]"}`}
                >
                    <ImagePlus size={28} className="text-[#002B5C]" />
                    {busy ? (
                        <span className="text-sm font-medium">Uploading {queue.done + 1} of {queue.total}…</span>
                    ) : (
                        <>
                            <span className="text-sm font-medium text-[#002B5C]">Drop photos here, or tap to choose</span>
                            <span className="text-xs text-[#6B7280]">Several at once · JPG, PNG or WebP · up to 25 MB each</span>
                        </>
                    )}
                </button>
                <input ref={fileRef} type="file" accept="image/jpeg,image/png,image/webp" multiple hidden onChange={(e) => { upload(e.target.files); e.target.value = ""; }} />

                <form onSubmit={addVideo} className="border border-[#E5E7EB] bg-white p-4 space-y-3">
                    <div className="flex items-center gap-2 text-sm font-medium text-[#002B5C]"><Youtube size={18} className="text-[#CC0033]" /> Add a YouTube video</div>
                    <input
                        required
                        value={yt.url}
                        onChange={(e) => setYt({ ...yt, url: e.target.value })}
                        placeholder="https://youtu.be/… or youtube.com/watch?v=…"
                        className="w-full border border-[#E5E7EB] px-3 py-2 text-sm"
                        data-testid="highlight-yt-url"
                    />
                    <input
                        value={yt.caption}
                        onChange={(e) => setYt({ ...yt, caption: e.target.value })}
                        maxLength={160}
                        placeholder="Caption (optional)"
                        className="w-full border border-[#E5E7EB] px-3 py-2 text-sm"
                    />
                    <button type="submit" className="bg-[#002B5C] text-white text-sm px-4 py-2">Add video</button>
                    <p className="text-xs text-[#6B7280]">The video must be Public or Unlisted on YouTube, with embedding allowed.</p>
                </form>
            </div>

            {rows === null ? (
                <p className="text-sm text-[#6B7280]">Loading…</p>
            ) : rows.length === 0 ? (
                <p className="text-sm text-[#6B7280] border border-dashed border-[#E5E7EB] p-6 text-center">No highlights yet — the section stays hidden on the site until you add one.</p>
            ) : (
                <ul className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4">
                    {rows.map((r, i) => (
                        <li
                            key={r.id}
                            draggable
                            onDragStart={(e) => { drag.current = i; e.dataTransfer.effectAllowed = "move"; }}
                            onDragOver={(e) => { if (drag.current !== null) e.preventDefault(); }}
                            onDrop={(e) => { if (drag.current === null) return; e.preventDefault(); move(drag.current, i); drag.current = null; }}
                            onDragEnd={() => { drag.current = null; }}
                            className={`border bg-white ${r.enabled ? "border-[#E5E7EB]" : "border-dashed border-[#CBD5E1] opacity-60"}`}
                            data-testid="highlight-row"
                        >
                            <div className="relative aspect-[4/3] bg-[#F5F7FA]">
                                <img src={r.kind === "video" ? ytThumb(r.youtube_id) : mediaUrl(r.thumb)} alt="" loading="lazy" className="absolute inset-0 w-full h-full object-cover" />
                                {r.kind === "video" && (
                                    <a href={`https://www.youtube.com/watch?v=${r.youtube_id}`} target="_blank" rel="noopener noreferrer" className="absolute inset-0 flex items-center justify-center" aria-label="Open on YouTube">
                                        <span className="w-11 h-11 rounded-full bg-[#CC0033] text-white flex items-center justify-center"><Play size={18} fill="currentColor" /></span>
                                    </a>
                                )}
                                <span className="absolute top-2 left-2 bg-white/90 text-[11px] font-mono px-1.5 py-0.5">#{i + 1} · {r.kind}</span>
                                <span className="absolute top-2 right-2 bg-white/90 p-1 cursor-grab hidden md:block" title="Drag to reorder"><GripVertical size={16} /></span>
                            </div>
                            <div className="p-3 space-y-2">
                                <input
                                    defaultValue={r.caption || ""}
                                    maxLength={160}
                                    placeholder="Caption"
                                    onBlur={(e) => { const v = e.target.value.trim(); if (v !== (r.caption || "")) patch(r.id, { caption: v }); }}
                                    className="w-full border border-[#E5E7EB] px-2 py-1.5 text-sm"
                                />
                                <div className="flex items-center justify-between gap-2">
                                    <label className="inline-flex items-center gap-2 text-sm cursor-pointer">
                                        <input type="checkbox" checked={!!r.enabled} onChange={(e) => patch(r.id, { enabled: e.target.checked })} />
                                        {r.enabled ? "Live" : "Hidden"}
                                    </label>
                                    <div className="flex items-center gap-1">
                                        <button type="button" onClick={() => move(i, i - 1)} disabled={i === 0} aria-label="Move earlier" className="p-2 disabled:opacity-30"><ArrowUp size={16} /></button>
                                        <button type="button" onClick={() => move(i, i + 1)} disabled={i === rows.length - 1} aria-label="Move later" className="p-2 disabled:opacity-30"><ArrowDown size={16} /></button>
                                        {canDelete && (
                                            <button type="button" onClick={() => del(r)} aria-label="Delete" className="p-2 text-[#CC0033]"><Trash2 size={16} /></button>
                                        )}
                                    </div>
                                </div>
                            </div>
                        </li>
                    ))}
                </ul>
            )}
        </div>
    );
}
