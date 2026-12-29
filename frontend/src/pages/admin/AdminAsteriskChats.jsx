import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { useSearchParams } from "react-router-dom";
import { ArrowLeft, ArrowRight, Link2Off, ThumbsDown, ThumbsUp, Trash2, Mail, StickyNote } from "lucide-react";
import { api, formatApiError } from "../../lib/api";
import { useAuth } from "../../context/AuthContext";
import { canDelete } from "../../lib/rbac";
import { labelFor, readGo } from "../../lib/chatRoutes";
import AsteriskInsights from "../../components/admin/AsteriskInsights";
import AsteriskLearning from "../../components/admin/AsteriskLearning";

/*
 * Admin → Inbox → Asterisk chats (Dec 2026; backend/chat_log.py).
 *
 * Every conversation customers have with Asterisk — contact details already
 * masked, kept one year, linked to the customer's account when they were
 * signed in. Only super admins and people granted "Asterisk chats" see this
 * screen (the server checks; opening a linked chat is audited).
 *
 * Use it to improve Asterisk: the filters pull out the answers that didn't
 * help — refused, sent the customer to email, thumbs-down, or errors.
 */
const FLAGS = [["", "All"], ["thumbs_down", "👎 Not helpful"], ["sent_to_email", "Sent to email"], ["refused", "Refused"], ["harsh", "Harsh words"],
    ["error", "Errors"], ["orders", "About orders"]];
const FLAG_LABEL = { thumbs_down: "👎", sent_to_email: "sent to email", refused: "refused", error: "error", harsh: "harsh words" };
// Team status on a chat (chat_log.py STATUSES; "new" = never set).
const STATUS = [["", "Any status"], ["new", "New"], ["follow_up", "Needs follow-up"], ["reviewed", "Reviewed"]];
const STATUS_LABEL = { new: "New", follow_up: "Needs follow-up", reviewed: "Reviewed" };
const STATUS_CLS = { new: "bg-[#F1F5F9] text-[#475569]", follow_up: "bg-[#FEF3C7] text-[#92400E]", reviewed: "bg-[#DCFCE7] text-[#166534]" };

/*
 * Permanent deletes of several chats (super admins only — the server checks):
 * the server counts first (dry run), and the admin types DELETE to confirm,
 * the same as deleting a staff account.
 */
async function confirmBulk(body, what) {
    const { data } = await api.post("/admin/asterisk-chats/bulk-delete", { ...body, dry_run: true });
    if (!data.count) { toast.message("Nothing to delete."); return null; }
    const typed = window.prompt(`Permanently delete ${data.count} chat${data.count === 1 ? "" : "s"} (${what})? This can't be undone.\n\nType DELETE to confirm.`);
    if (typed !== "DELETE") return null;
    const r = await api.post("/admin/asterisk-chats/bulk-delete", body);
    toast.success(`Deleted ${r.data.deleted} chat${r.data.deleted === 1 ? "" : "s"}.`);
    return r.data.deleted;
}

const when = (s) => (s ? new Date(s).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "—");

