import PodHolidays from "../../components/admin/PodHolidays";
import React, { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { MailCheck, FileDown, Send, Truck, SearchCheck, BanknoteX, Undo2 } from "lucide-react";
import PaymentBadge from "../../components/admin/PaymentBadge";
import StatusChangeDialog from "../../components/admin/StatusChangeDialog";
import TrackingDialog from "../../components/admin/TrackingDialog";
import WriteOffDialog from "../../components/admin/WriteOffDialog";
import {
    adminListOrders,
    adminResendReceipt,
    adminReconcilePayment,
    adminSendPaymentLink,
    adminSetTracking,
    adminDownloadInvoice,
    adminUpdateOrder,
    adminRestockOrder,
    adminWriteOffOrder,
    adminBulkDeleteOrders,
    adminBulkArchiveOrders,
    formatApiError,
    formatINR,
} from "../../lib/api";
import { toast } from "sonner";
import { useAuth } from "../../context/AuthContext";
import { canDelete } from "../../lib/rbac";
import AdminToolbar from "../../components/AdminToolbar";
import ExportButton from "../../components/admin/ExportButton";

// Fulfilment states only. "pending" lives on payment_status and the backend
// rejects it here, so offering it just built a dialog that 400s on confirm.
const STATUSES = ["confirmed", "processing", "shipped", "delivered", "cancelled", "bounced"];

/*
 * "Bounced" is for an order left at the payment page, so it is offered only on
 * one that was never paid — the backend refuses it on a paid order, and a menu
 * item whose only outcome is an error message is worse than one that isn't
 * there. It stays visible on an order already marked bounced so the label in
 * the dropdown matches the order's actual state.
 */
const statusesFor = (order) =>
    order.payment_status === "paid" && order.status !== "bounced"
        ? STATUSES.filter((s) => s !== "bounced")
        : STATUSES;

export default function AdminOrders() {
    const [orders, setOrders] = useState([]);
    const [loading, setLoading] = useState(true);
    const [resending, setResending] = useState(null);
    const [linking, setLinking] = useState(null);
    const [reconciling, setReconciling] = useState(null);
    // { order, nextStatus } while the confirmation is open.
    const [pendingChange, setPendingChange] = useState(null);
    const [savingStatus, setSavingStatus] = useState(false);
    const [trackingFor, setTrackingFor] = useState(null);
    const [savingTracking, setSavingTracking] = useState(false);
    const [writeOffFor, setWriteOffFor] = useState(null);
    const [savingWriteOff, setSavingWriteOff] = useState(false);
    const [downloading, setDownloading] = useState(null);
    // ?q= opens the list already searched (Asterisk for Admin links here).
    const [q, setQ] = useState(() => new URLSearchParams(window.location.search).get("q") || "");
    const [status, setStatus] = useState("all");
    const [sort, setSort] = useState("newest");

    const { user: me } = useAuth();
    // Same gate the backend enforces. canDelete is superadmin-only and is
    // already how every other destructive-looking action is hidden, so the
    // permission story stays in one place rather than growing a second rule.
    const mayWriteOff = canDelete(me);

    // Bulk select (super admin): delete never-paid orders, archive the rest.
    // The server decides what may go (orders_cleanup.deletable) — paid,
    // stock-taken or packed orders come back as "skipped" with the reason.
    const [picked, setPicked] = useState(() => new Set());
    const [showArchived, setShowArchived] = useState(false);
    const [bulkBusy, setBulkBusy] = useState(false);
    const togglePick = (id) => setPicked((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });

    const load = () => {
        setLoading(true);
        setPicked(new Set());
        adminListOrders(showArchived)
            .then(setOrders)
            .finally(() => setLoading(false));
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
    useEffect(() => { load(); }, [showArchived]);

    const bulkDelete = async () => {
        const ids = [...picked];
        const chosen = orders.filter((o) => picked.has(o.id));
        const paid = chosen.filter((o) => o.payment_status === "paid").length;
        const reason = window.prompt(
            `Delete ${ids.length} order(s)?\n\nOnly orders that never took money are deleted${paid ? ` — the ${paid} paid one(s) will be skipped (archive those instead)` : ""}. ` +
            "If a late payment ever arrives for a deleted order, it comes back automatically.\n\nReason (e.g. failed payments, test orders):", "Failed / unpaid orders");
        if (!reason) return;
        setBulkBusy(true);
        try {
            const r = await adminBulkDeleteOrders(ids, reason);
            toast.success(`Deleted ${r.deleted} order(s).${r.skipped.length ? ` ${r.skipped.length} kept.` : ""}`);
            r.skipped.slice(0, 5).forEach((s) => toast.message(`${s.order_number}: ${s.why}`, { duration: 8000 }));
            load();
        } catch (e) { toast.error(formatApiError(e)); } finally { setBulkBusy(false); }
    };
    const bulkArchive = async (archive) => {
        const ids = [...picked];
        if (archive && !window.confirm(`Archive ${ids.length} order(s)? They're hidden from this list; reports, invoices and the customer's account don't change. You can unarchive them any time.`)) return;
        setBulkBusy(true);
        try {
            const r = await adminBulkArchiveOrders(ids, archive);
            toast.success(`${archive ? "Archived" : "Restored"} ${r.changed} order(s).`);
            load();
        } catch (e) { toast.error(formatApiError(e)); } finally { setBulkBusy(false); }
    };

    const applyWriteOff = async ({ written_off, note, notify }) => {
        const order = writeOffFor;
        setSavingWriteOff(true);
        try {
            const res = await adminWriteOffOrder(order.id, { written_off, note, notify });
            // Patch the one row rather than refetching all 500: the list is
            // client-side filtered and sorted, and a reload would throw away
            // whatever the admin was looking at mid-task.
            setOrders((all) =>
                all.map((o) => (o.id === order.id ? { ...o, ...(res.order || {}) } : o)),
            );
            toast.success(
                written_off
                    ? `${formatINR(order.total)} written off — it has left Not collected.${res.emailed ? " Last-chance email sent to the customer." : res.already || !notify ? "" : " (No last-chance email — no address or sending failed.)"}`
                    : `${formatINR(order.total)} is back in Not collected.`,
            );
            setWriteOffFor(null);
        } catch (e) {
            toast.error(formatApiError(e, "Could not update this order."));
        } finally {
            setSavingWriteOff(false);
        }
    };


    // The dropdown no longer acts. It proposes, and the dialog decides —
    // because writing the status also emails the customer, and a mis-click
    // used to tell somebody their order had shipped.
    const onStatusChange = (order, status) => {
        if (!status || status === order.status) return;
        setPendingChange({ order, nextStatus: status });
    };

    /* courier/tracking_id come from the "shipped" dialog. They used to be
       dropped here — only { notify, note } was forwarded — so the AWB typed
       while marking an order shipped never reached the server and had to be
       entered a second time under the tracking button. */
    const applyStatusChange = async ({ notify, note, courier, tracking_id }) => {
        const { order, nextStatus } = pendingChange;
        setSavingStatus(true);
        const hasTracking = Boolean((tracking_id || "").trim());
        try {
            const saved = await adminUpdateOrder(order.id, nextStatus, {
                notify,
                note,
                ...(hasTracking ? { courier: courier || "", tracking_id } : {}),
            });
            // email_sent is the outcome, not the request — a mail failure is
            // swallowed server-side so it cannot block dispatch, and claiming
            // "notified" when nothing left the building is how a customer ends
            // up never hearing that their order shipped.
            // What the status change did to stock (order_stock.py) — said out
            // loud, because a cancel that does NOT put copies back (parcel
            // already gone) is exactly what someone would otherwise assume.
            const sr = saved?.stock_result || {};
            const n = sr.copies || 0;
            const copies = `${n} cop${n === 1 ? "y" : "ies"}`;
            if (sr.action === "restored") toast.info(`${copies} put back in stock.`);
            else if (sr.action === "held_shipped") toast.info("Already shipped — stock not put back. Use “Returned” when the parcel comes back.");
            else if (sr.action === "ask_warehouse") toast.info("Packed by the warehouse — they've been asked whether the parcel is still there.");
            else if (sr.action === "retaken") {
                toast.info(`${copies} taken off stock again.`);
                if (sr.short?.length) toast.warning("Some copies were no longer in stock — flagged as backorder.");
            }
            if (saved?.whatsapp) {
                if (saved.whatsapp.status === "failed") toast.warning(`WhatsApp not sent: ${saved.whatsapp.error || "rejected"}`);
                else toast.info("WhatsApp sent — delivery shows in Admin → WhatsApp.");
            }
            if (!notify) {
                toast.success(`Marked ${nextStatus}. No email sent.`);
            } else if (saved?.email_sent) {
                toast.success(`Marked ${nextStatus} — ${order.email} notified.`);
            } else {
                toast.warning(`Marked ${nextStatus}, but the email did not send.`);
            }
            setOrders((prev) =>
                prev.map((o) =>
                    o.id === order.id
                        ? {
                              ...o,
                              status: nextStatus,
                              stock_restored: saved?.stock_restored,
                              wh_cancel_pending: saved?.wh_cancel_pending,
                              stock_decremented: saved?.stock_decremented,
                              ...(hasTracking
                                  ? {
                                        courier: courier || "",
                                        tracking_id: tracking_id.trim(),
                                        tracking_set_at: new Date().toISOString(),
                                    }
                                  : {}),
                          }
                        : o,
                ),
            );
            setPendingChange(null);
        } catch (err) {
            toast.error(formatApiError(err));
        } finally {
            setSavingStatus(false);
        }
    };

    const [restocking, setRestocking] = useState(null);
    const onRestock = async (o) => {
        if (!window.confirm(`Has the parcel for ${o.order_number} come back? Its copies go back into stock.`)) return;
        setRestocking(o.id);
        try {
            const r = await adminRestockOrder(o.id);
            toast.success(`${r.copies} cop${r.copies === 1 ? "y" : "ies"} put back in stock.`);
            setOrders((prev) => prev.map((x) => (x.id === o.id ? { ...x, stock_restored: true } : x)));
        } catch (err) {
            toast.error(formatApiError(err));
        } finally {
            setRestocking(null);
        }
    };

    const onResend = async (id) => {
        setResending(id);
        try {
            const res = await adminResendReceipt(id);
            if (res.ok) {
                toast.success(`Receipt re-sent to ${res.to}`);
            } else {
                toast.error("Email could not be sent — check server logs.");
            }
        } catch (err) {
            toast.error(formatApiError(err));
        } finally {
            setResending(null);
        }
    };


    // Only offered on unpaid orders. An order row exists before the customer
    // reaches Razorpay, so "pending" means they never finished paying — and
    // nothing else in the app ever chases that. The link reopens this exact
    // order rather than sending them back to a checkout that reads their cart.
    const onSendPaymentLink = async (id) => {
        setLinking(id);
        try {
            const res = await adminSendPaymentLink(id);
            if (res.ok) {
                toast.success(`Payment link sent to ${res.to}`);
                setOrders((prev) =>
                    prev.map((o) =>
                        o.id === id
                            ? { ...o, payment_link_sent_at: new Date().toISOString() }
                            : o,
                    ),
                );
            } else {
                toast.error("Email could not be sent — check server logs.");
            }
        } catch (err) {
            toast.error(formatApiError(err));
        } finally {
            setLinking(null);
        }
    };

    /*
     * "Pending" cannot tell you whether the customer walked away or whether they
     * paid and the confirmation never reached us — both look identical here.
     * Razorpay knows, so this asks it and settles the order if there is a
     * capture, which also sends the receipt and adjusts stock.
     *
     * Reloads only on a settle: that path rewrites payment_status, status,
     * paid_at and the captured amount, and patching four fields by hand here is
     * how a list drifts from the database. Every other outcome changed nothing
     * worth re-reading.
     */
    const onReconcile = async (id) => {
        setReconciling(id);
        try {
            const res = await adminReconcilePayment(id);
            const msg = res.message || res.outcome;
            if (res.outcome === "settled") {
                toast.success(msg, { duration: 8000 });
                load();
            } else if (res.outcome === "authorized" || res.outcome === "unavailable") {
                toast.warning(msg, { duration: 8000 });
            } else {
                toast.info(msg, { duration: 8000 });
            }
        } catch (err) {
            toast.error(formatApiError(err));
        } finally {
            setReconciling(null);
        }
    };

    const applyTracking = async (payload) => {
        setSavingTracking(true);
        try {
            const saved = await adminSetTracking(trackingFor.id, payload);
            toast[saved?.email_sent || !payload.notify ? "success" : "warning"](
                !payload.notify
                    ? "Tracking saved. No email sent."
                    : saved?.email_sent
                      ? `Tracking sent to ${trackingFor.email}`
                      : "Tracking saved, but the email did not send.",
            );
            setOrders((prev) =>
                prev.map((o) =>
                    o.id === trackingFor.id
                        ? { ...o, courier: payload.courier, tracking_id: payload.tracking_id, tracking_set_at: new Date().toISOString() }
                        : o,
                ),
            );
            setTrackingFor(null);
        } catch (err) {
            toast.error(formatApiError(err));
        } finally {
            setSavingTracking(false);
        }
    };

    const onDownload = async (id, orderNumber) => {
        setDownloading(id);
        try {
            await adminDownloadInvoice(id, orderNumber);
        } catch (err) {
            toast.error(formatApiError(err));
        } finally {
            setDownloading(null);
        }
    };

    const view = useMemo(() => {
        const needle = q.trim().toLowerCase();
        let a = orders.filter(
            (o) =>
                !needle ||
                // Searchable across contact details, city/pincode and the titles
                // ordered — so dispatch can find an order from a phone call or a
                // customer asking about a specific book.
                `${o.order_number || ""} ${o.full_name || ""} ${o.email || ""} ${o.phone || ""} ${o.city || ""} ${o.pincode || ""} ${(o.items || []).map((i) => `${i.title} ${i.isbn || ""} ${i.author || ""}`).join(" ")}`
                    .toLowerCase()
                    .includes(needle),
        );
        if (status === "pod") a = a.filter((o) => o.pod);
        else if (status !== "all") a = a.filter((o) => o.status === status);
        const t = (o) => new Date(o.created_at || 0).getTime();
        a = [...a].sort((x, y) => {
            if (sort === "oldest") return t(x) - t(y);
            if (sort === "total_desc") return (y.total || 0) - (x.total || 0);
            if (sort === "total_asc") return (x.total || 0) - (y.total || 0);
            return t(y) - t(x);
        });
        return a;
    }, [orders, q, status, sort]);

    return (
        <div data-testid="admin-orders-page">
            {trackingFor && (
                <TrackingDialog
                    key={trackingFor.id}
                    order={trackingFor}
                    busy={savingTracking}
                    onConfirm={applyTracking}
                    onCancel={() => !savingTracking && setTrackingFor(null)}
                />
            )}
            {writeOffFor && (
                <WriteOffDialog
                    /* Keyed on both id and current state so the copy flips
                       between "write off" and "put it back" instead of the
                       instance being reused with stale wording. */
                    key={`${writeOffFor.id}:${writeOffFor.written_off ? "on" : "off"}`}
                    order={writeOffFor}
                    busy={savingWriteOff}
                    onConfirm={applyWriteOff}
                    onCancel={() => !savingWriteOff && setWriteOffFor(null)}
                />
            )}
            {pendingChange && (
                <StatusChangeDialog
                    /* Keyed per change: without it React reuses the instance,
                       and a tracking note typed for "shipped" would survive
                       into a "delivered" email. */
                    key={`${pendingChange.order.id}:${pendingChange.nextStatus}`}
                    order={pendingChange.order}
                    nextStatus={pendingChange.nextStatus}
                    busy={savingStatus}
                    onConfirm={applyStatusChange}
                    onCancel={() => !savingStatus && setPendingChange(null)}
                />
            )}
            <div className="overline">Fulfilment</div>
            <div className="flex items-start justify-between gap-4 flex-wrap">
                <h1 className="font-serif text-4xl mt-2 text-[#002B5C]">
                    Orders ({orders.length})
                </h1>
                <ExportButton path="/admin/orders/export.csv" count={orders.length} className="mt-3" />
            </div>
            <PodHolidays />
            <AdminToolbar
                query={q}
                onQuery={setQ}
                placeholder="Search order #, customer, email, phone, pincode or book title…"
                filter={status}
                onFilter={setStatus}
                filterOptions={[
                    { value: "all", label: "All statuses" },
                    { value: "pod", label: "Print on demand" },
                    ...STATUSES.map((s) => ({ value: s, label: s })),
                ]}
                sort={sort}
                onSort={setSort}
                sortOptions={[
                    { value: "newest", label: "Newest first" },
                    { value: "oldest", label: "Oldest first" },
                    { value: "total_desc", label: "Total: high → low" },
                    { value: "total_asc", label: "Total: low → high" },
                ]}
                count={view.length}
                total={orders.length}
            />

            {mayWriteOff && (
                <div className="mt-4 flex flex-wrap items-center gap-3 text-sm" data-testid="orders-bulk-bar">
                    <label className="inline-flex items-center gap-2 text-xs text-[#4B5563]">
                        <input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} data-testid="orders-show-archived" />
                        Show archived orders
                    </label>
                    {picked.size > 0 && (
                        <div className="flex flex-wrap items-center gap-2 bg-[#002B5C] text-white px-3 py-2 ml-auto">
                            <span className="font-medium">{picked.size} selected</span>
                            <button type="button" disabled={bulkBusy} onClick={bulkDelete} data-testid="orders-bulk-delete"
                                className="bg-[#CC0033] px-3 py-1 text-xs font-medium disabled:opacity-50">Delete unpaid</button>
                            <button type="button" disabled={bulkBusy} onClick={() => bulkArchive(!showArchived)} data-testid="orders-bulk-archive"
                                className="border border-white/60 px-3 py-1 text-xs disabled:opacity-50">{showArchived ? "Unarchive" : "Archive"}</button>
                            <button type="button" onClick={() => setPicked(new Set())} className="text-xs underline">Clear</button>
                        </div>
                    )}
                </div>
            )}

            <div className="mt-4 bg-white border border-[#E5E7EB] overflow-x-auto">
                <table className="w-full text-sm">
                    <thead className="bg-[#F5F7FA] text-[10px] font-mono uppercase tracking-widest text-[#4B5563]">
                        <tr>
                            {mayWriteOff && (
                                <th className="px-3 py-3 w-8">
                                    <input type="checkbox" aria-label="Select all orders shown" data-testid="orders-select-all"
                                        checked={view.length > 0 && view.every((o) => picked.has(o.id))}
                                        onChange={(e) => setPicked(e.target.checked ? new Set(view.map((o) => o.id)) : new Set())} />
                                </th>
                            )}
                            <th className="text-left px-4 py-3">Order #</th>
                            <th className="text-left px-4 py-3">Customer</th>
                            <th className="text-left px-4 py-3">Deliver to</th>
                            <th className="text-left px-4 py-3">Placed</th>
                            <th className="text-left px-4 py-3">Items</th>
                            <th className="text-right px-4 py-3">Total</th>
                            <th className="px-4 py-3">Status</th>
                            <th className="px-4 py-3">Actions</th>
                        </tr>
                    </thead>
                    <tbody>
                        {loading && (
                            <tr>
                                <td colSpan={mayWriteOff ? 9 : 8} className="px-4 py-10 text-center text-[#4B5563]">
                                    Loading…
                                </td>
                            </tr>
                        )}
                        {!loading && view.length === 0 && (
                            <tr>
                                <td colSpan={mayWriteOff ? 9 : 8} className="px-4 py-10 text-center text-[#4B5563]">
                                    {orders.length === 0 ? "No orders yet." : "No orders match your search."}
                                </td>
                            </tr>
                        )}
                        {view.map((o) => (
                            <tr
                                key={o.id}
                                data-testid={`admin-order-row-${o.id}`}
                                className={`border-t border-[#E5E7EB] ${picked.has(o.id) ? "bg-[#EFF6FF]" : ""}`}
                            >
                                {mayWriteOff && (
                                    <td className="px-3 py-3 align-top">
                                        <input type="checkbox" checked={picked.has(o.id)} onChange={() => togglePick(o.id)}
                                            aria-label={`Select order ${o.order_number}`} data-testid={`order-pick-${o.id}`} />
                                    </td>
                                )}
                                <td className="px-4 py-3 font-mono text-xs text-[#002B5C]">
                                    {o.order_number}
                                    {/* Directly under the order number, because
                                        that is what someone reads first when
                                        they are about to act on an order. */}
                                    <div className="mt-1.5">
                                        <PaymentBadge status={o.payment_status} />
                                    </div>
                                    {o.pod && (
                                        <div className="mt-1.5 font-sans" data-testid={`pod-order-${o.id}`}>
                                            <span className="inline-block bg-[#002B5C] text-[#F59E0B] text-[9px] uppercase tracking-widest px-1.5 py-0.5">Print on demand</span>
                                            {o.dispatch_to && <div className="text-[10px] text-[#4B5563] mt-0.5">Dispatch {o.dispatch_from?.slice(5)} → {o.dispatch_to?.slice(5)}</div>}
                                            <div className="text-[10px] text-[#4B5563]">Print: {(o.items || []).filter((i) => (o.pod_items || []).includes(i.book_id)).map((i) => `${i.quantity}× ${i.title}`).join(", ")}</div>
                                        </div>
                                    )}
                                    {/* Customer WhatsApp replies (interakt.py), linked by phone. */}
                                    {o.wa_replies > 0 && (
                                        <Link to={`/admin/whatsapp?order=${encodeURIComponent(o.order_number || o.id)}`}
                                            data-testid={`order-wa-replies-${o.id}`}
                                            className="mt-1 inline-block font-sans text-[11px] text-[#15803D] underline">
                                            💬 {o.wa_replies} WhatsApp repl{o.wa_replies === 1 ? "y" : "ies"}
                                        </Link>
                                    )}
                                    {/* The row still shows the full amount in
                                        the Total column, because that is what
                                        the customer owes. This says the
                                        dashboard has stopped counting it, so
                                        the two cannot look like a discrepancy. */}
                                    {o.written_off && (
                                        <div
                                            data-testid={`order-written-off-${o.id}`}
                                            className="mt-1 inline-block font-mono text-[10px] uppercase tracking-widest text-[#5F5E5A] bg-[#F1EFE8] px-1.5 py-0.5"
                                            title={
                                                o.written_off_by
                                                    ? `Written off by ${o.written_off_by}`
                                                    : "Written off"
                                            }
                                        >
                                            Written off
                                        </div>
                                    )}
                                    {/* Courier + AWB, readable at a glance. It was a
                                        10px grey line, easy to read as "no tracking
                                        yet". Filled from the tracking (truck) button;
                                        changing status alone does not set it. */}
                                    {o.tracking_id && (
                                        <div
                                            data-testid={`order-awb-${o.id}`}
                                            className="mt-2 border-l-2 border-[#002B5C] pl-2 font-sans"
                                        >
                                            <div className="text-[10px] uppercase tracking-widest text-[#4B5563]">
                                                {o.courier || "Courier"}
                                            </div>
                                            <div className="font-mono text-xs text-[#002B5C] break-all">
                                                AWB {o.tracking_id}
                                            </div>
                                            {o.tracking_set_at && (
                                                <div className="text-[10px] text-[#4B5563]">
                                                    added {new Date(o.tracking_set_at).toLocaleDateString("en-IN")}
                                                </div>
                                            )}
                                        </div>
                                    )}
                                    {o.payment_link_sent_at && (
                                        <div className="mt-1 text-[10px] text-[#4B5563]">
                                            link sent{" "}
                                            {new Date(o.payment_link_sent_at).toLocaleDateString("en-IN")}
                                        </div>
                                    )}
                                </td>
                                <td className="px-4 py-3 align-top">
                                    <div className="font-serif text-[#002B5C]">
                                        {o.full_name}
                                    </div>
                                    <div className="text-xs text-[#4B5563] break-all">
                                        <a href={`mailto:${o.email}`} className="hover:text-[#002B5C]">{o.email}</a>
                                    </div>
                                    {o.phone && (
                                        <div className="font-mono text-xs text-[#002B5C] mt-0.5">
                                            <a href={`tel:${o.phone}`} className="hover:text-[#CC0033]">{o.phone}</a>
                                        </div>
                                    )}
                                </td>
                                {/* Dispatch needs the delivery address and phone; before this they
                                    were stored on the order but shown nowhere in the admin. */}
                                <td className="px-4 py-3 align-top text-xs text-[#4B5563] max-w-[220px]">
                                    {o.address_line1 ? (
                                        <>
                                            <div>{o.address_line1}</div>
                                            {o.address_line2 && <div>{o.address_line2}</div>}
                                            <div>
                                                {[o.city, o.state].filter(Boolean).join(", ")}
                                                {o.pincode ? ` — ${o.pincode}` : ""}
                                            </div>
                                        </>
                                    ) : (
                                        <span className="text-[#9CA3AF]">—</span>
                                    )}
                                </td>
                                <td className="px-4 py-3 align-top font-mono text-xs text-[#4B5563] whitespace-nowrap">
                                    {new Date(o.created_at).toLocaleString("en-IN")}
                                </td>
                                {/* Title, author, ISBN and edition — everything needed to pick
                                    the right stock. ISBN/edition are joined from the catalogue
                                    server-side, since order items only snapshot title/author. */}
                                <td className="px-4 py-3 align-top text-xs max-w-[300px]">
                                    {o.items.map((it, i) => (
                                        <div key={i} className="leading-snug mb-2 last:mb-0">
                                            <div className="text-[#002B5C]">
                                                <span className="font-mono text-[#4B5563]">{it.quantity}×</span>{" "}
                                                {it.title}
                                                {it.edition && Number(it.edition) > 1 && (
                                                    <span className="text-[#4B5563]"> ({it.edition}/e)</span>
                                                )}
                                            </div>
                                            {it.author && (
                                                <div className="text-[10px] text-[#4B5563]">{it.author}</div>
                                            )}
                                            {it.isbn && (
                                                <div className="font-mono text-[10px] text-[#4B5563]">
                                                    ISBN {it.isbn}
                                                </div>
                                            )}
                                            {(it.binding || it.size) && (
                                                <div className="text-[10px] text-[#4B5563]">
                                                    {[it.binding, it.size].filter(Boolean).join(" · ")}
                                                </div>
                                            )}
                                        </div>
                                    ))}
                                </td>
                                <td className="px-4 py-3 text-right font-serif text-xl text-[#002B5C]">
                                    {formatINR(o.total)}
                                </td>
                                <td className="px-4 py-3">
                                    <select
                                        value={o.status}
                                        onChange={(e) => onStatusChange(o, e.target.value)}
                                        data-testid={`order-status-${o.id}`}
                                        className="border border-[#E5E7EB] bg-white px-2 py-1 text-xs outline-none focus:border-[#002B5C]"
                                    >
                                        {statusesFor(o).map((s) => (
                                            <option key={s} value={s}>
                                                {s}
                                            </option>
                                        ))}
                                    </select>
                                </td>
                                <td className="px-4 py-3">
                                    <div className="flex items-center gap-2">
                                        {["shipped", "delivered"].includes(o.status) && (
                                            <button
                                                onClick={() => setTrackingFor(o)}
                                                data-testid={`order-tracking-${o.id}`}
                                                title={
                                                    o.tracking_id
                                                        ? "Correct the consignment number and tell the customer"
                                                        : "Add the consignment number and tell the customer"
                                                }
                                                className="inline-flex items-center gap-1.5 border border-[#E5E7EB] hover:border-[#002B5C] text-[#002B5C] px-2.5 py-1 text-xs font-medium transition-colors"
                                            >
                                                <Truck size={12} strokeWidth={1.5} />
                                                {o.tracking_id ? "Tracking" : "Add tracking"}
                                            </button>
                                        )}
                                        {/* Unpaid only. On a paid order there is
                                            nothing to ask Razorpay about, and a
                                            button that always says "already
                                            paid" is a button nobody reads. */}
                                        {o.payment_status !== "paid" && (
                                            <button
                                                onClick={() => onReconcile(o.id)}
                                                disabled={reconciling === o.id}
                                                data-testid={`order-reconcile-${o.id}`}
                                                title="Ask Razorpay whether this order was actually paid, and record it if so"
                                                className="inline-flex items-center gap-1.5 border border-[#E5E7EB] hover:border-[#002B5C] text-[#002B5C] px-2.5 py-1 text-xs font-medium transition-colors disabled:opacity-50"
                                            >
                                                <SearchCheck size={12} strokeWidth={1.5} />
                                                {reconciling === o.id ? "Checking…" : "Check with Razorpay"}
                                            </button>
                                        )}
                                        {o.payment_status !== "paid" && (
                                            <button
                                                onClick={() => onSendPaymentLink(o.id)}
                                                disabled={linking === o.id}
                                                data-testid={`order-paylink-${o.id}`}
                                                title="Email the customer a link to pay for this order with a different method (UPI, another card, net banking, wallet)"
                                                className="inline-flex items-center gap-1.5 border border-[#F59E0B] text-[#854F0B] bg-[#FAEEDA] hover:bg-[#F6E3C4] px-2.5 py-1 text-xs font-medium transition-colors disabled:opacity-50"
                                            >
                                                <Send size={12} strokeWidth={1.5} />
                                                {linking === o.id ? "Sending…" : "Ask to pay another way"}
                                            </button>
                                        )}
                                        <button
                                            onClick={() => onResend(o.id)}
                                            disabled={resending === o.id}
                                            data-testid={`order-resend-${o.id}`}
                                            title="Re-send the order receipt (with invoice) to the customer"
                                            className="inline-flex items-center gap-1.5 border border-[#E5E7EB] hover:border-[#002B5C] text-[#002B5C] px-2.5 py-1 text-xs font-medium transition-colors disabled:opacity-50"
                                        >
                                            <MailCheck size={12} strokeWidth={1.5} />
                                            {resending === o.id ? "Sending…" : "Resend"}
                                        </button>
                                        {/* Cancelled after the parcel left: stock
                                            waits until it actually comes back.
                                            Same conditions the endpoint checks. */}
                                        {o.status === "cancelled" &&
                                            o.payment_status === "paid" &&
                                            o.stock_decremented &&
                                            !o.stock_restored && (
                                                <button
                                                    onClick={() => onRestock(o)}
                                                    disabled={restocking === o.id}
                                                    data-testid={`order-restock-${o.id}`}
                                                    title={o.wh_cancel_pending
                                                        ? "The warehouse has not said yet whether this parcel is still there"
                                                        : "The parcel came back — put its copies back in stock"}
                                                    className="inline-flex items-center gap-1.5 border border-[#15803D] text-[#15803D] hover:bg-[#15803D]/5 px-2.5 py-1 text-xs font-medium transition-colors disabled:opacity-50"
                                                >
                                                    <Undo2 size={12} strokeWidth={1.5} />
                                                    {restocking === o.id ? "Saving…" : "Returned — put back in stock"}
                                                </button>
                                            )}
                                        {/* Superadmin only, bounced only, unpaid
                                            only — the same three conditions the
                                            endpoint enforces. Shown as "Put
                                            back" once written off, so there is
                                            always a way out of it. */}
                                        {mayWriteOff &&
                                            o.status === "bounced" &&
                                            o.payment_status !== "paid" && (
                                                <button
                                                    onClick={() => setWriteOffFor(o)}
                                                    data-testid={`order-write-off-${o.id}`}
                                                    title={
                                                        o.written_off
                                                            ? "Put this amount back into Not collected"
                                                            : "Stop counting this amount as money you are waiting for. Nothing is deleted."
                                                    }
                                                    className={
                                                        o.written_off
                                                            ? "inline-flex items-center gap-1.5 border border-[#E5E7EB] hover:border-[#002B5C] text-[#4B5563] px-2.5 py-1 text-xs font-medium transition-colors"
                                                            : "inline-flex items-center gap-1.5 border border-[#CC0033] text-[#CC0033] hover:bg-[#CC0033]/5 px-2.5 py-1 text-xs font-medium transition-colors"
                                                    }
                                                >
                                                    {o.written_off ? (
                                                        <Undo2 size={12} strokeWidth={1.5} />
                                                    ) : (
                                                        <BanknoteX size={12} strokeWidth={1.5} />
                                                    )}
                                                    {o.written_off ? "Put back" : "Write off"}
                                                </button>
                                            )}
                                        <button
                                            onClick={() => onDownload(o.id, o.order_number)}
                                            disabled={downloading === o.id}
                                            data-testid={`order-invoice-${o.id}`}
                                            title="Download the tax invoice PDF"
                                            className="inline-flex items-center gap-1.5 border border-[#E5E7EB] hover:border-[#002B5C] text-[#002B5C] px-2.5 py-1 text-xs font-medium transition-colors disabled:opacity-50"
                                        >
                                            <FileDown size={12} strokeWidth={1.5} />
                                            {downloading === o.id ? "…" : "Invoice"}
                                        </button>
                                    </div>
                                </td>
                            </tr>
                        ))}
                    </tbody>
                </table>
            </div>
        </div>
    );
}
