/**
 * Admin → Books → "Look inside by ISBN" (src/components/admin/BulkPreviews.jsx).
 *     node frontend/scripts/test-bulk-previews.mjs
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
const read = (p) => readFileSync(join(ROOT, p), "utf8");
const strip = (s) => s.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
let failed = 0;
const check = (c, l) => { console.log((c ? "ok   " : "FAIL ") + l); if (!c) failed += 1; };

const covers = read("frontend/src/components/admin/BulkCovers.jsx");
const helpers = covers.slice(covers.indexOf("export const booksByIsbn"), covers.indexOf("export default function")).replaceAll("export const", "const");
const { isbnFromName, booksByIsbn } = new Function(`${helpers}; return { isbnFromName, booksByIsbn };`)();
check(["9788169999090.pdf", "978-81-69999-09-0.pdf", "978 8169999090 sample.PDF", "9788169999090_look-inside.pdf"].every((n) => isbnFromName(n) === "9788169999090"),
    "ISBN found in plain, hyphenated, spaced and suffixed names");
check(isbnFromName("DPDP Act sample.pdf") === "", "a name with no ISBN is not guessed");
const idx = booksByIsbn([{ id: "a", isbn: "978-81-69999-09-0" }, { id: "b", isbn: "" }]);
check(idx["9788169999090"].id === "a" && Object.keys(idx).length === 1, "matches a book whose stored ISBN has hyphens; a book without one is never matched");

const src = strip(read("frontend/src/components/admin/BulkPreviews.jsx"));
check(/for \(let n = 0; n < list\.length && !stop\.current; n \+= 1\) \{[\s\S]*?await adminUploadBookPreview\(book\.id, f,/.test(src) && !/Promise\.all|\.map\(async/.test(src),
    "one file at a time, awaited, and can be stopped");
check(/\(!r\.pages \|\| replace\[r\.isbn\]\)/.test(src) && /const ready = !previews \? \[\]/.test(src), "a book that already has pages is sent only when 'replace' is ticked; nothing is sent before that is known");
check(/no book with this ISBN/.test(src) && /two files for this book/.test(src) && /not a PDF/.test(src), "unmatched, duplicate and non-PDF files are listed and skipped");
check(/error: true, text: formatApiError\(e\)/.test(src), "each failure shows the server's own reason");
const be = read("backend/features.py");
const mb = Number(src.match(/const MAX_MB = (\d+);/)[1]);
check(new RegExp(`read_limited\\(file, ${mb} \\* 1024 \\* 1024, "File"\\)[\\s\\S]{0,400}"Preview PDF"`).test(be), "size limit shown matches the server's");
check(/PREVIEW_MAX_PAGES", "40"/.test(be) && /first 40 pages/.test(src), "page limit shown matches the server's");

const api = strip(read("frontend/src/lib/api.js"));
check(/adminUploadBookPreview = \(id, file, onProgress\)[\s\S]{0,200}`\/admin\/books\/\$\{id\}\/preview`/.test(api) && /adminFetchBookPreviews = \(\) => api\.get\("\/admin\/books\/previews"\)/.test(api), "same endpoint as the single upload");
const admin = strip(read("frontend/src/pages/admin/AdminBooks.jsx"));
check(/<BulkPreviews books=\{books\} previews=\{previews\}/.test(admin) && /admin-bulk-previews-button/.test(admin) && /admin-look-inside-count/.test(admin), "button, dialog and count in Admin → Books");
check(/pageCount=\{previews\?\.\[initial\.id\]\?\.pages\}/.test(admin) && !/initial\.preview_paths/.test(admin), "book form reads the saved preview from the admin endpoint (the book list never carried it)");
console.log(failed ? `\n${failed} FAILED` : "\nALL PASSED");
process.exit(failed ? 1 : 0);
