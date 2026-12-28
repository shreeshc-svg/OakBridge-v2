import React, { useEffect } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, CalendarDays } from "lucide-react";
import { api, formatINR } from "../../lib/api";
import { useBootState } from "../../lib/boot";
import { longDay, shortDay } from "../../lib/workshopDay";

/**
 * The Academy workshop that is on sale, shown elsewhere on the site: Events,
 * What We Do, the homepage card, DPDP books and searches about data protection.
 * Until 28 Dec 2026 only /academy knew about it, while the homepage called
 * training "Coming Soon".
 *
 * Everything comes from the live workshop, so the price moves with the seat type
 * and it all disappears by itself when bookings close.
 *
 * `key`-ed boot state (lib/boot.js): the build saves what it saw into the page,
 * the first render matches it, and the fetch below then corrects it. So nothing
 * jumps in late. Only the few fields shown are kept, not the whole workshop.
 */
export function useWorkshop(name) {
    const [ws, setWs] = useBootState(`${name}:workshop`, null);
    useEffect(() => {
        let on = true;
        api.get("/workshops/current").then((r) => {
            const w = r.data?.workshop;
            if (on) setWs(w && w.state === "open" && w.tier ? { title: w.title, date: w.date, time: w.time_text || "", venue: w.venue || "", price: w.tier.price } : null);
        }).catch(() => { /* keep what the page has */ });
        return () => { on = false; };
    }, [setWs]);
    return ws;
}

/** Is this about data protection? (a book's title and subject, or a search) */
export const aboutDpdp = (text) => /\bdpdp|data protection|data privacy|\bprivacy\b/i.test(text || "");
/** Would someone typing this be looking for the workshop? */
export const wantsWorkshop = (text) => aboutDpdp(text) || /\bworkshops?\b|\btraining\b|\bacademy\b|\bcertificat/i.test(text || "");

/** `soft` = a slim card inside a page; otherwise a full-width band. */
export default function WorkshopCallout({ name, soft = false, className = "" }) {
    const ws = useWorkshop(name);
    if (!ws) return null;
    const facts = [longDay(ws.date), ws.time, ws.venue].filter(Boolean).join(" · ");
    return (
        <aside aria-label="Academy workshop" data-testid="workshop-callout"
            className={`flex flex-wrap items-center gap-x-6 gap-y-3 border-l-4 border-[#F59E0B] ${soft ? "bg-[#EEECFB] text-[#2A2163] px-4 py-3.5" : "bg-[#2A2163] text-white px-5 md:px-8 py-5 md:py-6"} ${className}`}>
            <div className="flex-1 min-w-[220px]">
                <div className={`text-xs font-bold uppercase tracking-[0.12em] ${soft ? "text-[#3B2F86]" : "text-[#FCD34D]"}`}>Live workshop · seats open</div>
                <div className={`font-serif leading-tight mt-0.5 ${soft ? "text-lg" : "text-xl md:text-2xl"}`}>{ws.title}</div>
                {facts && <div className={`text-sm mt-1 flex gap-1.5 ${soft ? "text-[#4B5563]" : "text-[#E5E2FA]"}`}><CalendarDays size={15} className="mt-0.5 shrink-0" aria-hidden="true" /><span>{facts}</span></div>}
            </div>
            <Link to="/academy" className="inline-flex items-center gap-2 bg-[#F59E0B] text-[#2A2163] font-semibold text-sm px-4 py-3 hover:bg-[#FBB540]">
                Book my seat · {formatINR(ws.price)} <ArrowRight size={15} aria-hidden="true" />
            </Link>
        </aside>
    );
}

/** The small badge on the "Training" card: "Book for 5 Feb". Nothing while no workshop is on sale. */
export function WorkshopBadge({ name, className = "" }) {
    const ws = useWorkshop(name);
    if (!ws) return null;
    return (
        <span data-testid="workshop-badge" className={`inline-flex items-center gap-1.5 bg-[#15803D] text-white font-mono uppercase tracking-widest text-[10px] px-2 py-1 ${className}`}>
            <span className="w-1.5 h-1.5 bg-white rounded-full" /> Book for {shortDay(ws.date)}
        </span>
    );
}
