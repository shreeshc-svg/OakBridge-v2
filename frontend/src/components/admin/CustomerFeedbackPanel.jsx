import React from "react";
import { Star } from "lucide-react";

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

export default function CustomerFeedbackPanel({ data }) {
    if (!data) return null;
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
                <span className="text-xs text-[#6B7280]">· {s.asked || 0} asked{s.response_rate != null ? ` · ${s.response_rate}% replied` : ""}</span>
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
                                </div>
                                {a.comment && <p className="mt-1 text-sm text-[#374151] whitespace-pre-line">{a.comment}</p>}
                            </li>
                        ))}
                    </ul>
                )}
            </div>
        </details>
    );
}
