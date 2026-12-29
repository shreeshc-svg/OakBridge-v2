import React from "react";
import { NavLink, Outlet, useNavigate, useLocation } from "react-router-dom";
import { FileText, LogOut, ExternalLink, Menu, X, ChevronDown, Activity } from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { Toaster } from "../../components/ui/sonner";
import { fetchSettings } from "../../lib/api";
import { canPath, sectionForPath, SECTION_LABELS, isSuperadmin } from "../../lib/rbac";
import AdminAsterisk from "../../components/AdminAsterisk";
import NotificationBell from "../../components/admin/NotificationBell";
import NoIndex from "../../components/NoIndex";
import HrmShortcut from "../../components/HrmShortcut";
import BackToTop from "../../components/BackToTop";
import { useHrmAccess } from "../../lib/hrmAccess";
import OosShortcut from "../../components/OosShortcut";
import { useOosAccess } from "../../lib/oos";
import { applyNavOrder, groupedNav, linkActive } from "../../lib/adminNav";

// Which sidebar groups are open, per browser. Storage can be missing or
// blocked (private windows): then groups simply start closed.
const OPEN_KEY = "oakbridge_admin_nav_open";
const readOpen = () => {
    try {
        const v = JSON.parse(localStorage.getItem(OPEN_KEY) || "[]");
        return Array.isArray(v) ? v : [];
    } catch {
        return [];
    }
};

