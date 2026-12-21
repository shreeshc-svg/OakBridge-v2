import React, { useEffect, useMemo, useState } from "react";
import { api, formatApiError } from "../../lib/api";

/*
 * Asterisk for Admin → "create a campaign" (Dec 2026; backend/assistant_campaign.py).
 * Mockup: docs/mockups/admin-asterisk-campaign.html.
 *
 * Steps, each staying on screen once done: channel → lists & segments (ticked
 * by the admin — the model never chooses who gets mail) → audience & price
 * (marketing.audience_quote, the Send screen's own numbers) → name / subject
 * (drafted by the model, edited here) → Create draft. Never sends.
 */
const inr = (v) => `₹${(Number(v) || 0).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const n = (v) => (Number(v) || 0).toLocaleString("en-IN");
const STATUS_LABEL = { verified: "Verified", valid: "Valid", risky: "Risky" };

const Bubble = ({ children }) => <div className="self-start max-w-[90%] px-3 py-2 text-sm bg-white border border-[#E5E7EB] text-[#002B5C]">{children}</div>;
const Card = ({ children, testId }) => <div className="w-full bg-white border border-[#E5E7EB] p-3 text-[13px]" data-testid={testId}>{children}</div>;
const H = ({ children, className = "" }) => <div className={`text-[11px] uppercase tracking-wider text-[#6B7280] mb-1.5 ${className}`}>{children}</div>;
const Chip = ({ on, onClick, children, disabled }) => (
    <button type="button" onClick={onClick} disabled={disabled}
        className={`text-xs px-3 py-1.5 rounded-full border ${on ? "bg-[#002B5C] text-white border-[#002B5C]" : "bg-white border-[#CBD5E1] hover:border-[#002B5C]"} disabled:opacity-60`}>{children}</button>
);
const Tag = ({ seg }) => <span className={`text-[10px] uppercase tracking-wide px-1.5 ${seg ? "bg-[#F3F0FA] text-[#5B3FA0]" : "bg-[#EEF2FF] text-[#3730A3]"}`}>{seg ? "segment" : "list"}</span>;

function Picker({ lists, sel, setSel, label, other, testId }) {
    const [q, setQ] = useState("");
    const shown = lists.filter((l) => !other.includes(l.id) && (!q || l.name.toLowerCase().includes(q.toLowerCase())));
    const toggle = (id) => setSel(sel.includes(id) ? sel.filter((x) => x !== id) : [...sel, id]);
    return (
        <div data-testid={testId}>
            <H>{label}</H>
            {lists.length > 6 && <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search lists…" className="w-full border border-[#E5E7EB] px-2 py-1 text-xs mb-1 outline-none focus:border-[#002B5C]" />}
            <div className="max-h-48 overflow-y-auto divide-y divide-[#F1F5F9]">
                {shown.map((l) => (
                    <label key={l.id} className="flex items-center gap-2 py-1.5 cursor-pointer">
                        <input type="checkbox" checked={sel.includes(l.id)} onChange={() => toggle(l.id)} className="accent-[#002B5C]" />
                        <span className="truncate">{l.name}</span><Tag seg={l.kind === "segment"} />
                        <span className="ml-auto text-[#6B7280] tabular-nums">{n(l.count)}</span>
                    </label>
                ))}
                {!shown.length && <div className="py-2 text-xs text-[#6B7280]">Nothing matches.</div>}
            </div>
        </div>
    );
}

function Quote({ qt, channel }) {
    const s = qt.steps || {};
    const line = (label, v) => (v ? <><span className="text-xs text-[#6B7280]">− {label}</span><span className="text-xs text-[#6B7280] text-right">−{n(v)}</span></> : null);
    const email = channel === "email";
    const total = email && qt.ses_on && qt.needs_check > 0 ? qt.estimated_cost_inr + qt.check_cost_inr : qt.estimated_cost_inr;
    return (
        <Card testId="asterisk-campaign-quote">
            <H>Audience</H>
            <div className="grid grid-cols-[1fr_auto] gap-x-3 gap-y-0.5 tabular-nums">
                <span>In the ticked lists &amp; segments</span><span className="text-right">{n(s.in_lists)}</span>
                {line("in more than one (counted once)", s.duplicates)}
                {line("in a left-out list or segment", s.left_out)}
                {line(email ? "no marketing consent" : "no WhatsApp consent or number", s.no_consent)}
                {line("unsubscribed / bounced / erased", s.stopped)}
                {line("address quality not ticked", s.not_ticked)}
                <span className="font-semibold text-[#002B5C] border-t border-[#E5E7EB] pt-1 mt-0.5">Will receive it</span>
                <span className="font-semibold text-[#002B5C] border-t border-[#E5E7EB] pt-1 mt-0.5 text-right">{n(qt.total)}</span>
            </div>
            {email && qt.by_status && <div className="text-[11px] text-[#6B7280] mt-1">{Object.entries(qt.by_status).map(([k, v]) => `${k} ${n(v)}`).join(" · ")}</div>}
            <H className="mt-3">Price</H>
            <div className="grid grid-cols-[1fr_auto] gap-x-3 gap-y-1 tabular-nums">
                {email ? (
                    <>
                        <span>Sending — Amazon SES<div className="text-[11px] text-[#6B7280]">$0.10 per 1,000 · ₹{qt.usd_inr} / $</div></span><span className="text-right">{inr(qt.estimated_cost_inr)}</span>
                        {qt.ses_on && qt.needs_check > 0 && (
                            <><span>Mailbox checks on Send<div className="text-[11px] text-[#6B7280]">{n(qt.needs_check)} never checked · {inr(qt.per_check_inr)} each · automatic</div></span>
                                <span className="text-right">≈ {inr(qt.check_cost_inr)}</span></>
                        )}
                    </>
                ) : (
                    <><span>WhatsApp messages<div className="text-[11px] text-[#6B7280]">{n(qt.total)} × ₹{qt.wa_rate} + 18% GST</div></span><span className="text-right">{inr(qt.estimated_cost_inr)}</span></>
                )}
                <span className="font-semibold text-[#002B5C] border-t border-[#E5E7EB] pt-1">Total</span>
                <span className="font-semibold text-[#002B5C] border-t border-[#E5E7EB] pt-1 text-right">≈ {inr(total)}</span>
            </div>
            {email && qt.ses_on && qt.needs_check > qt.checks_left && (
                <div className="text-[11px] text-[#CC0033] mt-1">Only {n(qt.checks_left)} mailbox checks left in this month&apos;s budget — the rest are skipped on Send.</div>
            )}
            <div className="text-[11px] text-[#6B7280] mt-2">Same count and price as the Send screen in Marketing → Campaigns.</div>
        </Card>
    );
}

export default function AsteriskCampaign({ topic }) {
    const [channel, setChannel] = useState("");
    const [opts, setOpts] = useState(null);
    const [inc, setInc] = useState([]);
    const [exc, setExc] = useState([]);
    const [statuses, setStatuses] = useState(["verified", "valid"]);
    const [qt, setQt] = useState(null);
    const [form, setForm] = useState(null);
    const [done, setDone] = useState(null);
    const [busy, setBusy] = useState("");
    const [err, setErr] = useState("");

    useEffect(() => {
        if (!channel) return;
        setOpts(null); setInc([]); setExc([]); setQt(null); setForm(null); setErr("");
        api.get("/admin/assistant/campaign/options", { params: { channel } }).then((r) => setOpts(r.data)).catch((e) => setErr(formatApiError(e)));
    }, [channel]);
    // Any change to who gets it makes the shown price stale: ask again.
    const key = useMemo(() => JSON.stringify([inc, exc, statuses]), [inc, exc, statuses]);
    useEffect(() => { setQt(null); setForm(null); }, [key]);

    const audience = { channel, list_ids: inc, exclude_list_ids: exc, statuses: channel === "email" ? statuses : [] };
    const run = async (what, fn) => { setBusy(what); setErr(""); try { await fn(); } catch (e) { setErr(formatApiError(e)); } finally { setBusy(""); } };
    const getQuote = () => run("quote", async () => {
        setQt((await api.post("/admin/assistant/campaign/quote", audience)).data);
        const s = (await api.post("/admin/assistant/campaign/suggest", { channel, topic })).data;
        setForm({ ...s, template_id: "" });
    });
    const create = () => run("create", async () => {
        setDone((await api.post("/admin/assistant/campaign/create", { ...audience, ...form, template_id: form.template_id || null })).data);
    });
    const locked = !!done;

    return (
        <div className="flex flex-col gap-2.5" data-testid="asterisk-campaign">
            <div className="flex gap-1.5">
                <Chip on={channel === "email"} disabled={locked} onClick={() => setChannel("email")}>Email</Chip>
                <Chip on={channel === "whatsapp"} disabled={locked} onClick={() => setChannel("whatsapp")}>WhatsApp</Chip>
            </div>

            {channel && !opts && !err && <div className="text-xs text-[#6B7280]">Loading your lists…</div>}
            {opts && (
                <>
                    <Bubble>Which lists and segments should it go to?</Bubble>
                    <Card testId="asterisk-campaign-picker">
                        {opts.lists.length === 0 ? <div className="text-xs text-[#6B7280]">No lists yet — import contacts in Marketing → Verify &amp; import first.</div> : (
                            <fieldset disabled={locked} className="space-y-3">
                                <Picker lists={opts.lists} sel={inc} setSel={setInc} other={exc} label="Send to" testId="asterisk-campaign-include" />
                                <Picker lists={opts.lists} sel={exc} setSel={setExc} other={inc} label="Leave out (optional)" testId="asterisk-campaign-exclude" />
                                {channel === "email" && (
                                    <div>
                                        <H>Address quality</H>
                                        <div className="flex flex-wrap gap-1.5">
                                            {opts.statuses.map((k) => (
                                                <Chip key={k} on={statuses.includes(k)} disabled={locked}
                                                    onClick={() => setStatuses(statuses.includes(k) ? statuses.filter((x) => x !== k) : [...statuses, k])}>
                                                    {statuses.includes(k) ? "✓ " : ""}{STATUS_LABEL[k] || k}</Chip>
                                            ))}
                                        </div>
                                    </div>
                                )}
                                <button type="button" onClick={getQuote} disabled={!inc.length || !!busy || (channel === "email" && !statuses.length)} data-testid="asterisk-campaign-quote-btn"
                                    className="bg-[#002B5C] text-white px-3.5 py-2 text-[13px] disabled:opacity-50">{busy === "quote" ? "Counting…" : qt ? "Count again" : "Show audience & price"}</button>
                            </fieldset>
                        )}
                    </Card>
                </>
            )}

            {qt && (
                <>
                    <Bubble>Here&apos;s who it reaches and what it costs.</Bubble>
                    <Quote qt={qt} channel={channel} />
                </>
            )}

            {qt && form && (
                <>
                    <Bubble>{qt.total ? "I've drafted a name" + (channel === "email" ? " and subject" : "") + ". Change anything, then create the draft." : "Nobody would receive this — change the lists above."}</Bubble>
                    {qt.total > 0 && (
                        <Card testId="asterisk-campaign-form">
                            <fieldset disabled={locked} className="space-y-2">
                                <label className="block"><span className="text-[11px] text-[#6B7280]">Campaign name</span>
                                    <input value={form.name} maxLength={120} onChange={(e) => setForm({ ...form, name: e.target.value })} className="w-full border border-[#D1D5DB] px-2 py-1.5 text-[13px]" /></label>
                                {channel === "email" ? (
                                    <>
                                        <label className="block"><span className="text-[11px] text-[#6B7280]">Subject</span>
                                            <input value={form.subject} maxLength={300} onChange={(e) => setForm({ ...form, subject: e.target.value })} className="w-full border border-[#D1D5DB] px-2 py-1.5 text-[13px]" /></label>
                                        <label className="block"><span className="text-[11px] text-[#6B7280]">Preview line</span>
                                            <input value={form.preheader} maxLength={300} onChange={(e) => setForm({ ...form, preheader: e.target.value })} className="w-full border border-[#D1D5DB] px-2 py-1.5 text-[13px]" /></label>
                                        <label className="block"><span className="text-[11px] text-[#6B7280]">Start the content from</span>
                                            <select value={form.template_id} onChange={(e) => setForm({ ...form, template_id: e.target.value })} className="w-full border border-[#D1D5DB] px-2 py-1.5 text-[13px] bg-white">
                                                <option value="">Blank — I&apos;ll build it in Campaigns</option>
                                                {opts.templates.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
                                            </select></label>
                                    </>
                                ) : (
                                    <div className="text-[11px] text-[#6B7280]">Pick the approved WhatsApp template in the campaign, in Marketing → Campaigns.</div>
                                )}
                                {!locked && (
                                    <button type="button" onClick={create} disabled={!!busy || !form.name.trim()} data-testid="asterisk-campaign-create"
                                        className="bg-[#15803D] text-white px-3.5 py-2 text-[13px] disabled:opacity-50">{busy === "create" ? "Creating…" : "Create draft"}</button>
                                )}
                                <div className="text-[11px] text-[#6B7280]">Creates a draft only. Nothing is sent.</div>
                            </fieldset>
                        </Card>
                    )}
                </>
            )}

            {done && (
                <>
                    <div className="w-full bg-[#ECFDF3] border border-[#A7E3BF] text-[#166534] p-2.5 text-[13px]" data-testid="asterisk-campaign-done">
                        ✓ Draft created: <b>{done.name}</b><br />
                        {n(done.total)} recipients · ≈ {inr((done.estimated_cost_inr || 0) + (done.check_cost_inr || 0))} · nothing sent.<br />
                        {/* A full load, not <Link>: AdminMarketing reads ?campaign= once when it mounts,
                            so a client-side hop from the Marketing page itself would not open the draft. */}
                        <a href={`/admin/marketing?campaign=${encodeURIComponent(done.id)}`} className="underline">Open in Marketing → Campaigns →</a>
                    </div>
                    <Bubble>Edit the content, send yourself a test, and press Send there when ready.</Bubble>
                </>
            )}
            {err && <div className="text-xs text-[#CC0033]">{err}</div>}
        </div>
    );
}