export default function AdminAsteriskChats() {
    const { user } = useAuth();
    const [stats, setStats] = useState(null);
    const [flag, setFlag] = useState("");
    const [status, setStatus] = useState("");
    const [picked, setPicked] = useState(() => new Set());
    const [olderDays, setOlderDays] = useState("90");
    const mayDelete = canDelete(user);   // super admins (and the legacy admin role)
    const [q, setQ] = useState("");
    const [page, setPage] = useState(1);
    const [d, setD] = useState(null);
    const [open, setOpen] = useState(null);
    // chats | insights (chat_insights.py) — in the URL, so /admin/asterisk-chats?tab=insights
    // can be bookmarked and the back button returns to the same tab.
    const [params, setParams] = useSearchParams();
    const tab = ["insights", "learning"].includes(params.get("tab")) ? params.get("tab") : "chats";
    const setTab = (k) => setParams(k === "chats" ? {} : { tab: k }, { replace: true });
    useEffect(() => { api.get("/admin/asterisk-chats/stats", { params: { days: 30 } }).then((r) => setStats(r.data)).catch(() => {}); }, []);
    const load = useCallback(() => {
        api.get("/admin/asterisk-chats", { params: { flag: flag || undefined, status: status || undefined, q: q.trim() || undefined, page } })
            .then((r) => { setD(r.data); setPicked(new Set()); }).catch((e) => { toast.error(formatApiError(e)); setD({ rows: [], total: 0, per: 30 }); });
    }, [flag, status, q, page]);
    const bulk = async (body, what) => {
        try { if (await confirmBulk(body, what) != null) load(); } catch (e) { toast.error(formatApiError(e)); }
    };
    const delOne = async (r) => {
        if (!window.confirm(`Delete this chat permanently?\n\n“${(r.first_q || "").slice(0, 80)}”\n\nThis can't be undone.`)) return;
        try { await api.delete(`/admin/asterisk-chats/${r.id}`); toast.success("Deleted."); load(); } catch (e) { toast.error(formatApiError(e)); }
    };
    useEffect(() => { const t = setTimeout(load, 250); return () => clearTimeout(t); }, [load]);
    const back = useCallback(() => setOpen(null), []);

    if (open) return <Conversation id={open} onBack={back} mayDelete={mayDelete} onDeleted={() => { setOpen(null); load(); }} />;
    const pages = d ? Math.max(1, Math.ceil(d.total / (d.per || 30))) : 1;
    return (
        <div className="space-y-6" data-testid="admin-asterisk-chats">
            <div>
                <div className="font-mono text-[10px] uppercase tracking-widest text-[#B45309]">✳ Our in-house AI agent</div>
                <h1 className="font-serif text-3xl text-[#002B5C] mt-1">Asterisk AI</h1>
                <p className="text-sm text-[#4B5563] mt-1">What customers ask Asterisk, and where it helps or fails them. Contact details are masked; conversations are deleted automatically one year after the last message.</p>
            </div>
            <div className="flex gap-1 border-b border-[#E5E7EB]">
                {[["chats", "Conversations"], ["insights", "Insights"], ["learning", "Learning"]].map(([k, l]) => (
                    <button key={k} type="button" onClick={() => setTab(k)} data-testid={`asterisk-tab-${k}`}
                        className={`px-4 py-2 text-sm border-b-2 -mb-px ${tab === k ? "border-[#002B5C] text-[#002B5C] font-medium" : "border-transparent text-[#6B7280]"}`}>{l}</button>
                ))}
            </div>
            {tab === "insights" ? <AsteriskInsights onOpen={setOpen} /> : tab === "learning" ? <AsteriskLearning onOpen={setOpen} mayDelete={mayDelete} /> : <>
            {stats && (
                <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                    {[["Conversations (30 days)", stats.conversations], ["Answered in chat", stats.answered_in_chat_pct == null ? "—" : `${stats.answered_in_chat_pct}%`],
                        ["About orders", stats.about_orders], ["👍 / 👎", `${stats.thumbs_up} / ${stats.thumbs_down}`]].map(([l, v]) => (
                        <div key={l} className="bg-white border border-[#E5E7EB] p-4">
                            <div className="text-xs text-[#6B7280]">{l}</div>
                            <div className="text-2xl text-[#002B5C] mt-1">{v}</div>
                        </div>
                    ))}
                </div>
            )}
            {stats?.top_questions?.length > 0 && (
                <details className="bg-white border border-[#E5E7EB] p-4">
                    <summary className="cursor-pointer text-sm font-medium text-[#002B5C]">Most asked (first question, last 30 days)</summary>
                    <ol className="mt-2 text-sm text-[#374151] list-decimal pl-5 space-y-0.5">
                        {stats.top_questions.map((t) => <li key={t.question}>{t.question} <span className="text-[#6B7280]">× {t.count}</span></li>)}
                    </ol>
                    <p className="text-xs text-[#6B7280] mt-2">Sent to email: {stats.sent_to_email} · refused: {stats.refused} · errors: {stats.errors} · signed in: {stats.signed_in}</p>
                </details>
            )}
            <div className="flex flex-wrap items-center gap-2">
                {FLAGS.map(([k, l]) => (
                    <button key={k || "all"} type="button" onClick={() => { setFlag(k); setPage(1); }}
                        className={`px-3 py-1.5 text-sm border ${flag === k ? "bg-[#002B5C] text-white border-[#002B5C]" : "bg-white border-[#E5E7EB] text-[#002B5C]"}`}>{l}</button>
                ))}
                <select value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }} aria-label="Status"
                    className="border border-[#E5E7EB] bg-white px-2 py-1.5 text-sm text-[#002B5C]">
                    {STATUS.map(([k, l]) => <option key={k || "any"} value={k}>{l}</option>)}
                </select>
                <input value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} placeholder="Search questions, answers or order numbers"
                    className="ml-auto border border-[#E5E7EB] bg-white px-3 py-2 text-sm w-full sm:w-80" />
            </div>
            {mayDelete && d && d.total > 0 && (
                <div className="flex flex-wrap items-center gap-2 text-sm" data-testid="asterisk-bulk-bar">
                    <button type="button" disabled={!picked.size} onClick={() => bulk({ ids: [...picked] }, "the ticked ones")}
                        className="inline-flex items-center gap-1.5 border border-[#CC0033] text-[#CC0033] px-3 py-1.5 disabled:opacity-40">
                        <Trash2 size={14} /> Delete selected ({picked.size})
                    </button>
                    <button type="button" onClick={() => bulk({ all_shown: true, q: q.trim(), flag, status }, "everything this filter shows")}
                        className="border border-[#CC0033] text-[#CC0033] px-3 py-1.5">Delete all shown ({d.total})</button>
                    <span className="inline-flex items-center gap-1.5">
                        <button type="button" onClick={() => bulk({ older_than_days: Number(olderDays) }, `last message over ${olderDays} days ago`)}
                            className="border border-[#CC0033] text-[#CC0033] px-3 py-1.5">Delete older than</button>
                        <select value={olderDays} onChange={(e) => setOlderDays(e.target.value)} aria-label="Older than" className="border border-[#E5E7EB] bg-white px-2 py-1.5">
                            {["30", "90", "180", "365"].map((n) => <option key={n} value={n}>{n} days</option>)}
                        </select>
                    </span>
                    <span className="text-xs text-[#6B7280]">Super admins only · permanent · you'll see the count and type DELETE first.</span>
                </div>
            )}
            {!d ? <p className="text-sm text-[#6B7280]">Loading…</p> : d.rows.length === 0 ? (
                <p className="text-sm text-[#6B7280] border border-dashed border-[#E5E7EB] bg-white p-6 text-center">No conversations here yet.</p>
            ) : (
                <ul className="bg-white border border-[#E5E7EB] divide-y divide-[#E5E7EB]">
                    {mayDelete && (
                        <li className="px-4 py-2 bg-[#F8FAFC] text-xs text-[#4B5563]">
                            <label className="inline-flex items-center gap-2">
                                <input type="checkbox" checked={d.rows.length > 0 && d.rows.every((r) => picked.has(r.id))}
                                    onChange={(e) => setPicked(e.target.checked ? new Set(d.rows.map((r) => r.id)) : new Set())} />
                                Select all on this page
                            </label>
                        </li>
                    )}
                    {d.rows.map((r) => (
                        <li key={r.id} className="flex items-stretch">
                            {mayDelete && (
                                <label className="flex items-center pl-4" aria-label="Select chat">
                                    <input type="checkbox" checked={picked.has(r.id)}
                                        onChange={() => setPicked((p) => { const n = new Set(p); if (n.has(r.id)) n.delete(r.id); else n.add(r.id); return n; })} />
                                </label>
                            )}
                            <button type="button" onClick={() => setOpen(r.id)} className="flex-1 min-w-0 text-left px-4 py-3 hover:bg-[#F8FAFC]">
                                <div className="flex items-baseline justify-between gap-3">
                                    <span className="text-sm text-[#002B5C] truncate">{r.first_q || "—"}</span>
                                    <span className="text-xs text-[#6B7280] whitespace-nowrap">{when(r.last_at)}</span>
                                </div>
                                <div className="text-xs text-[#6B7280] mt-0.5 flex flex-wrap gap-x-3">
                                    <span>{r.customer ? `${r.customer.name || r.customer.email}` : "Guest"}</span>
                                    <span>{r.n} message{r.n === 1 ? "" : "s"}</span>
                                    {r.orders.length > 0 && <span>{r.orders.join(", ")}</span>}
                                    {r.source && <span>from {r.source}</span>}
                                    {r.flags.map((f) => <span key={f} className="text-[#A61B1B]">{FLAG_LABEL[f] || f}</span>)}
                                    <span className={`px-1.5 rounded ${STATUS_CLS[r.status] || STATUS_CLS.new}`}>{STATUS_LABEL[r.status] || "New"}</span>
                                    {r.notes > 0 && <span className="inline-flex items-center gap-0.5"><StickyNote size={11} />{r.notes}</span>}
                                </div>
                            </button>
                            {mayDelete && (
                                <button type="button" onClick={() => delOne(r)} aria-label="Delete this chat" title="Delete this chat"
                                    className="px-3 text-[#9CA3AF] hover:text-[#CC0033]"><Trash2 size={15} /></button>
                            )}
                        </li>
                    ))}
                </ul>
            )}
            {pages > 1 && (
                <div className="flex items-center gap-3 text-sm">
                    <button type="button" className="border px-3 py-1 disabled:opacity-40" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>
                    <span>Page {page} of {pages}</span>
                    <button type="button" className="border px-3 py-1 disabled:opacity-40" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</button>
                </div>
            )}
            </>}
        </div>
    );
}

