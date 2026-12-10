"""System health — the rules, no network, no database (Dec 2026).

Admin → System health (super admins only) shows the numbers that decide when
the site needs more than it has: Render's CPU/memory/instances for the API and
the worker, MongoDB Atlas's load and suggested indexes, and our own job queue.

This file turns those raw numbers into a traffic light per signal and one
verdict on Redis. The thresholds are the triggers written down in
docs/performance.md, kept HERE (not in the page) so the screen, the tests and
the doc agree. Pure functions only, so every rule is unit-tested without
Render, Atlas or MongoDB (tests/test_system_health.py).

Why these signals and not others: Redis earns its place when (a) there is more
than one web instance — the in-memory page cache and attempt counters stop
being shared — or (b) the MongoDB job queue makes campaigns wait. High CPU or
memory on ONE instance is answered by a bigger Render plan first; slow
database queries by an index (Atlas suggests them). The verdict says which.
"""
from __future__ import annotations

import math
import re
from typing import Iterable, Optional

GREEN, AMBER, RED, NA = "green", "amber", "red", "na"

# Thresholds (docs/performance.md "When to add Redis").
MEM_AMBER, MEM_RED = 70.0, 80.0          # % of the memory limit, p95 over the window
CPU_AMBER, CPU_RED = 70.0, 90.0          # % of the CPU limit, p95
LAT_AMBER_MS, LAT_RED_MS = 250.0, 300.0  # p95 response time (Render team plans only)
QUEUE_AMBER_S, QUEUE_RED_S = 30.0, 120.0 # p95 wait from "due" to "started" for background jobs
ATLAS_CPU_AMBER, ATLAS_CPU_RED = 60.0, 80.0  # Atlas normalised process CPU, p95
# Database storage as % of the plan's cap. The Atlas free tier (M0) stops
# accepting writes at 512 MB — orders and sign-ups would fail — so this is the
# one signal that outranks everything else on the page.
STORAGE_AMBER, STORAGE_RED = 70.0, 80.0
MB = 1_048_576

# IDs that end up in provider URLs come from env, never from a request; they
# are still shape-checked so a typo can't turn into a different URL path.
SERVICE_ID_RE = re.compile(r"^srv-[a-z0-9]{10,40}$")
GROUP_ID_RE = re.compile(r"^[0-9a-f]{24}$")
CLUSTER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,63}$")


def parse_services(raw: str) -> list[tuple[str, str]]:
    """'srv-abc:api,srv-def:worker' -> [('srv-abc', 'api'), ('srv-def', 'worker')].
    Anything malformed is dropped (and so never reaches a URL)."""
    out = []
    for part in (raw or "").split(","):
        sid, _, label = part.strip().partition(":")
        sid, label = sid.strip(), (label.strip() or "service")[:20]
        if SERVICE_ID_RE.match(sid) and re.match(r"^[a-z][a-z0-9 -]*$", label):
            out.append((sid, label))
    return out


def p95(values: Iterable[float]) -> Optional[float]:
    v = sorted(x for x in values if isinstance(x, (int, float)) and not math.isnan(x))
    if not v:
        return None
    return v[min(len(v) - 1, math.ceil(0.95 * len(v)) - 1)]


def render_points(series) -> list[tuple[str, float]]:
    """Render metrics reply (a list of time series) -> [(timestamp, value)],
    summed across series per timestamp (one series per instance when scaled)."""
    acc: dict[str, float] = {}
    for s in series if isinstance(series, list) else []:
        for p in (s or {}).get("values") or []:
            ts, val = p.get("timestamp"), p.get("value")
            if isinstance(ts, str) and isinstance(val, (int, float)):
                acc[ts] = acc.get(ts, 0.0) + float(val)
    return sorted(acc.items())


def render_series_count(series) -> int:
    return len(series) if isinstance(series, list) else 0


def last_value(points: list[tuple[str, float]]) -> Optional[float]:
    return points[-1][1] if points else None


def pct_of(usage: Optional[float], limit: Optional[float]) -> Optional[float]:
    if usage is None or not limit:
        return None
    return round(100.0 * usage / limit, 1)


def light(value: Optional[float], amber: float, red: float) -> str:
    if value is None:
        return NA
    return RED if value >= red else AMBER if value >= amber else GREEN


