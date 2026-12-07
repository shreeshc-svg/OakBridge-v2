import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { ChevronRight, EyeOff, FlaskConical, Lock, Rocket } from "lucide-react";
import { oos } from "../../lib/oos";
import { Label, PersonSelect, Sheet, btnGhost, btnPrimary, card, errText, input, useNotifyAsk } from "./OosBits";

/* Super admin only (the server checks too): who sees OOS (hidden → trial →
   live), who may see / update which area, and each stage's target days and
   default owner. */
const MODES = [
    ["hidden", "Hidden", EyeOff, "Only super admins can open OOS. No My OOS button for employees."],
    ["trial", "Trial", FlaskConical, "Every employee gets My OOS and sees what you allow below. Emails go only to the testers you pick (and anyone given a task). Everything made now is marked Trial."],
    ["live", "Live", Rocket, "Every employee gets My OOS and sees what you allow below. Emails go to everyone with access."],
];
const LEVEL_TONE = { view: "bg-[#EEF2F7] text-[#334155]", update: "bg-[#E7F6EC] text-[#166534]" };

export default function OosSettings({ meta, reloadMe }) {
    const [s, setS] = useState(null);
    const [people, setPeople] = useState([]);
    const [edit, setEdit] = useState(null);
    const [golive, setGolive] = useState(false);
    const load = useCallback(() => Promise.all([oos.settings(), oos.people()]).then(([a, b]) => { setS(a); setPeople(b); }).catch((e) => toast.error(errText(e))), []);
    useEffect(() => { load(); }, [load]);
    if (!s) return <p className="text-sm text-[#6B7280]">Loading…</p>;

    const save = async (body, ok = "Saved.") => {
        try { setS(await oos.saveSettings(body)); toast.success(ok); reloadMe(); oos.people().then(setPeople); } catch (e) { toast.error(errText(e)); }
    };
    const setMode = (m) => {
        if (m === s.mode) return;
        if (m === "live") { setGolive(true); return; }
        if (m === "hidden" && !window.confirm("Hide OOS from every employee? Super admins keep access; nothing is deleted.")) return;
        save({ mode: m }, m === "hidden" ? "OOS hidden from employees." : "Trial started.");
    };
    const toggleTester = (id) => save({ testers: s.testers.includes(id) ? s.testers.filter((x) => x !== id) : [...s.testers, id] });
    const trialCount = Object.values(s.trial_records || {}).reduce((a, b) => a + b, 0);

    return (
        <div className="space-y-6" data-testid="oos-settings">
            <h1 className="font-serif text-2xl text-[#002B5C]">Settings</h1>

            <section className="space-y-2">
                <h2 className="text-sm font-medium text-[#002B5C]">Who can open OOS</h2>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2" role="radiogroup">
                    {MODES.map(([k, l, I, d]) => (
                        <button key={k} type="button" role="radio" aria-checked={s.mode === k} onClick={() => setMode(k)}
                            className={`text-left p-3 border min-h-[72px] ${s.mode === k ? "border-[#002B5C] bg-[#EEF2F7]" : "border-[#CBD5E1] bg-white"}`}>
                            <span className="flex items-center gap-2 text-sm font-medium text-[#002B5C]"><I size={16} />{l}{s.mode === k && <span className="text-[10px] uppercase tracking-wider text-[#166534]">· current</span>}</span>
                            <span className="block text-xs text-[#4B5563] mt-1">{d}</span>
                        </button>
                    ))}
                </div>
                {s.mode === "trial" && (
                    <div className={`${card} p-3`}>
                        <div className="text-sm font-medium text-[#002B5C] mb-1">Testers ({s.testers.length})</div>
                        <p className="text-xs text-[#6B7280] mb-2">Testers get OOS emails during the Trial (everyone else can still open OOS). {trialCount > 0 && `${trialCount} trial record(s) so far.`}</p>
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-4">
                            {people.map((p) => (
                                <label key={p.id} className="flex items-center gap-3 min-h-[44px] cursor-pointer">
                                    <input type="checkbox" className="w-5 h-5 accent-[#002B5C]" checked={s.testers.includes(p.id)} onChange={() => toggleTester(p.id)} />
                                    <span className="text-sm">{p.name}<span className="text-[#6B7280]">{p.designation ? ` · ${p.designation}` : ""}</span></span>
                                </label>
                            ))}
                        </div>
                    </div>
                )}
            </section>

            <section className="space-y-2">
                <h2 className="text-sm font-medium text-[#002B5C]">Access by person</h2>
                <p className="text-xs text-[#6B7280]">For each pipeline stage and section: Hidden = shows as “Restricted”, View = can see, Update = can change. Only super admins can delete.</p>
                <ul className={`${card} divide-y divide-[#E5E7EB]`}>
                    {people.map((p) => {
                        const sec = p.sections || {};
                        const stageKeys = meta.stages.map((x) => x.key);
                        const nUpd = stageKeys.filter((k) => sec[k] === "update").length;
                        const nView = stageKeys.filter((k) => sec[k] === "view").length;
                        const others = Object.entries(sec).filter(([k, v]) => !stageKeys.includes(k) && v !== "none");
                        return (
                            <li key={p.id}>
                                <button type="button" onClick={() => setEdit(p)} className="w-full text-left flex items-center gap-3 px-3 py-3 min-h-[56px] hover:bg-[#F8FAFC]">
                                    <div className="flex-1 min-w-0">
                                        <div className="text-sm text-[#002B5C]">{p.name}{p.tester && <span className="ml-2 text-[10px] uppercase tracking-wider text-[#8A5A00]">Tester</span>}</div>
                                        <div className="flex flex-wrap gap-1 mt-1">
                                            {nUpd + nView + others.length === 0 ? <span className="text-xs text-[#9CA3AF]">No access</span> : <>
                                                {(nUpd + nView) > 0 && <span className="text-[11px] px-1.5 py-0.5 rounded bg-[#EEF2F7] text-[#334155]">Stages: {nUpd} update · {nView} view · {13 - nUpd - nView} hidden</span>}
                                                {others.map(([a, v]) => <span key={a} className={`text-[11px] px-1.5 py-0.5 rounded ${LEVEL_TONE[v]}`}>{(meta.sections[a] || a).split(" (")[0]} · {v}</span>)}
                                            </>}
                                        </div>
                                    </div>
                                    <ChevronRight size={18} className="text-[#9CA3AF]" aria-hidden="true" />
                                </button>
                            </li>
                        );
                    })}
                </ul>
            </section>

            <DailyEmail s={s} save={save} />

            <Stages meta={meta} s={s} people={people} onSave={(stages) => save({ stages }, "Stage settings saved.")} />

            {edit && <AccessSheet p={edit} meta={meta} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); load(); }} />}
            {golive && <GoLive s={s} onClose={() => setGolive(false)} onDone={() => { setGolive(false); load(); reloadMe(); }} />}
        </div>
    );
}

