import { PodCartNote, PodAck } from "../components/PodBits";
import { PromoCartLine, PromoHint } from "../components/PromoBits";
import React, { useEffect, useState } from "react";
import Breadcrumbs from "../components/Breadcrumbs";
import { Link, useNavigate } from "react-router-dom";
import { CheckCircle2 } from "lucide-react";
import { useCart } from "../context/CartContext";
import {
    createOrder,
    createPaymentOrder,
    formatApiError,
    formatINR,
    validateCoupon,
    verifyPayment, verifyOtp, resendOtp, mediaUrl } from "../lib/api";
import { useAuth } from "../context/AuthContext";
import { track } from "../lib/analytics";
import { readAttribution, trackStep } from "../lib/attribution";
import { API } from "../lib/api";
import { toast } from "sonner";
import { loadRazorpay } from "../lib/razorpay";

const FIELDS = [
    { name: "full_name", ac: "name", label: "Full Name", type: "text", required: true, col: 2 },
    { name: "email", ac: "email", label: "Email", type: "email", required: true, col: 1 },
    { name: "phone", ac: "tel", label: "Phone", type: "tel", required: true, col: 1 },
    { name: "address_line1", ac: "address-line1", label: "Address Line 1", type: "text", required: true, col: 2 },
    { name: "address_line2", ac: "address-line2", label: "Address Line 2 (optional)", type: "text", required: false, col: 2 },
    { name: "city", ac: "address-level2", label: "City", type: "text", required: true, col: 1 },
    { name: "state", ac: "address-level1", label: "State", type: "text", required: true, col: 1 },
    { name: "pincode", ac: "postal-code", label: "Pincode", type: "text", required: true, col: 1 },
];

/*
 * The same shape again for the parcel's destination.
 *
 * Built from one list rather than eight hand-written inputs so the gift address
 * cannot drift from the billing one -- the iOS 16px rule, the testids and the
 * two-column layout all come along automatically, and a field added above is a
 * field added here.
 */
const DELIVERY_FIELDS = FIELDS.filter((f) => f.name !== "email").map((f) => ({
    ...f,
    name: f.name === "full_name" ? "delivery_name" : `delivery_${f.name}`,
    label: f.name === "full_name" ? "Recipient's name" : f.label,
}));

/*
 * What was typed, kept for this browser tab only: after a failed payment "Retry
 * payment" opens this page again, and a guest has no account to refill it from.
 * Written when they press Pay, removed once the order is paid.
 */
const DRAFT = "oakbridge_checkout";
const readDraft = () => { try { return JSON.parse(sessionStorage.getItem(DRAFT) || "null") || {}; } catch { return {}; } };
const writeDraft = (d) => {
    try {
        if (d) sessionStorage.setItem(DRAFT, JSON.stringify(d));
        else sessionStorage.removeItem(DRAFT);
    } catch { /* private mode: they type it again */ }
};

