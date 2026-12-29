import React, { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { api, formatApiError } from "../../lib/api";
import OldLogs from "../../components/admin/OldLogs";

/*
 * Admin → System health (Dec 2026; backend/system_health.py).
 *
 * Super admins only — the route has no RBAC section, so canPath() hides it
 * from everyone else and the API refuses them too.
 *
 * One question this page answers: "is it time to add Redis (or a bigger
 * plan, or an index)?" The verdict and every traffic light are computed on
 * the server (system_health_core.py) from the thresholds in
 * docs/performance.md; this screen only draws them. Numbers are the last 7
 * days, hourly, from Render and MongoDB Atlas; the server caches them for 5
 * minutes, so Refresh inside a minute returns the same data.
 */
const DOT = { green: "bg-[#16A34A]", amber: "bg-[#F59E0B]", red: "bg-[#CC0033]", na: "bg-[#CBD5E1]" };
const RING = { green: "border-[#BBF7D0] bg-[#F0FDF4]", amber: "border-[#FDE68A] bg-[#FFFBEB]", red: "border-[#FECACA] bg-[#FEF2F2]", na: "border-[#E5E7EB] bg-white" };
const n = (v, unit = "", dp = 0) => (v === null || v === undefined ? "—" : `${Number(v).toFixed(dp)}${unit}`);
const secs = (v) => (v === null || v === undefined ? "—" : v < 90 ? `${Math.round(v)} s` : `${(v / 60).toFixed(1)} min`);

function Spark({ points, max = 100, warn }) {
    const vals = (points || []).map((p) => p[1]).filter((v) => typeof v === "number");
    if (vals.length < 2) return <div className="h-10 text-[11px] text-[#9CA3AF] flex items-center">no data</div>;
    const top = Math.max(max ?? 0, ...vals) || 1;
    const W = 200;
    const H = 40;
    const d = vals.map((v, i) => `${i === 0 ? "M" : "L"}${((i / (vals.length - 1)) * W).toFixed(1)},${(H - (v / top) * H).toFixed(1)}`).join(" ");
    return (
        <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className="w-full h-10" aria-hidden="true">
            {warn != null && <line x1="0" x2={W} y1={H - (warn / top) * H} y2={H - (warn / top) * H} stroke="#CC0033" strokeDasharray="3 3" strokeWidth="0.8" />}
            <path d={d} fill="none" stroke="#002B5C" strokeWidth="1.5" vectorEffect="non-scaling-stroke" />
        </svg>
    );
}

function Row({ label, value, lightKey, lights, hint }) {
    const l = lights?.[lightKey] || "na";
    return (
        <div className="flex items-start gap-3 py-2">
            <span className={`mt-1.5 h-2.5 w-2.5 rounded-full shrink-0 ${DOT[l]}`} aria-label={l} />
            <div className="flex-1 min-w-0">
                <div className="flex items-baseline justify-between gap-3">
                    <span className="text-sm text-[#374151]">{label}</span>
                    {/* Wraps (right-aligned) instead of overflowing the card: "— now · — max" ran past the edge on a 3-column desktop. */}
                    <span className="text-sm font-medium text-[#002B5C] text-right">{value}</span>
                </div>
                {hint && <div className="text-[11px] text-[#6B7280] mt-0.5">{hint}</div>}
            </div>
        </div>
    );
}

function Card({ title, sub, children, errors }) {
    return (
        <section className="bg-white border border-[#E5E7EB] p-4">
            <div className="flex items-baseline justify-between gap-2">
                <h2 className="font-serif text-lg text-[#002B5C]">{title}</h2>
                {sub && <span className="text-[11px] text-[#6B7280] truncate">{sub}</span>}
            </div>
            <div className="mt-2 divide-y divide-[#F1F5F9]">{children}</div>
            {(errors || []).length > 0 && (
                <ul className="mt-3 text-[11px] text-[#A61B1B] space-y-0.5">{errors.map((e) => <li key={e}>{e}</li>)}</ul>
            )}
        </section>
    );
}

export default function AdminSystemHealth() {
    const [d, setD] = useState(null);
    const [err, setErr] = useState("");
    const [busy, setBusy] = useState(false);
    const load = useCallback((refresh = false) => {
        setBusy(true);
        api.get("/admin/system-health", { params: refresh ? { refresh: true } : {} })
            .then((r) => { setD(r.data); setErr(""); })
            .catch((e) => setErr(formatApiError(e)))
            .finally(() => setBusy(false));
    }, []);
    useEffect(() => { load(false); }, [load]);

    if (err && !d) return <p className="text-sm text-[#A61B1B]">{err}</p>;
    if (!d) return <p className="text-sm text-[#6B7280]">Loading… (first load asks Render and Atlas — up to ~15 s)</p>;

    const L = d.lights || {};
    const T = d.thresholds || {};
    const svc = Object.fromEntries((d.render?.services || []).map((s) => [s.label, s]));
    const apiS = svc.api || {};
    const wk = svc.worker || {};
    const a = d.atlas || {};
    const q = d.queue || {};
    const st = d.storage || {};
    const v = d.verdict || {};
    // Same signal the server's light uses: the worse of "waited (p95)" and "waiting now".
    const qWait = [q.wait_p95_s, q.backlog_s].filter((x) => typeof x === "number");

    return (
        <div className="space-y-5 max-w-5xl" data-testid="admin-system-health">
            <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                    <h1 className="font-serif text-3xl text-[#002B5C]">System health</h1>
                    <p className="text-sm text-[#4B5563] mt-1">Last {d.window_days} days from Render and MongoDB Atlas · updated {d.cached_seconds < 60 ? "just now" : `${Math.round(d.cached_seconds / 60)} min ago`}</p>
                </div>
                <button type="button" onClick={() => load(true)} disabled={busy}
                    className="inline-flex items-center gap-1.5 border border-[#002B5C] text-[#002B5C] px-3 py-2 text-sm disabled:opacity-50">
                    <RefreshCw size={14} className={busy ? "animate-spin" : ""} aria-hidden="true" />Refresh
                </button>
            </div>

            <section className={`border p-4 ${RING[v.level] || RING.na}`} data-testid="system-health-verdict">
                <div className="text-[11px] uppercase tracking-widest text-[#6B7280]">Time for Redis?</div>
                <div className="flex items-center gap-2 mt-1">
                    <span className={`h-3 w-3 rounded-full ${DOT[v.level] || DOT.na}`} />
                    <span className="font-serif text-2xl text-[#002B5C]">{v.title}</span>
                </div>
                <p className="text-sm text-[#374151] mt-1">{v.why}</p>
                <div className="mt-3 grid grid-cols-1 sm:grid-cols-3 gap-x-6">
                    <Row label="Database storage" value={n(st.pct, "%")} lightKey="storage" lights={L} hint={`of ${n(st.limit_mb, " MB")} · red at ${T.storage?.[1]}% → upgrade Atlas`} />
                    <Row label="API instances" value={n(apiS.instances)} lightKey="instances" lights={L} hint="2 or more → Redis (shared cache and limits)" />
                    <Row label="Background job wait (p95)" value={secs(qWait.length ? Math.max(...qWait) : null)}
                        lightKey="queue" lights={L} hint={`red over ${secs(T.queue_s?.[1])} · ${q.jobs_7d >= 5000 ? "latest 5,000 jobs" : `${q.jobs_7d ?? 0} jobs in 7 days`}${q.worker_alive === false ? " · worker not responding" : ""}`} />
                </div>
            </section>

            <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
                <Card title="API server" sub={apiS.id} errors={d.render?.configured === false ? ["Not connected — add RENDER_API_KEY in Render → Environment."] : apiS.errors}>
                    <Row label="Memory (p95)" value={`${n(apiS.mem_p95_pct, "%")} of ${n(apiS.mem_limit_mb, " MB")}`} lightKey="api_memory" lights={L} hint={`now ${n(apiS.mem_now_pct, "%")} · red at ${T.mem?.[1]}%`} />
                    <Spark points={apiS.series?.mem} warn={T.mem?.[1]} />
                    <Row label="CPU (p95)" value={`${n(apiS.cpu_p95_pct, "%")} of ${n(apiS.cpu_limit, "", 1)} CPU`} lightKey="api_cpu" lights={L} hint={`now ${n(apiS.cpu_now_pct, "%")} · red at ${T.cpu?.[1]}%`} />
                    <Spark points={apiS.series?.cpu} warn={T.cpu?.[1]} />
                    <Row label="Response time (p95)" value={n(apiS.latency_p95_ms, " ms")} lightKey="latency" lights={L}
                        hint={apiS.latency_p95_ms == null ? "needs a Render team plan" : `red over ${T.latency_ms?.[1]} ms`} />
                    <Row label="Requests (7 days)" value={apiS.requests_7d == null ? "—" : apiS.requests_7d.toLocaleString("en-IN")} />
                </Card>

                <Card title="Worker" sub={wk.id} errors={d.render?.configured === false ? [] : wk.errors}>
                    <Row label="Memory (p95)" value={`${n(wk.mem_p95_pct, "%")} of ${n(wk.mem_limit_mb, " MB")}`} lightKey="worker_memory" lights={L} hint={`now ${n(wk.mem_now_pct, "%")}`} />
                    <Spark points={wk.series?.mem} warn={T.mem?.[1]} />
                    <Row label="CPU (p95)" value={`${n(wk.cpu_p95_pct, "%")} of ${n(wk.cpu_limit, "", 1)} CPU`} lightKey="worker_cpu" lights={L} hint={`now ${n(wk.cpu_now_pct, "%")}`} />
                    <Spark points={wk.series?.cpu} warn={T.cpu?.[1]} />
                    <Row label="Jobs now" value={Object.entries(q.counts || {}).map(([k, c]) => `${c} ${k}`).join(" · ") || "—"} />
                </Card>

                <Card title="Database" sub={a.cluster}
                    errors={[...(st.errors || []), ...(a.configured === false ? ["Atlas metrics not connected — on the free tier the Atlas API has little to add; storage above is read directly."] : a.errors || [])]}>
                    {/* Storage is read through the site's own connection (works on the free tier); the cap is DB_STORAGE_LIMIT_MB. */}
                    <Row label="Storage used" value={`${n(st.used_mb, " MB")} of ${n(st.limit_mb, " MB")} (${n(st.pct, "%")})`} lightKey="storage" lights={L}
                        hint={`data ${n(st.data_mb, " MB")} + indexes ${n(st.index_mb, " MB")} · on disk ${n(st.disk_mb, " MB")} · red at ${T.storage?.[1]}% — at the cap, writes (orders) fail`} />
                    {(st.top || []).length > 0 && (
                        <details className="py-2">
                            <summary className="cursor-pointer text-sm text-[#374151]">Biggest collections</summary>
                            <ul className="mt-1 text-[12px] text-[#374151] space-y-0.5">
                                {st.top.map((c) => (
                                    <li key={c.name} className="flex justify-between gap-2">
                                        <span className="font-mono truncate">{c.name}</span>
                                        <span className="whitespace-nowrap text-[#6B7280]">{c.count.toLocaleString("en-IN")} · {c.mb} MB</span>
                                    </li>
                                ))}
                            </ul>
                        </details>
                    )}
                    {a.configured !== false && <>
                    <Row label="CPU (p95)" value={n(a.cpu_p95_pct, "%", 1)} lightKey="atlas_cpu" lights={L} hint={`now ${n(a.cpu_now_pct, "%", 1)} · red at ${T.atlas_cpu?.[1]}%`} />
                    <Spark points={a.series?.cpu} warn={T.atlas_cpu?.[1]} />
                    <Row label="Operations / sec (p95)" value={n(a.ops_p95, "", 1)} hint={`now ${n(a.ops_now, "", 1)}`} />
                    <Spark points={a.series?.ops} max={null} />
                    <Row label="Connections" value={`${n(a.connections_now)} now · ${n(a.connections_max)} max`} />
                    <Row label="Docs scanned per doc returned (p95)" value={n(a.scanned_per_returned_p95, "", 1)} hint="high (over ~100) means a query is missing an index" />
                    <Row label="Suggested indexes" value={a.suggested_indexes == null ? "—" : a.suggested_indexes.length} lightKey="indexes" lights={L} />
                    {(a.suggested_indexes || []).length > 0 && (
                        <ul className="pt-2 text-[12px] text-[#374151] space-y-1">
                            {a.suggested_indexes.map((s) => <li key={s.namespace + s.index}><span className="font-mono">{s.namespace}</span> · {`{ ${s.index} }`}</li>)}
                        </ul>
                    )}
                    </>}
                </Card>
            </div>
            <OldLogs />
            <p className="text-[11px] text-[#6B7280]">p95 = the value 95% of hours stayed under. Thresholds are in docs/performance.md. Viewing this page is recorded in the audit log.</p>
        </div>
    );
}