const LEVEL_LABEL = { none: "Hidden", view: "View", update: "Update" };

function AccessSheet({ p, meta, onClose, onSaved }) {
    const [sec, setSec] = useState({ ...(p.sections || {}) });
    const [busy, setBusy] = useState(false);
    const [ask, notifyUi] = useNotifyAsk();
    const stageKeys = meta.stages.map((x) => x.key);
    const otherKeys = Object.keys(meta.sections).filter((k) => !stageKeys.includes(k));
    const setAllStages = (v) => setSec((x) => ({ ...x, ...Object.fromEntries(stageKeys.map((k) => [k, v])) }));
    const save = async () => {
        const notify = await ask({ name: p.name, what: "They'll be told their OOS access changed (which sections)." });
        if (notify === null) return;
        setBusy(true);
        try { await oos.setAccess(p.id, sec, notify); toast.success(`Access saved for ${p.name}.`); onSaved(); } catch (e) { toast.error(errText(e)); } finally { setBusy(false); }
    };
    const Row = ({ k, label, onOff }) => (
        <div>
            <Label>{label}</Label>
            <div className={`grid ${onOff ? "grid-cols-2" : "grid-cols-3"} border border-[#CBD5E1]`} role="radiogroup" aria-label={label}>
                {(onOff ? ["none", "update"] : ["none", "view", "update"]).map((v) => (
                    <button key={v} type="button" role="radio" aria-checked={(sec[k] || "none") === v} onClick={() => setSec({ ...sec, [k]: v })}
                        className={`min-h-[44px] text-sm ${(sec[k] || "none") === v ? (v === "none" ? "bg-[#6B7280] text-white" : "bg-[#002B5C] text-white") : "bg-white text-[#002B5C]"}`}>
                        {onOff ? (v === "none" ? "No" : "Yes") : LEVEL_LABEL[v]}
                    </button>
                ))}
            </div>
        </div>
    );
    return (
        <Sheet title={p.name} onClose={onClose}
            footer={<><button type="button" onClick={onClose} className={`${btnGhost} flex-1`}>Cancel</button><button type="button" disabled={busy} onClick={save} className={`${btnPrimary} flex-1`}>Save</button></>}>
            <div className="flex flex-wrap items-center gap-2 text-sm">
                <span className="font-medium text-[#002B5C]">Pipeline stages</span>
                <span className="text-xs text-[#6B7280]">all at once:</span>
                {["none", "view", "update"].map((v) => <button key={v} type="button" onClick={() => setAllStages(v)} className="border border-[#CBD5E1] px-2.5 min-h-[36px] text-xs">{LEVEL_LABEL[v]}</button>)}
            </div>
            {meta.stages.map((st, i) => <Row key={st.key} k={st.key} label={`${i + 1}. ${st.label}`} />)}
            <div className="text-sm font-medium text-[#002B5C] pt-2 border-t border-[#E5E7EB]">Other sections</div>
            {otherKeys.map((k) => <Row key={k} k={k} label={meta.sections[k]} onOff={k === "create_tasks"} />)}
            <p className="text-xs text-[#6B7280] flex items-center gap-1"><Lock size={12} />Hidden stages show as “Restricted” to them — no names, dates or details.</p>
            {notifyUi}
        </Sheet>
    );
}

