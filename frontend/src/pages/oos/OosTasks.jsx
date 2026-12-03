import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { ChevronRight, Printer, Truck, BookOpen } from "lucide-react";
import { oos, fmtDate } from "../../lib/oos";
import { Due, Empty, card, errText } from "./OosBits";

/* My tasks — the Pending Tasks dashboard. Overdue first, then today, this week.
   "Up for grabs": unassigned work in areas this person can update. */
export default function OosTasks({ me, meta, go, reloadMe }) {
    const [scope, setScope] = useState("mine");
    const [data, setData] = useState(null);
    const load = useCallback(() => oos.tasks(scope).then(setData).catch((e) => { toast.error(errText(e)); setData({ tasks: [], unassigned: [], counts: {}, reprints: [] }); }), [scope]);
    useEffect(() => { load(); }, [load]);
    const seeAll = me.superadmin || ["view", "update"].includes(me.areas?.management);
    const scopes = [["mine", "Mine"], ...(me.team ? [["team", "My team"]] : []), ...(seeAll ? [["all", "Everyone"]] : [])];

    const take = async (t) => {
        try {
            await oos.patchStage(t.id, t.stage, { assignee_id: me.employee_id });
            toast.success("It's yours.");
            load(); reloadMe();
        } catch (e) { toast.error(errText(e)); }
    };
    const open = (t) => (t.kind === "dispatch" ? go("dispatch") : go("pipeline", t.id));
    const c = data?.counts || {};

    return (
        <div className="space-y-5" data-testid="oos-tasks">
            {(data?.reprints || []).map((r) => (
                <div key={r.id} className={`flex gap-3 items-start p-3 border ${r.kind === "reprint" ? "bg-[#FFF8E6] border-[#F0D48A]" : "bg-[#F3F4F6] border-[#E5E7EB]"}`}>
                    <Printer size={20} className="shrink-0 mt-0.5 text-[#8A5A00]" aria-hidden="true" />
                    <div className="text-sm text-[#5B3D00]">
                        <b>{r.kind === "reprint" ? "Gone for reprint" : "Not reprinting"}:</b> {r.book_title}
                        {r.kind === "reprint" && <> · {r.qty} copies · expected {fmtDate(r.expected_on)}</>}
                        {r.note && <div className="text-[#6B5A2E]">{r.note}</div>}
                    </div>
                </div>
            ))}

            {(data?.reminders || []).map((r) => (
                <div key={r.id} role="button" tabIndex={0} onClick={() => go("pipeline", r.id)} onKeyDown={(e) => e.key === "Enter" && go("pipeline", r.id)}
                    className="flex gap-3 items-center p-3 border bg-[#EEF6FF] border-[#B9D6F5] cursor-pointer min-h-[56px]">
                    <BookOpen size={20} className="shrink-0 text-[#0B4A8B]" aria-hidden="true" />
                    <div className="flex-1 text-sm text-[#0B3A6B]"><b>New edition is out:</b> {r.title}. Send the new-edition alert to readers of {r.previous_title || "the old edition"}.</div>
                    <ChevronRight size={18} className="text-[#9CA3AF]" aria-hidden="true" />
                </div>
            ))}

            <div className="flex items-center justify-between gap-3 flex-wrap">
                <h1 className="font-serif text-2xl text-[#002B5C]">{scope === "mine" ? "My tasks" : scope === "team" ? "My team's tasks" : "Everyone's tasks"}</h1>
                {scopes.length > 1 && (
                    <div className="flex border border-[#CBD5E1] bg-white" role="tablist">
                        {scopes.map(([k, l]) => (
                            <button key={k} type="button" role="tab" aria-selected={scope === k} onClick={() => setScope(k)}
                                className={`px-3 min-h-[40px] text-sm ${scope === k ? "bg-[#002B5C] text-white" : "text-[#002B5C]"}`}>{l}</button>
                        ))}
                    </div>
                )}
            </div>

            <div className="grid grid-cols-3 gap-2">
                {[["Overdue", c.overdue, "text-[#A61B1B]"], ["Due today", c.today, "text-[#8A5A00]"], ["This week", c.week, "text-[#002B5C]"]].map(([l, n, cls]) => (
                    <div key={l} className={`${card} p-3`}>
                        <div className="text-xs text-[#6B7280]">{l}</div>
                        <div className={`text-2xl font-medium ${cls}`}>{data ? n || 0 : "–"}</div>
                    </div>
                ))}
            </div>

            {!data ? <p className="text-sm text-[#6B7280]">Loading…</p> : data.tasks.length === 0 ? (
                <Empty>{scope === "mine" ? "Nothing assigned to you right now." : "No open tasks here."}</Empty>
            ) : (
                <ul className={`${card} divide-y divide-[#E5E7EB]`}>
                    {data.tasks.map((t) => <TaskRow key={`${t.kind}-${t.id}`} t={t} onOpen={() => open(t)} showWho={scope !== "mine"} />)}
                </ul>
            )}

            {data && data.unassigned.length > 0 && (
                <section>
                    <h2 className="text-sm font-medium text-[#002B5C] mb-2">Up for grabs in your areas ({data.unassigned.length})</h2>
                    <ul className={`${card} divide-y divide-[#E5E7EB]`}>
                        {data.unassigned.map((t) => (
                            <TaskRow key={`${t.kind}-${t.id}`} t={t} onOpen={() => open(t)}
                                action={t.kind === "stage" && me.employee_id ? <button type="button" onClick={(e) => { e.stopPropagation(); take(t); }}
                                    className="text-sm border border-[#002B5C] text-[#002B5C] px-3 min-h-[36px]">Take it</button> : null} />
                        ))}
                    </ul>
                </section>
            )}
            <p className="text-xs text-[#6B7280]">{meta.stages.length} stages per book. Tasks come from each title's current stage and from open B2B dispatch requests.</p>
        </div>
    );
}

function TaskRow({ t, onOpen, showWho, action }) {
    const I = t.kind === "dispatch" ? Truck : BookOpen;
    return (
        <li>
            <div role="button" tabIndex={0} onClick={onOpen} onKeyDown={(e) => e.key === "Enter" && onOpen()}
                className="flex items-center gap-3 px-3 py-3 min-h-[60px] cursor-pointer hover:bg-[#F8FAFC]">
                <I size={18} className="shrink-0 text-[#6B7280]" aria-hidden="true" />
                <div className="flex-1 min-w-0">
                    <div className="text-sm text-[#002B5C] truncate"><b className="font-medium">{t.stage_label}</b> · {t.title}</div>
                    <div className="mt-1 flex items-center gap-2 flex-wrap">
                        <Due due={t.due} urgency={t.urgency} />
                        {showWho && <span className="text-xs text-[#6B7280]">{t.assignee || "Unassigned"}</span>}
                    </div>
                </div>
                {action || <ChevronRight size={18} className="text-[#9CA3AF]" aria-hidden="true" />}
            </div>
        </li>
    );
}
