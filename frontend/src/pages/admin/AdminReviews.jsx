import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Star, EyeOff, Eye, Trash2, MessageSquare, Quote, Plus } from "lucide-react";
import { api, formatApiError } from "../../lib/api";
import { useAuth } from "../../context/AuthContext";
import { isSuperadmin } from "../../lib/rbac";

/*
 * Admin → Catalogue → Reviews (Dec 2026; backend/reviews_admin.py).
 *   Reviews       hide / show (kept on record), public reply, delete (super admin)
 *   Summary       rating per book, how many books have none, requests sent
 *   Endorsements  quotes from named people shown on the book page — typed from
 *                 a real source, or a quotation found word for word in the
 *                 book's own description, confirmed here. Never invented.
 */
const Stars = ({ n }) => (
    <span className="inline-flex text-[#F59E0B]">{[1, 2, 3, 4, 5].map((i) => <Star key={i} size={12} fill={i <= n ? "#F59E0B" : "none"} strokeWidth={1.5} />)}</span>
);

function ReviewsList() {
    const { user } = useAuth();
    const [f, setF] = useState({ q: "", rating: 0, hidden: "" });
    const [rows, setRows] = useState(null);
    const [reply, setReply] = useState({});
    const load = useCallback(() => {
        api.get("/admin/book-reviews", { params: f }).then((r) => setRows(r.data.rows || [])).catch((e) => { toast.error(formatApiError(e)); setRows([]); });
    }, [f]);
    useEffect(() => { load(); }, [load]);
    const act = async (fn, ok) => { try { await fn(); toast.success(ok); load(); } catch (e) { toast.error(formatApiError(e)); } };
    const hide = (r) => {
        const note = r.hidden ? "" : window.prompt("Why hide this review? (kept with the record — e.g. spam, personal details, abusive)") ;
        if (!r.hidden && note === null) return;
        act(() => api.post(`/admin/book-reviews/${r.id}/hide`, { hidden: !r.hidden, note }), r.hidden ? "Review is visible again" : "Review hidden");
    };
    const del = (r) => {
        if (!window.confirm(`Permanently delete this ${r.rating}★ review by ${r.user_name}? This can't be undone — hiding keeps it on record.`)) return;
        act(() => api.delete(`/admin/book-reviews/${r.id}`), "Review deleted");
    };
    return (
        <div className="space-y-4">
            <div className="flex flex-wrap gap-2 items-center">
                <input value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} placeholder="Search book, reviewer, email or text" className="border border-[#E5E7EB] px-3 py-2 text-sm flex-1 min-w-[220px]" />
                <select value={f.rating} onChange={(e) => setF({ ...f, rating: Number(e.target.value) })} className="border border-[#E5E7EB] px-2 py-2 text-sm">
                    <option value={0}>All ratings</option>{[5, 4, 3, 2, 1].map((n) => <option key={n} value={n}>{n} stars</option>)}
                </select>
                <select value={f.hidden} onChange={(e) => setF({ ...f, hidden: e.target.value })} className="border border-[#E5E7EB] px-2 py-2 text-sm">
                    <option value="">Visible and hidden</option><option value="no">Visible only</option><option value="yes">Hidden only</option>
                </select>
            </div>
            {!rows ? <p className="text-sm text-[#4B5563]">Loading…</p> : !rows.length ? (
                <p className="bg-white border border-[#E5E7EB] p-5 text-sm text-[#4B5563]">No reviews yet. They appear here as soon as a buyer posts one.</p>
            ) : rows.map((r) => (
                <div key={r.id} className={`bg-white border border-[#E5E7EB] p-4 ${r.hidden ? "opacity-60" : ""}`} data-testid={`adm-review-${r.id}`}>
                    <div className="flex flex-wrap items-center gap-3 text-sm">
                        <Stars n={r.rating} />
                        <b className="text-[#002B5C]">{r.title}</b>
                        <span className="text-xs text-[#6B7280]">on {r.book_title}</span>
                        {r.hidden && <span className="text-[10px] font-mono uppercase border border-[#CC0033] text-[#CC0033] px-1.5">Hidden{r.hidden_note ? ` — ${r.hidden_note}` : ""}</span>}
                        <span className="ml-auto text-xs font-mono text-[#6B7280]">{(r.created_at || "").slice(0, 10)}</span>
                    </div>
                    <p className="text-sm text-[#4B5563] mt-2">{r.comment}</p>
                    <p className="text-xs text-[#6B7280] mt-1">— {r.user_name} · {r.email} · verified purchase</p>
                    {r.reply && <div className="mt-2 border-l-2 border-[#002B5C] pl-3 text-sm text-[#002B5C]"><b>Oakbridge replied:</b> {r.reply.text}</div>}
                    <div className="mt-3 flex flex-wrap gap-2 items-center">
                        <button type="button" onClick={() => hide(r)} className="text-xs border border-[#E5E7EB] px-2 py-1 inline-flex items-center gap-1">{r.hidden ? <><Eye size={12} /> Show</> : <><EyeOff size={12} /> Hide</>}</button>
                        <button type="button" onClick={() => setReply({ ...reply, [r.id]: reply[r.id] ?? (r.reply?.text || "") })} className="text-xs border border-[#E5E7EB] px-2 py-1 inline-flex items-center gap-1"><MessageSquare size={12} /> {r.reply ? "Edit reply" : "Reply"}</button>
                        {isSuperadmin(user?.role) && <button type="button" onClick={() => del(r)} className="text-xs border border-[#CC0033] text-[#CC0033] px-2 py-1 inline-flex items-center gap-1"><Trash2 size={12} /> Delete</button>}
                    </div>
                    {reply[r.id] !== undefined && (
                        <div className="mt-2 flex gap-2">
                            <textarea value={reply[r.id]} onChange={(e) => setReply({ ...reply, [r.id]: e.target.value })} rows={2} maxLength={1000} placeholder="Shown publicly under the review, as “Oakbridge replied”. Leave empty to remove." className="flex-1 border border-[#E5E7EB] p-2 text-sm" />
                            <div className="flex flex-col gap-1">
                                <button type="button" onClick={() => act(() => api.put(`/admin/book-reviews/${r.id}/reply`, { text: reply[r.id] }), "Reply saved").then(() => { const n = { ...reply }; delete n[r.id]; setReply(n); })} className="bg-[#002B5C] text-white text-xs px-3 py-1.5">Save</button>
                                <button type="button" onClick={() => { const n = { ...reply }; delete n[r.id]; setReply(n); }} className="text-xs underline">Cancel</button>
                            </div>
                        </div>
                    )}
                </div>
            ))}
        </div>
    );
}