export default function AdminLayout() {
    const { user, logout } = useAuth();
    const hasHrm = useHrmAccess(user);
    const oosMe = useOosAccess(user);
    const nav = useNavigate();
    const loc = useLocation();
    const [navOpen, setNavOpen] = React.useState(false);
    const [navOrder, setNavOrder] = React.useState([]);

    React.useEffect(() => {
        fetchSettings()
            .then((s) => setNavOrder(Array.isArray(s.admin_nav_order) ? s.admin_nav_order : []))
            .catch(() => {});
    }, []);

    // One source of truth with the reorder screen (lib/adminNav), then drop
    // anything this role cannot open so staff never see a 403 waiting to happen.
    const orderedLinks = React.useMemo(
        () => applyNavOrder(navOrder).filter((l) => canPath(user, l.to)),
        [navOrder, user],
    );

    // Typing a restricted URL directly must not render the page. The API would
    // refuse anyway, but an empty screen full of failed requests is a poor answer.
    const allowedHere = canPath(user, loc.pathname);
    // Someone whose Dashboard was switched off (Admin → Users → Sections)
    // signs in to /admin: take them to the first page they CAN open instead of
    // a "no access" wall on their very first screen.
    const isHome = /^\/admin\/?$/.test(loc.pathname);
    React.useEffect(() => {
        if (isHome && !allowedHere && orderedLinks.length) nav(orderedLinks[0].to, { replace: true });
    }, [isHome, allowedHere, orderedLinks, nav]);

    React.useEffect(() => {
        window.scrollTo(0, 0);
        setNavOpen(false); // close the drawer whenever we navigate
    }, [loc.pathname]);

    // lock background scroll while the drawer is open
    React.useEffect(() => {
        if (!navOpen) return undefined;
        const prev = document.body.style.overflow;
        document.body.style.overflow = "hidden";
        return () => {
            document.body.style.overflow = prev;
        };
    }, [navOpen]);

    const current = orderedLinks.find((l) => linkActive(l, loc.pathname));

    /*
     * Grouped sidebar (Dec 2026): Dashboard and Users on top, the rest in
     * collapsible groups (lib/adminNav NAV_GROUPS). Several can be open at
     * once; which are open is remembered per browser. The group holding the
     * page you're on is always open, so the current link is never hidden.
     */
    const sections = React.useMemo(() => groupedNav(navOrder, (l) => canPath(user, l.to)), [navOrder, user]);
    const [openGroups, setOpenGroups] = React.useState(readOpen);
    const toggleGroup = (key) =>
        setOpenGroups((cur) => {
            const next = cur.includes(key) ? cur.filter((k) => k !== key) : [...cur, key];
            try {
                localStorage.setItem(OPEN_KEY, JSON.stringify(next));
            } catch {
                /* storage blocked: still toggles for this visit */
            }
            return next;
        });
    const linkEl = (l, inGroup = false) => (
        <NavLink
            key={l.to}
            to={l.to}
            end={l.end}
            data-testid={`admin-nav-${l.label.toLowerCase().replace(/\s+/g, "-")}`}
            className={({ isActive }) =>
                `flex items-center gap-3 ${inGroup ? "pl-9 pr-4 py-2.5" : "px-4 py-3"} text-sm border-l-2 transition-colors ${isActive ? "border-[#F59E0B] bg-white/5 text-white" : "border-transparent text-white/70 hover:text-white hover:bg-white/5"}`
            }
        >
            <l.icon size={inGroup ? 14 : 16} strokeWidth={1.5} />
            {l.label}
        </NavLink>
    );
    const navList = (
        <nav className="space-y-1" data-testid="admin-nav">
            {sections.map((sct) => {
                if (sct.type === "link") return linkEl(sct.link);
                const here = sct.links.some((l) => linkActive(l, loc.pathname));
                const open = here || openGroups.includes(sct.key);
                return (
                    <div key={sct.key} data-testid={`admin-nav-group-${sct.key}`}>
                        <button
                            type="button"
                            onClick={() => !here && toggleGroup(sct.key)}
                            aria-expanded={open}
                            title={here ? "Open — you're on a page in this group" : undefined}
                            className={`w-full flex items-center gap-3 px-4 py-3 text-sm border-l-2 transition-colors ${here ? "border-[#F59E0B]/60 text-white" : "border-transparent text-white/70 hover:text-white hover:bg-white/5"}`}
                        >
                            <sct.icon size={16} strokeWidth={1.5} />
                            <span className="flex-1 text-left">{sct.label}</span>
                            {!open && <span className="font-mono text-[10px] text-white/40">{sct.links.length}</span>}
                            <ChevronDown size={14} strokeWidth={1.5} className={`transition-transform ${open ? "rotate-180" : ""}`} />
                        </button>
                        {open && <div className="space-y-0.5 pb-1">{sct.links.map((l) => linkEl(l, true))}</div>}
                    </div>
                );
            })}
        </nav>
    );

    const footerLinks = (
        <div className="mt-10 pt-6 border-t border-white/10 space-y-3">
            {/* System health is super-admin only and deliberately NOT an RBAC section
                (so it can't be granted to anyone): it lives here, outside ADMIN_NAV,
                whose every link must map to a grantable section (sanity-check §15). */}
            {isSuperadmin(user?.role) && (
                <NavLink to="/admin/reports" data-testid="admin-nav-reports"
                    className={({ isActive }) => `flex items-center gap-2 text-xs hover:text-white ${isActive ? "text-white" : "text-white/60"}`}>
                    <FileText size={12} strokeWidth={1.5} /> Reports
                </NavLink>
            )}
            {isSuperadmin(user?.role) && (
                <NavLink to="/admin/system-health" data-testid="admin-nav-system-health"
                    className={({ isActive }) => `flex items-center gap-2 text-xs hover:text-white ${isActive ? "text-white" : "text-white/60"}`}>
                    <Activity size={12} strokeWidth={1.5} /> System health
                </NavLink>
            )}
            <NavLink to="/" className="flex items-center gap-2 text-xs text-white/60 hover:text-white">
                <ExternalLink size={12} strokeWidth={1.5} /> View storefront
            </NavLink>
            <button
                onClick={() => {
                    logout();
                    nav("/login");
                }}
                data-testid="admin-logout"
                className="flex items-center gap-2 text-xs text-white/60 hover:text-white"
            >
                <LogOut size={12} strokeWidth={1.5} /> Sign out
            </button>
        </div>
    );

    return (
        <div data-testid="admin-layout" className="min-h-screen bg-[#F5F7FA] lg:grid lg:grid-cols-[260px_1fr]">
            {/* The admin previously borrowed its tab title from the static one in
                index.html. That tag had to go (it duplicated the per-route title
                React emits), so the shell now names itself — and takes a noindex
                while it is here, which robots.txt alone cannot guarantee. The
                section name means several open admin tabs stay tellable apart. */}
            <NoIndex title={current ? `${current.label} · Admin` : "Admin"} />
            {/* Top bar — phone & tablet only */}
            <div className="lg:hidden sticky top-0 z-30 flex items-center justify-between gap-3 bg-[#002B5C] text-white px-4 h-14">
                <button
                    onClick={() => setNavOpen(true)}
                    aria-label="Open admin menu"
                    data-testid="admin-nav-toggle"
                    className="p-2 -ml-2 hover:bg-white/10"
                >
                    <Menu size={20} strokeWidth={1.5} />
                </button>
                <div className="min-w-0 text-center flex-1">
                    <div className="overline !text-white/50 !text-[9px] leading-none">Oakbridge · Admin</div>
                    <div className="font-serif text-base truncate leading-tight">{current?.label || "Admin"}</div>
                </div>
                <div className="flex items-center -mr-2">
                    {/* Notification centre (components/admin/NotificationBell.jsx). */}
                    <NotificationBell tone="light" align="right" />
                    <NavLink to="/" aria-label="View storefront" className="p-2 hover:bg-white/10">
                        <ExternalLink size={18} strokeWidth={1.5} />
                    </NavLink>
                </div>
            </div>

            {/* Slide-out drawer — phone & tablet */}
            {navOpen && (
                <div className="lg:hidden fixed inset-0 z-50 flex" data-testid="admin-nav-drawer">
                    <div
                        className="absolute inset-0 bg-black/50"
                        onClick={() => setNavOpen(false)}
                        aria-hidden="true"
                    />
                    <aside className="relative w-[86%] max-w-[300px] h-full overflow-y-auto bg-[#002B5C] text-white p-6 overscroll-contain">
                        <div className="flex items-start justify-between gap-4">
                            <div className="min-w-0">
                                <div className="overline !text-white/50">Oakbridge · Admin</div>
                                <h2 className="font-serif text-xl mt-1 truncate">{user?.name}</h2>
                                {hasHrm && <HrmShortcut className="mt-3 w-full" onClick={() => setNavOpen(false)} />}
                                <OosShortcut me={oosMe} className="mt-2 w-full" onClick={() => setNavOpen(false)} />
                            </div>
                            <button
                                onClick={() => setNavOpen(false)}
                                aria-label="Close admin menu"
                                className="p-2 -mr-2 -mt-1 hover:bg-white/10"
                            >
                                <X size={20} strokeWidth={1.5} />
                            </button>
                        </div>
                        <div className="mt-6">{navList}</div>
                        {footerLinks}
                    </aside>
                </div>
            )}

            {/* Static sidebar — desktop */}
            <aside className="hidden lg:block bg-[#002B5C] text-[#FFFFFF] p-6 lg:min-h-full">
                <div className="flex items-center justify-between gap-2">
                    <div className="overline !text-white/50">Oakbridge · Admin</div>
                    <NotificationBell tone="dark" align="left" />
                </div>
                <h2 className="font-serif text-2xl mt-1">{user?.name}</h2>
                {hasHrm && <HrmShortcut className="mt-4 w-full" />}
                <OosShortcut me={oosMe} className="mt-2 w-full" />
                <div className="mt-8">{navList}</div>
                {footerLinks}
            </aside>

            {/* Asterisk for Admin: super admins only (the server checks too). */}
            {isSuperadmin(user?.role) && <AdminAsterisk />}
            <main className="p-4 sm:p-6 md:p-8 lg:p-10 min-w-0">
                {allowedHere ? (
                    <Outlet />
                ) : (
                    <div data-testid="admin-no-access" className="max-w-lg">
                        <div className="overline !text-[10px]">Restricted</div>
                        <h1 className="font-serif text-3xl mt-2 text-[#002B5C]">
                            You don't have access to this section.
                        </h1>
                        <p className="text-sm text-[#4B5563] mt-4">
                            Your role is{" "}
                            <span className="font-mono text-[#002B5C]">{user?.role || "unknown"}</span>
                            . The{" "}
                            <span className="font-mono text-[#002B5C]">
                                {SECTION_LABELS[sectionForPath(loc.pathname)] || "requested"}
                            </span>{" "}
                            section isn't enabled for your account — ask a superadmin to add it.
                        </p>
                        <NavLink
                            to="/admin"
                            className="inline-block mt-6 text-xs font-medium border border-[#002B5C] px-4 py-2 hover:bg-[#F5F7FA]"
                        >
                            Back to dashboard
                        </NavLink>
                    </div>
                )}
            </main>
            <Toaster position="bottom-right" />
            {/* Long admin lists (Books, Orders, Inventory) scroll the window;
                no chat launcher or bottom tray here, so a plain corner. */}
            <BackToTop placement="bottom-6 right-6" showAfter={600} />
        </div>
    );
}
