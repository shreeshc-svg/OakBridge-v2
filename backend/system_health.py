"""Admin → System health — GET /api/admin/system-health (Dec 2026).

Super admins only: require_superadmin on the endpoint, and /api/admin/
system-health is in no RBAC section, so require_admin already fails closed for
everyone else. Read-only. Each view is written to the audit log.

What it reads (last 7 days, hourly):
* Render  — CPU, memory and their limits, instance count, request count and
  p95 response time (that last one only exists on Render team plans), for the
  API and the worker. https://api-docs.render.com/reference/get-cpu
* Atlas   — the primary's CPU, connections, operations per second, scanned-vs-
  returned ratio, and Performance Advisor's suggested indexes, via a service
  account with Project Read Only. OAuth client-credentials token, 1 hour.
* Our own — the background job queue (jobs.py): how long due jobs waited.

SECURITY
* Keys live only in the server's environment (RENDER_API_KEY, ATLAS_CLIENT_ID,
  ATLAS_CLIENT_SECRET). They are never returned, logged or sent anywhere but
  api.render.com / cloud.mongodb.com. The Render key is full-access (Render
  has no read-only keys), which is why nothing here takes a URL, an ID or a
  path from the request: every provider URL is built from env values that are
  shape-checked (system_health_core) — no SSRF surface, no way to point the
  key at another endpoint.
* Provider error bodies are never passed through (they can echo request
  details); the page gets "Render said 401" and a hint.
* Results are cached in memory for 5 minutes (one round of ~15 provider calls
  per 5 minutes at most, far inside Render's and Atlas's rate limits; Atlas's
  token endpoint allows 10/minute and the token is reused for 50 minutes).
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

import requests
from fastapi import APIRouter, Depends, Query

import system_health_core as core
from audit import audit_log
from extensions import db, require_admin, require_superadmin

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/admin/system-health", tags=["system-health"], dependencies=[Depends(require_admin)])

RENDER = "https://api.render.com/v1"
ATLAS = "https://cloud.mongodb.com"
ATLAS_ACCEPT = "application/vnd.atlas.2023-01-01+json"
TIMEOUT = 12
WINDOW_DAYS = 7
CACHE_TTL = 300
REFRESH_MIN = 60

# Not secrets (they appear in dashboard URLs); env overrides them.
DEFAULT_SERVICES = "srv-d98a9057vvec7398pe50:api,srv-db6b5mm7bikc73c7ukc0:worker"

_cache: dict = {"at": 0.0, "data": None}
_lock = asyncio.Lock()
_atlas_token: dict = {"token": None, "until": 0.0}


class ProviderError(Exception):
    """A provider call failed; the message is safe to show (no body, no key)."""


def _env(k: str) -> str:
    return (os.environ.get(k) or "").strip()


# ------------------------------------------------------------------ Render ---
def _render_get(path: str, params: dict, key: str):
    r = requests.get(f"{RENDER}{path}", params=params, timeout=TIMEOUT, allow_redirects=False,
                     headers={"Authorization": f"Bearer {key}", "Accept": "application/json"})
    if r.status_code != 200:
        hint = {401: "check RENDER_API_KEY", 403: "the key can't see this service", 404: "check the service ID",
                429: "rate limited — try again in a minute"}.get(r.status_code, "")
        raise ProviderError(f"Render said {r.status_code}{' — ' + hint if hint else ''}")
    return r.json()


def _render_service(sid: str, label: str, key: str, start: str, end: str) -> dict:
    base = {"resource": sid, "startTime": start, "endTime": end, "resolutionSeconds": 3600}
    out: dict = {"id": sid, "label": label, "errors": []}

    def get(path, extra=None):
        try:
            return _render_get(path, {**base, **(extra or {})}, key)
        except ProviderError as e:
            out["errors"].append(f"{path.rsplit('/', 1)[-1]}: {e}")
        except (requests.RequestException, ValueError):
            out["errors"].append(f"{path.rsplit('/', 1)[-1]}: no answer from Render")
        return None

    cpu, cpu_lim = get("/metrics/cpu"), get("/metrics/cpu-limit")
    mem, mem_lim = get("/metrics/memory"), get("/metrics/memory-limit")
    inst = get("/metrics/instance-count")

    cpu_pts, mem_pts = core.render_points(cpu), core.render_points(mem)
    cpu_limit = core.last_value(core.render_points(cpu_lim))
    mem_limit = core.last_value(core.render_points(mem_lim))
    cpu_pct = [(t, core.pct_of(v, cpu_limit)) for t, v in cpu_pts]
    mem_pct = [(t, core.pct_of(v, mem_limit)) for t, v in mem_pts]
    inst_pts = core.render_points(inst)
    instances = int(max((v for _, v in inst_pts), default=0)) or core.render_series_count(cpu) or None

    out.update({
        "cpu_p95_pct": core.p95(v for _, v in cpu_pct if v is not None),
        "cpu_now_pct": core.last_value([(t, v) for t, v in cpu_pct if v is not None]),
        "cpu_limit": cpu_limit,
        "mem_p95_pct": core.p95(v for _, v in mem_pct if v is not None),
        "mem_now_pct": core.last_value([(t, v) for t, v in mem_pct if v is not None]),
        "mem_limit_mb": round(mem_limit / 1_048_576) if mem_limit and mem_limit > 10_000 else mem_limit,  # bytes -> MB
        "instances": instances,
        "series": {"cpu": [[t, v] for t, v in cpu_pct][-168:], "mem": [[t, v] for t, v in mem_pct][-168:]},
    })
    if label == "api":
        reqs = get("/metrics/http-requests")
        out["requests_7d"] = int(sum(v for _, v in core.render_points(reqs))) if reqs is not None else None
        # Team plans only; on an individual plan this errors and stays None.
        lat_errs = len(out["errors"])
        lat = get("/metrics/http-latency", {"quantile": 0.95})
        if len(out["errors"]) > lat_errs:
            out["errors"].pop()  # expected on individual plans — not worth a red line
        lat_pts = core.render_points(lat)
        out["latency_p95_ms"] = core.p95(v for _, v in lat_pts) if lat_pts else None
    return out


def _render_all() -> dict:
    key = _env("RENDER_API_KEY")
    services = core.parse_services(_env("RENDER_SERVICE_IDS") or DEFAULT_SERVICES)
    if not key:
        return {"configured": False, "services": []}
    end = datetime.now(timezone.utc).replace(microsecond=0)
    start = end - timedelta(days=WINDOW_DAYS)
    s, e = start.isoformat().replace("+00:00", "Z"), end.isoformat().replace("+00:00", "Z")
    return {"configured": True, "services": [_render_service(sid, label, key, s, e) for sid, label in services]}


# ------------------------------------------------------------------- Atlas ---
def _atlas_token_get(cid: str, secret: str) -> str:
    if _atlas_token["token"] and time.time() < _atlas_token["until"]:
        return _atlas_token["token"]
    r = requests.post(f"{ATLAS}/api/oauth/token", data={"grant_type": "client_credentials"}, auth=(cid, secret),
                      headers={"Accept": "application/json"}, timeout=TIMEOUT, allow_redirects=False)
    if r.status_code != 200:
        raise ProviderError(f"Atlas sign-in said {r.status_code} — check ATLAS_CLIENT_ID / ATLAS_CLIENT_SECRET")
    tok = r.json().get("access_token")
    if not tok:
        raise ProviderError("Atlas sign-in returned no token")
    _atlas_token.update(token=tok, until=time.time() + 50 * 60)
    return tok


def _atlas_get(path: str, tok: str, params=None):
    r = requests.get(f"{ATLAS}/api/atlas/v2{path}", params=params, timeout=TIMEOUT, allow_redirects=False,
                     headers={"Authorization": f"Bearer {tok}", "Accept": ATLAS_ACCEPT})
    if r.status_code != 200:
        hint = {401: "token refused", 403: "not allowed — the Project Read Only role, or Render's IPs missing from the API access list",
                404: "check ATLAS_GROUP_ID / ATLAS_CLUSTER"}.get(r.status_code, "")
        if r.status_code == 401:
            _atlas_token.update(token=None, until=0.0)
        raise ProviderError(f"Atlas said {r.status_code}{' — ' + hint if hint else ''}")
    return r.json()


ATLAS_METRICS = ["PROCESS_NORMALIZED_CPU_USER", "CONNECTIONS", "OPCOUNTER_QUERY", "OPCOUNTER_INSERT",
                 "OPCOUNTER_UPDATE", "OPCOUNTER_DELETE", "OPCOUNTER_GETMORE",
                 "QUERY_TARGETING_SCANNED_OBJECTS_PER_RETURNED"]


def _atlas_all() -> dict:
    cid, secret = _env("ATLAS_CLIENT_ID"), _env("ATLAS_CLIENT_SECRET")
    group, cluster = _env("ATLAS_GROUP_ID"), _env("ATLAS_CLUSTER")
    if not (cid and secret and group and cluster):
        missing = [k for k, v in (("ATLAS_CLIENT_ID", cid), ("ATLAS_CLIENT_SECRET", secret), ("ATLAS_GROUP_ID", group),
                                  ("ATLAS_CLUSTER", cluster)) if not v]
        return {"configured": False, "missing": missing}
    if not core.GROUP_ID_RE.match(group) or not core.CLUSTER_RE.match(cluster):
        return {"configured": True, "errors": ["ATLAS_GROUP_ID or ATLAS_CLUSTER is not in the expected shape"]}
    out: dict = {"configured": True, "cluster": cluster, "errors": []}
    try:
        tok = _atlas_token_get(cid, secret)
        proc = core.pick_primary(_atlas_get(f"/groups/{group}/processes", tok, {"itemsPerPage": 100}), cluster)
        if not proc:
            out["errors"].append(f"no process found for cluster “{cluster}” — check ATLAS_CLUSTER")
            return out
        out["process"] = proc
        try:
            m = _atlas_get(f"/groups/{group}/processes/{proc}/measurements", tok,
                           {"granularity": "PT1H", "period": f"P{WINDOW_DAYS}D", "m": ATLAS_METRICS})
            cpu = core.atlas_points(m, "PROCESS_NORMALIZED_CPU_USER")
            conns = core.atlas_points(m, "CONNECTIONS")
            ops = {}
            for name in ATLAS_METRICS[2:7]:
                for t, v in core.atlas_points(m, name):
                    ops[t] = ops.get(t, 0.0) + v
            ops_pts = sorted(ops.items())
            scan = core.atlas_points(m, "QUERY_TARGETING_SCANNED_OBJECTS_PER_RETURNED")
            out.update({
                "cpu_p95_pct": core.p95(v for _, v in cpu), "cpu_now_pct": core.last_value(cpu),
                "connections_now": core.last_value(conns), "connections_max": max((v for _, v in conns), default=None),
                "ops_p95": core.p95(v for _, v in ops_pts), "ops_now": core.last_value(ops_pts),
                "scanned_per_returned_p95": core.p95(v for _, v in scan),
                "series": {"cpu": [[t, v] for t, v in cpu][-168:], "ops": [[t, round(v, 2)] for t, v in ops_pts][-168:]},
            })
        except ProviderError as e:
            out["errors"].append(f"measurements: {e} (not available on free/shared clusters)")
        try:
            out["suggested_indexes"] = core.suggested_indexes(
                _atlas_get(f"/groups/{group}/processes/{proc}/performanceAdvisor/suggestedIndexes", tok))
        except ProviderError as e:
            out["suggested_indexes"] = None
            out["errors"].append(f"performance advisor: {e}")
    except ProviderError as e:
        out["errors"].append(str(e))
    except (requests.RequestException, ValueError):
        out["errors"].append("no answer from Atlas")
    return out


# --------------------------------------------------------- our database size ---
STORAGE_LIMIT_MB = float(os.environ.get("DB_STORAGE_LIMIT_MB") or 512)  # Atlas free tier (M0) cap; raise on upgrade


async def _db_stats() -> dict:
    return await db.command("dbStats")


async def _coll_stats(name: str) -> dict:
    rows = await db[name].aggregate([{"$collStats": {"storageStats": {}}}]).to_list(1)
    st = (rows[0] if rows else {}).get("storageStats") or {}
    return {"name": name, "count": st.get("count"), "size": st.get("size"), "indexes": st.get("totalIndexSize")}


async def _storage() -> dict:
    """Read through the site's own connection — no Atlas key needed, and it
    works on the free tier, where the Atlas metrics API mostly doesn't."""
    errors = []
    try:
        stats = await _db_stats()
    except Exception:  # noqa: BLE001
        log.warning("system health: dbStats failed", exc_info=True)
        return {**core.storage({}, [], STORAGE_LIMIT_MB), "errors": ["the database refused dbStats"]}
    colls = []
    try:
        names = sorted(n for n in await db.list_collection_names() if not n.startswith("system."))[:150]
        for nm in names:
            try:
                colls.append(await _coll_stats(nm))
            except Exception:  # noqa: BLE001
                pass  # one unreadable collection shouldn't hide the rest
        if names and not colls:
            errors.append("per-collection sizes not available on this cluster")
    except Exception:  # noqa: BLE001
        errors.append("couldn't list collections")
    return {**core.storage(stats, colls, STORAGE_LIMIT_MB), "errors": errors}