function Summary() {
    const [d, setD] = useState(null);
    useEffect(() => { api.get("/admin/book-reviews/summary").then((r) => setD(r.data)).catch((e) => toast.error(formatApiError(e))); }, []);
    if (!d) return <p className="text-sm text-[#4B5563]">Loading…</p>;
    const card = (l, v) => <div className="bg-white border border-[#E5E7EB] p-4"><div className="text-xs text-[#6B7280]">{l}</div><div className="font-serif text-2xl text-[#002B5C]">{v}</div></div>;
    return (
        <div className="space-y-4">
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                {card("Reviews (visible + hidden)", d.total)}{card("Books with a review", `${d.books_reviewed} of ${d.books_listed}`)}
                {card("Hidden", d.hidden)}{card("Review requests sent", d.review_requests_sent)}
            </div>
            {d.rows.length > 0 && (
                <table className="w-full text-sm bg-white border border-[#E5E7EB]">
                    <thead><tr className="text-left text-xs text-[#6B7280] border-b border-[#E5E7EB]"><th className="p-2">Book</th><th className="p-2">Rating</th><th className="p-2 text-right">Reviews</th></tr></thead>
                    <tbody>{d.rows.map((r) => <tr key={r.book_id} className="border-t border-[#F3F4F6]"><td className="p-2">{r.title}</td><td className="p-2"><Stars n={Math.round(r.avg)} /> <span className="text-xs font-mono">{r.avg}</span></td><td className="p-2 text-right font-mono">{r.n}</td></tr>)}</tbody>
                </table>
            )}
        </div>
    );
}

