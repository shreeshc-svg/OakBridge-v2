/* The token-free public GETs (frontend/src/lib/api.js PUBLIC_CACHED) must be
   exactly the API's cached paths (backend/cache.py PUBLIC_TTLS) — Dec 2026.
   If they drift, either signed-in visitors miss the cache again, or a token
   is dropped from a request that needs it. Run: node scripts/test-public-cache.mjs */
import { readFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
let failed = 0;
const check = (c, l) => { console.log((c ? "ok   " : "FAIL ") + l); if (!c) failed++; };

const py = readFileSync(join(ROOT, "backend", "cache.py"), "utf8");
const block = py.slice(py.indexOf("PUBLIC_TTLS = ["), py.indexOf("]\n", py.indexOf("PUBLIC_TTLS = [")));
const backend = [...block.matchAll(/re\.compile\(r"\^\/api(.*?)"\)/g)].map((m) => "^" + m[1]);
const js = readFileSync(join(ROOT, "frontend", "src", "lib", "api.js"), "utf8");
const jsBlock = js.slice(js.indexOf("export const PUBLIC_CACHED = ["), js.indexOf("];", js.indexOf("export const PUBLIC_CACHED = [")));
const frontend = [...jsBlock.matchAll(/^\s*\/(.*)\/,\s*$/gm)].map((m) => m[1].replace(/\\\//g, "/"));
check(backend.length > 10 && backend.length === frontend.length, `same number of paths (${backend.length} / ${frontend.length})`);
const b = new Set(backend), f = new Set(frontend);
const onlyB = [...b].filter((x) => !f.has(x)), onlyF = [...f].filter((x) => !b.has(x));
check(!onlyB.length && !onlyF.length, `identical lists${onlyB.length ? ` — backend only: ${onlyB}` : ""}${onlyF.length ? ` — frontend only: ${onlyF}` : ""}`);

// The rule itself, on real URLs.
const res = frontend.map((s) => new RegExp(s));
const pub = (m, u) => m === "get" && res.some((r) => r.test(u.split("?")[0]));
check(pub("get", "/site-content") && pub("get", "/books?limit=12") && pub("get", "/collections/home_hero_slides"), "public storefront GETs go without the token");
check(!pub("get", "/auth/me") && !pub("get", "/orders/mine") && !pub("get", "/admin/settings") && !pub("get", "/oos/me"), "personal and admin calls keep it");
check(!pub("post", "/books") && !pub("put", "/settings"), "only GETs");
check(/isPublicCached\(config\.method, config\.url\)/.test(js), "the request interceptor uses it");
console.log(failed ? `\n${failed} FAILED` : "\nALL PASSED");
process.exit(failed ? 1 : 0);
