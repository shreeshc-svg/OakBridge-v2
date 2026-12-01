/* INP guards (Dec 2026): things that made phone taps slow must not come back. Run: node scripts/test-inp-guards.mjs */
import { readFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
const SRC = join(dirname(fileURLToPath(import.meta.url)), "..", "src");
const code = (f) => readFileSync(join(SRC, f), "utf8").replace(/\/\*[\s\S]*?\*\//g, "").replace(/\{\/\*[\s\S]*?\*\/\}/g, "");
let failed = 0;
const check = (c, l) => { console.log((c ? "ok   " : "FAIL ") + l); if (!c) failed++; };
const hdr = code("components/Header.jsx");
check(/bg-white md:bg-\[#FFFFFF\]\/85 md:backdrop-blur-xl/.test(hdr) && !/ backdrop-blur-xl/.test(hdr.replace("md:backdrop-blur-xl", "")),
      "sticky header: no backdrop blur on phones (solid white), frosted from md up");
const an = code("lib/analytics.js");
check(/capture_dead_clicks: false/.test(an) && /disable_surveys: true/.test(an), "PostHog: dead-click tracking and surveys off (unused, cost every tap)");
console.log(failed ? `\n${failed} FAILED` : "\nALL PASSED");
process.exit(failed ? 1 : 0);
