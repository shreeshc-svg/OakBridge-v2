import React, { useEffect, useState } from "react";
import { toast } from "sonner";
import { Mail } from "lucide-react";
import { api, formatApiError } from "../../lib/api";

/*
 * Admin → Inventory → "Stock alert emails" (Dec 2026; backend/stock_alerts.py).
 * Super admins only (the page shows it only to them; the API refuses others).
 *
 * Who gets the email when a book runs low or out of stock. People are picked
 * from the HRM, so the email follows their work email there and stops when
 * they leave. The sweep runs every 10 minutes; each book is mailed once when
 * it runs low and once when it runs out, then not again until restocked.
 */
export default function StockAlertRecipients() {
    const [d, setD] = useState(null);
    const [open, setOpen] = useState(false);
    const [picked, setPicked] = useState([]);
    const [saving, setSaving] = useState(false);
    useEffect(() => {
        api.get("/admin/stock-alerts").then((r) => {
            setD(r.data);
            setPicked(r.data.people.filter((p) => p.selected).map((p) => p.id));
        }).catch(() => {});
    }, []);
    if (!d) return null;
    const chosen = d.people.filter((p) => picked.includes(p.id));
    const save = async () => {
        setSaving(true);
        try {
            await api.put("/admin/stock-alerts", { people: picked });
            setD({ ...d, people: d.people.map((p) => ({ ...p, selected: picked.includes(p.id) })), missing: [] });
            toast.success("Saved — stock alerts go to these people.");
            setOpen(false);
        } catch (e) {
            toast.error(formatApiError(e));
        } finally {
            setSaving(false);
        }
    };
    const toggle = (id) => setPicked((cur) => (cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id]));
    const last = d.last_email;
    return (
        <div className="mt-6 border border-[#E5E7EB] bg-white px-4 py-3" data-testid="stock-alert-recipients">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
                <Mail size={15} strokeWidth={1.5} className="text-[#002B5C]" aria-hidden="true" />
                <span className="font-medium text-[#002B5C]">Stock alert emails</span>
                <span className="text-[#4B5563]">
                    {chosen.length ? chosen.map((p) => p.name.split(" ")[0]).join(", ") : "nobody — no emails are sent"}
                </span>
                <button type="button" onClick={() => setOpen(!open)} className="ml-auto text-xs underline text-[#002B5C]">
                    {open ? "Close" : "Change"}
                </button>
            </div>
            <div className="text-[11px] text-[#6B7280] mt-1">
                One email when a book runs low (at or below the threshold) and one when it runs out; checked every 10 minutes.
                {last?.at && ` Last sent ${new Date(last.at).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })} (${last.count} book${last.count === 1 ? "" : "s"}).`}
                {d.missing?.length > 0 && <span className="text-[#A61B1B]"> {d.missing.length} chosen person has left — save to tidy the list.</span>}
            </div>
            {open && (
                <div className="mt-3">
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-1">
                        {d.people.map((p) => (
                            <label key={p.id} className="flex items-center gap-2 text-sm py-1">
                                <input type="checkbox" checked={picked.includes(p.id)} onChange={() => toggle(p.id)} />
                                <span className="text-[#002B5C]">{p.name}</span>
                                <span className="text-[11px] text-[#6B7280] truncate">{p.email || "no work email"}</span>
                            </label>
                        ))}
                    </div>
                    <button type="button" onClick={save} disabled={saving}
                        className="mt-3 bg-[#002B5C] text-white px-4 py-2 text-sm disabled:opacity-60">{saving ? "Saving…" : "Save"}</button>
                </div>
            )}
        </div>
    );
}
