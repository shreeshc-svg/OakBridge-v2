import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { ArrowLeft, Check, Circle, CircleDot, Lock, MinusCircle, FileUp, FileText } from "lucide-react";
import { oos, fmtDate, canDo } from "../../lib/oos";
import { BookPicker, Due, Label, MoreTimeSheet, PersonSelect, askReason, btnGhost, btnPrimary, card, errText, input, useNotifyAsk } from "./OosBits";

/* One title: where it is in the 13 stages, the current stage's checklist and
   details (the "gate"), every stage's record, and the timeline. Phone first:
   one column; the current stage comes right after the progress bar. */
export default function OosTitle({ id, me, meta, people, go, reloadMe }) {
    const [data, setData] = useState(null);
    const load = useCallback(() => oos.title(id).then(setData).catch((e) => { toast.error(errText(e)); go("pipeline"); }), [id, go]);
    useEffect(() => { load(); }, [load]);
    if (!data) return <p className="text-sm text-[#6B7280]">Loading…</p>;
    const t = data.title;
    const S = Object.fromEntries(meta.stages.map((s) => [s.key, s]));
    const can = (key, need = "update") => canDo(me, key, need);
    const cur = t.current && t.status === "active" ? S[t.current] : null;
    const idx = cur ? meta.stages.findIndex((s) => s.key === cur.key) : -1;
    const refresh = (d) => { if (d?.title) setData(d); else load(); reloadMe(); };

    return (
        <div className="space-y-5" data-testid="oos-title">
            <button type="button" onClick={() => go("pipeline")} className="inline-flex items-center gap-1 text-sm text-[#002B5C] min-h-[40px]"><ArrowLeft size={16} />Pipeline</button>
            <div>
                <h1 className="font-serif text-2xl md:text-3xl text-[#002B5C] leading-tight">{t.title}</h1>
                <p className="text-sm text-[#4B5563] mt-1">{[meta.types[t.type]?.label, t.authors, t.category, (t.formats || []).join(" + ")].filter(Boolean).join(" · ")}</p>
                {t.previous_title && <p className="text-xs text-[#6B7280] mt-0.5">New edition of {t.previous_title}</p>}
                {t.status !== "active" && <p className="mt-2 inline-block text-xs px-2 py-1 bg-[#EEF2F7] text-[#334155]">{t.status === "done" ? `Completed ${fmtDate(t.completed_on)}` : `Stopped ${fmtDate(t.stopped_on)}`}</p>}
            </div>

            <div>
                <div className="grid gap-[3px]" style={{ gridTemplateColumns: "repeat(13, minmax(0, 1fr))" }} aria-hidden="true">
                    {meta.stages.map((s) => {
                        const st = t.stages[s.key]?.status;
                        const late = s.key === t.current && t.status === "active" && t.stages[s.key]?.due && t.stages[s.key].due < new Date().toISOString().slice(0, 10);
                        return <div key={s.key} className={`h-2 rounded-sm ${st === "done" ? "bg-[#16A34A]" : st === "not_needed" ? "bg-[#D1D5DB]" : st === "active" ? (late ? "bg-[#CC0033]" : "bg-[#F5B841]") : "bg-[#E5E7EB]"}`} />;
                    })}
                </div>
                <p className="text-sm text-[#002B5C] mt-2">{cur ? <>Stage {idx + 1} of 13: <b>{cur.label}</b></> : t.status === "done" ? "All stages done." : "Stopped."}</p>
            </div>

            {t.edition_alert === "pending" && (
                <div className="p-3 border bg-[#EEF6FF] border-[#B9D6F5] text-sm text-[#0B3A6B] space-y-2" data-testid="oos-edition-alert">
                    <div><b>Send the new-edition alert.</b> This edition is available — tell the people who wished for or bought {t.previous_title || "the old edition"}.</div>
                    <div className="flex flex-wrap gap-2">
                        {(can("available") || can("management")) && <a href="/admin/marketing/wishlists" className={btnGhost}>Open Wishlists (send alert)</a>}
                        {(can("available") || can("management")) && (
                            <button type="button" className={btnPrimary} onClick={() => oos.editionAlertDone(t.id).then(() => { toast.success("Marked sent."); load(); }).catch((e) => toast.error(errText(e)))}>Alert sent</button>
                        )}
                    </div>
                </div>
            )}

            {cur && t.stages[cur.key]?.restricted && (
                <section className={`${card} p-4 flex items-center gap-3 text-sm text-[#4B5563]`} data-testid="oos-current-restricted">
                    <Lock size={18} aria-hidden="true" />This title is at <b className="font-medium">{cur.label}</b>, which is restricted for you.
                </section>
            )}
            {cur && !t.stages[cur.key]?.restricted && <CurrentStage t={t} s={cur} gate={data.gate?.[cur.key] || []} book={data.listing_book} me={me} meta={meta} people={people} can={can} onChange={refresh} />}

            <section>
                <h2 className="text-sm font-medium text-[#002B5C] mb-2">All stages</h2>
                <ol className={`${card} divide-y divide-[#E5E7EB]`}>
                    {meta.stages.map((s, i) => <StageRow key={s.key} i={i} s={s} rec={t.stages[s.key] || {}} t={t} can={can} />)}
                </ol>
            </section>

            <Timeline id={t.id} events={data.events} me={me} onAdded={load} />

            <TitleAdmin t={t} me={me} can={can} go={go} onChange={load} />
        </div>
    );
}