function Endorsements() {
    const [rows, setRows] = useState(null);
    const [edit, setEdit] = useState({});
    const load = () => api.get("/admin/book-reviews/endorsements").then((r) => setRows(r.data.rows || [])).catch((e) => { toast.error(formatApiError(e)); setRows([]); });
    useEffect(() => { load(); }, []);
    const save = async (bookId, items) => {
        try { await api.put(`/admin/book-reviews/endorsements/${bookId}`, { items }); toast.success("Saved — shown on the book page."); const n = { ...edit }; delete n[bookId]; setEdit(n); load(); }
        catch (e) { toast.error(formatApiError(e)); }
    };
    const [pick, setPick] = useState("");
    const [all, setAll] = useState([]);
    useEffect(() => { api.get("/books", { params: { limit: 1000 } }).then((r) => setAll((r.data.books || r.data.items || r.data || []).filter((b) => b.product_type !== "hamper"))).catch(() => {}); }, []);
    const addBook = () => {
        const b = all.find((x) => x.id === pick);
        if (!b || (rows || []).some((r) => r.book_id === b.id)) return;
        setRows([{ book_id: b.id, title: b.title, endorsements: [], suggestions: [] }, ...(rows || [])]);
        setEdit({ ...edit, [b.id]: [{ quote: "", name: "", role: "" }] });
    };
    if (!rows) return <p className="text-sm text-[#4B5563]">Loading…</p>;
    return (
        <div className="space-y-4">
            <p className="text-sm text-[#4B5563] max-w-3xl">
                Quotes from named people, shown near the top of the book page. Type them from a real source (a foreword, a letter, a published review),
                or use a <b>suggestion</b> — a quotation found word for word in the book&rsquo;s own description — after checking who said it. Up to 5 per book.
            </p>
            <div className="flex gap-2">
                <select value={pick} onChange={(e) => setPick(e.target.value)} className="border border-[#E5E7EB] px-2 py-2 text-sm flex-1 max-w-md">
                    <option value="">Add endorsements to a book…</option>{all.map((b) => <option key={b.id} value={b.id}>{b.title}</option>)}
                </select>
                <button type="button" onClick={addBook} className="border border-[#002B5C] px-3 py-2 text-sm inline-flex items-center gap-1"><Plus size={14} /> Add</button>
            </div>
            {rows.map((r) => {
                const items = edit[r.book_id];
                return (
                    <div key={r.book_id} className="bg-white border border-[#E5E7EB] p-4" data-testid={`endorse-${r.book_id}`}>
                        <div className="flex items-center gap-3"><b className="text-[#002B5C]">{r.title}</b>
                            {!items && <button type="button" onClick={() => setEdit({ ...edit, [r.book_id]: r.endorsements.length ? r.endorsements.map((e) => ({ ...e })) : [{ quote: "", name: "", role: "" }] })} className="ml-auto text-xs border border-[#E5E7EB] px-2 py-1">Edit</button>}
                        </div>
                        {!items ? (
                            <>
                                {r.endorsements.map((e, i) => <blockquote key={i} className="mt-2 text-sm border-l-2 border-[#F59E0B] pl-3"><Quote size={12} className="inline mr-1" />{e.quote} <span className="text-xs text-[#6B7280]">— {e.name}{e.role ? `, ${e.role}` : ""}</span></blockquote>)}
                                {r.suggestions.length > 0 && (
                                    <div className="mt-3 bg-[#FFFBEB] border border-[#F59E0B] p-3 text-sm space-y-2">
                                        <div className="text-xs font-semibold text-[#B45309]">Found in this book&rsquo;s description — check who said it before using</div>
                                        {r.suggestions.map((s, i) => (
                                            <div key={i} className="flex gap-2 items-start">
                                                <div className="flex-1">“{s.quote}”{s.name ? <span className="text-xs text-[#6B7280]"> — {s.name}</span> : <span className="text-xs text-[#CC0033]"> — no name given; add it</span>}</div>
                                                <button type="button" onClick={() => setEdit({ ...edit, [r.book_id]: [...r.endorsements.map((e) => ({ ...e })), { ...s }] })} className="text-xs border border-[#B45309] text-[#B45309] px-2 py-1 whitespace-nowrap">Use</button>
                                            </div>
                                        ))}
                                    </div>
                                )}
                            </>
                        ) : (
                            <div className="mt-3 space-y-3">
                                {items.map((e, i) => (
                                    <div key={i} className="grid gap-2 md:grid-cols-[1fr_200px_200px_auto] items-start">
                                        <textarea value={e.quote} rows={2} maxLength={400} onChange={(ev) => setEdit({ ...edit, [r.book_id]: items.map((x, j) => j === i ? { ...x, quote: ev.target.value } : x) })} placeholder="The quote, exactly as said or written" className="border border-[#E5E7EB] p-2 text-sm" />
                                        <input value={e.name} maxLength={80} onChange={(ev) => setEdit({ ...edit, [r.book_id]: items.map((x, j) => j === i ? { ...x, name: ev.target.value } : x) })} placeholder="Name (e.g. Justice S Vaidyanathan)" className="border border-[#E5E7EB] p-2 text-sm" />
                                        <input value={e.role} maxLength={120} onChange={(ev) => setEdit({ ...edit, [r.book_id]: items.map((x, j) => j === i ? { ...x, role: ev.target.value } : x) })} placeholder="Role (optional)" className="border border-[#E5E7EB] p-2 text-sm" />
                                        <button type="button" onClick={() => setEdit({ ...edit, [r.book_id]: items.filter((_, j) => j !== i) })} className="text-xs underline text-[#CC0033] py-2">Remove</button>
                                    </div>
                                ))}
                                <div className="flex gap-2">
                                    {items.length < 5 && <button type="button" onClick={() => setEdit({ ...edit, [r.book_id]: [...items, { quote: "", name: "", role: "" }] })} className="text-xs border border-[#E5E7EB] px-2 py-1">+ Another</button>}
                                    <button type="button" onClick={() => save(r.book_id, items.filter((x) => x.quote.trim() || x.name.trim()))} className="bg-[#002B5C] text-white text-xs px-3 py-1.5">Save</button>
                                    <button type="button" onClick={() => { const n = { ...edit }; delete n[r.book_id]; setEdit(n); }} className="text-xs underline">Cancel</button>
                                </div>
                            </div>
                        )}
                    </div>
                );
            })}
        </div>
    );
}

