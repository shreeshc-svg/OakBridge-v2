import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { ArrowDown, ArrowUp, ExternalLink, Eye, EyeOff, GripVertical, Lock, Plus, RefreshCw, Trash2, Upload } from "lucide-react";
import { adminUploadMedia, api, downloadBlob, formatApiError, formatINR } from "../../lib/api";
import { isSuperadmin } from "../../lib/rbac";
import { useAuth } from "../../context/AuthContext";
import AcademyPageEditor from "../../components/admin/AcademyPageEditor";
import AcademyInsights from "../../components/admin/AcademyInsights";
import { AgendaTab, AttendeeEditor, SpeakersTab } from "../../components/admin/WorkshopPeople";
import WorkshopEbooks from "../../components/admin/WorkshopEbooks";

/*
 * Admin → Academy workshops (Dec 2026; backend/workshops.py).
 *
 * Details: every word, price, seat type and add-on on the /academy workshop
 * page. Bookings: who paid, check-in, resend, invoice, cancel, exports.
 * eBook codes: made by the eReader when somebody pays, one per attendee per
 * eBook (components/admin/WorkshopEbooks.jsx). An eBook with no event key still
 * uses a pasted list of codes, and "Send pending codes" catches anyone who paid
 * while that list was empty.
 *
 * A new workshop is HIDDEN. Only a super admin can publish it (that starts real
 * sales) or cancel a booking; the server enforces both, this only hides the
 * buttons. "Preview page" shows the hidden page to staff with payment off.
 */
