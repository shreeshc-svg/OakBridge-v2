import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { api, formatApiError } from "../../lib/api";

/* Admin → System health → Old technical logs (backend/log_cleanup.py): what would be
   deleted, in numbers, before anything is. Super admins only; the server checks. */
export default function OldLogs() {
    const [d, setD] = useState(null);
    const [nightly, setNightly] = useState(true);
    const [busy, setBusy] = useState(false);
    const load = useCallback(() => api.get("/admin/system-health/logs").then((r) => { setD(r.data); if (r.data.last) setNightly(r.data.nightly); }).catch((e) => toast.error(formatApiError(e))), []);
    useEffect(() => { load(); }, [load]);
    useEffect(() => { if (!d?.running) return undefined; const t = setTimeout(load, 5000); return () => clearTimeout(t); }, [d, load]);
    if (!d) return null;
    const old = d.rows.reduce((a, r) => a + r.old, 0);
    const mb = d.rows.reduce((a, r) => a + r.mb, 0);
    const clean = async () => {
        const typed = window.prompt(`Permanently delete ${old.toLocaleString("en-IN")} old log entries (about ${Math.round(mb)} MB)? This can't be undone. Orders, customers, campaign results and messages are not touched.\n\nType DELETE to confirm.`);
        if (typed !== "DELETE") return;
        setBusy(true);
        try { await api.post("/admin/system-health/logs/clean", { confirm: "DELETE", nightly }); toast.success("Clearing in the background. This takes a few minutes."); await load(); } catch (e) { toast.error(formatApiError(e)); } finally { setBusy(false); }
    };
    return (
        <section className="border border-[#E5E7EB] bg-white p-4" data-testid="old-logs">
            <h2 className="font-semibold text-[#002B5C]">Old technical logs</h2>
            <p className="text-sm text-[#4B5563] mt-1">These fill most of the database. Clearing them removes only raw notices and finished tasks. Orders, customers, campaign results and WhatsApp messages stay.</p>
            <div className="overflow-x-auto"><table className="w-full text-sm mt-3">
                <thead><tr className="text-left text-[11px] uppercase tracking-wider text-[#6B7280]"><th className="py-1">Log</th><th>Keep</th><th className="text-right">Now</th><th className="text-right">Would be deleted</th><th className="text-right">About</th></tr></thead>
                <tbody>{d.rows.map((r) => (
                    <tr key={r.name} className="border-t border-[#F1F5F9] align-top"><td className="py-2">{r.label}<div className="text-xs text-[#6B7280]">{r.stays}</div></td><td className="py-2 whitespace-nowrap">last {r.days} days</td>
                        <td className="py-2 text-right tabular-nums">{r.total.toLocaleString("en-IN")}</td><td className="py-2 text-right tabular-nums font-semibold">{r.old.toLocaleString("en-IN")}</td><td className="py-2 text-right tabular-nums">{r.mb} MB</td></tr>
                ))}</tbody>
            </table></div>
            <div className="flex flex-wrap items-center gap-3 mt-3">
                <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={nightly} onChange={(e) => setNightly(e.target.checked)} />From now on, do this every night by itself</label>
                <button type="button" disabled={busy || d.running || !old} onClick={clean} className="ml-auto border border-[#CC0033] text-[#CC0033] px-3 py-2 text-sm disabled:opacity-40" data-testid="old-logs-clean">{d.running ? "Clearing…" : `Clear ${old.toLocaleString("en-IN")} old entries (about ${Math.round(mb)} MB)`}</button>
            </div>
            {d.last && <p className="text-xs text-[#6B7280] mt-2">Last cleared {new Date(d.last.at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })}: {Object.values(d.last.deleted || {}).reduce((a, x) => a + x, 0).toLocaleString("en-IN")} entries. Every night: {d.nightly ? "on" : "off"}.</p>}
        </section>
    );
}
