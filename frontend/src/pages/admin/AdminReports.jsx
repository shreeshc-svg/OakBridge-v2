import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { ArrowDown, ArrowUp, Plus, Trash2 } from "lucide-react";
import { api, formatApiError } from "../../lib/api";

/*
 * Admin → Reports (Dec 2026; backend/reports.py). Super admins only — the API
 * refuses everyone else; the menu link is only hidden.
 *
 * What you see in the frame is the email itself, built by the server, so a
 * preview can't differ from what people receive. The daily report sends itself
 * once switched on. The monthly ones are drafts until somebody presses Send,
 * and Send saves first: what goes out is always what is on the screen.
 */
const IN = "w-full border border-[#D1D5DB] px-2.5 py-2 text-sm bg-white";
const BTN = "inline-flex items-center gap-1.5 border border-[#002B5C] text-[#002B5C] bg-white px-3 py-2 text-sm disabled:opacity-50";
const BTN_P = "inline-flex items-center gap-1.5 bg-[#002B5C] text-white px-3 py-2 text-sm disabled:opacity-50";
const ORDER = ["sales", "upgrades", "initiatives", "investment"];
const when = (s) => (s ? new Date(s).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata" }) : "—");
const monthName = (m) => new Date(`${m}-15T00:00:00Z`).toLocaleDateString("en-IN", { month: "long", year: "numeric", timeZone: "UTC" });
const CHIP = { draft: ["Draft", "bg-[#FEF3C7] text-[#92400E]"], sent: ["Sent", "bg-[#DCFCE7] text-[#166534]"], failed: ["Not sent", "bg-[#FEE2E2] text-[#991B1B]"], sending: ["Sending", "bg-[#DBEAFE] text-[#1E40AF]"] };
const Chip = ({ s }) => <span className={`text-[11px] font-semibold px-2 py-0.5 rounded-full ${CHIP[s]?.[1] || ""}`}>{CHIP[s]?.[0] || s}</span>;

export default function AdminReports() {
    const [d, setD] = useState(null);
    const [tab, setTab] = useState("sales");
    const [open, setOpen] = useState("");
    const load = useCallback(() => api.get("/admin/reports").then((r) => setD(r.data)).catch((e) => toast.error(formatApiError(e))), []);
    useEffect(() => { load(); }, [load]);
    if (!d) return <p className="text-sm text-[#4B5563]">Loading…</p>;
    const go = (k) => { setTab(k); setOpen(""); };
    const drafts = (k) => d.rows.filter((r) => r.kind === k && r.status === "draft").length;
    return (
        <div className="max-w-6xl space-y-5" data-testid="admin-reports">
            <div>
                <h1 className="font-serif text-3xl text-[#002B5C]">Reports</h1>
                <p className="text-sm text-[#4B5563] mt-1">The daily sales report sends itself. The monthly ones wait for you to check them and press Send.</p>
            </div>
            {!d.saved && <p className="border border-[#FDE68A] bg-[#FFFBEB] px-4 py-3 text-sm text-[#92400E]">Nobody receives anything yet. <button type="button" className="underline font-semibold" onClick={() => go("people")}>Choose the recipients</button> first.</p>}
            <div className="flex flex-wrap gap-1 border-b border-[#E5E7EB]" role="tablist">
                {[...ORDER.map((k) => [k, `${d.kinds[k].replace(" Report", "")}${drafts(k) ? ` (${drafts(k)} to check)` : ""}`]), ["people", "Recipients"]].map(([k, l]) => (
                    <button key={k} type="button" role="tab" aria-selected={tab === k} onClick={() => go(k)} data-testid={`rep-tab-${k}`}
                        className={`px-4 py-2.5 text-sm -mb-px border-b-2 ${tab === k ? "border-[#002B5C] text-[#002B5C] font-semibold" : "border-transparent text-[#4B5563]"}`}>{l}</button>
                ))}
            </div>
            {tab === "people" ? <People d={d} onSaved={load} /> : open ? <One key={open} id={open} back={() => { setOpen(""); load(); }} />
                : tab === "sales" ? <Daily d={d} openOne={setOpen} toPeople={() => go("people")} /> : <Monthly kind={tab} d={d} openOne={setOpen} />}
        </div>
    );
}

function Frame({ subject, html, to }) {
    return (
        <div className="border border-[#E5E7EB] bg-white">
            <div className="px-4 py-3 border-b border-[#E5E7EB] text-sm"><b className="text-[#002B5C]">{subject}</b><div className="text-xs text-[#4B5563] mt-0.5 break-words">To: {to?.length ? to.join(", ") : "nobody chosen yet"}</div></div>
            {/* sandbox: the email is only looked at, nothing in it may run. */}
            <iframe title="Report preview" sandbox="" srcDoc={html} className="w-full h-[680px] bg-white" data-testid="rep-preview" />
        </div>
    );
}

function History({ rows, openOne }) {
    if (!rows.length) return <p className="text-sm text-[#4B5563]">Nothing yet.</p>;
    return (
        <div className="border border-[#E5E7EB] bg-white divide-y divide-[#E5E7EB]">
            {rows.map((r) => (
                <button key={r.id} type="button" onClick={() => openOne(r.id)} className="w-full text-left px-4 py-3 text-sm flex flex-wrap items-center gap-x-4 gap-y-1 hover:bg-[#F9FAFB]">
                    <b className="text-[#002B5C] min-w-[150px]">{r.month ? monthName(r.month) : r.from_day === r.to_day ? r.to_day : `${r.from_day} to ${r.to_day}`}</b><Chip s={r.status} />
                    <span className="text-xs text-[#6B7280]">{r.sent_at && r.status === "sent" ? `${when(r.sent_at)} to ${r.to?.length || 0} ${r.to?.length === 1 ? "person" : "people"}` : r.error || (r.status === "draft" ? "Not sent yet" : "")}</span>
                </button>
            ))}
        </div>
    );
}

const sendTest = async (id) => { try { const r = await api.post("/admin/reports/test", { id }); toast.success(`Test sent to ${r.data.to}.`); } catch (e) { toast.error(formatApiError(e)); } };

function Daily({ d, openOne, toPeople }) {
    const [p, setP] = useState(null);
    useEffect(() => { api.get("/admin/reports/daily/preview").then((r) => setP(r.data)).catch((e) => toast.error(formatApiError(e))); }, []);
    return (
        <div className="space-y-5">
            <div className="flex flex-wrap items-center gap-3 text-sm">
                <span>Every working day at 9:30 am: <b className={d.daily_on ? "text-[#166534]" : "text-[#991B1B]"}>{d.daily_on ? "On" : "Off"}</b></span>
                <button type="button" className="underline text-[#002B5C]" onClick={toPeople}>{d.daily_on ? "Change" : "Switch it on"}</button>
                <button type="button" className={`${BTN} ml-auto`} onClick={() => sendTest("sales")} data-testid="rep-test">Send me a test</button>
            </div>
            <h2 className="font-semibold text-[#002B5C]">What the next one looks like, with today&apos;s figures</h2>
            {p ? <Frame {...p} /> : <p className="text-sm text-[#4B5563]">Loading…</p>}
            <h2 className="font-semibold text-[#002B5C]">Sent before</h2>
            <History rows={d.rows.filter((r) => r.kind === "sales")} openOne={openOne} />
        </div>
    );
}

function Monthly({ kind, d, openOne }) {
    const rows = d.rows.filter((r) => r.kind === kind);
    const free = d.months.filter((m) => !rows.some((r) => r.month === m) && m >= "2026-12");
    const make = async (m) => { try { openOne((await api.post("/admin/reports/make", { kind, month: m })).data.id); } catch (e) { toast.error(formatApiError(e)); } };
    return (
        <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-2 text-sm"><span className="text-[#4B5563]">A draft is made on the 1st for the month before.</span>
                {free.map((m) => <button key={m} type="button" className={BTN} onClick={() => make(m)} data-testid={`rep-make-${m}`}><Plus className="w-4 h-4" />Start {monthName(m)} now</button>)}
            </div>
            <History rows={rows} openOne={openOne} />
        </div>
    );
}

function One({ id, back }) {
    const [d, setD] = useState(null);
    const [f, setF] = useState(null);   // {note, items, costs} being edited
    const [busy, setBusy] = useState(false);
    const [dirty, setDirty] = useState(false);
    const take = useCallback((x) => { setD(x); setF({ note: x.report.note || "", items: x.report.items || [], costs: x.report.costs || [] }); setDirty(false); }, []);
    useEffect(() => { api.get(`/admin/reports/${id}`).then((r) => take(r.data)).catch((e) => toast.error(formatApiError(e))); }, [id, take]);
    if (!d || !f) return <p className="text-sm text-[#4B5563]">Loading…</p>;
    const r = d.report;
    const draft = r.status === "draft" && r.kind !== "sales";
    const put = () => api.put(`/admin/reports/${id}`, { ...f, base: r.updated_at }).then((x) => { take(x.data); return x.data; });
    const run = async (fn, msg) => { setBusy(true); try { await fn(); if (msg) toast.success(msg); } catch (e) { toast.error(formatApiError(e)); } finally { setBusy(false); } };
    const change = (k, v) => { setF({ ...f, [k]: v }); setDirty(true); };
    const send = () => run(async () => {
        const now = dirty ? await put() : d;
        if (now.not_ready) throw new Error(now.not_ready);
        if (!window.confirm(`Send “${now.subject}” to ${now.to.length} ${now.to.length === 1 ? "person" : "people"}?\n\n${now.to.join("\n")}`)) return;
        take((await api.post(`/admin/reports/${id}/send`)).data);
        toast.success("Sent.");
    });
    return (
        <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-2">
                <button type="button" className={BTN} onClick={() => { if (!dirty || window.confirm("Leave without saving your changes?")) back(); }}>← Back</button><Chip s={r.status} />
                {r.status === "sent" && <span className="text-xs text-[#6B7280]">{when(r.sent_at)}</span>}
                <span className="ml-auto flex flex-wrap gap-2">
                    {draft && <>
                        <button type="button" className={BTN} disabled={busy} onClick={() => run(async () => { if (dirty) await put(); take((await api.post(`/admin/reports/${id}/refresh`)).data); }, "Up to date.")}>{r.kind === "investment" ? "Update sales figures" : `Add new website changes${d.new_items ? ` (${d.new_items})` : ""}`}</button>
                        <button type="button" className={BTN} disabled={busy} onClick={() => run(async () => { if (dirty) await put(); await sendTest(id); })}>Send me a test</button>
                        <button type="button" className={BTN} disabled={busy || !dirty} onClick={() => run(put, "Saved.")} data-testid="rep-save">Save</button>
                        <button type="button" className={BTN_P} disabled={busy} onClick={send} data-testid="rep-send">Send</button>
                    </>}
                    {r.kind !== "sales" && ["sent", "sending"].includes(r.status) && <button type="button" className={BTN} disabled={busy} onClick={() => { if (window.confirm("Open this report again so you can correct it and send it again? The new email will say “Corrected”.")) run(async () => take((await api.post(`/admin/reports/${id}/reopen`)).data)); }}>Correct and send again</button>}
                </span>
            </div>
            {draft && d.not_ready && <p className="text-sm text-[#92400E] bg-[#FFFBEB] border border-[#FDE68A] px-3 py-2">Before sending: {d.not_ready}</p>}
            <div className={draft ? "grid lg:grid-cols-2 gap-5 items-start" : ""}>
                {draft && (
                    <div className="space-y-4">
                        <label className="block text-xs text-[#4B5563]">Opening note (optional)<textarea className={`${IN} mt-1`} rows={3} value={f.note} onChange={(e) => change("note", e.target.value)} /></label>
                        {r.kind === "investment" ? <Costs rows={f.costs} set={(v) => change("costs", v)} /> : <Items rows={f.items} set={(v) => change("items", v)} statuses={d.statuses} />}
                    </div>
                )}
                <div>{draft && dirty && <p className="text-xs text-[#92400E] mb-2">The preview updates when you save.</p>}<Frame subject={d.subject} html={d.html} to={d.to} /></div>
            </div>
        </div>
    );
}

function Items({ rows, set, statuses }) {
    const upd = (i, k, v) => set(rows.map((x, n) => (n === i ? { ...x, [k]: v } : x)));
    const move = (i, by) => { const a = [...rows]; [a[i], a[i + by]] = [a[i + by], a[i]]; set(a); };
    return (
        <div className="space-y-3">
            {rows.map((x, i) => (
                <div key={x.id || i} className="border border-[#E5E7EB] bg-white p-3 space-y-2">
                    <div className="flex flex-wrap gap-2">
                        <input className={`${IN} !w-[130px]`} aria-label="Area" placeholder="Area" value={x.area} onChange={(e) => upd(i, "area", e.target.value)} />
                        <select className={`${IN} !w-auto`} aria-label="Status" value={x.status} onChange={(e) => upd(i, "status", e.target.value)}>{statuses.map((s) => <option key={s}>{s}</option>)}</select>
                        <span className="ml-auto flex">
                            <button type="button" className="p-2 disabled:opacity-30" aria-label="Move up" disabled={!i} onClick={() => move(i, -1)}><ArrowUp className="w-4 h-4" /></button>
                            <button type="button" className="p-2 disabled:opacity-30" aria-label="Move down" disabled={i === rows.length - 1} onClick={() => move(i, 1)}><ArrowDown className="w-4 h-4" /></button>
                            <button type="button" className="p-2 text-[#CC0033]" aria-label={`Remove ${x.title || "item"}`} onClick={() => set(rows.filter((_, n) => n !== i))}><Trash2 className="w-4 h-4" /></button>
                        </span>
                    </div>
                    <input className={`${IN} font-semibold`} aria-label="Title" placeholder="Title" value={x.title} onChange={(e) => upd(i, "title", e.target.value)} />
                    <textarea className={IN} rows={2} aria-label="What it means" placeholder="What it means for the team" value={x.text} onChange={(e) => upd(i, "text", e.target.value)} />
                </div>
            ))}
            <button type="button" className={BTN} onClick={() => set([...rows, { id: `own-${Date.now()}`, area: "", title: "", text: "", status: "Live" }])} data-testid="rep-add-item"><Plus className="w-4 h-4" />Add an item</button>
        </div>
    );
}

function Costs({ rows, set }) {
    const upd = (i, v) => set(rows.map((x, n) => (n === i ? { ...x, ...v } : x)));
    return (
        <div className="border border-[#E5E7EB] bg-white p-3">
            <p className="text-xs text-[#4B5563] mb-2">What was paid for this month, in rupees. Enter 0 if there was no bill, or remove the line.</p>
            {rows.map((x, i) => (
                <div key={i} className="flex flex-wrap items-center gap-2 py-1.5 border-t border-[#F1F5F9]">
                    <input className={`${IN} flex-1 min-w-[180px]`} aria-label="Cost" placeholder="What for" value={x.name} onChange={(e) => upd(i, { name: e.target.value })} />
                    <input className={`${IN} !w-[120px] text-right ${x.carried ? "bg-[#FFFBEB]" : ""}`} type="number" min="0" step="any" aria-label={`Amount for ${x.name}`} placeholder="₹" value={x.amount ?? ""} onChange={(e) => upd(i, { amount: e.target.value === "" ? null : e.target.value, carried: false })} />
                    <button type="button" className="p-2 text-[#CC0033]" aria-label={`Remove ${x.name || "cost"}`} onClick={() => set(rows.filter((_, n) => n !== i))}><Trash2 className="w-4 h-4" /></button>
                    {x.carried && <button type="button" className="text-xs underline text-[#92400E] w-full text-left" onClick={() => upd(i, { carried: false })}>Last month&apos;s amount. Press here if it&apos;s the same this month.</button>}
                </div>
            ))}
            <button type="button" className={`${BTN} mt-3`} onClick={() => set([...rows, { name: "", amount: null, carried: false }])}><Plus className="w-4 h-4" />Add a cost</button>
        </div>
    );
}

function People({ d, onSaved }) {
    const [f, setF] = useState(() => ({ daily_on: d.daily_on, owner: d.owner, recipients: Object.fromEntries(ORDER.map((k) => [k, { people: d.recipients[k].people, emails: d.recipients[k].emails.join(", ") }])) }));
    const [busy, setBusy] = useState(false);
    const set = (k, v) => setF({ ...f, recipients: { ...f.recipients, [k]: { ...f.recipients[k], ...v } } });
    const save = async () => {
        setBusy(true);
        try {
            const known = new Set(d.people.map((p) => p.id));   // someone who has left drops off here
            const recipients = Object.fromEntries(ORDER.map((k) => [k, { people: f.recipients[k].people.filter((i) => known.has(i)), emails: f.recipients[k].emails.split(/[\s,;]+/).filter(Boolean) }]));
            const r = (await api.put("/admin/reports/config", { ...f, recipients })).data;
            toast.success(r.daily_from ? "Saved. The first daily report goes on the next working day at 9:30 am." : "Saved.");
            onSaved();
        } catch (e) { toast.error(formatApiError(e)); } finally { setBusy(false); }
    };
    return (
        <div className="space-y-4">
            {ORDER.map((k) => (
                <section key={k} className="border border-[#E5E7EB] bg-white p-4">
                    <h2 className="font-semibold text-[#002B5C] mb-2">{d.kinds[k]}</h2>
                    <div className="flex flex-wrap gap-x-5 gap-y-2 text-sm">
                        {d.people.map((p) => <label key={p.id} className={`inline-flex items-center gap-1.5 ${p.email ? "" : "opacity-50"}`}><input type="checkbox" disabled={!p.email} checked={f.recipients[k].people.includes(p.id)}
                            onChange={(e) => set(k, { people: e.target.checked ? [...f.recipients[k].people, p.id] : f.recipients[k].people.filter((i) => i !== p.id) })} />{p.name}{p.email ? "" : " (no work email)"}</label>)}
                    </div>
                    <label className="block text-xs text-[#4B5563] mt-3">Other addresses, separated by commas<input className={`${IN} mt-1`} value={f.recipients[k].emails} onChange={(e) => set(k, { emails: e.target.value })} data-testid={`rep-emails-${k}`} /></label>
                </section>
            ))}
            <section className="border border-[#E5E7EB] bg-white p-4 space-y-3 text-sm">
                <label className="flex items-center gap-2"><input type="checkbox" checked={f.daily_on} onChange={(e) => setF({ ...f, daily_on: e.target.checked })} data-testid="rep-daily-on" />Send the Website Sales Report every working day at 9:30 am</label>
                <p className="text-xs text-[#6B7280]">Sundays, 2nd Saturdays and company holidays in the HRM are skipped. The next report covers those days.</p>
                <label className="block text-xs text-[#4B5563]">Who is told when the monthly drafts are ready<select className={`${IN} mt-1 max-w-sm`} value={f.owner} onChange={(e) => setF({ ...f, owner: e.target.value })}>{d.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
            </section>
            <button type="button" className={BTN_P} disabled={busy} onClick={save} data-testid="rep-save-people">{busy ? "Saving…" : "Save"}</button>
        </div>
    );
}
