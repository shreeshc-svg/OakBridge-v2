import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { ChevronRight, Printer, Truck, BookOpen, ClipboardCheck, Plus } from "lucide-react";
import { oos, fmtDate, canDo } from "../../lib/oos";
import { Due, Empty, Label, MoreTimeSheet, Sheet, askReason, btnGhost, btnPrimary, card, errText, input, useNotifyAsk } from "./OosBits";

/* My tasks — the Pending Tasks dashboard. Overdue first, then today, this week.
   "Up for grabs": unassigned work in areas this person can update. */
export default function OosTasks({ me, meta, people, go, reloadMe, taskId }) {
    const [scope, setScope] = useState("mine");
    const [data, setData] = useState(null);
    const load = useCallback(() => oos.tasks(scope).then(setData).catch((e) => { toast.error(errText(e)); setData({ tasks: [], unassigned: [], counts: {}, reprints: [] }); }), [scope]);
    useEffect(() => { load(); }, [load]);
    const seeAll = canDo(me, "management", "view");
    const canCreate = canDo(me, "create_tasks");
    const [creating, setCreating] = useState(false);
    const [openTodo, setOpenTodo] = useState(taskId || null);   // ?task=<id> from an email link
    useEffect(() => { if (taskId) setOpenTodo(taskId); }, [taskId]);
    const closeTodo = useCallback(() => setOpenTodo(null), []);
    const scopes = [["mine", "Mine"], ...(me.team ? [["team", "My team"]] : []), ...(seeAll ? [["all", "Everyone"]] : [])];

    const take = async (t) => {
        try {
            await oos.patchStage(t.id, t.stage, { assignee_id: me.employee_id });
            toast.success("It's yours.");
            load(); reloadMe();
        } catch (e) { toast.error(errText(e)); }
    };
    const open = (t) => (t.kind === "dispatch" ? go("dispatch") : t.kind === "todo" ? setOpenTodo(t.id) : go("pipeline", t.id));
    const c = data?.counts || {};
    const [ext, setExt] = useState({ to_decide: [], mine: [] });
    const loadExt = useCallback(() => oos.extensions().then(setExt).catch(() => {}), []);
    useEffect(() => { loadExt(); }, [loadExt, data]);
    const decide = async (e, approve) => {
        const note = window.prompt(approve ? `Approve moving “${e.label}” to ${fmtDate(e.new_due)}? Add a note (optional).` : `Refuse more time for “${e.label}”? Say why (optional).`, "");
        if (note === null) return;
        try { await oos.decideMoreTime(e.id, approve, note); toast.success(approve ? "Approved — they've been told." : "Refused — they've been told."); load(); loadExt(); }
        catch (err) { toast.error(errText(err)); }
    };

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
                <h1 className="font-serif text-2xl text-[#002B5C] flex-1">{scope === "mine" ? "My tasks" : scope === "team" ? "My team's tasks" : "Everyone's tasks"}</h1>
                {canCreate && <button type="button" onClick={() => setCreating(true)} className={btnPrimary} data-testid="oos-new-task"><Plus size={16} />New task</button>}
                {scopes.length > 1 && (
                    <div className="flex border border-[#CBD5E1] bg-white" role="tablist">
                        {scopes.map(([k, l]) => (
                            <button key={k} type="button" role="tab" aria-selected={scope === k} onClick={() => setScope(k)}
                                className={`px-3 min-h-[40px] text-sm ${scope === k ? "bg-[#002B5C] text-white" : "text-[#002B5C]"}`}>{l}</button>
                        ))}
                    </div>
                )}
            </div>

            {ext.to_decide.length > 0 && (
                <section className="border border-[#B9D6F5] bg-[#EEF6FF] p-3 space-y-2" data-testid="oos-more-time-requests">
                    <h2 className="text-sm font-medium text-[#0B3A6B]">Asking for more time ({ext.to_decide.length})</h2>
                    {ext.to_decide.map((e) => (
                        <div key={e.id} className="bg-white border border-[#D6E4F5] p-3 text-sm">
                            <div className="text-[#002B5C]"><b className="font-medium">{e.requested_by_name}</b> · {e.label}</div>
                            <div className="text-xs text-[#4B5563] mt-0.5">{fmtDate(e.current_due)} → <b>{fmtDate(e.new_due)}</b> · “{e.reason}”</div>
                            <div className="grid grid-cols-2 gap-2 mt-2">
                                <button type="button" onClick={() => decide(e, false)} className={btnGhost}>Refuse</button>
                                <button type="button" onClick={() => decide(e, true)} className={btnPrimary}>Approve</button>
                            </div>
                        </div>
                    ))}
                </section>
            )}
            {ext.mine.filter((e) => e.status === "pending").map((e) => (
                <p key={e.id} className="text-xs text-[#4B5563] bg-white border border-[#E5E7EB] p-2">You asked to move “{e.label}” to {fmtDate(e.new_due)} — waiting for a decision.</p>
            ))}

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
            <p className="text-xs text-[#6B7280]">{meta.stages.length} stages per book. Tasks come from each title's current stage, open B2B dispatch requests and tasks people give you.</p>
            {creating && <TodoForm people={people} me={me} meta={meta} onClose={() => setCreating(false)} onDone={() => { setCreating(false); load(); reloadMe(); }} />}
            {openTodo && <TodoSheet id={openTodo} me={me} meta={meta} people={people} go={go} onClose={closeTodo} onChange={() => { load(); reloadMe(); }} />}
        </div>
    );
}

