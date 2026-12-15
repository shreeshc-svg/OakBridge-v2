import React, { useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { Star } from "lucide-react";
import NoIndex from "../components/NoIndex";
import { api, formatApiError } from "../lib/api";

/**
 * /feedback/:rid?t=<signature> — the link in the "How are we doing?" email
 * (backend/customer_feedback.py). No sign-in: the signature proves the link
 * came from our email. Opening the page records nothing (mail scanners open
 * every link); only pressing a button does. The answer can be changed for 30
 * days, then the link just says thanks.
 *
 * "May we share your words on our website?" (Dec 2026) is a required choice
 * for 4–5★ with a comment — a tick box under the comment was easy to miss, so
 * nobody's words were shareable. Nothing is pre-selected. The same question
 * on its own (?ask=share) is the page behind the permission email.
 */
const LABELS = { 1: "Poor", 2: "Not great", 3: "Okay", 4: "Good", 5: "Excellent" };

/*
 * Store policy from 15 Dec 2026: 4–5★ comments are shared ANONYMOUSLY by
 * default ("Verified reader"), and the customer is asked whether they'd like
 * to be mentioned by name. "Keep it private" stays one tap away. In the
 * permission email's page (?ask=share) nothing is pre-selected: those
 * customers were told their feedback wouldn't be published.
 */
function ShareChoice({ value, onChange, shortName }) {
    const opts = [
        ["anonymous", "Share it anonymously, as “Verified reader”"],
        ["named", `Share it and mention me as “${shortName}”`],
        ["private", "Keep it private"],
    ];
    return (
        <fieldset className="mt-6" data-testid="feedback-share">
            <legend className="text-sm font-medium text-[#002B5C]">Sharing your words on our website</legend>
            <p className="text-xs text-[#6B7280] mt-0.5">Kind words help other readers choose. We show them anonymously unless you'd like to be mentioned.</p>
            <div className="mt-2 space-y-2">
                {opts.map(([k, l]) => (
                    <label key={k} className={`flex items-center gap-3 border px-3 py-2.5 text-sm cursor-pointer ${value === k ? "border-[#002B5C] bg-[#F5F7FA] text-[#002B5C]" : "border-[#E5E7EB] text-[#374151]"}`}>
                        <input type="radio" name="share" value={k} checked={value === k} onChange={() => onChange(k)} data-testid={`feedback-share-${k}`} />
                        {l}
                    </label>
                ))}
            </div>
        </fieldset>
    );
}

export default function Feedback() {
    const { rid } = useParams();
    const [p] = useSearchParams();
    const t = p.get("t") || "";
    const askShare = p.get("ask") === "share";
    const [info, setInfo] = useState(null);
    const [err, setErr] = useState("");
    const [rating, setRating] = useState(0);
    const [hover, setHover] = useState(0);
    const [comment, setComment] = useState("");
    const [share, setShare] = useState(null);
    const [busy, setBusy] = useState(false);
    const [done, setDone] = useState("");   // "" | "answer" | "share"
    const [need, setNeed] = useState("");

    useEffect(() => {
        if (!rid || !t) { setErr("This feedback link is incomplete."); return; }
        api.get(`/feedback/${encodeURIComponent(rid)}`, { params: { t } })
            .then((r) => {
                setInfo(r.data);
                setRating(r.data.rating || Number(p.get("r")) || 0);
                setComment(r.data.comment || "");
                // New answers: anonymous pre-selected (policy above). The
                // permission page (?ask=share) starts with nothing chosen.
                setShare(r.data.share || (p.get("ask") === "share" ? null : "anonymous"));
            })
            .catch((e) => setErr(formatApiError(e)));
    }, [rid, t, p]);

    const mustChoose = rating >= 4 && !!comment.trim();

    const send = async (e) => {
        e.preventDefault();
        if (!rating) { setNeed("Pick 1 to 5 stars first."); return; }
        if (mustChoose && !share) { setNeed("Please choose whether we may share your words."); return; }
        setBusy(true);
        try {
            await api.post(`/feedback/${encodeURIComponent(rid)}`, { t, rating, comment, share: mustChoose ? share : "private" });
            setDone("answer");
        } catch (e2) {
            setErr(formatApiError(e2));
        } finally {
            setBusy(false);
        }
    };

    const sendShare = async (e) => {
        e.preventDefault();
        if (!share) { setNeed("Please choose one."); return; }
        setBusy(true);
        try {
            await api.post(`/feedback/${encodeURIComponent(rid)}/share`, { t, share });
            setDone("share");
        } catch (e2) {
            setErr(formatApiError(e2));
        } finally {
            setBusy(false);
        }
    };

    const shown = hover || rating;
    const shareMode = askShare && info && info.answered && (info.rating || 0) >= 4 && (info.comment || "").trim();
    const locked = info && info.answered && !info.can_edit;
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

            {!err && info && done && (
                <div className="text-center" data-testid="feedback-thanks">
                    <h1 className="font-serif text-3xl text-[#002B5C]">Thank you, {info.first_name}.</h1>
                    <p className="mt-4 text-[#4B5563]">
                        {done === "share" && share !== "private"
                            ? "Thank you for letting us share your words. Our team will add them to the website shortly."
                            : done === "share"
                                ? "Understood — your feedback stays with our team only."
                                : "Your feedback has gone straight to our team. It helps us choose what to publish and how to serve you better."}
                    </p>
                    <Link to="/books" className="mt-8 inline-block bg-[#002B5C] text-white px-6 py-3 text-sm font-medium">Browse the bookstore</Link>
                </div>
            )}

            {/* Permission email: the sharing question on its own, with their words. */}
            {!err && info && !done && shareMode && (
                <form onSubmit={sendShare}>
                    <h1 className="font-serif text-3xl text-[#002B5C] text-center">May we share your words, {info.first_name}?</h1>
                    <blockquote className="mt-6 border-l-2 border-[#F59E0B] pl-4 text-[#374151] whitespace-pre-line">{info.comment}</blockquote>
                    <ShareChoice value={share} onChange={(v) => { setShare(v); setNeed(""); }} shortName={info.short_name} />
                    {need && <p className="mt-2 text-sm text-[#CC0033]">{need}</p>}
                    <button type="submit" disabled={busy} data-testid="feedback-share-send"
                        className="mt-6 w-full bg-[#002B5C] text-white px-6 py-3 text-sm font-medium disabled:opacity-50">
                        {busy ? "Saving…" : "Save my choice"}
                    </button>
                    <p className="mt-4 text-center text-xs text-[#6B7280]">You can change your mind later from this same link.</p>
                </form>
            )}

            {!err && info && !done && !shareMode && locked && (
                <div className="text-center">
                    <h1 className="font-serif text-3xl text-[#002B5C]">Thank you, {info.first_name}.</h1>
                    <p className="mt-4 text-[#4B5563]">Your feedback has gone straight to our team.</p>
                </div>
            )}

            {!err && info && !done && !shareMode && !locked && (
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
                    <label className="block mt-6 text-sm text-[#374151]" htmlFor="fb-comment">Anything you'd like to tell us? <span className="text-[#6B7280]">(optional)</span></label>
                    <textarea id="fb-comment" value={comment} onChange={(e) => setComment(e.target.value)} maxLength={2000} rows={5}
                        data-testid="feedback-comment"
                        placeholder="What did you like? What could be better?"
                        className="mt-2 w-full border border-[#E5E7EB] bg-white px-3 py-2 text-sm outline-none focus:border-[#002B5C]" />
                    {mustChoose && <ShareChoice value={share} onChange={(v) => { setShare(v); setNeed(""); }} shortName={info.short_name} />}
                    {need && <p className="mt-3 text-center text-sm text-[#CC0033]">{need}</p>}
                    <button type="submit" disabled={busy} data-testid="feedback-send"
                        className="mt-6 w-full bg-[#002B5C] text-white px-6 py-3 text-sm font-medium disabled:opacity-50">
                        {busy ? "Sending…" : info.answered ? "Update my feedback" : "Send feedback"}
                    </button>
                    <p className="mt-4 text-center text-xs text-[#6B7280]">
                        {mustChoose && share && share !== "private"
                            ? `Our team reads every answer and checks it before anything goes on the website${share === "anonymous" ? " — without your name" : ""}. You can change your mind here for 30 days.`
                            : "This goes to our team only — it isn't published."}
                    </p>
                </form>
            )}
        </div>
    );
}
