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
 * "Show on website" (Dec 2026): puts an answer in the Reader feedback carousels
 * (homepage + book pages). Only for 4–5★ with a comment, and only once the
 * customer said yes — named ("Asha R.") or anonymous ("Verified reader"). The
 * admin can shorten the quote first (e.g. to drop a phone number or a name);
 * the customer's original stays here.
 *
 * No yes yet (they answered before the question existed, or skipped it):
 * "Ask permission to quote" sends ONE email asking; never a reminder.
 */
const SHARE_LABEL = { named: "may quote, with name", anonymous: "may quote, anonymously", private: "said keep private" };

function PublishToggle({ a, onChanged }) {
    const [busy, setBusy] = useState(false);
    const eligible = a.rating >= 4 && (a.comment || "").trim();
    const allowed = eligible && (a.share === "named" || a.share === "anonymous");
    const run = async (fn, ok) => {
        setBusy(true);
        try { await fn(); toast.success(ok); onChanged(); } catch (e) { toast.error(formatApiError(e)); } finally { setBusy(false); }
    };
    if (!a.published && eligible && !a.share) {
        if (a.permission_asked_at) {
            return <span className="text-[11px] text-[#6B7280]">permission asked {new Date(a.permission_asked_at).toLocaleDateString("en-IN", { day: "numeric", month: "short" })} — awaiting reply</span>;
        }
        return (
            <button type="button" disabled={busy || !a.can_ask} data-testid={`feedback-ask-permission-${a.id}`}
                onClick={() => window.confirm(`Email ${a.name || a.email} once, asking whether we may show their feedback on the website?`)
                    && run(() => api.post(`/admin/users/feedback/${encodeURIComponent(a.id)}/ask-permission`), "Permission email sent.")}
                className="text-[11px] px-2 py-1 border border-[#B45309] text-[#B45309] disabled:opacity-40">
                Ask permission to quote
            </button>
        );
    }
    if (!allowed && !a.published) {
        return <span className="text-[11px] text-[#9CA3AF]" title="Only 4–5★ feedback with a comment, from customers who agreed to be quoted">
            {a.share === "private" ? "customer said keep private" : "not for the website"}</span>;
    }
    const go = () => {
        let quote;
        if (!a.published) {
            quote = window.prompt("Quote to show on the website (shorten or tidy it if needed — max 300 characters):", (a.quote || a.comment || "").slice(0, 300));
            if (quote == null) return;
        }
        run(() => api.patch(`/admin/users/feedback/${encodeURIComponent(a.id)}/publish`, { on: !a.published, quote }),
            a.published ? "Taken off the website." : "Shown on the website (Reader feedback).");
    };
    return (
        <button type="button" disabled={busy} onClick={go} data-testid={`feedback-publish-${a.id}`}
            className={`text-[11px] px-2 py-1 border ${a.published ? "border-[#15803D] text-[#15803D] bg-[#F0FDF4]" : "border-[#002B5C] text-[#002B5C]"} disabled:opacity-40`}>
            {a.published ? "On website ✓ — remove" : `Show on website${a.share === "anonymous" ? " (anonymous)" : ""}`}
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
                <span className="text-xs text-[#6B7280]">· {s.asked || 0} asked{s.response_rate != null ? ` · ${s.response_rate}% replied` : ""} · {live} on the website{live > 0 && live < 3 ? " (a moving carousel from 3)" : ""}</span>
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
                                    <span className="text-xs text-[#6B7280]">{a.email} · {when(a.answered_at)}{a.share ? ` · ${SHARE_LABEL[a.share]}` : ""}</span>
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