# --------------------------------------------------------------- our queue ---
async def _queue() -> dict:
    """How long due background jobs waited before a worker picked them up."""
    import jobs
    since = datetime.now(timezone.utc) - timedelta(days=WINDOW_DAYS)
    waits = []
    # The newest 5,000 (the live queue runs ~20k jobs/day, so 7 days is far more
    # than we need to read every 5 minutes; the latest are what matter).
    async for j in db.jobs.find({"started_at": {"$gte": since}}, {"_id": 0, "run_at": 1, "started_at": 1}) \
            .sort("started_at", -1).limit(5000):
        ra, sa = j.get("run_at"), j.get("started_at")
        if isinstance(ra, datetime) and isinstance(sa, datetime):
            ra = ra if ra.tzinfo else ra.replace(tzinfo=timezone.utc)
            sa = sa if sa.tzinfo else sa.replace(tzinfo=timezone.utc)
            waits.append(max(0.0, (sa - ra).total_seconds()))
    try:
        st = await jobs.stats(db)
    except Exception:  # noqa: BLE001
        log.warning("system health: jobs.stats failed", exc_info=True)
        st = {}
    return {"jobs_7d": len(waits), "wait_p95_s": core.p95(waits), "wait_max_s": max(waits, default=None),
            "backlog_s": st.get("lag_seconds"), "counts": st.get("counts") or {}, "worker_alive": st.get("worker_alive"),
            "mode": st.get("mode")}