function TaskRow({ t, onOpen, showWho, action }) {
    const I = t.kind === "dispatch" ? Truck : t.kind === "todo" ? ClipboardCheck : BookOpen;
    return (
        <li>
            <div role="button" tabIndex={0} onClick={onOpen} onKeyDown={(e) => e.key === "Enter" && onOpen()}
                className="flex items-center gap-3 px-3 py-3 min-h-[60px] cursor-pointer hover:bg-[#F8FAFC]">
                <I size={18} className="shrink-0 text-[#6B7280]" aria-hidden="true" />
                <div className="flex-1 min-w-0">
                    <div className="text-sm text-[#002B5C] truncate"><b className="font-medium">{t.stage_label}</b> · {t.title}</div>
                    <div className="mt-1 flex items-center gap-2 flex-wrap">
                        <Due due={t.due} urgency={t.urgency} lateDays={t.late_days} />
                        {showWho && <span className="text-xs text-[#6B7280]">{t.assignee || "Unassigned"}</span>}
                    </div>
                </div>
                {action || <ChevronRight size={18} className="text-[#9CA3AF]" aria-hidden="true" />}
            </div>
        </li>
    );
}

/* Tasks made by people (Dec 2026): what, who, when, priority, optional book.
   Before it's saved, the pop-up asks how to tell the assignee — urgent tasks
   default to "Email now", others to the 10 am mail. */
function TodoForm({ people, me, meta, onClose, onDone, initial }) {
    const inDays = (n) => new Date(Date.now() + n * 86400000).toISOString().slice(0, 10);
    const [f, setF] = useState(initial || { what: "", category: "", details: "", assignee_id: "", due: inDays(3), priority: "normal" });
    const [book, setBook] = useState(null);
    const [busy, setBusy] = useState(false);
    const [ask, notifyUi] = useNotifyAsk();
    const set = (k, v) => setF((x) => ({ ...x, [k]: v }));
    // Any active employee can be given a task (Dec 2026) — no OOS access or
    // tester tick needed: the task lets them open OOS, where they see only
    // their own tasks. That's said next to their name.
    const who = people || [];
    const save = async () => {
        if (f.what.trim().length < 3) { toast.error("Say what needs doing."); return; }
        if (!f.category) { toast.error("Pick what it's about."); return; }
        if (!f.due) { toast.error("Every task needs a due date."); return; }
        if (!f.assignee_id) { toast.error("Pick who it's for."); return; }
        const p = who.find((x) => x.id === f.assignee_id);
        const notify = f.assignee_id === me.employee_id ? "none"
            : await ask({ name: p?.name, urgent: f.priority === "urgent", what: `New task: ${f.what.trim()}${f.due ? `, due ${fmtDate(f.due)}` : ""}.` });
        if (notify === null) return;
        setBusy(true);
        try {
            await oos.createTodo({ ...f, due: f.due || null, title_id: book?.oos_id || null, notify });
            toast.success("Task created.");
            onDone();
        } catch (e) { toast.error(errText(e)); } finally { setBusy(false); }
    };
    return (
        <Sheet title="New task" onClose={onClose}
            footer={<><button type="button" onClick={onClose} className={`${btnGhost} flex-1`}>Cancel</button><button type="button" disabled={busy} onClick={save} className={`${btnPrimary} flex-1`}>{busy ? "Saving…" : "Create task"}</button></>}>
            <label className="block"><Label>What needs doing</Label><input value={f.what} onChange={(e) => set("what", e.target.value)} className={input} placeholder="Chase the cover proof from the designer" /></label>
            <div><Label>About</Label>
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-1.5" role="radiogroup" aria-label="What the task is about">
                    {Object.entries(meta?.task_categories || {}).map(([k, l]) => (
                        <button key={k} type="button" role="radio" aria-checked={f.category === k} onClick={() => set("category", k)}
                            className={`min-h-[44px] px-2 text-sm border text-left ${f.category === k ? "border-[#002B5C] bg-[#002B5C] text-white" : "border-[#CBD5E1] bg-white"}`}>{l}</button>
                    ))}
                </div>
            </div>
            <label className="block"><Label hint="optional">Details</Label><textarea rows={3} value={f.details} onChange={(e) => set("details", e.target.value)} className={`${input} py-2`} /></label>
            <label className="block"><Label>For</Label>
                <select value={f.assignee_id} onChange={(e) => set("assignee_id", e.target.value)} className={input}>
                    <option value="">Pick a person</option>
                    {who.map((p) => (
                        <option key={p.id} value={p.id}>
                            {p.name}{p.designation ? ` · ${p.designation}` : ""}{!p.member ? " — will see only their tasks" : ""}
                        </option>
                    ))}
                </select>
                <span className="block text-xs text-[#6B7280] mt-1">
                    Anyone can be given a task. People without OOS access get the email and can open OOS to see and finish just their tasks.
                </span>
            </label>
            <div className="grid grid-cols-2 gap-2">
                <label className="block"><Label>Due</Label><input type="date" required value={f.due} onChange={(e) => set("due", e.target.value)} className={input} /></label>
                <div><Label>Priority</Label>
                    <div className="grid grid-cols-2 border border-[#CBD5E1]">
                        {[["normal", "Normal"], ["urgent", "Urgent"]].map(([k, l]) => (
                            <button key={k} type="button" aria-pressed={f.priority === k} onClick={() => set("priority", k)}
                                className={`min-h-[44px] text-sm ${f.priority === k ? (k === "urgent" ? "bg-[#CC0033] text-white" : "bg-[#002B5C] text-white") : "bg-white"}`}>{l}</button>
                        ))}
                    </div>
                </div>
            </div>
            <TitlePicker value={book} onPick={setBook} />
            {notifyUi}
        </Sheet>
    );
}

