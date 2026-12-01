import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { titleFor, useBindings } from "../../lib/binding";

// A count that went below zero after packing/removing books: tell the person
// holding the phone which books to count, while they are standing there.
const warnBelowZero = (list) => {
    (list || []).forEach((b) => toast.warning(`${titleFor(b.title, b.book_id || b.id)}: warehouse count is now ${b.wh_stock}. ${b.note}`, { duration: 12000 }));
};
// The server refuses a document with the same party and the same books as
// one already done (two photos of one invoice have nothing else in common
// when no number was read). Ask once; "yes" sends confirm_similar.
const isSimilarDoc = (e) => e?.response?.status === 409 && e?.response?.data?.detail?.code === "similar_doc";
import { ArrowLeft, Camera, FileSpreadsheet, FileText, PackagePlus, PackageMinus, Search, ScanBarcode, Truck } from "lucide-react";
import {
    whState, whLookup, whBooks, whUploadDoc, whConfirmDoc, whReport, whMove, whDocFile, whInbox, whAck, whReopen, whCancelledParcel, whGetDoc, whOpenOrders, whAddPage,
    whLabels, whOwed, whOwedSent, saveBlob, formatApiError,
} from "../../lib/api";
import { useAuth } from "../../context/AuthContext";
import NoIndex from "../../components/NoIndex";
import MarketplaceSheet from "./WarehouseMarketplace";
import { searchBooks } from "../../lib/bookSearch";

/**
 * The warehouse phone screen (/warehouse).
 *
 * Written for one person, on a phone, who already works through WhatsApp
 * photos and has a barcode scanner. So: one job per screen, big buttons, plain
 * words, and the cursor always waiting in a scan box — a USB or Bluetooth
 * scanner types the ISBN and presses Enter, which is all a scan box needs.
 *
 * Nothing here trusts the automatic reading on its own. Every line can be
 * changed, removed or added by hand before Sync, and "Enter by hand" skips the
 * reading entirely. Practice mode runs the same screens without moving stock.
 */

const BIG = "w-full flex items-center gap-4 border-2 px-5 py-5 text-left text-lg font-medium bg-white active:scale-[0.99] transition";
const BTN = "px-4 py-3 text-base font-medium disabled:opacity-50";

const IN_REASONS = [["return", "Return (good copy)"], ["correction_in", "Correction: add"]];
const OUT_REASONS = [["damaged", "Damaged"], ["sample", "Sample / gift"], ["author_copy", "Author copy"],
    ["sale_offline", "Bulk / shop order"], ["office", "Sent to office"], ["amazon_fba", "Sent to Amazon FBA"], ["amazon_vendor_po", "Amazon Vendor PO"],
    ["correction_out", "Correction: remove"]];

/* In-page confirm box (Nov 2026). The browser's own confirm() pop-up is
   silently BLOCKED in some places — Chrome after "don't let this page show
   more dialogs", embedded / in-app browsers — and then returns "Cancel" at
   once, so "Done" on a courier run did nothing at all. Every question on
   this screen now opens inside the page instead. */
let openAsk = null;
export const askConfirm = (message) => new Promise((resolve) => (openAsk ? openAsk(message, resolve) : resolve(window.confirm(message))));

function ConfirmHost() {
    const [q, setQ] = useState(null);
    useEffect(() => { openAsk = (message, resolve) => setQ({ message, resolve }); return () => { openAsk = null; }; }, []);
    if (!q) return null;
    const answer = (v) => { q.resolve(v); setQ(null); };
    return (
        <div className="fixed inset-0 z-50 grid place-items-center bg-black/50 p-4" role="dialog" aria-modal="true" data-testid="wh-confirm-box">
            <div className="bg-white w-full max-w-md p-5 shadow-2xl">
                <p className="text-base text-[#111827] whitespace-pre-line leading-relaxed">{q.message}</p>
                <div className="mt-5 grid grid-cols-2 gap-3">
                    <button type="button" onClick={() => answer(false)} className="py-3 text-lg border-2 border-[#E5E7EB] text-[#002B5C]" data-testid="wh-confirm-no">Cancel</button>
                    <button type="button" onClick={() => answer(true)} className="py-3 text-lg bg-[#15803D] text-white font-medium" data-testid="wh-confirm-yes" autoFocus>OK</button>
                </div>
            </div>
        </div>
    );
}

export default function WarehouseApp() {
    const { user } = useAuth();
    useBindings(whBooks);   // HB / PB after every title on these screens (lib/binding.js)
    const [state, setState] = useState(null);
    const [screen, setScreen] = useState("home");
    const [practice, setPractice] = useState(false);

    useEffect(() => {
        whState().then(setState).catch(() => setState({ mode: "error" }));
    }, []);

    // A carton the team sent back, reopened for repacking in the "out" screen.
    const [repack, setRepack] = useState(null);
    const back = () => { setRepack(null); setScreen("home"); };
    const chip = !state ? "" : state.mode === "live" ? "LIVE" : state.mode === "trial" ? "TRIAL" : "NOT STARTED";

    return (
        <div className="min-h-screen bg-[#F5F7FA]" data-testid="warehouse-app">
            <NoIndex title="Warehouse" />
            <ConfirmHost />
            <header className="sticky top-0 z-10 bg-[#002B5C] text-white px-4 py-3 flex items-center gap-3">
                {screen !== "home" ? (
                    <button type="button" onClick={back} aria-label="Back" className="p-1"><ArrowLeft size={22} /></button>
                ) : null}
                <div className="font-serif text-xl flex-1">Warehouse</div>
                <span className="text-[10px] font-mono tracking-widest border border-white/40 px-2 py-0.5">{chip}</span>
                <label className="flex items-center gap-2 text-sm">
                    <input type="checkbox" checked={practice} onChange={(e) => setPractice(e.target.checked)}
                        data-testid="wh-practice" className="w-5 h-5" />
                    Practice
                </label>
            </header>
            {practice && (
                <div className="bg-[#F59E0B] text-[#002B5C] text-sm font-medium px-4 py-2 text-center">
                    Practice mode — nothing here changes stock.
                </div>
            )}
            {state?.mode === "off" && !practice && (
                <div className="bg-[#CC0033]/10 text-[#CC0033] text-sm px-4 py-2">
                    The trial has not been started yet. Use Practice, or ask your manager to start it.
                </div>
            )}

            <main className="max-w-xl mx-auto p-4">
                {screen === "home" && (
                    <div className="space-y-3">
                        <Inbox onRepack={(d) => { setRepack(d); setScreen("out"); }}
                            onOpenJob={(d) => { setRepack(d); setScreen(d.direction); }} />
                        <StillToSend />
                        <p className="text-sm text-[#4B5563]">Hello {user?.name?.split(" ")[0] || ""}. What are you doing?</p>
                        <button type="button" className={`${BIG} border-[#15803D]`} onClick={() => setScreen("in")} data-testid="wh-go-in">
                            <PackagePlus size={30} className="text-[#15803D]" /> Books arrived from printer
                        </button>
                        <button type="button" className={`${BIG} border-[#002B5C]`} onClick={() => setScreen("out")} data-testid="wh-go-out">
                            <PackageMinus size={30} className="text-[#002B5C]" /> Pack an invoice (carton out)
                        </button>
                        <button type="button" className={`${BIG} border-[#7C3AED]`} onClick={() => setScreen("courier")} data-testid="wh-go-courier">
                            <Truck size={30} className="text-[#7C3AED]" /> Courier sheet (parcels out)
                        </button>
                        <button type="button" className={`${BIG} border-[#F97316]`} onClick={() => setScreen("marketplace")} data-testid="wh-go-marketplace">
                            <FileSpreadsheet size={30} className="text-[#F97316]" /> Upload Amazon / Flipkart sheet
                        </button>
                        <button type="button" className={`${BIG} border-[#F59E0B]`} onClick={() => setScreen("move")} data-testid="wh-go-move">
                            <ScanBarcode size={30} className="text-[#B4750F]" /> One book in or out
                        </button>
                        <button type="button" className={`${BIG} border-[#E5E7EB]`} onClick={() => setScreen("check")} data-testid="wh-go-check">
                            <Search size={30} className="text-[#4B5563]" /> Check stock
                        </button>
                    </div>
                )}
                {(screen === "in" || screen === "out") && (
                    <DocFlow key={`${screen}-${repack?.id || ""}`} direction={screen} practice={practice} onDone={back}
                        initialDoc={repack?.direction === screen ? repack : null} />
                )}
                {screen === "courier" && (
                    <CourierFlow key={repack?.id || "new"} practice={practice} onDone={back}
                        initialDoc={repack?.direction === "courier" ? repack : null} />
                )}
                {screen === "marketplace" && <MarketplaceSheet practice={practice} onDone={back} />}
                {screen === "move" && <SingleMove practice={practice} />}
                {screen === "check" && <CheckStock />}
            </main>
        </div>
    );
}

/* --------------------------------------------------------------- inbox --- */
// The warehouse person's notifications. Cartons he packs wait for the office
// (order-management team) to approve; this is where he learns the answer.
// Checked on open, every minute while the home screen shows, and whenever the
// phone comes back to the tab — no push service or SMS template needed.
const INBOX_POLL_MS = 60000;

