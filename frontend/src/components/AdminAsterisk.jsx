import React, { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Send, X } from "lucide-react";
import { api, formatApiError } from "../lib/api";
import AsteriskCampaign from "./admin/AsteriskCampaign";

/*
 * Asterisk for Admin (Dec 2026; backend/admin_assistant.py). Super admins only.
 *
 * Ask in plain words — "orders from Suresh Sharma", "unpaid orders this week",
 * "stock of Court Jester", "today's sales", "what's late in OOS". Read-only:
 * it finds and shows; changes are made from the Open links. One exception:
 * "create a campaign" sets up a DRAFT campaign (AsteriskCampaign.jsx) — it never
 * sends. Nothing else is saved:
 * the conversation lives in this panel until you close the tab.
 *
 * The cards and tables below each answer come straight from the database
 * (the AI only chose which search to run), so every number is the real one.
 */
const IDEAS = ["Create a campaign", "Unpaid orders this week", "Orders not shipped yet", "Today's sales", "Low stock", "What's late in OOS"];
const inr = (v) => `₹${Math.round(Number(v) || 0).toLocaleString("en-IN")}`;
const day = (s) => (s ? new Date(s).toLocaleDateString("en-IN", { day: "numeric", month: "short" }) : "—");
const tone = (s) => ({ paid: "text-[#166534]", failed: "text-[#A61B1B]", pending: "text-[#8A5A00]" }[s] || "text-[#4B5563]");

function Orders({ rows }) {
    return (
        <ul className="divide-y divide-[#E5E7EB] border border-[#E5E7EB] bg-white">
            {rows.map((o) => (
                <li key={o.id} className="p-2.5 text-xs">
                    <div className="flex justify-between gap-2">
                        <Link to={`/admin/orders?q=${encodeURIComponent(o.order_number)}`} className="font-mono text-[#002B5C] underline">{o.order_number}</Link>
                        <span className="font-medium">{inr(o.total)}</span>
                    </div>
                    <div className="text-[#374151] mt-0.5">{o.full_name} · {day(o.created_at)} · {o.status} · <span className={tone(o.payment_status)}>{o.payment_status === "pending" ? "unpaid" : o.payment_status}</span>
                        {o.tracking_id && ` · ${o.courier || ""} ${o.tracking_id}`}</div>
                    <div className="text-[#6B7280] truncate">{o.items.map((i) => `${i.qty}× ${i.title}`).join(", ")}</div>
                </li>
            ))}
        </ul>
    );
}

