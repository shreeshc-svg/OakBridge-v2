/*
 * Header menu tabs as soft pills (Dec 2026): the page you're on (or the open
 * flyout) gets a light navy-tinted pill, others show one on hover. Shared by
 * Header, CategoryFlyout and GiftingFlyout so every tab looks the same.
 * Horizontal padding is small at lg (1024px) so eight tabs plus search still
 * fit on one line — and only reaches full size at 2xl (1536px): with the Ask AI
 * button in the row, px-3 from 1280px pushed the header past the window edge
 * on laptops (Dec 2026).
 */
export const navPill = (active) =>
    `inline-flex items-center text-[13px] xl:text-sm font-medium whitespace-nowrap rounded-full px-2 xl:px-2.5 2xl:px-3 py-1.5 transition-colors ${
        active ? "bg-[#E8EDF5] text-[#002B5C]" : "text-[#4B5563] hover:text-[#002B5C] hover:bg-[#F2F4F8]"
    }`;

/** Is `to` the current section? Same rule as NavLink (exact or a sub-path). */
export const onSection = (pathname, to) => !!to && to !== "/" && (pathname === to || pathname.startsWith(`${to}/`));