function Inbox({ onRepack, onOpenJob }) {
    const [box, setBox] = useState(null);
    const [busy, setBusy] = useState("");
    const seenReady = useRef(null);

    const load = useCallback(() => {
        whInbox().then((b) => {
            // A new approval while he is looking: say so, and buzz the phone.
            if (seenReady.current !== null && b.ready.length > seenReady.current) {
                toast.success("A carton was approved — ready to ship.");
                try { navigator.vibrate?.(200); } catch { /* not supported */ }
            }
            seenReady.current = b.ready.length;
            setBox(b);
        }).catch(() => {});
    }, []);

    useEffect(() => {
        load();
        const t = setInterval(load, INBOX_POLL_MS);
        const onVis = () => { if (document.visibilityState === "visible") load(); };
        document.addEventListener("visibilitychange", onVis);
        return () => { clearInterval(t); document.removeEventListener("visibilitychange", onVis); };
    }, [load]);

    const act = async (id, fn) => {
        setBusy(id);
        try { await fn(); load(); } catch (e) { toast.error(formatApiError(e)); load(); } finally { setBusy(""); }
    };
    const repack = (id) => act(id, async () => onRepack(await whReopen(id)));

    if (!box) return null;
    const cancelledOrders = box.cancelled_orders || [];
    const toDo = box.to_do || [];
    const total = box.ready.length + box.sent_back.length + box.cancelled.length + cancelledOrders.length + toDo.length;
    const openJob = (id) => act(id, async () => onOpenJob(await whGetDoc(id)));
    const JOB = { out: "📤 Carton to pack", in: "📥 Books arriving — check them in", courier: "🚚 Courier sheet to do" };
    if (!total && !box.waiting.length) return null;

    const Card = ({ d, tone, children }) => (
        <div className={`border-2 ${tone} bg-white p-3`} data-testid="wh-inbox-card">
            <div className="font-medium text-[#002B5C]">
                {d.party_name || "—"}{d.doc_number ? ` · ${d.doc_number}` : ""}
            </div>
            <div className="text-sm text-[#4B5563]">
                {d.units} cop{d.units === 1 ? "y" : "ies"}: {d.lines.map((l) => `${titleFor(l.title, l.book_id)} ×${l.packed}`).join(", ")}
            </div>
            {children}
        </div>
    );

    return (
        <section className="space-y-2" data-testid="wh-inbox">
            {total > 0 && (
                <div className="text-sm font-medium text-[#002B5C]">
                    🔔 {total} carton{total === 1 ? "" : "s"} need{total === 1 ? "s" : ""} you
                </div>
            )}
            {toDo.map((d) => (
                <div key={d.id} className="border-2 border-[#002B5C] bg-white p-3" data-testid="wh-job">
                    <div className="font-medium text-[#002B5C]">{JOB[d.direction]}</div>
                    <div className="text-sm text-[#4B5563]">
                        {d.party_name || "—"}{d.doc_number ? ` · ${d.doc_number}` : ""} · {d.direction === "courier" ? `${d.parcels} parcel(s)` : `${d.lines} line(s)`} · sent by the office
                    </div>
                    <button type="button" disabled={busy === d.id} className={`${BTN} mt-2 w-full bg-[#002B5C] text-white`}
                        onClick={() => openJob(d.id)} data-testid="wh-open-job">
                        Open
                    </button>
                </div>
            ))}
            {box.ready.map((d) => (
                <Card key={d.id} d={d} tone="border-[#15803D]">
                    <div className="text-sm text-[#15803D] font-medium mt-1">✅ Approved — ready to ship{d.approved_by ? ` (by ${d.approved_by})` : ""}</div>
                    <button type="button" disabled={busy === d.id} className={`${BTN} mt-2 w-full bg-[#15803D] text-white`}
                        onClick={() => act(d.id, () => whAck(d.id, "shipped"))} data-testid="wh-shipped">
                        Shipped
                    </button>
                </Card>
            ))}
            {box.sent_back.map((d) => (
                <Card key={d.id} d={d} tone="border-[#F59E0B]">
                    <div className="text-sm text-[#B4750F] font-medium mt-1">↩️ Sent back: {d.review_note}</div>
                    <button type="button" disabled={busy === d.id} className={`${BTN} mt-2 w-full bg-[#002B5C] text-white`}
                        onClick={() => repack(d.id)} data-testid="wh-repack">
                        Pack again
                    </button>
                </Card>
            ))}
            {box.cancelled.map((d) => (
                <Card key={d.id} d={d} tone="border-[#CC0033]">
                    <div className="text-sm text-[#CC0033] font-medium mt-1">✖ Cancelled — do not ship. {d.review_note}</div>
                    <div className="text-xs text-[#4B5563]">The copies are back in stock. Put them back on the shelf.</div>
                    <button type="button" disabled={busy === d.id} className={`${BTN} mt-2 w-full border-2 border-[#CC0033] text-[#CC0033]`}
                        onClick={() => act(d.id, () => whAck(d.id, "unpacked"))} data-testid="wh-unpacked">
                        Unpacked
                    </button>
                </Card>
            ))}
            {cancelledOrders.map((o) => (
                <div key={o.id} className="border-2 border-[#CC0033] bg-white p-3" data-testid="wh-cancelled-order">
                    <div className="font-medium text-[#002B5C]">Website order {o.order_number} · {o.name}</div>
                    <div className="text-sm text-[#4B5563]">{o.lines.map((l) => `${l.title} ×${l.qty}`).join(", ")}</div>
                    <div className="text-sm text-[#CC0033] font-medium mt-1">✖ Cancelled. {o.cancel_reason} Is the parcel still here?</div>
                    <div className="grid grid-cols-2 gap-2 mt-2">
                        <button type="button" disabled={busy === o.id} className={`${BTN} bg-[#002B5C] text-white`}
                            onClick={() => act(o.id, async () => {
                                const r = await whCancelledParcel(o.id, true);
                                toast.success(`Unpack it — ${r.copies} cop${r.copies === 1 ? "y" : "ies"} back in stock.`);
                            })} data-testid="wh-parcel-here">
                            Still here — unpack
                        </button>
                        <button type="button" disabled={busy === o.id} className={`${BTN} border-2 border-[#4B5563] text-[#4B5563]`}
                            onClick={() => act(o.id, () => whCancelledParcel(o.id, false))} data-testid="wh-parcel-gone">
                            Already gone
                        </button>
                    </div>
                </div>
            ))}
            {box.waiting.length > 0 && (
                <div className="text-xs text-[#4B5563]">
                    ⏳ Waiting for the office to approve: {box.waiting.map((d) => d.party_name || d.doc_number || "carton").join(", ")}. Don't ship these yet.
                </div>
            )}
        </section>
    );
}

/* ------------------------------------------------------------ scan box --- */
function ScanBox({ onCode, placeholder = "Scan or type ISBN, then Enter", autoFocus = true }) {
    const [v, setV] = useState("");
    return (
        <form onSubmit={(e) => { e.preventDefault(); if (v.trim()) { onCode(v.trim()); setV(""); } }}>
            <input value={v} onChange={(e) => setV(e.target.value)} autoFocus={autoFocus} inputMode="numeric"
                placeholder={placeholder} data-testid="wh-scan"
                className="w-full border-2 border-[#002B5C] px-4 py-3 text-lg font-mono bg-white" />
        </form>
    );
}

const isbnOf = (s) => String(s || "").replace(/[^0-9Xx]/g, "").toUpperCase();

/* ------------------------------------------------------- bill / invoice --- */
// Lines for a carton reopened after the team sent it back: what he confirmed
// last time (books he fixed or added by hand included), back at the invoice
// quantity and with nothing packed, since he repacks from scratch.
const repackLines = (d) => {
    const read = Object.fromEntries((d.read_lines || []).filter((r) => r.line_no != null).map((r) => [r.line_no, r]));
    const prev = d.confirmed_lines || [];
    if (!prev.length) return (d.read_lines || []).map((l) => ({ ...l, packed: 0 }));
    return prev.map((c) => ({
        ...(read[c.line_no] || { line_no: null, doc_title: "Added by hand", candidates: [] }),
        book_id: c.book_id, include: c.include, qty: c.invoiced ?? read[c.line_no]?.qty ?? c.qty, packed: 0,
    }));
};

/*
 * More than one page (Dec 2026; backend/warehouse_pages.py): a bill, invoice
 * or label sheet that runs to several pages. Each page added is read and its
 * lines / parcels are ADDED to this document — nothing already checked is
 * touched. Shows every page so any can be opened.
 */