function Stages({ meta, s, people, onSave }) {
    const [rows, setRows] = useState(s.stage_settings);
    useEffect(() => { setRows(s.stage_settings); }, [s.stage_settings]);
    const set = (k, f, v) => setRows((r) => ({ ...r, [k]: { ...r[k], [f]: v } }));
    const save = () => onSave(Object.fromEntries(Object.entries(rows).map(([k, v]) => [k, { days: Number(v.days) || undefined, owner: v.owner || null }])));
    return (
        <section className="space-y-2">
            <h2 className="text-sm font-medium text-[#002B5C]">Stages: target days and default owner</h2>
            <p className="text-xs text-[#6B7280]">When a stage starts it goes to its default owner, due after its target days (working days, if “Count working days” is on). The owner must have update access to that stage's area.</p>
            <ul className={`${card} divide-y divide-[#E5E7EB]`}>
                {meta.stages.map((st, i) => (
                    <li key={st.key} className="p-3 grid grid-cols-1 sm:grid-cols-[1fr_96px_220px] gap-2 items-center">
                        <div className="text-sm text-[#002B5C]">{i + 1}. {st.label}</div>
                        <label className="flex items-center gap-2 sm:block"><span className="text-xs text-[#6B7280] sm:hidden w-24">Target days</span>
                            <input type="number" inputMode="numeric" min="1" max="365" value={rows[st.key]?.days ?? ""} onChange={(e) => set(st.key, "days", e.target.value)} className={input} aria-label={`${st.label} target days`} /></label>
                        <PersonSelect people={people} area={st.key} value={rows[st.key]?.owner} onChange={(v) => set(st.key, "owner", v)} label={`${st.label} default owner`} />
                    </li>
                ))}
            </ul>
            <button type="button" onClick={save} className={btnPrimary}>Save stage settings</button>
        </section>
    );
}

function GoLive({ s, onClose, onDone }) {
    const [clear, setClear] = useState(false);
    const [busy, setBusy] = useState(false);
    const n = s.trial_records || {};
    const go = async () => {
        setBusy(true);
        try { const r = await oos.goLive(clear); toast.success(clear ? `Live. Trial records cleared: ${Object.values(r.cleared).reduce((a, b) => a + b, 0)}.` : "OOS is live."); onDone(); }
        catch (e) { toast.error(errText(e)); } finally { setBusy(false); }
    };
    return (
        <Sheet title="Go live" onClose={onClose}
            footer={<><button type="button" onClick={onClose} className={`${btnGhost} flex-1`}>Not yet</button><button type="button" disabled={busy} onClick={go} className={`${btnPrimary} flex-1`}><Rocket size={16} />Go live</button></>}>
            <p className="text-sm">Everyone you've given access to will see <b>My OOS</b> and can open it.</p>
            <label className="flex items-start gap-3 cursor-pointer min-h-[44px]">
                <input type="checkbox" className="w-5 h-5 mt-0.5 accent-[#002B5C]" checked={clear} onChange={(e) => setClear(e.target.checked)} />
                <span className="text-sm">Clear the trial records first — {n.oos_titles || 0} title(s), {n.oos_dispatch || 0} dispatch request(s), {n.oos_reprints || 0} notice(s).
                    <span className="block text-xs text-[#6B7280]">They're hidden, not erased, so they can be recovered.</span></span>
            </label>
            <p className="text-xs text-[#6B7280]">You can switch back to Hidden or Trial at any time.</p>
        </Sheet>
    );
}

/* R3: the 10 am email (each person's overdue + due-today tasks) and escalation
   (tasks N+ days late → that person's manager in the HRM, or Management). Hidden
   mode sends nothing; trial mode emails testers only. Preview shows exactly
   who would get what today; "Send me a test" sends it all to you alone. */
