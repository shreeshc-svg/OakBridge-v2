"""Admin → System health (system_health_core + system_health.py), Dec 2026.
Render and Atlas are stubbed at requests.get/post; the job queue is the fake
DB. Checks the traffic-light rules, that only api.render.com and
cloud.mongodb.com are ever called, that no key reaches the reply, and that a
provider failure degrades to a readable line instead of an error page.
Run: python backend/tests/test_system_health.py"""
import asyncio
import json
import os
import sys
import types
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from _fakedb import DB  # noqa: E402

failed = 0


def check(cond, label):
    global failed
    print(("ok   " if cond else "FAIL ") + label)
    failed += 0 if cond else 1


class _Router:
    def __init__(self, *a, **k):
        pass

    def __getattr__(self, name):
        return lambda *a, **k: (lambda fn: fn)


def _mod(name, **attrs):
    m = types.ModuleType(name)
    m.__dict__.update(attrs)
    sys.modules[name] = m
    return m


db, AUD, CALLS = DB(), [], []


async def _audit(db_, action, **k):
    AUD.append((action, k.get("meta")))


class _Resp:
    def __init__(self, status, body):
        self.status_code, self._body = status, body

    def json(self):
        return self._body


class RequestException(Exception):
    pass


NOW = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
TS = [(NOW - timedelta(hours=h)).isoformat().replace("+00:00", "Z") for h in range(24, 0, -1)]
STATE = {"render_status": 200, "atlas_token_status": 200, "mem_used": 300 * 1_048_576, "instances": 1}


def _series(values, unit=""):
    return [{"labels": [{"field": "service", "value": "srv-x"}], "unit": unit,
             "values": [{"timestamp": t, "value": v} for t, v in zip(TS, values)]}]


def _get(url, params=None, headers=None, timeout=None, allow_redirects=True):
    CALLS.append(("GET", url, dict(params or {}), dict(headers or {})))
    assert allow_redirects is False, "provider calls must not follow redirects"
    if url.startswith("https://api.render.com/v1/metrics/"):
        if STATE["render_status"] != 200:
            return _Resp(STATE["render_status"], {"message": "SECRET-ECHO token=abc"})
        m = url.rsplit("/", 1)[-1]
        body = {"cpu": _series([0.1] * 24), "cpu-limit": _series([0.5] * 24),
                "memory": _series([STATE["mem_used"]] * 24), "memory-limit": _series([512 * 1_048_576] * 24),
                "instance-count": _series([STATE["instances"]] * 24), "http-requests": _series([100] * 24)}.get(m)
        if m == "http-latency":
            return _Resp(403, {"message": "team plans only"})
        return _Resp(200, body)
    if url == "https://cloud.mongodb.com/api/atlas/v2/groups/65a1b2c3d4e5f60718293a4b/processes":
        return _Resp(200, {"results": [
            {"id": "cluster0-shard-00-01.ab.mongodb.net:27017", "userAlias": "cluster0-shard-00-01.ab.mongodb.net", "typeName": "REPLICA_SECONDARY"},
            {"id": "cluster0-shard-00-00.ab.mongodb.net:27017", "userAlias": "cluster0-shard-00-00.ab.mongodb.net", "typeName": "REPLICA_PRIMARY"},
            {"id": "other-shard-00-00.zz.mongodb.net:27017", "userAlias": "other-shard-00-00.zz.mongodb.net", "typeName": "REPLICA_PRIMARY"}]})
    if url.endswith("/measurements"):
        pts = lambda v: [{"timestamp": t, "value": v} for t in TS]  # noqa: E731
        return _Resp(200, {"measurements": [{"name": "PROCESS_NORMALIZED_CPU_USER", "dataPoints": pts(12.0)},
                                            {"name": "CONNECTIONS", "dataPoints": pts(40)},
                                            {"name": "OPCOUNTER_QUERY", "dataPoints": pts(3.0)},
                                            {"name": "OPCOUNTER_INSERT", "dataPoints": pts(1.0)},
                                            {"name": "QUERY_TARGETING_SCANNED_OBJECTS_PER_RETURNED", "dataPoints": pts(2.0)}]})
    if url.endswith("/performanceAdvisor/suggestedIndexes"):
        return _Resp(200, {"suggestedIndexes": [{"namespace": "oakbridge.orders", "index": [{"email": 1}, {"created_at": -1}], "weight": 12.5}]})
    return _Resp(404, {})