function CurrentStage({ t, s, gate, book, me, people, can, onChange }) {
    const rec = t.stages[s.key];
    const area = s.key;   // each stage is its own section
    const canEdit = can(area);
    const canAssign = can(area) || can("management");
    const [ask, notifyUi] = useNotifyAsk();
    // Before someone is told about an assignment / new due date: now, 10 am mail, or no email.
    const tell = async (personId, what) => {
        const p = (people || []).find((x) => x.id === personId);
        if (!p || personId === me.employee_id) return "none";
        return ask({ name: p.name, what });
    };
    const assign = async (v) => {
        if (!v) return act(() => oos.patchStage(t.id, s.key, { clear_assignee: true }), "Unassigned.");
        const notify = await tell(v, `They're being assigned “${s.label}” for ${t.title}.`);
        if (notify === null) return null;
        return act(() => oos.patchStage(t.id, s.key, { assignee_id: v, notify }), "Assigned.");
    };
    const setDue = async (due) => {
        if (!due || due === rec.due) return null;
        const reason = askReason(rec.due, due);          // every move is explained and kept
        if (!reason) return null;
        const notify = rec.assignee_id ? await tell(rec.assignee_id, `The due date of “${s.label}” moves to ${fmtDate(due)}: ${reason}`) : "none";
        if (notify === null) return null;
        return act(() => oos.patchStage(t.id, s.key, { due, reason, notify }), "Due date changed.");
    };
    const [asking, setAsking] = useState(false);
    const mine = rec.assignee_id && rec.assignee_id === me.employee_id;
    const [checks, setChecks] = useState(rec.checks || []);
    const [fields, setFields] = useState(rec.fields || {});
    const [pick, setPick] = useState(book || null);
    const [busy, setBusy] = useState(false);
    useEffect(() => { setChecks(rec.checks || []); setFields(rec.fields || {}); setPick(book || null); }, [rec, book]);
    const dirty = JSON.stringify(checks) !== JSON.stringify(rec.checks || []) ||
        s.fields.some((f) => f.type !== "file" && (fields[f.key] ?? null) !== (rec.fields?.[f.key] ?? null));

    const act = async (fn, ok) => {
        setBusy(true);
        try { const d = await fn(); if (ok) toast.success(ok); onChange(d); } catch (e) { toast.error(errText(e)); } finally { setBusy(false); }
    };
    const body = () => ({ checks, fields: Object.fromEntries(s.fields.filter((f) => f.type !== "file").map((f) => [f.key, fields[f.key] ?? null])) });
    const save = () => act(() => oos.patchStage(t.id, s.key, body()), "Saved.");
    const done = () => act(async () => {
        if (dirty) await oos.patchStage(t.id, s.key, body());
        return oos.stageDone(t.id, s.key);
    }, `${s.label} done.`);
    const optional = (t.type && s.key === "agreement" && t.type === "new_edition");

    return (
        <section className={`${card} p-4 space-y-4 border-t-4 !border-t-[#F5B841]`} data-testid="oos-current-stage">
            <div className="flex items-start justify-between gap-3">
                <div>
                    <div className="text-xs uppercase tracking-wider text-[#6B7280]">Current stage</div>
                    <h2 className="text-lg font-medium text-[#002B5C]">{s.label}</h2>
                </div>
                <Due due={rec.due} urgency={rec.due ? (rec.due < new Date().toISOString().slice(0, 10) ? "overdue" : rec.due === new Date().toISOString().slice(0, 10) ? "today" : "later") : "none"} />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div><Label>Assigned to</Label>
                    {canAssign ? <PersonSelect people={people} area={area} value={rec.assignee_id} onChange={assign} />
                        : <div className="text-sm min-h-[44px] flex items-center">{rec.assignee || "Unassigned"}</div>}
                </div>
                <label className="block"><Label hint={`target ${s.days} days`}>Due</Label>
                    {canAssign ? <input type="date" value={rec.due || ""} onChange={(e) => setDue(e.target.value)} className={input} />
                        : <div className="text-sm min-h-[44px] flex items-center">{fmtDate(rec.due)}</div>}
                </label>
            </div>

            {s.checks.length > 0 && (
                <fieldset className="space-y-1"><legend className="text-sm font-medium text-[#002B5C] mb-1">Checklist</legend>
                    {s.checks.map((c, i) => (
                        <label key={c} className="flex items-center gap-3 min-h-[44px] px-2 -mx-2 hover:bg-[#F8FAFC] cursor-pointer">
                            <input type="checkbox" className="w-5 h-5 accent-[#002B5C]" disabled={!canEdit} checked={checks.includes(i)}
                                onChange={(e) => setChecks(e.target.checked ? [...checks, i].sort() : checks.filter((x) => x !== i))} />
                            <span className="text-[15px]">{c}</span>
                        </label>
                    ))}
                </fieldset>
            )}

            {s.fields.map((f) => (
                <FieldInput key={f.key} f={f} t={t} value={fields[f.key]} canEdit={canEdit} me={me} can={can} pick={pick}
                    onPick={(b) => { setPick(b); setFields((x) => ({ ...x, book_id: b?.id || null })); }}
                    onChange={(v) => setFields((x) => ({ ...x, [f.key]: v }))} onUploaded={onChange} />
            ))}

            {gate.length > 0 && (
                <div className="text-sm bg-[#FFF8E6] border border-[#F0D48A] p-3 text-[#5B3D00]">
                    <b>Before this can be marked done:</b>
                    <ul className="list-disc pl-5 mt-1">{gate.map((g) => <li key={g}>{g}</li>)}</ul>
                    {dirty && <p className="mt-1 text-xs">Unsaved changes may already cover some of these.</p>}
                </div>
            )}

            {canEdit ? (
                <div className="grid grid-cols-2 gap-2">
                    <button type="button" disabled={busy || !dirty} onClick={save} className={btnGhost}>Save</button>
                    <button type="button" disabled={busy} onClick={done} className={btnPrimary}><Check size={16} />Mark done</button>
                    {optional && can(s.key) && (
                        <button type="button" disabled={busy} onClick={() => window.confirm("Mark the agreement not needed (same terms as the current edition)?") && act(() => oos.stageSkip(t.id, s.key), "Marked not needed.")}
                            className={`${btnGhost} col-span-2`}>Not needed (same terms)</button>
                    )}
                </div>
            ) : <p className="text-xs text-[#6B7280]">You can view this stage. Updating it needs update access to {s.label}.</p>}
            {mine && (
                <button type="button" onClick={() => setAsking(true)} className={`${btnGhost} w-full`} data-testid="oos-more-time">Ask for more time</button>
            )}
            {(rec.due_history || []).length > 0 && (
                <details className="text-xs text-[#4B5563]"><summary className="cursor-pointer min-h-[36px] flex items-center">Due date moved {rec.due_history.length} time{rec.due_history.length === 1 ? "" : "s"}</summary>
                    <ul className="space-y-1 pl-1">{rec.due_history.map((h) => <li key={h.at}>{fmtDate(h.from)} → {fmtDate(h.to)} · {h.reason} — {h.by}</li>)}</ul>
                </details>
            )}
            {asking && <MoreTimeSheet kind="stage" refId={t.id} currentDue={rec.due} label={`${s.label} · ${t.title}`} onClose={() => setAsking(false)} onDone={() => { setAsking(false); onChange(); }} />}
            {notifyUi}
        </section>
    );
}

