import React, { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { Upload, RefreshCw, ExternalLink, Trash2, Plus, X, ArrowUp, ArrowDown } from "lucide-react";
import { api, formatApiError, mediaUrl } from "../../lib/api";
import { useAuth } from "../../context/AuthContext";
import { isSuperadmin } from "../../lib/rbac";

/*
 * Admin → Website → Catalogues (Dec 2026; backend/catalogues.py).
 *   List      every catalogue: books, which PDF is live, downloads, on/off
 *   Open one  1. Upload the designer's PDF  -> "What's inside": every tile read
 *                from the PDF and matched to a book (matched / unsure / not on
 *                the website, MRP differences flagged)
 *             2. Books in this catalogue (by section; also changed from Admin
 *                → Books → "Add to catalogue")
 *             3. Rebuild — a new PDF in the same template from the book list;
 *                preview it, then choose which version customers download
 *   Footer    the last-page block (address, the order phone numbers)
 */
const STATUS = {
    matched: ["Matched", "text-[#15803D] border-[#15803D]"],
    unsure: ["Unsure — check", "text-[#B45309] border-[#B45309]"],
    missing: ["Not on the website", "text-[#CC0033] border-[#CC0033]"],
};
const inr = (n) => (n == null ? "—" : `₹${Number(n).toLocaleString("en-IN")}`);
const mb = (n) => (n ? `${(n / 1048576).toFixed(1)} MB` : "");

function Footer() {
    const [f, setF] = useState(null);
    useEffect(() => { api.get("/admin/catalogues/footer").then((r) => setF(r.data)).catch(() => {}); }, []);
    if (!f) return null;
    const save = async () => {
        try { setF((await api.put("/admin/catalogues/footer", { value: f })).data); toast.success("Saved — rebuild a catalogue to use it."); }
        catch (e) { toast.error(formatApiError(e)); }
    };
    const field = (k, label) => <label className="text-sm block">{label}<input value={f[k] || ""} onChange={(e) => setF({ ...f, [k]: e.target.value })} className="mt-1 w-full border border-[#E5E7EB] px-3 py-2" /></label>;
    return (
        <div className="bg-white border border-[#E5E7EB] p-5 space-y-3 max-w-3xl" data-testid="catalogue-footer">
            <div className="font-semibold text-[#002B5C]">Last page of every generated catalogue</div>
            <div className="grid md:grid-cols-2 gap-3">{field("company", "Company")}{field("order_label", "Order line")}{field("address", "Address")}{field("contact_line", "Phone · email · website")}</div>
            <div className="text-sm">Order phone numbers</div>
            {(f.phones || []).map((p, i) => (
                <div key={i} className="flex gap-2">
                    <input value={p.name} onChange={(e) => setF({ ...f, phones: f.phones.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)) })} placeholder="Name" className="border border-[#E5E7EB] px-3 py-2 text-sm flex-1" />
                    <input value={p.phone} onChange={(e) => setF({ ...f, phones: f.phones.map((x, j) => (j === i ? { ...x, phone: e.target.value } : x)) })} placeholder="Phone" className="border border-[#E5E7EB] px-3 py-2 text-sm w-44" />
                    <button type="button" onClick={() => setF({ ...f, phones: f.phones.filter((_, j) => j !== i) })} aria-label="Remove"><X size={14} /></button>
                </div>
            ))}
            <div className="flex gap-2">
                {(f.phones || []).length < 4 && <button type="button" onClick={() => setF({ ...f, phones: [...(f.phones || []), { name: "", phone: "" }] })} className="text-xs border border-[#E5E7EB] px-2 py-1">+ Phone</button>}
                <button type="button" onClick={save} className="bg-[#002B5C] text-white text-sm px-4 py-2">Save</button>
            </div>
        </div>
    );
}

