import React from "react";
import { Link } from "react-router-dom";
import { ArrowUpRight } from "lucide-react";
import { mediaUrl } from "../lib/api";
import { safeLink } from "../lib/homeCards";

/* A section the team added in Admin → Pages → Homepage → Add a section. */
const PAD = "px-6 md:px-12 lg:px-16 2xl:px-24 3xl:px-40";
const BG = { white: "bg-white", grey: "bg-[#F5F7FA]", cream: "bg-[#FBF8F1]", navy: "bg-[#002B5C]" };

function Go({ to, label, dark }) {
    const url = safeLink(to);
    if (!url || !label) return null;
    const cls = `mt-7 inline-flex items-center gap-2 px-6 py-3.5 text-sm font-medium transition-colors ${dark ? "bg-[#F59E0B] text-[#002B5C] hover:bg-[#FBB540]" : "bg-[#002B5C] text-white hover:bg-[#CC0033]"}`;
    const inside = <>{label} <ArrowUpRight size={16} strokeWidth={1.5} aria-hidden="true" /></>;
    return url.startsWith("/") ? <Link to={url} className={cls}>{inside}</Link> : <a href={url} target="_blank" rel="noopener noreferrer" className={cls}>{inside}</a>;
}

export default function HomeCustomSection({ s, rich }) {
    const img = s.image ? mediaUrl(s.image) || s.image : "";
    const cover = s.layout === "cover" && img;
    const dark = cover || s.background === "navy";
    const centre = s.layout === "centre" || (!img && s.layout !== "cover");
    const words = (
        <div className={centre ? "max-w-3xl mx-auto text-center" : cover ? "max-w-2xl" : ""}>
            {s.overline && <div className={`text-sm font-semibold mb-3 ${dark ? "text-[#FCD34D]" : "text-[#CC0033]"}`}>{s.overline}</div>}
            {s.heading && <h2 className={`font-serif text-3xl md:text-5xl leading-tight whitespace-pre-line ${dark ? "text-white" : "text-[#002B5C]"}`}>{dark ? s.heading.replace(/\*/g, "") : rich(s.heading)}</h2>}
            {s.text && <p className={`mt-4 text-base md:text-lg leading-relaxed whitespace-pre-line ${dark ? "text-white/85" : "text-[#4B5563]"}`}>{s.text}</p>}
            <Go to={s.button_link} label={s.button_label} dark={dark} />
        </div>
    );
    const tid = `home-custom-${s.id}`;
    if (cover) {
        return (
            <section data-testid={tid} className={`relative overflow-hidden ${PAD} py-16 md:py-28 bg-[#002B5C]`}>
                <img src={img} alt={s.image_alt || ""} loading="lazy" className="absolute inset-0 w-full h-full object-cover" />
                <div className="absolute inset-0 bg-gradient-to-r from-[#002B5C]/95 via-[#002B5C]/75 to-[#002B5C]/30" aria-hidden="true" />
                <div className="relative">{words}</div>
            </section>
        );
    }
    return (
        <section data-testid={tid} className={`${BG[s.background] || BG.white} ${PAD} py-12 md:py-20 border-b border-[#002B5C]/10`}>
            {centre ? words : (
                <div className="grid lg:grid-cols-2 gap-8 lg:gap-16 items-center">
                    <div className={s.layout === "left" ? "lg:order-2" : ""}>{words}</div>
                    <img src={img} alt={s.image_alt || ""} loading="lazy" className="w-full max-h-[420px] object-cover aspect-[3/2]" />
                </div>
            )}
        </section>
    );
}
