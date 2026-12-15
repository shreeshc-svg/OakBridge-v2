import React, { useEffect, useState } from "react";
import { toast } from "sonner";
import { Link } from "react-router-dom";
import { ArrowUp, ArrowDown } from "lucide-react";
import { fetchSettings, adminSetSetting } from "../../lib/api";
import { ADMIN_NAV, groupedNav, flatNavOrder } from "../../lib/adminNav";
import { useAuth } from "../../context/AuthContext";
import { isSuperadmin } from "../../lib/rbac";
import EnquiryEmails from "../../components/admin/EnquiryEmails";


/**
 * A labelled text input.
 *
 * Declared at module scope, not inside AdminSettings. A component defined in
 * the render body is a new type on every keystroke, so React unmounts the old
 * input and mounts a fresh one — the field loses focus after every character
 * typed. Same JSX, but it stays the same component.
 */
const Field = ({ label, k, type = "text", hint, s, set }) => (
    <div>
        <label className="overline !text-[10px] block mb-1">{label}</label>
        <input
            type={type}
            value={s[k] ?? ""}
            onChange={(e) => set(k, e.target.value)}
            data-testid={`setting-${k}`}
            className="w-full border border-[#E5E7EB] bg-white px-3 py-2 text-sm outline-none focus:border-[#002B5C]"
        />
        {hint && <div className="text-[11px] text-[#4B5563] mt-1">{hint}</div>}
    </div>
);

