import { FestiveLogo, HeaderLights } from "./Festive";
import React, { useEffect, useRef, useState } from "react";
import { Link, NavLink, useNavigate } from "react-router-dom";
import { ShoppingBag, Menu, X, User, LogOut, Search, Heart, Sparkles } from "lucide-react";
import { openAsterisk } from "./AskAsterisk";
import { useWishlist } from "../lib/wishlist";
import { navPill } from "../lib/navPill";
import { useCart } from "../context/CartContext";
import { useAuth } from "../context/AuthContext";
import CartSheet from "./CartSheet";
import SearchBox from "./SearchBox";
import { fetchCollection } from "../lib/api";
import { useBootState, useHydrated } from "../lib/boot";
import { useHrmAccess } from "../lib/hrmAccess";
import { useOosAccess } from "../lib/oos";
import {
    useGiftingFlyout,
    GiftingTrigger,
    GiftingPanel,
    GiftingDrawerSection,
} from "./GiftingFlyout";
import {
    useCategoryFlyout,
    CategoryTrigger,
    CategoryPanel,
    CategoryDrawerSection,
} from "./CategoryFlyout";

const DEFAULT_NAV = [
    { to: "/what-we-do", label: "What We Do" },
    // Carries the category flyout, on the same terms as Gifting below: named
    // explicitly here so a site with no saved site_nav still drops the menu.
    { to: "/books", label: "Bookstore", flyout: "categories" },
    // Directly after the Bookstore, because it is the same shelf in a different
    // format — not a separate part of the business like Events or Academy.
    { to: "/ebooks", label: "eBooks" },
    // Carries the hamper flyout. In DEFAULT_NAV as well as the saved menu,
    // because an install whose site_nav has no Gifting row would otherwise
    // render the trigger, the panel and the drawer section nowhere at all.
    { to: "/gifting", label: "Gifting", flyout: "hampers" },
    { to: "/events", label: "Events" },
    { to: "/academy", label: "Academy" },
    { to: "/digital-solutions", label: "Digital Solutions" },
    { to: "/authors", label: "Authors" },
    { to: "/media", label: "Media" },
    { to: "/about", label: "About" },
];

