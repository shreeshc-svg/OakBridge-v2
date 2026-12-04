import React, { useEffect, useState } from "react";
import { toast } from "sonner";
import { oos } from "../../lib/oos";
import { card, errText } from "./OosBits";

/* Where books get stuck (R3): per stage — titles there now, how many are
   late, how long they've waited, and how long the stage really took over the
   last 90 days against its target — and per person. Management + super admin. */
export default function OosReports() {
    const [r, setR] = useState(null);
    useEffect(() => { oos.reports().then(setR).catch((e) => toast.error(errText(e))); }, []);
    if (!r) return <p className="text-sm text-[#6B7280]">Loading…</p>;
    const busiest = [...r.stages].sort((a, b) => b.overdue - a.overdue || b.now - a.now)[0];
    return (
        <div className="space-y-5" data-testid="oos-reports">
            <h1 className="font-serif text-2xl text-[#002B5C]">Reports</h1>
            <div className="grid grid-cols-3 gap-2">
                <div className={`${card} p-3`}><div className="text-xs text-[#6B7280]">In progress</div><div className="text-2xl font-medium text-[#002B5C]">{r.titles.active}</div></div>
                <div className={`${card} p-3`}><div className="text-xs text-[#6B7280]">Completed, 90 days</div><div className="text-2xl font-medium text-[#002B5C]">{r.titles.done_90d}</div></div>
                <div className={`${card} p-3`}><div className="text-xs text-[#6B7280]">Late now</div><div className="text-2xl font-medium text-[#A61B1B]">{r.stages.reduce((a, s) => a + s.overdue, 0)}</div></div>
            </div>
            {busiest && busiest.overdue > 0 && (
                <p className="text-sm bg-[#FDECEC] border border-[#F3B4B4] text-[#7A1717] p-3">Most late work is at <b>{busiest.label}</b>: {busiest.overdue} title(s) past their due date.</p>
            )}
            <section>
                <h2 className="text-sm font-medium text-[#002B5C] mb-2">By stage</h2>
                <ul className={`${card} divide-y divide-[#E5E7EB]`}>
                    {r.stages.map((s, i) => s.restricted ? (
                        <li key={s.key} className="p-3 text-sm text-[#6B7280]">{i + 1}. {s.label} · Restricted</li>
                    ) : (
                        <li key={s.key} className="p-3">
                            <div className="flex items-baseline justify-between gap-2">
                                <span className="text-sm text-[#002B5C]">{i + 1}. {s.label}</span>
                                <span className="text-sm"><b className="font-medium">{s.now}</b> now{s.overdue > 0 && <span className="text-[#A61B1B]"> · {s.overdue} late</span>}</span>
                            </div>
                            <div className="text-xs text-[#6B7280] mt-0.5">
                                Target {s.target} days
                                {s.avg_waiting != null && <> · waiting {s.avg_waiting} days on average</>}
                                {s.avg_took != null && <> · took <span className={s.slow ? "text-[#A61B1B] font-medium" : ""}>{s.avg_took} days</span> on average ({s.done_90d} done in 90 days)</>}
                                {s.on_time?.rate != null && <> · <span className={s.on_time.rate < 80 ? "text-[#A61B1B] font-medium" : "text-[#166534]"}>{s.on_time.rate}% on time</span></>}
                                {s.moves > 0 && <> · due date moved {s.moves}×</>}
                            </div>
                        </li>
                    ))}
                </ul>
            </section>
            <section>
                <h2 className="text-sm font-medium text-[#002B5C] mb-2">By person</h2>
                {r.people.length === 0 ? <p className="text-sm text-[#6B7280]">No open stages.</p> : (
                    <ul className={`${card} divide-y divide-[#E5E7EB]`}>
                        {r.people.map((p) => (
                            <li key={p.id || "none"} className="px-3 py-2.5 flex justify-between text-sm">
                                <span className={p.id ? "text-[#002B5C]" : "text-[#6B7280] italic"}>{p.name}</span>
                                <span className="text-right">{p.open} open{p.overdue > 0 && <span className="text-[#A61B1B]"> · {p.overdue} late</span>}
                                    {p.on_time?.rate != null && <span className={`block text-xs ${p.on_time.rate < 80 ? "text-[#A61B1B]" : "text-[#166534]"}`}>{p.on_time.rate}% on time ({p.on_time.on_time}/{p.on_time.done}, 90 days)</span>}</span>
                            </li>
                        ))}
                    </ul>
                )}
            </section>
            <p className="text-xs text-[#6B7280]">Book stages only; dispatch requests are on the Dispatch tab.</p>
        </div>
    );
}
