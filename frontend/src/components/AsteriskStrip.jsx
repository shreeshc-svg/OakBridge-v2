import React from "react";
import { ArrowRight, Package, Search, Clock } from "lucide-react";
import Aster from "./Aster";
import { openAsterisk } from "./AskAsterisk";
import CONTENT_DEFAULTS from "../lib/contentDefaults";

/*
 * Homepage "Meet Asterisk" strip (Dec 2026) — under the hero, so the first
 * screen says Oakbridge is AI-enabled. Navy band in the site's own palette
 * (navy, amber, serif heading, mono overline). Hide or move it in
 * Admin → Pages (section "home.asterisk").
 *
 * Every line here must be true: Asterisk is an AI agent we built in-house (the
 * language model under it is an outside provider's — never "our own model");
 * it shows order status and the courier tracking number, not a live map.
 * The chips double as one-tap questions. The three lines of text can be changed
 * in Admin → Pages → Homepage.
 */
const ASKS = [
    [Package, "Where's my order?", "Where is my order?"],
    [Search, "Find me a book", "Help me find the right book"],
    [Clock, "Shipping & returns", "What are your shipping charges and return policy?"],
];

export default function AsteriskStrip({ site = {} }) {
    const t = (k) => site[k] || CONTENT_DEFAULTS[k];
    return (
        <section className="bg-[#002B5C] text-white px-6 md:px-12 lg:px-16 2xl:px-24 3xl:px-40 py-7 md:py-8" data-testid="home-asterisk">
            <div className="flex flex-col md:flex-row md:items-center gap-5 md:gap-8">
                <div className="flex items-center gap-4 flex-1 min-w-0">
                    <span className="flex-none w-14 h-14 rounded-full bg-[#F59E0B] ring-[3px] ring-white/20 flex items-center justify-center">
                        <Aster size={38} />
                    </span>
                    <div className="min-w-0">
                        <div className="font-mono text-[10px] uppercase tracking-[0.2em] text-[#F59E0B]">{t("home_asterisk_overline")}</div>
                        <h2 className="font-serif text-2xl md:text-3xl leading-tight mt-1">{t("home_asterisk_title")}</h2>
                        <p className="text-sm text-[#C7D2FE] mt-1">{t("home_asterisk_text")}</p>
                    </div>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                    {ASKS.map(([Icon, l, q]) => (
                        <button key={l} type="button" onClick={() => openAsterisk(q, "home-strip")}
                            className="inline-flex items-center gap-1.5 border border-white/30 rounded-full px-3 py-1.5 text-xs text-white/90 hover:border-[#F59E0B] hover:text-white">
                            <Icon size={13} className="text-[#F59E0B]" aria-hidden="true" />{l}
                        </button>
                    ))}
                    <button type="button" onClick={() => openAsterisk(undefined, "home-strip")} data-testid="home-asterisk-open"
                        className="inline-flex items-center gap-1.5 rounded-full bg-[#F59E0B] text-[#002B5C] px-4 py-2 text-sm font-medium hover:bg-[#E08E00]">
                        Ask Asterisk <ArrowRight size={14} aria-hidden="true" />
                    </button>
                </div>
            </div>
        </section>
    );
}
