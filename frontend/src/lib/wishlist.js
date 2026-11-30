import { useEffect, useState } from "react";
import { api } from "./api";

/*
 * The wishlist (heart) — Dec 2026. backend/wishlist.py has the server side.
 *
 * The browser's list is what every heart reads, so a tap fills instantly and a
 * guest needs no account: it lives in localStorage and nothing about them is
 * sent anywhere. Signed in, every tap is also saved to the account, and at
 * sign-in the browser's list is merged into the account's (WishlistSync in
 * Layout) — so the hearts follow the reader to their phone.
 *
 * Signing out clears the browser copy: on a shared computer the next person
 * must not see (or add to) somebody else's list.
 */
const KEY = "oakbridge_wishlist_v1";
const listeners = new Set();
let ids = null;
let signedIn = false;

function load() {
    if (ids) return ids;
    try {
        const v = JSON.parse(localStorage.getItem(KEY) || "[]");
        ids = Array.isArray(v) ? v.filter((x) => typeof x === "string").slice(0, 200) : [];
    } catch {
        ids = [];
    }
    return ids;
}

function save(next) {
    ids = next;
    try {
        localStorage.setItem(KEY, JSON.stringify(next));
    } catch {
        /* storage blocked: the list still works until the tab closes */
    }
    listeners.forEach((f) => f());
}

export const wishlistIds = () => load();
export const isWished = (id) => load().includes(id);

/** Add or remove; returns true when the book is now on the list. */
export async function toggleWish(id) {
    const on = !isWished(id);
    save(on ? [id, ...load().filter((x) => x !== id)] : load().filter((x) => x !== id));
    if (signedIn) {
        try {
            await (on ? api.put(`/my/wishlist/${encodeURIComponent(id)}`) : api.delete(`/my/wishlist/${encodeURIComponent(id)}`));
        } catch {
            /* kept in the browser; the next sign-in merge sends it */
        }
    }
    return on;
}

/** Called by WishlistSync when the signed-in user changes. */
export async function syncWishlist(user) {
    if (user && user.id) {
        signedIn = true;
        try {
            const r = await api.post("/my/wishlist/merge", { book_ids: load() });
            save(Array.isArray(r.data?.book_ids) ? r.data.book_ids : load());
        } catch {
            /* offline or a blip: keep the browser list */
        }
    } else if (signedIn) {
        signedIn = false;
        save([]);
    }
}

/** Re-renders when the list changes (this tab). */
export function useWishlist() {
    const [, tick] = useState(0);
    useEffect(() => {
        const f = () => tick((n) => n + 1);
        listeners.add(f);
        const onStorage = (e) => {
            if (e.key === KEY) {
                ids = null;
                f();
            }
        };
        window.addEventListener("storage", onStorage);
        return () => {
            listeners.delete(f);
            window.removeEventListener("storage", onStorage);
        };
    }, []);
    return load();
}