function DailyEmail({ s, save }) {
    const [days, setDays] = useState(s.escalate_after);
    const [rep, setRep] = useState(s.escalate_repeat);
    useEffect(() => { setRep(s.escalate_repeat); }, [s.escalate_repeat]);
    const [plan, setPlan] = useState(null);
    const [busy, setBusy] = useState(false);
    useEffect(() => { setDays(s.escalate_after); }, [s.escalate_after]);
    const preview = () => oos.dailyPreview().then(setPlan).catch((e) => toast.error(errText(e)));
    const test = async () => {
        setBusy(true);
        try { const r = await oos.dailyTest(); toast.success(r.note || `Sent to you: ${r.sent.digest} task email(s), ${r.sent.escalations} escalation(s).`); }
        catch (e) { toast.error(errText(e)); } finally { setBusy(false); }
    };
    const Toggle = ({ on, label, hint, onChange }) => (
        <label className="flex items-start gap-3 min-h-[44px] cursor-pointer">
            <input type="checkbox" className="w-5 h-5 mt-0.5 accent-[#002B5C]" checked={on} onChange={(e) => onChange(e.target.checked)} />
            <span className="text-sm">{label}<span className="block text-xs text-[#6B7280]">{hint}</span></span>
        </label>
    );
    return (
        <section className="space-y-2">
            <h2 className="text-sm font-medium text-[#002B5C]">Emails</h2>
            <div className={`${card} p-3 space-y-2`}>
                <Toggle on={s.notify} onChange={(v) => save({ notify: v })} label="Updates to each person"
                    hint="Assignments, new tasks, due-date and access changes. Whoever makes the change picks: email now (urgent), in the 10 am mail, or no email." />
                <Toggle on={s.digest} onChange={(v) => save({ digest: v })} label="10 am mail" hint="Each person gets their overdue and due-today tasks, plus the updates saved for 10 am." />
                <Toggle on={s.escalate} onChange={(v) => save({ escalate: v })} label="Escalate late work"
                    hint="Work this many days late goes to the person's manager (HRM), or to Management if they have none — once, then a reminder every few days." />
                {s.escalate && (
                    <div className="pl-8 space-y-2">
                        <div className="flex items-center gap-2 flex-wrap">
                            <span className="text-sm">Escalate at</span>
                            <input type="number" inputMode="numeric" min="1" max="30" value={days} onChange={(e) => setDays(e.target.value)} className={`${input} !w-20`} aria-label="Days late before escalating" />
                            <span className="text-sm">days late</span>
                            {Number(days) !== s.escalate_after && <button type="button" onClick={() => save({ escalate_after: Number(days) })} className={btnGhost}>Save</button>}
                        </div>
                        <div className="flex items-center gap-2 flex-wrap">
                            <span className="text-sm">then remind every</span>
                            <input type="number" inputMode="numeric" min="0" max="30" value={rep} onChange={(e) => setRep(e.target.value)} className={`${input} !w-20`} aria-label="Remind every N days" />
                            <span className="text-sm">days (0 = once only)</span>
                            {Number(rep) !== s.escalate_repeat && <button type="button" onClick={() => save({ escalate_repeat: Number(rep) })} className={btnGhost}>Save</button>}
                        </div>
                    </div>
                )}
                <Toggle on={s.working_days} onChange={(v) => save({ working_days: v })} label="Count working days"
                    hint="Target days, “days late” and escalation skip weekly offs and company holidays from the HRM calendar." />
                <p className="text-xs text-[#6B7280]">{s.mode === "hidden" ? "OOS is hidden, so no daily emails go out." : s.mode === "trial" ? "Trial: only testers (and people given a task) get these." : "Live: everyone with access gets these."}
                    {s.last_daily && ` Last run: ${s.last_daily}.`}</p>
                <div className="flex flex-wrap gap-2">
                    <button type="button" onClick={preview} className={btnGhost}>Preview today's emails</button>
                    <button type="button" disabled={busy} onClick={test} className={btnGhost}>{busy ? "Sending…" : "Send me a test"}</button>
                </div>
                {plan && (
                    <div className="text-sm space-y-2 border-t border-[#E5E7EB] pt-2">
                        {plan.digest.length === 0 && plan.escalations.length === 0 && <p className="text-[#6B7280]">Nobody would get an email today.</p>}
                        {plan.digest.map((d) => (
                            <details key={`d-${d.email}`}><summary className="cursor-pointer min-h-[36px]">{d.name} — {d.tasks.length} task(s){d.updates?.length ? `, ${d.updates.length} update(s)` : ""}</summary>
                                <ul className="pl-5 list-disc text-xs text-[#4B5563]">{d.tasks.map((t) => <li key={t}>{t}</li>)}{(d.updates || []).map((u) => <li key={u} className="text-[#0B4A8B]">{u}</li>)}</ul></details>
                        ))}
                        {plan.escalations.map((d) => (
                            <details key={`e-${d.email}`}><summary className="cursor-pointer min-h-[36px] text-[#A61B1B]">Escalation to {d.name} — {d.tasks.length}</summary>
                                <ul className="pl-5 list-disc text-xs text-[#4B5563]">{d.tasks.map((t) => <li key={t}>{t}</li>)}</ul></details>
                        ))}
                    </div>
                )}
            </div>
        </section>
    );
}
