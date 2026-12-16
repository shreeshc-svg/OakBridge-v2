import {
    LayoutDashboard,
    ScrollText,
    BookOpen,
    Gift,
    Package,
    ShoppingBag,
    Mail,
    Users,
    Tag,
    PackageCheck,
    FileText,
    Inbox,
    Image,
    Settings,
    Scale,
    LayoutTemplate,
    Navigation,
    Briefcase,
    Clapperboard,
    Tablet, ShieldAlert, Warehouse, MessageCircle, Megaphone, MailCheck, Globe, Library, Heart, Star, ListChecks, Images, Sparkles, GraduationCap } from "lucide-react";

/**
 * The admin sidebar, in default order — the single source of truth.
 *
 * AdminLayout renders it and AdminSettings reorders it. They used to keep
 * separate hardcoded copies, which silently drifted: three sections added later
 * (Bookstore Page, Book Page, E-Books) existed in the sidebar but not in the
 * reorder screen, so they could never be positioned and always sank to the
 * bottom. One list means that can't happen again.
 *
 * `to` doubles as the permission key via lib/rbac's sectionForPath.
 */
export const ADMIN_NAV = [
    { to: "/admin", end: true, label: "Dashboard", icon: LayoutDashboard },
    // `end`: Reviews lives at /admin/books/reviews (the Books permission covers
    // it), and Books must not also light up there.
    { to: "/admin/books", end: true, label: "Books", icon: BookOpen },
    { to: "/admin/books/reviews", label: "Reviews", icon: Star },
    { to: "/admin/hampers", label: "Gift Hampers", icon: Gift },
    { to: "/admin/packs", label: "Packs", icon: Package },
    { to: "/admin/inventory", label: "Inventory", icon: PackageCheck },
    { to: "/admin/warehouse", label: "Warehouse", icon: Warehouse },
    { to: "/admin/authors", label: "Authors", icon: Users },
    { to: "/admin/orders", label: "Orders", icon: ShoppingBag },
    { to: "/admin/whatsapp", label: "WhatsApp", icon: MessageCircle },
    // `end`: so Marketing is not also highlighted while on Email Manager below it.
    { to: "/admin/marketing", end: true, label: "Marketing", icon: Megaphone },
    // Lives under /admin/marketing/… so the Marketing permission covers it
    // (lib/rbac sectionForPath -> "marketing"; backend /api/admin/marketing/emails).
    { to: "/admin/marketing/emails", label: "Email Manager", icon: MailCheck },
    // Under /admin/marketing/… for the same reason: the Marketing permission covers it.
    { to: "/admin/marketing/wishlists", label: "Wishlists", icon: Heart },
    { to: "/admin/coupons", label: "Coupons & Promotions", icon: Tag },
    // `end`: Reading lists lives at /admin/pages/reading-lists (Pages permission).
    { to: "/admin/pages", end: true, label: "Pages", icon: LayoutTemplate },
    { to: "/admin/pages/reading-lists", label: "Reading lists", icon: ListChecks },
    { to: "/admin/pages/catalogues", label: "Catalogues", icon: FileText },
    // Photos + YouTube videos on /events (Pages permission via /admin/pages/…).
    { to: "/admin/pages/event-highlights", label: "Event highlights", icon: Images },
    { to: "/admin/page-bookstore", label: "Bookstore Page", icon: LayoutTemplate },
    { to: "/admin/page-book", label: "Book Page", icon: BookOpen },
    { to: "/admin/navigation", label: "Navigation", icon: Navigation },
    { to: "/admin/media", label: "Media Library", icon: Image },
    { to: "/admin/media-gallery", label: "Media & Gallery", icon: Clapperboard },
    { to: "/admin/ebooks", label: "E-Books", icon: Tablet },
    { to: "/admin/careers", label: "Careers", icon: Briefcase },
    // Academy workshops (workshops.py): the /academy workshop page, bookings, eReader codes.
    { to: "/admin/workshops", label: "Academy workshops", icon: GraduationCap },
    { to: "/admin/messages", label: "Messages", icon: Mail },
    { to: "/admin/submissions", label: "Submissions", icon: FileText },
    { to: "/admin/waitlists", label: "Waitlists", icon: Inbox },
    { to: "/admin/users", label: "Users", icon: Users },
    { to: "/admin/spam", label: "Spam", icon: ShieldAlert },
    // Asterisk AI (chat_log.py + chat_insights.py): customers' conversations and the
    // Insights tab. "asterisk-chats" section — super admins and people granted it.
    { to: "/admin/asterisk-chats", label: "Asterisk AI", icon: Sparkles },
    { to: "/admin/audit", label: "Audit Logs", icon: ScrollText },
    { to: "/admin/legal", label: "Legal", icon: Scale },
    { to: "/admin/settings", label: "Settings", icon: Settings },
];

