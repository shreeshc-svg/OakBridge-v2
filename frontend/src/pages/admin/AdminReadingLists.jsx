import React, { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { ArrowUp, ArrowDown, X, ExternalLink, Plus } from "lucide-react";
import { api, formatApiError } from "../../lib/api";
import { useAuth } from "../../context/AuthContext";
import { isSuperadmin } from "../../lib/rbac";

/*
 * Admin → Website → Reading lists (Dec 2026; backend/reading_lists.py).
 * Landing pages per subject / audience at /reading-lists/<slug>. Pick and
 * order the books; on the site, books a reader can buy show first.
 */
const blank = { slug: "", title: "", heading: "", intro: "", book_ids: [], enabled: true, seo_title: "", seo_description: "" };

export default function AdminReadingLists() {
    const { user } = useAuth();
    const [rows, setRows] = useState(null);
    const [books, setBooks] = useState([]);
    const [edit, setEdit] = useState(null);
    const [q, setQ] = useState("");
    const load = () => api.get("/admin/reading-lists").then((r) => setRows(r.data.rows || [])).catch((e) => { toast.error(formatApiError(e)); setRows([]); });
    useEffect(() => {
        load();
        api.get("/books", { params: { limit: 1000 } }).then((r) => setBooks((r.data.books || r.data.items || r.data || []).filter((b) => b.product_type !== "hamper"))).catch(() => {});
    }, []);
    const byId = useMemo(() => Object.fromEntries(books.map((b) => [b.id, b])), [books]);
    const ql = q.trim().toLowerCase();
    const matches = ql.length < 2 ? [] : books.filter((b) => `${b.title} ${b.author} ${b.isbn}`.toLowerCase().includes(ql) && !(edit?.book_ids || []).includes(b.id)).slice(0, 8);
    const save = async () => {
        const slug = (edit.slug || "").trim().toLowerCase();
        try {
            await api.put(`/admin/reading-lists/${encodeURIComponent(slug)}`, { ...edit, slug: undefined });
            toast.success("Saved. The page updates now; Google sees it at the next deploy.");
            setEdit(null); load();
        } catch (e) { toast.error(formatApiError(e)); }
    };
    const del = async (r) => {
        if (!window.confirm(`Delete the “${r.title}” reading list? Its page will stop working. This can't be undone.`)) return;
        try { await api.delete(`/admin/reading-lists/${r.slug}`); toast.success("Deleted."); load(); } catch (e) { toast.error(formatApiError(e)); }
    };
    const move = (i, d) => { const ids = [...edit.book_ids]; const j = i + d; if (j < 0 || j >= ids.length) return; [ids[i], ids[j]] = [ids[j], ids[i]]; setEdit({ ...edit, book_ids: ids }); };
    const isNew = edit && !rows?.some((r) => r.slug === edit.slug && edit._existing);
    const avail = (b) => b && (Number(b.stock) > 0 || b.coming_soon || b.pod);
    return (
        <div className="space-y-6" data-testid="admin-reading-lists">
            <div className="flex flex-wrap items-end justify-between gap-4">
                <div>
                    <div className="overline !text-[10px]">Website</div>
                    <h1 className="font-serif text-3xl text-[#002B5C] mt-1">Reading lists</h1>
                    <p className="text-sm text-[#4B5563] mt-2 max-w-2xl">Landing pages for a subject or audience, at oakbridge.in/reading-lists/… — for Google and for ads. Books a reader can buy show first; sold-out ones last.</p>
                </div>
                {!edit && <button type="button" onClick={() => setEdit({ ...blank })} className="inline-flex items-center gap-2 bg-[#002B5C] text-white px-3 py-2 text-sm"><Plus size={14} /> New list</button>}
            </div>
            {edit ? (
                <div className="bg-white border border-[#E5E7EB] p-5 space-y-4 max-w-4xl">
                    <div className="grid md:grid-cols-2 gap-3">
                        <label className="text-sm">Title (menu and tiles)<input value={edit.title} onChange={(e) => setEdit({ ...edit, title: e.target.value })} className="mt-1 w-full border border-[#E5E7EB] px-3 py-2" placeholder="In-house counsel" /></label>
                        <label className="text-sm">Address<div className="mt-1 flex items-center border border-[#E5E7EB]"><span className="px-2 text-xs text-[#6B7280]">/reading-lists/</span>
                            <input value={edit.slug} disabled={!!edit._existing} onChange={(e) => setEdit({ ...edit, slug: e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, "-") })} className="flex-1 px-2 py-2 disabled:bg-[#F5F7FA]" placeholder="in-house-counsel" /></div></label>
                        <label className="text-sm md:col-span-2">Page heading<input value={edit.heading} onChange={(e) => setEdit({ ...edit, heading: e.target.value })} className="mt-1 w-full border border-[#E5E7EB] px-3 py-2" placeholder="Books for in-house counsel" /></label>
                        <label className="text-sm md:col-span-2">Intro (2–3 lines)<textarea value={edit.intro} onChange={(e) => setEdit({ ...edit, intro: e.target.value })} rows={3} maxLength={600} className="mt-1 w-full border border-[#E5E7EB] px-3 py-2" /></label>
                        <label className="text-sm">Google title (optional)<input value={edit.seo_title} onChange={(e) => setEdit({ ...edit, seo_title: e.target.value })} maxLength={70} className="mt-1 w-full border border-[#E5E7EB] px-3 py-2" /></label>
                        <label className="text-sm">Google description (optional)<input value={edit.seo_description} onChange={(e) => setEdit({ ...edit, seo_description: e.target.value })} maxLength={160} className="mt-1 w-full border border-[#E5E7EB] px-3 py-2" /></label>
                    </div>
                    <div>
                        <div className="text-sm font-semibold text-[#002B5C]">Books ({edit.book_ids.length})</div>
                        <div className="relative mt-2 max-w-lg">
                            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Add a book — search title, author or ISBN" className="w-full border border-[#E5E7EB] px-3 py-2 text-sm" />
                            {matches.length > 0 && (
                                <ul className="absolute z-10 left-0 right-0 bg-white border border-[#E5E7EB] max-h-64 overflow-auto">
                                    {matches.map((b) => <li key={b.id}><button type="button" onClick={() => { setEdit({ ...edit, book_ids: [...edit.book_ids, b.id] }); setQ(""); }} className="w-full text-left px-3 py-2 text-sm hover:bg-[#F5F7FA]">{b.title} <span className="text-xs text-[#6B7280]">— {b.author}</span></button></li>)}
                                </ul>
                            )}
                        </div>
                        <ul className="mt-3 divide-y divide-[#F3F4F6] border border-[#E5E7EB]">
                            {edit.book_ids.map((id, i) => (
                                <li key={id} className="flex items-center gap-2 px-3 py-2 text-sm">
                                    <span className="font-mono text-xs text-[#6B7280] w-5">{i + 1}</span>
                                    <span className="flex-1">{byId[id]?.title || id}</span>
                                    <span className={`text-xs ${avail(byId[id]) ? "text-[#15803D]" : "text-[#CC0033]"}`}>{avail(byId[id]) ? "buyable" : "out of stock — shown last"}</span>
                                    <button type="button" onClick={() => move(i, -1)} aria-label="Up"><ArrowUp size={14} /></button>
                                    <button type="button" onClick={() => move(i, 1)} aria-label="Down"><ArrowDown size={14} /></button>
                                    <button type="button" onClick={() => setEdit({ ...edit, book_ids: edit.book_ids.filter((x) => x !== id) })} aria-label="Remove"><X size={14} /></button>
                                </li>
                            ))}
                        </ul>
                    </div>
                    <label className="inline-flex items-center gap-2 text-sm"><input type="checkbox" checked={edit.enabled} onChange={(e) => setEdit({ ...edit, enabled: e.target.checked })} /> Show on the site</label>
                    <div className="flex gap-2">
                        <button type="button" onClick={save} className="bg-[#002B5C] text-white px-4 py-2 text-sm">{isNew ? "Create list" : "Save"}</button>
                        <button type="button" onClick={() => setEdit(null)} className="text-sm underline">Cancel</button>
                    </div>
                </div>
            ) : !rows ? <p className="text-sm text-[#4B5563]">Loading…</p> : (
                <div className="bg-white border border-[#E5E7EB] divide-y divide-[#F3F4F6]">
                    {rows.map((r) => (
                        <div key={r.slug} className="flex flex-wrap items-center gap-3 p-4" data-testid={`adm-rl-${r.slug}`}>
                            <div className="flex-1 min-w-[220px]">
                                <div className="text-[#002B5C] font-semibold">{r.title} {!r.enabled && <span className="text-[10px] font-mono uppercase border px-1.5 text-[#6B7280]">Off</span>}</div>
                                <div className="text-xs text-[#6B7280]">/reading-lists/{r.slug} · {(r.book_ids || []).length} books</div>
                            </div>
                            <a href={`/reading-lists/${r.slug}`} target="_blank" rel="noopener noreferrer" className="text-xs inline-flex items-center gap-1 underline">View <ExternalLink size={12} /></a>
                            <button type="button" onClick={() => setEdit({ ...blank, ...r, _existing: true })} className="text-xs border border-[#002B5C] px-3 py-1">Edit</button>
                            {isSuperadmin(user?.role) && <button type="button" onClick={() => del(r)} className="text-xs border border-[#CC0033] text-[#CC0033] px-3 py-1">Delete</button>}
                        </div>
                    ))}
                </div>
            )}
        </div>
    );
}
