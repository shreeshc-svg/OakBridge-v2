import React, { useEffect, useState } from "react";
import { Bell } from "lucide-react";
import { toast } from "sonner";
import { api, formatApiError } from "../lib/api";
import { useAuth } from "../context/AuthContext";

/*
 * "Email me when a new edition is out" on a book page (backend/wishlist.py).
 * An explicit, separate opt-in — saving a book (the heart) is not consent to
 * any email; this is, for this one kind of email about this one book, and the
 * wording is stored with the signup. Signed in: one click. Guest: their email.
 * Starts unticked on every render path (no hydration mismatch).
 */
export default function EditionAlert({ book }) {
    const { user, isAuthenticated } = useAuth();
    const [on, setOn] = useState(false);
    const [open, setOpen] = useState(false);
    const [email, setEmail] = useState("");
    const [hp, setHp] = useState("");
    const [busy, setBusy] = useState(false);
    useEffect(() => {
        if (!isAuthenticated) return;
        api.get("/my/edition-alerts").then((r) => setOn((r.data?.book_ids || []).includes(book.id))).catch(() => {});
    }, [isAuthenticated, book.id, user?.id]);

    const signedInToggle = async () => {
        setBusy(true);
        try {
            if (on) await api.delete(`/my/edition-alerts/${encodeURIComponent(book.id)}`);
            else await api.put(`/my/edition-alerts/${encodeURIComponent(book.id)}`);
            setOn(!on);
            toast.success(on ? "Alert removed" : "We'll email you once, when a new edition is out.");
        } catch (e) {
            toast.error(formatApiError(e));
        } finally {
            setBusy(false);
        }
    };
    const guestSubmit = async (e) => {
        e.preventDefault();
        if (!/^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$/.test(email.trim())) return toast.error("Enter a valid email address.");
        setBusy(true);
        try {
            await api.post("/edition-alerts", { book_id: book.id, email: email.trim(), website: hp });
            setOn(true);
            setOpen(false);
            toast.success("Done — we'll email you once, when a new edition is out.");
        } catch (err) {
            toast.error(formatApiError(err));
        } finally {
            setBusy(false);
        }
    };

    if (on) {
        return (
            <div className="mt-3 text-xs text-[#15803D] flex items-center gap-2" data-testid="edition-alert-on">
                <Bell size={13} strokeWidth={1.5} /> We'll email you when a new edition is out.
                {isAuthenticated && <button type="button" onClick={signedInToggle} disabled={busy} className="underline text-[#4B5563]">Undo</button>}
            </div>
        );
    }
    return (
        <div className="mt-3 text-xs" data-testid="edition-alert">
            {isAuthenticated ? (
                <label className="inline-flex items-center gap-2 cursor-pointer text-[#4B5563]">
                    <input type="checkbox" checked={false} onChange={signedInToggle} disabled={busy} />
                    <Bell size={13} strokeWidth={1.5} /> Email me when a new edition is out
                </label>
            ) : !open ? (
                <button type="button" onClick={() => setOpen(true)} className="inline-flex items-center gap-2 text-[#4B5563] hover:text-[#002B5C]">
                    <Bell size={13} strokeWidth={1.5} /> <span className="border-b border-current">Email me when a new edition is out</span>
                </button>
            ) : (
                <form onSubmit={guestSubmit} className="flex flex-wrap items-center gap-2">
                    <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com"
                        className="border border-[#E5E7EB] px-2 py-1.5 text-sm min-w-[200px]" aria-label="Your email" />
                    <input type="text" tabIndex={-1} autoComplete="off" value={hp} onChange={(e) => setHp(e.target.value)} className="hidden" aria-hidden="true" />
                    <button type="submit" disabled={busy} className="bg-[#002B5C] text-white px-3 py-1.5 text-xs">{busy ? "Saving…" : "Notify me"}</button>
                    <span className="w-full text-[11px] text-[#6B7280]">One email, only about this book's next edition. Unsubscribe any time.</span>
                </form>
            )}
        </div>
    );
}