export default function Checkout() {
    const {
        items,
        subtotal,
        discount,
        shipping,
        tax,
        total,
        clear,
        coupon,
        setCoupon,
        clearCoupon,
        // For the tax label below — the rate is read, never hardcoded.
        settings,
        hasPod,
    } = useCart();
    const [form, setForm] = useState({
        full_name: "",
        email: "",
        phone: "",
        address_line1: "",
        address_line2: "",
        city: "",
        state: "",
        pincode: "",
        notes: "",
        delivery_name: "",
        delivery_phone: "",
        delivery_address_line1: "",
        delivery_address_line2: "",
        delivery_city: "",
        delivery_state: "",
        delivery_pincode: "",
        gift_message: "",
        gift_recipient: "",
        // WhatsApp consent (backend/interakt.py). Order updates are on by
        // default and can be unticked; reminders/news are marketing, so off
        // until ticked, and only offered to signed-in customers (it is stored
        // on their account).
        wa_optin: true,
        wa_marketing_optin: false,
        // Marketing email consent (backend/marketing.py) — off until ticked.
        email_marketing_optin: false,
        ...readDraft().form,
    });
    const [deliverElsewhere, setDeliverElsewhere] = useState(() => Boolean(readDraft().deliverElsewhere));
    const [couponCode, setCouponCode] = useState("");
    const [applyingCoupon, setApplyingCoupon] = useState(false);
    const [couponMsg, setCouponMsg] = useState(null);
    const [submitting, setSubmitting] = useState(false);
    const [agreed, setAgreed] = useState(false);
    // Print on demand: "printed for me, not cancellable/returnable" (PodBits).
    const [podAck, setPodAck] = useState(false);
    const { user, loading: authLoading, refresh } = useAuth();
    // Signed in: name, email and phone are known. Never over something typed.
    useEffect(() => {
        if (user) setForm((f) => ({ ...f, full_name: f.full_name || user.name || "", email: f.email || user.email || "", phone: f.phone || user.phone || "" }));
    }, [user]);
    const [otpCode, setOtpCode] = useState("");
    const [verifyingAcc, setVerifyingAcc] = useState(false);
    const notVerified = user && user.email_verified === false;
    const onVerifyAccount = async () => {
        setVerifyingAcc(true);
        try {
            await verifyOtp(otpCode);
            toast.success("Account verified — you can place your order now.");
            setOtpCode("");
            refresh();
        } catch (err) {
            toast.error(formatApiError(err) || "Verification failed.");
        } finally {
            setVerifyingAcc(false);
        }
    };
    const onResendCode = async () => {
        try {
            const res = await resendOtp();
            toast.success(res?.message || "A new code is on its way.");
        } catch {
            toast.error("Could not resend the code.");
        }
    };
    const nav = useNavigate();

    const onChange = (e) =>
        setForm((f) => ({ ...f, [e.target.name]: e.target.value }));

    const onApplyCoupon = async (e) => {
        if (e && e.preventDefault) e.preventDefault();
        if (!couponCode.trim()) return;
        setApplyingCoupon(true);
        setCouponMsg(null);
        try {
            const res = await validateCoupon(couponCode.trim(), subtotal);
            if (res.valid) {
                setCoupon({
                    code: res.code,
                    discount: res.discount,
                    kind: res.kind,
                    value: res.value,
                });
                toast.success(res.message);
                setCouponMsg({ type: "success", text: res.message });
                setCouponCode("");
            } else {
                setCouponMsg({ type: "error", text: res.message });
            }
        } catch (err) {
            setCouponMsg({ type: "error", text: formatApiError(err) });
        } finally {
            setApplyingCoupon(false);
        }
    };

    // Preload the Razorpay script as soon as the user opens the page (so the popup is instant when they click Pay)
    useEffect(() => {
        loadRazorpay();
        trackStep(API, "checkout"); // Marketing → Growth funnel step (cookie-free)
    }, []);

    // A partner's share link (?ref=CODE, kept by lib/attribution) pre-fills
    // their discount once — the buyer doesn't have to remember the code. If
    // the code isn't valid (switched off, minimum order) nothing is applied
    // and nothing is shown; the order is still credited to the partner.
    const [refTried, setRefTried] = useState(false);
    useEffect(() => {
        if (refTried || coupon || !subtotal) return;
        const ref = readAttribution()?.ref;
        setRefTried(true);
        if (!ref) return;
        validateCoupon(ref, subtotal).then((res) => {
            if (res.valid) {
                setCoupon({ code: res.code, discount: res.discount, kind: res.kind, value: res.value });
                setCouponMsg({ type: "success", text: `${res.message} (from your link)` });
            }
        }).catch(() => {});
    }, [refTried, coupon, subtotal, setCoupon]);

    const onSubmit = async (e) => {
        e.preventDefault();
        if (items.length === 0) {
            toast.error("Your cart is empty.");
            return;
        }
        if (!agreed) {
            toast.error("Please accept the Terms and Privacy Policy to continue.");
            return;
        }
        if (hasPod && !podAck) {
            toast.error("Please confirm the print-on-demand note to continue.");
            return;
        }
        setSubmitting(true);
        writeDraft({ form, deliverElsewhere });
        /*
         * "Checkout started" means the customer committed, not that they landed
         * on this page. Firing on page load would count every browse-and-leave
         * as an intent to buy and flatter the funnel; firing here, after the
         * form validates and before the order is created, counts the moment
         * they actually tried to pay.
         */
        track("checkout_started", {
            value: total,
            currency: "INR",
            item_count: items.reduce((n, i) => n + (i.quantity || 1), 0),
            coupon: coupon?.code || null,
        });
        try {
            // 1. Create the local order in the Oakbridge DB (status=pending)
            const order = await createOrder({
                ...form,
                items,
                subtotal,
                shipping,
                tax,
                total,
                coupon_code: coupon?.code || null,
                discount: discount || 0,
                pod_ack: Boolean(hasPod && podAck),
                // Sent as false rather than omitted when the block is collapsed,
                // so a gift address typed and then unticked is not silently
                // honoured by the server.
                deliver_elsewhere: deliverElsewhere,
                // Which link produced this sale. Read from the landing URL,
                // not from here — by now the query string is four pages gone.
                attribution: readAttribution(),
                // The Terms/Privacy/Shipping tick, recorded with the order
                // (the button is disabled without it; the server re-checks).
                consent_terms: agreed,
            });

            // 2. Create a Razorpay order tied to it
            const rzp = await createPaymentOrder(order.id);

            // 3. Make sure the Razorpay script is on the page
            const ready = await loadRazorpay();
            if (!ready || !window.Razorpay) {
                toast.error("Could not load the payment gateway. Please try again.");
                setSubmitting(false);
                return;
            }

            // 4. Open the Razorpay Checkout popup
            const checkout = new window.Razorpay({
                key: rzp.key_id,
                amount: rzp.amount,
                currency: rzp.currency,
                order_id: rzp.rzp_order_id,
                name: "Oakbridge Publishing",
                description: `Order ${rzp.order_number}`,
                image: "/favicon.ico",
                prefill: {
                    name: form.full_name,
                    email: form.email,
                    contact: form.phone,
                },
                notes: { oakbridge_order_id: order.id },
                theme: { color: "#002B5C" },
                modal: {
                    ondismiss: () => {
                        toast.info("Payment cancelled. Your order is held — try again to complete it.");
                        setSubmitting(false);
                        /*
                         * Closing the Razorpay window is not the same failure as
                         * a card being declined, and until now both looked
                         * identical from outside: an order that never became
                         * paid. `reason` is what separates "changed my mind" —
                         * a pricing or trust problem — from "the payment did
                         * not go through", which is a gateway problem.
                         */
                        track("payment_abandoned", {
                            reason: "closed_gateway",
                            order_id: order.id,
                            value: total,
                            currency: "INR",
                        });
                    },
                },
                handler: async (response) => {
                    try {
                        await verifyPayment({
                            razorpay_order_id: response.razorpay_order_id,
                            razorpay_payment_id: response.razorpay_payment_id,
                            razorpay_signature: response.razorpay_signature,
                        });
                        clear();
                        writeDraft(null);
                        nav(`/order-confirmation/${order.id}`);
                    } catch (err) {
                        toast.error(formatApiError(err) || "Payment verification failed.");
                        setSubmitting(false);
                        // Paid at Razorpay, rejected here. The worst kind: the
                        // customer's money moved and the order did not.
                        track("payment_failed", {
                            reason: "verification_failed",
                            order_id: order.id,
                            value: total,
                            currency: "INR",
                        });
                        nav(`/payment-failed/${order.id}`);
                    }
                },
            });
            checkout.on("payment.failed", (resp) => {
                toast.error(
                    `Payment failed: ${resp?.error?.description || "please try again."}`,
                );
                setSubmitting(false);
                track("payment_failed", {
                    reason: resp?.error?.reason || "gateway_declined",
                    code: resp?.error?.code || "",
                    method: resp?.error?.metadata?.method || "",
                    order_id: order.id,
                    value: total,
                    currency: "INR",
                });
                nav(`/payment-failed/${order.id}`);
            });
            trackStep(API, "payment");
            checkout.open();
        } catch (err) {
            toast.error(formatApiError(err));
            setSubmitting(false);
            // Never reached the gateway at all — the order or the Razorpay
            // handoff failed. Counted separately, because this one is ours.
            track("payment_failed", {
                reason: "checkout_error",
                detail: formatApiError(err),
                value: total,
                currency: "INR",
            });
        }
    };

    if (items.length === 0) {
        return (
            <div className="px-6 md:px-12 lg:px-16 2xl:px-24 3xl:px-40 py-32 text-center">
                <h1 className="font-serif text-4xl text-[#002B5C]">
                    Your cart is empty.
                </h1>
                <Link
                    to="/books"
                    className="mt-6 inline-flex border-b border-[#002B5C] text-sm pb-0.5"
                >
                    Browse books
                </Link>
            </div>
        );
    }

    return (
        <div data-testid="checkout-page" className="px-6 md:px-12 lg:px-16 2xl:px-24 3xl:px-40 py-8 md:py-16">
            <Breadcrumbs inset items={[{ label: "Cart", to: "/cart" }, { label: "Checkout" }]} />
            <div className="overline">Checkout</div>
            <h1 className="font-serif text-4xl md:text-6xl mt-3 md:mt-4 text-[#002B5C] leading-none">
                Almost yours.
            </h1>
            <p className="text-sm text-[#4B5563] mt-4 max-w-lg">
                Pay securely with Razorpay — UPI, cards, net-banking and wallets supported.
            </p>
            {!user && !authLoading && (
                <p className="text-sm text-[#002B5C] mt-3" data-testid="checkout-guest">
                    No account needed. Already have one?{" "}
                    <Link to="/login" state={{ from: { pathname: "/checkout" } }} className="underline font-medium inline-block py-1">Sign in</Link>
                </p>
            )}

            <form
                onSubmit={onSubmit}
                className="mt-8 md:mt-12 grid grid-cols-1 lg:grid-cols-12 gap-8 md:gap-12"
            >
                <div className="lg:col-span-7 space-y-10">
                    <section>
                        <div className="overline">1 · Shipping Address</div>
                        <div className="mt-6 grid grid-cols-2 gap-5">
                            {FIELDS.map((f) => (
                                <div
                                    key={f.name}
                                    className={f.col === 2 ? "col-span-2" : "col-span-2 sm:col-span-1"}
                                >
                                    <label htmlFor={`co-${f.name}`} className="overline !text-[10px] block mb-2">
                                        {f.label}
                                    </label>
                                    <input
                                        type={f.type}
                                        name={f.name}
                                        id={`co-${f.name}`}
                                        autoComplete={f.ac}
                                        inputMode={f.name === "pincode" ? "numeric" : undefined}
                                        required={f.required}
                                        value={form[f.name]}
                                        onChange={onChange}
                                        data-testid={`checkout-${f.name.replace(/_/g, "-")}`}
                                        className="w-full border border-[#E5E7EB] bg-white px-4 py-3 text-base md:text-sm outline-none focus:border-[#002B5C]"
                                    />
                                </div>
                            ))}
                        </div>
                    </section>

                    {/*
                      * Sending it somewhere else.
                      *
                      * Off by default and collapsed, because the overwhelming
                      * majority of orders go to the person paying and eight more
                      * inputs on every checkout would cost more conversions than
                      * gifting wins. `required` is bound to the toggle so a
                      * collapsed, empty gift address can never block submit —
                      * a hidden required input fails validation with no visible
                      * field to fix, which is the worst dead end in a form.
                      */}
                    <section>
                        <div className="overline">2 · Where it's going</div>
                        <label className="mt-6 flex items-start gap-3 border border-[#E5E7EB] bg-white p-5 cursor-pointer">
                            <input
                                type="checkbox"
                                checked={deliverElsewhere}
                                onChange={(e) => setDeliverElsewhere(e.target.checked)}
                                data-testid="checkout-deliver-elsewhere"
                                className="accent-[#002B5C] w-4 h-4 mt-0.5"
                            />
                            <span className="text-sm text-[#002B5C]">
                                Deliver to a different address
                                <span className="block text-[#4B5563] text-xs mt-1">
                                    Sending a gift? The invoice still comes to you — no price goes in the box.
                                </span>
                            </span>
                        </label>

                        {deliverElsewhere && (
                            <div data-testid="checkout-delivery-block" className="mt-4 border-l-2 border-[#F59E0B] pl-5">
                                <div className="grid grid-cols-2 gap-x-5 gap-y-5">
                                    {DELIVERY_FIELDS.map((f) => (
                                        <div
                                            key={f.name}
                                            className={f.col === 2 ? "col-span-2" : "col-span-2 sm:col-span-1"}
                                        >
                                            <label htmlFor={`co-${f.name}`} className="overline !text-[10px] block mb-2">{f.label}</label>
                                            <input
                                                type={f.type}
                                                name={f.name}
                                                id={`co-${f.name}`}
                                                autoComplete={`shipping ${f.ac}`}
                                                required={f.required && deliverElsewhere}
                                                value={form[f.name]}
                                                onChange={onChange}
                                                data-testid={`checkout-${f.name.replace(/_/g, "-")}`}
                                                className="w-full border border-[#E5E7EB] bg-white px-4 py-3 text-base md:text-sm outline-none focus:border-[#002B5C]"
                                            />
                                        </div>
                                    ))}
                                    <div className="col-span-2">
                                        <label className="overline !text-[10px] block mb-2">
                                            Message on the gift card (optional)
                                        </label>
                                        <textarea
                                            name="gift_message"
                                            rows={2}
                                            maxLength={200}
                                            value={form.gift_message}
                                            onChange={onChange}
                                            data-testid="checkout-gift-message"
                                            placeholder="We write this by hand and put it in the box."
                                            className="w-full border border-[#E5E7EB] bg-white px-4 py-3 text-base md:text-sm outline-none focus:border-[#002B5C] resize-none"
                                        />
                                        <div className="text-[11px] text-[#4B5563] mt-1">
                                            {200 - (form.gift_message?.length || 0)} characters left
                                        </div>
                                    </div>
                                </div>
                            </div>
                        )}
                    </section>

                    <section className="space-y-2" data-testid="checkout-whatsapp">
                        <label className="flex items-start gap-2 text-sm text-[#4B5563]">
                            <input type="checkbox" className="mt-1" checked={!!form.email_marketing_optin} data-testid="checkout-email-marketing"
                                onChange={(e) => setForm((f) => ({ ...f, email_marketing_optin: e.target.checked }))} />
                            <span>Email me about new books, events and offers. Unsubscribe any time.</span>
                        </label>
                        <label className="flex items-start gap-2 text-sm text-[#1F2937]">
                            <input type="checkbox" className="mt-1" checked={!!form.wa_optin} data-testid="checkout-wa-optin"
                                onChange={(e) => setForm((f) => ({ ...f, wa_optin: e.target.checked }))} />
                            <span>WhatsApp me order updates (confirmation, dispatch with tracking) on the number above.</span>
                        </label>
                        {user && (
                            <label className="flex items-start gap-2 text-sm text-[#4B5563]">
                                <input type="checkbox" className="mt-1" checked={!!form.wa_marketing_optin} data-testid="checkout-wa-marketing"
                                    onChange={(e) => setForm((f) => ({ ...f, wa_marketing_optin: e.target.checked }))} />
                                <span>Also WhatsApp me cart reminders and new-release news. You can reply STOP at any time.</span>
                            </label>
                        )}
                    </section>

                    <section>
                        <div className="overline">3 · Delivery Notes (optional)</div>
                        <textarea
                            name="notes"
                            value={form.notes}
                            onChange={onChange}
                            data-testid="checkout-notes"
                            rows={3}
                            placeholder="Any special instructions…"
                            className="mt-6 w-full border border-[#E5E7EB] bg-white px-4 py-3 text-base md:text-sm outline-none focus:border-[#002B5C] resize-none"
                        />
                    </section>

                    <section>
                        <div className="overline">4 · Payment</div>
                        <div className="mt-6 border border-[#E5E7EB] bg-white p-6 flex items-start gap-3">
                            <CheckCircle2
                                size={20}
                                strokeWidth={1.5}
                                className="text-[#F59E0B] mt-0.5"
                            />
                            <div>
                                <p className="font-serif text-lg text-[#002B5C]">
                                    Secure payment by Razorpay
                                </p>
                                <p className="text-xs text-[#4B5563] mt-1">
                                    Pay using UPI, cards, net-banking or wallets.
                                    On clicking <strong>Pay & Place Order</strong>,
                                    a secure Razorpay popup will open to complete
                                    your payment.
                                </p>
                            </div>
                        </div>
                    </section>
                </div>

                <aside className="lg:col-span-5">
                    <div className="sticky top-24 border border-[#002B5C] p-5 md:p-8 bg-white">
                        <div className="overline">Order Summary</div>
                        <div className="mt-5 space-y-4 max-h-80 overflow-y-auto pr-2">
                            {items.map((i) => (
                                <div
                                    key={i.book_id}
                                    className="flex gap-3 text-sm"
                                >
                                    <img
                                        src={mediaUrl(i.cover_image)}
                                        alt={i.title}
                                        className="w-12 h-16 object-cover border border-[#E5E7EB]"
                                    />
                                    <div className="flex-1">
                                        <div className="font-serif text-base text-[#002B5C] leading-tight line-clamp-2">
                                            {i.title}
                                        </div>
                                        <div className="text-xs text-[#4B5563] mt-0.5">
                                            Qty {i.quantity}
                                        </div>
                                    </div>
                                    <div className="font-mono text-xs text-[#002B5C]">
                                        {formatINR(i.price * i.quantity)}
                                    </div>
                                </div>
                            ))}
                        </div>

                        <dl className="mt-6 pt-6 border-t border-[#E5E7EB] space-y-3 text-sm">
                            <div className="flex justify-between">
                                <dt className="text-[#4B5563]">Subtotal</dt>
                                <dd className="font-mono text-[#002B5C]">
                                    {formatINR(subtotal)}
                                </dd>
                            </div>
                            {/* Coupon or festive promotion — the better one (PromoBits / promotions_core). */}
                            <PromoCartLine coupon={coupon} onRemoveCoupon={clearCoupon} />
                            <PromoHint />
                            <PodCartNote className="mt-2" />
                            <div className="flex justify-between">
                                <dt className="text-[#4B5563]">Shipping</dt>
                                <dd className="font-mono text-[#002B5C]">
                                    {shipping === 0 ? "Free" : formatINR(shipping)}
                                </dd>
                            </div>
                            <div className="flex justify-between">
                                {/* Same rule as the cart: the rate is read from
                                    tax_percent, never typed in, so this line can
                                    never contradict the amount next to it. */}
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

                        {!coupon && (
                            <div data-testid="coupon-form" className="mt-4">
                                <div className="flex gap-2">
                                    <input
                                        type="text"
                                        value={couponCode}
                                        onChange={(e) => {
                                            setCouponCode(e.target.value);
                                            if (couponMsg) setCouponMsg(null);
                                        }}
                                        onKeyDown={(e) => {
                                            if (e.key === "Enter") {
                                                e.preventDefault();
                                                onApplyCoupon();
                                            }
                                        }}
                                        placeholder="Coupon code"
                                        data-testid="coupon-input"
                                        className="flex-1 border border-[#E5E7EB] bg-white px-3 py-2 text-sm outline-none focus:border-[#002B5C]"
                                    />
                                    <button
                                        type="button"
                                        onClick={onApplyCoupon}
                                        disabled={applyingCoupon || !couponCode.trim()}
                                        data-testid="apply-coupon-button"
                                        className="px-4 py-2 text-xs font-medium border border-[#002B5C] hover:bg-[#F5F7FA] disabled:opacity-50"
                                    >
                                        {applyingCoupon ? "…" : "Apply"}
                                    </button>
                                </div>
                                {couponMsg && (
                                    <div
                                        data-testid="coupon-message"
                                        className={`mt-2 text-xs ${couponMsg.type === "error" ? "text-[#CC0033]" : "text-green-700"}`}
                                    >
                                        {couponMsg.text}
                                    </div>
                                )}
                            </div>
                        )}
                        <div data-keep-clear className="mt-5 pt-5 border-t border-[#E5E7EB] flex justify-between items-baseline">
                            <span className="overline">Total</span>
                            <span className="font-serif text-3xl text-[#002B5C]">
                                {formatINR(total)}
                            </span>
                        </div>
                        <label
                            htmlFor="checkout-consent"
                            className="mt-6 flex items-start gap-3 text-xs text-[#4B5563] cursor-pointer"
                        >
                            <input
                                id="checkout-consent"
                                type="checkbox"
                                checked={agreed}
                                onChange={(e) => setAgreed(e.target.checked)}
                                data-testid="checkout-consent"
                                className="mt-0.5 accent-[#002B5C] w-4 h-4 flex-shrink-0"
                            />
                            <span>
                                I agree to the{" "}
                                <Link to="/terms" target="_blank" className="text-[#002B5C] underline">
                                    Terms &amp; Conditions
                                </Link>
                                ,{" "}
                                <Link to="/privacy" target="_blank" className="text-[#002B5C] underline">
                                    Privacy Policy
                                </Link>{" "}
                                and{" "}
                                <Link to="/shipping-policy" target="_blank" className="text-[#002B5C] underline">
                                    Shipping Policy
                                </Link>
                                .
                            </span>
                        </label>
                        {notVerified && (
                            <div
                                data-testid="checkout-verify-gate"
                                className="mt-4 border border-[#F59E0B] bg-[#F59E0B]/10 p-4"
                            >
                                <div className="font-serif text-base text-[#002B5C]">
                                    Verify your account to continue
                                </div>
                                <p className="text-xs text-[#4B5563] mt-1">
                                    For your security, enter the 6-digit code we sent to{" "}
                                    <strong>{user?.email || "your email"}</strong> before placing your order.
                                </p>
                                <div className="mt-3 flex flex-wrap items-center gap-2">
                                    <input
                                        value={otpCode}
                                        onChange={(e) => setOtpCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
                                        inputMode="numeric"
                                        placeholder="123456"
                                        data-testid="checkout-otp-input"
                                        className="w-28 border border-[#E5E7EB] bg-white px-3 py-2 text-sm tracking-[0.3em] text-center outline-none focus:border-[#002B5C]"
                                    />
                                    <button
                                        type="button"
                                        onClick={onVerifyAccount}
                                        disabled={verifyingAcc || otpCode.length !== 6}
                                        data-testid="checkout-otp-verify"
                                        className="bg-[#002B5C] text-white px-4 py-2 text-sm font-medium hover:bg-[#001F42] disabled:opacity-50"
                                    >
                                        {verifyingAcc ? "Verifying…" : "Verify"}
                                    </button>
                                    <button
                                        type="button"
                                        onClick={onResendCode}
                                        className="text-xs text-[#002B5C] underline"
                                    >
                                        Resend code
                                    </button>
                                </div>
                            </div>
                        )}
                        <div className="mt-4"><PodAck checked={podAck} onChange={setPodAck} /></div>
                        <button
                            type="submit"
                            disabled={submitting || !agreed || notVerified || (hasPod && !podAck)}
                            data-testid="place-order-button"
                            className="mt-4 w-full bg-[#002B5C] text-[#FFFFFF] py-4 text-sm font-medium hover:bg-[#001F42] transition-colors disabled:opacity-60 disabled:cursor-not-allowed"
                        >
                            {submitting ? "Processing…" : "Pay & Place Order"}
                        </button>
                    </div>
                </aside>
            </form>
        </div>
    );
}
