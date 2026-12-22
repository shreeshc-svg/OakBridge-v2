import React, { useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import { BookOpen, X } from "lucide-react";
import { adminUploadBookPreview, formatApiError } from "../../lib/api";
import { booksByIsbn, isbnFromName } from "./BulkCovers";

/*
 * Admin → Books → "Look inside by ISBN" (Dec 2026).
 *
 * Why: "Look inside" was built but none of the 205 in-stock books had pages,
 * because each one meant opening that book's form. Here many sample PDFs are
 * chosen at once, each NAMED BY ISBN ("9788169999090.pdf",
 * "978-81-69999-09-0 sample.pdf"; same matching as "Covers by ISBN"), checked
 * in a list, then sent through the SAME endpoint as the single upload in the
 * book form. The server stays the authority on what is accepted (a real PDF,
 * nothing active in it, 60 MB, first 40 pages); the checks here only save a
 * pointless upload.
 *
 * STRICTLY ONE FILE AT A TIME: the server renders every page on a 512 MB
 * instance that is also serving the shop. Don't turn this loop into Promise.all.
 *
 * A book that already has pages is left alone unless its "replace" box is
 * ticked. That also makes a half-finished run easy to resume: choose the same
 * files again and only the ones that didn't go through are selected.
 */
const MAX_MB = 60;   // backend/features.py, admin_upload_preview

export default function BulkPreviews({ books, previews, onClose, onDone }) {
    const [files, setFiles] = useState([]);
    const [replace, setReplace] = useState({});   // isbn -> true
    const [status, setStatus] = useState({});     // isbn -> { ok?, error?, text }
    const [busy, setBusy] = useState(false);
    const [stopping, setStopping] = useState(false);
    const stop = useRef(false);

    const byIsbn = useMemo(() => booksByIsbn(books), [books]);
    const rows = useMemo(() => {
        const seen = {};
        return files.map((f) => {
            const isbn = isbnFromName(f.name);
            seen[isbn] = (seen[isbn] || 0) + 1;
            return { f, isbn, book: isbn ? byIsbn[isbn] : null };
        }).map((r) => ({
            ...r,
            pages: r.book ? previews?.[r.book.id]?.pages || 0 : 0,
            problem: !/\.pdf$/i.test(r.f.name) ? "not a PDF"
                : !r.isbn ? "no ISBN in the file name"
                : !r.book ? "no book with this ISBN"
                : seen[r.isbn] > 1 ? "two files for this book — keep one"
                : r.f.size > MAX_MB * 1024 * 1024 ? `over ${MAX_MB} MB` : "",
        }));
    }, [files, byIsbn, previews]);
    const existing = rows.filter((r) => !r.problem && r.pages > 0 && !status[r.isbn]?.ok);
    // previews null = not known which books already have pages: nothing is sent
    // blind, or a book's pages could be replaced without anyone being asked.
    const ready = !previews ? [] : rows.filter((r) => !r.problem && !status[r.isbn]?.ok && (!r.pages || replace[r.isbn]));
    const counts = {
        ok: rows.filter((r) => status[r.isbn]?.ok).length,
        failed: rows.filter((r) => status[r.isbn]?.error).length,
        skipped: rows.filter((r) => r.problem).length,
    };

    const mark = (isbn, s) => setStatus((d) => ({ ...d, [isbn]: s }));
    const go = async () => {
        const list = ready;
        stop.current = false;
        setStopping(false);
        setBusy(true);
        let ok = 0;
        let failed = 0;
        for (let n = 0; n < list.length && !stop.current; n += 1) {
            const { isbn, book, f } = list[n];
            mark(isbn, { text: `uploading (${n + 1} of ${list.length})…` });
            try {
                const res = await adminUploadBookPreview(book.id, f, (pct) =>
                    mark(isbn, { text: pct < 100 ? `uploading ${pct}% (${n + 1} of ${list.length})` : `preparing pages (${n + 1} of ${list.length})…` }));
                mark(isbn, { ok: true, text: `✓ ${res.pages} page${res.pages === 1 ? "" : "s"}${res.source_pages > res.pages ? ` of ${res.source_pages}` : ""} live` });
                ok += 1;
            } catch (e) {
                mark(isbn, { error: true, text: formatApiError(e) });
                failed += 1;
                // Signed out or not allowed: every remaining file would say the same.
                if ([401, 403].includes(e?.response?.status)) stop.current = true;
            }
        }
        setBusy(false);
        setStopping(false);
        toast[failed ? "warning" : "success"](`Look inside added to ${ok} book${ok === 1 ? "" : "s"}${failed ? ` — ${failed} failed (see the list)` : ""}.`);
        onDone();
    };

    return (
        <div className="fixed inset-0 z-50 bg-black/40 flex items-start justify-center p-4 overflow-y-auto" data-testid="bulk-previews">
            <div className="bg-white border border-[#002B5C] w-full max-w-3xl my-10 p-6 space-y-4">
                <div className="flex items-start justify-between gap-4">
                    <div>
                        <div className="overline">Look inside by ISBN</div>
                        <p className="text-sm text-[#4B5563] mt-1">
                            Choose sample PDFs named by ISBN (e.g. <span className="font-mono">9788169999090.pdf</span>). Each is matched to its book and
                            listed here first. Only include pages you are happy to show: the first 40 pages of each file go on the book page as pictures (the PDF itself can&apos;t be downloaded).
                        </p>
                    </div>
                    <button type="button" aria-label="Close" onClick={onClose} disabled={busy} className="disabled:opacity-30"><X size={18} /></button>
                </div>
                <label className={`flex items-center gap-2 border-2 border-dashed border-[#E5E7EB] bg-[#F5F7FA] p-4 text-sm text-[#002B5C] ${busy ? "opacity-50" : "hover:border-[#002B5C] cursor-pointer"}`}>
                    <BookOpen size={18} /> {files.length ? `${files.length} file(s) chosen — choose again to replace` : `Choose PDF files (up to ${MAX_MB} MB each)`}
                    <input type="file" accept="application/pdf,.pdf" multiple disabled={busy} className="hidden" data-testid="bulk-previews-input"
                        onChange={(e) => { setFiles([...(e.target.files || [])]); setStatus({}); setReplace({}); e.target.value = ""; }} />
                </label>
                {rows.length > 0 && !previews && (
                    <p className="text-sm text-[#B45309]">Checking which books already have pages… If this stays, close this window and open it again.</p>
                )}
                {rows.length > 0 && (
                    <>
                        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-[#4B5563]" data-testid="bulk-previews-summary">
                            <span><b className="text-[#002B5C]">{ready.length}</b> to upload</span>
                            {counts.skipped > 0 && <span className="text-[#B45309]">{counts.skipped} skipped</span>}
                            {counts.ok > 0 && <span className="text-[#15803D]">{counts.ok} done</span>}
                            {counts.failed > 0 && <span className="text-[#CC0033]">{counts.failed} failed</span>}
                            {existing.length > 1 && (
                                <label className="inline-flex items-center gap-2 ml-auto">
                                    <input type="checkbox" disabled={busy} data-testid="bulk-previews-replace-all"
                                        checked={existing.every((r) => replace[r.isbn])}
                                        onChange={(e) => setReplace(Object.fromEntries(existing.map((r) => [r.isbn, e.target.checked])))} />
                                    Replace all {existing.length} that already have pages
                                </label>
                            )}
                        </div>
                        <div className="max-h-[50vh] overflow-y-auto border border-[#E5E7EB]">
                            <table className="w-full text-sm">
                                <thead><tr className="text-left text-xs text-[#6B7280] bg-[#F9FAFB]"><th className="p-2">File</th><th>Book</th><th className="p-2">Status</th></tr></thead>
                                <tbody>
                                    {rows.map((r, i) => {
                                        const s = r.problem ? null : status[r.isbn];
                                        return (
                                            <tr key={i} className="border-t border-[#F3F4F6] align-top">
                                                <td className="p-2 font-mono text-xs break-all">{r.f.name}</td>
                                                <td className="py-2 pr-2">{r.book ? r.book.title : <span className="text-[#9CA3AF]">—</span>}</td>
                                                <td className="p-2 text-xs max-w-[260px]">
                                                    {r.problem ? <span className="text-[#B45309]">{r.problem}</span>
                                                        : s ? <span className={s.ok ? "text-[#15803D]" : s.error ? "text-[#CC0033]" : "text-[#002B5C]"}>{s.text}</span>
                                                        : r.pages ? (
                                                            <label className="inline-flex items-start gap-1.5 text-[#4B5563]">
                                                                <input type="checkbox" disabled={busy} checked={!!replace[r.isbn]} className="mt-0.5"
                                                                    onChange={(e) => setReplace((d) => ({ ...d, [r.isbn]: e.target.checked }))} />
                                                                already has {r.pages} page{r.pages === 1 ? "" : "s"} — replace
                                                            </label>
                                                        ) : <span className="text-[#4B5563]">ready</span>}
                                                </td>
                                            </tr>
                                        );
                                    })}
                                </tbody>
                            </table>
                        </div>
                    </>
                )}
                <div className="flex items-center justify-end gap-3">
                    {busy && <span className="mr-auto text-xs text-[#4B5563]">Keep this page open until it finishes.</span>}
                    {busy ? (
                        <button type="button" disabled={stopping} onClick={() => { stop.current = true; setStopping(true); }} className="px-4 py-2 text-sm border border-[#E5E7EB] disabled:opacity-50">
                            {stopping ? "Stopping after this file…" : "Stop after this file"}
                        </button>
                    ) : (
                        <button type="button" onClick={onClose} className="px-4 py-2 text-sm border border-[#E5E7EB]">Close</button>
                    )}
                    <button type="button" disabled={busy || !ready.length} onClick={go} data-testid="bulk-previews-go"
                        className="px-4 py-2 text-sm bg-[#002B5C] text-white disabled:opacity-40">
                        {busy ? "Uploading…" : `Upload ${ready.length} file${ready.length === 1 ? "" : "s"}`}
                    </button>
                </div>
            </div>
        </div>
    );
}
