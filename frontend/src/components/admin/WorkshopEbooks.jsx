import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { RefreshCw } from "lucide-react";
import { api, formatApiError } from "../../lib/api";

/*
 * Admin → Academy workshops → eBook codes, made by the eReader (Dec 2026;
 * backend/workshop_ebooks.py).
 *
 * Built around what needs a person, not around what went right: codes that
 * issued by themselves are one number at the top; the ones that didn't are the
 * list you land on, each with why, and a button that is safe to press twice.
 *
 * "Owed" counts eBooks, not tickets: every attendee is owed the free one plus
 * any they bought, so 60 seats can mean up to 180 codes.
 */
const IN = "border border-[#D1D5DB] px-2.5 py-2 text-sm bg-white";
const BTN = "inline-flex items-center gap-1.5 border border-[#002B5C] text-[#002B5C] bg-white px-3 py-1.5 text-sm disabled:opacity-50";
const BTN_P = "inline-flex items-center gap-1.5 bg-[#002B5C] text-white px-3 py-2 text-sm disabled:opacity-50";
const when = (s) => (s ? new Date(s).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata" }) : "—");
const CHIP = {
    issued: ["Issued", "bg-[#DCFCE7] text-[#166534]"],
    redeemed: ["Redeemed", "bg-[#DBEAFE] text-[#1E40AF]"],
    pending: ["Trying", "bg-[#FEF3C7] text-[#92400E]"],
    failed: ["Not issued", "bg-[#FEE2E2] text-[#991B1B]"],
    not_set_up: ["Not set up", "bg-[#FEE2E2] text-[#991B1B]"],
};
const needsYou = (r) => !["issued", "redeemed"].includes(r.state) || !r.emailed_at;
const FILTERS = [
    ["todo", "Needs attention", (r) => (r.auto ? needsYou(r) : !["issued", "redeemed"].includes(r.state))],
    ["unredeemed", "Not redeemed yet", (r) => r.state === "issued"],
    ["all", "All", () => true],
];

export default function WorkshopEbooks({ wid, sa, onChange }) {
    const [d, setD] = useState(null);
    const [filter, setFilter] = useState("todo");
    const [q, setQ] = useState("");
    const [busy, setBusy] = useState("");
    const [log, setLog] = useState(null);
    const base = `/admin/workshops/${wid}/ebooks`;
    const load = useCallback(() => api.get(base).then((r) => { setD(r.data); return r.data; }).catch((e) => toast.error(formatApiError(e))), [base]);
    useEffect(() => { load(); }, [load]);

    const act = async (name, fn, done) => {
        setBusy(name);
        try { const r = await fn(); if (done) toast.success(done(r.data)); await load(); onChange?.(); } catch (e) { toast.error(formatApiError(e)); } finally { setBusy(""); }
    };
    const showLog = async (r) => {
        const id = `${r.booking_id}-${r.attendee}-${r.key}`;
        if (log?.id === id) { setLog(null); return; }
        try { setLog({ id, rows: (await api.get(`${base}/log`, { params: { booking_id: r.booking_id, attendee: r.attendee, key: r.key } })).data.rows }); } catch (e) { toast.error(formatApiError(e)); }
    };
    if (!d) return <p className="text-sm text-[#4B5563]">Loading…</p>;

    const t = d.totals;
    const ready = d.books.some((b) => b.event_key);
    const missing = t.owed - t.issued;
    const needle = q.trim().toLowerCase();
    const rows = d.rows.filter(FILTERS.find((f) => f[0] === filter)[2]).filter((r) => !needle || `${r.name} ${r.email} ${r.number} ${r.code}`.toLowerCase().includes(needle));
    return (
        <div className="space-y-5" data-testid="ws-ebooks">
            {!d.connected && <p className="border border-[#FECACA] bg-[#FEF2F2] px-4 py-3 text-sm text-[#991B1B]">The eReader isn&apos;t connected: <b>EREADER_API_KEY</b> isn&apos;t set on Render (website and worker). Bookings still work; codes wait.</p>}
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                <Tile k="Codes owed" v={t.owed} sub={`${t.seats} paid seat${t.seats === 1 ? "" : "s"}`} />
                <Tile k="Issued" v={t.issued} bad={missing > 0} sub={missing > 0 ? `${missing} missing` : "all done"} />
                <Tile k="Failed" v={t.failed} bad={t.failed > 0} sub={t.failed ? "press Issue now" : "none"} />
                <Tile k="Redeemed" v={`${t.redeemed} of ${t.issued}`} sub={d.synced_at ? `checked ${when(d.synced_at)}` : "not checked yet"} />
            </div>
            <div className="flex flex-wrap items-center gap-2">
                <div className="flex border border-[#E5E7EB] bg-white p-1">
                    {FILTERS.map(([k, l, f]) => <button key={k} type="button" onClick={() => setFilter(k)} className={`px-3 py-1.5 text-sm ${filter === k ? "bg-[#002B5C] text-white" : "text-[#4B5563]"}`}>{l} ({d.rows.filter(f).length})</button>)}
                </div>
                <input className={`${IN} w-[220px]`} placeholder="Name, email, booking, code" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search codes" />
                <button type="button" className={BTN} onClick={load} aria-label="Refresh"><RefreshCw className="w-4 h-4" /></button>
                <span className="ml-auto flex flex-wrap gap-2">
                    <button type="button" className={BTN} disabled={!!busy || !ready || !d.connected} onClick={() => act("sync", () => api.post(`${base}/sync`), (r) => {
                        (r.problems || []).forEach((p) => toast.error(`Not checked — ${p}`));
                        return r.problems?.length ? "The other eBooks were checked." : "Checked with the eReader.";
                    })}>{busy === "sync" ? "Checking…" : "Check who redeemed"}</button>
                    <button type="button" className={BTN_P} disabled={!!busy || !ready || !d.connected || missing < 1} data-testid="ws-ebooks-all" onClick={() => {
                        if (window.confirm(`Issue the missing codes and email each attendee theirs? (${missing} code${missing === 1 ? "" : "s"})`)) act("all", () => api.post(`${base}/issue`, {}), (r) => `Issuing for ${r.bookings} booking(s). Refresh in a minute.`);
                    }}>Issue all missing</button>
                </span>
            </div>
            {!rows.length ? <p className="text-sm text-[#4B5563] border border-[#E5E7EB] bg-white px-4 py-6">{filter === "todo" && !needle ? "Nothing needs you. Every paid attendee has their codes." : "Nothing here."}</p> : (
                <div className="border border-[#E5E7EB] bg-white divide-y divide-[#E5E7EB]">
                    {rows.map((r) => {
                        const id = `${r.booking_id}-${r.attendee}-${r.key}`;
                        const has = ["issued", "redeemed"].includes(r.state);
                        return (
                            <div key={id} className="px-4 py-3 text-sm">
                                <div className="flex flex-wrap items-start gap-x-4 gap-y-2">
                                    <div className="min-w-[220px] flex-1"><b>{r.name}</b> <span className="text-[#6B7280]">{r.email}</span>
                                        <div className="text-xs text-[#4B5563]">{r.title} · <span className="font-mono">{r.number}</span>{r.cancelled ? " · booking cancelled" : ""}</div>
                                        {r.error && !has && <div className="text-xs text-[#991B1B] mt-1">{r.error}{r.next_at ? ` Next try ${when(r.next_at)}.` : ""}</div>}
                                        {r.state === "not_set_up" && <div className="text-xs text-[#991B1B] mt-1">Set this eBook&apos;s event key below.</div>}
                                        {has && r.auto && !r.emailed_at && <div className="text-xs text-[#92400E] mt-1">Code made, email not sent yet.</div>}
                                        {r.note && <div className="text-xs text-[#4B5563] mt-1">{r.note}</div>}
                                    </div>
                                    <div className="text-right"><span className={`text-[11px] font-semibold px-2 py-0.5 rounded-full ${CHIP[r.state][1]}`}>{CHIP[r.state][0]}</span>
                                        {r.code && <div className="font-mono text-xs mt-1">{r.code}</div>}
                                        <div className="text-xs text-[#6B7280] mt-0.5">{r.redeemed_at ? `redeemed ${when(r.redeemed_at)}` : r.emailed_at ? `emailed ${when(r.emailed_at)}` : r.tries ? `${r.tries} attempt${r.tries === 1 ? "" : "s"}` : ""}</div>
                                    </div>
                                    <div className="flex gap-2">
                                        {!has && r.state !== "not_set_up" && <button type="button" className={BTN} disabled={!!busy} onClick={() => act(id, () => api.post(`${base}/issue`, { booking_id: r.booking_id }), () => "Tried again — see the result here.")}>{busy === id ? "Trying…" : r.cancelled ? "Try again" : "Issue now"}</button>}
                                        {has && !r.cancelled && <button type="button" className={BTN} disabled={!!busy} onClick={() => act(id, () => api.post(`${base}/resend`, { booking_id: r.booking_id, attendee: r.attendee }), (x) => `Emailed ${x.sent} code(s) to ${r.email}.`)}>Resend email</button>}
                                        {r.auto && <button type="button" className="text-xs underline text-[#002B5C]" onClick={() => showLog(r)}>{log?.id === id ? "Hide" : "History"}</button>}
                                    </div>
                                </div>
                                {log?.id === id && (
                                    <div className="mt-2 border-t border-[#F1F5F9] pt-2 text-xs">
                                        {!log.rows.length ? "No attempts yet." : log.rows.map((x) => <div key={x.id} className="py-0.5"><span className="text-[#6B7280]">{when(x.at)}</span> · {x.action} · {x.http || "no answer"} · <span className={x.ok ? "text-[#166534]" : "text-[#991B1B]"}>{x.message}</span> <span className="font-mono text-[#6B7280]">{x.ref}</span></div>)}
                                    </div>
                                )}
                            </div>
                        );
                    })}
                </div>
            )}
            <Setup key={JSON.stringify(d.books)} d={d} base={base} sa={sa} act={act} busy={busy} />
            {ready && <Guests d={d} base={base} sa={sa} act={act} busy={busy} />}
        </div>
    );
}

function Tile({ k, v, sub, bad }) {
    return <div className={`border px-4 py-3 ${bad ? "border-[#FCA5A5] bg-[#FEF2F2]" : "border-[#E5E7EB] bg-white"}`}><div className="text-[11px] uppercase tracking-wider text-[#6B7280]">{k}</div><div className={`text-lg font-semibold ${bad ? "text-[#991B1B]" : "text-[#002B5C]"}`}>{v}</div><div className="text-xs text-[#6B7280]">{sub}</div></div>;
}

function Box({ title, note, children }) {
    return <section className="border border-[#E5E7EB] bg-white p-4"><h3 className="font-semibold text-[#002B5C]">{title}</h3>{note && <p className="text-xs text-[#4B5563] mt-0.5 mb-3">{note}</p>}{children}</section>;
}

// Which eReader book each eBook is. Super admins only: a wrong key gives every buyer the wrong book.
function Setup({ d, base, sa, act, busy }) {
    const [f, setF] = useState(() => Object.fromEntries(d.books.map((b) => [b.key, b.event_key])));
    return (
        <Box title="Connection to the eReader" note="Each eBook's event key, from the eReader team. Blank = that eBook's codes come from a pasted list instead. Saving emails nobody.">
            <div className="space-y-2">
                {d.books.map((b) => (
                    <label key={b.key} className="grid md:grid-cols-[1fr_320px] gap-2 items-center text-sm">{b.title}{b.key === "free" ? " (free for everyone)" : ""}
                        <input className={`${IN} font-mono`} disabled={!sa} value={f[b.key] || ""} placeholder="event key" onChange={(e) => setF({ ...f, [b.key]: e.target.value })} data-testid={`ws-ebook-key-${b.key}`} />
                    </label>
                ))}
            </div>
            {sa ? <button type="button" className={`${BTN_P} mt-3`} disabled={!!busy} onClick={() => act("keys", () => api.post(`${base}/keys`, { keys: f }), () => "Saved.")} data-testid="ws-ebook-keys-save">Save</button>
                : <p className="text-xs text-[#6B7280] mt-2">Only a super admin can change these.</p>}
        </Box>
    );
}

// A speaker, a walk-in, a free seat — or a test code for yourself.
function Guests({ d, base, sa, act, busy }) {
    const books = d.books.filter((b) => b.event_key);
    const [f, setF] = useState({ key: books[0]?.key || "", name: "", email: "", test: false });
    const [last, setLast] = useState(null);
    const send = () => act("guest", async () => { setLast(null); const r = await api.post(`${base}/guest`, f); setLast(r.data); return r; }, (r) => (r.emailed ? "Code made and emailed." : "Code made, but the email wasn't sent."));
    return (
        <Box title="Code for someone without a booking" note="A speaker, a walk-in or a free seat. Tick “Test” to try it yourself: test codes really work, so use an address that isn't an attendee's.">
            {sa && (
                <div className="flex flex-wrap items-center gap-2">
                    <select className={IN} value={f.key} onChange={(e) => setF({ ...f, key: e.target.value })} aria-label="eBook">{books.map((b) => <option key={b.key} value={b.key}>{b.title}</option>)}</select>
                    <input className={IN} placeholder="Name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
                    <input className={IN} placeholder="Email" type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />
                    <label className="text-sm inline-flex items-center gap-1.5"><input type="checkbox" checked={f.test} onChange={(e) => setF({ ...f, test: e.target.checked })} />Test</label>
                    <button type="button" className={BTN_P} disabled={!!busy || !f.email.trim() || (!f.test && !f.name.trim())} onClick={send} data-testid="ws-ebook-guest">{busy === "guest" ? "Sending…" : "Make and email code"}</button>
                </div>
            )}
            {last && <p className="text-sm mt-2"><span className="font-mono">{last.code}</span> opens “{last.book_title}”. Check that this is the right book. <a className="underline" href={last.url} target="_blank" rel="noreferrer">Open the link</a></p>}
            {d.guests.length > 0 && (
                <div className="mt-3 divide-y divide-[#F1F5F9] text-sm">
                    {d.guests.map((g) => <div key={g.id} className="py-1.5 flex flex-wrap gap-x-3">{g.test && <b className="text-[#92400E]">TEST</b>}<span>{g.name}</span><span className="text-[#6B7280]">{g.email}</span><span className="font-mono text-xs">{g.code || "no code"}</span><span className={`text-xs ${g.error ? "text-[#991B1B]" : "text-[#6B7280]"}`}>{g.error || (g.redeemed_at ? `redeemed ${when(g.redeemed_at)}` : `sent ${when(g.emailed_at)}`)}</span></div>)}
                </div>
            )}
        </Box>
    );
}
