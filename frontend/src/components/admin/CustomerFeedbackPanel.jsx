import React, { useState } from "react";
import { toast } from "sonner";
import { Star } from "lucide-react";
import { api, formatApiError } from "../../lib/api";

/*
 * Admin → Users → "Customer feedback" (Dec 2026; backend/customer_feedback.py).
 * The score and the answers customers gave through the "Ask for feedback"
 * email. Collapsed by default so the users list stays the main thing here.
 */
const when = (s) => (s ? new Date(s).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : "—");

export function Stars({ n, size = 13 }) {
    return (
        <span className="inline-flex" aria-label={`${n} of 5`}>
            {[1, 2, 3, 4, 5].map((i) => (
                <Star key={i} size={size} strokeWidth={1.5} className={i <= n ? "fill-[#F59E0B] text-[#F59E0B]" : "text-[#D1D5DB]"} aria-hidden="true" />
            ))}
        </span>
    );
}

/*
 * "Show on website" (Dec 2026): puts an answer in the homepage Reader feedback
 * carousel. Only possible for 4–5★ with a comment, from a customer who ticked
 * "you may show my comment". The admin can shorten the quote first (e.g. to
 * drop a phone number or a name); the customer's original stays here.
 */
function PublishToggle({ a, onChanged }) {
    const [busy, setBusy] = useState(false);
    const allowed = a.rating >= 4 && a.publish_ok && (a.comment || "").trim();
    if (!allowed && !a.published) {
        return <span className="text-[11px] text-[#9CA3AF]" title="Only 4–5★ feedback with a comment, from customers who agreed to be quoted">not for the website</span>;
    }
    const go = async () => {
        let quote;
        if (!a.published) {
            quote = window.prompt("Quote to show on the website (shorten or tidy it if needed — max 300 characters):", (a.quote || a.comment || "").slice(0, 300));
            if (quote == null) return;
        }
        setBusy(true);
        try {
            await api.patch(`/admin/users/feedback/${encodeURIComponent(a.id)}/publish`, { on: !a.published, quote });
            toast.success(a.published ? "Taken off the website." : "Shown on the homepage (Reader feedback).");
            onChanged();
        } catch (e) {
            toast.error(formatApiError(e));
        } finally {
            setBusy(false);
        }
    };
    return (
        <button type="button" disabled={busy} onClick={go} data-testid={`feedback-publish-${a.id}`}
            className={`text-[11px] px-2 py-1 border ${a.published ? "border-[#15803D] text-[#15803D] bg-[#F0FDF4]" : "border-[#002B5C] text-[#002B5C]"} disabled:opacity-40`}>
            {a.published ? "On website ✓ — remove" : "Show on website"}
        </button>
    );
}

export default function CustomerFeedbackPanel({ data, onChanged = () => {} }) {
    if (!data) return null;
    const live = (data.answers || []).filter((a) => a.published).length;
    const s = data.stats || {};
    return (
        <details className="mt-4 border border-[#E5E7EB] bg-white" data-testid="admin-customer-feedback">
            <summary className="cursor-pointer px-4 py-3 text-sm flex flex-wrap items-center gap-x-3 gap-y-1">
                <span className="font-medium text-[#002B5C]">Customer feedback</span>
                {s.answered ? (
                    <>
                        <Stars n={Math.round(s.average)} />
                        <span className="text-[#002B5C]">{s.average} from {s.answered} answer{s.answered === 1 ? "" : "s"}</span>
                    </>
                ) : (
                    <span className="text-[#6B7280]">no answers yet</span>
                )}
                <span className="text-xs text-[#6B7280]">· {s.asked || 0} asked{s.response_rate != null ? ` · ${s.response_rate}% replied` : ""} · {live} on the website{live > 0 && live < 3 ? " (the homepage carousel shows from 3)" : ""}</span>
            </summary>
            <div className="border-t border-[#E5E7EB] px-4 py-3">
                {s.answered > 0 && (
                    <div className="flex flex-wrap gap-3 text-xs text-[#4B5563] mb-3">
                        {[5, 4, 3, 2, 1].map((k) => <span key={k}>{k}★ {s.distribution?.[k] || 0}</span>)}
                    </div>
                )}
                {(data.answers || []).length === 0 ? (
                    <p className="text-sm text-[#6B7280]">Answers appear here as customers reply.</p>
                ) : (
                    <ul className="divide-y divide-[#F1F5F9]">
                        {data.answers.map((a) => (
                            <li key={a.id} className="py-2.5">
                                <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
                                    <Stars n={a.rating} />
                                    <span className="text-[#002B5C]">{a.name || a.email}</span>
                                    <span className="text-xs text-[#6B7280]">{a.email} · {when(a.answered_at)}</span>
                                    <span className="ml-auto"><PublishToggle a={a} onChanged={onChanged} /></span>
                                </div>
                                {a.comment && <p className="mt-1 text-sm text-[#374151] whitespace-pre-line">{a.comment}</p>}
                                {a.published && a.quote && a.quote !== a.comment && <p className="mt-1 text-xs text-[#15803D]">Shown as: “{a.quote}”</p>}
                            </li>
                        ))}
                    </ul>
                )}
            </div>
        </details>
    );
}
