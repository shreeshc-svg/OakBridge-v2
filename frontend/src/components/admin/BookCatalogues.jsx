import React, { useEffect, useState } from "react";
import { api } from "../../lib/api";

/*
 * "Add to catalogue" on the book form (Dec 2026; backend/catalogues.py).
 * Tick a catalogue and pick its section; saved with the book (BookForm calls
 * saveBookCatalogues after the book itself is saved, so a NEW book works too).
 * The catalogue is then marked "changed" — Admin → Website → Catalogues →
 * Rebuild makes the new PDF.
 */
export async function saveBookCatalogues(bookId, rows) {
    const entries = (rows || []).filter((r) => r.dirty).map((r) => ({ catalogue_id: r.id, section: r.section, include: r.in }));
    if (!bookId || !entries.length) return [];
    const r = await api.put(`/admin/book-catalogues/${encodeURIComponent(bookId)}`, { entries });
    return r.data?.changed || [];
}

export default function BookCatalogues({ bookId, category, onChange }) {
    const [rows, setRows] = useState(null);
    useEffect(() => {
        // A new book has no id yet: ask with a placeholder so the server still
        // suggests sections by category.
        const id = bookId || "new";
        api.get(`/admin/book-catalogues/${encodeURIComponent(id)}`, { params: { category: category || "" } }).then((r) => {
            const list = (r.data?.rows || []).map((x) => ({ ...x, dirty: false }));
            setRows(list);
            onChange && onChange(list);
        }).catch(() => setRows([]));
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [bookId, bookId ? "" : category]);
    const set = (id, patch) => {
        const next = rows.map((r) => (r.id === id ? { ...r, ...patch, dirty: true } : r));
        setRows(next);
        onChange && onChange(next);
    };
    if (!rows) return null;
    return (
        <div className="mt-8 border-t border-[#E5E7EB] pt-6" data-testid="book-catalogues">
            <div className="overline">Catalogues</div>
            {!rows.length ? (
                <p className="mt-1 text-xs text-[#4B5563]">No catalogues yet — create them in Admin → Website → Catalogues.</p>
            ) : (
                <div className="mt-2 space-y-2">
                    {rows.map((r) => (
                        <div key={r.id} className="flex flex-wrap items-center gap-3 text-sm">
                            <label className="inline-flex items-center gap-2 min-w-[220px]">
                                <input type="checkbox" checked={r.in} onChange={(e) => set(r.id, { in: e.target.checked })} />
                                <span>Add to <b>{r.title}{r.year ? ` ${r.year}` : ""}</b>{r.suggested && !r.in ? <span className="text-[11px] text-[#B45309]"> · suggested for this category</span> : null}</span>
                            </label>
                            {r.in && r.sections.filter((s) => s.label).length > 1 && (
                                <select value={r.section} onChange={(e) => set(r.id, { section: e.target.value })} className="border border-[#E5E7EB] px-2 py-1 text-xs">
                                    {r.sections.map((s) => <option key={s.key} value={s.key}>{s.label || "Main"}</option>)}
                                </select>
                            )}
                        </div>
                    ))}
                    <p className="text-[11px] text-[#6B7280]">Saved with the book. The catalogue PDF updates when you press Rebuild in Website → Catalogues.</p>
                </div>
            )}
        </div>
    );
}
