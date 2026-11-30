import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Heart } from "lucide-react";
import { api, formatINR, mediaUrl } from "../lib/api";
import { useWishlist, toggleWish } from "../lib/wishlist";
import { useCart } from "../context/CartContext";
import { useHydrated } from "../lib/boot";

/* /wishlist — the books a reader hearted (lib/wishlist.js). Works for guests. */
export default function Wishlist() {
    const ids = useWishlist();
    const hydrated = useHydrated();
    const { addItem } = useCart();
    const [books, setBooks] = useState(null);
    const key = ids.join(",");
    useEffect(() => {
        if (!hydrated) return;
        if (!key) { setBooks([]); return; }
        api.get("/wishlist/books", { params: { ids: key } }).then((r) => setBooks(r.data || [])).catch(() => setBooks([]));
    }, [key, hydrated]);
    const avail = (b) => (Number(b.stock) > 0) || b.coming_soon || b.pod;
    return (
        <div className="px-6 md:px-12 lg:px-16 2xl:px-24 3xl:px-40 py-10 md:py-16" data-testid="wishlist-page">
            <div className="overline">Your wishlist</div>
            <h1 className="font-serif text-3xl md:text-5xl text-[#002B5C] mt-2">Saved for later</h1>
            <p className="text-sm text-[#4B5563] mt-3 max-w-xl">Books you&rsquo;ve hearted. Sign in to keep them on every device.</p>
            {!books ? <p className="mt-10 text-sm text-[#4B5563]">Loading…</p> : !books.length ? (
                <div className="mt-10 border border-[#E5E7EB] p-8 max-w-xl">
                    <Heart size={22} strokeWidth={1.5} className="text-[#CC0033]" />
                    <p className="mt-3 text-[#002B5C]">Nothing saved yet. Tap the heart on any book to keep it here.</p>
                    <Link to="/books" className="inline-block mt-4 text-sm border-b border-[#002B5C]">Browse the bookstore →</Link>
                </div>
            ) : (
                <ul className="mt-10 divide-y divide-[#E5E7EB] border-y border-[#E5E7EB]">
                    {books.map((b) => (
                        <li key={b.id} className="flex gap-4 py-4 items-center" data-testid={`wishlist-row-${b.id}`}>
                            <Link to={`/books/${b.id}`} className="w-16 flex-shrink-0">
                                {b.cover_image ? <img src={mediaUrl(b.cover_image)} alt="" className="w-16 h-auto border border-[#E5E7EB]" loading="lazy" /> : <div className="w-16 h-24 bg-[#F5F7FA]" />}
                            </Link>
                            <div className="flex-1 min-w-0">
                                <Link to={`/books/${b.id}`} className="font-serif text-lg text-[#002B5C] leading-snug hover:underline">{b.title}</Link>
                                <div className="text-xs text-[#4B5563] mt-0.5">{b.author}{b.binding ? ` · ${b.binding}` : ""}</div>
                                <div className="mt-1 text-sm">
                                    <span className="font-serif text-[#002B5C]">{formatINR(b.price)}</span>
                                    {b.original_price > b.price && <span className="ml-2 text-xs line-through text-[#6B7280]">{formatINR(b.original_price)}</span>}
                                    <span className={`ml-3 text-xs ${avail(b) ? "text-[#15803D]" : "text-[#CC0033]"}`}>{avail(b) ? (b.coming_soon ? "Pre-order" : "In stock · free delivery") : "Out of stock"}</span>
                                </div>
                            </div>
                            <div className="flex flex-col items-end gap-2">
                                {avail(b) && <button type="button" onClick={() => addItem(b)} className="bg-[#002B5C] text-white text-xs px-3 py-2">{b.coming_soon ? "Pre-order" : "Add to cart"}</button>}
                                <button type="button" onClick={() => toggleWish(b.id)} className="text-xs text-[#4B5563] underline">Remove</button>
                            </div>
                        </li>
                    ))}
                </ul>
            )}
        </div>
    );
}