/**
 * Apply a saved order, dropping entries that no longer exist and appending any
 * section added since the order was saved. Used by the sidebar and the reorder
 * editor so both always show the identical sequence.
 */
export const applyNavOrder = (savedOrder) => {
    const saved = Array.isArray(savedOrder) ? savedOrder : [];
    const byTo = Object.fromEntries(ADMIN_NAV.map((l) => [l.to, l]));
    const seen = new Set();
    const out = [];
    saved.forEach((to) => {
        if (byTo[to] && !seen.has(to)) {
            out.push(byTo[to]);
            seen.add(to);
        }
    });
    ADMIN_NAV.forEach((l) => {
        if (!seen.has(l.to)) out.push(l);
    });
    return out;
};

/**
 * The sidebar in collapsible groups (Dec 2026). Dashboard and Users stay
 * visible at the top; everything else sits in a group the admin opens and
 * closes. Every ADMIN_NAV entry is in exactly one place here
 * (scripts/test-admin-nav-groups.mjs holds that), so a new section that isn't
 * placed fails the test instead of silently vanishing from the sidebar.
 *
 * The saved order (admin_nav_order, super admins only) still applies — it
 * orders the links INSIDE each group; the groups themselves keep this order.
 */
// Asterisk AI sits on top too (Dec 2026): "a separate section for our AI
// chats, not hidden" — it was the last link inside the collapsed Inbox group.
export const NAV_TOP = ["/admin", "/admin/users", "/admin/asterisk-chats"];
export const NAV_GROUPS = [
    { key: "orders", label: "Orders & Stock", icon: ShoppingBag, items: ["/admin/orders", "/admin/inventory", "/admin/warehouse"] },
    { key: "catalogue", label: "Catalogue", icon: Library, items: ["/admin/books", "/admin/books/reviews", "/admin/ebooks", "/admin/packs", "/admin/hampers", "/admin/authors"] },
    { key: "marketing", label: "Marketing", icon: Megaphone, items: ["/admin/marketing", "/admin/marketing/emails", "/admin/marketing/wishlists", "/admin/whatsapp", "/admin/coupons", "/admin/waitlists"] },
    { key: "website", label: "Website", icon: Globe, items: ["/admin/pages", "/admin/pages/reading-lists", "/admin/pages/catalogues", "/admin/pages/event-highlights", "/admin/page-bookstore", "/admin/page-book", "/admin/navigation", "/admin/media", "/admin/media-gallery", "/admin/careers", "/admin/workshops", "/admin/legal"] },
    { key: "inbox", label: "Inbox", icon: Inbox, items: ["/admin/messages", "/admin/submissions", "/admin/spam"] },
    { key: "admin", label: "Admin", icon: Settings, items: ["/admin/audit", "/admin/settings"] },
];

/**
 * Sidebar sections in display order: top links, then each group with its
 * links in the saved order. `allow(link)` drops what this person can't open;
 * a group left empty is dropped. Ungrouped sections (none today) go last so
 * nothing ever disappears.
 */
export const groupedNav = (savedOrder, allow = () => true) => {
    const ordered = applyNavOrder(savedOrder).filter(allow);
    const byTo = Object.fromEntries(ordered.map((l) => [l.to, l]));
    const placed = new Set([...NAV_TOP, ...NAV_GROUPS.flatMap((g) => g.items)]);
    const out = NAV_TOP.filter((to) => byTo[to]).map((to) => ({ type: "link", link: byTo[to] }));
    NAV_GROUPS.forEach((g) => {
        const links = ordered.filter((l) => g.items.includes(l.to));
        if (links.length) out.push({ type: "group", ...g, links });
    });
    ordered.filter((l) => !placed.has(l.to)).forEach((l) => out.push({ type: "link", link: l }));
    return out;
};

/** The saved order flattened the way the sidebar shows it (top, then each group). */
export const flatNavOrder = (savedOrder) =>
    groupedNav(savedOrder).flatMap((sct) => (sct.type === "link" ? [sct.link.to] : sct.links.map((l) => l.to)));

/** Is this link the page we're on? Same rule NavLink uses (`end` = exact). */
export const linkActive = (l, pathname) => (l.end ? pathname === l.to : pathname === l.to || pathname.startsWith(`${l.to}/`));
