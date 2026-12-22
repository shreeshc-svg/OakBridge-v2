import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { api, formatApiError } from "../../lib/api";

/*
 * Marketing → Campaigns → "Book emails, every two weeks" (backend/book_emails.py).
 *
 * One good book email per reader type each fortnight. This panel only PREPARES
 * three drafts; each is opened, checked and sent by a person like any campaign.
 * The audience grows by itself (about 1,000 → 2,500 → 5,000 → everyone) while
 * bounces stay low. Which list is which reader is guessed from its name and can
 * be set by hand under "Who is in each type".
 */
const URL = "/admin/marketing/book-emails";
const n = (v) => Number(v || 0).toLocaleString("en-IN");
const day = (d) => new Date(d).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
const btn = "px-4 py-2 text-sm disabled:opacity-50";

export default function BookEmails({ onOpen, onMade }) {
    const [d, setD] = useState(null);
    const [busy, setBusy] = useState(false);
    const load = useCallback(() => api.get(URL).then((r) => setD(r.data)).catch((e) => toast.error(formatApiError(e))), []);
    useEffect(() => { load(); }, [load]);
    if (!d) return null;
    const w = d.next.wave - 1;
    const open = !!d.last?.open;
    const run = async (fn) => { setBusy(true); try { await fn(); } catch (e) { toast.error(formatApiError(e)); } finally { setBusy(false); } };
    const make = () => run(async () => {
        if (!window.confirm(`Prepare ${d.types.filter((t) => t.next_book).length} drafts, one for each type of reader (about ${n(d.next.people)} people in all)?\n\nNothing is sent. You check and send each one yourself.`)) return;
        const r = (await api.post(`${URL}/drafts`)).data;
        toast.success(`${r.campaigns.length} drafts are ready in the list below.`);
        await load();
        onMade?.();
    });
    const setType = (id, type) => run(async () => { await api.put(`${URL}/lists/${id}`, { type }); await load(); });
    const setAuto = (on) => run(async () => { await api.put(`${URL}/auto`, { on }); setD((x) => ({ ...x, auto: on })); });
    return (
        <section className="bg-white border border-[#E5E7EB] p-4 space-y-3" data-testid="mk-book-emails">
            <div className="flex flex-wrap items-start gap-3">
                <div className="flex-1 min-w-[240px]">
                    <h3 className="font-serif text-lg text-[#002B5C]">Book emails, every two weeks</h3>
                    <p className="text-xs text-[#4B5563]">One main book and one button for each type of reader. Drafts only: you check and send them.</p>
                </div>
                <button type="button" className={`${btn} bg-[#002B5C] text-white`} disabled={busy || open} onClick={make} data-testid="mk-book-emails-make">
                    {busy ? "Working…" : "Prepare the next drafts"}</button>
            </div>
            {d.last && (
                <div className="text-sm border border-[#E5E7EB] bg-[#F5F7FA] p-3" data-testid="mk-book-emails-last">
                    <b>Book email {d.last.no}</b>{" "}
                    {open ? "is waiting for you. Send or delete these before preparing the next." : d.last.sent ? `went to ${n(d.last.sent)} people, ${n(d.last.bounced)} bounced.` : "wasn't sent."}
                    <ul className="mt-1 space-y-0.5">
                        {d.last.campaigns.map((c) => (
                            <li key={c.id}><button type="button" className="underline text-[#002B5C] text-left" onClick={() => onOpen(c.id)}>{c.name}</button> <span className="text-xs text-[#6B7280]">{c.status}</span></li>
                        ))}
                    </ul>
                </div>
            )}
            <div className="overflow-x-auto">
                <table className="w-full text-sm min-w-[520px]">
                    <thead><tr className="text-left text-xs text-[#6B7280] border-b"><th className="py-1.5 pr-3 font-medium">Reader</th><th className="pr-3 font-medium text-right">Next email</th><th className="pr-3 font-medium text-right">All subscribed</th><th className="font-medium">Main book</th></tr></thead>
                    <tbody>{d.types.map((t) => (
                        <tr key={t.key} className="border-b border-[#F3F4F6]"><td className="py-1.5 pr-3 font-medium text-[#002B5C]">{t.label}</td>
                            <td className="pr-3 text-right tabular-nums">{n(t.people[w])}</td><td className="pr-3 text-right tabular-nums text-[#6B7280]">{n(t.people[t.people.length - 1])}</td>
                            <td>{t.next_book || <span className="text-[#B4750F]">No unused book with a cover, price and 10 copies</span>}</td></tr>
                    ))}</tbody>
                </table>
            </div>
            <p className="text-xs text-[#4B5563]">Step {d.next.wave} of {d.last_wave}: {d.next.why}{d.next.due ? ` Next one due ${day(d.next.due)}.` : ""}</p>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={d.auto} disabled={busy} onChange={(e) => setAuto(e.target.checked)} data-testid="mk-book-emails-auto" />
                Prepare the next drafts by itself {d.every_days} days after each round is sent, and alert me</label>
            <details className="text-sm">
                <summary className="cursor-pointer text-[#002B5C]">Who is in each type</summary>
                <p className="text-xs text-[#4B5563] my-2">What someone bought decides first, then their lists. Everyone else is a curious reader. Nobody is in two types.</p>
                <div className="max-h-72 overflow-y-auto divide-y divide-[#F3F4F6]">
                    {d.lists.map((l) => (
                        <label key={l.id} className="flex items-center gap-3 py-1.5"><span className="flex-1 truncate">{l.name}</span>
                            <select className="border border-[#E5E7EB] px-2 py-1 text-xs bg-white" value={l.set} disabled={busy} onChange={(e) => setType(l.id, e.target.value)}>
                                <option value="">By its name: {(d.types.find((t) => t.key === l.guess) || { label: "curious readers" }).label.toLowerCase()}</option>
                                {d.types.map((t) => <option key={t.key} value={t.key}>{t.label}</option>)}
                            </select></label>
                    ))}
                </div>
            </details>
        </section>
    );
}