/*
 * An answer as the customer saw it. Asterisk's [[go:/path]] directive was a
 * "Go to …" button in the chat, not text — showing it raw here read like a
 * broken link (Dec 2026). A path the widget can't open is flagged in red:
 * that one really was a dead end for the customer.
 */
function Answer({ a, warn }) {
    const { text, go, broken } = readGo(a);
    return (
        <div className={`max-w-[80%] bg-white border px-3 py-2 text-sm whitespace-pre-line ${warn || broken ? "border-[#F3B4B4]" : "border-[#E5E7EB]"}`}>
            {text}
            {go && (broken ? (
                <div className="mt-2 inline-flex items-center gap-1.5 text-xs text-[#CC0033] border border-[#F3B4B4] px-2 py-1" title="The chat could not open this, so the customer got no button">
                    <Link2Off size={12} aria-hidden="true" /> Broken link: <span className="font-mono">{go}</span>
                </div>
            ) : (
                <a href={go} target="_blank" rel="noopener noreferrer" className="mt-2 inline-flex items-center gap-1.5 text-xs bg-[#002B5C] text-white px-2.5 py-1"
                    title={`The customer saw a button to ${go}`}>
                    Go to {labelFor(go)} <ArrowRight size={12} aria-hidden="true" />
                </a>
            ))}
        </div>
    );
}

