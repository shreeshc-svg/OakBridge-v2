/**
 * The header row must fit laptop screens (Dec 2026).
 *
 * Seen live 16 Dec 2026: after "Ask AI" joined the header, the row (logo, eight
 * tabs, search, Ask AI, ♡, bag, account) was wider than the window from about
 * 1024 to 1365 px — the account icon went off the edge and the whole page
 * scrolled sideways. Measured in the browser: overflow at 1100 and 1280, fits
 * from 1366. These checks keep the room that fix made:
 *     node frontend/scripts/test-header-fit.mjs
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const SRC = join(dirname(fileURLToPath(import.meta.url)), "..", "src");
const strip = (s) => s.replace(/\/\*[\s\S]*?\*\//g, "").replace(/\{\/\*[\s\S]*?\*\/\}/g, "").replace(/^\s*\/\/.*$/gm, "");
const header = strip(readFileSync(join(SRC, "components", "Header.jsx"), "utf8"));
const pill = strip(readFileSync(join(SRC, "lib", "navPill.js"), "utf8"));
const chat = strip(readFileSync(join(SRC, "components", "ChatWidget.jsx"), "utf8"));
let failed = 0;
const check = (c, l) => { console.log((c ? "ok   " : "FAIL ") + l); if (!c) failed += 1; };

check(/<span className="hidden 2xl:inline">Ask AI<\/span>/.test(header) && !/hidden xl:inline">Ask AI/.test(header),
    "'Ask AI' text only from 2xl (1536px); just the ✨ button on laptops");
check(/SearchBox className="hidden md:block w-36 lg:w-32 xl:w-44 2xl:w-52"/.test(header), "search box narrower on laptops");
check(/px-2 xl:px-2\.5 2xl:px-3/.test(pill), "menu tabs reach full padding only at 2xl");
check(!/chat-launcher-label/.test(chat) && !/asterisk-label/.test(chat),
    "no floating 'Ask AI' label beside the launcher (it covered the hero's next arrow)");

console.log(failed ? `\n${failed} FAILED` : "\nALL PASSED");
process.exit(failed ? 1 : 0);