function FieldInput({ f, t, value, canEdit, can, pick, onPick, onChange, onUploaded }) {
    const [busy, setBusy] = useState(false);
    if (f.type === "file") {
        const has = value && (value.present || value.path);
        const upload = async (file) => {
            if (!file) return;
            setBusy(true);
            try { onUploaded(await oos.uploadAgreement(t.id, file)); toast.success("Agreement uploaded."); } catch (e) { toast.error(errText(e)); } finally { setBusy(false); }
        };
        return (
            <div><Label>{f.label}</Label>
                {has && (can("agreements", "view")
                    ? <button type="button" onClick={() => oos.openAgreement(t.id).catch((e) => toast.error(errText(e)))} className={`${btnGhost} w-full`}><FileText size={16} />Open {value.name || "agreement"}</button>
                    : <div className="text-sm flex items-center gap-2 min-h-[44px] text-[#4B5563]"><Lock size={14} />Uploaded — visible to Agreements access only</div>)}
                {can("agreements") && (
                    <label className={`${btnGhost} w-full mt-2 cursor-pointer`}><FileUp size={16} />{busy ? "Uploading…" : has ? "Replace PDF" : "Upload signed PDF"}
                        <input type="file" accept="application/pdf" hidden onChange={(e) => { upload(e.target.files?.[0]); e.target.value = ""; }} /></label>
                )}
            </div>
        );
    }
    if (f.type === "book") {
        return <div><Label>{f.label}</Label>{canEdit ? <BookPicker value={pick} onPick={onPick} /> : <div className="text-sm">{pick?.title || "—"}</div>}</div>;
    }
    if (f.type === "check") {
        return (
            <label className="flex items-center gap-3 min-h-[44px] cursor-pointer">
                <input type="checkbox" className="w-5 h-5 accent-[#002B5C]" disabled={!canEdit} checked={!!value} onChange={(e) => onChange(e.target.checked)} />
                <span className="text-[15px]">{f.label}</span>
            </label>
        );
    }
    return (
        <label className="block"><Label hint={f.req ? null : "optional"}>{f.label}</Label>
            <input type={f.type === "date" ? "date" : f.type === "number" ? "number" : "text"} inputMode={f.type === "number" ? "decimal" : undefined}
                value={value ?? ""} disabled={!canEdit} onChange={(e) => onChange(e.target.value === "" ? null : e.target.value)} className={input} />
        </label>
    );
}