export default function Header() {
    const { count, setIsOpen } = useCart();
    const { isAuthenticated, isAdmin, user, logout } = useAuth();
    const hasHrm = useHrmAccess(user);
    const oosMe = useOosAccess(user);
    const [mobileOpen, setMobileOpen] = useState(false);
    const [searchOpen, setSearchOpen] = useState(false);
    /*
     * Scrolled past the very top? On the homepage, while the full-screen hero
     * is the first section, the header is drawn transparent over it (index.css,
     * "header over the hero"). That look is CSS-only — `body:has(.hx-top)` —
     * so the prerendered page and the first browser render agree (#418).
     * This flag only takes it back to the normal header: the moment the page
     * scrolls, or a menu/search panel opens. Starts false on both sides.
     */
    const [scrolled, setScrolled] = useState(false);
    useEffect(() => {
        let raf = 0;
        const read = () => {
            raf = 0;
            setScrolled(window.scrollY > 10);
        };
        const onScroll = () => { if (!raf) raf = requestAnimationFrame(read); };
        read();
        window.addEventListener("scroll", onScroll, { passive: true });
        return () => { window.removeEventListener("scroll", onScroll); cancelAnimationFrame(raf); };
    }, []);
    const [accountOpen, setAccountOpen] = useState(false);
    const [navItems, setNavItems] = useBootState("header:nav", DEFAULT_NAV);
    // The build renders with an empty cart; a returning visitor's count comes
    // from localStorage. Show the build's answer on the hydrating render.
    const hydrated = useHydrated();
    const badgeCount = hydrated ? count : 0;
    // Wishlist count: same rule — the build renders none.
    const wishIds = useWishlist();
    const wishCount = hydrated ? wishIds.length : 0;
    const fly = useGiftingFlyout();
    /*
     * Which nav link drops the hamper panel.
     *
     * The explicit `flyout` field is what Admin -> Navigation sets. The /gifting
     * fallback is deliberate: adding the link is a one-row change an admin can
     * make today, and it should work the moment they make it rather than
     * needing a second, non-obvious setting turned on as well.
     */
    /*
     * The kill switch.
     *
     * Both matchers below fall back to a conventional path, which means the
     * "No flyout" option in Admin → Navigation cannot turn either menu off:
     * blank is indistinguishable from never-set, and every saved menu row
     * already stores blank. So the dropdown offered a choice that silently did
     * nothing on exactly the two rows it mattered for. "off" is the explicit
     * value that beats the path fallback.
     */
    const flyoutOff = (n) => n?.flyout === "off";
    const hasGiftFlyout = (n) =>
        !flyoutOff(n) && (n?.flyout === "hampers" || n?.to === "/gifting");
    const cfly = useCategoryFlyout();
    /*
     * Which nav link drops the category panel. Same two-way match as Gifting:
     * the explicit `flyout` field from Admin → Navigation, or the conventional
     * path, so an existing saved menu — which has no `flyout` on its Bookstore
     * row, because the field did not exist when it was saved — still gets the
     * menu without anybody being told to go and set something.
     *
     * That fallback is not cosmetic here. A saved site_nav replaces DEFAULT_NAV
     * wholesale, so without it this feature would ship and appear to do nothing
     * on the live site.
     */
    const hasCategoryFlyout = (n) =>
        !flyoutOff(n) && (n?.flyout === "categories" || n?.to === "/books");
    const nav = useNavigate();
    const accountRef = useRef(null);

    /*
     * Close the account menu on an outside click rather than on the trigger's
     * blur. The old `onBlur` + setTimeout closed the menu 150ms after focus
     * left the button — so on any click slower than that, the <Link> unmounted
     * between mousedown and mouseup and the navigation never fired. Clicking
     * "Admin Dashboard" or "My Orders" appeared to do nothing, with no error.
     *
     * `mousedown` on the item still runs before this handler's own close, and
     * React Router's click handler fires on mouseup against a link that is
     * still mounted.
     */
    useEffect(() => {
        if (!accountOpen) return undefined;
        const onDown = (e) => {
            if (accountRef.current && !accountRef.current.contains(e.target)) {
                setAccountOpen(false);
            }
        };
        const onKey = (e) => e.key === "Escape" && setAccountOpen(false);
        document.addEventListener("mousedown", onDown);
        document.addEventListener("keydown", onKey);
        return () => {
            document.removeEventListener("mousedown", onDown);
            document.removeEventListener("keydown", onKey);
        };
    }, [accountOpen]);

    /*
     * Only one mega-panel at a time.
     *
     * Both are full-width boxes absolutely positioned at top-full, so two open
     * at once do not sit side by side — they stack on the same pixels. It is
     * reachable without trying: leaving Bookstore arms a 180ms close, and
     * arriving at Gifting arms a 120ms open, so a pointer moving between them
     * has a 60ms window where both are on screen.
     *
     * Closing rather than merely hiding, because close() also clears the other
     * menu's pending timers — a hidden panel with a live open timer comes back
     * on its own a moment later.
     */
    /* Destructured, because each hook returns a fresh object literal every
       render. Depending on `fly` rather than on `fly.close` would re-run these
       on every render and quietly cancel the other menu's pending open timer
       for as long as one panel stayed open. `close` is a useCallback with no
       deps, so it is stable and these fire only on an actual open. */
    const { close: closeGifting } = fly;
    const { close: closeCategories } = cfly;
    useEffect(() => {
        if (cfly.open) closeGifting();
    }, [cfly.open, closeGifting]);
    useEffect(() => {
        if (fly.open) closeCategories();
    }, [fly.open, closeCategories]);

    useEffect(() => {
        fetchCollection("site_nav")
            .then((d) => {
                const items = (d?.items || []).filter(
                    (n) => n && n.to && n.label && !n.hidden,
                );
                if (items.length) setNavItems(items);
            })
            .catch(() => {});
    }, [setNavItems]);


    return (
        <>
            {/* Solid white on phones, frosted glass from tablets up (Dec 2026).
                A backdrop blur on a sticky, full-width header re-blurs the page
                behind it on every repaint and scroll — on budget Android phones
                that was the bulk of each tap's "next paint" time, and Search
                Console flagged 162 mobile URLs for INP over 200 ms. */}
            <header
                data-testid="site-header"
                className={`hdr sticky top-0 z-40 border-b border-[#002B5C]/10 bg-white md:bg-[#FFFFFF]/85 md:backdrop-blur-xl ${scrolled || mobileOpen || searchOpen ? "is-solid" : ""}`}
            >
                <HeaderLights />
                {/* lg:px-10 (not 16) between 1024 and 1279px: those 48px are what let the
                    full row fit on small laptops; from xl it lines up with the page again. */}
                <div className="flex items-center justify-between gap-4 px-6 md:px-12 lg:px-10 xl:px-16 2xl:px-24 3xl:px-40 h-20">
                    <Link
                        to="/"
                        data-testid="brand-logo"
                        className="flex items-center flex-shrink-0"
                    >
                        <FestiveLogo>
                            <img
                                src="/logo.jpg"
                                alt="Oakbridge Publishing"
                                className="h-16 w-auto"
                            />
                        </FestiveLogo>
                    </Link>

                    {/* Desktop nav shows from lg (1024px). It used to be xl (1280px),
                        which meant a maximised 1280px window fell ~15px short once the
                        scrollbar was subtracted from the viewport — so the full nav
                        silently collapsed to the hamburger on common laptop screens. */}
                    <nav className="hidden lg:flex items-center gap-0.5 xl:gap-1">
                        {navItems.map((n) =>
                            hasGiftFlyout(n) ? (
                                <GiftingTrigger key={n.to} label={n.label} to={n.to} fly={fly} />
                            ) : hasCategoryFlyout(n) ? (
                                <CategoryTrigger key={n.to} label={n.label} to={n.to} fly={cfly} />
                            ) : (
                                <NavLink
                                    key={n.to}
                                    to={n.to}
                                    data-testid={`nav-${n.label.toLowerCase().replace(/\s+/g, "-")}`}
                                    className={({ isActive }) => navPill(isActive)}
                                >
                                    {n.label}
                                </NavLink>
                            ),
                        )}
                    </nav>

                    <div className="flex items-center gap-2 flex-shrink-0">
                        {/* Narrower search on laptops so the row fits (see Ask AI below). */}
                        <SearchBox className="hidden md:block w-36 lg:w-28 xl:w-44 2xl:w-52" />
                        {/* Ask AI (Dec 2026): opens Asterisk, our in-house AI agent.
                            Just the ✨ round button below 1536px, the "Ask AI" pill from 2xl.
                            It had the pill from 1280px, and on laptops (≈1024–1365px) the row
                            — logo, eight tabs, search, Ask AI, ♡, bag, account — came out wider
                            than the window: the account icon went off the edge and the whole
                            page scrolled sideways (seen live 16 Dec 2026). */}
                        <button
                            type="button"
                            onClick={() => openAsterisk(undefined, "header")}
                            data-testid="header-ask-ai"
                            aria-label="Ask AI — open Asterisk, Oakbridge's AI agent"
                            title="Ask AI"
                            className="hidden md:inline-flex flex-none items-center gap-1.5 rounded-full bg-[#002B5C] text-white p-2 2xl:pl-3 2xl:pr-3.5 2xl:py-1.5 text-sm font-medium hover:bg-[#0B4A8B] transition-colors"
                        >
                            <Sparkles size={15} strokeWidth={1.75} className="text-[#F59E0B]" aria-hidden="true" />
                            <span className="hidden 2xl:inline">Ask AI</span>
                        </button>
                        <Link
                            to="/wishlist"
                            data-testid="header-wishlist"
                            className="relative p-2 hover:bg-[#F5F7FA] transition-colors"
                            aria-label={wishCount ? `Wishlist, ${wishCount} saved` : "Wishlist"}
                        >
                            <Heart size={18} strokeWidth={1.5} />
                            {wishCount > 0 && (
                                <span className="absolute -top-0.5 -right-0.5 bg-[#002B5C] text-white text-[10px] font-mono min-w-[16px] h-[16px] px-1 flex items-center justify-center">
                                    {wishCount}
                                </span>
                            )}
                        </Link>
                        <button
                            onClick={() => setIsOpen(true)}
                            data-testid="open-cart-button"
                            className="relative p-2 hover:bg-[#F5F7FA] transition-colors"
                            aria-label="Open cart"
                        >
                            <ShoppingBag size={18} strokeWidth={1.5} />
                            {badgeCount > 0 && (
                                <span
                                    data-testid="cart-count-badge"
                                    className="absolute -top-0.5 -right-0.5 bg-[#CC0033] text-white text-[10px] font-mono min-w-[16px] h-[16px] px-1 flex items-center justify-center"
                                >
                                    {badgeCount}
                                </span>
                            )}
                        </button>

                        {/* Account */}
                        {isAuthenticated ? (
                            <div className="relative hidden md:block" ref={accountRef}>
                                <button
                                    onClick={() => setAccountOpen((o) => !o)}
                                    data-testid="header-account-button"
                                    aria-haspopup="menu"
                                    aria-expanded={accountOpen}
                                    className="p-2 hover:bg-[#F5F7FA] transition-colors"
                                    aria-label="Account"
                                >
                                    <User size={18} strokeWidth={1.5} />
                                </button>
                                {accountOpen && (
                                    <div className="absolute right-0 mt-1 w-56 bg-white border border-[#002B5C] shadow-xl z-50">
                                        <div className="px-4 py-3 border-b border-[#E5E7EB]">
                                            <div className="font-serif text-base text-[#002B5C] leading-tight">
                                                {user.name}
                                            </div>
                                            <div className="text-xs text-[#4B5563]">
                                                {user.email}
                                            </div>
                                        </div>
                                        <Link
                                            to="/account"
                                            onClick={() => setAccountOpen(false)}
                                            data-testid="header-my-account-link"
                                            className="block px-4 py-2 text-sm hover:bg-[#F5F7FA]"
                                        >
                                            My Orders
                                        </Link>
                                        {hasHrm && (
                                            <Link
                                                to="/hrm"
                                                onClick={() => setAccountOpen(false)}
                                                data-testid="header-hrm-link"
                                                className="block px-4 py-2 text-sm hover:bg-[#F5F7FA] text-[#002B5C] font-medium"
                                            >
                                                My HRM
                                            </Link>
                                        )}
                                        {oosMe && (
                                            <Link
                                                to="/oos"
                                                onClick={() => setAccountOpen(false)}
                                                data-testid="header-oos-link"
                                                className="block px-4 py-2 text-sm hover:bg-[#F5F7FA] text-[#002B5C] font-medium"
                                            >
                                                My OOS
                                            </Link>
                                        )}
                                        {isAdmin && (
                                            <Link
                                                to="/admin"
                                                onClick={() => setAccountOpen(false)}
                                                data-testid="header-admin-link"
                                                className="block px-4 py-2 text-sm hover:bg-[#F5F7FA] text-[#CC0033]"
                                            >
                                                Admin Dashboard
                                            </Link>
                                        )}
                                        <button
                                            onClick={() => {
                                                setAccountOpen(false);
                                                logout();
                                                nav("/");
                                            }}
                                            data-testid="header-logout"
                                            className="w-full text-left px-4 py-2 text-sm hover:bg-[#F5F7FA] inline-flex items-center gap-2 border-t border-[#E5E7EB]"
                                        >
                                            <LogOut size={12} strokeWidth={1.5} /> Sign out
                                        </button>
                                    </div>
                                )}
                            </div>
                        ) : (
                            /* Signed out: the person icon below 1280px, "Sign in" from xl — the
                               word was the widest thing in the row and, at 1024–1100px, pushed
                               the header past the window edge (measured live, 16 Dec 2026). */
                            <Link
                                to="/login"
                                data-testid="header-login-link"
                                aria-label="Sign in"
                                title="Sign in"
                                className="hidden md:inline-flex items-center p-2 text-sm font-medium hover:text-[#CC0033]"
                            >
                                <User size={18} strokeWidth={1.5} className="xl:hidden" aria-hidden="true" />
                                <span className="hidden xl:inline">Sign in</span>
                            </Link>
                        )}

                        {/* Phones hide the inline search box, so without this there was
                            no way to search from the header at all. */}
                        <button
                            onClick={() => {
                                setSearchOpen((o) => !o);
                                setMobileOpen(false);
                            }}
                            data-testid="mobile-search-toggle"
                            aria-label={searchOpen ? "Close search" : "Search"}
                            aria-expanded={searchOpen}
                            className="md:hidden p-2 hover:bg-[#F5F7FA]"
                        >
                            {searchOpen ? <X size={18} strokeWidth={1.5} /> : <Search size={18} strokeWidth={1.5} />}
                        </button>

                        <button
                            onClick={() => {
                                setMobileOpen(!mobileOpen);
                                setSearchOpen(false);
                            }}
                            data-testid="mobile-menu-toggle"
                            className="lg:hidden p-2 hover:bg-[#F5F7FA]"
                            aria-label="Menu"
                        >
                            {mobileOpen ? (
                                <X size={18} strokeWidth={1.5} />
                            ) : (
                                <Menu size={18} strokeWidth={1.5} />
                            )}
                        </button>
                    </div>
                </div>

                {/*
                  * The panel is a child of <header>, NOT of <nav>.
                  *
                  * The header is `sticky`, which is a positioned value, so it is
                  * the containing block for this absolute box and `left-0
                  * right-0` resolves to the full page width. Putting it inside
                  * the nav — next to the link it belongs to — would anchor it to
                  * the 55px-wide word "Gifting" and every card would spill out.
                  * That is the fault this placement exists to avoid.
                  */}
                <GiftingPanel fly={fly} />
                {/* Same placement rule, same reason — a child of <header>, not
                    of <nav>. Only one of the two is ever visible; see the
                    mutual-close effects above. */}
                <CategoryPanel fly={cfly} />

                {searchOpen && (
                    <div className="md:hidden border-t border-[#002B5C]/10 bg-white px-6 py-3" data-testid="mobile-search-row">
                        <SearchBox className="w-full" autoFocus onNavigate={() => setSearchOpen(false)} />
                    </div>
                )}

                {mobileOpen && (
                    <div className="lg:hidden border-t border-[#002B5C]/10 bg-[#FFFFFF]">
                        <nav className="flex flex-col px-6 py-4 gap-3">
                            <button
                                type="button"
                                onClick={() => { setMobileOpen(false); openAsterisk(undefined, "menu"); }}
                                data-testid="mobile-ask-ai"
                                className="self-start inline-flex items-center gap-2 rounded-full bg-[#002B5C] text-white px-4 py-2 text-sm font-medium"
                            >
                                <Sparkles size={15} strokeWidth={1.75} className="text-[#F59E0B]" aria-hidden="true" />
                                Ask Asterisk — our AI agent
                            </button>
                            {navItems.map((n) =>
                                hasGiftFlyout(n) ? (
                                    <GiftingDrawerSection
                                        key={n.to}
                                        label={n.label}
                                        to={n.to}
                                        fly={fly}
                                        onNavigate={() => setMobileOpen(false)}
                                    />
                                ) : hasCategoryFlyout(n) ? (
                                    <CategoryDrawerSection
                                        key={n.to}
                                        label={n.label}
                                        to={n.to}
                                        fly={cfly}
                                        onNavigate={() => setMobileOpen(false)}
                                    />
                                ) : (
                                    <NavLink
                                        key={n.to}
                                        to={n.to}
                                        onClick={() => setMobileOpen(false)}
                                        data-testid={`mobile-nav-${n.label.toLowerCase().replace(/\s+/g, "-")}`}
                                        className="text-base font-medium text-[#002B5C] py-1.5"
                                    >
                                        {n.label}
                                    </NavLink>
                                ),
                            )}
                            {isAuthenticated ? (
                                <>
                                    <NavLink
                                        to="/account"
                                        onClick={() => setMobileOpen(false)}
                                        className="text-base font-medium text-[#002B5C] py-1.5"
                                    >
                                        My Account
                                    </NavLink>
                                    {hasHrm && (
                                        <NavLink
                                            to="/hrm"
                                            onClick={() => setMobileOpen(false)}
                                            className="text-base font-medium text-[#002B5C] py-1.5"
                                        >
                                            My HRM
                                        </NavLink>
                                    )}
                                    {oosMe && (
                                        <NavLink
                                            to="/oos"
                                            onClick={() => setMobileOpen(false)}
                                            className="text-base font-medium text-[#002B5C] py-1.5"
                                        >
                                            My OOS
                                        </NavLink>
                                    )}
                                    {isAdmin && (
                                        <NavLink
                                            to="/admin"
                                            onClick={() => setMobileOpen(false)}
                                            className="text-base font-medium text-[#CC0033] py-1.5"
                                        >
                                            Admin
                                        </NavLink>
                                    )}
                                </>
                            ) : (
                                <NavLink
                                    to="/login"
                                    onClick={() => setMobileOpen(false)}
                                    className="text-base font-medium text-[#002B5C] py-1.5"
                                >
                                    Sign in
                                </NavLink>
                            )}
                            <SearchBox
                                className="mt-2"
                                inputClassName="h-10"
                                placeholder="Search books"
                                onNavigate={() => setMobileOpen(false)}
                            />
                        </nav>
                    </div>
                )}
            </header>
            <CartSheet />
        </>
    );
}
