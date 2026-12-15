import React, { useEffect, useState } from "react";
import { toast } from "sonner";
import { Mail, X } from "lucide-react";
import { api, formatApiError } from "../../lib/api";

/*
 * Admin → Settings → "Enquiry emails" (Dec 2026; backend/notify_config.py).
 * Super admins only. Who ALSO gets manuscript submissions, contact messages,
 * job applications and customer feedback replies — on top of the
 * ADMIN_NOTIFY_EMAIL list on Render (which also gets orders and payment
 * alerts). Saved straight away; every change is in the audit log.
 */
export default function EnquiryEmails() {
    const [emails, setEmails] = useState(null);
    const [adminCount, setAdminCount] = useState(0);
    const [add, setAdd] = useState("");
    const [busy, setBusy] = useState(false);
    useEffect(() => {
        api.get("/admin/settings/enquiry-emails").then((r) => { setEmails(r.data.emails || []); setAdminCount(r.data.admin_list_count || 0); })
            .catch((e) => toast.error(formatApiError(e)));
    }, []);
    const save = async (next) => {
        setBusy(true);
        try {
            const r = await api.put("/admin/settings/enquiry-emails", { emails: next });
            setEmails(r.data.emails);
            toast.success("Saved.");
            return true;
        } catch (e) { toast.error(formatApiError(e)); return false; } finally { setBusy(false); }
    };
    if (!emails) return null;
    return (
        <div className="border border-[#E5E7EB] bg-white p-6" data-testid="enquiry-emails">
            <h2 className="font-serif text-xl text-[#002B5C] flex items-center gap-2"><Mail size={18} /> Enquiry emails</h2>
            <p className="text-sm text-[#4B5563] mt-1">
                These people also get <b>manuscript submissions, contact messages, job applications</b> and <b>customer feedback replies</b> —
                not orders or payment alerts. The {adminCount} address{adminCount === 1 ? "" : "es"} on Render (ADMIN_NOTIFY_EMAIL) still get{adminCount === 1 ? "s" : ""} submissions, messages and applications as well.
            </p>
            <ul className="mt-3 flex flex-wrap gap-2">
                {emails.length === 0 && <li className="text-sm text-[#6B7280]">Nobody yet.</li>}
                {emails.map((e) => (
                    <li key={e} className="inline-flex items-center gap-1.5 border border-[#E5E7EB] bg-[#F8FAFC] px-2.5 py-1 text-sm text-[#002B5C]">
                        {e}
                        <button type="button" disabled={busy} aria-label={`Remove ${e}`} onClick={() => save(emails.filter((x) => x !== e))}
                            className="text-[#9CA3AF] hover:text-[#CC0033]"><X size={13} /></button>
                    </li>
                ))}
            </ul>
            <form className="mt-3 flex gap-2" onSubmit={async (ev) => { ev.preventDefault(); if (await save([...emails, add.trim()])) setAdd(""); }}>
                <input type="email" value={add} onChange={(e) => setAdd(e.target.value)} placeholder="name@oakbridge.in" required
                    className="flex-1 max-w-sm border border-[#E5E7EB] px-3 py-2 text-sm" />
                <button type="submit" disabled={busy} className="bg-[#002B5C] text-white px-4 py-2 text-sm disabled:opacity-50">Add</button>
            </form>
        </div>
    );
}