function Detail({ id, onBack, onChanged }) {
    const { user } = useAuth();
    const [c, setC] = useState(null);
    const [busy, setBusy] = useState("");
    const [picks, setPicks] = useState({});
    const [books, setBooks] = useState([]);
    const [q, setQ] = useState("");
    const load = useCallback(() => api.get(`/admin/catalogues/${id}`).then((r) => setC(r.data)).catch((e) => toast.error(formatApiError(e))), [id]);
    useEffect(() => { load(); api.get("/books", { params: { limit: 1000 } }).then((r) => setBooks(r.data.books || r.data.items || r.data || [])).catch(() => {}); }, [load]);
    useEffect(() => {   // follow a background build
        if (c?.build_status !== "building") return undefined;
        const t = setTimeout(load, 4000);
        return () => clearTimeout(t);
    }, [c, load]);
    const byId = useMemo(() => Object.fromEntries(books.map((b) => [b.id, b])), [books]);
    if (!c) return <p className="text-sm text-[#4B5563]">Loading…</p>;
    const secs = c.sections || [];
    const secLabel = (k) => (secs.find((s) => s.key === k)?.label || "Main");
    const act = async (fn, ok) => { setBusy(ok); try { await fn(); toast.success(ok); await load(); onChanged(); } catch (e) { toast.error(formatApiError(e)); } finally { setBusy(""); } };

    const upload = (file) => {
        if (!file) return;
        const fd = new FormData();
        fd.append("file", file);
        act(() => api.post(`/admin/catalogues/${id}/upload`, fd, { headers: { "Content-Type": "multipart/form-data" } }), "Uploaded and read");
    };
    const tiles = c.analysis?.tiles || [];
    const chosen = (t) => picks[t.i] !== undefined ? picks[t.i] : t.book_id;
    const useReading = () => {
        const items = tiles.filter((t) => chosen(t)).map((t) => ({ book_id: chosen(t), section: t.section, note: t.note || "" }));
        if (!window.confirm(`Replace this catalogue's book list with the ${items.length} books from the PDF?`)) return;
        act(() => api.put(`/admin/catalogues/${id}/items`, { items }), "Book list saved from the PDF");
    };
    const saveItems = (items) => act(() => api.put(`/admin/catalogues/${id}/items`, { items: items.map((i) => ({ book_id: i.book_id, section: i.section, note: i.note || "" })) }), "Book list saved");
    const move = (i, d) => { const it = [...c.items]; const j = i + d; if (j < 0 || j >= it.length) return; [it[i], it[j]] = [it[j], it[i]]; saveItems(it); };
    const ql = q.trim().toLowerCase();
    const matches = ql.length < 2 ? [] : books.filter((b) => `${b.title} ${b.author} ${b.isbn}`.toLowerCase().includes(ql) && !c.items.some((i) => i.book_id === b.id)).slice(0, 8);
    const gen = c.generated || {};
    const up = c.uploaded || {};
    return (
        <div className="space-y-6">
            <button type="button" onClick={onBack} className="text-sm underline">← All catalogues</button>
            <div className="flex flex-wrap items-end gap-4">
                <div>
                    <div className="overline !text-[10px]">{c.kind_label}</div>
                    <h2 className="font-serif text-3xl text-[#002B5C]">{c.title} {c.year}</h2>
                    {c.subtitle && <div className="text-sm text-[#4B5563]">{c.subtitle}</div>}
                </div>
                <label className="text-sm inline-flex items-center gap-2">Type
                    <select value={c.kind} onChange={(e) => window.confirm("Change the type? Its sections change too (Law & Tax: LAW / TAX / LAW SCHOOL; others: one grid). Press Re-read afterwards.") && act(() => api.put(`/admin/catalogues/${id}`, { kind: e.target.value }), "Type changed")} className="border border-[#E5E7EB] px-2 py-1">
                        <option value="law_tax">Law &amp; Tax</option><option value="academic">Academic</option><option value="general">Business &amp; General Reading</option>
                    </select>
                </label>
                <label className="ml-auto inline-flex items-center gap-2 text-sm"><input type="checkbox" checked={!!c.enabled} onChange={(e) => act(() => api.put(`/admin/catalogues/${id}`, { enabled: e.target.checked }), e.target.checked ? "Shown on /catalogues" : "Hidden")} /> Show on the site</label>
            </div>

            <div className="grid md:grid-cols-2 gap-4">
                {[["uploaded", "Designer's PDF", up], ["generated", "Generated from the book list", gen]].map(([k, label, f]) => (
                    <div key={k} className={`bg-white border p-4 ${c.live === k ? "border-[#15803D]" : "border-[#E5E7EB]"}`}>
                        <div className="flex items-center gap-2"><b className="text-[#002B5C]">{label}</b>{c.live === k && <span className="text-[10px] font-mono uppercase border border-[#15803D] text-[#15803D] px-1.5">Live</span>}</div>
                        {f.path ? (
                            <div className="text-xs text-[#4B5563] mt-1">{f.pages} pages · {mb(f.size)} · {(f.at || "").slice(0, 10)}{f.version ? ` · v${f.version}` : ""}{f.books ? ` · ${f.books} books` : ""}</div>
                        ) : <div className="text-xs text-[#6B7280] mt-1">{k === "uploaded" ? "Not uploaded yet." : "Not built yet."}</div>}
                        <div className="mt-3 flex flex-wrap gap-2">
                            {f.path && <a href={mediaUrl(`/api/files/${f.path}`)} target="_blank" rel="noopener noreferrer" className="text-xs border border-[#E5E7EB] px-2 py-1 inline-flex items-center gap-1">Preview <ExternalLink size={11} /></a>}
                            {f.path && c.live !== k && <button type="button" onClick={() => window.confirm(`Make the ${label.toLowerCase()} the one customers download?`) && act(() => api.put(`/admin/catalogues/${id}`, { live: k }), "Live version changed")} className="text-xs bg-[#002B5C] text-white px-2 py-1">Make live</button>}
                            {k === "uploaded" && (
                                <label className="text-xs border border-[#002B5C] px-2 py-1 inline-flex items-center gap-1 cursor-pointer"><Upload size={11} /> {f.path ? "Replace PDF" : "Upload PDF"}
                                    <input type="file" accept="application/pdf" className="hidden" onChange={(e) => upload(e.target.files?.[0])} disabled={!!busy} /></label>
                            )}
                            {k === "generated" && (
                                <button type="button" disabled={c.build_status === "building" || !c.items.length} onClick={() => act(() => api.post(`/admin/catalogues/${id}/build`), "Building — refreshes when ready")}
                                    className="text-xs border border-[#002B5C] px-2 py-1 inline-flex items-center gap-1 disabled:opacity-40"><RefreshCw size={11} className={c.build_status === "building" ? "animate-spin" : ""} /> {c.build_status === "building" ? "Building…" : gen.path ? "Rebuild" : "Build"}</button>
                            )}
                        </div>
                        {k === "generated" && c.changed_since_build && gen.path && <div className="mt-2 text-xs text-[#B45309]">Books or details changed since this was built — rebuild to update it.</div>}
                        {k === "generated" && c.build_status === "failed" && <div className="mt-2 text-xs text-[#CC0033]">Build failed: {c.build_error}</div>}
                    </div>
                ))}
            </div>
            {busy && <p className="text-sm text-[#4B5563]">{busy === "Uploaded and read" ? "Uploading and reading the PDF — this can take a minute…" : "Working…"}</p>}

            {tiles.length > 0 && (
                <div className="bg-white border border-[#E5E7EB] p-4" data-testid="catalogue-reading">
                    <div className="flex flex-wrap items-center gap-3">
                        <b className="text-[#002B5C]">What&rsquo;s inside the designer&rsquo;s PDF</b>
                        <span className="text-xs text-[#6B7280]">{tiles.length} books read · {c.analysis.counts.matched} matched · {c.analysis.counts.unsure} to check · {c.analysis.counts.missing} not on the website</span>
                        <button type="button" disabled={!!busy} onClick={() => act(() => api.post(`/admin/catalogues/${id}/reread`), "Read again")} className="ml-auto text-xs border border-[#002B5C] px-3 py-1.5 inline-flex items-center gap-1"><RefreshCw size={11} /> Re-read</button>
                        <button type="button" onClick={useReading} className="bg-[#002B5C] text-white text-xs px-3 py-1.5">Use this as the book list</button>
                    </div>
                    <div className="mt-3 max-h-[560px] overflow-auto divide-y divide-[#F3F4F6]">
                        {tiles.map((t) => {
                            const st = picks[t.i] !== undefined ? (picks[t.i] ? "matched" : "missing") : t.status;
                            const b = byId[chosen(t)];
                            return (
                                <div key={t.i} className="flex items-center gap-3 py-2 text-sm">
                                    {t.thumb ? <img src={mediaUrl(t.thumb)} alt="" className="w-10 h-14 object-cover border border-[#E5E7EB]" loading="lazy" /> : <div className="w-10 h-14 bg-[#F5F7FA]" />}
                                    <div className="w-48 min-w-0">
                                        <div className="truncate">{t.authors || "—"}</div>
                                        <div className="text-xs text-[#6B7280]">{inr(t.price)}{t.note ? ` · ${t.note}` : ""} · p{t.page} · {secLabel(t.section)}</div>
                                    </div>
                                    <span className={`text-[10px] font-mono uppercase border px-1.5 whitespace-nowrap ${STATUS[st][1]}`}>{STATUS[st][0]}</span>
                                    <select value={chosen(t) || ""} onChange={(e) => setPicks({ ...picks, [t.i]: e.target.value || null })} className="flex-1 min-w-0 border border-[#E5E7EB] px-2 py-1 text-xs">
                                        <option value="">— leave out —</option>
                                        {(t.candidates || []).map((cid) => byId[cid] && <option key={cid} value={cid}>{byId[cid].title} — {byId[cid].author} ({inr(byId[cid].original_price || byId[cid].price)})</option>)}
                                        {b && !(t.candidates || []).includes(b.id) && <option value={b.id}>{b.title}</option>}
                                    </select>
                                    {t.price_diff && <span className="text-[11px] text-[#B45309] whitespace-nowrap" title="MRP in the PDF vs the website">PDF {inr(t.price_diff.catalogue)} · site {inr(t.price_diff.website)}</span>}
                                </div>
                            );
                        })}
                    </div>
                </div>
            )}

            <div className="bg-white border border-[#E5E7EB] p-4" data-testid="catalogue-books">
                <div className="flex flex-wrap items-center gap-3">
                    <b className="text-[#002B5C]">Books in this catalogue ({c.items.length})</b>
                    <span className="text-xs text-[#6B7280]">Also added from Admin → Books → “Add to catalogue”. Prices print as MRP.</span>
                </div>
                <div className="relative mt-3 max-w-lg">
                    <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Add a book — search title, author or ISBN" className="w-full border border-[#E5E7EB] px-3 py-2 text-sm" />
                    {matches.length > 0 && (
                        <ul className="absolute z-10 left-0 right-0 bg-white border border-[#E5E7EB] max-h-64 overflow-auto">
                            {matches.map((b) => <li key={b.id}><button type="button" onClick={() => { setQ(""); saveItems([...c.items, { book_id: b.id, section: secs[0]?.key || "all" }]); }} className="w-full text-left px-3 py-2 text-sm hover:bg-[#F5F7FA]">{b.title} <span className="text-xs text-[#6B7280]">— {b.author}</span></button></li>)}
                        </ul>
                    )}
                </div>
                <ul className="mt-3 divide-y divide-[#F3F4F6] max-h-[520px] overflow-auto">
                    {c.items.map((it, i) => (
                        <li key={it.book_id} className="flex items-center gap-2 py-1.5 text-sm">
                            <span className="font-mono text-xs text-[#6B7280] w-7">{i + 1}</span>
                            <span className="flex-1 min-w-0 truncate">{it.book?.title || "(book removed)"} <span className="text-xs text-[#6B7280]">— {it.book?.author}</span></span>
                            <span className="text-xs font-mono">{inr(it.book?.original_price || it.book?.price)}</span>
                            {secs.length > 1 && (
                                <select value={it.section} onChange={(e) => saveItems(c.items.map((x) => (x.book_id === it.book_id ? { ...x, section: e.target.value } : x)))} className="border border-[#E5E7EB] px-1 py-0.5 text-xs">
                                    {secs.map((s) => <option key={s.key} value={s.key}>{s.label || "Main"}</option>)}
                                </select>
                            )}
                            <button type="button" onClick={() => move(i, -1)} aria-label="Up"><ArrowUp size={13} /></button>
                            <button type="button" onClick={() => move(i, 1)} aria-label="Down"><ArrowDown size={13} /></button>
                            <button type="button" onClick={() => saveItems(c.items.filter((x) => x.book_id !== it.book_id))} aria-label="Remove"><X size={13} /></button>
                        </li>
                    ))}
                </ul>
            </div>

            {isSuperadmin(user?.role) && (
                <button type="button" onClick={() => window.confirm(`Delete the ${c.title} catalogue and its PDFs? This can't be undone.`) && act(() => api.delete(`/admin/catalogues/${id}`), "Deleted").then(onBack)}
                    className="text-xs border border-[#CC0033] text-[#CC0033] px-3 py-1.5 inline-flex items-center gap-1"><Trash2 size={12} /> Delete catalogue</button>
            )}
        </div>
    );
}

export default function AdminCatalogues() {
    const [d, setD] = useState(null);
    const [open, setOpen] = useState(null);
    const [tab, setTab] = useState("list");
    const [nw, setNw] = useState(null);
    const load = () => api.get("/admin/catalogues").then((r) => setD(r.data)).catch((e) => { toast.error(formatApiError(e)); setD({ rows: [], kinds: {} }); });
    useEffect(() => { load(); }, []);
    const create = async () => {
        try { const r = await api.post("/admin/catalogues", nw); setNw(null); await load(); setOpen(r.data.id); toast.success("Created — now upload its PDF."); }
        catch (e) { toast.error(formatApiError(e)); }
    };
    if (open) return <div data-testid="admin-catalogues"><Detail id={open} onBack={() => { setOpen(null); load(); }} onChanged={load} /></div>;
    return (
        <div className="space-y-6" data-testid="admin-catalogues">
            <div className="flex flex-wrap items-end justify-between gap-4">
                <div>
                    <div className="overline !text-[10px]">Website</div>
                    <h1 className="font-serif text-3xl text-[#002B5C] mt-1">Catalogues</h1>
                    <p className="text-sm text-[#4B5563] mt-2 max-w-2xl">PDF catalogues customers download from oakbridge.in/catalogues. Upload the designer&rsquo;s PDF to see which books it holds; add books here or from the book form; rebuild to get an up-to-date PDF in the same template.</p>
                </div>
                <button type="button" onClick={() => setNw({ title: "", subtitle: "", year: new Date().getFullYear(), kind: "law_tax" })} className="inline-flex items-center gap-2 bg-[#002B5C] text-white px-3 py-2 text-sm"><Plus size={14} /> New catalogue</button>
            </div>
            <div className="flex gap-2 border-b border-[#E5E7EB]">
                {[["list", "Catalogues"], ["footer", "Last page (address, phones)"]].map(([k, l]) => (
                    <button key={k} type="button" onClick={() => setTab(k)} className={`px-3 py-2 text-sm border-b-2 -mb-px ${tab === k ? "border-[#F59E0B] text-[#002B5C]" : "border-transparent text-[#6B7280]"}`}>{l}</button>
                ))}
            </div>
            {nw && (
                <div className="bg-white border border-[#E5E7EB] p-5 grid md:grid-cols-4 gap-3 items-end max-w-4xl">
                    <label className="text-sm md:col-span-2">Title<input value={nw.title} onChange={(e) => setNw({ ...nw, title: e.target.value })} placeholder="Law & Tax" className="mt-1 w-full border border-[#E5E7EB] px-3 py-2" /></label>
                    <label className="text-sm">Year<input type="number" value={nw.year} onChange={(e) => setNw({ ...nw, year: Number(e.target.value) })} className="mt-1 w-full border border-[#E5E7EB] px-3 py-2" /></label>
                    <label className="text-sm">Type<select value={nw.kind} onChange={(e) => setNw({ ...nw, kind: e.target.value })} className="mt-1 w-full border border-[#E5E7EB] px-2 py-2">{Object.entries(d?.kinds || {}).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
                    <label className="text-sm md:col-span-2">Subtitle (red bar)<input value={nw.subtitle} onChange={(e) => setNw({ ...nw, subtitle: e.target.value })} placeholder="Professional" className="mt-1 w-full border border-[#E5E7EB] px-3 py-2" /></label>
                    <div className="md:col-span-2 flex gap-2"><button type="button" onClick={create} className="bg-[#002B5C] text-white px-4 py-2 text-sm">Create</button><button type="button" onClick={() => setNw(null)} className="text-sm underline">Cancel</button></div>
                </div>
            )}
            {tab === "footer" ? <Footer /> : !d ? <p className="text-sm text-[#4B5563]">Loading…</p> : !d.rows.length ? (
                <p className="bg-white border border-[#E5E7EB] p-5 text-sm text-[#4B5563]">No catalogues yet. Press “New catalogue”, then upload its PDF.</p>
            ) : (
                <div className="bg-white border border-[#E5E7EB] divide-y divide-[#F3F4F6]">
                    {d.rows.map((c) => (
                        <button key={c.id} type="button" onClick={() => setOpen(c.id)} className="w-full text-left flex flex-wrap items-center gap-4 p-4 hover:bg-[#F9FAFB]" data-testid={`adm-cat-${c.slug}`}>
                            <div className="flex-1 min-w-[220px]">
                                <div className="text-[#002B5C] font-semibold">{c.title} {c.year} {!c.enabled && <span className="text-[10px] font-mono uppercase border px-1.5 text-[#6B7280]">Hidden</span>}</div>
                                <div className="text-xs text-[#6B7280]">{c.kind_label}{c.subtitle ? ` · ${c.subtitle}` : ""} · {c.book_count} books · live: {c.live === "generated" ? "generated PDF" : "designer's PDF"} · {c.downloads || 0} downloads</div>
                            </div>
                            {c.changed_since_build && <span className="text-xs text-[#B45309]">changed — rebuild</span>}
                            <span className="text-xs underline">Open →</span>
                        </button>
                    ))}
                </div>
            )}
        </div>
    );
}