def _post(url, data=None, auth=None, headers=None, timeout=None, allow_redirects=True):
    CALLS.append(("POST", url, dict(data or {}), {"auth": auth}))
    assert allow_redirects is False
    if url == "https://cloud.mongodb.com/api/oauth/token" and STATE["atlas_token_status"] == 200:
        return _Resp(200, {"access_token": "ATLAS-TOKEN-XYZ", "expires_in": 3600})
    return _Resp(STATE["atlas_token_status"] if url.endswith("/oauth/token") else 404, {"error": "SECRET-ECHO"})


_mod("requests", get=_get, post=_post, RequestException=RequestException)
_mod("fastapi", APIRouter=_Router, Depends=lambda *a, **k: None, Query=lambda d=None, **k: d)
_mod("audit", audit_log=_audit)
_mod("extensions", db=db, require_admin=None, require_superadmin=None)


async def _stats(db_):
    return {"mode": "external", "counts": {"done": 3}, "lag_seconds": None, "worker_alive": True}

_mod("jobs", stats=_stats)
import system_health_core as core  # noqa: E402
import system_health as sh  # noqa: E402

print("-- core --")
check(core.parse_services("srv-d98a9057vvec7398pe50:api, srv-db6b5mm7bikc73c7ukc0:worker") ==
      [("srv-d98a9057vvec7398pe50", "api"), ("srv-db6b5mm7bikc73c7ukc0", "worker")], "service list parsed")
check(core.parse_services("srv-ok12345678:api,../../etc:x,srv-BAD!:y,https://evil/srv-1:api") == [("srv-ok12345678", "api")],
      "malformed service ids dropped (never reach a URL)")
check(core.p95([]) is None and core.p95([1, 2, 3, 4, 100]) == 100 and core.p95(range(1, 101)) == 95, "p95")
check(core.light(None, 70, 80) == core.NA and core.light(69.9, 70, 80) == core.GREEN and core.light(70, 70, 80) == core.AMBER
      and core.light(80, 70, 80) == core.RED, "traffic light edges")
two = [{"values": [{"timestamp": "t1", "value": 1}, {"timestamp": "t2", "value": 2}]},
       {"values": [{"timestamp": "t1", "value": 3}, {"timestamp": "t2", "value": "x"}]}]
check(core.render_points(two) == [("t1", 4.0), ("t2", 2.0)] and core.render_points({"bad": 1}) == [], "Render series summed per timestamp; junk ignored")
check(core.pct_of(256, 512) == 50.0 and core.pct_of(1, 0) is None and core.pct_of(None, 5) is None, "percent of limit")
check(core.pick_primary({"results": []}, "Cluster0") is None, "no processes -> None")
check(core.GROUP_ID_RE.match("65a1b2c3d4e5f60718293a4b") and not core.GROUP_ID_RE.match("65a1/../x"), "group id shape")
check(core.CLUSTER_RE.match("Cluster0") and not core.CLUSTER_RE.match("a/b") and not core.CLUSTER_RE.match("-x"), "cluster name shape")

G = {k: core.GREEN for k in ("instances", "queue", "api_memory", "api_cpu", "latency", "worker_memory", "worker_cpu", "atlas_cpu", "indexes")}
check(core.verdict(G)["title"] == "Not needed", "all green -> Redis not needed")
check(core.verdict({**G, "instances": core.RED})["title"] == "Time to add Redis", "second instance -> add Redis")
check(core.verdict({**G, "queue": core.RED})["title"] == "Time to add Redis", "queue waiting -> add Redis")
check(core.verdict({**G, "api_memory": core.RED})["title"] == "Upgrade the Render plan first", "memory full on one instance -> bigger plan, not Redis")
check(core.verdict({**G, "indexes": core.AMBER})["title"] == "Fix the database first", "suggested indexes -> index, not Redis")
check(core.verdict({**G, "worker_cpu": core.AMBER})["title"].startswith("Not yet"), "amber elsewhere -> watch")
check(core.verdict({k: core.NA for k in G})["title"] == "Not connected", "nothing configured -> not connected")
check(core.verdict({**G, "latency": core.NA})["title"] == "Not needed", "latency n/a (individual plan) doesn't block green")
MBv = core.MB
st = core.storage({"dataSize": 200 * MBv, "indexSize": 50 * MBv, "storageSize": 120 * MBv, "objects": 9},
                  [{"name": "jobs", "count": 145000, "size": 150 * MBv, "indexes": 20 * MBv},
                   {"name": "books", "count": 900, "size": 10 * MBv, "indexes": 1 * MBv}], 512)