/** Pick a book that's in OOS (optional link for a task). */
function TitlePicker({ value, onPick }) {
    const [rows, setRows] = useState(null);
    const [q, setQ] = useState("");
    useEffect(() => { oos.titles("active").then(setRows).catch(() => setRows([])); }, []);
    if (value) {
        return <div><Label>Book</Label><div className="flex items-center gap-2 border border-[#CBD5E1] px-3 py-2 bg-[#F8FAFC]"><span className="flex-1 text-sm">{value.title}</span>
            <button type="button" onClick={() => onPick(null)} className="text-sm underline p-2 -m-2">Remove</button></div></div>;
    }
    const t = q.trim().toLowerCase();
    const shown = t.length < 2 ? [] : (rows || []).filter((r) => r.title.toLowerCase().includes(t)).slice(0, 6);
    return (
        <div><Label hint="optional">Book in OOS</Label>
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search a title in progress" className={input} />
            {shown.length > 0 && <ul className="border border-t-0 border-[#CBD5E1] divide-y divide-[#E5E7EB] bg-white">
                {shown.map((r) => <li key={r.id}><button type="button" onClick={() => onPick({ oos_id: r.id, title: r.title })} className="w-full text-left px-3 py-2.5 min-h-[44px] text-sm hover:bg-[#F5F7FA]">{r.title}</button></li>)}
            </ul>}
        </div>
    );
}