function Result({ r }) {
    if (!r) return null;
    // "Create a campaign …" (assistant_campaign.py): the steps run inside the answer.
    if (r.kind === "campaign_start") return <AsteriskCampaign topic={r.topic} />;
    if (r.kind === "orders") return r.rows.length ? <Orders rows={r.rows} /> : null;
    if (r.kind === "order" && r.order) {
        const o = r.order;
        return (
            <div className="border border-[#E5E7EB] bg-white p-3 text-xs space-y-1">
                <div className="flex justify-between"><span className="font-mono">{o.order_number}</span><span className="font-medium">{inr(o.total)}</span></div>
                <div>{o.full_name} · {o.email} · {o.phone}</div>
                <div className="text-[#4B5563]">{[o.address_line1, o.address_line2, o.city, o.state, o.pincode].filter(Boolean).join(", ")}</div>
                {o.deliver_elsewhere && <div className="text-[#4B5563]">Deliver to {o.delivery_name}, {o.delivery_city}</div>}
                <div>Placed {day(o.created_at)} · {o.status} · <span className={tone(o.payment_status)}>{o.payment_status}</span>{o.coupon_code && ` · coupon ${o.coupon_code}`}</div>
                {o.tracking_id && <div>{o.courier} AWB {o.tracking_id}</div>}
                <ul className="list-disc pl-4">{o.items.map((i) => <li key={i.title}>{i.qty}× {i.title}{i.price != null && ` — ${inr(i.price)}`}</li>)}</ul>
                <Link to={`/admin/orders?q=${encodeURIComponent(o.order_number)}`} className="inline-block mt-1 underline text-[#002B5C]">Open in Orders →</Link>
            </div>
        );
    }
    if (r.kind === "books") {
        return (
            <ul className="divide-y divide-[#E5E7EB] border border-[#E5E7EB] bg-white">
                {r.rows.map((b) => (
                    <li key={b.id} className="p-2.5 text-xs flex justify-between gap-2">
                        <span className="min-w-0"><Link to={`/admin/books?q=${encodeURIComponent(b.isbn || b.title)}`} className="text-[#002B5C] underline">{b.title}</Link>
                            <span className="block text-[#6B7280]">{[b.binding, b.product_type && b.product_type !== "book" ? b.product_type : "", b.isbn].filter(Boolean).join(" · ")}{b.enabled === false && " · hidden"}</span></span>
                        <span className="text-right whitespace-nowrap"><b className={(b.wh_stock ?? 1) <= 0 ? "text-[#A61B1B]" : ""}>{b.wh_stock ?? "—"}</b> shelf<span className="block text-[#6B7280]">{b.stock ?? 0} online · {inr(b.price)}</span></span>
                    </li>
                ))}
            </ul>
        );
    }
    if (r.kind === "customers") {
        return (
            <div className="space-y-2">
                {r.rows.map((c) => (
                    <div key={c.email} className="border border-[#E5E7EB] bg-white p-2.5 text-xs">
                        <div className="font-medium text-[#002B5C]">{c.name || c.email}{!c.account && <span className="ml-1 text-[#6B7280] font-normal">(guest)</span>}</div>
                        <div className="text-[#4B5563]">{c.email}{c.phone && ` · ${c.phone}`} · marketing: {c.marketing}</div>
                        <div>{c.orders} paid order{c.orders === 1 ? "" : "s"} · {inr(c.spent)}{c.unpaid > 0 && ` · ${c.unpaid} unpaid`}</div>
                        {c.recent.length > 0 && <div className="mt-1.5"><Orders rows={c.recent} /></div>}
                    </div>
                ))}
            </div>
        );
    }
    if (r.kind === "sales") {
        const s = r.sales;
        return (
            <div className="border border-[#E5E7EB] bg-white p-3 text-xs">
                <div className="grid grid-cols-3 gap-2 text-center">
                    {[["Orders", s.orders], ["Revenue", inr(s.revenue)], ["Average", inr(s.average)]].map(([l, v]) => (
                        <div key={l}><div className="text-[#6B7280]">{l}</div><div className="text-base text-[#002B5C]">{v}</div></div>))}
                </div>
                {s.top.length > 0 && <ol className="mt-2 list-decimal pl-4">{s.top.map((t) => <li key={t.title}>{t.title} — {t.qty}</li>)}</ol>}
            </div>
        );
    }
    if (r.kind === "tasks") {
        return (
            <ul className="divide-y divide-[#E5E7EB] border border-[#E5E7EB] bg-white">
                {r.rows.map((t) => (
                    <li key={`${t.kind}-${t.id}`} className="p-2.5 text-xs flex justify-between gap-2">
                        <Link to={t.kind === "todo" ? `/oos?v=tasks&task=${t.id}` : t.kind === "dispatch" ? "/oos?v=dispatch" : `/oos?v=pipeline&t=${t.id}`} className="text-[#002B5C] underline min-w-0 truncate">{t.stage_label} · {t.title}</Link>
                        <span className={`whitespace-nowrap ${t.urgency === "overdue" ? "text-[#A61B1B]" : "text-[#8A5A00]"}`}>{t.urgency === "overdue" ? `${t.late_days || ""} days late`.trim() : "today"} · {t.assignee || "unassigned"}</span>
                    </li>
                ))}
            </ul>
        );
    }
    return null;
}