export default function AdminSettings() {
    const { user } = useAuth();
    const [s, setS] = useState(null);
    const [saving, setSaving] = useState(false);

    useEffect(() => {
        fetchSettings().then(setS).catch(() => {});
    }, []);

    if (!s) {
        return <div className="font-mono text-xs text-[#4B5563]">Loading…</div>;
    }

    const set = (k, v) => setS((cur) => ({ ...cur, [k]: v }));

    // Admin sidebar order, super admins only (the server refuses anyone else:
    // rbac.SUPERADMIN_ONLY_SETTING_KEYS). Since the sidebar went into groups
    // (lib/adminNav NAV_GROUPS) a link moves up or down WITHIN its group; the
    // groups keep their fixed order. Same helpers the sidebar uses, so what
    // you arrange here is exactly what renders.
    const savedNav = Array.isArray(s.admin_nav_order) ? s.admin_nav_order : [];
    const navOrder = flatNavOrder(savedNav);
    const navSections = groupedNav(savedNav);
    const navLabel = (to) => ADMIN_NAV.find((x) => x.to === to)?.label || to;
    const moveNav = (groupLinks, i, dir) => {
        const j = i + dir;
        if (j < 0 || j >= groupLinks.length) return;
        const a = navOrder.indexOf(groupLinks[i].to);
        const b = navOrder.indexOf(groupLinks[j].to);
        const n = [...navOrder];
        [n[a], n[b]] = [n[b], n[a]];
        set("admin_nav_order", n);
    };
    const saveNavOrder = async () => {
        try {
            await adminSetSetting("admin_nav_order", navOrder);
            toast.success("Sidebar order saved — reload to see it.");
        } catch {
            toast.error("Could not save sidebar order.");
        }
    };

    const lines = Array.isArray(s.contact_direct_lines) ? s.contact_direct_lines : [];
    const setLines = (arr) => set("contact_direct_lines", arr);
    const updateLine = (i, key, val) =>
        setLines(lines.map((l, idx) => (idx === i ? { ...l, [key]: val } : l)));
    const addLine = () => setLines([...lines, { label: "", email: "" }]);
    const removeLine = (i) => setLines(lines.filter((_, idx) => idx !== i));

    const save = async () => {
        setSaving(true);
        try {
            await adminSetSetting("tax_percent", Number(s.tax_percent) || 0);
            await adminSetSetting("free_ship_threshold", Number(s.free_ship_threshold) || 0);
            await adminSetSetting("ship_flat", Number(s.ship_flat) || 0);
            // Trimmed, and never saved empty — a blank promise would fall back
            // to the built-in default on the storefront while the field here
            // showed nothing, which reads as a broken save.
            const delivery = (s.pdp_delivery ?? "").trim();
            if (delivery) await adminSetSetting("pdp_delivery", delivery);
            await adminSetSetting("plp_delivery_enabled", s.plp_delivery_enabled !== false);
            await adminSetSetting("authors_per_row", Number(s.authors_per_row) || 4);
            await adminSetSetting(
                "authors_grid_rows",
                Math.max(0, Number(s.authors_grid_rows) || 0),
            );
            await adminSetSetting(
                "authors_carousel_title",
                (s.authors_carousel_title || "").trim() || "More from our list",
            );
            for (const p of ["vidhi", "summit"]) {
                await adminSetSetting(`${p}_carousel_autoplay`, s[`${p}_carousel_autoplay`] !== false);
                await adminSetSetting(`${p}_marquee_seconds`, Math.max(8, Number(s[`${p}_marquee_seconds`]) || 40));
            }
            await adminSetSetting(
                "contact_direct_lines",
                lines
                    .map((l) => ({ label: (l.label || "").trim(), email: (l.email || "").trim() }))
                    .filter((l) => l.label && l.email),
            );
            toast.success("Settings saved — live on the storefront.");
        } catch {
            toast.error("Could not save settings.");
        } finally {
            setSaving(false);
        }
    };

    return (
        <div data-testid="admin-settings-page">
            <div className="overline">Store</div>
            <h1 className="font-serif text-4xl md:text-5xl mt-2 text-[#002B5C]">Settings</h1>

            <section className="mt-10 max-w-2xl space-y-8">
                <div className="border border-[#E5E7EB] bg-white p-6">
                    <h2 className="font-serif text-xl text-[#002B5C]">Pricing &amp; shipping</h2>
                    <div className="mt-4 grid grid-cols-1 sm:grid-cols-3 gap-4">
                        <Field label="Tax %" k="tax_percent" type="number" s={s} set={set} />
                        <Field label="Free-ship over (₹)" k="free_ship_threshold" type="number" s={s} set={set} />
                        <Field label="Flat shipping (₹)" k="ship_flat" type="number" s={s} set={set} />
                    </div>
                    <p className="text-[11px] text-[#4B5563] mt-3">
                        Tax and shipping are recomputed on the server at checkout using these values.
                    </p>

                    <div className="mt-6 border-t border-[#E5E7EB] pt-5" data-testid="delivery-promise">
                        <Field
                            label="Delivery promise"
                            k="pdp_delivery"
                            s={s}
                            set={set}
                            hint="Shown under every book tile on the Bookstore and homepage, and used by the chat assistant when a customer asks how long delivery takes. Tiles drop the word “business” to fit — “3–7 business days” shows there as “3–7 days”."
                        />
                        <label className="mt-3 flex items-start gap-2.5 cursor-pointer">
                            <input
                                type="checkbox"
                                checked={s.plp_delivery_enabled !== false}
                                onChange={(e) => set("plp_delivery_enabled", e.target.checked)}
                                data-testid="setting-plp_delivery_enabled"
                                className="accent-[#002B5C] w-4 h-4 mt-0.5"
                            />
                            <span>
                                <span className="block text-sm text-[#002B5C]">
                                    Show it under book tiles
                                </span>
                                <span className="block text-[11px] text-[#4B5563]">
                                    Untick to hide the line on the Bookstore and homepage tiles. The
                                    book page keeps its Delivery badge — that one is edited in{" "}
                                    <Link
                                        to="/admin/pdp"
                                        className="text-[#002B5C] border-b border-[#002B5C] hover:text-[#CC0033]"
                                    >
                                        Book page (PDP)
                                    </Link>
                                    .
                                </span>
                            </span>
                        </label>
                    </div>
                </div>

                {/* Who also gets submissions, messages, applications, feedback (super admins). */}
                {isSuperadmin(user?.role) && <EnquiryEmails />}
                {isSuperadmin(user?.role) && (
                <div className="border border-[#E5E7EB] bg-white p-6" data-testid="admin-nav-order">
                    <div className="flex items-center justify-between">
                        <h2 className="font-serif text-xl text-[#002B5C]">Admin sidebar order</h2>
                        <button onClick={saveNavOrder} className="text-sm border border-[#002B5C] text-[#002B5C] px-3 py-1 hover:bg-[#F5F7FA]">
                            Save order
                        </button>
                    </div>
                    <p className="text-[11px] text-[#4B5563] mt-1">
                        Rearrange the links inside each sidebar group (super admins only). Reload the page after saving to see the new order.
                    </p>
                    <div className="mt-4 space-y-4 max-w-md">
                        {navSections.map((sct) => {
                            const links = sct.type === "link" ? [sct.link] : sct.links;
                            return (
                                <div key={sct.type === "link" ? sct.link.to : sct.key}>
                                    {sct.type === "group" && <div className="overline !text-[10px] mb-1">{sct.label}</div>}
                                    <div className="space-y-1.5">
                                        {links.map((l, i) => (
                                            <div key={l.to} className="flex items-center gap-2 border border-[#E5E7EB] px-3 py-1.5">
                                                <span className="flex-1 text-sm text-[#002B5C]">{navLabel(l.to)}</span>
                                                {sct.type === "group" && (
                                                    <>
                                                        <button onClick={() => moveNav(links, i, -1)} disabled={i === 0} aria-label="Up" className="text-[#4B5563] hover:text-[#002B5C] disabled:opacity-25"><ArrowUp size={14} strokeWidth={1.5} /></button>
                                                        <button onClick={() => moveNav(links, i, 1)} disabled={i === links.length - 1} aria-label="Down" className="text-[#4B5563] hover:text-[#002B5C] disabled:opacity-25"><ArrowDown size={14} strokeWidth={1.5} /></button>
                                                    </>
                                                )}
                                            </div>
                                        ))}
                                    </div>
                                </div>
                            );
                        })}
                    </div>
                </div>
                )}

                <div className="border border-[#E5E7EB] bg-white p-6" data-testid="authors-layout-settings">
                    <h2 className="font-serif text-xl text-[#002B5C]">Authors page layout</h2>
                    <div className="mt-4 grid grid-cols-1 sm:grid-cols-2 gap-4">
                        <div>
                            <label className="overline !text-[10px] block mb-1">Authors per row</label>
                            <select
                                value={s.authors_per_row ?? 4}
                                onChange={(e) => set("authors_per_row", Number(e.target.value))}
                                data-testid="setting-authors_per_row"
                                className="w-full border border-[#E5E7EB] bg-white px-3 py-2 text-sm outline-none focus:border-[#002B5C]"
                            >
                                <option value={3}>3 across</option>
                                <option value={4}>4 across</option>
                                <option value={5}>5 across</option>
                            </select>
                            <div className="text-[11px] text-[#4B5563] mt-1">
                                Widest screens only — phones show 2 and tablets step down automatically.
                            </div>
                        </div>
                        <Field
                            label="Rows before carousel"
                            k="authors_grid_rows"
                            type="number"
                            hint="0 puts every author in the grid and hides the carousel."
                            s={s}
                            set={set}
                        />
                    </div>
                    <div className="mt-4">
                        <Field label="Carousel heading" k="authors_carousel_title" s={s} set={set} />
                    </div>
                    <p className="text-[11px] text-[#4B5563] mt-3">
                        With 4 across and 2 rows, the first 8 authors show as a grid and the rest
                        become a swipeable row below.
                    </p>
                </div>

                <div className="border border-[#E5E7EB] bg-white p-6" data-testid="speaker-layout-settings">
                    <h2 className="font-serif text-xl text-[#002B5C]">Events — speaker sections layout</h2>
                    <p className="text-[11px] text-[#4B5563] mt-1">
                        Each speaker section is a single row that scrolls continuously. Set the scroll speed
                        (seconds for one full loop — lower is faster) and turn the movement on or off.
                    </p>
                    {[{ key: "vidhi", label: "Vidhi Utsav speakers" }, { key: "summit", label: "Summit speakers" }].map((sec) => (
                        <div key={sec.key} className="mt-5 border-t border-[#E5E7EB] pt-5 first:border-t-0 first:pt-0 first:mt-4">
                            <div className="overline !text-[10px] mb-3 !text-[#002B5C]">{sec.label}</div>
                            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 items-end">
                                <div>
                                    <label className="overline !text-[10px] block mb-1">Scroll speed (seconds per loop)</label>
                                    <input
                                        type="number"
                                        min="8"
                                        value={s[`${sec.key}_marquee_seconds`] ?? 40}
                                        onChange={(e) => set(`${sec.key}_marquee_seconds`, e.target.value)}
                                        data-testid={`setting-${sec.key}_marquee_seconds`}
                                        className="w-full border border-[#E5E7EB] bg-white px-3 py-2 text-sm outline-none focus:border-[#002B5C]"
                                    />
                                    <div className="text-[11px] text-[#4B5563] mt-1">On-screen speed (lower = faster) — the same value gives the same visual speed on both rows, whatever the speaker count. e.g. 40 = leisurely, 20 = brisk. Minimum 8.</div>
                                </div>
                                <label className="flex items-center gap-2 text-sm text-[#002B5C] cursor-pointer pb-2">
                                    <input
                                        type="checkbox"
                                        checked={s[`${sec.key}_carousel_autoplay`] !== false}
                                        onChange={(e) => set(`${sec.key}_carousel_autoplay`, e.target.checked)}
                                        data-testid={`setting-${sec.key}_carousel_autoplay`}
                                    />
                                    Auto-scroll (movement on)
                                </label>
                            </div>
                        </div>
                    ))}
                </div>

                <div className="border border-[#E5E7EB] bg-white p-6" data-testid="direct-lines-editor">
                    <div className="flex items-center justify-between">
                        <h2 className="font-serif text-xl text-[#002B5C]">Contact — Direct Lines</h2>
                        <button
                            type="button"
                            onClick={addLine}
                            data-testid="direct-line-add"
                            className="text-xs border border-[#002B5C] text-[#002B5C] px-3 py-1.5 hover:bg-[#F5F7FA]"
                        >
                            + Add line
                        </button>
                    </div>
                    <p className="text-[11px] text-[#4B5563] mt-1">
                        Shown in the “Direct Lines” box on the Contact page.
                    </p>
                    <div className="mt-4 space-y-3">
                        {lines.map((l, i) => (
                            <div key={i} className="flex gap-3 items-center">
                                <input
                                    value={l.label || ""}
                                    onChange={(e) => updateLine(i, "label", e.target.value)}
                                    placeholder="Label (e.g. Press)"
                                    className="flex-1 border border-[#E5E7EB] bg-white px-3 py-2 text-sm outline-none focus:border-[#002B5C]"
                                />
                                <input
                                    value={l.email || ""}
                                    onChange={(e) => updateLine(i, "email", e.target.value)}
                                    placeholder="email@oakbridge.in"
                                    className="flex-1 border border-[#E5E7EB] bg-white px-3 py-2 text-sm font-mono outline-none focus:border-[#002B5C]"
                                />
                                <button
                                    type="button"
                                    onClick={() => removeLine(i)}
                                    className="text-[#CC0033] text-xs px-2 hover:underline"
                                >
                                    Remove
                                </button>
                            </div>
                        ))}
                        {lines.length === 0 && (
                            <p className="text-sm text-[#4B5563]">No direct lines yet — click “Add line”.</p>
                        )}
                    </div>
                </div>

                <div className="border border-dashed border-[#E5E7EB] bg-[#F5F7FA] p-6">
                    <h2 className="font-serif text-xl text-[#002B5C]">Page editors</h2>
                    <p className="text-sm text-[#4B5563] mt-1">
                        Storefront page content now has its own editors:
                    </p>
                    <div className="mt-4 flex flex-wrap gap-3">
                        <Link
                            to="/admin/pages"
                            className="inline-flex items-center text-sm border border-[#002B5C] text-[#002B5C] px-4 py-2 hover:bg-white"
                        >
                            Pages — all storefront content →
                        </Link>
                        <Link
                            to="/admin/navigation"
                            className="inline-flex items-center text-sm border border-[#002B5C] text-[#002B5C] px-4 py-2 hover:bg-white"
                        >
                            Navigation — header &amp; footer links →
                        </Link>
                    </div>
                </div>

                <button
                    onClick={save}
                    disabled={saving}
                    data-testid="settings-save"
                    className="bg-[#002B5C] text-white px-6 py-3 text-sm font-medium hover:bg-[#001F42] disabled:opacity-60"
                >
                    {saving ? "Saving…" : "Save settings"}
                </button>
            </section>
        </div>
    );
}
