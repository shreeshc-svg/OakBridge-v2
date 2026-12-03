import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { ChevronRight, EyeOff, FlaskConical, Rocket } from "lucide-react";
import { oos } from "../../lib/oos";
import { Label, PersonSelect, Sheet, btnGhost, btnPrimary, card, errText, input } from "./OosBits";

/* Super admin only (the server checks too): who sees OOS (hidden → trial →
   live), who may see / update which area, and each stage's target days and
   default owner. */
const MODES = [
    ["hidden", "Hidden", EyeOff, "Only super admins can open OOS."],
    ["trial", "Trial", FlaskConical, "Super admins and the testers you pick. Everything made now is marked Trial."],
    ["live", "Live", Rocket, "Everyone you've given access to."],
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
                        <p className="text-xs text-[#6B7280] mb-2">They also need access below. {trialCount > 0 && `${trialCount} trial record(s) so far.`}</p>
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
                <p className="text-xs text-[#6B7280]">View = can see; Update = can change. Only super admins can delete. Contracts = can open signed agreements.</p>
                <ul className={`${card} divide-y divide-[#E5E7EB]`}>
                    {people.map((p) => {
                        const areas = Object.entries(p.areas || {}).filter(([, v]) => v !== "none");
                        return (
                            <li key={p.id}>
                                <button type="button" onClick={() => setEdit(p)} className="w-full text-left flex items-center gap-3 px-3 py-3 min-h-[56px] hover:bg-[#F8FAFC]">
                                    <div className="flex-1 min-w-0">
                                        <div className="text-sm text-[#002B5C]">{p.name}{p.tester && <span className="ml-2 text-[10px] uppercase tracking-wider text-[#8A5A00]">Tester</span>}</div>
                                        <div className="flex flex-wrap gap-1 mt-1">
                                            {areas.length ? areas.map(([a, v]) => <span key={a} className={`text-[11px] px-1.5 py-0.5 rounded ${LEVEL_TONE[v]}`}>{meta.areas[a]} · {v}</span>)
                                                : <span className="text-xs text-[#9CA3AF]">No access</span>}
                                        </div>
                                    </div>
                                    <ChevronRight size={18} className="text-[#9CA3AF]" aria-hidden="true" />
                                </button>
                            </li>
                        );
                    })}
                </ul>
            </section>

            <Stages meta={meta} s={s} people={people} onSave={(stages) => save({ stages }, "Stage settings saved.")} />

            {edit && <AccessSheet p={edit} meta={meta} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); load(); }} />}
            {golive && <GoLive s={s} onClose={() => setGolive(false)} onDone={() => { setGolive(false); load(); reloadMe(); }} />}
        </div>
    );
}

function AccessSheet({ p, meta, onClose, onSaved }) {
    const [areas, setAreas] = useState({ ...(p.areas || {}) });
    const [busy, setBusy] = useState(false);
    const save = async () => {
        setBusy(true);
        try { await oos.setAccess(p.id, areas); toast.success(`Access saved for ${p.name}.`); onSaved(); } catch (e) { toast.error(errText(e)); } finally { setBusy(false); }
    };
    return (
        <Sheet title={p.name} onClose={onClose}
            footer={<><button type="button" onClick={onClose} className={`${btnGhost} flex-1`}>Cancel</button><button type="button" disabled={busy} onClick={save} className={`${btnPrimary} flex-1`}>Save</button></>}>
            {Object.entries(meta.areas).map(([a, l]) => (
                <div key={a}>
                    <Label>{l}</Label>
                    <div className="grid grid-cols-3 border border-[#CBD5E1]" role="radiogroup" aria-label={l}>
                        {["none", "view", "update"].map((v) => (
                            <button key={v} type="button" role="radio" aria-checked={(areas[a] || "none") === v} onClick={() => setAreas({ ...areas, [a]: v })}
                                className={`min-h-[44px] text-sm capitalize ${(areas[a] || "none") === v ? "bg-[#002B5C] text-white" : "bg-white text-[#002B5C]"}`}>{v}</button>
                        ))}
                    </div>
                </div>
            ))}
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
            <p className="text-xs text-[#6B7280]">When a stage starts it goes to its default owner, due after its target days. The owner must have update access to that stage's area.</p>
            <ul className={`${card} divide-y divide-[#E5E7EB]`}>
                {meta.stages.map((st, i) => (
                    <li key={st.key} className="p-3 grid grid-cols-1 sm:grid-cols-[1fr_96px_220px] gap-2 items-center">
                        <div className="text-sm text-[#002B5C]">{i + 1}. {st.label}<span className="block text-xs text-[#6B7280]">{meta.areas[st.area]}</span></div>
                        <label className="flex items-center gap-2 sm:block"><span className="text-xs text-[#6B7280] sm:hidden w-24">Target days</span>
                            <input type="number" inputMode="numeric" min="1" max="365" value={rows[st.key]?.days ?? ""} onChange={(e) => set(st.key, "days", e.target.value)} className={input} aria-label={`${st.label} target days`} /></label>
                        <PersonSelect people={people} area={st.area} value={rows[st.key]?.owner} onChange={(v) => set(st.key, "owner", v)} label={`${st.label} default owner`} />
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
