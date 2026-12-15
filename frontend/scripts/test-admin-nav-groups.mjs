/*
 * Admin sidebar in collapsible groups (Dec 2026). Every section in ADMIN_NAV
 * must sit in exactly one place (top or one group) — a new section that isn't
 * placed would otherwise be easy to lose. Run: node scripts/test-admin-nav-groups.mjs
 */
import { readFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
const SRC = join(dirname(fileURLToPath(import.meta.url)), "..", "src");
let failed = 0;
const check = (c, l) => { console.log((c ? "ok   " : "FAIL ") + l); if (!c) failed++; };
const nav = readFileSync(join(SRC, "lib/adminNav.js"), "utf8");
const list = nav.slice(nav.indexOf("export const ADMIN_NAV = ["), nav.indexOf("];", nav.indexOf("export const ADMIN_NAV = [")));
const all = [...list.matchAll(/to: "([^"]+)"/g)].map((m) => m[1]);
const top = [...nav.slice(nav.indexOf("export const NAV_TOP"), nav.indexOf("\n", nav.indexOf("export const NAV_TOP"))).matchAll(/"([^"]+)"/g)].map((m) => m[1]);
const gsrc = nav.slice(nav.indexOf("export const NAV_GROUPS"), nav.indexOf("];", nav.indexOf("export const NAV_GROUPS")));
const groups = [...gsrc.matchAll(/key: "([a-z]+)", label: "([^"]+)".*?items: \[([^\]]*)\]/g)].map((m) => ({ key: m[1], label: m[2], items: [...m[3].matchAll(/"([^"]+)"/g)].map((x) => x[1]) }));
const placed = [...top, ...groups.flatMap((g) => g.items)];
check(all.length === 34 && groups.length === 6, `34 sections, 6 groups (${all.length}, ${groups.length})`);
check(all.every((to) => placed.filter((p) => p === to).length === 1), "every section is in exactly one place");
check(placed.every((p) => all.includes(p)), "no group names a section that doesn't exist");
check(JSON.stringify(top) === JSON.stringify(["/admin", "/admin/users", "/admin/asterisk-chats"]), "Dashboard, Users and Asterisk AI stay on top");
check(JSON.stringify(groups.map((g) => g.label)) === JSON.stringify(["Orders & Stock", "Catalogue", "Marketing", "Website", "Inbox", "Admin"]), "the agreed groups, in order");
check(groups.find((g) => g.key === "marketing").items.includes("/admin/coupons") && groups.find((g) => g.key === "marketing").items.includes("/admin/waitlists"), "coupons and waitlists under Marketing");
const lay = readFileSync(join(SRC, "pages/admin/AdminLayout.jsx"), "utf8");
check(/groupedNav\(navOrder, \(l\) => canPath\(user, l\.to\)\)/.test(lay), "the sidebar still hides what this person can't open");
check(/const open = here \|\| openGroups\.includes\(sct\.key\)/.test(lay) && /cur\.includes\(key\) \? cur\.filter/.test(lay), "several groups can be open; the current page's group is always open");
check(/localStorage\.setItem\(OPEN_KEY/.test(lay) && /try \{[\s\S]*?JSON\.parse\(localStorage\.getItem\(OPEN_KEY\)/.test(lay), "open groups remembered per browser (storage failures tolerated)");
const set = readFileSync(join(SRC, "pages/admin/AdminSettings.jsx"), "utf8");
check(/\{isSuperadmin\(user\?\.role\) && \(\s*<div className="border border-\[#E5E7EB\] bg-white p-6" data-testid="admin-nav-order">/.test(set), "the reorder panel is for super admins only");
check(/moveNav\(links, i, -1\)/.test(set), "links move within their group");
console.log(failed ? `\n${failed} FAILED` : "\nALL PASSED");
process.exit(failed ? 1 : 0);