def atlas_points(measurements: dict, name: str) -> list[tuple[str, float]]:
    for m in (measurements or {}).get("measurements") or []:
        if m.get("name") == name:
            return [(p["timestamp"], float(p["value"])) for p in m.get("dataPoints") or []
                    if isinstance(p, dict) and isinstance(p.get("value"), (int, float))]
    return []


def pick_primary(processes: dict, cluster: str) -> Optional[str]:
    """The id ('host:port') of the cluster's primary, from Atlas's process list.
    Matches on the alias Atlas gives cluster hosts ('<cluster>-shard-00-…')."""
    want = (cluster or "").lower() + "-"
    rows = [p for p in (processes or {}).get("results") or []
            if str(p.get("userAlias") or p.get("hostname") or "").lower().startswith(want)]
    for p in rows:
        if p.get("typeName") == "REPLICA_PRIMARY":
            return p.get("id")
    return rows[0].get("id") if rows else None


def suggested_indexes(reply: dict) -> list[dict]:
    out = []
    for s in (reply or {}).get("suggestedIndexes") or []:
        fields = []
        for f in s.get("index") or []:
            if isinstance(f, dict):
                fields += [f"{k}: {v}" for k, v in f.items()]
        out.append({"namespace": str(s.get("namespace") or "")[:120], "index": ", ".join(fields)[:200],
                    "weight": s.get("weight")})
    return out[:20]


def storage(db_stats: dict, colls: list[dict], limit_mb: float) -> dict:
    """dbStats + per-collection sizes -> what the page shows.

    used = dataSize + indexSize: the conservative reading of the free tier's
    512 MB cap (Atlas's own "Data size" may count only part of it), so the
    light turns amber/red no later than Atlas would."""
    d = db_stats or {}
    data, idx, disk = (float(d.get(k) or 0) for k in ("dataSize", "indexSize", "storageSize"))
    used = data + idx
    top = sorted(({"name": str(c.get("name"))[:60], "count": int(c.get("count") or 0),
                   "mb": round((float(c.get("size") or 0) + float(c.get("indexes") or 0)) / MB, 1)} for c in colls or []),
                 key=lambda c: -c["mb"])
    return {"used_mb": round(used / MB, 1), "data_mb": round(data / MB, 1), "index_mb": round(idx / MB, 1),
            "disk_mb": round(disk / MB, 1), "limit_mb": limit_mb, "objects": int(d.get("objects") or 0),
            "pct": pct_of(used / MB, limit_mb) if d else None, "top": top[:10]}


def verdict(signals: dict) -> dict:
    """One line on Redis, from the per-signal lights.

    signals keys (each GREEN/AMBER/RED/NA): storage, instances, queue, api_memory,
    api_cpu, latency, worker_memory, worker_cpu, atlas_cpu, indexes."""
    s = signals
    if s.get("storage") == RED:
        return {"level": RED, "title": "Database almost full",
                "why": "upgrade the Atlas tier (and turn on backups) before it reaches the cap — at the cap writes fail; Redis wouldn't help"}
    if s.get("instances") == RED or s.get("queue") == RED:
        why = "more than one API instance" if s.get("instances") == RED else "background jobs are waiting too long"
        return {"level": RED, "title": "Time to add Redis", "why": why}
    if RED in (s.get("api_memory"), s.get("api_cpu"), s.get("latency")):
        return {"level": AMBER, "title": "Upgrade the Render plan first",
                "why": "one instance is near its limit — a bigger plan is cheaper and simpler than Redis; add Redis when that means a second instance"}
    if s.get("atlas_cpu") == RED or s.get("indexes") in (AMBER, RED):
        return {"level": AMBER, "title": "Fix the database first",
                "why": "Atlas is busy or suggests indexes — an index, not Redis, is the fix"}
    if AMBER in s.values():
        return {"level": AMBER, "title": "Not yet — watch it", "why": "something is rising; check again next month"}
    if all(v == NA for v in s.values()):
        return {"level": NA, "title": "Not connected", "why": "add the Render and Atlas keys in Render → Environment"}
    return {"level": GREEN, "title": "Not needed", "why": "one instance, queue moving, headroom on CPU and memory"}
