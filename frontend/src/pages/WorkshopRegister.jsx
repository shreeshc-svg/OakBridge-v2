import React, { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import Seo from "../components/Seo";
import RegisterModal from "../components/academy/RegisterModal";
import { api } from "../lib/api";

/*
 * /academy/register — the workshop registration form as a full page (Dec 2026):
 * one link to share ("register here"), works on its own without opening the
 * Academy page first — so it starts with the event itself (date, venue, what you
 * get, price) before the first fields. Same form, rules and booking API as the pop-up
 * (RegisterModal, asPage). ?seats=3 starts with 3 attendees; tracking tags
 * (utm_*) are simply left in the address.
 */
export default function WorkshopRegister() {
    const navigate = useNavigate();
    const [sp] = useSearchParams();
    const [ws, setWs] = useState(undefined);   // undefined = loading, null = nothing open
    const want = Math.min(Math.max(parseInt(sp.get("seats") || "0", 10) || 0, 0), 10);

    useEffect(() => {
        api.get("/workshops/current").then((r) => setWs(r.data?.workshop || null)).catch(() => setWs(null));
    }, []);

    if (ws === undefined) return <div className="px-6 py-32 text-center text-[#4B5563]"><Seo title="Register — Oakbridge Academy" path="/academy/register" />Loading the registration form…</div>;
    const open = ws && ws.tier && ws.state === "open";
    if (!open) {
        return (
            <div className="px-6 py-28 text-center" style={{ background: "#FBF8F1" }}>
                <Seo title="Register — Oakbridge Academy" path="/academy/register" />
                <h1 className="font-serif text-3xl text-[#2A2163] mb-3">{ws?.state === "sold_out" ? "This workshop is full" : "Registration isn't open right now"}</h1>
                <p className="text-[#4B5563] mb-6">{ws?.title ? `${ws.title} — ` : ""}see the Academy page for what's coming next.</p>
                <Link to="/academy" className="inline-block bg-[#2A2163] text-white px-5 py-3 font-semibold">Go to Oakbridge Academy</Link>
            </div>
        );
    }
    return (
        <>
            <Seo title={`Register — ${ws.title}`} description={ws.lead} path="/academy/register" />
            <RegisterModal ws={ws} open asPage want={want} onClose={() => navigate("/academy")} />
        </>
    );
}