function StageRow({ i, s, rec, t, can }) {
    const [open, setOpen] = useState(false);
    const st = rec.status;
    const Icon = st === "done" ? Check : st === "active" ? CircleDot : st === "not_needed" ? MinusCircle : Circle;
    // Green done · yellow current · red current and past its due date · grey not yet / not needed.
    const late = st === "active" && t.status === "active" && rec.due && rec.due < new Date().toISOString().slice(0, 10);
    const color = st === "done" ? "text-[#16A34A]" : late ? "text-[#CC0033]" : st === "active" ? "text-[#B4750F]" : "text-[#9CA3AF]";
    const shown = s.fields.filter((f) => rec.fields?.[f.key] != null && f.type !== "file" && f.type !== "book");
    if (rec.restricted) {
        return (
            <li className="flex items-center gap-3 px-3 min-h-[52px] bg-[#F9FAFB]">
                <Icon size={18} className={`shrink-0 ${st === "done" ? "text-[#16A34A]" : "text-[#9CA3AF]"}`} aria-hidden="true" />
                <span className="flex-1 text-sm text-[#6B7280]">{i + 1}. {s.label}</span>
                <span className="text-xs text-[#6B7280] inline-flex items-center gap-1"><Lock size={12} />Restricted</span>
            </li>
        );
    }
    return (
        <li>
            <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} className="w-full flex items-center gap-3 px-3 min-h-[52px] text-left">
                <Icon size={18} className={`shrink-0 ${color}`} aria-hidden="true" />
                <span className={`flex-1 text-sm ${st === "pending" ? "text-[#6B7280]" : "text-[#002B5C]"}`}>{i + 1}. {s.label}</span>
                <span className={`text-xs ${late ? "text-[#A61B1B] font-medium" : "text-[#6B7280]"}`}>{st === "done" ? `Done ${fmtDate(rec.done_on)}` : st === "not_needed" ? "Not needed" : late ? `Late — was due ${fmtDate(rec.due)}` : st === "active" ? "In progress" : ""}</span>
            </button>
            {open && st !== "pending" && (
                <div className="px-10 pb-3 text-xs text-[#4B5563] space-y-0.5">
                    {rec.done_by && <div>Done by {rec.done_by}{st === "done" ? (rec.late_days ? ` — ${rec.late_days} day${rec.late_days === 1 ? "" : "s"} late` : " — on time") : ""}</div>}
                    {(rec.due_history || []).map((h) => <div key={h.at}>Due moved {fmtDate(h.from)} → {fmtDate(h.to)}: {h.reason}</div>)}
                    {rec.assignee && <div>Assigned to {rec.assignee}</div>}
                    {shown.map((f) => <div key={f.key}>{f.label}: <b className="font-medium">{f.type === "check" ? (rec.fields[f.key] ? "Yes" : "No") : String(rec.fields[f.key])}</b></div>)}
                    {s.key === "agreement" && rec.fields?.agreement_file && !can("agreements", "view") && <div className="flex items-center gap-1"><Lock size={12} />Agreement on file</div>}
                </div>
            )}
        </li>
    );
}

