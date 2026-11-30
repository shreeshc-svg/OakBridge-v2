import React from "react";
import { Heart } from "lucide-react";
import { toast } from "sonner";
import { toggleWish, useWishlist } from "../lib/wishlist";
import { useHydrated } from "../lib/boot";

/*
 * The heart on a book card / book page (lib/wishlist.js). Empty on the
 * prerender and the hydrating render — the build can't know anybody's list —
 * and filled one frame later if the book is saved, so it never causes a
 * hydration mismatch (React #418).
 */
export default function WishlistHeart({ book, size = 16, className = "", withLabel = false }) {
    const list = useWishlist();
    const hydrated = useHydrated();
    const on = hydrated && list.includes(book.id);
    const click = async (e) => {
        e.preventDefault();
        e.stopPropagation();
        const now = await toggleWish(book.id);
        toast.success(now ? "Saved to your wishlist" : "Removed from your wishlist", {
            action: now ? { label: "View", onClick: () => { window.location.href = "/wishlist"; } } : undefined,
        });
    };
    return (
        <button
            type="button"
            onClick={click}
            aria-pressed={on}
            aria-label={on ? `Remove ${book.title} from your wishlist` : `Save ${book.title} to your wishlist`}
            title={on ? "In your wishlist" : "Save to wishlist"}
            data-testid={`wish-${book.id}`}
            className={`inline-flex items-center gap-1.5 transition-colors ${on ? "text-[#CC0033]" : "text-[#4B5563] hover:text-[#CC0033]"} ${className}`}
        >
            <Heart size={size} strokeWidth={1.5} fill={on ? "currentColor" : "none"} />
            {withLabel && <span className="text-xs font-medium">{on ? "Saved" : "Save"}</span>}
        </button>
    );
}
