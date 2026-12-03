import React from "react";
import { Link } from "react-router-dom";
import { BookCopy } from "lucide-react";

/** One-click way into OOS (Dec 2026), under "My HRM". Shown only when
 *  useOosAccess() says this person can open it (the server decides: mode,
 *  employee record, access). The badge counts their overdue + due-today tasks. */
export default function OosShortcut({ me, variant = "dark", onClick, className = "" }) {
    if (!me) return null;
    const due = (me.counts?.overdue || 0) + (me.counts?.today || 0);
    const cls = variant === "dark"
        ? "bg-white/10 text-white border border-white/30 hover:bg-white/20"
        : "bg-white text-[#002B5C] border border-[#002B5C] hover:bg-[#F5F7FA]";
    return (
        <Link to="/oos" onClick={onClick} data-testid="oos-shortcut"
            className={`inline-flex items-center justify-center gap-2 px-4 py-2.5 text-sm font-medium transition-colors ${cls} ${className}`}>
            <BookCopy size={16} aria-hidden="true" /> My OOS — books, tasks, dispatch
            {due > 0 && <span className="ml-1 rounded-full bg-[#CC0033] text-white text-[11px] px-2 py-0.5" aria-label={`${due} due`}>{due} due</span>}
        </Link>
    );
}