function TodoSheet({ id, me, meta, people, go, onClose, onChange }) {
    const [d, setD] = useState(null);
    const [note, setNote] = useState("");
    const [ask, notifyUi] = useNotifyAsk();
    const [asking, setAsking] = useState(false);
    const load = useCallback(() => oos.todo(id).then(setD).catch((e) => { toast.error(errText(e)); onClose(); }), [id, onClose]);
    useEffect(() => { load(); }, [load]);
    if (!d) return null;
    const act = async (fn, ok) => { try { await fn(); if (ok) toast.success(ok); load(); onChange(); } catch (e) { toast.error(errText(e)); } };
    const reassign = async (v) => {
        if (!v || v === d.assignee_id) return;
        const p = (people || []).find((x) => x.id === v);
        const notify = v === me.employee_id ? "none" : await ask({ name: p?.name, urgent: d.priority === "urgent", what: `Task: ${d.what}.` });
        if (notify === null) return;
        act(() => oos.patchTodo(id, { assignee_id: v, notify }), "Reassigned.");
    };
    const changeDue = async (v) => {
        if (!v || v === d.due) return;
        const reason = askReason(d.due, v);
        if (!reason) return;
        const notify = d.assignee_id === me.employee_id ? "none" : await ask({ name: d.assignee, urgent: d.priority === "urgent", what: `Due date moves to ${fmtDate(v)}: ${reason}` });
        if (notify === null) return;
        act(() => oos.patchTodo(id, { due: v, reason, notify }), "Due date changed.");
    };
    return (
        <Sheet title={d.priority === "urgent" ? "Urgent task" : "Task"} onClose={onClose}
            footer={d.status === "open" ? (d.can_close && <button type="button" onClick={() => act(() => oos.todoDone(id), "Done.")} className={`${btnPrimary} flex-1`}>Mark done</button>)
                : (d.can_edit && <button type="button" onClick={() => act(() => oos.todoReopen(id), "Reopened.")} className={`${btnGhost} flex-1`}>Reopen</button>)}>
            <div>
                <div className="text-lg text-[#002B5C] font-medium">{d.what}</div>
                {d.category && <span className="inline-block mt-1 text-[11px] px-2 py-0.5 bg-[#EEF2F7] text-[#334155]">{(meta?.task_categories || {})[d.category] || d.category}</span>}
                {d.details && <p className="text-sm text-[#374151] whitespace-pre-line mt-1">{d.details}</p>}
                <p className="text-xs text-[#6B7280] mt-2">From {d.created_by} · {fmtDate(d.created_at)}{d.status === "done" ? ` · done by ${d.done_by}` : ""}</p>
                {d.title_id && <button type="button" onClick={() => { onClose(); go("pipeline", d.title_id); }} className="text-sm underline mt-1">Book: {d.title_name}</button>}
            </div>
            {d.can_edit && d.status === "open" ? (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    <label className="block"><Label>For</Label>
                        <select value={d.assignee_id} onChange={(e) => reassign(e.target.value)} className={input}>
                            {(people || []).map((p) => <option key={p.id} value={p.id}>{p.name}{!p.member ? " — will see only their tasks" : ""}</option>)}
                        </select></label>
                    <label className="block"><Label>Due</Label><input type="date" value={d.due || ""} onChange={(e) => changeDue(e.target.value)} className={input} /></label>
                </div>
            ) : <p className="text-sm">For <b className="font-medium">{d.assignee || "—"}</b>{d.due ? ` · due ${fmtDate(d.due)}` : ""}</p>}
            <section>
                <Label>Notes</Label>
                {d.can_close && (
                    <div className="flex gap-2 mb-2">
                        <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Add a note" className={input} />
                        <button type="button" onClick={() => note.trim() && act(() => oos.todoNote(id, note.trim()).then(() => setNote("")))} className={btnPrimary}>Add</button>
                    </div>
                )}
                <ol className="space-y-2 text-sm">{[...(d.notes || [])].reverse().map((n) => (
                    <li key={n.at + n.text}><span className="text-xs text-[#6B7280]">{new Date(n.at).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })} · {n.by}</span><div>{n.text}</div></li>
                ))}</ol>
            </section>
            {d.status === "open" && d.assignee_id === me.employee_id && (
                <button type="button" onClick={() => setAsking(true)} className={`${btnGhost} w-full`}>Ask for more time</button>
            )}
            {(d.due_history || []).length > 0 && (
                <details className="text-xs text-[#4B5563]"><summary className="cursor-pointer min-h-[36px] flex items-center">Due date moved {d.due_history.length} time{d.due_history.length === 1 ? "" : "s"}</summary>
                    <ul className="space-y-1 pl-1">{d.due_history.map((h) => <li key={h.at}>{fmtDate(h.from)} → {fmtDate(h.to)} · {h.reason} — {h.by}</li>)}</ul></details>
            )}
            {d.status === "done" && <p className="text-xs text-[#6B7280]">{d.late_days ? `Finished ${d.late_days} working day${d.late_days === 1 ? "" : "s"} late.` : "Finished on time."}</p>}
            {asking && <MoreTimeSheet kind="todo" refId={id} currentDue={d.due} label={`Task · ${d.what}`} onClose={() => setAsking(false)} onDone={() => { setAsking(false); load(); onChange(); }} />}
            {me.superadmin && <button type="button" onClick={() => window.confirm("Delete this task? It's hidden from everyone (kept in the records).") && act(() => oos.deleteTodo(id), "Deleted.").then(onClose)}
                className="text-sm text-[#CC0033] underline">Delete task</button>}
            {notifyUi}
        </Sheet>
    );
}