function MorePages({ doc, label, onAdded }) {
    const cam = useRef(null);
    const fileIn = useRef(null);
    const [busy, setBusy] = useState(false);
    const pages = 1 + (doc.pages || []).length;
    const add = async (files) => {
        const list = Array.from(files || []);
        if (!list.length) return;
        setBusy(true);
        try {
            for (const f of list) {
                const r = await whAddPage(doc.id, f);
                onAdded(r);
                if (r.note) toast.error(`Page ${r.page}: ${r.note}`);
                else toast.success(`Page ${r.page} read — ${r.added} added. Check them below.`);
            }
        } catch (e) {
            toast.error(formatApiError(e));
        } finally {
            setBusy(false);
            if (cam.current) cam.current.value = "";
            if (fileIn.current) fileIn.current.value = "";
        }
    };
    const view = async (n) => {
        try { window.open(URL.createObjectURL(await whDocFile(doc.id, false, n)), "_blank", "noopener"); }
        catch { toast.error("Could not open the file."); }
    };
    if (doc.status && doc.status !== "draft") return null;
    return (
        <div className="bg-white border border-[#E5E7EB] p-3 space-y-2" data-testid="wh-more-pages">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
                <b className="text-[#002B5C]">{pages} page{pages === 1 ? "" : "s"}</b>
                {doc.file_path && Array.from({ length: pages }, (_, i) => (
                    <button key={i} type="button" onClick={() => view(i + 1)} className="underline text-[#002B5C] min-h-[36px]">View page {i + 1}</button>
                ))}
            </div>
            <input ref={cam} type="file" accept="image/*" capture="environment" hidden onChange={(e) => add(e.target.files)} />
            <input ref={fileIn} type="file" accept="image/*,application/pdf" multiple hidden onChange={(e) => add(e.target.files)} />
            <div className="grid grid-cols-2 gap-2">
                <button type="button" disabled={busy} onClick={() => cam.current.click()} className={`${BTN} border-2 border-[#002B5C] bg-white text-[#002B5C]`} data-testid="wh-add-page-photo">
                    {busy ? "Reading…" : `＋ Photo of next page`}
                </button>
                <button type="button" disabled={busy} onClick={() => fileIn.current.click()} className={`${BTN} border-2 border-[#E5E7EB] bg-white text-[#002B5C]`} data-testid="wh-add-page-file">
                    ＋ Pages from files
                </button>
            </div>
            <div className="text-xs text-[#6B7280]">More than one page in this {label}? Add each page — its {label === "courier sheet" ? "parcels" : "books"} are added below.</div>
        </div>
    );
}