# ---------------------------------------------------------------- endpoint ---
def _lights(render: dict, atlas: dict, queue: dict, store: Optional[dict] = None) -> dict:
    svc = {s["label"]: s for s in render.get("services") or []}
    api, wk = svc.get("api") or {}, svc.get("worker") or {}
    inst = api.get("instances")
    qv = max((v for v in (queue.get("wait_p95_s"), queue.get("backlog_s")) if v is not None), default=None)
    idx = atlas.get("suggested_indexes")
    return {
        "storage": core.light((store or {}).get("pct"), core.STORAGE_AMBER, core.STORAGE_RED),
        "instances": core.NA if inst is None else core.RED if inst > 1 else core.GREEN,
        "queue": core.light(qv, core.QUEUE_AMBER_S, core.QUEUE_RED_S),
        "api_memory": core.light(api.get("mem_p95_pct"), core.MEM_AMBER, core.MEM_RED),
        "api_cpu": core.light(api.get("cpu_p95_pct"), core.CPU_AMBER, core.CPU_RED),
        "latency": core.light(api.get("latency_p95_ms"), core.LAT_AMBER_MS, core.LAT_RED_MS),
        "worker_memory": core.light(wk.get("mem_p95_pct"), core.MEM_AMBER, core.MEM_RED),
        "worker_cpu": core.light(wk.get("cpu_p95_pct"), core.CPU_AMBER, core.CPU_RED),
        "atlas_cpu": core.light(atlas.get("cpu_p95_pct"), core.ATLAS_CPU_AMBER, core.ATLAS_CPU_RED),
        "indexes": core.NA if idx is None else core.AMBER if idx else core.GREEN,
    }