function Conversation({ id, onBack, mayDelete, onDeleted }) {
    const [c, setC] = useState(null);
    const [note, setNote] = useState("");
    const [mailTo, setMailTo] = useState("");
    const [busy, setBusy] = useState("");
    useEffect(() => { api.get(`/admin/asterisk-chats/${id}`).then((r) => setC(r.data)).catch((e) => { toast.error(formatApiError(e)); onBack(); }); }, [id, onBack]);
    if (!c) return <p className="text-sm text-[#6B7280]">Loading…</p>;
    const run = async (key, fn) => { setBusy(key); try { await fn(); } catch (e) { toast.error(formatApiError(e)); } finally { setBusy(""); } };
    const setStatus = (st) => run("status", async () => {
        await api.patch(`/admin/asterisk-chats/${id}/status`, { status: st });
        setC((cur) => ({ ...cur, status: st === "new" ? "" : st }));
        toast.success(`Marked ${STATUS_LABEL[st].toLowerCase()}.`);
    });
    const addNote = (e) => { e.preventDefault(); run("note", async () => {
        const r = await api.post(`/admin/asterisk-chats/${id}/notes`, { text: note });
        setC((cur) => ({ ...cur, notes: [...(cur.notes || []), r.data.note] }));
        setNote("");
    }); };
    const mail = (e) => { e.preventDefault(); run("mail", async () => {
        await api.post(`/admin/asterisk-chats/${id}/email`, { to: mailTo.trim() });
        toast.success(`Sent to ${mailTo.trim()}.`);
        setMailTo("");
    }); };
    const cur = c.status || "new";
    const erase = async () => {
        if (!window.confirm("Delete this conversation permanently (e.g. on the customer's request)? This can't be undone.")) return;
        try { await api.delete(`/admin/asterisk-chats/${id}`); toast.success("Deleted."); onDeleted(); } catch (e) { toast.error(formatApiError(e)); }
    };
    return (
        <div className="space-y-4" data-testid="asterisk-conversation">
            <button type="button" onClick={onBack} className="inline-flex items-center gap-1 text-sm underline"><ArrowLeft size={14} />All chats</button>
            <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                    <h2 className="font-serif text-2xl text-[#002B5C]">{c.customer ? (c.customer.name || c.customer.email) : "Guest"}</h2>
                    <p className="text-xs text-[#6B7280]">
                        {c.customer?.email && `${c.customer.email} · `}Started {when(c.started_at)} · last message {when(c.last_at)}
                        {(c.orders || []).length > 0 && ` · orders ${c.orders.join(", ")}`}{c.source && ` · from ${c.source}`}
                    </p>
                </div>
                {mayDelete && <button type="button" onClick={erase} className="inline-flex items-center gap-1 text-sm text-[#CC0033] border border-[#F3B4C0] px-3 py-1.5"><Trash2 size={14} />Delete</button>}
            </div>
            {/* Team tools (any Asterisk AI access): status, notes, email the transcript.
                The conversation itself is never edited — it's the record of what was said. */}
            <div className="bg-white border border-[#E5E7EB] p-4 space-y-3" data-testid="asterisk-manage">
                <div className="flex flex-wrap items-center gap-2 text-sm">
                    <span className="text-[#4B5563]">Status:</span>
                    {["new", "follow_up", "reviewed"].map((k) => (
                        <button key={k} type="button" disabled={busy === "status"} onClick={() => setStatus(k)}
                            className={`px-2.5 py-1 border ${cur === k ? "border-[#002B5C] bg-[#002B5C] text-white" : "border-[#E5E7EB] text-[#002B5C]"}`}>{STATUS_LABEL[k]}</button>
                    ))}
                </div>
                <div>
                    <div className="text-sm text-[#4B5563] flex items-center gap-1"><StickyNote size={14} /> Team notes</div>
                    {(c.notes || []).length > 0 && (
                        <ul className="mt-1 space-y-1 text-sm">
                            {c.notes.map((n, i) => (
                                <li key={i} className="border-l-2 border-[#F59E0B] pl-2">{n.text} <span className="text-[11px] text-[#6B7280]">— {n.by_name || n.by}, {when(n.at)}</span></li>
                            ))}
                        </ul>
                    )}
                    <form onSubmit={addNote} className="mt-2 flex gap-2">
                        <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} placeholder="Add a note for the team"
                            className="flex-1 border border-[#E5E7EB] px-3 py-1.5 text-sm" />
                        <button type="submit" disabled={busy === "note" || note.trim().length < 2} className="border border-[#002B5C] text-[#002B5C] px-3 py-1.5 text-sm disabled:opacity-40">Add note</button>
                    </form>
                </div>
                <form onSubmit={mail} className="flex flex-wrap gap-2 items-center">
                    <span className="text-sm text-[#4B5563] flex items-center gap-1"><Mail size={14} /> Email this chat to</span>
                    <input type="email" value={mailTo} onChange={(e) => setMailTo(e.target.value)} placeholder="colleague@oakbridge.in" required
                        className="flex-1 min-w-[200px] border border-[#E5E7EB] px-3 py-1.5 text-sm" />
                    <button type="submit" disabled={busy === "mail"} className="bg-[#002B5C] text-white px-3 py-1.5 text-sm disabled:opacity-50">{busy === "mail" ? "Sending…" : "Send"}</button>
                    <span className="w-full text-[11px] text-[#6B7280]">The transcript (contact details masked) and team notes. Sending is recorded in the audit log.</span>
                </form>
            </div>
            <ol className="space-y-3">
                {(c.turns || []).map((t, i) => (
                    <li key={i} className="space-y-1.5">
                        <div className="flex justify-end"><div className="max-w-[80%] bg-[#002B5C] text-white px-3 py-2 text-sm whitespace-pre-line">{t.q}</div></div>
                        <div className="flex justify-start"><Answer a={t.a} warn={(t.flags || []).length || t.vote === "down"} /></div>
                        <div className="text-[11px] text-[#6B7280] flex gap-2 items-center">
                            {when(t.at)}
                            {t.vote === "up" && <ThumbsUp size={12} className="text-[#16A34A]" />}
                            {t.vote === "down" && <ThumbsDown size={12} className="text-[#CC0033]" />}
                            {(t.flags || []).map((f) => <span key={f} className="text-[#A61B1B]">{FLAG_LABEL[f] || f}</span>)}
                        </div>
                    </li>
                ))}
            </ol>
        </div>
    );
}
