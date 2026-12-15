import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Link2Off, Lightbulb, RefreshCw } from "lucide-react";
import { api, formatApiError } from "../../lib/api";

/*
 * Admin → Inbox → Asterisk chats → Insights (Dec 2026; backend/chat_insights.py).
 *
 * Where Asterisk fails customers and what to fix. Every number here is
 * COUNTED on the server: link health from the answers themselves, outcomes
 * from per-conversation labels the AI picks from fixed lists. The AI's own
 * words appear only as the one-line "gap" and the suggestions — both marked
 * as AI.
 */
const pct = (v) => (v == null ? "—" : `${v}%`);
const when = (s) => (s ? new Date(s).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "—");

function Kpi({ label, value, hint, tone }) {
    const c = tone === "bad" ? "text-[#CC0033]" : tone === "good" ? "text-[#15803D]" : "text-[#002B5C]";
    return (
        <div className="bg-white border border-[#E5E7EB] p-4">
            <div className="text-xs text-[#6B7280]">{label}</div>
            <div className={`text-2xl mt-1 ${c}`}>{value}</div>
            {hint && <div className="text-[11px] text-[#6B7280] mt-0.5">{hint}</div>}
        </div>
    );
}

export default function AsteriskInsights({ onOpen }) {
    const [days, setDays] = useState(30);
    const [d, setD] = useState(null);
    const [busy, setBusy] = useState(false);
    const load = useCallback(() => {
        api.get("/admin/asterisk-chats/insights/summary", { params: { days } })
            .then((r) => setD(r.data)).catch((e) => toast.error(formatApiError(e)));
    }, [days]);
    useEffect(() => { load(); }, [load]);
    const run = async () => {
        setBusy(true);
        try {
            await api.post("/admin/asterisk-chats/insights/run");
            toast.success("Analysing new conversations — refresh in a minute or two.");
        } catch (e) {
            toast.error(formatApiError(e));
        } finally {
            setBusy(false);
        }
    };
    if (!d) return <p className="text-sm text-[#6B7280]">Loading…</p>;
    const sug = d.suggestions?.items || [];
    return (
        <div className="space-y-6" data-testid="asterisk-insights">
            <div className="flex flex-wrap items-center gap-2">
                {[7, 30, 90].map((n) => (
                    <button key={n} type="button" onClick={() => setDays(n)}
                        className={`px-3 py-1.5 text-sm border ${days === n ? "bg-[#002B5C] text-white border-[#002B5C]" : "bg-white border-[#E5E7EB] text-[#002B5C]"}`}>
                        Last {n} days
                    </button>
                ))}
                <button type="button" onClick={run} disabled={busy} data-testid="asterisk-insights-run"
                    className="ml-auto inline-flex items-center gap-1.5 border border-[#002B5C] text-[#002B5C] px-3 py-1.5 text-sm disabled:opacity-50">
                    <RefreshCw size={14} className={busy ? "animate-spin" : ""} aria-hidden="true" /> Analyse new chats now
                </button>
            </div>
            <p className="text-xs text-[#6B7280] -mt-3">
                {d.labelled} of {d.conversations} conversations analysed ({pct(d.labelled_pct)}). New ones are analysed once a day, after they've been quiet for 30 minutes.
                {d.last_run?.at && ` Last run ${when(d.last_run.at)}.`}
            </p>

            <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                <Kpi label="Resolved in chat" value={pct(d.resolved_pct)} tone={d.resolved_pct != null && d.resolved_pct < 60 ? "bad" : "good"}
                    hint={`partly ${pct(d.partly_pct)} · not resolved ${pct(d.not_resolved_pct)}`} />
                <Kpi label="Broken links given" value={d.broken_links} tone={d.broken_links ? "bad" : "good"} hint={`of ${d.links} links (${pct(d.broken_pct)})`} />
                <Kpi label="👍 / 👎" value={`${d.thumbs_up} / ${d.thumbs_down}`} hint={`${d.messages} answers`} />
                <Kpi label="Sent to email / refused / errors" value={`${d.sent_to_email} / ${d.refused} / ${d.errors}`} hint="counted from the answers" />
            </div>

            <section className="bg-white border border-[#E5E7EB]">
                <h2 className="px-4 pt-4 font-serif text-xl text-[#002B5C]">Where Asterisk is failing</h2>
                <p className="px-4 text-xs text-[#6B7280]">By topic, worst first. Topic and outcome are picked by AI from fixed lists; the counts are exact.</p>
                {d.topics.length === 0 ? <p className="p-4 text-sm text-[#6B7280]">Nothing analysed yet — press “Analyse new chats now”.</p> : (
                    <div className="overflow-x-auto">
                        <table className="w-full text-sm mt-3">
                            <thead className="bg-[#F5F7FA] text-[11px] uppercase tracking-wider text-[#4B5563]">
                                <tr><th className="text-left px-4 py-2">Topic</th><th className="text-right px-3 py-2">Chats</th><th className="text-right px-3 py-2">Resolved</th>
                                    <th className="text-right px-3 py-2">Partly</th><th className="text-right px-3 py-2">Not resolved</th><th className="text-left px-4 py-2">Main reason</th></tr>
                            </thead>
                            <tbody>
                                {d.topics.map((t) => (
                                    <tr key={t.topic} className="border-t border-[#E5E7EB]">
                                        <td className="px-4 py-2 text-[#002B5C]">{t.label}</td>
                                        <td className="px-3 py-2 text-right">{t.conversations}</td>
                                        <td className={`px-3 py-2 text-right ${t.resolved_pct < 60 ? "text-[#CC0033]" : "text-[#15803D]"}`}>{pct(t.resolved_pct)}</td>
                                        <td className="px-3 py-2 text-right">{t.partly}</td>
                                        <td className="px-3 py-2 text-right">{t.not_resolved}</td>
                                        <td className="px-4 py-2 text-[#4B5563]">{t.top_reason || "—"}</td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                )}
            </section>

            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                <section className="bg-white border border-[#E5E7EB] p-4">
                    <h2 className="font-serif text-xl text-[#002B5C] flex items-center gap-2"><Lightbulb size={18} aria-hidden="true" /> What to improve</h2>
                    <p className="text-xs text-[#6B7280]">AI suggestions from the {d.suggestions?.based_on ?? 0} not-fully-resolved chats of the last {d.suggestions?.days ?? 30} days{d.suggestions?.at ? `, ${when(d.suggestions.at)}` : ""}. Check before acting.</p>
                    {sug.length === 0 ? <p className="mt-3 text-sm text-[#6B7280]">No suggestions yet.</p> : (
                        <ol className="mt-3 space-y-3 list-decimal pl-5">
                            {sug.map((s) => (
                                <li key={s.title} className="text-sm">
                                    <div className="font-medium text-[#002B5C]">{s.title}</div>
                                    {s.why && <div className="text-xs text-[#6B7280]">{s.why}</div>}
                                    <div className="text-[#374151] mt-0.5">{s.fix}</div>
                                </li>
                            ))}
                        </ol>
                    )}
                </section>
                <section className="bg-white border border-[#E5E7EB] p-4">
                    <h2 className="font-serif text-xl text-[#002B5C]">Why it fails</h2>
                    {d.reasons.length === 0 ? <p className="mt-3 text-sm text-[#6B7280]">No failures analysed.</p> : (
                        <ul className="mt-3 space-y-1.5 text-sm">
                            {d.reasons.map((r) => (
                                <li key={r.reason} className="flex justify-between gap-3"><span className="text-[#374151]">{r.label}</span><span className="text-[#002B5C]">{r.count}</span></li>
                            ))}
                        </ul>
                    )}
                </section>
            </div>

            <section className="bg-white border border-[#E5E7EB] p-4" data-testid="asterisk-broken-links">
                <h2 className="font-serif text-xl text-[#002B5C] flex items-center gap-2"><Link2Off size={18} aria-hidden="true" /> Broken links</h2>
                <p className="text-xs text-[#6B7280]">Links in Asterisk's answers that go nowhere — checked against the site's pages and books, not by AI.</p>
                {d.broken.length === 0 ? <p className="mt-3 text-sm text-[#15803D]">None — every link Asterisk gave works.</p> : (
                    <ul className="mt-3 divide-y divide-[#F1F5F9] text-sm">
                        {d.broken.map((b, i) => (
                            <li key={`${b.chat_id}-${i}`} className="py-2 flex flex-wrap items-baseline gap-x-3">
                                <span className="font-mono text-[#CC0033]">{b.path}</span>
                                <span className="text-xs text-[#6B7280]">{b.why} · {when(b.at)}</span>
                                <span className="text-xs text-[#4B5563] truncate max-w-full">Q: {b.question}</span>
                                <button type="button" onClick={() => onOpen(b.chat_id)} className="ml-auto text-xs underline">Open chat</button>
                            </li>
                        ))}
                    </ul>
                )}
            </section>

            <section className="bg-white border border-[#E5E7EB] p-4">
                <h2 className="font-serif text-xl text-[#002B5C]">Recent chats that didn't fully help</h2>
                {d.failures.length === 0 ? <p className="mt-3 text-sm text-[#6B7280]">None analysed.</p> : (
                    <ul className="mt-3 divide-y divide-[#F1F5F9] text-sm">
                        {d.failures.map((f) => (
                            <li key={f.chat_id} className="py-2">
                                <div className="flex flex-wrap items-baseline gap-x-3">
                                    <span className={f.outcome === "not_resolved" ? "text-[#CC0033]" : "text-[#B45309]"}>{f.outcome === "not_resolved" ? "Not resolved" : "Partly"}</span>
                                    <span className="text-[#002B5C]">{f.topic_label}</span>
                                    <span className="text-xs text-[#6B7280]">{f.reason_label} · {when(f.last_at)}</span>
                                    <button type="button" onClick={() => onOpen(f.chat_id)} className="ml-auto text-xs underline">Open chat</button>
                                </div>
                                <div className="text-xs text-[#4B5563] mt-0.5">Q: {f.first_q}</div>
                                {f.gap && <div className="text-xs text-[#374151] mt-0.5">AI note: {f.gap}</div>}
                            </li>
                        ))}
                    </ul>
                )}
            </section>
        </div>
    );
}
