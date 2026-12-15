/**
 * Asterisk chat fits the VISIBLE screen on every device (Dec 2026).
 *
 * Seen live on an iPhone (16 Dec 2026): with the keyboard open the typing box
 * was under the keyboard and the header rode up over the page. iOS / iPadOS
 * Safari and Android Chrome keep the layout viewport the same height when the
 * keyboard opens, so a box pinned with bottom: … ends up behind it. These
 * checks keep the fix from being undone by a restyle:
 *     node frontend/scripts/test-asterisk-viewport.mjs
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const SRC = join(dirname(fileURLToPath(import.meta.url)), "..", "src");
const w = readFileSync(join(SRC, "components", "ChatWidget.jsx"), "utf8");
const code = w.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
let failed = 0;
const check = (c, l) => { console.log((c ? "ok   " : "FAIL ") + l); if (!c) failed += 1; };

check(/window\.visualViewport/.test(code) && /v\?\.addEventListener\("resize", update\)/.test(code) && /v\?\.addEventListener\("scroll", update\)/.test(code),
    "follows window.visualViewport (keyboard, rotation, split screen)");
check(/matchMedia\("\(max-width: 767px\), \(max-height: 520px\)"\)/.test(code),
    "full-screen sheet on phones AND on short screens (a phone on its side)");
check(/style=\{vv\?\.sheet \? \{ top: vv\.top, height: vv\.h \} : cardStyle\}/.test(code),
    "sheet = exactly the visible part of the screen; tablets/desktops get the card style");
check(/bottom: vv\.lift \+ 96/.test(code) && /maxHeight: Math\.min\(600, Math\.max\(260, vv\.h - 120\)\)/.test(code),
    "tablet / desktop card is lifted above an on-screen keyboard and never taller than what's visible");
check(/Object\.assign\(body\.style, \{ position: "fixed", top: `-\$\{y\}px`, width: "100%", overflow: "hidden" \}\)/.test(code)
    && /window\.scrollTo\(0, y\)/.test(code),
    "phone sheet pins the page behind where it was (position: fixed — overflow:hidden alone doesn't stop iOS) and puts it back on close");
check(/addEventListener\("touchmove", onMove, \{ passive: false \}\)/.test(code) && /if \(\(dy > 0 && atTop\) \|\| \(dy < 0 && atEnd\)/.test(code),
    "drags only move the message list, never past its ends into the page (16 Dec 2026: text slid under the header)");
check(/data-testid="chat-sheet" className="fixed inset-0 z-\[60\] bg-\[#F5F7FA\]"/.test(code),
    "opaque layer over the whole page on phones — nothing shows through beside iOS's keyboard bar");
check(!/scrollIntoView/.test(code) && /el\.scrollTo\(\{ top: el\.scrollHeight/.test(code),
    "newest message shown by scrolling the list only (scrollIntoView also moves the page on iOS)");
check(/flex-1 min-h-0 overflow-y-auto overscroll-contain/.test(code), "message list: shrinks with the sheet and keeps its scroll to itself");
check(/matchMedia\("\(pointer: fine\)"\)\.matches\) inputRef\.current\?\.focus\(\)/.test(code),
    "keyboard isn't popped open on phones/tablets when the chat opens");
check(/useLayoutEffect\(\(\) => \{\s*if \(!open/.test(code), "measured before the first paint (no one-frame flash of the desktop card)");
check(/whitespace-nowrap \$\{vv\?\.kb \? "hidden" : ""\}/.test(code) && !/mt-3 flex flex-wrap gap-1\.5 text-\[11px\]/.test(code),
    "header chips: one row, hidden while the keyboard is up (no tall wrapping header)");
check(/env\(safe-area-inset-bottom\)/.test(code), "footer clears the iPhone home indicator");
check(/z-\[60\]/.test(code), "sheet sits above the bottom tray and the launcher");
check(/className="flex-1 min-w-0 py-2 text-base md:text-sm/.test(code), "16 px input on phones (smaller makes iOS zoom the page)");

console.log(failed ? `\n${failed} FAILED` : "\nALL PASSED");
process.exit(failed ? 1 : 0);
