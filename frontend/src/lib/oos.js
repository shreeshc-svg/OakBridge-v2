import { useEffect, useState } from "react";
import { api } from "./api";
import { isPrerender } from "./runtime";

/*
 * OakBridge Operations System (backend/oos.py). Every call is checked on the
 * server (visibility mode, employee record, per-area access); nothing here
 * decides access.
 */
const g = (u, params) => api.get(`/oos${u}`, { params }).then((r) => r.data);
const post = (u, body) => api.post(`/oos${u}`, body).then((r) => r.data);
const patch = (u, body) => api.patch(`/oos${u}`, body).then((r) => r.data);
const put = (u, body) => api.put(`/oos${u}`, body).then((r) => r.data);
const del = (u) => api.delete(`/oos${u}`).then((r) => r.data);

export const oos = {
    me: () => g("/me"),
    meta: () => g("/meta"),
    people: () => g("/people"),
    books: (q) => g("/books", { q }),
    tasks: (scope) => g("/tasks", { scope }),
    titles: (status) => g("/titles", { status }),
    title: (id) => g(`/titles/${id}`),
    createTitle: (b) => post("/titles", b),
    fromSubmission: (subId) => post(`/titles/from-submission/${subId}`),
    submissionLinks: () => g("/submission-links"),
    editionAlertDone: (id) => post(`/titles/${id}/edition-alert-done`),
    patchStage: (id, key, b) => patch(`/titles/${id}/stages/${key}`, b),
    stageDone: (id, key) => post(`/titles/${id}/stages/${key}/done`),
    stageSkip: (id, key) => post(`/titles/${id}/stages/${key}/skip`),
    uploadAgreement: (id, file) => {
        const fd = new FormData();
        fd.append("file", file);
        return api.post(`/oos/titles/${id}/agreement`, fd).then((r) => r.data);
    },
    // Opened as a blob: the PDF needs the sign-in header, so a plain link can't fetch it.
    openAgreement: async (id) => {
        const w = window.open("", "_blank");
        const r = await api.get(`/oos/titles/${id}/agreement`, { responseType: "blob" });
        const url = URL.createObjectURL(r.data);
        if (w) w.location.href = url; else window.location.href = url;
        setTimeout(() => URL.revokeObjectURL(url), 60000);
    },
    note: (id, text) => post(`/titles/${id}/updates`, { text }),
    stop: (id, text) => post(`/titles/${id}/stop`, { text }),
    resume: (id) => post(`/titles/${id}/resume`),
    deleteTitle: (id) => del(`/titles/${id}`),
    dispatch: (status) => g("/dispatch", { status }),
    createDispatch: (b) => post("/dispatch", b),
    patchDispatch: (id, b) => patch(`/dispatch/${id}`, b),
    deleteDispatch: (id) => del(`/dispatch/${id}`),
    reprints: () => g("/reprints"),
    createReprint: (b) => post("/reprints", b),
    closeReprint: (id) => post(`/reprints/${id}/close`),
    deleteReprint: (id) => del(`/reprints/${id}`),
    settings: () => g("/settings"),
    reports: () => g("/reports"),
    dailyPreview: () => g("/daily-preview"),
    dailyTest: () => post("/daily-test"),
    saveSettings: (b) => put("/settings", b),
    goLive: (clear_trial) => post("/go-live", { clear_trial }),
    setAccess: (empId, sections, notify) => put(`/access/${empId}`, { sections, notify }),
    // Tasks made by people (Dec 2026).
    todo: (id) => g(`/todos/${id}`),
    createTodo: (b) => post("/todos", b),
    patchTodo: (id, b) => patch(`/todos/${id}`, b),
    todoNote: (id, text) => post(`/todos/${id}/note`, { text }),
    todoDone: (id) => post(`/todos/${id}/done`),
    todoReopen: (id) => post(`/todos/${id}/reopen`),
    deleteTodo: (id) => del(`/todos/${id}`),
    // More time (Dec 2026).
    requestMoreTime: (b) => post("/extensions", b),
    extensions: () => g("/extensions"),
    decideMoreTime: (id, approve, note) => post(`/extensions/${id}/decide`, { approve, note }),
};

/**
 * For the "My OOS" buttons (admin sidebar, account menu, My Account): null
 * when this person can't open OOS, else {counts}. Asked once per page load and
 * shared, like useHrmAccess. Never during the prerender.
 */
let cached = null;
let cachedFor = null;

export function useOosAccess(user) {
    const [me, setMe] = useState(null);
    useEffect(() => {
        if (!user || isPrerender()) { setMe(null); return undefined; }
        if (cachedFor !== user.id || !cached) {
            cachedFor = user.id;
            cached = oos.me().catch(() => null);
        }
        let live = true;
        cached.then((v) => live && setMe(v));
        return () => { live = false; };
    }, [user]);
    return me;
}

/** What this person may do in one section (a stage key, "agreements",
 *  "sales", "management", "create_tasks", …). Convenience only — the server
 *  checks every request. */
export const canDo = (me, key, need = "update") =>
    !!me && (me.superadmin || (need === "view" ? ["view", "update"] : ["update"]).includes(me.sections?.[key]));

export const fmtDate = (d) => (d ? new Date(`${String(d).slice(0, 10)}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short" }) : "—");

export const URGENCY = {
    overdue: { label: "Overdue", cls: "bg-[#FDECEC] text-[#A61B1B]" },
    today: { label: "Today", cls: "bg-[#FFF4D6] text-[#8A5A00]" },
    week: { label: "This week", cls: "bg-[#EEF2F7] text-[#334155]" },
    later: { label: "Later", cls: "bg-[#F3F4F6] text-[#4B5563]" },
    none: { label: "No date", cls: "bg-[#F3F4F6] text-[#6B7280]" },
};

export const daysLate = (due) => {
    if (!due) return 0;
    const ms = new Date().setHours(0, 0, 0, 0) - new Date(`${due}T00:00:00`).getTime();
    return Math.round(ms / 86400000);
};