function DocFlow({ direction, practice, onDone, initialDoc = null }) {
    const [busy, setBusy] = useState(false);
    const [doc, setDoc] = useState(initialDoc);
    const [lines, setLines] = useState(() => (initialDoc ? repackLines(initialDoc) : []));
    const [books, setBooks] = useState([]);
    const [head, setHead] = useState(() => ({
        doc_number: initialDoc?.doc_number || "", party_name: initialDoc?.party_name || "",
        party_kind: initialDoc?.party_kind || "sale_offline",
    }));
    const cam = useRef(null);
    const fileIn = useRef(null);
    const isOut = direction === "out";

    useEffect(() => { whBooks().then(setBooks).catch(() => {}); }, []);
    const byId = useMemo(() => Object.fromEntries(books.map((b) => [b.id, b])), [books]);

    // A bill / invoice page added later: its lines join the list (nothing
    // already checked changes); header fields only fill what's still empty.
    const pageAdded = (r) => {
        setDoc((d) => ({ ...d, ...r.doc }));
        const fresh = (r.doc.read_lines || []).filter((l) => l.page === r.page).map((l) => ({ ...l, packed: 0 }));
        setLines((ls) => [...ls, ...fresh]);
        setHead((h) => ({ ...h, doc_number: h.doc_number || r.doc.doc_number || "", party_name: h.party_name || r.doc.party_name || "" }));
    };
    // Several photos chosen at once: the first makes the document, the rest are its next pages.
    const startMany = async (files) => {
        const list = Array.from(files || []);
        if (!list.length) return;
        const d = await start(list[0]);
        for (const f of d ? list.slice(1) : []) {
            try { pageAdded(await whAddPage(d.id, f)); } catch (e) { toast.error(formatApiError(e)); break; }
        }
    };

    const start = async (file) => {
        setBusy(true);
        try {
            const d = await whUploadDoc(direction, file, practice);
            setDoc(d);
            setHead({ doc_number: d.doc_number || "", party_name: d.party_name || "", party_kind: d.party_kind || "sale_offline" });
            setLines((d.read_lines || []).map((l) => ({ ...l, packed: 0 })));
            if (d.error) toast.error(d.error);
            else if (file) toast.success(`Read ${d.read_lines.length} line(s). Check each one.`);
            return d;
        } catch (e) {
            toast.error(formatApiError(e));
            return null;
        } finally {
            setBusy(false);
        }
    };

    const setLine = (i, patch) => setLines((ls) => ls.map((l, k) => (k === i ? { ...l, ...patch } : l)));
    const addLine = (bookId) => {
        if (!bookId) return;
        setLines((ls) => [...ls, { line_no: null, book_id: bookId, qty: 1, include: true, packed: 0, doc_title: "Added by hand", candidates: [] }]);
    };

    const onScan = (code) => {
        const isbn = isbnOf(code);
        const book = books.find((b) => isbnOf(b.isbn) === isbn);
        if (!book) return toast.error(`No book with ISBN ${isbn}`);
        const i = lines.findIndex((l) => l.include && l.book_id === book.id);
        if (i === -1) return toast.error(`"${book.title}" is NOT on this invoice.`);
        const l = lines[i];
        if (l.packed >= l.qty) return toast.error(`Already packed all ${l.qty} of "${book.title}".`);
        setLine(i, { packed: l.packed + 1 });
    };

    const included = lines.filter((l) => l.include && l.book_id);
    const units = included.reduce((s, l) => s + Number(l.qty || 0), 0);
    const packedUnits = included.reduce((s, l) => s + Number(l.packed || 0), 0);

    const confirm = async () => {
        let send = lines;
        if (isOut) {
            const short = included.filter((l) => l.packed < l.qty);
            if (short.length) {
                const msg = short.map((l) => `${byId[l.book_id]?.title || "?"}: packed ${l.packed} of ${l.qty}`).join("\n");
                if (!await askConfirm(`Some books are short:\n\n${msg}\n\nSave only what is packed?`)) return;
            }
            // qty becomes what is packed; invoiced keeps the invoice number so
            // the approver sees "packed 10 of 12".
            send = lines.map((l) => (l.include && l.book_id ? { ...l, invoiced: Number(l.qty) || 0, qty: l.packed } : l));
        }
        setBusy(true);
        const body = {
            lines: send.map((l) => ({
                line_no: l.line_no, book_id: l.book_id, qty: Number(l.qty) || 0, include: !!l.include,
                invoiced: l.invoiced ?? null,
            })),
            doc_number: head.doc_number, party_name: head.party_name,
            party_kind: isOut ? head.party_kind : undefined,
        };
        try {
            let res;
            try {
                res = await whConfirmDoc(doc.id, body);
            } catch (e) {
                if (!isSimilarDoc(e)) throw e;
                if (!await askConfirm(`${formatApiError(e)}\n\nOK = yes, count it as a second ${isOut ? "carton" : "delivery"}.\nCancel = no, it is the same one (nothing is counted).`)) return;
                res = await whConfirmDoc(doc.id, { ...body, confirm_similar: true });
            }
            toast.success(res.practice ? "Practice saved — stock not changed."
                : res.awaiting_approval ? "Carton packed. Waiting for the office to approve — don't ship yet."
                : "Synced. Stock updated.");
            warnBelowZero(res.below_zero);
            onDone();
        } catch (e) {
            toast.error(formatApiError(e));
        } finally {
            setBusy(false);
        }
    };

    const viewFile = async () => {
        try {
            const blob = await whDocFile(doc.id);
            window.open(URL.createObjectURL(blob), "_blank", "noopener");
        } catch {
            toast.error("Could not open the file.");
        }
    };

    const report = async () => {
        const note = window.prompt("What went wrong?");
        if (!note) return;
        try { await whReport(doc.id, note); toast.success("Thanks — reported."); } catch (e) { toast.error(formatApiError(e)); }
    };

    if (!doc) {
        return (
            <div className="space-y-3">
                <h1 className="font-serif text-2xl text-[#002B5C]">{isOut ? "Pack an invoice" : "Books arrived from printer"}</h1>
                <p className="text-sm text-[#4B5563]">
                    {isOut ? "Photo of the invoice, or the PDF from WhatsApp/email." : "Photo of the printer's bill."}
                </p>
                <input ref={cam} type="file" accept="image/*" capture="environment" hidden
                    onChange={(e) => e.target.files[0] && start(e.target.files[0])} />
                <input ref={fileIn} type="file" accept="image/*,application/pdf" multiple hidden
                    onChange={(e) => e.target.files.length && startMany(e.target.files)} />
                <button type="button" disabled={busy} className={`${BIG} border-[#002B5C]`} onClick={() => cam.current.click()} data-testid="wh-photo">
                    <Camera size={28} /> {busy ? "Reading… (up to 30 seconds)" : "Take a photo"}
                </button>
                <button type="button" disabled={busy} className={`${BIG} border-[#E5E7EB]`} onClick={() => fileIn.current.click()} data-testid="wh-file">
                    <FileText size={28} /> Choose PDF or photo
                </button>
                <button type="button" disabled={busy} className="w-full underline text-[#002B5C] py-3" onClick={() => start(null)} data-testid="wh-manual">
                    Enter by hand instead
                </button>
            </div>
        );
    }

    return (
        <div className="space-y-4 pb-28">
            {doc.duplicate_info && !practice && (
                // Already added: nothing for him to check or press (backend archived this copy).
                <div className="bg-white border-2 border-[#15803D] p-4 space-y-3" data-testid="wh-already-added">
                    <div className="text-lg font-semibold text-[#15803D]">✓ Nothing to do — already added</div>
                    <div className="text-base text-[#002B5C]">
                        {isOut ? "Invoice" : "Bill"} {doc.duplicate_info.doc_number || ""}{doc.duplicate_info.party_name ? ` from ${doc.duplicate_info.party_name}` : ""} was
                        {doc.duplicate_info.at ? ` added on ${new Date(doc.duplicate_info.at).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })}` : " added before"}
                        {doc.duplicate_info.by ? ` by ${doc.duplicate_info.by}` : ""}. This photo has been put aside.
                    </div>
                    <div className="text-sm text-[#4B5563]">{isOut && doc.duplicate_info.status === "sent_back" ? "It was sent back — use “Pack again” on the home screen." : "If it really is a second delivery, tell the office — they can bring it back."}</div>
                    <button type="button" onClick={onDone} className={`w-full ${BTN} text-white bg-[#002B5C]`} data-testid="wh-already-added-home">Back to home</button>
                </div>
            )}
            {doc.duplicate_info && !practice ? null : <>
            {doc.review_note && (
                <div className="border-2 border-[#F59E0B] bg-white p-3 text-[#B4750F] font-medium" data-testid="wh-review-note">
                    ↩️ The office sent this back: {doc.review_note}
                </div>
            )}
            {doc.open_draft_of && (
                <div className="border-2 border-[#F59E0B] bg-white p-3 text-[#B4750F] font-medium" data-testid="wh-open-draft">
                    ⚠️ This document is already open on another screen ({doc.open_draft_of.created_by}). Finish that one, or carry on here if that photo was bad — it can only be added once.
                </div>
            )}
            {doc.duplicate_of && (
                <div className="border-2 border-[#CC0033] bg-white p-3 text-[#CC0033] font-medium">
                    {isOut
                        ? <>⚠️ This invoice is already done (packed, waiting for approval, or sent back — use “Pack again” on the home screen for that one). It will not be counted twice; ask your manager if it really is a second carton.</>
                        : <>⚠️ This bill (same number, same printer) was already booked in — its copies are already in stock. Don't sync it again: press back. If it really is a second delivery on the same bill, ask your manager.</>}
                </div>
            )}
            {!doc.duplicate_of && doc.similar_to && (
                <div className="border-2 border-[#F59E0B] bg-white p-3 text-[#B4750F] font-medium" data-testid="wh-similar">
                    ⚠️ Looks like a {isOut ? "carton" : "bill"} already done: same {doc.similar_to.party_name ? `party (${doc.similar_to.party_name})` : "party"} and the same books,
                    {doc.similar_to.confirmed_by ? ` by ${doc.similar_to.confirmed_by}` : ""}. If it is the same paper photographed again, stop here.
                </div>
            )}
            {doc.error && <div className="border border-[#F59E0B] bg-white p-3 text-sm">{doc.error}</div>}
            <div className="bg-white border border-[#E5E7EB] p-3 space-y-2 text-sm">
                <label className="block">{isOut ? "Invoice no." : "Bill no."}
                    <input value={head.doc_number} onChange={(e) => setHead({ ...head, doc_number: e.target.value })}
                        className="mt-1 w-full border px-3 py-2 text-base" /></label>
                <label className="block">{isOut ? "Sent to" : "Printer"}
                    <input value={head.party_name} onChange={(e) => setHead({ ...head, party_name: e.target.value })}
                        className="mt-1 w-full border px-3 py-2 text-base" /></label>
                {isOut && (
                    // Where the carton goes (warehouse.py CARTON_KINDS): Amazon and
                    // office copies are kept apart from dealer sales in reports.
                    <div className="grid grid-cols-2 gap-2" data-testid="wh-carton-kind">
                        {[["sale_offline", "Sale / shop"], ["author_copy", "Author copy"], ["amazon_fba", "To Amazon FBA"], ["amazon_vendor_po", "Amazon Vendor PO"], ["office", "To our office"]].map(([v, l]) => (
                            <button key={v} type="button" onClick={() => setHead({ ...head, party_kind: v })}
                                className={`${BTN} border-2 ${v === "office" ? "col-span-2" : ""} ${head.party_kind === v ? "border-[#002B5C] bg-[#002B5C] text-white" : "border-[#E5E7EB] bg-white"}`}>
                                {l}
                            </button>
                        ))}
                    </div>
                )}
                {doc.file_path && !(doc.pages || []).length && <button type="button" onClick={viewFile} className="underline text-[#002B5C]">View the {isOut ? "invoice" : "bill"}</button>}
            </div>
            {!practice && doc.file_path && <MorePages doc={doc} label={isOut ? "invoice" : "bill"} onAdded={pageAdded} />}

            {isOut && (
                <div className="space-y-2">
                    <div className="text-sm font-medium text-[#002B5C]">Scan each book as it goes into the carton</div>
                    <ScanBox onCode={onScan} />
                    <div className="flex items-center gap-3">
                        <div className="text-lg font-medium flex-1" data-testid="wh-packed-progress">{packedUnits} of {units} copies packed</div>
                        {packedUnits < units && (
                            // One tap when he packed straight from the invoice without scanning each copy.
                            <button type="button" onClick={() => setLines(lines.map((l) => (l.include && l.book_id ? { ...l, packed: l.qty } : l)))}
                                className="border-2 border-[#15803D] text-[#15803D] px-3 py-2 text-sm font-medium" data-testid="wh-all-packed">Everything packed</button>
                        )}
                    </div>
                </div>
            )}

            {lines.map((l, i) => {
                const book = byId[l.book_id];
                return (
                    <div key={i} className={`bg-white border-2 p-3 ${l.include ? "border-[#002B5C]" : "border-[#E5E7EB] opacity-70"}`} data-testid="wh-line">
                        <div className="flex items-start gap-3">
                            <input type="checkbox" checked={!!l.include} onChange={(e) => setLine(i, { include: e.target.checked })}
                                className="w-6 h-6 mt-1" aria-label="Include this line" />
                            <div className="flex-1 min-w-0">
                                {book ? (
                                    <div className="text-lg font-semibold text-[#002B5C] leading-snug">{book.title}</div>
                                ) : (
                                    <div className="text-base font-semibold text-[#CC0033]">Which book is this?</div>
                                )}
                                <div className="text-xs text-[#4B5563] mt-1">
                                    On the {isOut ? "invoice" : "bill"}: “{l.doc_title || "—"}”{l.doc_isbn ? ` · ${l.doc_isbn}` : ""}
                                    {l.match === "title" ? " · matched by title — check it" : ""}
                                </div>
                                <select value={l.book_id || ""} onChange={(e) => setLine(i, { book_id: e.target.value || null, include: !!e.target.value })}
                                    className="mt-2 w-full border px-2 py-2 text-sm bg-white">
                                    <option value="">— Not a book / skip —</option>
                                    {(l.candidates || []).map((c) => <option key={`c-${c.book_id}`} value={c.book_id}>★ {titleFor(c.title, c.book_id)}</option>)}
                                    {books.map((b) => <option key={b.id} value={b.id}>{b.title} ({b.isbn})</option>)}
                                </select>
                            </div>
                        </div>
                        <div className="mt-3 flex items-center gap-3">
                            <span className="text-sm">{isOut ? "On invoice" : "Copies"}</span>
                            <input type="number" min={0} value={l.qty} onChange={(e) => setLine(i, { qty: Number(e.target.value) })}
                                className="w-24 border-2 px-2 py-2 text-lg font-mono" />
                            {isOut && l.include && l.book_id && (
                                <>
                                    <span className={`text-lg font-mono ${l.packed === l.qty ? "text-[#15803D]" : "text-[#4B5563]"}`}>
                                        packed {l.packed}
                                    </span>
                                    <button type="button" className="ml-auto border px-3 py-2 text-sm"
                                        onClick={() => setLine(i, { packed: l.qty })}>All packed</button>
                                </>
                            )}
                        </div>
                    </div>
                );
            })}

            <div className="bg-white border border-dashed p-3">
                <div className="text-sm mb-2">Missing a book? Add it:</div>
                <select value="" onChange={(e) => addLine(e.target.value)} className="w-full border px-2 py-2 text-sm bg-white" data-testid="wh-add-line">
                    <option value="">+ Add a book</option>
                    {books.map((b) => <option key={b.id} value={b.id}>{b.title} ({b.isbn})</option>)}
                </select>
            </div>

            {doc.total_qty ? (
                <div className={`text-sm ${units === doc.total_qty ? "text-[#15803D]" : "text-[#CC0033] font-medium"}`}>
                    {units === doc.total_qty ? `✓ Lines add up to the total (${doc.total_qty}).` : `⚠️ Lines add up to ${units}, but the ${isOut ? "invoice" : "bill"} total says ${doc.total_qty}.`}
                </div>
            ) : null}

            <button type="button" onClick={report} className="text-sm underline text-[#4B5563]">Something wrong? Report it</button>

            </>}
            <div className="fixed bottom-0 left-0 right-0 bg-white border-t p-3">
                {/* A bill already booked in can't be synced again (the server
                    refuses it): say so on the button instead of offering a
                    green "Sync" that only fails when pressed. */}
                {!(doc.duplicate_info && !practice) && <button type="button" disabled={busy || (!!doc.duplicate_of && !practice)} onClick={confirm} data-testid="wh-confirm"
                    className={`w-full ${BTN} text-lg text-white disabled:opacity-60 ${doc.duplicate_of && !practice ? "bg-[#6B7280]" : practice ? "bg-[#B4750F]" : "bg-[#15803D]"}`}>
                    {busy ? "Saving…" : doc.duplicate_of && !practice ? "Already added — nothing to sync" : practice ? "Save practice (no stock change)" : isOut ? `Packed — remove ${packedUnits} from stock` : `Sync — add ${units} to stock`}
                </button>}
            </div>
        </div>
    );
}

/* ------------------------------------------------------- book picker ---- */
/**
 * Find a book by typing part of the TITLE (or the author, or an ISBN).
 *
 * Courier labels carry the title, not the ISBN (Oct 2026), but the only way
 * to fix a line used to be a 250-book drop-down that a phone can't search —
 * so the team looked the ISBN up elsewhere and scrolled for it. Title words
 * are matched anywhere and in any order ("tiger sacred"); digits also match
 * the ISBN. The ★ suggestions the reader found are offered first.
 */
function BookPicker({ books, candidates = [], value, onPick, placeholder = "Title, author or ISBN…", testid }) {
    const [q, setQ] = useState("");
    const [open, setOpen] = useState(false);
    const byId = useMemo(() => Object.fromEntries(books.map((b) => [b.id, b])), [books]);
    const results = useMemo(() => {
        if (!q.trim()) return candidates.map((c) => byId[c.book_id]).filter(Boolean);
        return searchBooks(books, q, 12);
    }, [q, books, candidates, byId]);
    const pick = (id) => { onPick(id); setQ(""); setOpen(false); };
    const star = new Set(candidates.map((c) => c.book_id));
    return (
        <div className="mt-1" data-testid={testid}>
            <input value={q} onChange={(e) => { setQ(e.target.value); setOpen(true); }} onFocus={() => setOpen(true)}
                placeholder={value && byId[value] ? `Change: ${placeholder}` : placeholder}
                className="w-full border-2 px-2 py-2 text-base bg-white" aria-label="Find a book by title, author or ISBN" />
            {open && (results.length > 0 || q) && (
                <div className="border border-t-0 bg-white divide-y max-h-72 overflow-y-auto">
                    {results.map((b) => (
                        <button key={b.id} type="button" onClick={() => pick(b.id)}
                            className={`block w-full text-left px-2 py-2 ${b.id === value ? "bg-[#EEF2F7]" : ""}`}>
                            <span className="text-base text-[#002B5C]">{star.has(b.id) ? "★ " : ""}{b.title}</span>
                            <span className="block text-[11px] text-[#4B5563]">
                                {[b.author, b.edition && `${b.edition} ed.`, b.isbn, b.wh_stock != null && `${b.wh_stock} in warehouse`].filter(Boolean).join(" · ")}
                            </span>
                        </button>
                    ))}
                    {q && !results.length && <div className="px-2 py-2 text-sm text-[#B4750F]">No book found — try fewer words, the author, or the last digits of the ISBN.</div>}
                    {value && <button type="button" onClick={() => pick("")} className="block w-full text-left px-2 py-2 text-sm text-[#CC0033]">Not a book / skip this line</button>}
                </div>
            )}
        </div>
    );
}

/* ------------------------------------------------------- still to send --- */
// Copies owed from parcels that went short. "Sent the rest" when the
// follow-up parcel goes; the office decides cancellations (and refunds).
function StillToSend() {
    const [rows, setRows] = useState(null);
    const [busy, setBusy] = useState("");
    const load = useCallback(() => whOwed().then(setRows).catch(() => setRows([])), []);
    useEffect(() => { load(); }, [load]);
    if (!rows || !rows.length) return null;
    const done = async (o) => {
        if (!await askConfirm(`Sent the remaining ${o.owed} × “${titleFor(o.title, o.book_id)}” to ${o.party}?`)) return;
        setBusy(o.id);
        try {
            const r = await whOwedSent(o.id);
            toast.success(r.stock_moved ? `${r.stock_moved} more taken off stock.` : "Marked sent (already off stock — paid website order).");
            load();
        } catch (e) { toast.error(formatApiError(e)); } finally { setBusy(""); }
    };
    return (
        <div className="space-y-2" data-testid="wh-still-to-send">
            <div className="text-sm font-medium text-[#CC0033]">Still to send ({rows.length})</div>
            {rows.map((o) => (
                <div key={o.id} className="border-2 border-[#F59E0B] bg-white p-3">
                    <div className="font-medium text-[#002B5C]">{titleFor(o.title, o.book_id)} <span className="font-mono">× {o.owed}</span></div>
                    <div className="text-sm text-[#4B5563]">{o.kind_label}{o.order_number ? ` ${o.order_number}` : ""} · {o.party} · {o.sent} of {o.ordered} went on {new Date(o.created_at).toLocaleDateString("en-IN")}</div>
                    {o.kind === "website_order" && <div className="text-xs text-[#B4750F] mt-1">Keep these {o.owed} aside — the customer has paid for them.</div>}
                    <button type="button" disabled={busy === o.id} onClick={() => done(o)} className={`${BTN} mt-2 w-full bg-[#15803D] text-white`} data-testid="wh-owed-sent">
                        Sent the rest
                    </button>
                </div>
            ))}
            <p className="text-xs text-[#6B7280]">Not sending them after all? Tell the office — they cancel it.</p>
        </div>
    );
}

/* ----------------------------------------------- short shipment ("sent") --- */
// Copies actually SENT for a line; unset = all of the label's number.
const sentOf = (l) => (l.sent === undefined || l.sent === "" ? Number(l.qty) || 0 : Math.max(0, Math.min(Number(l.sent) || 0, Number(l.qty) || 0)));
// "Label says 9, only 7 going": − / + next to the label's number. Fewer than
// the label = the rest waits in "Still to send" (backend/warehouse_shortship.py).
function SentBox({ l, onChange }) {
    const label = Number(l.qty) || 0;
    const sent = sentOf(l);
    const short = sent < label;
    return (
        <div className="flex items-center gap-1" data-testid="wh-sent-box">
            <span className="text-[10px] text-[#4B5563]">Sent</span>
            <button type="button" aria-label="One fewer sent" onClick={() => onChange(Math.max(0, sent - 1))} className="w-8 h-8 border-2 text-lg leading-none">−</button>
            <span className={`w-8 text-center font-mono font-semibold ${short ? "text-[#CC0033]" : "text-[#15803D]"}`}>{sent}</span>
            <button type="button" aria-label="One more sent" disabled={sent >= label} onClick={() => onChange(Math.min(label, sent + 1))} className="w-8 h-8 border-2 text-lg leading-none disabled:opacity-30">+</button>
            {short && <span className="text-[11px] text-[#CC0033] font-medium whitespace-nowrap">{label - sent} later</span>}
        </div>
    );
}

/* ------------------------------------------------- office-made parcel ---- */
// Read-only: what to pack and where it goes, and one big "Packed" tick. If
// something is wrong he tells the office, which recalls the run and fixes it
// — the phone never edits what the office decided.
const RUN_KIND = { website_order: "Website order", dealer_order: "Phone / dealer order", author_copy: "Author copy", free_copy: "Free copy" };
function OfficeParcel({ p, byId, packed, onToggle, onSent }) {
    return (
        <div className={`bg-white border-2 p-3 space-y-2 ${packed ? "border-[#15803D]" : "border-[#7C3AED]"}`} data-testid="wh-office-parcel">
            <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-mono text-[#4B5563]">PARCEL {p.no}</span>
                <span className="text-xs bg-[#F3F4F6] px-2 py-0.5">{RUN_KIND[p.kind] || p.kind}{p.order_number ? ` · ${p.order_number}` : ""}</span>
            </div>
            <div className="text-lg font-semibold text-[#002B5C]">{p.name}</div>
            <div className="text-sm text-[#4B5563]">{[p.org, ...(p.address || []).slice(-2)].filter(Boolean).join(" · ")}</div>
            <ul className="border-t pt-2 space-y-1">
                {p.lines.map((l, li) => (
                    <li key={l.line_no ?? li} className="flex justify-between gap-3 text-base">
                        <span className="text-[#002B5C]">
                            {byId[l.book_id]?.title || l.doc_title}
                            {/* ISBN to check against the barcode while packing. */}
                            {(l.doc_isbn || byId[l.book_id]?.isbn) && <span className="block text-[11px] font-mono text-[#4B5563]">ISBN {l.doc_isbn || byId[l.book_id]?.isbn}</span>}
                        </span>
                        <span className="flex flex-col items-end gap-1">
                            <span className="font-mono font-semibold whitespace-nowrap">× {l.qty}</span>
                            <SentBox l={l} onChange={(v) => onSent(li, v)} />
                        </span>
                    </li>
                ))}
            </ul>
            <button type="button" onClick={onToggle} data-testid="wh-parcel-packed"
                className={`w-full py-3 text-lg font-medium border-2 ${packed ? "bg-[#15803D] border-[#15803D] text-white" : "border-[#15803D] text-[#15803D] bg-white"}`}>
                {packed ? "✓ Packed" : "Tap when packed"}
            </button>
        </div>
    );
}

/* ------------------------------------------------------- courier sheet --- */
/**
 * One DTDC courier run: a sheet of address labels that mixes WEBSITE ORDERS
 * with phone / dealer / university / coaching orders (no Tally invoice goes
 * with a courier parcel), author copies and free copies.
 *   - Website order: copies already left stock when the customer paid, so it
 *     is only marked packed — never deducted again. Linked automatically (an
 *     OAK-… number on the label, else phone / pin code / name), or picked.
 *   - Phone / dealer order: deducted here, as an offline SALE.
 *   - Author copy: deducted as an author copy (suggested when the label is
 *     addressed to one of our authors).
 *   - Free copy: deducted here, as a sample.
 *   - Not sending: nothing changes.
 * A parcel that matches no order starts as "Not sending" (it used to start as
 * "Free copy", which deducted a website order a second time whenever the
 * match failed); he chooses Website order or Free copy deliberately.
 */

function CourierFlow({ practice, onDone, initialDoc = null }) {
    const [busy, setBusy] = useState(false);
    const [doc, setDoc] = useState(initialDoc);
    const [parcels, setParcels] = useState(initialDoc?.parcels || []);
    const [books, setBooks] = useState([]);
    const [openOrders, setOpenOrders] = useState([]);
    const cam = useRef(null);
    const fileIn = useRef(null);

    useEffect(() => { whBooks().then(setBooks).catch(() => {}); }, []);
    useEffect(() => { whOpenOrders().then((r) => setOpenOrders(r.orders || [])).catch(() => {}); }, []);
    const orderById = useMemo(() => Object.fromEntries(openOrders.map((o) => [o.id, o])), [openOrders]);
    const pickOrder = (pi, id) => {
        const o = orderById[id];
        setParcels((ps) => ps.map((p, k) => (k !== pi ? p : o
            ? { ...p, kind: "website_order", order_id: o.id, order_number: o.order_number, order_items: o.items, needs_order: false }
            : { ...p, kind: "skip", order_id: "", order_number: "", order_items: [] })));
    };
    const setKind = (pi, kind) => setParcels((ps) => ps.map((p, k) => (k !== pi ? p
        : kind === "website_order" ? p : { ...p, kind, order_id: "", order_number: "", order_items: [] })));
    const byId = useMemo(() => Object.fromEntries(books.map((b) => [b.id, b])), [books]);

    // A later page of the label sheet: its parcels join the list (numbered on).
    const pageAdded = (r) => {
        setDoc((d) => ({ ...d, ...r.doc }));
        setParcels((ps) => {
            const top = Math.max(0, ...ps.map((p) => Number(p.no) || 0));
            return [...ps, ...(r.doc.parcels || []).filter((p) => Number(p.no) > top)];
        });
    };
    const startMany = async (files) => {
        const list = Array.from(files || []);
        if (!list.length) return;
        const d = await start(list[0]);
        for (const f of d ? list.slice(1) : []) {
            try { pageAdded(await whAddPage(d.id, f)); } catch (e) { toast.error(formatApiError(e)); break; }
        }
    };

    const start = async (file) => {
        setBusy(true);
        try {
            const d = await whUploadDoc("courier", file, practice);
            setDoc(d);
            setParcels(d.parcels || []);
            if (d.error) toast.error(d.error);
            else if (file) toast.success(`Read ${d.parcels.length} parcel(s). Check each one.`);
            return d;
        } catch (e) {
            toast.error(formatApiError(e));
            return null;
        } finally {
            setBusy(false);
        }
    };

    const setParcel = (i, patch) => setParcels((ps) => ps.map((p, k) => (k === i ? { ...p, ...patch } : p)));
    const setLine = (pi, li, patch) =>
        setParcels((ps) => ps.map((p, k) => (k !== pi ? p : { ...p, lines: p.lines.map((l, j) => (j === li ? { ...l, ...patch } : l)) })));
    const addLine = (pi, bookId) => {
        if (!bookId) return;
        setParcels((ps) => ps.map((p, k) => (k !== pi ? p : {
            ...p, lines: [...p.lines, { line_no: null, book_id: bookId, qty: 1, include: true, doc_title: "Added by hand", candidates: [] }],
        })));
    };
    const addParcel = () => setParcels((ps) => [...ps, {
        no: (ps.reduce((m, p) => Math.max(m, p.no), 0) || 0) + 1, name: "", org: "", pincode: "",
        kind: "skip", order_id: "", order_number: "", order_items: [], needs_order: true, lines: [],
    }]);

    const linked = parcels.filter((p) => p.kind === "website_order" && p.order_id).length;
    // Labels counted on the sheet (each ends with our "From" block) vs
    // parcels read. More labels than parcels = one was lost in the photo.
    const missingLabels = Math.max(0, (doc?.labels_seen || 0) - parcels.length);
    // A run the office made in Admin (backend/courier_runs.py): every parcel
    // is already filled in and matched. He prints the labels, packs, ticks
    // each parcel, taps Done — nothing to read, pick or correct.
    const office = doc?.source === "office_run";
    const [packed, setPacked] = useState({});
    const packedCount = parcels.filter((p) => packed[p.no]).length;
    const printLabels = async (fmt) => {
        try {
            const blob = await whLabels(doc.id, fmt);
            if (fmt === "pdf") window.open(URL.createObjectURL(blob), "_blank", "noopener");
            else saveBlob(blob, `${(doc.doc_number || "courier-labels").replace(/[^A-Za-z0-9._-]+/g, "-")}.docx`);
        } catch (e) {
            toast.error(formatApiError(e));
        }
    };
    const unlinked = parcels.filter((p) => p.kind === "skip").length;
    const copiesOf = (kind) => parcels.filter((p) => p.kind === kind)
        .reduce((n, p) => n + p.lines.filter((l) => l.include && l.book_id).reduce((a, l) => a + sentOf(l), 0), 0);
    const shortLines = parcels.flatMap((p) => p.kind === "skip" ? [] : p.lines.filter((l) => l.include && l.book_id && sentOf(l) < (Number(l.qty) || 0))
        .map((l) => `Parcel ${p.no}: ${byId[l.book_id]?.title || "?"} — ${sentOf(l)} of ${l.qty} sent`));
    const dealerCopies = copiesOf("dealer_order");
    const authorCopies = copiesOf("author_copy");
    const freeCopies = copiesOf("free_copy");

    const confirm = async () => {
        // A ticked book with no copies used to go through as 0 — removed
        // nothing and looked like a reading error afterwards.
        const noCopies = parcels.flatMap((p) => p.lines.filter((l) => l.include && l.book_id && !(Number(l.qty) >= 1)).map(() => p.no));
        if (noCopies.length) {
            toast.error(`Parcel ${[...new Set(noCopies)].join(", ")}: a book has no number of copies. Enter it, or untick the book.`);
            return;
        }
        // A parcel being sent with no book ticked would remove nothing and
        // look done. Every sending parcel needs its books.
        const empty = parcels.filter((p) => p.kind !== "skip" && !p.lines.some((l) => l.include && l.book_id)).map((p) => p.no);
        if (empty.length) {
            toast.error(`Parcel ${empty.join(", ")}: no book ticked. Add its books, or choose “Not sending”.`);
            return;
        }
        if (missingLabels > 0 && !await askConfirm(
            `The sheet has ${doc.labels_seen} labels but only ${parcels.length} parcel(s) are here.\n\nOK only if you have checked the sheet and nothing is missing.`)) return;
        if (!practice && !await askConfirm(
            `Confirm this courier sheet?\n\n• ${linked} website order(s): marked packed — NOT deducted again (taken off at payment).\n` +
            `• ${dealerCopies} cop${dealerCopies === 1 ? "y" : "ies"} in phone / dealer orders: removed from stock as sales.\n` +
            `• ${authorCopies} author cop${authorCopies === 1 ? "y" : "ies"}: removed from stock.\n` +
            `• ${freeCopies} free cop${freeCopies === 1 ? "y" : "ies"}: removed from stock.\n` +
            `• ${unlinked} parcel(s) not sending: no change.` +
            (shortLines.length ? `\n\nSent short — the rest goes to “Still to send”:\n${shortLines.join("\n")}` : ""))) return;
        setBusy(true);
        try {
            const res = await whConfirmDoc(doc.id, {
                parcels: parcels.map((p) => ({
                    no: p.no, kind: p.kind, order_id: p.kind === "website_order" ? p.order_id || null : null,
                    // qty = copies SENT; ordered = the label's number when fewer
                    // went — the rest becomes "Still to send" (warehouse_shortship.py).
                    lines: p.lines.map((l) => {
                        const label = Number(l.qty) || 0;
                        const sent = sentOf(l);
                        return { line_no: l.line_no, book_id: l.book_id, qty: sent, include: !!l.include, ...(sent < label ? { ordered: label } : {}) };
                    }),
                })),
            });
            toast.success(res.practice ? "Practice saved — stock not changed." : `Done. ${linked} website order(s) packed; ${dealerCopies + authorCopies + freeCopies} copies removed from stock (${dealerCopies} sold, ${authorCopies} author, ${freeCopies} free).`);
            warnBelowZero(res.below_zero);
            onDone();
        } catch (e) {
            toast.error(formatApiError(e));
        } finally {
            setBusy(false);
        }
    };

    if (!doc) {
        return (
            <div className="space-y-3">
                <h1 className="font-serif text-2xl text-[#002B5C]">Courier sheet</h1>
                <p className="text-sm text-[#4B5563]">The sheet of address labels for today's parcels — PDF from WhatsApp/email, or a photo.</p>
                <div className="text-sm bg-white border-l-4 border-[#15803D] p-3 space-y-1" data-testid="wh-courier-tips">
                    <div><b>Best:</b> the PDF the office sent — it is read exactly, nothing to check.</div>
                    <div><b>Photo:</b> sheet flat on the table, the whole page in the picture, no shadow across it, phone held straight above.</div>
                </div>
                <input ref={cam} type="file" accept="image/*" capture="environment" hidden
                    onChange={(e) => e.target.files[0] && start(e.target.files[0])} />
                <input ref={fileIn} type="file" accept="image/*,application/pdf" multiple hidden
                    onChange={(e) => e.target.files.length && startMany(e.target.files)} />
                <button type="button" disabled={busy} className={`${BIG} border-[#7C3AED]`} onClick={() => fileIn.current.click()} data-testid="wh-courier-file">
                    <FileText size={28} /> {busy ? "Reading… a long sheet can take a minute" : "Choose PDF or photo"}
                </button>
                <button type="button" disabled={busy} className={`${BIG} border-[#E5E7EB]`} onClick={() => cam.current.click()}>
                    <Camera size={28} /> Take a photo
                </button>
                <button type="button" disabled={busy} className="w-full underline text-[#002B5C] py-3" onClick={() => start(null)}>
                    Enter by hand instead
                </button>
            </div>
        );
    }

    return (
        <div className="space-y-4 pb-28">
            {doc.open_draft_of && (
                <div className="border-2 border-[#F59E0B] bg-white p-3 text-[#B4750F] font-medium" data-testid="wh-open-draft">
                    ⚠️ This document is already open on another screen ({doc.open_draft_of.created_by}). Finish that one, or carry on here if that photo was bad — it can only be added once.
                </div>
            )}
            {doc.duplicate_of && (
                <div className="border-2 border-[#CC0033] bg-white p-3 text-[#CC0033] font-medium">
                    ⚠️ This courier sheet was already synced before. Ask your manager before going on.
                </div>
            )}
            {doc.error && <div className="border border-[#F59E0B] bg-white p-3 text-sm">{doc.error}</div>}
            {!practice && !office && doc.file_path && <MorePages doc={doc} label="courier sheet" onAdded={pageAdded} />}
            {office && (
                <div className="border-2 border-[#15803D] bg-white p-3 space-y-2" data-testid="wh-office-run">
                    <div className="font-medium text-[#15803D]">From the office — every parcel is already filled in.</div>
                    <div className="text-sm text-[#4B5563]">1. Print the labels · 2. Pack each parcel and paste its label · 3. Tick it · 4. Tap Done.</div>
                    <div className="grid grid-cols-2 gap-2">
                        <button type="button" onClick={() => printLabels("pdf")} className={`${BTN} border-2 border-[#002B5C] text-[#002B5C] bg-white`} data-testid="wh-labels-pdf">Print labels (PDF)</button>
                        <button type="button" onClick={() => printLabels("docx")} className={`${BTN} border-2 border-[#E5E7EB] text-[#002B5C] bg-white`} data-testid="wh-labels-docx">Word file</button>
                    </div>
                </div>
            )}
            {missingLabels > 0 && (
                <div className="border-2 border-[#CC0033] bg-white p-3 text-[#CC0033] font-medium" data-testid="wh-labels-missing">
                    ⚠️ The sheet has {doc.labels_seen} labels but only {parcels.length} parcel(s) were read.
                    <span className="block text-sm font-normal text-[#4B5563] mt-1">
                        Take the photo again (flat, no shadow), or add the missing parcel with “+ Add a parcel” at the bottom.
                    </span>
                </div>
            )}
            {parcels.map((p, pi) => office ? (
                <OfficeParcel key={p.no} p={p} byId={byId} packed={!!packed[p.no]}
                    onToggle={() => setPacked((x) => ({ ...x, [p.no]: !x[p.no] }))}
                    onSent={(li, v) => setLine(pi, li, { sent: v })} />
            ) : (
                <div key={p.no} className={`bg-white border-2 p-3 space-y-3 ${p.kind === "skip" ? "border-[#E5E7EB] opacity-70" : "border-[#7C3AED]"}`} data-testid="wh-parcel">
                    <div>
                        <div className="text-xs font-mono text-[#4B5563]">PARCEL {p.no}</div>
                        <input value={p.name} onChange={(e) => setParcel(pi, { name: e.target.value })} placeholder="Sent to"
                            className="w-full text-lg font-semibold text-[#002B5C] border-b px-1 py-1" />
                        <div className="text-sm text-[#4B5563] mt-1">{[p.org, p.pincode].filter(Boolean).join(" · ")}</div>
                        {p.books_unread && !p.lines.length && (
                            <div className="mt-2 text-sm font-medium text-[#CC0033]" data-testid="wh-books-unread">
                                The books on this label could not be read. Add them below with “+ Add a book”.
                            </div>
                        )}
                    </div>
                    <div className="flex flex-col gap-2" data-testid="wh-parcel-order">
                        <div className="grid grid-cols-2 sm:grid-cols-3 gap-1" data-testid="wh-parcel-kind">
                            {[["website_order", "Website order"], ["dealer_order", "Phone / dealer order"], ["author_copy", "Author copy"],
                                ["free_copy", "Free copy"], ["skip", "Not sending"]].map(([v, label]) => (
                                <button key={v} type="button" onClick={() => setKind(pi, v)}
                                    className={`px-2 py-2 text-sm border-2 ${p.kind === v ? "border-[#002B5C] bg-[#002B5C] text-white" : "border-[#E5E7EB] bg-white"}`}>{label}</button>
                            ))}
                        </div>
                        {["dealer_order", "author_copy", "free_copy"].includes(p.kind) ? (
                            <div className="text-xs text-[#7C3AED]" data-testid="wh-parcel-free">
                                {p.kind === "dealer_order" ? "Phone / dealer / university / coaching order sent by DTDC: these books are removed from stock as a sale."
                                    : p.kind === "author_copy" ? `Author copy${p.author ? ` (${p.author})` : ""}: these books are removed from stock.`
                                    : "Free copy / sample: these books are removed from stock."}
                                {" "}If this is a paid website order, choose “Website order” instead.
                            </div>
                        ) : (
                        <>
                        <label className="text-xs text-[#4B5563]">Website order
                            <select value={p.kind === "website_order" ? p.order_id || "" : ""} onChange={(e) => pickOrder(pi, e.target.value)}
                                className={`mt-1 w-full border-2 px-2 py-2 text-base bg-white ${p.kind === "website_order" ? "border-[#15803D]" : "border-[#F59E0B]"}`}>
                                <option value="">— Not linked: not sending / not a website order —</option>
                                {p.order_id && !orderById[p.order_id] && <option value={p.order_id}>{p.order_number}</option>}
                                {openOrders.map((o) => (
                                    <option key={o.id} value={o.id}>{o.order_number} · {o.name}{o.pincode ? ` · ${o.pincode}` : ""}</option>
                                ))}
                            </select>
                        </label>
                        {p.kind === "website_order" ? (
                            <div className="text-xs text-[#15803D]" data-testid="wh-parcel-linked">
                                ✓ Stock was already removed when the customer paid — nothing is deducted again.
                                {(p.order_items || []).length > 0 && (
                                    <span className="block text-[#4B5563] mt-1">
                                        This order has: {p.order_items.map((it) => `${titleFor(it.title, it.book_id)} ×${it.qty}`).join(", ")}
                                    </span>
                                )}
                            </div>
                        ) : (
                            <div className="text-xs text-[#B4750F]" data-testid="wh-parcel-unlinked">
                                {p.written_order
                                    ? `The sheet says ${p.written_order}, but that order is not paid-and-waiting (already shipped, unpaid or a typo). Pick the right order or leave it unlinked.`
                                    : "No paid website order matched this address. Pick it from the list, or choose Phone / dealer order, Author copy or Free copy."}
                            </div>
                        )}
                        </>
                        )}
                    </div>
                    {p.lines.map((l, li) => {
                        const book = byId[l.book_id];
                        return (
                            <div key={li} className="border-t pt-2">
                                <div className="flex items-start gap-3">
                                    <input type="checkbox" checked={!!l.include} onChange={(e) => setLine(pi, li, { include: e.target.checked })}
                                        className="w-6 h-6 mt-1" aria-label="Include this book" />
                                    <div className="flex-1 min-w-0">
                                        {book ? <div className="text-base font-semibold text-[#002B5C]">{book.title}</div>
                                            : <div className="text-base font-semibold text-[#CC0033]">Which book is this?</div>}
                                        <div className="text-xs text-[#4B5563]">On the sheet: “{l.doc_title}”{l.match === "title" && (l.score || 0) < 0.95 ? " · matched by title — check it" : ""}</div>
                                        {l.qty_read === false && (
                                            <div className="text-xs text-[#B4750F] font-medium" data-testid="wh-qty-unread">Number of copies not readable on the label — 1 filled in, check it.</div>
                                        )}
                                        {!book && (l.candidates || []).length > 0 && (
                                            // One tap instead of typing: the closest books the reader found.
                                            <div className="mt-1 flex flex-col gap-1" data-testid="wh-line-suggestions">
                                                {l.candidates.slice(0, 3).map((c) => (
                                                    <button key={c.book_id} type="button" onClick={() => setLine(pi, li, { book_id: c.book_id, include: true })}
                                                        className="text-left border-2 border-[#002B5C] px-2 py-2 text-sm text-[#002B5C] bg-white">★ {titleFor(c.title, c.book_id)}</button>
                                                ))}
                                            </div>
                                        )}
                                        <BookPicker books={books} candidates={l.candidates || []} value={l.book_id || ""}
                                            onPick={(id) => setLine(pi, li, { book_id: id || null, include: !!id })} />
                                    </div>
                                    <div className="flex flex-col items-end gap-1">
                                        <label className="text-[10px] text-[#4B5563] text-right">On label
                                            <input type="number" min={1} inputMode="numeric" value={l.qty} onChange={(e) => setLine(pi, li, { qty: e.target.value === "" ? "" : Number(e.target.value) })}
                                                className={`block w-16 border-2 px-2 py-2 text-base font-mono ${l.include && !(Number(l.qty) >= 1) ? "border-[#CC0033]" : l.qty_read === false ? "border-[#F59E0B]" : ""}`} aria-label="Copies on the label" />
                                        </label>
                                        <SentBox l={l} onChange={(v) => setLine(pi, li, { sent: v })} />
                                    </div>
                                </div>
                            </div>
                        );
                    })}
                    <BookPicker books={books} value="" onPick={(id) => addLine(pi, id)} placeholder="+ Add a book: type part of the title…" />
                </div>
            ))}
            {!office && <button type="button" onClick={addParcel} className="w-full border-2 border-dashed py-3 text-[#002B5C]">+ Add a parcel</button>}
            <div className="fixed bottom-0 left-0 right-0 bg-white border-t p-3">
                <button type="button" disabled={busy || (office && packedCount < parcels.length)} onClick={confirm} data-testid="wh-courier-confirm"
                    className={`w-full ${BTN} text-lg text-white disabled:opacity-60 ${practice ? "bg-[#B4750F]" : "bg-[#15803D]"}`}>
                    {busy ? "Saving…" : office && packedCount < parcels.length ? `Tick each parcel as packed (${packedCount} of ${parcels.length})`
                        : practice ? "Save practice (no stock change)" : office ? `Done — all ${parcels.length} parcels packed` : `Done — ${linked} website order(s) packed`}
                </button>
            </div>
        </div>
    );
}

/* ------------------------------------------------------- one book move --- */
function SingleMove({ practice }) {
    const [found, setFound] = useState(null);
    const [dir, setDir] = useState("out");
    const [reason, setReason] = useState("damaged");
    const [qty, setQty] = useState(1);
    const [note, setNote] = useState("");
    const [busy, setBusy] = useState(false);

    const [books, setBooks] = useState([]);
    useEffect(() => { whBooks().then(setBooks).catch(() => {}); }, []);
    const look = async (code, id = "") => {
        try { setFound(await whLookup(code, id)); } catch (e) { setFound(null); toast.error(formatApiError(e)); }
    };
    const save = async () => {
        setBusy(true);
        try {
            const res = await whMove({ code: found.book.isbn || "", book_id: found.book.id, qty: Number(qty), reason, note, practice });
            toast.success(practice ? "Practice — not saved to stock." : "Saved.");
            warnBelowZero(res?.below_zero);
            setFound(null); setQty(1); setNote("");
        } catch (e) { toast.error(formatApiError(e)); } finally { setBusy(false); }
    };
    const reasons = dir === "in" ? IN_REASONS : OUT_REASONS;

    return (
        <div className="space-y-3">
            <h1 className="font-serif text-2xl text-[#002B5C]">One book in or out</h1>
            <ScanBox onCode={look} />
            <FindBook books={books} onPick={(id) => look("", id)} />
            {found && (
                <div className="bg-white border-2 border-[#002B5C] p-4 space-y-3">
                    <div className="text-lg font-semibold text-[#002B5C]">{titleFor(found.book.title, found.book.id)}</div>
                    <div className="text-sm text-[#4B5563]">Warehouse count: <b>{found.book.wh_stock ?? "—"}</b></div>
                    <div className="flex gap-2">
                        {[["in", "IN ⬆"], ["out", "OUT ⬇"]].map(([v, l]) => (
                            <button key={v} type="button" onClick={() => { setDir(v); setReason(v === "in" ? "return" : "damaged"); }}
                                className={`${BTN} flex-1 border-2 ${dir === v ? "border-[#002B5C] bg-[#002B5C] text-white" : "border-[#E5E7EB] bg-white"}`}>{l}</button>
                        ))}
                    </div>
                    <div className="flex flex-wrap gap-2">
                        {reasons.map(([v, l]) => (
                            <button key={v} type="button" onClick={() => setReason(v)}
                                className={`px-3 py-2 text-sm border-2 ${reason === v ? "border-[#002B5C] bg-[#F5F7FA]" : "border-[#E5E7EB]"}`}>{l}</button>
                        ))}
                    </div>
                    <label className="flex items-center gap-3">Copies
                        <input type="number" min={1} value={qty} onChange={(e) => setQty(e.target.value)} className="w-24 border-2 px-2 py-2 text-lg font-mono" />
                    </label>
                    <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Note (optional)" className="w-full border px-3 py-2" />
                    <button type="button" disabled={busy} onClick={save} className={`w-full ${BTN} text-white bg-[#15803D]`} data-testid="wh-move-save">
                        {busy ? "Saving…" : "Save"}
                    </button>
                </div>
            )}
        </div>
    );
}

/* No barcode to hand: find the book by title, author, ISBN digits, edition… */
function FindBook({ books, onPick }) {
    return (
        <div>
            <div className="text-xs text-[#4B5563]">…or search by title, author or ISBN</div>
            <BookPicker books={books} value="" onPick={(id) => id && onPick(id)} placeholder="e.g. constitution shukla, or 46875" testid="wh-find-book" />
        </div>
    );
}

/* --------------------------------------------------------- check stock --- */
function CheckStock() {
    const [found, setFound] = useState(null);
    const [books, setBooks] = useState([]);
    useEffect(() => { whBooks().then(setBooks).catch(() => {}); }, []);
    const look = async (code, id = "") => {
        try { setFound(await whLookup(code, id)); } catch (e) { setFound(null); toast.error(formatApiError(e)); }
    };
    return (
        <div className="space-y-3">
            <h1 className="font-serif text-2xl text-[#002B5C]">Check stock</h1>
            <ScanBox onCode={look} />
            <FindBook books={books} onPick={(id) => look("", id)} />
            {found && (
                <div className="bg-white border border-[#E5E7EB] p-4">
                    <div className="text-lg font-semibold text-[#002B5C]">{titleFor(found.book.title, found.book.id)}</div>
                    <div className="mt-2 grid grid-cols-2 gap-3 text-center">
                        <div className="border p-3"><div className="text-xs">Warehouse count</div><div className="text-3xl font-serif">{found.book.wh_stock ?? "—"}</div></div>
                        <div className="border p-3"><div className="text-xs">On the website</div><div className="text-3xl font-serif">{found.book.stock ?? 0}</div></div>
                    </div>
                    <div className="mt-4 text-sm font-medium">Last movements</div>
                    <ul className="mt-1 text-sm divide-y">
                        {found.movements.map((m) => (
                            <li key={m.id} className="py-1 flex justify-between gap-2">
                                <span>{new Date(m.at).toLocaleDateString("en-IN")} · {m.reason}{m.party ? ` · ${m.party}` : ""}</span>
                                <span className={`font-mono ${m.qty > 0 ? "text-[#15803D]" : "text-[#CC0033]"}`}>{m.qty > 0 ? `+${m.qty}` : m.qty}{m.undone ? " (undone)" : ""}</span>
                            </li>
                        ))}
                        {!found.movements.length && <li className="py-1 text-[#4B5563]">None yet.</li>}
                    </ul>
                </div>
            )}
            <Link to="/" className="block text-center text-sm underline text-[#4B5563]">Open the website</Link>
        </div>
    );
}
