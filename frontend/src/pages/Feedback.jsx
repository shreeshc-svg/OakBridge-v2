import React, { useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { Star } from "lucide-react";
import NoIndex from "../components/NoIndex";
import { api, formatApiError } from "../lib/api";

/**
 * /feedback/:rid?t=<signature> — the link in the "How are we doing?" email
 * (backend/customer_feedback.py). No sign-in: the signature proves the link
 * came from our email. Opening the page records nothing (mail scanners open
 * every link); only pressing Send does. The answer can be changed for 30
 * days, then the link just says thanks.
 */
const LABELS = { 1: "Poor", 2: "Not great", 3: "Okay", 4: "Good", 5: "Excellent" };

export default function Feedback() {
    const { rid } = useParams();
    const [p] = useSearchParams();
    const t = p.get("t") || "";
    const [info, setInfo] = useState(null);
    const [err, setErr] = useState("");
    const [rating, setRating] = useState(0);
    const [hover, setHover] = useState(0);
    const [comment, setComment] = useState("");
    // "You may show my comment on the website" — only offered for 4–5 stars
    // (the only ones ever shown), never pre-ticked. An admin still approves.
    const [publishOk, setPublishOk] = useState(false);
    const [busy, setBusy] = useState(false);
    const [done, setDone] = useState(false);
    const [need, setNeed] = useState("");

    useEffect(() => {
        if (!rid || !t) { setErr("This feedback link is incomplete."); return; }
        api.get(`/feedback/${encodeURIComponent(rid)}`, { params: { t } })
            .then((r) => {
                setInfo(r.data);
                setRating(r.data.rating || Number(p.get("r")) || 0);
                setComment(r.data.comment || "");
                setPublishOk(!!r.data.publish_ok);
            })
            .catch((e) => setErr(formatApiError(e)));
    }, [rid, t, p]);

    const send = async (e) => {
        e.preventDefault();
        if (!rating) { setNeed("Pick 1 to 5 stars first."); return; }
        setBusy(true);
        try {
            await api.post(`/feedback/${encodeURIComponent(rid)}`, { t, rating, comment, publish_ok: rating >= 4 && publishOk && !!comment.trim() });
            setDone(true);
        } catch (e2) {
            setErr(formatApiError(e2));
        } finally {
            setBusy(false);
        }
    };

    const shown = hover || rating;
    return (
        <div className="max-w-lg mx-auto px-6 py-16" data-testid="feedback-page">
            <NoIndex title="Your feedback" />
            {err && (
                <div className="text-center">
                    <h1 className="font-serif text-3xl text-[#002B5C]">Your feedback</h1>
                    <p className="mt-6 text-[#CC0033]">{err}</p>
                    <Link to="/" className="mt-8 inline-block underline text-sm text-[#4B5563]">Back to the bookstore</Link>
                </div>
            )}
            {!err && !info && <p className="text-center text-[#4B5563]">Loading…</p>}
            {!err && info && (done || (info.answered && !info.can_edit)) && (
                <div className="text-center">
                    <h1 className="font-serif text-3xl text-[#002B5C]">Thank you, {info.first_name}.</h1>
                    <p className="mt-4 text-[#4B5563]">Your feedback has gone straight to our team. It helps us choose what to publish and how to serve you better.</p>
                    <Link to="/books" className="mt-8 inline-block bg-[#002B5C] text-white px-6 py-3 text-sm font-medium">Browse the bookstore</Link>
                </div>
            )}
            {!err && info && !done && !(info.answered && !info.can_edit) && (
                <form onSubmit={send}>
                    <h1 className="font-serif text-3xl text-[#002B5C] text-center">How are we doing, {info.first_name}?</h1>
                    <p className="mt-3 text-center text-[#4B5563]">Your overall experience with Oakbridge — the books, the website, delivery, anything.</p>
                    <div className="mt-8 flex justify-center gap-2" role="radiogroup" aria-label="Your rating" onMouseLeave={() => setHover(0)}>
                        {[1, 2, 3, 4, 5].map((n) => (
                            <button key={n} type="button" role="radio" aria-checked={rating === n} aria-label={`${n} star${n === 1 ? "" : "s"} — ${LABELS[n]}`}
                                data-testid={`feedback-star-${n}`}
                                onClick={() => { setRating(n); setNeed(""); }} onMouseEnter={() => setHover(n)}
                                className="p-1.5">
                                <Star size={38} strokeWidth={1.5} className={n <= shown ? "fill-[#F59E0B] text-[#F59E0B]" : "text-[#D1D5DB]"} aria-hidden="true" />
                            </button>
                        ))}
                    </div>
                    <div className="mt-1 text-center text-sm h-5 text-[#002B5C]">{shown ? LABELS[shown] : ""}</div>
                    {need && <p className="mt-1 text-center text-sm text-[#CC0033]">{need}</p>}
                    <label className="block mt-6 text-sm text-[#374151]" htmlFor="fb-comment">Anything you'd like to tell us? <span className="text-[#6B7280]">(optional)</span></label>
                    <textarea id="fb-comment" value={comment} onChange={(e) => setComment(e.target.value)} maxLength={2000} rows={5}
                        data-testid="feedback-comment"
                        placeholder="What did you like? What could be better?"
                        className="mt-2 w-full border border-[#E5E7EB] bg-white px-3 py-2 text-sm outline-none focus:border-[#002B5C]" />
                    {rating >= 4 && comment.trim() && (
                        <label className="mt-4 flex items-start gap-2 text-sm text-[#374151]">
                            <input type="checkbox" checked={publishOk} onChange={(e) => setPublishOk(e.target.checked)} className="mt-1"
                                data-testid="feedback-publish-ok" />
                            <span>You may show my comment and first name (with my surname's initial) on the Oakbridge website.</span>
                        </label>
                    )}
                    <button type="submit" disabled={busy} data-testid="feedback-send"
                        className="mt-6 w-full bg-[#002B5C] text-white px-6 py-3 text-sm font-medium disabled:opacity-50">
                        {busy ? "Sending…" : info.answered ? "Update my feedback" : "Send feedback"}
                    </button>
                    <p className="mt-4 text-center text-xs text-[#6B7280]">
                        {rating >= 4 && comment.trim() && publishOk
                            ? "Our team reads every answer. We may show your comment on our website; you can change your mind here for 30 days."
                            : "This goes to our team only — it isn't published."}
                    </p>
                </form>
            )}
        </div>
    );
}
