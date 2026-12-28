/**
 * Admin section permissions — mirrors backend/rbac.py.
 *
 * The backend is the real gate; this copy lets the UI hide what a user cannot
 * open instead of showing sections that 403 on click.
 *
 * Keep SECTIONS / ROLE_PRESETS in sync with backend/rbac.py.
 */

export const SECTIONS = [
    "dashboard",
    "books",
    "hampers",
    "packs",
    "inventory",
    "warehouse",
    "authors",
    "page-bookstore",
    "page-book",
    "pages",
    "navigation",
    "media",
    "media-gallery",
    "ebooks",
    "careers",
    "workshops",
    "orders",
    "whatsapp",
    "marketing",
    // Not a page: an extra right inside Marketing → Settings, the Sender box.
    "marketing-sender",
    "coupons",
    "messages",
    "submissions",
    "waitlists",
    "spam",
    "asterisk-chats",
    "audit",
    "users",
    "legal",
    "settings",
];

export const SECTION_LABELS = {
    dashboard: "Dashboard",
    books: "Books",
    hampers: "Gift Hampers",
    packs: "Packs",
    inventory: "Inventory",
    warehouse: "Warehouse",
    authors: "Authors",
    "page-bookstore": "Bookstore Page",
    "page-book": "Book Page",
    pages: "Pages",
    navigation: "Navigation",
    media: "Media Library",
    "media-gallery": "Media & Gallery",
    ebooks: "E-Books",
    careers: "Careers",
    workshops: "Academy workshops",
    orders: "Orders",
    whatsapp: "WhatsApp",
    marketing: "Marketing",
    "marketing-sender": "Marketing: edit sender details",
    coupons: "Coupons & Promotions",
    messages: "Messages",
    submissions: "Submissions",
    waitlists: "Waitlists",
    spam: "Spam",
    "asterisk-chats": "Asterisk AI",
    audit: "Audit Logs",
    users: "Users",
    legal: "Legal",
    settings: "Settings",
};

/** Grouping for the permission picker only — not a security boundary. */
export const SECTION_GROUPS = [
    // Dashboard became tickable (Nov 2026): it shows sales, revenue and the
    // search report, which not every staff member should see.
    { label: "Overview", sections: ["dashboard"] },
    { label: "Catalogue", sections: ["books", "hampers", "packs", "authors", "inventory", "warehouse"] },
    {
        label: "Site content",
        sections: ["pages", "navigation", "media", "media-gallery", "careers", "page-bookstore", "page-book", "ebooks", "workshops"],
    },
    { label: "Fulfilment", sections: ["orders", "whatsapp", "coupons"] },
    { label: "Marketing", sections: ["marketing", "marketing-sender"] },
    { label: "Enquiries", sections: ["messages", "submissions", "waitlists", "spam", "asterisk-chats"] },
    { label: "Governance", sections: ["users", "audit", "legal", "settings"] },
];

/**
 * These six write through shared endpoints (site-content / collections /
 * settings), so unticking one hides it but cannot fully isolate it from the
 * others. Surfaced in the UI rather than quietly overpromising.
 */
export const SHARED_CONTENT_SECTIONS = [
    "pages",
    "navigation",
    "media-gallery",
    "careers",
    "page-bookstore",
    "page-book",
    "ebooks",
    // Hampers saves its banner and /gifting copy through settings, so it is in
    // the same bundle and cannot be fully isolated from the screens above.
    "hampers",
];

export const ROLE_PRESETS = {
    superadmin: SECTIONS,
    admin: SECTIONS,
    // Asterisk chats: customers' conversations — super admins and people granted it only.
    manager: SECTIONS.filter((s) => !["users", "legal", "settings", "asterisk-chats", "marketing-sender"].includes(s)),
    editor: [
        "dashboard", "books", "authors", "pages", "navigation",
        "media", "media-gallery", "careers", "page-bookstore", "page-book", "ebooks",
    ],
    fulfilment: [
        "dashboard", "inventory", "warehouse", "orders", "whatsapp", "coupons",
        "messages", "submissions", "waitlists",
    ],
    // The warehouse person: the phone screen at /warehouse and nothing else.
    warehouse: ["warehouse"],
};

export const ROLE_LABELS = {
    superadmin: "Superadmin — full access, manages users",
    admin: "Admin (legacy) — same as superadmin",
    manager: "Manager — everything except users, legal and settings",
    editor: "Editor — site content, media and catalogue",
    fulfilment: "Fulfilment — orders, stock and enquiries",
    warehouse: "Warehouse — the warehouse phone screen only",
    customer: "Customer — no admin access",
};

export const ADMIN_ROLES = Object.keys(ROLE_PRESETS);

export const isSuperadmin = (role) => role === "superadmin" || role === "admin";

/** Sidebar path -> section key. "/admin" is the dashboard. */
export const sectionForPath = (path) => {
    if (!path || path === "/admin" || path === "/admin/") return "dashboard";
    return path.replace(/^\/admin\//, "").split("/")[0];
};

/** A user's sections: explicit list if set, else the role preset. */
/**
 * May this person delete records?
 *
 * Only superadmin and the legacy admin role, whatever sections anybody else
 * holds. Access to a section means read and write: a fulfilment user edits an
 * order, an editor rewrites a book — neither destroys one.
 *
 * The server enforces the same rule on the request method, so this is only
 * about not showing somebody a button that would refuse them. It is not the
 * protection.
 */
export const canDelete = (user) => isSuperadmin(user?.role);

/** May edit the Sender box in Marketing → Settings (granted per person in Admin → Users). */
export const canEditSender = (user) => effectiveSections(user).includes("marketing-sender");

export const effectiveSections = (user) => {
    if (!user) return [];
    if (isSuperadmin(user.role)) return SECTIONS;
    if (Array.isArray(user.sections)) return user.sections.filter((s) => SECTIONS.includes(s));
    return ROLE_PRESETS[user.role] || [];
};

/*
 * The superadmin short-circuit mirrors backend can_path, and its absence is
 * what actually hid the Spam page.
 *
 * "spam" was missing from SECTIONS in both files. On the backend that was
 * invisible, because can_path answers True for a superadmin before it ever
 * looks a section up. Here the same user fell through to a membership test
 * against a list that did not contain the key — so the link was filtered out
 * of the sidebar for everyone, including the account that owns the site, while
 * the reorder screen (which applies no permissions) went on listing it.
 *
 * Matching the backend means an unmapped section can no longer make a page
 * vanish for the person able to fix it. The sanity gate catches the mapping
 * itself.
 */
export const canPath = (user, path) => {
    if (isSuperadmin(user?.role)) return true;
    return effectiveSections(user).includes(sectionForPath(path));
};
