import React, { useCallback, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ArrowLeft, ListChecks, KanbanSquare, Truck, Printer, Settings2, BarChart3 } from "lucide-react";
import NoIndex from "../../components/NoIndex";
import { useAuth } from "../../context/AuthContext";
import { oos, canDo } from "../../lib/oos";
import { formatApiError } from "../../lib/api";
import OosTasks from "./OosTasks";
import OosPipeline from "./OosPipeline";
import OosTitle from "./OosTitle";
import OosDispatch from "./OosDispatch";
import OosReprints from "./OosReprints";
import OosSettings from "./OosSettings";
import OosReports from "./OosReports";

/**
 * OakBridge Operations System (Dec 2026; backend/oos.py).
 *
 * Phone first: on a phone the sections are a bottom tab bar (thumb reach) and
 * every screen is one column; from md up they move to a top bar. The section
 * and the open title live in the URL (?v=…&t=…) so the phone's back button
 * goes back a screen instead of leaving OOS.
 *
 * What a person SEES follows what the server allows (/oos/me sections); every
 * endpoint checks again, so hiding a tab here is convenience only.
 */
export default function OosApp() {
    const { isAdmin } = useAuth();
    const [params, setParams] = useSearchParams();
    const [me, setMe] = useState(null);
    const [meta, setMeta] = useState(null);
    const [people, setPeople] = useState([]);
    const [err, setErr] = useState("");
    const view = params.get("v") || "tasks";
    const titleId = params.get("t");

    const reloadMe = useCallback(() => oos.me().then(setMe).catch((e) => setErr(formatApiError(e))), []);
    useEffect(() => {
        reloadMe();
        oos.meta().then(setMeta).catch(() => {});
        oos.people().then(setPeople).catch(() => {});
    }, [reloadMe]);

    const go = useCallback((v, t) => {
        const next = new URLSearchParams();
        next.set("v", v);
        if (t) next.set("t", t);
        setParams(next);
        window.scrollTo(0, 0);
    }, [setParams]);

    if (err) {
        return (
            <div className="min-h-screen bg-[#F5F7FA] flex items-center justify-center px-6">
                <NoIndex title="OOS" />
                <div className="max-w-md text-center">
                    <h1 className="font-serif text-3xl text-[#002B5C]">OakBridge OOS</h1>
                    <p className="mt-3 text-[#4B5563]">{err}</p>
                    <Link to="/" className="mt-6 inline-block underline text-sm text-[#4B5563]">Back to the website</Link>
                </div>
            </div>
        );
    }
    if (!me || !meta) return <div className="py-32 text-center font-mono text-xs text-[#4B5563]">Loading…</div>;

    const sees = (k) => canDo(me, k, "view");
    const seesDispatch = ["sales", "fulfilment", "management"].some(sees);
    const seesReprints = sees("reprints");
    const seesReports = sees("reports");
    const tabs = [
        ["tasks", "My tasks", ListChecks],
        // Someone in OOS only for tasks they were given sees no book pipeline.
        ...(meta.stages.some((s) => sees(s.key)) ? [["pipeline", "Pipeline", KanbanSquare]] : []),
        ...(seesDispatch ? [["dispatch", "Dispatch", Truck]] : []),
        ...(seesReprints ? [["reprints", "Reprints", Printer]] : []),
        ...(seesReports ? [["reports", "Reports", BarChart3]] : []),
        ...(me.superadmin ? [["settings", "Settings", Settings2]] : []),
    ];
    const due = (me.counts?.overdue || 0) + (me.counts?.today || 0);
    const shared = { me, meta, people, go, reloadMe };

    return (
        <div className="min-h-screen bg-[#F5F7FA] pb-24 md:pb-10" data-testid="oos-app">
            <NoIndex title="OOS" />
            <header className="bg-[#002B5C] text-white sticky top-0 z-30">
                <div className="max-w-5xl mx-auto px-4 py-3 flex items-center gap-3">
                    <div className="font-serif text-xl flex-1 min-w-0 truncate">OakBridge <span className="text-[#F5B841]">OOS</span></div>
                    {me.mode !== "live" && (
                        <span className="text-[10px] font-mono tracking-widest uppercase bg-[#F5B841] text-[#002B5C] px-2 py-0.5" title={me.mode === "trial" ? "Trial: every employee can open OOS; emails go to testers only" : "Hidden: only super admins see OOS"}>
                            {me.mode === "trial" ? "Trial" : "Hidden"}
                        </span>
                    )}
                    {isAdmin && (
                        <Link to="/admin" className="inline-flex items-center gap-1 text-xs border border-white/40 px-2.5 py-1.5 hover:bg-white/10 whitespace-nowrap">
                            <ArrowLeft size={13} aria-hidden="true" />Admin
                        </Link>
                    )}
                </div>
                <nav className="hidden md:flex max-w-5xl mx-auto px-2 gap-1" aria-label="OOS sections">
                    {tabs.map(([k, l, I]) => (
                        <button key={k} type="button" onClick={() => go(k)} aria-current={view === k ? "page" : undefined}
                            className={`flex items-center gap-1.5 px-3 py-2.5 text-sm border-b-2 ${view === k ? "border-[#F5B841] text-white" : "border-transparent text-white/70 hover:text-white"}`}>
                            <I size={15} aria-hidden="true" />{l}
                            {k === "tasks" && due > 0 && <span className="ml-1 rounded-full bg-[#CC0033] text-white text-[10px] px-1.5">{due}</span>}
                        </button>
                    ))}
                </nav>
            </header>

            <main className="max-w-5xl mx-auto px-4 py-5">
                {titleId ? <OosTitle id={titleId} {...shared} />
                    : view === "pipeline" ? <OosPipeline {...shared} />
                    : view === "dispatch" && seesDispatch ? <OosDispatch {...shared} />
                    : view === "reprints" && seesReprints ? <OosReprints {...shared} />
                    : view === "reports" && seesReports ? <OosReports {...shared} />
                    : view === "settings" && me.superadmin ? <OosSettings {...shared} />
                    : <OosTasks {...shared} taskId={params.get("task")} />}
            </main>

            {/* Phone: bottom tab bar, within thumb reach. */}
            <nav className="md:hidden fixed bottom-0 inset-x-0 z-30 bg-white border-t border-[#E5E7EB] flex [padding-bottom:env(safe-area-inset-bottom)]" aria-label="OOS sections">
                {tabs.map(([k, l, I]) => (
                    <button key={k} type="button" onClick={() => go(k)} aria-current={view === k && !titleId ? "page" : undefined}
                        className={`relative flex-1 flex flex-col items-center justify-center gap-0.5 min-h-[58px] text-[11px] ${view === k ? "text-[#002B5C] font-medium" : "text-[#6B7280]"}`}>
                        <I size={20} aria-hidden="true" />{l}
                        {k === "tasks" && due > 0 && <span className="absolute top-1.5 right-[calc(50%-20px)] rounded-full bg-[#CC0033] text-white text-[10px] leading-4 px-1.5">{due}</span>}
                    </button>
                ))}
            </nav>
        </div>
    );
}
