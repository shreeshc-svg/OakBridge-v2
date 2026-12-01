import React, { useEffect } from "react";
import { Download, FileText } from "lucide-react";
import Seo from "../components/Seo";
import { API, api, mediaUrl } from "../lib/api";
import { useBootState } from "../lib/boot";

/*
 * /catalogues — downloadable PDF catalogues (Dec 2026; backend/catalogues.py).
 * Like Taxmann's and SAGE's catalogue pages: one tile per catalogue, page-1
 * thumbnail, Download. No form in front of the download. Prerendered (boot
 * state, so no hydration mismatch).
 */
const mb = (n) => (n ? `${(n / 1048576).toFixed(n > 10485760 ? 0 : 1)} MB` : "");

export default function Catalogues() {
    const [rows, setRows] = useBootState("catalogues:list", null);
    useEffect(() => { api.get("/catalogues").then((r) => setRows(r.data || [])).catch(() => setRows((v) => v || [])); }, [setRows]);
    return (
        <div className="px-6 md:px-12 lg:px-16 2xl:px-24 3xl:px-40 py-10 md:py-16" data-testid="catalogues-page">
            <Seo title="Catalogues — Download our book catalogues (PDF)" description="Download Oakbridge's Law & Tax, Academic and Business & General Reading catalogues — every title with its MRP, for libraries, institutions and readers." path="/catalogues" />
            <div className="overline">Catalogues</div>
            <h1 className="font-serif text-3xl md:text-5xl text-[#002B5C] mt-2">Download our catalogues</h1>
            <p className="text-[#4B5563] mt-4 max-w-2xl">Every title with its price, by subject — for libraries, institutions, bookshops and readers. To order in bulk, call the numbers on the last page or write to info@oakbridge.in.</p>
            {!rows ? <p className="mt-10 text-sm text-[#4B5563]">Loading…</p> : !rows.length ? (
                <p className="mt-10 text-sm text-[#4B5563]">Our catalogues are being updated — please check back soon.</p>
            ) : (
                <div className="mt-10 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-6 max-w-6xl">
                    {rows.map((c) => (
                        <div key={c.slug} className="border border-[#E5E7EB] flex flex-col" data-testid={`catalogue-${c.slug}`}>
                            <div className="bg-[#F5F7FA] aspect-[1/1.2] overflow-hidden flex items-center justify-center">
                                {c.thumb ? <img src={mediaUrl(c.thumb)} alt={`${c.title} catalogue — first page`} className="w-full h-full object-contain" loading="lazy" />
                                    : <FileText size={40} strokeWidth={1} className="text-[#9CA3AF]" />}
                            </div>
                            <div className="p-5 flex-1 flex flex-col">
                                <div className="font-mono text-[10px] uppercase tracking-[0.18em] text-[#6B7280]">{c.kind_label}</div>
                                <div className="font-serif text-2xl text-[#002B5C] mt-1 leading-tight">{c.title}{c.year ? ` ${c.year}` : ""}</div>
                                {c.subtitle && <div className="text-sm text-[#4B5563]">{c.subtitle}</div>}
                                <div className="font-mono text-xs text-[#6B7280] mt-2">{[c.books ? `${c.books} books` : "", c.pages ? `${c.pages} pages` : "", mb(c.size)].filter(Boolean).join(" · ")}</div>
                                <a href={`${API}/catalogues/${encodeURIComponent(c.slug)}/download`} target="_blank" rel="noopener noreferrer"
                                    className="mt-auto pt-5 inline-flex items-center gap-2 self-start bg-[#002B5C] text-white text-sm px-4 py-2.5 hover:bg-[#CC0033] transition-colors">
                                    <Download size={15} strokeWidth={1.5} /> Download PDF
                                </a>
                            </div>
                        </div>
                    ))}
                </div>
            )}
        </div>
    );
}