check(st["used_mb"] == 250.0 and st["pct"] == 48.8 and st["disk_mb"] == 120.0, f"storage: data + indexes vs the cap ({st['pct']})")
check([c["name"] for c in st["top"]] == ["jobs", "books"] and st["top"][0]["mb"] == 170.0, "biggest collections first")
check(core.storage({}, [], 512)["pct"] is None, "no dbStats -> n/a, not 0%")
check(core.verdict({**G, "storage": core.RED})["title"] == "Database almost full", "storage red outranks everything")
check(core.verdict({**G, "storage": core.RED, "instances": core.RED})["title"] == "Database almost full", "...even a second instance")
check(core.verdict({**G, "storage": core.AMBER})["title"].startswith("Not yet"), "storage amber -> watch")


async def main():
    print("-- not configured --")
    for k in ("RENDER_API_KEY", "RENDER_SERVICE_IDS", "ATLAS_CLIENT_ID", "ATLAS_CLIENT_SECRET", "ATLAS_GROUP_ID", "ATLAS_CLUSTER"):
        os.environ.pop(k, None)
    SA = {"email": "boss@x", "role": "superadmin"}
    r = await sh.system_health(refresh=False, user=SA)
    check(r["render"]["configured"] is False and r["atlas"]["configured"] is False, "no keys -> 'not configured', no error")
    check(not [c for c in CALLS], "no keys -> no provider calls at all")
    check(set(r["atlas"]["missing"]) == {"ATLAS_CLIENT_ID", "ATLAS_CLIENT_SECRET", "ATLAS_GROUP_ID", "ATLAS_CLUSTER"}, "names what's missing")
    check(AUD and AUD[-1][0] == "SYSTEM_HEALTH_VIEWED", "each view audited")

    print("-- configured --")
    os.environ.update(RENDER_API_KEY="rnd_SECRETKEY123", ATLAS_CLIENT_ID="mdb_sa_id_SECRET", ATLAS_CLIENT_SECRET="mdb_sa_sk_SECRET",
                      ATLAS_GROUP_ID="65a1b2c3d4e5f60718293a4b", ATLAS_CLUSTER="Cluster0")
    now = datetime.now(timezone.utc)
    for i, w in enumerate([2, 3, 5, 400]):
        await db.jobs.insert_one({"id": f"j{i}", "run_at": now - timedelta(hours=2), "started_at": now - timedelta(hours=2) + timedelta(seconds=w)})
    await db.jobs.insert_one({"id": "old", "run_at": now - timedelta(days=9), "started_at": now - timedelta(days=9) + timedelta(seconds=999)})
    sh._cache.update(at=0.0, data=None)
    r = await sh.system_health(refresh=False, user=SA)
    blob = json.dumps(r)
    check(not any(x in blob for x in ("rnd_SECRETKEY123", "mdb_sa_id_SECRET", "mdb_sa_sk_SECRET", "ATLAS-TOKEN", "SECRET-ECHO")), "no key, secret, token or provider error body in the reply")
    hosts = {c[1].split("/")[2] for c in CALLS}
    check(hosts == {"api.render.com", "cloud.mongodb.com"}, f"only Render and Atlas are called ({sorted(hosts)})")
    check(all(c[3].get("Authorization") == "Bearer rnd_SECRETKEY123" for c in CALLS if "render.com" in c[1]), "Render key only sent to Render")
    check(all("rnd_" not in json.dumps(c) for c in CALLS if "mongodb.com" in c[1]), "Render key never sent to Atlas")
    rs = {s["label"]: s for s in r["render"]["services"]}
    check(set(rs) == {"api", "worker"} and rs["api"]["id"] == "srv-d98a9057vvec7398pe50", "default API + worker ids used")
    api = rs["api"]
    check(api["mem_p95_pct"] == 58.6 and api["mem_limit_mb"] == 512, f"memory as % of limit ({api['mem_p95_pct']}, {api['mem_limit_mb']} MB)")
    check(api["cpu_p95_pct"] == 20.0 and api["instances"] == 1 and api["requests_7d"] == 2400, "cpu %, instances, requests")
    check(api["latency_p95_ms"] is None and not api["errors"], "latency unavailable on individual plan: n/a, not an error")
    a = r["atlas"]
    check(a["process"] == "cluster0-shard-00-00.ab.mongodb.net:27017", "Atlas: the cluster's primary picked, not another cluster")
    check(a["cpu_p95_pct"] == 12.0 and a["ops_now"] == 4.0 and a["connections_now"] == 40, "Atlas cpu / ops / connections")
    check(a["suggested_indexes"] == [{"namespace": "oakbridge.orders", "index": "email: 1, created_at: -1", "weight": 12.5}], "suggested index shown")
    q = r["queue"]
    check(q["jobs_7d"] == 4 and q["wait_max_s"] == 400 and q["worker_alive"] is True, "queue waits from the last 7 days only")
    L = r["lights"]
    check(L["instances"] == "green" and L["api_memory"] == "green" and L["latency"] == "na" and L["indexes"] == "amber"
          and L["queue"] == "red", f"lights ({L})")
    check(r["verdict"]["title"] == "Time to add Redis", "a 400 s queue wait -> Redis verdict")

    print("-- storage (own connection) --")
    async def _dbs():
        return {"dataSize": 380 * core.MB, "indexSize": 40 * core.MB, "storageSize": 200 * core.MB, "objects": 5}
    async def _cs(name):
        if name == "broken":
            raise RuntimeError("no")
        return {"name": name, "count": 3, "size": {"jobs": 300, "orders": 20}.get(name, 1) * core.MB, "indexes": 0}
    async def _names():
        return ["orders", "jobs", "system.views", "broken"]
    sh._db_stats, sh._coll_stats, db.list_collection_names = _dbs, _cs, _names
    sh._cache.update(at=0.0, data=None)
    r = await sh.system_health(refresh=False, user=SA)
    S = r["storage"]
    check(S["used_mb"] == 420.0 and S["pct"] == 82.0 and S["limit_mb"] == 512, f"live storage % ({S['pct']})")
    check([c["name"] for c in S["top"]] == ["jobs", "orders"] and not S["errors"], "system.* skipped; one unreadable collection skipped quietly")
    check(r["lights"]["storage"] == "red" and r["verdict"]["title"] == "Database almost full", "82% -> red, verdict says so")
    async def _fail():
        raise RuntimeError("not authorized")
    sh._db_stats = _fail
    sh._cache.update(at=0.0, data=None)
    r = await sh.system_health(refresh=False, user=SA)
    check(r["storage"]["pct"] is None and r["storage"]["errors"] == ["the database refused dbStats"] and r["lights"]["storage"] == "na",
          "dbStats refused -> n/a with a line, page still loads")
    sh._db_stats = _dbs

    print("-- cache --")
    n = len(CALLS)
    await sh.system_health(refresh=False, user=SA)
    await sh.system_health(refresh=True, user=SA)
    check(len(CALLS) == n, "cached: no provider calls within 5 minutes, refresh ignored inside 60 s")
    sh._cache["at"] -= 61
    await sh.system_health(refresh=True, user=SA)
    check(len(CALLS) > n, "refresh after 60 s refetches")

    print("-- failures degrade --")
    STATE.update(render_status=401, atlas_token_status=401)
    sh._atlas_token.update(token=None, until=0.0)
    sh._cache.update(at=0.0, data=None)
    r = await sh.system_health(refresh=False, user=SA)
    blob = json.dumps(r)
    check("SECRET-ECHO" not in blob and "rnd_SECRETKEY123" not in blob and "mdb_sa_sk_SECRET" not in blob,
          "provider error bodies and keys never passed through")
    check(any("Render said 401 — check RENDER_API_KEY" in e for e in r["render"]["services"][0]["errors"]), "Render 401 -> readable hint")
    check(any("Atlas sign-in said 401" in e for e in r["atlas"]["errors"]), "Atlas 401 -> readable hint")
    check(r["lights"]["api_memory"] == "na", "no data -> n/a, not green")
    STATE.update(render_status=200, atlas_token_status=200, instances=2)
    sh._cache.update(at=0.0, data=None)
    r = await sh.system_health(refresh=False, user=SA)
    check(r["lights"]["instances"] == "red", "two instances -> red")

    print("-- shape checks --")
    os.environ["ATLAS_GROUP_ID"] = "../../orgs"
    sh._cache.update(at=0.0, data=None)
    n = len([c for c in CALLS if "mongodb.com" in c[1]])
    r = await sh.system_health(refresh=False, user=SA)
    check(len([c for c in CALLS if "mongodb.com" in c[1]]) == n and r["atlas"]["errors"], "bad ATLAS_GROUP_ID -> no Atlas call")

    src = open(os.path.join(os.path.dirname(HERE), "system_health.py"), encoding="utf-8").read()
    check("async def system_health(refresh: bool = Query(False), user: dict = Depends(require_superadmin)):" in src, "endpoint is super admin only")
    check(src.count("allow_redirects=False") == 3, "every provider call refuses redirects")

asyncio.run(main())
print(f"\n{'ALL OK' if not failed else f'{failed} FAILED'}")
sys.exit(1 if failed else 0)
