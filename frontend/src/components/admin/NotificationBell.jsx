import React, { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Bell, ShoppingBag, Mail, FileText, Briefcase, Star, MessageSquare, PackageCheck, ThumbsDown, Megaphone, Clock, CheckCheck } from "lucide-react";
import { api } from "../../lib/api";

/*
 * Admin notification centre (Dec 2026; backend/admin_notifications.py).
 *
 * The bell lists what arrived and what waits for someone — orders, messages,
 * submissions, applications, reviews, feedback, cartons waiting for approval,
 * 👎 on Asterisk, marketing alerts, OOS "more time" requests — only for the
 * sections this person can open (the server decides). Checked every minute
 * while the tab is visible, and again when it comes back into view.
 *
 * `tone`: "dark" on the navy sidebar, "light" in the phone's top bar.
 */
const ICON = {
    order: ShoppingBag, message: Mail, submission: FileText, application: Briefcase, review: Star,
    feedback: MessageSquare, approval: PackageCheck, ai_down: ThumbsDown, mk_alert: Megaphone, extension: Clock,
};
const POLL_MS = 60000;

const ago = (iso) => {
    const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
    if (s < 60) return "just now";
    if (s < 3600) return `${Math.floor(s / 60)} min ago`;
    if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
    return new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
};

export default function NotificationBell({ tone = "dark", align = "left" }) {
    const nav = useNavigate();
    const [d, setD] = useState({ items: [], unread: 0 });
    const [open, setOpen] = useState(false);
    const [onlyUnread, setOnlyUnread] = useState(false);
    const box = useRef(null);

    const load = useCallback(() => {
        api.get("/staff/notifications").then((r) => setD(r.data)).catch(() => {});
    }, []);
    useEffect(() => {
        load();
        const iv = setInterval(() => { if (document.visibilityState === "visible") load(); }, POLL_MS);
        const onVis = () => { if (document.visibilityState === "visible") load(); };
        document.addEventListener("visibilitychange", onVis);
        return () => { clearInterval(iv); document.removeEventListener("visibilitychange", onVis); };
    }, [load]);
    useEffect(() => { if (open) load(); }, [open, load]);
    // Close on outside click / Escape.
    useEffect(() => {
        if (!open) return undefined;
        const onDown = (e) => { if (box.current && !box.current.contains(e.target)) setOpen(false); };
        const onKey = (e) => { if (e.key === "Escape") setOpen(false); };
        document.addEventListener("mousedown", onDown);
        document.addEventListener("keydown", onKey);
        return () => { document.removeEventListener("mousedown", onDown); document.removeEventListener("keydown", onKey); };
    }, [open]);

    const go = (it) => {
        if (it.unread) {
            setD((cur) => ({ items: cur.items.map((x) => (x.id === it.id ? { ...x, unread: false } : x)), unread: Math.max(0, cur.unread - 1) }));
            api.post("/staff/notifications/read", { id: it.id }).catch(() => {});
        }
        setOpen(false);
        nav(it.link);
    };
    const readAll = () => {
        setD((cur) => ({ items: cur.items.map((x) => ({ ...x, unread: false })), unread: 0 }));
        api.post("/staff/notifications/read-all").catch(() => {});
    };
    const shown = onlyUnread ? d.items.filter((i) => i.unread) : d.items;
    const btn = tone === "dark" ? "text-white/80 hover:text-white hover:bg-white/10" : "text-white hover:bg-white/10";

    return (
        <div className="relative" ref={box}>
            <button type="button" onClick={() => setOpen((o) => !o)} data-testid="admin-notifications-bell"
                aria-label={d.unread ? `Notifications, ${d.unread} unread` : "Notifications"} aria-expanded={open}
                className={`relative p-2 ${btn}`}>
                <Bell size={18} strokeWidth={1.6} />
                {d.unread > 0 && (
                    <span className="absolute -top-0.5 -right-0.5 min-w-[18px] h-[18px] px-1 rounded-full bg-[#CC0033] text-white text-[10px] font-semibold leading-[18px] text-center">
                        {d.unread > 99 ? "99+" : d.unread}
                    </span>
                )}
            </button>
            {open && (
                <div role="dialog" aria-label="Notifications" data-testid="admin-notifications-panel"
                    className={`absolute z-50 mt-2 ${align === "right" ? "right-0" : "left-0"} w-[min(380px,calc(100vw-1.5rem))] bg-white text-[#002B5C] border border-[#E5E7EB] shadow-2xl rounded-xl overflow-hidden`}>
                    <div className="flex items-center gap-2 px-4 py-3 border-b border-[#E5E7EB]">
                        <div className="font-serif text-lg flex-1">Notifications</div>
                        <button type="button" onClick={() => setOnlyUnread((v) => !v)}
                            className={`text-xs px-2 py-1 rounded-full border ${onlyUnread ? "bg-[#002B5C] text-white border-[#002B5C]" : "border-[#E5E7EB] text-[#4B5563]"}`}>
                            Unread{d.unread ? ` (${d.unread})` : ""}
                        </button>
                        {d.unread > 0 && (
                            <button type="button" onClick={readAll} className="inline-flex items-center gap-1 text-xs text-[#4B5563] hover:text-[#002B5C]" title="Mark all as read">
                                <CheckCheck size={14} aria-hidden="true" /> All read
                            </button>
                        )}
                    </div>
                    <ul className="max-h-[min(70vh,520px)] overflow-y-auto divide-y divide-[#F1F5F9]">
                        {shown.length === 0 && (
                            <li className="px-4 py-10 text-center text-sm text-[#6B7280]">{onlyUnread ? "You're all caught up." : "Nothing in the last 14 days."}</li>
                        )}
                        {shown.map((it) => {
                            const Icon = ICON[it.kind] || Bell;
                            return (
                                <li key={it.id}>
                                    <button type="button" onClick={() => go(it)} data-testid={`notif-${it.kind}`}
                                        className={`w-full text-left px-4 py-3 flex gap-3 hover:bg-[#F8FAFC] ${it.unread ? "bg-[#FFFBF0]" : ""}`}>
                                        <span className={`flex-none w-8 h-8 rounded-full flex items-center justify-center ${it.unread ? "bg-[#F59E0B]/20 text-[#B45309]" : "bg-[#F1F5F9] text-[#64748B]"}`}>
                                            <Icon size={15} strokeWidth={1.75} aria-hidden="true" />
                                        </span>
                                        <span className="flex-1 min-w-0">
                                            <span className="flex items-baseline justify-between gap-2">
                                                <span className="text-[11px] uppercase tracking-wider text-[#6B7280] truncate">{it.label}</span>
                                                <span className="text-[11px] text-[#9CA3AF] whitespace-nowrap">{ago(it.at)}</span>
                                            </span>
                                            <span className={`block text-sm truncate ${it.unread ? "font-medium text-[#002B5C]" : "text-[#374151]"}`}>{it.title}</span>
                                            {it.sub && <span className="block text-xs text-[#6B7280] truncate">{it.sub}</span>}
                                        </span>
                                        {it.unread && <span className="mt-2 w-2 h-2 rounded-full bg-[#CC0033] flex-none" aria-label="unread" />}
                                    </button>
                                </li>
                            );
                        })}
                    </ul>
                    <div className="px-4 py-2 border-t border-[#E5E7EB] text-[11px] text-[#6B7280]">Last 14 days · only what your sections cover</div>
                </div>
            )}
        </div>
    );
}
