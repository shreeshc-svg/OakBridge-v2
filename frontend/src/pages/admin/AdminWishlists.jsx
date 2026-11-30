import React, { useEffect, useState } from "react";
import { toast } from "sonner";
import { Heart, Bell, Download } from "lucide-react";
import { api, formatApiError } from "../../lib/api";

/*
 * Admin → Marketing → Wishlists (Dec 2026; backend/wishlist.py).
 * Demand before a reprint: how many readers saved each book, and how many
 * asked to be told about its next edition. Guests' hearts stay in their own
 * browsers, so "saved" counts signed-in readers; alert signups include guests.
 */
export default function AdminWishlists() {
    const [sum, setSum] = useState(null);
    const [people, setPeople] = useState(null);
    const [tab, setTab] = useState("books");
    const [q, setQ] = useState("");
    useEffect(() => {
        api.get("/admin/marketing/wishlists/summary").then((r) => setSum(r.data)).catch((e) => { toast.error(formatApiError(e)); setSum({ rows: [] }); });
        api.get("/admin/marketing/wishlists/people").then((r) => setPeople(r.data.rows || [])).catch(() => setPeople([]));
    }, []);
    const exportCsv = async () => {
        try {
            const r = await api.get("/admin/marketing/wishlists/export.csv", { responseType: "blob" });
            const a = document.createElement("a");
            a.href = URL.createObjectURL(r.data);
            a.download = "wishlists.csv";
            a.click();
            URL.revokeObjectURL(a.href);
        } catch (e) { toast.error(formatApiError(e)); }
    };
    const ql = q.trim().toLowerCase();
    const rows = (people || []).filter((r) => !ql || `${r.name} ${r.email} ${r.title}`.toLowerCase().includes(ql));
    return (
        <div className="space-y-6" data-testid="admin-wishlists">
            <div className="flex flex-wrap items-end justify-between gap-4">
                <div>
                    <div className="overline !text-[10px]">Marketing</div>
                    <h1 className="font-serif text-3xl text-[#002B5C] mt-1">Wishlists</h1>
                    <p className="text-sm text-[#4B5563] mt-2 max-w-2xl">
                        Books readers saved (<Heart size={12} className="inline" /> heart) and asked to hear about when a new edition is out
                        (<Bell size={12} className="inline" />). Guests&rsquo; hearts stay in their own browser — they appear here only if they left an email for an alert.
                    </p>
                </div>
                <button type="button" onClick={exportCsv} className="inline-flex items-center gap-2 border border-[#002B5C] px-3 py-2 text-sm"><Download size={14} /> Export CSV</button>
            </div>
            {sum && (
                <div className="grid grid-cols-2 md:grid-cols-3 gap-3 max-w-2xl">
                    <div className="bg-white border border-[#E5E7EB] p-4"><div className="text-xs text-[#6B7280]">Readers with a saved book</div><div className="font-serif text-2xl text-[#002B5C]">{sum.people_saving || 0}</div></div>
                    <div className="bg-white border border-[#E5E7EB] p-4"><div className="text-xs text-[#6B7280]">New-edition alert signups</div><div className="font-serif text-2xl text-[#002B5C]">{sum.alert_signups || 0}</div></div>
                    <div className="bg-white border border-[#E5E7EB] p-4"><div className="text-xs text-[#6B7280]">Books wished for</div><div className="font-serif text-2xl text-[#002B5C]">{(sum.rows || []).length}</div></div>
                </div>
            )}
            <div className="flex gap-2 border-b border-[#E5E7EB]">
                {[["books", "Most-wished books"], ["people", "People"], ["editions", "New editions"]].map(([k, l]) => (
                    <button key={k} type="button" onClick={() => setTab(k)} className={`px-3 py-2 text-sm border-b-2 -mb-px ${tab === k ? "border-[#F59E0B] text-[#002B5C]" : "border-transparent text-[#6B7280]"}`}>{l}</button>
                ))}
            </div>
            {tab === "editions" ? <NewEditions /> : tab === "books" ? (
                !sum ? <p className="text-sm text-[#4B5563]">Loading…</p> : !sum.rows.length ? <p className="text-sm text-[#4B5563]">No saved books yet.</p> : (
                    <table className="w-full text-sm bg-white border border-[#E5E7EB]" data-testid="wish-books">
                        <thead><tr className="text-left text-xs text-[#6B7280] border-b border-[#E5E7EB]"><th className="p-2">Book</th><th className="p-2 text-right">Saved</th><th className="p-2 text-right">Alert signups</th><th className="p-2 text-right">On shelf</th></tr></thead>
                        <tbody>{sum.rows.map((r) => (
                            <tr key={r.book_id} className="border-t border-[#F3F4F6]">
                                <td className="p-2 text-[#002B5C]">{r.title}{r.binding ? <span className="text-xs text-[#6B7280]"> · {r.binding}</span> : null}</td>
                                <td className="p-2 text-right font-mono">{r.saved}</td>
                                <td className="p-2 text-right font-mono">{r.alerts}</td>
                                <td className={`p-2 text-right font-mono ${Number(r.stock) > 0 ? "" : "text-[#CC0033]"}`}>{r.stock ?? "—"}</td>
                            </tr>
                        ))}</tbody>
                    </table>
                )
            ) : (
                <div className="space-y-3">
                    <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search name, email or book" className="border border-[#E5E7EB] px-3 py-2 text-sm w-full max-w-md" />
                    {!people ? <p className="text-sm text-[#4B5563]">Loading…</p> : !rows.length ? <p className="text-sm text-[#4B5563]">Nobody yet.</p> : (
                        <table className="w-full text-sm bg-white border border-[#E5E7EB]" data-testid="wish-people">
                            <thead><tr className="text-left text-xs text-[#6B7280] border-b border-[#E5E7EB]"><th className="p-2">Who</th><th className="p-2">Book</th><th className="p-2">What</th><th className="p-2">When</th></tr></thead>
                            <tbody>{rows.map((r, i) => (
                                <tr key={i} className="border-t border-[#F3F4F6]">
                                    <td className="p-2"><div className="text-[#002B5C]">{r.name || "—"}</div><div className="text-xs text-[#6B7280]">{r.email}</div></td>
                                    <td className="p-2">{r.title}</td>
                                    <td className="p-2 text-xs">{r.kind === "saved" ? <span className="inline-flex items-center gap-1"><Heart size={12} /> Saved</span> : <span className={`inline-flex items-center gap-1 ${r.status === "active" ? "text-[#15803D]" : "text-[#6B7280]"}`}><Bell size={12} /> New-edition alert{r.status !== "active" ? " (cancelled)" : ""}</span>}</td>
                                    <td className="p-2 text-xs font-mono">{(r.at || "").slice(0, 10)}</td>
                                </tr>
                            ))}</tbody>
                        </table>
                    )}
                </div>
            )}
        </div>
    );
}

/*
 * New editions: link a new edition to the one it replaces, then send the
 * one-time alert to everyone who asked (backend/wishlist.py). Nothing is sent
 * until you press Send, and only when the new edition can be bought.
 */
function NewEditions() {
    const [d, setD] = useState(null);
    const load = () => api.get("/admin/marketing/wishlists/editions").then((r) => setD(r.data)).catch((e) => toast.error(formatApiError(e)));
    useEffect(() => { load(); }, []);
    const link = async (new_id, old_id) => { try { await api.put("/admin/marketing/wishlists/editions", { new_id, old_id }); toast.success(old_id ? "Linked." : "Unlinked."); load(); } catch (e) { toast.error(formatApiError(e)); } };
    const send = async (l) => {
        if (!window.confirm(`Email ${l.waiting} ${l.waiting === 1 ? "person" : "people"} that “${l.new_title}” is out? Each gets one email, once.`)) return;
        try { const r = await api.post(`/admin/marketing/wishlists/editions/${l.new_id}/send`); toast.success(`Sent ${r.data.sent}${r.data.failed ? ` · ${r.data.failed} failed (will retry next time)` : ""}.`); load(); }
        catch (e) { toast.error(formatApiError(e)); }
    };
    if (!d) return <p className="text-sm text-[#4B5563]">Loading…</p>;
    return (
        <div className="space-y-5">
            <p className="text-sm text-[#4B5563] max-w-3xl">Link each new edition to the one it replaces. People who asked to hear about the old edition get one email when you press <b>Send alerts</b> — only once the new edition can be bought.</p>
            {d.links.length > 0 && (
                <table className="w-full text-sm bg-white border border-[#E5E7EB]" data-testid="edition-links">
                    <thead><tr className="text-left text-xs text-[#6B7280] border-b border-[#E5E7EB]"><th className="p-2">New edition</th><th className="p-2">Replaces</th><th className="p-2 text-right">Waiting</th><th className="p-2"></th></tr></thead>
                    <tbody>{d.links.map((l) => (
                        <tr key={l.new_id} className="border-t border-[#F3F4F6]">
                            <td className="p-2 text-[#002B5C]">{l.new_title}{!l.buyable && <span className="ml-2 text-xs text-[#CC0033]">not on sale yet</span>}</td>
                            <td className="p-2">{l.old_title}</td>
                            <td className="p-2 text-right font-mono">{l.waiting}</td>
                            <td className="p-2 text-right whitespace-nowrap">
                                {l.waiting > 0 && l.buyable && <button type="button" onClick={() => send(l)} className="bg-[#CC0033] text-white text-xs px-3 py-1 mr-2">Send alerts</button>}
                                {l.sent_at && <span className="text-xs text-[#6B7280] mr-2">last sent {l.sent_at.slice(0, 10)}</span>}
                                <button type="button" onClick={() => link(l.new_id, "")} className="text-xs underline">Unlink</button>
                            </td>
                        </tr>
                    ))}</tbody>
                </table>
            )}
            <div>
                <div className="text-sm font-semibold text-[#002B5C]">Suggested links</div>
                <p className="text-xs text-[#6B7280]">Same title and author once edition marks are removed. Check before linking.</p>
                {!d.suggestions.length ? <p className="text-sm text-[#4B5563] mt-2">No suggestions.</p> : (
                    <ul className="mt-2 bg-white border border-[#E5E7EB] divide-y divide-[#F3F4F6]">
                        {d.suggestions.map((s) => (
                            <li key={`${s.new_id}-${s.old_id}`} className="flex flex-wrap items-center gap-3 p-3 text-sm">
                                <span className="flex-1"><b className="text-[#002B5C]">{s.new_title}</b> <span className="text-[#6B7280]">replaces</span> {s.old_title} <span className="text-xs text-[#6B7280]">({s.why})</span></span>
                                <button type="button" onClick={() => link(s.new_id, s.old_id)} className="text-xs border border-[#002B5C] px-3 py-1">Link</button>
                            </li>
                        ))}
                    </ul>
                )}
            </div>
        </div>
    );
}
