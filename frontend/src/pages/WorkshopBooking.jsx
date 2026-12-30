import React, { useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import NoIndex from "../components/NoIndex";
import { api, formatApiError, formatINR } from "../lib/api";
import { readTicket, ticketId, writeTicket } from "../lib/workshopTicket";

/*
 * /academy/booking/:id?t=… — the "You're booked" ticket after paying for an
 * Academy workshop (backend/workshops.py booking_view; the token is an HMAC of
 * the booking id, so the link works without an account and can't be guessed).
 *
 * Right after the Razorpay popup the booking can still be "pending" for a few
 * seconds if the browser confirmation failed and the webhook hasn't landed —
 * so a pending booking is re-checked a few times before saying so.
 */
const fmtDate = (d) => { try { return new Date(`${d}T00:00:00+05:30`).toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "long", year: "numeric", timeZone: "Asia/Kolkata" }); } catch { return d; } };

export default function WorkshopBooking() {
    const { id } = useParams();
    const [sp] = useSearchParams();
    const t = sp.get("t") || "";
    const [b, setB] = useState(null);
    const [err, setErr] = useState("");

    useEffect(() => {
        let tries = 0;
        let timer;
        const load = () => api.get(`/workshops/booking/${id}`, { params: { t } }).then((r) => {
            setB(r.data);
            // They have their seat: no more ticket pop-up or tab in this browser.
            if (r.data.status === "paid") writeTicket(window.localStorage, { ...readTicket(window.localStorage, ticketId(r.data.workshop)), booked: true });
            if (r.data.status === "pending" && tries++ < 8) timer = setTimeout(load, 3000);
        }).catch((e) => setErr(formatApiError(e)));
        load();
        return () => clearTimeout(timer);
    }, [id, t]);

    if (err) return <div className="px-6 py-32 text-center text-[#4B5563]"><NoIndex title="Workshop booking" />{err}</div>;
    if (!b) return <div className="px-6 py-32 text-center text-[#4B5563]"><NoIndex title="Workshop booking" />Loading your booking…</div>;
    const paid = b.status === "paid";
    const w = b.workshop;

    return (
        <div className="bg-[#FBF8F1] px-5 py-12 md:py-16" data-testid="workshop-booking">
            <NoIndex title="Workshop booking" />
            <div className="max-w-[860px] mx-auto">
                <div className="text-[11px] tracking-[0.2em] uppercase text-[#B45309]">Oakbridge Academy</div>
                <h1 className="font-serif text-[34px] text-[#002B5C] mt-2 mb-6">
                    {paid ? "You're booked! 🎉" : b.status === "pending" ? "Confirming your payment…" : "This booking isn't paid"}
                </h1>
                {!paid && (
                    <p className="text-[#4B5563] mb-6">
                        {b.status === "pending"
                            ? "If money has left your account, your booking will be confirmed by email within a few minutes — no need to pay again."
                            : <>Your seats were released. <Link to="/academy#register" className="underline text-[#002B5C]">Book again</Link>.</>}
                    </p>
                )}
                <div className="grid md:grid-cols-[1fr_1.2fr] bg-white border border-[#E5E7EB]">
                    <div className="bg-[#2A2163] text-white p-6">
                        <img src="/academy-logo.svg" alt="Oakbridge Academy" className="h-14 w-14 bg-white rounded p-1 mb-3" />
                        <div className="text-[11px] tracking-[0.2em] uppercase text-[#D9D5F8]">Booking {b.number}</div>
                        <div className="font-serif text-2xl my-2.5">{w.title}</div>
                        <div>{fmtDate(w.date)}{w.time_text ? ` · ${w.time_text}` : ""}</div>
                        {w.venue && <div className="mt-1">{w.venue}</div>}
                        <div className="mt-5 text-[13px] text-[#C7D2FE]">{b.seats} seat{b.seats === 1 ? "" : "s"} · {b.tier} · {paid ? "Paid" : "Total"} {formatINR(b.total)}{paid ? " · GST invoice emailed" : ""}</div>
                    </div>
                    <div className="p-6">
                        {b.attendees.map((a, i) => (
                            <div key={i} className={i ? "border-t border-[#E5E7EB] mt-4 pt-4" : ""}>
                                <b className="text-[#002B5C]">{a.name}</b>
                                {a.books.length > 0 && <div className="text-[13px] text-[#4B5563] mt-1">Collect at the workshop: {a.books.join(" · ")}</div>}
                                {paid && Object.keys(a.codes).length > 0 && (
                                    <div className="text-[13px] mt-2">eBook codes (also emailed to {a.name.split(" ")[0]}):<br />
                                        {Object.entries(a.codes).map(([k, c]) => (
                                            <span key={k} className="inline-block font-mono bg-[#F5F7FA] border border-dashed border-[#002B5C] px-2.5 py-1 mt-1 mr-1.5 text-[#002B5C]">{c || "code to follow by email"}{a.links?.[k] && <a className="ml-2 underline font-sans" href={a.links[k]} target="_blank" rel="noreferrer">Get the eBook</a>}</span>
                                        ))}
                                        {Object.keys(a.links || {}).length > 0 && <div className="text-xs text-[#4B5563] mt-1">Sign in to the eReader with the email address given for {a.name.split(" ")[0]} in this booking. The code only works for it.</div>}
                                    </div>
                                )}
                            </div>
                        ))}
                        {paid && b.whatsapp !== false && <div className="mt-4 text-xs text-[#15803D]">✓ We'll add {b.attendees.length > 1 ? "everyone" : "you"} to the 30-day WhatsApp expert support group.</div>}
                    </div>
                </div>
                <p className="text-xs text-[#4B5563] mt-4">Questions? Write to info@oakbridge.in with your booking number.</p>
            </div>
        </div>
    );
}