async def _collect() -> dict:
    render, atlas = await asyncio.gather(asyncio.to_thread(_render_all), asyncio.to_thread(_atlas_all))
    queue = await _queue()
    store = await _storage()
    lights = _lights(render, atlas, queue, store)
    return {"at": datetime.now(timezone.utc).isoformat(), "window_days": WINDOW_DAYS, "render": render, "atlas": atlas,
            "queue": queue, "storage": store, "lights": lights, "verdict": core.verdict(lights),
            "thresholds": {"storage": [core.STORAGE_AMBER, core.STORAGE_RED],
                           "mem": [core.MEM_AMBER, core.MEM_RED], "cpu": [core.CPU_AMBER, core.CPU_RED],
                           "latency_ms": [core.LAT_AMBER_MS, core.LAT_RED_MS], "queue_s": [core.QUEUE_AMBER_S, core.QUEUE_RED_S],
                           "atlas_cpu": [core.ATLAS_CPU_AMBER, core.ATLAS_CPU_RED]}}


@router.get("")
async def system_health(refresh: bool = Query(False), user: dict = Depends(require_superadmin)):
    age = time.time() - _cache["at"]
    if _cache["data"] is None or age > CACHE_TTL or (refresh and age > REFRESH_MIN):
        async with _lock:
            age = time.time() - _cache["at"]  # another request may have refreshed while we waited
            if _cache["data"] is None or age > CACHE_TTL or (refresh and age > REFRESH_MIN):
                _cache.update(data=await _collect(), at=time.time())
    await audit_log(db, "SYSTEM_HEALTH_VIEWED", email=user.get("email", ""), role=user.get("role", ""), meta={"refresh": bool(refresh)})
    return {**_cache["data"], "cached_seconds": round(time.time() - _cache["at"])}