/*
 * Added reviews (Dec 2026; backend/customer_feedback.py added_router): reviews
 * the store received elsewhere — e.g. its own Amazon listings — typed in by the
 * team. On the site they show WITHOUT the reviewer's name: "Verified reader"
 * with a "Verified purchase" badge when the original was a verified purchase,
 * "Reader" when it wasn't; 4–5★ only, on that book's page and the homepage
 * Reader feedback. "Where from" is kept here for the team, not shown.
 */
const BLANK_ADDED = { book_id: "", rating: 5, text: "", verified_purchase: true, reviewed_on: "", source: "Amazon.in" };

function AddedReviews() {
    const { user } = useAuth();
    const [rows, setRows] = useState(null);
    const [books, setBooks] = useState([]);
    const [f, setF] = useState(BLANK_ADDED);
    const [busy, setBusy] = useState(false);
    const load = useCallback(() => {
        api.get("/admin/book-reviews/added").then((r) => setRows(r.data.rows || [])).catch((e) => { toast.error(formatApiError(e)); setRows([]); });
    }, []);
    useEffect(() => { load(); }, [load]);
    useEffect(() => {
        api.get("/books", { params: { limit: 1000 } })
            .then((r) => setBooks((r.data.books || r.data.items || r.data || []).filter((b) => b.product_type !== "hamper")))
            .catch(() => {});
    }, []);
    const add = async (e) => {
        e.preventDefault();
        setBusy(true);
        try {
            await api.post("/admin/book-reviews/added", { ...f, rating: Number(f.rating) });
            toast.success("Added — shown on the book page and the homepage (4–5★ only).");
            setF({ ...BLANK_ADDED, book_id: f.book_id, source: f.source });
            load();
        } catch (err) { toast.error(formatApiError(err)); } finally { setBusy(false); }
    };
    const toggle = async (r) => {
        try {
            await api.put(`/admin/book-reviews/added/${r.id}`, { book_id: r.book_id, rating: r.rating, text: r.text, verified_purchase: r.verified_purchase,
                reviewed_on: r.reviewed_on, enabled: !r.enabled });
            toast.success(r.enabled ? "Hidden from the site." : "Shown on the site again.");
            load();
        } catch (err) { toast.error(formatApiError(err)); }
    };
    const del = async (r) => {
        if (!window.confirm("Delete this added review permanently? Hiding keeps it on record.")) return;
        try { await api.delete(`/admin/book-reviews/added/${r.id}`); toast.success("Deleted."); load(); } catch (err) { toast.error(formatApiError(err)); }
    };
    const box = "border border-[#E5E7EB] bg-white px-3 py-2 text-sm outline-none focus:border-[#002B5C]";
    return (
        <div className="space-y-4" data-testid="added-reviews">
            <p className="text-sm text-[#4B5563] max-w-3xl">
                Reviews you received elsewhere (e.g. on your Amazon listings). On the site they appear without the reviewer&rsquo;s name —
                <b> &ldquo;Verified reader · Verified purchase&rdquo;</b> when the original was a verified purchase, <b>&ldquo;Reader&rdquo;</b> when it wasn&rsquo;t —
                on that book&rsquo;s page and in the homepage Reader feedback. 4–5★ only. Type the words exactly as written.
            </p>
            <form onSubmit={add} className="bg-white border border-[#E5E7EB] p-4 grid gap-3 md:grid-cols-[2fr_auto_auto]">
                <select value={f.book_id} onChange={(e) => setF({ ...f, book_id: e.target.value })} className={box} required aria-label="Book">
                    <option value="">Book…</option>{books.map((b) => <option key={b.id} value={b.id}>{b.title}</option>)}
                </select>
                <select value={f.rating} onChange={(e) => setF({ ...f, rating: e.target.value })} className={box} aria-label="Stars">
                    {[5, 4, 3, 2, 1].map((n) => <option key={n} value={n}>{n}★</option>)}
                </select>
                <input type="date" value={f.reviewed_on} onChange={(e) => setF({ ...f, reviewed_on: e.target.value })} className={box} required aria-label="Reviewed on" />
                <textarea value={f.text} onChange={(e) => setF({ ...f, text: e.target.value })} rows={3} maxLength={1200} required
                    placeholder="The review, word for word" className={`${box} md:col-span-3`} />
                <label className="flex items-center gap-2 text-sm text-[#374151]">
                    <input type="checkbox" checked={f.verified_purchase} onChange={(e) => setF({ ...f, verified_purchase: e.target.checked })} />
                    Marked &ldquo;Verified Purchase&rdquo; where it was written
                </label>
                <input value={f.source} onChange={(e) => setF({ ...f, source: e.target.value })} placeholder="Where from (for your records)" className={box} aria-label="Where from" />
                <button type="submit" disabled={busy} className="bg-[#002B5C] text-white px-4 py-2 text-sm disabled:opacity-50 inline-flex items-center gap-1 justify-center"><Plus size={14} /> Add review</button>
            </form>
            {!rows ? <p className="text-sm text-[#4B5563]">Loading…</p> : rows.length === 0 ? <p className="text-sm text-[#6B7280]">None added yet.</p> : (
                <ul className="bg-white border border-[#E5E7EB] divide-y divide-[#E5E7EB]">
                    {rows.map((r) => (
                        <li key={r.id} className={`px-4 py-3 ${r.enabled ? "" : "opacity-50"}`}>
                            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
                                <Stars n={r.rating} />
                                <b className="text-[#002B5C]">{r.book_title}</b>
                                <span className="text-xs text-[#6B7280]">{r.reviewed_on}{r.verified_purchase ? " · verified purchase" : " · not verified"}{r.source ? ` · from ${r.source}` : ""}{r.rating < 4 ? " · not shown (under 4★)" : ""}</span>
                                <span className="ml-auto flex gap-2">
                                    <button type="button" onClick={() => toggle(r)} className="text-xs border border-[#E5E7EB] px-2 py-1 inline-flex items-center gap-1">
                                        {r.enabled ? <><EyeOff size={12} /> Hide</> : <><Eye size={12} /> Show</>}
                                    </button>
                                    {isSuperadmin(user?.role) && (
                                        <button type="button" onClick={() => del(r)} className="text-xs border border-[#F3B4C0] text-[#CC0033] px-2 py-1 inline-flex items-center gap-1"><Trash2 size={12} /> Delete</button>
                                    )}
                                </span>
                            </div>
                            <p className="mt-1 text-sm text-[#374151]">{r.text}</p>
                        </li>
                    ))}
                </ul>
            )}
        </div>
    );
}

export default function AdminReviews() {
    const [tab, setTab] = useState("reviews");
    return (
        <div className="space-y-5" data-testid="admin-reviews">
            <div>
                <div className="overline !text-[10px]">Catalogue</div>
                <h1 className="font-serif text-3xl text-[#002B5C] mt-1">Reviews</h1>
                <p className="text-sm text-[#4B5563] mt-2 max-w-3xl">Every review is from a verified buyer. Hiding takes it off the site and out of the star rating but keeps it on record; only a super admin can delete.</p>
            </div>
            <div className="flex gap-2 border-b border-[#E5E7EB]">
                {[["reviews", "Reviews"], ["summary", "Summary"], ["endorsements", "Endorsements"], ["added", "Added reviews"]].map(([k, l]) => (
                    <button key={k} type="button" onClick={() => setTab(k)} className={`px-3 py-2 text-sm border-b-2 -mb-px ${tab === k ? "border-[#F59E0B] text-[#002B5C]" : "border-transparent text-[#6B7280]"}`}>{l}</button>
                ))}
            </div>
            {tab === "reviews" ? <ReviewsList /> : tab === "summary" ? <Summary /> : tab === "added" ? <AddedReviews /> : <Endorsements />}
        </div>
    );
}