const IN = "w-full border border-[#D1D5DB] px-2.5 py-2 text-sm bg-white";
const BTN = "inline-flex items-center gap-1.5 border border-[#002B5C] text-[#002B5C] bg-white px-3 py-2 text-sm disabled:opacity-50";
const BTN_P = "inline-flex items-center gap-1.5 bg-[#002B5C] text-white px-3 py-2 text-sm disabled:opacity-50";
const fmtWhen = (s) => (s ? new Date(s).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata" }) : "—");

export default function AdminWorkshops() {
    const { user } = useAuth();
    const sa = isSuperadmin(user?.role);
    const [rows, setRows] = useState(null);
    const [sel, setSel] = useState("");
    const [tab, setTab] = useState("details");
    // "Workshops" (bookings, prices, codes) or the whole "Academy page" (sections, order, banner) — Dec 2026.
    const [area, setArea] = useState(() => (typeof window !== "undefined" && ["page", "insights"].includes(new URLSearchParams(window.location.search).get("area")) ? new URLSearchParams(window.location.search).get("area") : "workshops"));

    const loadList = useCallback(() => api.get("/admin/workshops").then((r) => {
        setRows(r.data.rows);
        setSel((cur) => cur || r.data.rows[0]?.id || "");
    }).catch((e) => toast.error(formatApiError(e))), []);
    useEffect(() => { loadList(); }, [loadList]);

    const create = async () => {
        try {
            const w = await api.post("/admin/workshops", { from_template: true }).then((r) => r.data);
            toast.success("Created — hidden until published.");
            setSel(w.id);
            setTab("details");
            loadList();
        } catch (e) { toast.error(formatApiError(e)); }
    };

    const cur = (rows || []).find((w) => w.id === sel);
    const copy = async () => {
        if (!window.confirm(`Make a copy of "${cur.title}"? The copy is hidden, with the same text, prices and sessions, but no bookings or codes. Check its date and the seat dates.`)) return;
        try {
            const w = await api.post("/admin/workshops", { copy_from: cur.id }).then((r) => r.data);
            toast.success("Copied — hidden until published.");
            setSel(w.id);
            setTab("details");
            loadList();
        } catch (e) { toast.error(formatApiError(e)); }
    };
    return (
        <div className="p-6 md:p-8 max-w-[1200px]" data-testid="admin-workshops">
            <div className="flex flex-wrap items-end gap-3 mb-5">
                <div className="mr-auto">
                    <div className="text-[11px] tracking-[0.2em] uppercase text-[#B45309]">Website</div>
                    <h1 className="font-serif text-3xl text-[#002B5C]">Academy workshops</h1>
                    <p className="text-sm text-[#4B5563]">The workshop on /academy: page, seat prices, add-ons, bookings and eReader codes.</p>
                </div>
                {rows && rows.length > 0 && (
                    <select className={`${IN} w-auto`} value={sel} onChange={(e) => setSel(e.target.value)} data-testid="ws-select">
                        {rows.map((w) => <option key={w.id} value={w.id}>{w.title} · {w.date}{w.published ? " · LIVE" : " · hidden"}</option>)}
                    </select>
                )}
                {cur && area === "workshops" && <button type="button" className={BTN} onClick={copy} data-testid="ws-copy">Copy this workshop</button>}
                <button type="button" className={BTN} onClick={create} data-testid="ws-create"><Plus className="w-4 h-4" />New workshop</button>
            </div>
            <div className="flex gap-1 mb-5 border border-[#E5E7EB] bg-white p-1 w-fit" role="tablist">
                {[["workshops", "Workshops"], ["page", "Academy page"], ["insights", "Insights"]].map(([k, l]) => (
                    <button key={k} type="button" role="tab" aria-selected={area === k} onClick={() => setArea(k)} className={`px-4 py-2 text-sm ${area === k ? "bg-[#002B5C] text-white" : "text-[#4B5563]"}`} data-testid={`ws-area-${k}`}>{l}</button>
                ))}
            </div>
            {area === "insights" ? <AcademyInsights /> : area === "page" ? <AcademyPageEditor sa={sa} /> : rows === null ? <p className="text-sm text-[#4B5563]">Loading…</p> : !cur ? (
                <p className="text-sm text-[#4B5563]">No workshops yet. “New workshop” starts one from the DPDP template, hidden from customers.</p>
            ) : (
                <>
                    <StatusBar w={cur} sa={sa} onChange={loadList} onDeleted={() => { setSel(""); loadList(); }} />
                    <div className="flex flex-wrap gap-1 border-b border-[#E5E7EB] mb-5">
                        {[["details", "Details"], ["speakers", `Speakers (${(cur.trainers || []).filter((p) => p.status === "confirmed").length}/${(cur.trainers || []).length})`], ["agenda", `Agenda (${(cur.agenda || []).length}${cur.agenda_live ? "" : ", draft"})`], ["bookings", `Bookings (${cur.seats_paid} paid seat${cur.seats_paid === 1 ? "" : "s"})`], ["codes", `eBook codes${cur.ebooks_waiting ? ` (${cur.ebooks_waiting} waiting)` : ""}`]].map(([k, l]) => (
                            <button key={k} type="button" onClick={() => setTab(k)} className={`px-4 py-2.5 text-sm -mb-px border-b-2 ${tab === k ? "border-[#002B5C] text-[#002B5C] font-semibold" : "border-transparent text-[#4B5563]"}`}>{l}</button>
                        ))}
                    </div>
                    {tab === "details" && <Details key={cur.id} wid={cur.id} onSaved={loadList} />}
                    {tab === "speakers" && <SpeakersTab key={cur.id} wid={cur.id} onSaved={loadList} />}
                    {tab === "agenda" && <AgendaTab key={cur.id} wid={cur.id} onSaved={loadList} />}
                    {tab === "bookings" && <Bookings key={cur.id} w={cur} sa={sa} />}
                    {tab === "codes" && <div className="space-y-6" key={cur.id}><WorkshopEbooks wid={cur.id} sa={sa} onChange={loadList} /><Codes wid={cur.id} /></div>}
                </>
            )}
        </div>
    );
}

function StatusBar({ w, sa, onChange, onDeleted }) {
    const [busy, setBusy] = useState(false);
    const publish = async (on) => {
        if (!window.confirm(on ? `Publish "${w.title}"? It goes live on /academy and real bookings and payments start.` : `Hide "${w.title}"? /academy goes back to "coming soon"; paid bookings are kept.`)) return;
        setBusy(true);
        try { await api.post(`/admin/workshops/${w.id}/publish`, { on }); toast.success(on ? "Live on /academy." : "Hidden."); onChange(); } catch (e) { toast.error(formatApiError(e)); }
        setBusy(false);
    };
    const del = async () => {
        if (window.prompt(`Delete "${w.title}" and its unused codes? This can't be undone. Type DELETE to confirm.`) !== "DELETE") return;
        try { await api.delete(`/admin/workshops/${w.id}`); toast.success("Deleted."); onDeleted(); } catch (e) { toast.error(formatApiError(e)); }
    };
    return (
        <div className={`flex flex-wrap items-center gap-3 border px-4 py-3 mb-4 ${w.published ? "border-[#BBF7D0] bg-[#F0FDF4]" : "border-[#FDE68A] bg-[#FFFBEB]"}`} data-testid="ws-status">
            <span className={`text-xs font-bold tracking-wider px-2 py-1 rounded-full ${w.published ? "bg-[#16A34A] text-white" : "bg-[#F59E0B] text-[#002B5C]"}`}>{w.published ? "LIVE" : "HIDDEN"}</span>
            <span className="text-sm text-[#1F2937]">{w.seats_used} of {w.capacity} seats taken (paid + held) · {w.paid_bookings} paid booking{w.paid_bookings === 1 ? "" : "s"}</span>
            <a href={`/academy?preview=page&ws=${w.id}`} target="_blank" rel="noreferrer" className={`${BTN} ml-auto`} data-testid="ws-preview"><ExternalLink className="w-4 h-4" />Preview page</a>
            {sa ? (
                <>
                    <button type="button" className={w.published ? BTN : BTN_P} disabled={busy} onClick={() => publish(!w.published)} data-testid="ws-publish">{w.published ? "Hide from customers" : "Publish"}</button>
                    {!w.published && <button type="button" className={`${BTN} !border-[#CC0033] !text-[#CC0033]`} onClick={del} data-testid="ws-delete"><Trash2 className="w-4 h-4" />Delete</button>}
                </>
            ) : <span className="text-xs text-[#4B5563]">A super admin publishes or hides it.</span>}
        </div>
    );
}

// ------------------------------------------------------------------ details ---
const LISTS = {
    tiers: { title: "Seat types (in order — the first whose dates include today is on sale)", fields: [["name", "Name", 2], ["key", "Key", 1], ["price", "1 seat ₹", 1, "number"], ["price2", "Each, 2 attendees ₹", 1, "number"], ["price3", "Each, 3+ attendees ₹", 1, "number"], ["start", "From", 1, "date"], ["end", "Until", 1, "date"], ["blurb", "Line under the name", 2]],
        note: "Prices include GST. Group prices apply to EVERY seat in a booking (2 attendees → each pays the 2-attendee price; 3 or more → the 3+ price). Leave 0 for no group price. Dates are never shown to customers." },
    benefits: { title: "What you get", fields: [["title", "Title", 2], ["text", "Text", 4, "textarea"], ["badge", "Badge (e.g. Free for everyone)", 2]] },
    faqs: { title: "FAQs", fields: [["q", "Question", 3], ["a", "Answer", 5, "textarea"]] },
};

function Details({ wid, onSaved }) {
    const [f, setF] = useState(null);
    const [saving, setSaving] = useState(false);
    // Copy the template's current text into this draft (not saved until "Save changes").
    // Drafts keep the text they were created with, so template updates need this.
    const fillFromTemplate = async (keys, label) => {
        if (!window.confirm(`Replace "${label}" with the template text? Nothing is saved until you press Save changes.`)) return;
        try {
            const t = await api.get("/admin/workshops/template/defaults").then((r) => r.data);
            setF((x) => ({ ...x, ...Object.fromEntries(keys.map((k) => [k, t[k]])) }));
            toast.success(`"${label}" filled from the template — review, then Save changes.`);
        } catch (e) { toast.error(formatApiError(e)); }
    };
    useEffect(() => { api.get(`/admin/workshops/${wid}`).then((r) => setF(r.data)).catch((e) => toast.error(formatApiError(e))); }, [wid]);
    if (!f) return <p className="text-sm text-[#4B5563]">Loading…</p>;
    const set = (k, v) => setF((x) => ({ ...x, [k]: v }));
    const addons = f.addons || { books: [], ebooks: [] };
    const setAdd = (k, v) => set("addons", { ...addons, [k]: v });

    const save = async () => {
        // An emptied number box is sent as "" — the server can only refuse it as "not a valid integer",
        // which reads like a crash. Say which box instead.
        const NUMS = { capacity: "Seats (capacity)", max_per_booking: "Max attendees per booking", few_left: "Show “Only N left” at or below", hold_minutes: "Seat hold while paying", seat_gst_rate: "Seat GST %", ebook_gst_rate: "eBook GST %" };
        const empty = Object.keys(NUMS).filter((k) => f[k] === "" || f[k] === null);
        if (empty.length) { toast.error(`Fill in: ${empty.map((k) => NUMS[k]).join(", ")}`); return; }
        if (!f.title || !String(f.title).trim()) { toast.error("Give the workshop a title."); return; }
        if (!f.date) { toast.error("Set the workshop date."); return; }
        setSaving(true);
        const keys = ["slug", "title", "lead", "date", "time_text", "venue", "capacity", "max_per_booking", "few_left", "hold_minutes", "seat_gst_rate", "ebook_gst_rate",
            "tax_split", "seats_text", "tiers", "addons", "free_ebook", "benefits", "faqs", "terms", "consent_text", "whatsapp_consent_text", "partner_consent_text", "layout", "price_card", "agenda_soon"];
        try {
            const r = await api.put(`/admin/workshops/${wid}`, Object.fromEntries(keys.map((k) => [k, f[k]])));
            setF(r.data);
            toast.success("Saved.");
            onSaved();
        } catch (e) { toast.error(formatApiError(e)); }
        setSaving(false);
    };

    const T = (k, label, opts = {}) => (
        <label className={`block text-xs text-[#4B5563] ${opts.span || ""}`}>{label}
            {opts.area
                ? <textarea className={`${IN} mt-1`} rows={opts.rows || 3} value={f[k] ?? ""} onChange={(e) => set(k, e.target.value)} />
                : <input className={`${IN} mt-1`} type={opts.type || "text"} value={f[k] ?? ""} onChange={(e) => set(k, opts.type === "number" ? (e.target.value === "" ? "" : Number(e.target.value)) : e.target.value)} />}
        </label>
    );
    // The edit boxes, grouped under the page section they fill (SECTION_CARDS).
    const listCard = (k) => (
            <Card key={k} title={LISTS[k].title} onTemplate={() => fillFromTemplate([k], LISTS[k].title)}>
                <ListEditor spec={LISTS[k]} rows={f[k] || []} onChange={(v) => set(k, v)} blank={Object.fromEntries(LISTS[k].fields.map(([fk]) => [fk, ""]))} />
            </Card>
        );
    const CARDS = {
        tiers: () => (
                <Card title={LISTS.tiers.title} note={LISTS.tiers.note} onTemplate={() => fillFromTemplate(["tiers", "max_per_booking"], "Seat types")}>
                    <ListEditor spec={LISTS.tiers} rows={f.tiers || []} onChange={(v) => set("tiers", v)} blank={{ name: "", key: "", price: 0, price2: 0, price3: 0, start: "", end: "", blurb: "" }} />
                </Card>
        ),
        addons: () => (
                <Card title="Add-ons" onTemplate={() => fillFromTemplate(["addons"], "Add-ons")} note="Original ₹ is shown struck through beside the price (e.g. the MRP); 0 = no strike. An eBook can only be bought with its print book. A bundle price applies when ALL items of that kind are chosen; leave it empty for none. Print books: no GST.">
                    <div className="text-sm font-semibold text-[#002B5C] mb-2">Print books</div>
                    <ListEditor spec={{ fields: [["key", "Key", 1], ["title", "Title", 4], ["author", "Author", 2], ["price", "Price ₹", 1, "number"], ["list_price", "Original ₹ (struck)", 1, "number"], ["book_id", "Catalogue book id (optional)", 2]] }}
                        rows={addons.books || []} onChange={(v) => setAdd("books", v)} blank={{ key: "", title: "", author: "", price: 0, list_price: 0, book_id: "" }} />
                    <label className="block text-xs text-[#4B5563] mt-2 max-w-[260px]">All books together ₹
                        <input className={`${IN} mt-1`} type="number" value={addons.books_bundle_price ?? ""} onChange={(e) => setAdd("books_bundle_price", e.target.value === "" ? null : Number(e.target.value))} />
                    </label>
                    <div className="text-sm font-semibold text-[#002B5C] mt-5 mb-2">eBooks (Oakbridge eReader)</div>
                    <ListEditor spec={{ fields: [["key", "Key", 1], ["for", "Goes with print book (key)", 2, "select", (addons.books || []).map((b) => b.key)], ["title", "Title", 4], ["price", "Price ₹ incl. GST", 1, "number"], ["list_price", "Original ₹ (struck)", 1, "number"]] }}
                        rows={addons.ebooks || []} onChange={(v) => setAdd("ebooks", v)} blank={{ key: "", for: "", title: "", price: 0, list_price: 0 }} />
                    <label className="block text-xs text-[#4B5563] mt-2 max-w-[260px]">All eBooks together ₹
                        <input className={`${IN} mt-1`} type="number" value={addons.ebooks_bundle_price ?? ""} onChange={(e) => setAdd("ebooks_bundle_price", e.target.value === "" ? null : Number(e.target.value))} />
                    </label>
                </Card>
        ),
        free: () => (
                <Card title="Free eBook for every attendee" note="One shared code, emailed to every paying attendee. Leave the title empty for no free eBook.">
                    <div className="grid md:grid-cols-2 gap-3">
                        <label className="block text-xs text-[#4B5563]">Title<input className={`${IN} mt-1`} value={f.free_ebook?.title || ""} onChange={(e) => set("free_ebook", { ...(f.free_ebook || {}), title: e.target.value })} /></label>
                        <label className="block text-xs text-[#4B5563]">Shared code (never shown on the page)<input className={`${IN} mt-1 font-mono`} value={f.free_ebook?.code || ""} onChange={(e) => set("free_ebook", { ...(f.free_ebook || {}), code: e.target.value })} /></label>
                    </div>
                </Card>
        ),
        gst: () => (
                <Card title="GST" note="Seat and eBook prices INCLUDE GST; the invoice splits out the tax. IGST vs CGST + SGST depends on the place of supply — confirm with your accountant.">
                    <div className="grid md:grid-cols-3 gap-3">
                        {T("seat_gst_rate", "Seat GST %", { type: "number" })}
                        {T("ebook_gst_rate", "eBook GST %", { type: "number" })}
                        <label className="block text-xs text-[#4B5563]">Invoice shows
                            <select className={`${IN} mt-1`} value={f.tax_split || "auto"} onChange={(e) => set("tax_split", e.target.value)}>
                                <option value="auto">Automatic — Haryana buyer: CGST + SGST, elsewhere IGST</option><option value="igst">Always IGST</option><option value="cgst_sgst">Always CGST + SGST</option>
                            </select>
                        </label>
                    </div>
                </Card>
        ),
        benefits: () => listCard("benefits"),
        // Speakers and Agenda have tabs of their own that save by themselves; sent from here
        // too, this form's older copy would overwrite them.
        people: () => <Card title="Speakers and agenda" note="Edit them in the Speakers and Agenda tabs above. This section of the page shows the agenda; speakers appear under the price as soon as one is confirmed." />,
        faqs: () => listCard("faqs"),
        agenda_soon: () => (
            <Card title="Agenda coming soon" note="Shown on the page while there is no agenda to show, if the Academy page has an Agenda section. Empty the heading to show nothing instead."
                onTemplate={() => fillFromTemplate(["agenda_soon"], "Agenda coming soon")}>
                <div className="grid gap-3">
                    <label className="block text-xs text-[#4B5563]">Heading<input className={`${IN} mt-1`} value={f.agenda_soon?.title ?? ""} onChange={(e) => set("agenda_soon", { ...(f.agenda_soon || {}), title: e.target.value })} /></label>
                    <label className="block text-xs text-[#4B5563]">Text<textarea className={`${IN} mt-1`} rows={2} value={f.agenda_soon?.text ?? ""} onChange={(e) => set("agenda_soon", { ...(f.agenda_soon || {}), text: e.target.value })} /></label>
                </div>
            </Card>
        ),
        terms: () => (
                <Card title="Terms & consent" onTemplate={() => fillFromTemplate(["terms", "consent_text", "whatsapp_consent_text", "partner_consent_text"], "Terms & consent")}>
                    <div className="grid gap-3">
                        {T("terms", "Terms & Conditions — shown in the FAQ section and the booking form (up to ~20,000 characters; blank lines start new paragraphs)", { area: true, rows: 18 })}
                        {T("consent_text", "Tick box 1 — Terms & Privacy (required; stored with each booking; empty = the default wording)", { area: true, rows: 3 })}
                    {T("whatsapp_consent_text", "Tick box 2 — WhatsApp group (optional; empty hides it). Only people who tick it are in the WhatsApp export.", { area: true, rows: 2 })}
                    {T("partner_consent_text", "Tick box 3 — share details with partners (optional; empty hides it). Only people who tick it are in the Partners export.", { area: true, rows: 2 })}
                    </div>
                </Card>
        ),
    };
    const layout = normalizeLayout(f.layout);
    return (
        <div className="space-y-6" data-testid="ws-details">
            <Card title="The event">
                <div className="grid md:grid-cols-4 gap-3">
                    {T("title", "Title", { span: "md:col-span-3" })}
                    {T("slug", "Slug (internal)")}
                    {T("lead", "Intro line under the title", { span: "md:col-span-4", area: true, rows: 2 })}
                    {T("date", "Date", { type: "date" })}
                    {T("time_text", "Time (as shown)")}
                    {T("venue", "Venue", { span: "md:col-span-2" })}
                    {T("capacity", "Seats (capacity)", { type: "number" })}
                    {T("max_per_booking", "Max attendees per booking", { type: "number" })}
                    {T("few_left", "Show “Only N left” at or below", { type: "number" })}
                    {T("hold_minutes", "Seat hold while paying (minutes)", { type: "number" })}
                    {T("seats_text", "\"Seats\" line on the page — {seats} = capacity; empty hides it", { span: "md:col-span-2" })}
                </div>
            </Card>
            <Card title="Price card (top banner)" onTemplate={() => fillFromTemplate(["price_card"], "Price card")}
                note="Every line is yours. Prices stay live from Seat types — type these where they belong: {tier} {price} {standard} {saving} {next_tier} {next_price} {price2} {price3}. A line whose value doesn't exist (e.g. no next price after the last seat type) is hidden automatically; empty a line to remove it.">
                <PriceCardEditor pc={f.price_card || {}} onChange={(v) => set("price_card", v)} />
            </Card>
            <Card title="Page layout" note="Drag to set the order of the sections on /academy (or use the arrows). The top banner — title, date, venue and price card — always comes first. The eye hides a section without deleting its content; the booking form can't be hidden. The boxes below follow the same order. Save changes to apply.">
                <LayoutEditor rows={layout} onChange={(v) => set("layout", v)} />
            </Card>
            {layout.map((x) => (
                <div key={x.key} className={`space-y-6 ${x.on ? "" : "opacity-60"}`}>
                    {!x.on && <div className="text-xs font-semibold text-[#92400E]">Hidden on the page: {SECTION_LABELS[x.key]}</div>}
                    {SECTION_CARDS[x.key].map((c) => <React.Fragment key={c}>{CARDS[c]()}</React.Fragment>)}
                </div>
            ))}
            <div className="sticky bottom-0 bg-white/95 border-t border-[#E5E7EB] py-3 flex justify-end">
                <button type="button" className={BTN_P} onClick={save} disabled={saving} data-testid="ws-save">{saving ? "Saving…" : "Save changes"}</button>
            </div>
        </div>
    );
}

// The /academy sections below the banner — same keys and rules as
// workshops_core.PAGE_SECTIONS / normalize_layout (Register can't be hidden).
const PAGE_SECTIONS = ["seats", "benefits", "addons", "agenda", "register", "faq"];
const SECTION_LABELS = { seats: "Seat prices", benefits: "What you get", addons: "Add the books", agenda: "Agenda", register: "Register (booking form)", faq: "Questions & terms" };
const SECTION_CARDS = { seats: ["tiers"], benefits: ["benefits", "free"], addons: ["addons"], agenda: ["people", "agenda_soon"], register: ["gst"], faq: ["faqs", "terms"] };
const normalizeLayout = (layout) => {
    const seen = new Set();
    const out = (Array.isArray(layout) ? layout : []).filter((x) => PAGE_SECTIONS.includes(x?.key) && !seen.has(x.key) && seen.add(x.key))
        .map((x) => ({ key: x.key, on: x.key === "register" ? true : x.on !== false }));
    return [...out, ...PAGE_SECTIONS.filter((k) => !seen.has(k)).map((key) => ({ key, on: true }))];
};

function PriceCardEditor({ pc, onChange }) {
    const set = (k, v) => onChange({ ...pc, [k]: v });
    const F = (k, label, span = "") => (
        <label className={`block text-xs text-[#4B5563] ${span}`}>{label}
            <input className={`${IN} mt-1`} value={pc[k] ?? ""} onChange={(e) => set(k, e.target.value)} data-testid={`ws-pc-${k}`} />
        </label>
    );
    return (
        <div className="grid md:grid-cols-2 gap-3">
            {F("badge", "Green badge (e.g. {tier} | Offer)")}
            <label className="flex items-center gap-2 text-sm text-[#1F2937] md:mt-5">
                <input type="checkbox" checked={pc.show_strike !== false} onChange={(e) => set("show_strike", e.target.checked)} /> Show the standard price struck through
            </label>
            {F("save_text", "Line under the price (e.g. You save {saving} …)", "md:col-span-2")}
            {F("group_text", "Group offer line (uses {price2} / {price3})", "md:col-span-2")}
            {F("soon_title", "Box — bold first words")}
            {F("soon_text", "Box — rest of the sentence (uses {next_price} {next_tier})")}
            {F("button", "Button (e.g. Book my seat at {price})")}
            {F("swap_text", "Line under the button about sending a colleague (empty = none)")}
            <label className="block text-xs text-[#4B5563] md:col-span-2">Ticks at the bottom — one per line (up to 8)
                <textarea className={`${IN} mt-1`} rows={3} value={(pc.perks || []).join("\n")} onChange={(e) => set("perks", e.target.value.split("\n"))} data-testid="ws-pc-perks" />
            </label>
            {F("sold_out", "Shown when sold out")}
            {F("closed", "Shown when bookings are closed")}
        </div>
    );
}

function LayoutEditor({ rows, onChange }) {
    const [drag, setDrag] = useState(null);
    const [over, setOver] = useState(null);
    const move = (from, to) => {
        if (from === null || to === null || from === to || to < 0 || to >= rows.length) return;
        const n = [...rows];
        const [x] = n.splice(from, 1);
        n.splice(to, 0, x);
        onChange(n);
    };
    return (
        <ol className="space-y-1.5" data-testid="ws-layout">
            <li className="flex items-center gap-3 border border-dashed border-[#D1D5DB] bg-[#F9FAFB] px-3 py-2.5 text-sm text-[#6B7280]">
                <Lock className="w-4 h-4" /> Top banner — title, date, venue, price card <span className="ml-auto text-xs">always first</span>
            </li>
            {rows.map((x, i) => (
                <li key={x.key} draggable
                    onDragStart={(e) => { setDrag(i); e.dataTransfer.effectAllowed = "move"; }}
                    onDragOver={(e) => { e.preventDefault(); setOver(i); }}
                    onDragLeave={() => setOver((o) => (o === i ? null : o))}
                    onDrop={(e) => { e.preventDefault(); move(drag, i); setDrag(null); setOver(null); }}
                    onDragEnd={() => { setDrag(null); setOver(null); }}
                    className={`flex items-center gap-3 border px-3 py-2.5 text-sm bg-white cursor-grab active:cursor-grabbing ${over === i && drag !== i ? "border-[#002B5C] shadow-[0_-3px_0_#002B5C]" : "border-[#E5E7EB]"} ${drag === i ? "opacity-40" : ""}`}
                    data-testid={`ws-layout-${x.key}`}>
                    <GripVertical className="w-4 h-4 text-[#9CA3AF]" aria-hidden />
                    <span className="w-5 text-[#6B7280]">{i + 1}</span>
                    <span className={x.on ? "text-[#002B5C] font-medium" : "text-[#9CA3AF] line-through"}>{SECTION_LABELS[x.key]}</span>
                    <span className="ml-auto flex items-center gap-1">
                        <button type="button" disabled={!i} onClick={() => move(i, i - 1)} className="p-1 disabled:opacity-30" aria-label="Move up"><ArrowUp className="w-4 h-4" /></button>
                        <button type="button" disabled={i === rows.length - 1} onClick={() => move(i, i + 1)} className="p-1 disabled:opacity-30" aria-label="Move down"><ArrowDown className="w-4 h-4" /></button>
                        {x.key === "register"
                            ? <span className="p-1 text-[#9CA3AF]" title="The booking form can't be hidden"><Eye className="w-4 h-4" /></span>
                            : <button type="button" onClick={() => onChange(rows.map((r, j) => (j === i ? { ...r, on: !r.on } : r)))} className="p-1" aria-label={x.on ? "Hide section" : "Show section"} title={x.on ? "Shown — click to hide" : "Hidden — click to show"}>
                                {x.on ? <Eye className="w-4 h-4 text-[#15803D]" /> : <EyeOff className="w-4 h-4 text-[#9CA3AF]" />}
                            </button>}
                    </span>
                </li>
            ))}
        </ol>
    );
}

function Card({ title, note, children, onTemplate }) {
    return (
        <div className="border border-[#E5E7EB] bg-white p-5">
            <div className="flex items-start gap-3">
                <h3 className="text-[#002B5C] font-semibold mr-auto">{title}</h3>
                {onTemplate && <button type="button" onClick={onTemplate} className="text-xs text-[#002B5C] underline whitespace-nowrap" data-testid="ws-use-template">Use template text</button>}
            </div>
            {note && <p className="text-xs text-[#4B5563] mt-1">{note}</p>}
            <div className="mt-3">{children}</div>
        </div>
    );
}

function ListEditor({ spec, rows, onChange, blank }) {
    const upd = (i, k, v) => onChange(rows.map((r, j) => (j === i ? { ...r, [k]: v } : r)));
    const move = (i, d) => { const n = [...rows]; [n[i], n[i + d]] = [n[i + d], n[i]]; onChange(n); };
    const total = spec.fields.reduce((s, x) => s + x[2], 0);
    const upload = async (i, k, file) => {
        try { const m = await adminUploadMedia(file); upd(i, k, m.url); } catch (e) { toast.error(formatApiError(e)); }
    };
    return (
        <div className="space-y-2">
            {rows.map((r, i) => (
                <div key={i} className="flex gap-2 items-start border border-[#F1F5F9] bg-[#FCFCFD] p-2">
                    <div className="grid gap-2 flex-1" style={{ gridTemplateColumns: `repeat(${total}, minmax(0, 1fr))` }}>
                        {spec.fields.map(([k, label, w, type, opts]) => (
                            <label key={k} className="block text-[11px] text-[#4B5563] min-w-0" style={{ gridColumn: `span ${w}` }}>{label}
                                {type === "textarea" ? <textarea className={`${IN} mt-0.5`} rows={2} value={r[k] ?? ""} onChange={(e) => upd(i, k, e.target.value)} />
                                    : type === "select" ? (
                                        <select className={`${IN} mt-0.5`} value={r[k] ?? ""} onChange={(e) => upd(i, k, e.target.value)}>
                                            <option value="">—</option>{(opts || []).map((o) => <option key={o} value={o}>{o}</option>)}
                                        </select>
                                    ) : type === "photo" ? (
                                        <div className="flex gap-1 mt-0.5">
                                            <input className={IN} value={r[k] ?? ""} onChange={(e) => upd(i, k, e.target.value)} placeholder="URL" />
                                            <label className="border border-[#D1D5DB] px-2 flex items-center cursor-pointer" title="Upload"><Upload className="w-4 h-4" />
                                                <input type="file" accept="image/*" className="hidden" onChange={(e) => e.target.files[0] && upload(i, k, e.target.files[0])} /></label>
                                        </div>
                                    ) : (
                                        <input className={`${IN} mt-0.5`} type={type || "text"} value={r[k] ?? ""} onChange={(e) => upd(i, k, type === "number" ? (e.target.value === "" ? "" : Number(e.target.value)) : e.target.value)} />
                                    )}
                            </label>
                        ))}
                    </div>
                    <div className="flex flex-col gap-1 pt-4">
                        <button type="button" disabled={!i} onClick={() => move(i, -1)} className="disabled:opacity-30" aria-label="Move up"><ArrowUp className="w-4 h-4" /></button>
                        <button type="button" disabled={i === rows.length - 1} onClick={() => move(i, 1)} className="disabled:opacity-30" aria-label="Move down"><ArrowDown className="w-4 h-4" /></button>
                        <button type="button" onClick={() => onChange(rows.filter((_, j) => j !== i))} className="text-[#CC0033]" aria-label="Remove"><Trash2 className="w-4 h-4" /></button>
                    </div>
                </div>
            ))}
            <button type="button" className="text-sm text-[#002B5C] inline-flex items-center gap-1" onClick={() => onChange([...rows, { ...blank }])}><Plus className="w-4 h-4" />Add</button>
        </div>
    );
}

// ----------------------------------------------------------------- bookings ---
const STATUS = { paid: "bg-[#DCFCE7] text-[#166534]", pending: "bg-[#FEF3C7] text-[#92400E]", expired: "bg-[#F3F4F6] text-[#6B7280]", failed: "bg-[#F3F4F6] text-[#6B7280]", cancelled: "bg-[#FEE2E2] text-[#991B1B]" };

function Bookings({ w, sa }) {
    const [status, setStatus] = useState("paid");
    const [q, setQ] = useState("");
    const [data, setData] = useState(null);
    const [open, setOpen] = useState("");
    const [fix, setFix] = useState(null);   // { b: booking id, i: attendee } being corrected
    const load = useCallback(() => api.get(`/admin/workshops/${w.id}/bookings`, { params: { status, q } }).then((r) => setData(r.data)).catch((e) => toast.error(formatApiError(e))), [w.id, status, q]);
    useEffect(() => { const t = setTimeout(load, 250); return () => clearTimeout(t); }, [load]);

    const act = async (fn, ok) => { try { const r = await fn(); if (ok) toast.success(typeof ok === "function" ? ok(r?.data) : ok); load(); } catch (e) { toast.error(formatApiError(e)); } };
    const file = (path, name) => api.get(path, { responseType: "blob" }).then((r) => downloadBlob(r, name)).catch((e) => toast.error(formatApiError(e)));
    const base = `/admin/workshops/${w.id}`;
    const s = data?.summary;
    const bookTitle = Object.fromEntries((w.addons?.books || []).map((b) => [b.key, b.title]));
    const ebookTitle = Object.fromEntries((w.addons?.ebooks || []).map((e) => [e.key, e.title]));

    return (
        <div data-testid="ws-bookings">
            {s && (
                <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3 mb-5">
                    <Stat k="Paid seats" v={`${s.seats_paid} / ${s.capacity}`} sub={`${s.seats_used - s.seats_paid} held while paying`} />
                    <Stat k="Collected" v={formatINR(s.revenue)} sub="incl. GST" />
                    <Stat k="By seat type" v={Object.entries(s.by_tier).map(([k, n]) => `${k} ${n}`).join(" · ") || "—"} />
                    <Stat k="Checked in" v={`${s.checked_in} / ${s.seats_paid}`} />
                    <div className="sm:col-span-2 lg:col-span-4 border border-[#E5E7EB] bg-white px-4 py-3 text-sm">
                        <b className="text-[#002B5C]">Hand over at the workshop:</b> {Object.entries(s.books).map(([k, n]) => `${bookTitle[k] || k} × ${n}`).join(" · ") || "no books"}
                        {Object.keys(s.ebooks).length > 0 && <span className="text-[#4B5563]"> · eBooks sold: {Object.entries(s.ebooks).map(([k, n]) => `${ebookTitle[k] || k} × ${n}`).join(" · ")}</span>}
                    </div>
                </div>
            )}
            <div className="flex flex-wrap gap-2 mb-3">
                <input className={`${IN} max-w-[280px]`} placeholder="Search name, email, WhatsApp, booking no." value={q} onChange={(e) => setQ(e.target.value)} />
                <select className={`${IN} w-auto`} value={status} onChange={(e) => setStatus(e.target.value)}>
                    {["paid", "pending", "expired", "cancelled", "all"].map((x) => <option key={x} value={x}>{x[0].toUpperCase() + x.slice(1)}</option>)}
                </select>
                <button type="button" className={BTN} onClick={load}><RefreshCw className="w-4 h-4" /></button>
                <div className="ml-auto flex flex-wrap gap-2">
                    <button type="button" className={BTN} onClick={() => file(`${base}/export/attendees.csv`, "workshop-attendees.csv")}>Attendees CSV</button>
                    <button type="button" className={BTN} onClick={() => file(`${base}/export/whatsapp.csv`, "workshop-whatsapp.csv")}>WhatsApp numbers</button>
                    <button type="button" className={BTN} onClick={() => file(`${base}/export/handover.csv`, "workshop-books-handover.csv")}>Books to hand over</button>
                    <button type="button" className={BTN} onClick={() => file(`${base}/export/partners.csv`, "workshop-partner-consents.csv")} title="Only attendees who ticked 'share my details with partners'">Partners (opted in)</button>
                </div>
            </div>
            {!data ? <p className="text-sm text-[#4B5563]">Loading…</p> : !data.rows.length ? <p className="text-sm text-[#4B5563]">No bookings here.</p> : (
                <div className="border border-[#E5E7EB] bg-white divide-y divide-[#E5E7EB]">
                    {data.rows.map((b) => (
                        <div key={b.id}>
                            <button type="button" onClick={() => setOpen(open === b.id ? "" : b.id)} className="w-full text-left px-4 py-3 grid md:grid-cols-[150px_1fr_110px_70px_100px_90px] gap-2 text-sm hover:bg-[#F9FAFB]">
                                <span className="font-mono text-xs">{b.number}</span>
                                <span className="truncate">{b.billing?.name} <span className="text-[#6B7280]">· {b.billing?.email}</span></span>
                                <span>{b.tier?.name}</span>
                                <span>{b.seats} seat{b.seats === 1 ? "" : "s"}</span>
                                <span>{formatINR(b.total)}</span>
                                <span><span className={`text-[11px] font-semibold px-2 py-0.5 rounded-full ${STATUS[b.status] || ""}`}>{b.status}</span>{b.amount_mismatch && <span className="ml-1 text-[#CC0033]" title="Captured amount differs">⚠</span>}</span>
                            </button>
                            {open === b.id && (
                                <div className="px-4 pb-4 bg-[#FCFCFD]">
                                    <div className="text-xs text-[#4B5563] mb-2">Created {fmtWhen(b.created_at)}{b.paid_at ? ` · paid ${fmtWhen(b.paid_at)} via ${b.paid_via}` : ""}{b.invoice_no ? ` · invoice ${b.invoice_no}` : ""}{b.billing?.gstin ? ` · GSTIN ${b.billing.gstin}` : ""}{b.cancel_reason ? ` · cancelled: ${b.cancel_reason}` : ""}</div>
                                    <table className="w-full text-sm mb-3">
                                        <thead><tr className="text-left text-[11px] uppercase tracking-wider text-[#6B7280]"><th className="py-1">Attendee</th><th>WhatsApp</th><th>Books</th><th>eBook codes</th><th>Check-in</th></tr></thead>
                                        <tbody>
                                            {b.attendees.map((a, i) => (
                                                <tr key={i} className="border-t border-[#F1F5F9] align-top">
                                                    <td className="py-1.5">{a.name}{a.swapped_from && <span className="block text-xs text-[#6B7280]">in place of {a.swapped_from}</span>}{b.status === "paid" && <button type="button" className="ml-2 text-xs underline text-[#002B5C]" onClick={() => setFix({ b: b.id, i })} data-testid="ws-attendee-edit">Edit</button>}<div className="text-xs text-[#6B7280]">{a.email}{a.org ? ` · ${a.org}` : ""}</div>
                                                        {a.address && <div className="text-xs text-[#6B7280]">{[a.address.line, a.address.city, a.address.state, a.address.pin].filter(Boolean).join(", ")}</div>}</td>
                                                    <td className="font-mono text-xs">{a.whatsapp}</td>
                                                    <td className="text-xs">{(a.books || []).map((k) => bookTitle[k] || k).join("; ") || "—"}</td>
                                                    <td className="text-xs font-mono">{b.status !== "paid" ? "—" : [...(w.free_ebook?.title ? ["free"] : []), ...(a.ebooks || [])].map((k) => <div key={k}>{k}: {a.codes?.[k] ? <span className="text-[#166534]">✓ {a.codes[k]}</span> : <span className="text-[#CC0033] font-semibold">Not issued</span>}</div>)}</td>
                                                    <td>{b.status === "paid" && (
                                                        <label className="text-xs inline-flex items-center gap-1"><input type="checkbox" checked={!!a.checked_in_at}
                                                            onChange={(e) => act(() => api.post(`${base}/bookings/${b.id}/checkin`, { attendee: i, on: e.target.checked }))} />{a.checked_in_at ? "in" : ""}</label>
                                                    )}</td>
                                                </tr>
                                            ))}
                                        </tbody>
                                    </table>
                                    {fix?.b === b.id && b.attendees[fix.i] && <AttendeeEditor key={`${b.id}-${fix.i}`} base={base} booking={b} index={fix.i} onDone={(saved) => { setFix(null); if (saved) load(); }} />}
                                    <div className="flex flex-wrap gap-2">
                                        {b.status === "paid" && <button type="button" className={BTN} onClick={() => act(() => api.post(`${base}/bookings/${b.id}/resend`), (d) => `Sent ${d?.sent ?? ""} email(s).`)}>Resend confirmation</button>}
                                        {b.status === "paid" && <button type="button" className={BTN} onClick={() => file(`${base}/bookings/${b.id}/invoice.pdf`, `Invoice-${b.number}.pdf`)}>Invoice PDF</button>}
                                        {["pending", "expired", "failed"].includes(b.status) && b.rzp_order_id && (
                                            <button type="button" className={BTN} onClick={() => act(() => api.post(`${base}/bookings/${b.id}/check-payment`), (d) => (d?.paid ? "Paid — booking confirmed and emails sent." : "Razorpay shows no captured payment."))}>Check payment with Razorpay</button>
                                        )}
                                        {sa && ["paid", "pending"].includes(b.status) && (
                                            <button type="button" className={`${BTN} !border-[#CC0033] !text-[#CC0033]`} onClick={() => {
                                                const reason = window.prompt(`Cancel ${b.number}? Its ${b.seats} seat(s) are freed. This does NOT refund — do that in Razorpay if ever needed. Reason:`);
                                                if (reason !== null) act(() => api.post(`${base}/bookings/${b.id}/cancel`, { reason }), "Cancelled.");
                                            }}>Cancel booking</button>
                                        )}
                                    </div>
                                </div>
                            )}
                        </div>
                    ))}
                </div>
            )}
        </div>
    );
}

function Stat({ k, v, sub }) {
    return <div className="border border-[#E5E7EB] bg-white px-4 py-3"><div className="text-[11px] uppercase tracking-wider text-[#6B7280]">{k}</div><div className="text-lg text-[#002B5C] font-semibold">{v}</div>{sub && <div className="text-xs text-[#6B7280]">{sub}</div>}</div>;
}

// -------------------------------------------------------------------- codes ---
function Codes({ wid }) {
    const [data, setData] = useState(null);
    const [paste, setPaste] = useState({});
    const load = useCallback(() => api.get(`/admin/workshops/${wid}/codes`).then((r) => setData(r.data)).catch((e) => toast.error(formatApiError(e))), [wid]);
    useEffect(() => { load(); }, [load]);
    const add = async (key) => {
        try {
            const r = await api.post(`/admin/workshops/${wid}/codes`, { ebook_key: key, text: paste[key] || "" }).then((x) => x.data);
            toast.success(`Added ${r.added}${r.duplicates ? ` · ${r.duplicates} already uploaded, skipped` : ""}.`);
            setPaste((p) => ({ ...p, [key]: "" }));
            load();
        } catch (e) { toast.error(formatApiError(e)); }
    };
    const del = async (id) => { try { await api.delete(`/admin/workshops/${wid}/codes/${id}`); load(); } catch (e) { toast.error(formatApiError(e)); } };
    const sendPending = async () => {
        try { const r = await api.post(`/admin/workshops/${wid}/codes/send-pending`).then((x) => x.data); toast.success(`Sent codes to ${r.sent} attendee(s).`); load(); } catch (e) { toast.error(formatApiError(e)); }
    };
    // Only the eBooks the eReader doesn't make codes for (no event key), and lists already in use.
    if (!data) return null;
    const lists = data.lists.filter((l) => !l.auto || l.total > 0);
    if (!lists.length && !data.waiting) return null;
    return (
        <div className="space-y-5" data-testid="ws-codes">
            <h3 className="font-semibold text-[#002B5C]">Pasted code lists (for eBooks with no event key)</h3>
            <p className="text-sm text-[#4B5563]">Paste the codes the eReader team creates — one per line. Each paid attendee gets one code per eBook they bought, automatically, in their confirmation email. The free eBook's shared code is set in Details{data.free_code ? "" : " (not set yet)"}.</p>
            {data.waiting > 0 && (
                <div className="border border-[#FECACA] bg-[#FEF2F2] px-4 py-3 flex flex-wrap items-center gap-3 text-sm">
                    <span><b>{data.waiting}</b> paid attendee{data.waiting === 1 ? " is" : "s are"} waiting for a code (a list ran out). Upload more, then:</span>
                    <button type="button" className={BTN_P} onClick={sendPending}>Send pending codes</button>
                </div>
            )}
            {lists.map((l) => (
                <Card key={l.ebook_key} title={`${l.title} (${l.ebook_key})`} note={`${l.left} unused of ${l.total}`}>
                    <div className="flex gap-2 items-start mb-3">
                        <textarea className={`${IN} font-mono`} rows={3} placeholder="CODE-1&#10;CODE-2" value={paste[l.ebook_key] || ""} onChange={(e) => setPaste((p) => ({ ...p, [l.ebook_key]: e.target.value }))} />
                        <button type="button" className={BTN_P} disabled={!(paste[l.ebook_key] || "").trim()} onClick={() => add(l.ebook_key)}>Add codes</button>
                    </div>
                    {l.codes.length > 0 && (
                        <div className="max-h-[260px] overflow-auto border border-[#F1F5F9]">
                            <table className="w-full text-xs">
                                <tbody>
                                    {l.codes.map((c) => (
                                        <tr key={c.id} className="border-t border-[#F1F5F9]">
                                            <td className="px-2 py-1 font-mono">{c.code}</td>
                                            <td className="px-2 py-1 text-[#4B5563]">{c.booking_id ? `${c.booking_number} · ${c.email}` : "unused"}</td>
                                            <td className="px-2 py-1 text-right">{!c.booking_id && <button type="button" onClick={() => del(c.id)} className="text-[#CC0033]" aria-label="Remove code"><Trash2 className="w-3.5 h-3.5" /></button>}</td>
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        </div>
                    )}
                </Card>
            ))}
        </div>
    );
}
