import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { RefreshCw } from "lucide-react";
import { api, formatApiError, formatINR } from "../../lib/api";
import { PeopleNote } from "../marketing/GrowthInsights";

/*
 * Admin → Academy workshops → Insights (Dec 2026; backend/academy_insights.py).
 *
 * Visits, clicks and the registration funnel (everyone, anonymous counts), plus
 * LEADS: signed-in customers who looked at the Academy, people who filled in the
 * first step of a registration but didn't pay, and who paid. Only people with
 * marketing consent can be added to a Marketing list, and only those who agreed
 * get a reminder — the server enforces both; this screen just greys the others out.
 */
const BTN = "inline-flex items-center gap-1.5 border border-[#002B5C] text-[#002B5C] bg-white px-3 py-2 text-sm disabled:opacity-50";
const BTN_P = "inline-flex items-center gap-1.5 bg-[#002B5C] text-white px-3 py-2 text-sm disabled:opacity-50";
const when = (s) => (s ? new Date(s).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata" }) : "—");
const STEP = { page: "Visited", register: "Opened registration", books: "Reached Books", review: "Reached Review & pay", pay: "Pressed Pay" };
const Consent = ({ c }) => (
    <span className={`text-[11px] px-2 py-0.5 rounded-full whitespace-nowrap ${c === "subscribed" ? "bg-[#DCFCE7] text-[#166534]" : "bg-[#F3F4F6] text-[#6B7280]"}`}>
        {c === "subscribed" ? "✓ marketing consent" : c}
    </span>
);

export default function AcademyInsights() {
    const [days, setDays] = useState(30);
    const [d, setD] = useState(null);
    const [sel, setSel] = useState({});
    const load = useCallback(() => api.get("/admin/academy-insights", { params: { days } }).then((r) => { setD(r.data); setSel({}); }).catch((e) => toast.error(formatApiError(e))), [days]);
    useEffect(() => { load(); }, [load]);
    if (!d) return <p className="text-sm text-[#4B5563]">Loading…</p>;

    const maxDay = Math.max(1, ...d.daily.map((x) => x.visits));
    const maxF = Math.max(1, ...d.funnel.map((x) => x.n));
    const chosen = Object.keys(sel).filter((k) => sel[k]);
    const toList = async () => {
        const name = window.prompt(`Name for the new Marketing list (${chosen.length} chosen — only those with marketing consent will be added):`, `Academy leads ${new Date().toISOString().slice(0, 10)}`);
        if (name === null) return;
        try {
            const r = await api.post("/admin/academy-insights/to-list", { emails: chosen, name }).then((x) => x.data);
            toast.success(`List "${r.name}": ${r.added} added${r.left_out ? `, ${r.left_out} left out (no marketing consent)` : ""}. Find it in Marketing → Lists.`);
            setSel({});
        } catch (e) { toast.error(formatApiError(e)); }
    };
    const forget = async (x) => {
        if (!window.confirm(`${x.email} asked us to stop? This deletes their Academy activity record and stops recording it for their account (Privacy Notice §2.13). It can't be undone.`)) return;
        try { await api.post(`/admin/academy-insights/forget/${x.user_id}`); toast.success("Forgotten — nothing more is recorded for this account."); load(); } catch (e) { toast.error(formatApiError(e)); }
    };
    const hide = async (u) => {
        if (!window.confirm(`Remove ${u.email} (${u.number}) from this list? Use it for tests or duplicates. The booking record itself is kept.`)) return;
        try { await api.post(`/admin/academy-insights/hide/${u.booking_id}`); toast.success("Removed from Insights."); load(); } catch (e) { toast.error(formatApiError(e)); }
    };
    const remind = async (u) => {
        if (!window.confirm(`Send one "complete your registration" email to ${u.email}? This can only be sent once.`)) return;
        try { await api.post(`/admin/academy-insights/remind/${u.booking_id}`); toast.success("Reminder sent."); load(); } catch (e) { toast.error(formatApiError(e)); }
    };

    return (
        <div className="space-y-5" data-testid="academy-insights">
            <div className="flex flex-wrap items-center gap-2">
                <select className="border border-[#D1D5DB] px-2.5 py-2 text-sm bg-white" value={days} onChange={(e) => setDays(Number(e.target.value))}>
                    {[7, 30, 90, 365].map((n) => <option key={n} value={n}>Last {n} days</option>)}
                </select>
                <button type="button" className={BTN} onClick={load}><RefreshCw className="w-4 h-4" /> Refresh</button>
                <span className="text-xs text-[#6B7280] ml-auto">Staff, the office network and @oakbridge.in addresses are never counted. Visits count once per browser session.</span>
            </div>

            <div className="grid grid-cols-2 lg:grid-cols-6 gap-3">
                {[["Clicked in our emails", d.totals.email_clicks ?? 0], ["Visits to the Academy page", d.totals.visits],
                    ["Opened registration", d.totals.register_opened], ["Paid bookings", d.totals.paid],
                    ["Signed-in leads", d.totals.leads], ["Leads with marketing consent", d.totals.leads_with_consent]].map(([k, v]) => (
                    <div key={k} className="border border-[#E5E7EB] bg-white px-4 py-3"><div className="text-[11px] uppercase tracking-wider text-[#6B7280]">{k}</div><div className="text-2xl font-semibold text-[#002B5C]">{v}</div></div>
                ))}
            </div>
            <p className="text-xs text-[#6B7280] -mt-2" data-testid="academy-insights-note">
                “Clicked in our emails” = people who clicked an Academy link in a campaign (mail-security scanners that open every link on arrival are left out
                {d.totals.scanner_only ? ` — ${d.totals.scanner_only} such scanner-only click${d.totals.scanner_only === 1 ? "" : "s"} this period` : ""}).
                A link straight to registration counts under “Opened registration”, not “Visits to the Academy page”
                {d.totals.from_email ? `; ${d.totals.from_email} of the visits and registrations came from email` : ""}.
                Some company browsers block page tracking, so registrations can be lower than email clicks.
                {d.people_since ? ` Machines, left out: ${d.machines}.` : ""}
            </p>
            <PeopleNote d={d} />

            <div className="grid lg:grid-cols-2 gap-4">
                <div className="border border-[#E5E7EB] bg-white p-4">
                    <b className="text-[#002B5C]">Visits per day</b>
                    {d.daily.length === 0 ? <p className="text-sm text-[#6B7280] mt-2">No visits yet in this period.</p> : (
                        <div className="mt-3 space-y-1 max-h-72 overflow-y-auto">
                            {d.daily.map((x) => (
                                <div key={x.day} className="flex items-center gap-2 text-xs">
                                    <span className="w-20 text-[#6B7280]">{x.day.slice(5)}</span>
                                    <span className="h-3 bg-[#7C73D9]" style={{ width: `${(x.visits / maxDay) * 70}%` }} />
                                    <span className="text-[#1F2937]">{x.visits}{x.register ? ` · ${x.register} opened registration` : ""}</span>
                                </div>
                            ))}
                        </div>
                    )}
                </div>
                <div className="border border-[#E5E7EB] bg-white p-4">
                    <b className="text-[#002B5C]">Registration funnel</b>
                    <div className="mt-3 space-y-2">
                        {d.funnel.map((f, i) => (
                            <div key={f.label} className="text-sm">
                                <div className="flex justify-between"><span>{f.label}</span><span className="font-semibold">{f.n}{/* % of the step above, as the note under the funnel says (it used to divide by the
                                    first row). Not shown when the step above is 0 or smaller — people can open
                                    registration straight from an email link without visiting the Academy page. */}
                                    {i > 0 && d.funnel[i - 1].n && f.n <= d.funnel[i - 1].n ? <span className="text-xs text-[#6B7280] font-normal"> · {Math.round((f.n / d.funnel[i - 1].n) * 100)}%</span> : null}</span></div>
                                <div className="h-2 bg-[#F3F4F6]"><div className="h-2 bg-[#2A2163]" style={{ width: `${(f.n / maxF) * 100}%` }} /></div>
                                {f.note && <p className="text-[11px] text-[#6B7280] mt-0.5">{f.note}</p>}
                            </div>
                        ))}
                    </div>
                    <p className="text-xs text-[#6B7280] mt-2">% = of the step above.</p>
                </div>
            </div>

            <div className="border border-[#E5E7EB] bg-white p-4">
                <b className="text-[#002B5C]">What people click</b>
                {d.clicks.length === 0 ? <p className="text-sm text-[#6B7280] mt-2">No clicks yet.</p> : (
                    <div className="mt-2 grid md:grid-cols-2 gap-x-6">
                        {d.clicks.map((c) => <div key={c.key} className="flex justify-between text-sm py-1 border-b border-[#F1F5F9]"><span className="truncate pr-3">{c.key}</span><b>{c.n}</b></div>)}
                    </div>
                )}
            </div>

            <div className="border border-[#E5E7EB] bg-white">
                <div className="flex flex-wrap items-center gap-3 px-4 py-3 border-b border-[#E5E7EB]">
                    <b className="text-[#002B5C]">Signed-in leads</b>
                    <span className="text-xs text-[#6B7280]">Customers who visited while signed in. Only those with marketing consent can be added to a campaign list.</span>
                    <button type="button" className={`${BTN_P} ml-auto`} disabled={!chosen.length} onClick={toList}>Add selected to a Marketing list ({chosen.length})</button>
                </div>
                {d.leads.length === 0 ? <p className="text-sm text-[#6B7280] p-4">No signed-in visitors yet.</p> : (
                    <div className="overflow-x-auto">
                        <table className="w-full text-sm">
                            <thead><tr className="text-left text-[11px] uppercase tracking-wider text-[#6B7280] bg-[#F9FAFB]">
                                <th className="p-2 w-8"><input type="checkbox" aria-label="Select all with consent" onChange={(e) => setSel(Object.fromEntries(d.leads.filter((x) => x.can_market).map((x) => [x.email, e.target.checked])))} /></th>
                                <th className="p-2">Person</th><th className="p-2">Visits</th><th className="p-2">Got to</th><th className="p-2">Clicked</th><th className="p-2">Last seen</th><th className="p-2">Consent</th><th className="p-2" /></tr></thead>
                            <tbody>
                                {d.leads.map((x) => (
                                    <tr key={x.user_id} className="border-t border-[#F1F5F9] align-top">
                                        <td className="p-2"><input type="checkbox" disabled={!x.can_market} checked={!!sel[x.email]} onChange={(e) => setSel((s) => ({ ...s, [x.email]: e.target.checked }))} title={x.can_market ? "" : "No marketing consent"} /></td>
                                        <td className="p-2">{x.name || "—"}<div className="text-xs text-[#6B7280]">{x.email}</div>{x.booked && <span className="text-[11px] text-[#166534]">✓ has booked</span>}</td>
                                        <td className="p-2">{x.visits || 0}</td>
                                        <td className="p-2 text-xs">{STEP[x.furthest] || "—"}</td>
                                        <td className="p-2 text-xs">{(x.top_clicks || []).map(([k, n]) => `${k} (${n})`).join(", ") || "—"}</td>
                                        <td className="p-2 text-xs">{when(x.last_seen)}</td>
                                        <td className="p-2"><Consent c={x.consent} /></td>
                                        <td className="p-2 text-right"><button type="button" className="text-xs text-[#CC0033] underline" onClick={() => forget(x)} title="They withdrew consent — delete and stop recording">Forget</button></td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                )}
            </div>

            <Started d={d} load={load} remindBooking={remind} hide={hide} />
            <Paid rows={d.paid || []} />
        </div>
    );
}

/*
 * Everyone who filled in step 1 and hasn't paid (backend/academy_starts.py), and
 * those who pressed Pay and stopped there. A reminder needs their own tick on the
 * form or marketing consent; the server checks, this only greys the rest out.
 */
const REACHED = { register: "Filled in their details", books: "Filled in their details", review: "Reached Review & pay", pay: "Pressed Pay" };
function Started({ d, load, remindBooking, hide }) {
    const [busy, setBusy] = useState("");
    const rows = d.unfinished;
    const canMail = (u) => (u.start_id ? u.can_remind && !u.emailed_at : u.can_market) && !u.reminded_at;
    const waiting = rows.filter((u) => u.start_id && canMail(u)).length;
    const act = async (key, fn) => { setBusy(key); try { await fn(); await load(); } catch (e) { toast.error(formatApiError(e)); } finally { setBusy(""); } };
    const mail = (u) => {
        if (!u.start_id) { remindBooking(u); return; }
        if (window.confirm(`Send one reminder email to ${u.email}? This can only be sent once.`)) act(u.start_id, async () => { await api.post(`/admin/academy-insights/starts/${u.start_id}/remind`); toast.success("Reminder sent."); });
    };
    const whatsapp = (u) => {
        if (!window.confirm(`Message ${u.name || u.email} on WhatsApp? It opens with the text ready, from the WhatsApp you are signed in to. They will be marked as messaged.`)) return;
        const tab = window.open("", "_blank");   // opened by the click itself, or the browser blocks it
        act(u.start_id, async () => {
            try {
                const r = (await api.post(`/admin/academy-insights/starts/${u.start_id}/whatsapp`)).data;
                const to = `https://wa.me/${r.phone}?text=${encodeURIComponent(r.text)}`;
                if (tab) { tab.opener = null; tab.location.href = to; } else window.location.href = to;
            } catch (e) { tab?.close(); throw e; }
        });
    };
    const all = () => window.confirm(`Email one reminder to everyone here who agreed and hasn't had one (${waiting})? Anyone who was on the form in the last hour is left for later.`)
        && act("all", async () => { const r = (await api.post("/admin/academy-insights/starts/remind-all")).data; toast.success(`Sent ${r.sent}.${r.failed ? ` ${r.failed} could not be sent; try again.` : ""}`); });
    const remove = (u) => {
        if (!u.start_id) { hide(u); return; }
        if (window.confirm(`Delete ${u.name || u.email}'s details now? This can't be undone.`)) act(u.start_id, async () => { await api.delete(`/admin/academy-insights/starts/${u.start_id}`); if (u.booking_id) await api.post(`/admin/academy-insights/hide/${u.booking_id}`); toast.success("Deleted."); });
    };
    return (
        <div className="border border-[#E5E7EB] bg-white" data-testid="academy-started">
            <div className="px-4 py-3 border-b border-[#E5E7EB] flex flex-wrap items-center gap-x-3 gap-y-2">
                <div className="flex-1 min-w-[240px]"><b className="text-[#002B5C]">Started registering, didn&apos;t pay</b>
                    <div className="text-xs text-[#6B7280]">People who filled in the first step. One reminder each by email and WhatsApp, only if they agreed. Details are deleted after 30 days.</div></div>
                <button type="button" className={BTN_P} disabled={!waiting || !!busy} onClick={all} data-testid="academy-remind-all">{busy === "all" ? "Sending…" : `Email everyone who agreed (${waiting})`}</button>
            </div>
            {rows.length === 0 ? <p className="text-sm text-[#6B7280] p-4">None in this period. Someone who opened the form and left without pressing Continue isn&apos;t listed: we don&apos;t know who they are.</p> : (
                <div className="overflow-x-auto">
                    <table className="w-full text-sm">
                        <thead><tr className="text-left text-[11px] uppercase tracking-wider text-[#6B7280] bg-[#F9FAFB]"><th className="p-2">Person</th><th className="p-2">Seats</th><th className="p-2">Got to</th><th className="p-2">When</th><th className="p-2">Agreed to a reminder</th><th className="p-2" /></tr></thead>
                        <tbody>
                            {rows.map((u) => (
                                <tr key={u.booking_id || u.start_id} className="border-t border-[#F1F5F9] align-top">
                                    <td className="p-2">{u.name || "—"}<div className="text-xs text-[#6B7280]">{u.email}{u.whatsapp ? ` · ${u.whatsapp}` : ""}{u.number ? ` · ${u.number}` : ""}</div></td>
                                    <td className="p-2">{u.seats}{u.total ? <div className="text-xs text-[#6B7280]">{formatINR(u.total)}</div> : null}</td><td className="p-2">{REACHED[u.step] || "Pressed Pay"}</td><td className="p-2 text-xs whitespace-nowrap">{when(u.at)}</td>
                                    <td className="p-2 text-xs">{u.remind ? "Yes, on the form" : u.can_market ? "Marketing email only" : "No"}</td>
                                    <td className="p-2 text-right whitespace-nowrap">
                                        {u.emailed_at || u.reminded_at ? <span className="text-xs text-[#6B7280]">Emailed {when(u.emailed_at || u.reminded_at)}</span>
                                            : <button type="button" className={BTN} disabled={!canMail(u) || !!busy} title={canMail(u) ? "" : "They didn't agree to a reminder"} onClick={() => mail(u)}>Email</button>}
                                        {u.wa_at ? <span className="text-xs text-[#6B7280] ml-3">Messaged {when(u.wa_at)}</span>
                                            : u.start_id && <button type="button" className={`${BTN} ml-2`} disabled={!u.remind || !!busy} title={u.remind ? "" : "They didn't agree to a reminder"} onClick={() => whatsapp(u)}>WhatsApp</button>}
                                        <button type="button" className="ml-3 text-xs text-[#CC0033] underline" onClick={() => remove(u)}>{u.start_id ? "Delete" : "Remove"}</button></td>
                                </tr>
                            ))}
                        </tbody>
                    </table>
                </div>
            )}
        </div>
    );
}

function Paid({ rows }) {
    return (
        <div className="border border-[#E5E7EB] bg-white" data-testid="academy-paid">
            <div className="px-4 py-3 border-b border-[#E5E7EB]"><b className="text-[#002B5C]">Paid ({rows.length})</b><span className="text-xs text-[#6B7280] ml-2">Attendees, invoices and eBook codes are under Workshops → Bookings.</span></div>
            {rows.length === 0 ? <p className="text-sm text-[#6B7280] p-4">None in this period.</p> : (
                <div className="divide-y divide-[#F1F5F9] text-sm">
                    {rows.map((b) => <div key={b.number} className="px-4 py-2.5 flex flex-wrap gap-x-4 gap-y-1"><b>{b.name}</b><span className="text-[#6B7280]">{b.email}</span><span>{b.seats} seat{b.seats === 1 ? "" : "s"}</span><span>{formatINR(b.total || 0)}</span><span className="font-mono text-xs self-center">{b.number}</span><span className="text-xs text-[#6B7280] self-center">{when(b.at)}</span></div>)}
                </div>
            )}
        </div>
    );
}
