import React from "react";
import { TextSlotRow } from "./ContentEditors";
import { MAX_SHOWS, ticketDefaults } from "../../lib/workshopTicket";

/* Admin → Pages → Homepage → Workshop ticket (components/academy/WorkshopTicket.jsx).
   The date, price, place and faculty come from Admin → Academy workshops. */
const D = ticketDefaults({ title: "DPDP" });
const ROWS = [
    ["line1", "Headline, first line"], ["line2", "Headline, second line"], ["body", "Paragraph under the headline", true], ["includes", "On the ticket: what is included"],
    ["deadline", "Deadline date, as 2027-05-13"], ["deadline_text", "Words under the deadline"], ["step_text", "Words under the workshop date"], ["gap_text", "Between the two dates ({days} becomes the number)"],
];
export default function TicketSettings({ site, saveSite }) {
    const pick = (key, now, opts) => (
        <div className="flex flex-wrap gap-4">{opts.map(([v, l]) => (
            <label key={v} className="flex items-center gap-2 text-sm cursor-pointer"><input type="radio" name={key} checked={now === v} onChange={() => saveSite(key, v)} data-testid={`${key}-${v}`} />{l}</label>
        ))}</div>
    );
    return (
        <div className="border border-[#E5E7EB] bg-[#F5F7FA] p-4 mt-4" data-testid="ticket-settings">
            <div className="font-serif text-lg text-[#002B5C]">Workshop ticket</div>
            <p className="text-[11px] text-[#4B5563] mt-0.5 max-w-2xl">Shown only while a workshop is on sale: a section under Asterisk, the pop-up on the homepage and a small tab on the shop pages. Its date, price, place and faculty come from Academy workshops. To switch the section off or move it, use its row in the list.</p>
            <div className="mt-3 space-y-3 text-sm">
                <div><div className="text-[#4B5563] mb-1">When the promotional pop-up (top of Homepage) is on, show</div>{pick("home_popup_style", String(site.home_popup_style || "ticket").toLowerCase() === "picture" ? "picture" : "ticket", [["ticket", "The ticket"], ["picture", "Its picture"]])}</div>
                <div><div className="text-[#4B5563] mb-1">Small tab at the edge of the screen</div>{pick("home_ticket_tab", String(site.home_ticket_tab || "on").toLowerCase() === "off" ? "off" : "on", [["on", "On"], ["off", "Off"]])}</div>
                <TextSlotRow label="Most times one person sees the ticket pop-up (never more than once a day)" value={site.home_ticket_max} defaultValue={String(MAX_SHOWS)} onSave={(v) => saveSite("home_ticket_max", v)} />
                <p className="text-[11px] text-[#4B5563]">Words, with the DPDP workshop&apos;s wording as the default. Type - to hide a line. Ask your legal team to confirm the deadline date.</p>
                {ROWS.map(([k, l, multi]) => <TextSlotRow key={k} label={l} value={site[`home_ticket_${k}`]} defaultValue={D[k]} multiline={multi} onSave={(v) => saveSite(`home_ticket_${k}`, v)} />)}
            </div>
        </div>
    );
}