export default function AdminAsterisk() {
    const [open, setOpen] = useState(false);
    const [msgs, setMsgs] = useState([{ role: "assistant", content: "Hi! I'm Asterisk for Admin. Ask me to find orders, customers, stock, sales or what's late in OOS — or say “create a campaign” and I'll set up a draft (I never send)." }]);
    const [input, setInput] = useState("");
    const [busy, setBusy] = useState(false);
    const endRef = useRef(null);
    useEffect(() => { if (open) endRef.current?.scrollIntoView({ behavior: "smooth" }); }, [msgs, open, busy]);

    const ask = async (text) => {
        const message = (text ?? input).trim();
        if (!message || busy) return;
        setInput("");
        const history = msgs.slice(1).map((m) => ({ role: m.role, content: m.content })).slice(-4);
        setMsgs((m) => [...m, { role: "user", content: message }]);
        setBusy(true);
        try {
            const r = (await api.post("/admin/assistant", { message, history })).data;
            setMsgs((m) => [...m, { role: "assistant", content: r.reply, result: r.result }]);
        } catch (e) {
            setMsgs((m) => [...m, { role: "assistant", content: formatApiError(e) }]);
        } finally { setBusy(false); }
    };

    return (
        <>
            <button type="button" onClick={() => setOpen((o) => !o)} aria-label={open ? "Close Asterisk for Admin" : "Open Asterisk for Admin"} data-testid="admin-asterisk-launcher"
                className="fixed z-50 bottom-5 right-5 w-14 h-14 rounded-full bg-[#002B5C] text-[#F5B841] shadow-lg flex items-center justify-center text-2xl hover:bg-[#0B4A8B]">
                {open ? <X size={22} /> : "✳"}
            </button>
            {open && (
                <div data-testid="admin-asterisk-panel"
                    className="fixed z-50 inset-0 md:inset-auto md:bottom-24 md:right-5 md:w-[440px] md:h-[640px] md:max-h-[80vh] bg-white md:border md:border-[#E5E7EB] shadow-2xl flex flex-col">
                    <div className="bg-[#002B5C] text-white px-4 py-3 flex items-center justify-between">
                        <div>
                            <div className="font-serif text-lg">Asterisk <span className="text-[#F5B841]">for Admin</span></div>
                            <div className="text-[10px] uppercase tracking-widest text-white/60">Super admins · creates drafts · never sends</div>
                        </div>
                        <button type="button" onClick={() => setOpen(false)} aria-label="Close" className="p-2 md:hidden"><X size={20} /></button>
                    </div>
                    <div className="flex-1 overflow-y-auto p-3 space-y-3 bg-[#F5F7FA]">
                        {msgs.map((m, i) => (
                            <div key={i} className={`flex flex-col ${m.role === "user" ? "items-end" : "items-start"}`}>
                                <div className={`max-w-[90%] px-3 py-2 text-sm whitespace-pre-line ${m.role === "user" ? "bg-[#002B5C] text-white" : "bg-white border border-[#E5E7EB] text-[#002B5C]"}`}>{m.content}</div>
                                {m.result && <div className="w-full mt-1.5"><Result r={m.result} /></div>}
                            </div>
                        ))}
                        {busy && <div className="text-xs text-[#6B7280]">Looking…</div>}
                        {msgs.length === 1 && (
                            <div className="flex flex-wrap gap-1.5">
                                {IDEAS.map((q) => <button key={q} type="button" onClick={() => ask(q)} className="text-xs border border-[#CBD5E1] bg-white px-2.5 py-1.5 rounded-full hover:border-[#002B5C]">{q}</button>)}
                            </div>
                        )}
                        <div ref={endRef} />
                    </div>
                    <div className="border-t border-[#E5E7EB] p-2.5 flex gap-2 [padding-bottom:max(0.625rem,env(safe-area-inset-bottom))]">
                        <input value={input} onChange={(e) => setInput(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); ask(); } }}
                            placeholder="Ask, or say “create a campaign”…" className="flex-1 border border-[#E5E7EB] px-3 py-2 text-base md:text-sm outline-none focus:border-[#002B5C]" />
                        <button type="button" onClick={() => ask()} disabled={busy || !input.trim()} aria-label="Ask" className="bg-[#002B5C] text-white px-3 disabled:opacity-50"><Send size={16} /></button>
                    </div>
                </div>
            )}
        </>
    );
}
