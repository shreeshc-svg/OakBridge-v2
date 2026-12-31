import { PodCartNote } from "../components/PodBits";
import { PromoCartLine, PromoHint } from "../components/PromoBits";
import React from "react";
import Breadcrumbs from "../components/Breadcrumbs";
import { Link, useNavigate } from "react-router-dom";
import { Minus, Plus, Trash2, ArrowRight } from "lucide-react";
import { useCart } from "../context/CartContext";
import { formatINR, mediaUrl, shippingPromise } from "../lib/api";
import VerifyNotice from "../components/VerifyNotice";

export default function Cart() {
    const nav = useNavigate();
    const proceedToCheckout = () => nav("/checkout");   // no account needed (31 Dec 2026)
    const {
        items,
        itemKey,
        updateQty,
        removeItem,
        subtotal,
        coupon,
        shipping,
        tax,
        total,
        settings,
    } = useCart();

    return (
        <div data-testid="cart-page" className="px-6 md:px-12 lg:px-16 2xl:px-24 3xl:px-40 py-8 md:py-16">
            <Breadcrumbs inset items={[{ label: "Cart" }]} />
            <div className="overline">Your Order</div>
            <h1 className="font-serif text-4xl md:text-6xl mt-3 md:mt-4 text-[#002B5C] leading-none">
                Shopping Cart
            </h1>

            {items.length === 0 ? (
                <div className="mt-16 border border-dashed border-[#E5E7EB] py-24 text-center">
                    <h2 className="font-serif text-3xl text-[#002B5C]">
                        Your cart is empty.
                    </h2>
                    <p className="text-sm text-[#4B5563] mt-2">
                        Explore the catalogue to find your next read.
                    </p>
                    <Link
                        to="/books"
                        data-testid="cart-page-browse-link"
                        className="mt-8 inline-flex items-center gap-2 bg-[#002B5C] text-[#FFFFFF] px-7 py-4 text-sm font-medium"
                    >
                        Browse Bookstore
                    </Link>
                </div>
            ) : (
                <div className="mt-7 md:mt-12 grid grid-cols-1 lg:grid-cols-12 gap-12">
                    <div className="lg:col-span-8">
                        <div className="hidden md:grid grid-cols-12 gap-4 border-b border-[#002B5C] pb-3 text-xs font-mono uppercase tracking-widest text-[#4B5563]">
                            <div className="col-span-6">Title</div>
                            <div className="col-span-2">Qty</div>
                            <div className="col-span-3 text-right">Total</div>
                            <div className="col-span-1"></div>
                        </div>
                        {items.map((i) => (
                            <div
                                key={itemKey(i)}
                                data-testid={`cart-row-${i.book_id}`}
                                /* Phones: the book across the whole row, then quantity, total and remove
                                   under it. Twelve columns at 390px left the title one word wide. */
                                className="flex flex-wrap items-center gap-4 md:grid md:grid-cols-12 py-6 border-b border-[#E5E7EB]"
                            >
                                <div className="w-full md:w-auto md:col-span-6 flex gap-4">
                                    <img
                                        src={mediaUrl(i.cover_image)}
                                        alt={i.title}
                                        className="w-20 h-28 flex-shrink-0 object-cover border border-[#E5E7EB]"
                                    />
                                    <div>
                                        <Link
                                            to={`/books/${i.book_id}`}
                                            className="font-serif text-lg text-[#002B5C] hover:text-[#CC0033]"
                                        >
                                            {i.title}
                                        </Link>
                                        <p className="text-xs text-[#4B5563] mt-1">
                                            {i.format ? `${i.format} · ` : ""}{i.author}
                                        </p>
                                        <p className="text-xs font-mono text-[#4B5563] mt-2">
                                            {formatINR(i.price)} each
                                        </p>
                                    </div>
                                </div>
                                <div className="md:col-span-2">
                                    <div className="flex items-center border border-[#E5E7EB] bg-white w-fit">
                                        <button
                                            onClick={() =>
                                                updateQty(itemKey(i), i.quantity - 1)
                                            }
                                            data-testid={`cart-page-decrement-${i.book_id}`}
                                            aria-label="One fewer"
                                            className="px-3.5 py-3 md:px-2 md:py-1 hover:bg-[#F5F7FA]"
                                        >
                                            <Minus size={12} strokeWidth={1.5} />
                                        </button>
                                        <span className="px-3 text-sm font-mono min-w-[28px] text-center">
                                            {i.quantity}
                                        </span>
                                        <button
                                            onClick={() =>
                                                updateQty(itemKey(i), i.quantity + 1)
                                            }
                                            data-testid={`cart-page-increment-${i.book_id}`}
                                            aria-label="One more"
                                            className="px-3.5 py-3 md:px-2 md:py-1 hover:bg-[#F5F7FA]"
                                        >
                                            <Plus size={12} strokeWidth={1.5} />
                                        </button>
                                    </div>
                                </div>
                                <div data-keep-clear className="ml-auto md:ml-0 md:col-span-3 text-right font-serif text-xl text-[#002B5C]">
                                    {formatINR(i.price * i.quantity)}
                                </div>
                                <div className="md:col-span-1 text-right">
                                    <button
                                        onClick={() => removeItem(itemKey(i))}
                                        data-testid={`cart-page-remove-${i.book_id}`}
                                        aria-label={`Remove ${i.title}`}
                                        className="p-2.5 -mr-2.5 md:p-0 md:mr-0 text-[#4B5563] hover:text-[#CC0033]"
                                    >
                                        <Trash2 size={16} strokeWidth={1.5} />
                                    </button>
                                </div>
                            </div>
                        ))}
                    </div>

                    <aside className="lg:col-span-4">
                        <div className="sticky top-24 border border-[#002B5C] p-6 md:p-8 bg-white">
                            <div className="overline">Summary</div>
                            <h3 className="font-serif text-3xl mt-2 text-[#002B5C]">
                                Order total
                            </h3>

                            <dl className="mt-6 space-y-3 text-sm">
                                <div className="flex justify-between">
                                    <dt className="text-[#4B5563]">Subtotal</dt>
                                    <dd
                                        data-testid="summary-subtotal"
                                        className="font-mono text-[#002B5C]"
                                    >
                                        {formatINR(subtotal)}
                                    </dd>
                                </div>
                                <PromoCartLine coupon={coupon} />
                                <PromoHint />
                                <PodCartNote />
                                <div className="flex justify-between">
                                    <dt className="text-[#4B5563]">Shipping</dt>
                                    <dd className="font-mono text-[#002B5C]">
                                        {shipping === 0 ? <span className="text-[#15803D] font-semibold">FREE</span> : formatINR(shipping)}
                                    </dd>
                                </div>
                                <div className="flex justify-between">
                                    {/* The rate comes from the same tax_percent setting the
                                        amount beside it is calculated from. It used to be the
                                        literal "(5%)", so with the rate set to 0 the cart told
                                        customers they were being charged 5% while charging them
                                        nothing — and changing the rate in Settings would have
                                        left the old number on screen.

                                        Number() first: the setting can arrive as the string "0",
                                        which is truthy, so a bare > 0 test still prints "(0%)". */}
                                    <dt className="text-[#4B5563]">
                                        Tax
                                        {Number(settings?.tax_percent) > 0
                                            ? ` (${Number(settings.tax_percent)}%)`
                                            : ""}
                                    </dt>
                                    <dd className="font-mono text-[#002B5C]">
                                        {formatINR(tax)}
                                    </dd>
                                </div>
                            </dl>
                            <div data-keep-clear className="mt-5 pt-5 border-t border-[#E5E7EB] flex justify-between items-baseline">
                                <span className="overline">Total</span>
                                <span
                                    data-testid="summary-total"
                                    className="font-serif text-3xl text-[#002B5C]"
                                >
                                    {formatINR(total)}
                                </span>
                            </div>
                            <VerifyNotice className="mt-6" />
                            <button
                                type="button"
                                onClick={proceedToCheckout}
                                data-testid="cart-page-checkout-button"
                                className="mt-6 inline-flex items-center justify-center gap-2 w-full bg-[#002B5C] text-[#FFFFFF] py-4 text-sm font-medium hover:bg-[#001F42] transition-colors"
                            >
                                Proceed to Checkout
                                <ArrowRight size={14} strokeWidth={1.5} />
                            </button>
                            <p className="text-xs text-[#4B5563] text-center mt-3 font-mono">
                                {shippingPromise(settings)}
                            </p>
                        </div>
                    </aside>
                </div>
            )}
        </div>
    );
}