function Timeline({ id, events, me, onAdded }) {
    const [text, setText] = useState("");
    const canNote = me.superadmin || Object.values(me.sections || {}).includes("update");
    const add = async () => {
        if (!text.trim()) return;
        try { await oos.note(id, text.trim()); setText(""); onAdded(); } catch (e) { toast.error(errText(e)); }
    };
    return (
        <section>
            <h2 className="text-sm font-medium text-[#002B5C] mb-2">Timeline</h2>
            {canNote && (
                <div className="flex gap-2 mb-3">
                    <input value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => e.key === "Enter" && add()} placeholder="Add an update" className={input} />
                    <button type="button" onClick={add} className={btnPrimary}>Add</button>
                </div>
            )}
            <ol className="space-y-3">
                {events.map((e) => (
                    <li key={e.id} className="text-sm">
                        <div className="text-xs text-[#6B7280]">{new Date(e.at).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })} · {e.by}</div>
                        <div className={e.kind === "note" ? "text-[#111827]" : e.by === "System" ? "text-[#0B4A8B]" : "text-[#4B5563]"}>{e.text}</div>
                    </li>
                ))}
            </ol>
        </section>
    );
}

function TitleAdmin({ t, me, can, go, onChange }) {
    if (!can("management") && !me.superadmin) return null;
    const stop = async () => {
        const why = window.prompt("Why is this title being stopped? (shown on the timeline)");
        if (why === null) return;
        try { await oos.stop(t.id, why); toast.success("Stopped."); onChange(); } catch (e) { toast.error(errText(e)); }
    };
    const del = async () => {
        if (!window.confirm(`Delete “${t.title}” from OOS? It is hidden from everyone (kept in the records).`)) return;
        try { await oos.deleteTitle(t.id); toast.success("Deleted."); go("pipeline"); } catch (e) { toast.error(errText(e)); }
    };
    return (
        <div className="flex flex-wrap gap-2 pt-2 border-t border-[#E5E7EB]">
            {t.status === "active" && can("management") && <button type="button" onClick={stop} className={btnGhost}>Stop title</button>}
            {t.status === "stopped" && can("management") && <button type="button" onClick={() => oos.resume(t.id).then(onChange).catch((e) => toast.error(errText(e)))} className={btnGhost}>Restart</button>}
            {me.superadmin && <button type="button" onClick={del} className={`${btnGhost} !text-[#CC0033] !border-[#F3B4C0]`}>Delete</button>}
        </div>
    );
}
