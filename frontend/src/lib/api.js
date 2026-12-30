import { tagBooks } from "./binding";
import axios from "axios";

const BACKEND_URL = process.env.REACT_APP_BACKEND_URL;
export const API = `${BACKEND_URL}/api`;

export const api = axios.create({ baseURL: API });

/*
 * Public storefront GETs the API serves from its response cache — the SAME
 * list as PUBLIC_TTLS in backend/cache.py (test-public-cache.mjs keeps the two
 * in step). The server only uses its cache for requests WITHOUT a sign-in
 * header, and these handlers never look at who is asking — so sending the
 * token here only made every signed-in customer (and every admin browsing the
 * shop) miss the cache and wait ~0.5–1.3 s per call instead of milliseconds
 * (measured Dec 2026). The token stays on everything else.
 */
export const PUBLIC_CACHED = [
    /^\/categories$/,
    /^\/books$/,
    /^\/books\/(featured|new-releases|bestsellers)$/,
    /^\/books\/[^/]+$/,
    /^\/books\/[^/]+\/(authors|reviews)$/,
    /^\/authors(\/[^/]+(\/books)?)?$/,
    /^\/(site-content|settings|media\/album)$/,
    /^\/collections\/[^/]+$/,
    /^\/legal(\/[^/]+)?$/,
    /^\/hampers(\/[^/]+)?$/,
    /^\/packs\/[^/]+\/items$/,
    /^\/search\/suggest-index$/,
    /^\/sitemap\.xml$/,
    /^\/reader-feedback$/,
];
export const isPublicCached = (method, url) =>
    (method || "get").toLowerCase() === "get" && PUBLIC_CACHED.some((re) => re.test(String(url || "").split("?")[0]));

// Attach the Bearer token if present — except on the public cached GETs above.
api.interceptors.request.use((config) => {
    const token = localStorage.getItem("oakbridge_token");
    if (token && !isPublicCached(config.method, config.url)) {
        config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
});

/*
 * Tokens live 7 days, and they also stop working if JWT_SECRET is rotated on the
 * server. Without this handler an expired token produced a silent dead end:
 * Account, Orders and Admin all failed their fetches and rendered empty, with no
 * hint that the fix was simply to sign in again.
 *
 * On a 401 we drop the stale token and send the user to /login with a `next`
 * param so they land back where they were. Failures from the auth endpoints
 * themselves are passed through untouched — a wrong password is also a 401, and
 * that has to reach the login form as an error rather than trigger a redirect.
 */
api.interceptors.response.use(
    (r) => r,
    (error) => {
        const status = error?.response?.status;
        const url = error?.config?.url || "";
        const isAuthCall = url.startsWith("/auth/");
        if (status === 401 && !isAuthCall && typeof window !== "undefined") {
            localStorage.removeItem("oakbridge_token");
            const here = window.location.pathname + window.location.search;
            if (!window.location.pathname.startsWith("/login")) {
                window.location.assign(`/login?expired=1&next=${encodeURIComponent(here)}`);
            }
        }
        return Promise.reject(error);
    },
);

// Public
// shelves: also the computed storefront shelves (Print on Demand). Only the
// Bookstore row asks for them; admin pickers must never offer them.
export const fetchCategories = (opts = {}) => api.get("/categories", { params: opts.shelves ? { shelves: true } : {} }).then((r) => r.data);
export const fetchBooks = (params = {}) =>
    api.get("/books", { params }).then((r) => r.data);
/**
 * Same call, but also reports a spelling the server corrected on our behalf.
 *
 * Separate from fetchBooks because that returns a bare array and a dozen call
 * sites destructure it as one; changing its shape to carry metadata would mean
 * touching every one of them for the benefit of a single screen.
 */
export const fetchBooksWithMeta = (params = {}) =>
    api.get("/books", { params }).then((r) => ({
        items: r.data,
        correctedTo: r.headers?.["x-search-corrected-to"] || null,
        // A learned fix (backend/search_learning.py): the note to show and the
        // fix's id, so a click on one of its books can be counted.
        searchNote: (() => { try { return r.headers?.["x-search-note"] ? decodeURIComponent(r.headers["x-search-note"]) : null; } catch { return null; } })(),
        rewriteId: r.headers?.["x-search-rewrite"] || null,
    }));
// Admin → Dashboard → Search that learns (backend/search_learning.py)
export const adminSearchLearning = () => api.get("/admin/search-learning").then((r) => r.data);
export const adminSearchLearningRun = () => api.post("/admin/search-learning/run", {}, { timeout: 200000 }).then((r) => r.data);
export const adminSearchLearningAct = (id, action) => api.post(`/admin/search-learning/${id}/${action}`).then((r) => r.data);
// "The learned fix worked": a visitor clicked one of the books it showed. Anonymous.
export const recordRewriteClick = (rewriteId, bookId) =>
    api.post("/search/rewrite-click", { rewrite_id: rewriteId, book_id: bookId }).catch(() => {});
export const fetchFeatured = () =>
    api.get("/books/featured").then((r) => r.data);
export const fetchNewReleases = (limit = 12, skip = 0) =>
    api.get("/books/new-releases", { params: skip ? { limit, skip } : { limit } }).then((r) => r.data);
export const fetchBestsellers = (limit = 12) =>
    api.get("/books/bestsellers", { params: { limit } }).then((r) => r.data);
export const fetchBook = (id) => api.get(`/books/${id}`).then((r) => r.data);
export const notifyBackInStock = (bookId, email) =>
    api.post(`/books/${bookId}/notify-me`, { email }).then((r) => r.data);
export const subscribeNewsletter = (email, source, shield = {}) =>
    api.post("/newsletter", { email, ...(source ? { source } : {}), ...shield }).then((r) => r.data);

// ====== Razorpay ======
export const createPaymentOrder = (orderId) =>
    api.post("/payments/create-order", { order_id: orderId }).then((r) => r.data);
export const verifyPayment = (payload) =>
    api.post("/payments/verify", payload).then((r) => r.data);
export const submitContact = (payload) =>
    api.post("/contact", payload).then((r) => r.data);
export const createOrder = (payload) =>
    api.post("/orders", payload).then((r) => r.data);
export const fetchOrder = (id) => api.get(`/orders/${id}`).then((r) => r.data);

// Authors
export const fetchAuthors = () => api.get("/authors").then((r) => r.data);
export const fetchAuthor = (id) => api.get(`/authors/${id}`).then((r) => r.data);
// The author records behind a book, for the PDP's About the Author section.
// Empty list is a normal answer, not an error: the book's author may not be in
// the roster at all, in which case the page falls back to book.author_bio.
export const fetchBookAuthors = (id) =>
    api.get(`/books/${id}/authors`).then((r) => r.data);
export const fetchAuthorBooks = (id) =>
    api.get(`/authors/${id}/books`).then((r) => r.data);

// Reviews
export const fetchReviews = (bookId) =>
    api.get(`/books/${bookId}/reviews`).then((r) => r.data);
export const createReview = (bookId, payload) =>
    api.post(`/books/${bookId}/reviews`, payload).then((r) => r.data);

// Auth
export const authLogin = (email, password) =>
    api.post("/auth/login", { email, password }).then((r) => r.data);
export const authRegister = (payload) =>
    api.post("/auth/register", payload).then((r) => r.data);
export const authMe = () => api.get("/auth/me").then((r) => r.data);
// Existing customer agrees to the current Privacy Notice (components/PolicyUpdateNotice).
export const authPolicyConsent = () => api.post("/auth/policy-consent", { agree: true }).then((r) => r.data);
export const verifyOtp = (code) =>
    api.post("/auth/verify-otp", { code }).then((r) => r.data);
export const resendOtp = () =>
    api.post("/auth/resend-otp").then((r) => r.data);
export const forgotPassword = (email) =>
    api.post("/auth/forgot-password", { email }).then((r) => r.data);
export const resetPassword = (token, password) =>
    api.post("/auth/reset-password", { token, password }).then((r) => r.data);
export const syncInventoryFromSheet = () =>
    api.post("/admin/inventory/sync-from-sheet").then((r) => r.data);

// Warehouse system (backend/warehouse.py). Phone screen …
export const whState = () => api.get("/warehouse/state").then((r) => r.data);
// HRM (backend/hrm.py) — access decided on the server from employee records.
export const hrmMe = () => api.get("/hrm/me").then((r) => r.data);
export const hrmPeople = (includeExited = false) => api.get("/hrm/people", { params: includeExited ? { include_exited: true } : {} }).then((r) => r.data.rows || []);
export const hrmAddPerson = (body) => api.post("/hrm/people", body).then((r) => r.data);
export const hrmEditPerson = (id, body) => api.patch(`/hrm/people/${id}`, body).then((r) => r.data);
export const hrmConfirmAll = (ids) => api.post("/hrm/people/confirm", { ids: ids || null }).then((r) => r.data);
export const hrmInvite = (id) => api.post(`/hrm/people/${id}/invite`).then((r) => r.data);
export const hrmCalendar = (fy) => api.get("/hrm/calendar", { params: fy ? { fy } : {} }).then((r) => r.data);
export const hrmSaveCalendar = (fy, rows) => api.put(`/hrm/calendar/${fy}`, { rows }).then((r) => r.data);
export const hrmSettings = () => api.get("/hrm/settings").then((r) => r.data);
export const hrmSaveSettings = (body) => api.put("/hrm/settings", body).then((r) => r.data);
// `v` = the photo's photo_at. The server lets the browser cache the photo for
// an hour, so without a version in the URL a NEW photo kept showing the old
// cached one — people uploaded 3-5 times thinking it hadn't worked (Nov 2026).
export const hrmPhotoBlob = (id, v = "") => api.get(`/hrm/people/${id}/photo`, { responseType: "blob", params: v ? { v } : {} }).then((r) => r.data);
export const hrmUploadPhoto = (id, file) => {
    const fd = new FormData();
    fd.append("file", file);
    return api.post(`/hrm/people/${id}/photo`, fd, { timeout: 60000 }).then((r) => r.data);
};
export const hrmRemovePhoto = (id) => api.post(`/hrm/people/${id}/photo/remove`).then((r) => r.data);
// HRM hiring / onboarding / exit (backend/hrm_lifecycle.py)
export const hiringList = () => api.get("/hrm/hiring").then((r) => r.data);
export const hiringAdd = (body) => api.post("/hrm/hiring", body).then((r) => r.data);
export const hiringEdit = (id, body) => api.patch(`/hrm/hiring/${id}`, body).then((r) => r.data);
export const hiringNote = (id, text) => api.post(`/hrm/hiring/${id}/note`, { text }).then((r) => r.data);
export const hiringFeedback = (id, body) => api.post(`/hrm/hiring/${id}/feedback`, body).then((r) => r.data);
export const hiringCv = (id) => api.get(`/hrm/hiring/${id}/cv`, { responseType: "blob" }).then((r) => r.data);
export const hiringJoin = (id, body) => api.post(`/hrm/hiring/${id}/join`, body).then((r) => r.data);
export const hrmLifecycle = (pid) => api.get(`/hrm/people/${pid}/lifecycle`).then((r) => r.data);
export const hrmChecklist = (pid, body) => api.post(`/hrm/people/${pid}/checklist`, body).then((r) => r.data);
export const hrmExit = (pid, body) => api.post(`/hrm/people/${pid}/exit`, body).then((r) => r.data);
export const hrmExitCancel = (pid) => api.post(`/hrm/people/${pid}/exit/cancel`).then((r) => r.data);
export const hrmLifecycleSettings = () => api.get("/hrm/lifecycle/settings").then((r) => r.data);
export const hrmSaveLifecycleSettings = (body) => api.put("/hrm/lifecycle/settings", body).then((r) => r.data);
// HRM goals (backend/hrm_goals.py)
const HG = "/hrm/goals";
export const goalsPlan = (empId, fy) => api.get(`${HG}/plan`, { params: { ...(empId ? { emp_id: empId } : {}), ...(fy ? { fy } : {}) } }).then((r) => r.data);
export const goalsSaveDraft = (fy, goals) => api.put(`${HG}/plan`, { fy, goals }).then((r) => r.data);
export const goalsSubmit = (fy) => api.post(`${HG}/plan/submit`, { fy }).then((r) => r.data);
export const goalsDecide = (id, body) => api.post(`${HG}/plan/${id}/decide`, body).then((r) => r.data);
export const goalsReopen = (id) => api.post(`${HG}/plan/${id}/reopen`).then((r) => r.data);
export const goalsCheckin = (id, body) => api.post(`${HG}/plan/${id}/checkin`, body).then((r) => r.data);
export const goalsReview = (id, body) => api.post(`${HG}/plan/${id}/review`, body).then((r) => r.data);
export const goalsRate = (id, body) => api.post(`${HG}/plan/${id}/rating`, body).then((r) => r.data);
export const goalsTeam = (fy) => api.get(`${HG}/team`, { params: fy ? { fy } : {} }).then((r) => r.data);
export const goalsRelease = (fy) => api.post(`${HG}/release`, { fy }).then((r) => r.data);
// HRM annual appraisal (backend/hrm_appraisal.py) — CTC only ever comes back
// for HR, or for the employee themselves after release.
const HA = "/hrm/appraisal";
const fyp = (fy) => ({ params: fy ? { fy } : {} });
export const appraisalCycle = (fy) => api.get(`${HA}/cycle`, fyp(fy)).then((r) => r.data);
export const appraisalStart = (body) => api.post(`${HA}/cycle`, body).then((r) => r.data);
export const appraisalRemind = (fy) => api.post(`${HA}/cycle/remind`, { fy }).then((r) => r.data);
export const appraisalAdd = (fy, empId) => api.post(`${HA}/cycle/add`, { fy, emp_id: empId }).then((r) => r.data);
export const appraisalMine = (fy) => api.get(`${HA}/mine`, fyp(fy)).then((r) => r.data);
export const appraisalTeam = (fy) => api.get(`${HA}/team`, fyp(fy)).then((r) => r.data);
export const appraisalGet = (id) => api.get(`${HA}/${id}`).then((r) => r.data);
export const appraisalSaveSelf = (id, body) => api.put(`${HA}/${id}/self`, body).then((r) => r.data);
export const appraisalSaveManager = (id, body) => api.put(`${HA}/${id}/manager`, body).then((r) => r.data);
export const appraisalSaveHr = (id, body) => api.put(`${HA}/${id}/hr`, body).then((r) => r.data);
export const appraisalRelease = (id) => api.post(`${HA}/${id}/release`).then((r) => r.data);
export const appraisalReopen = (id, body) => api.post(`${HA}/${id}/reopen`, body).then((r) => r.data);
export const appraisalAck = (id, body) => api.post(`${HA}/${id}/ack`, body).then((r) => r.data);
export const appraisalLetter = (id) => api.get(`${HA}/${id}/letter.pdf`, { responseType: "blob", timeout: 60000 }).then((r) => r.data);
// HRM exit: resignation / termination / F&F (backend/hrm_separation.py)
const HSP = "/hrm/separation";
export const sepMine = () => api.get(`${HSP}/mine`).then((r) => r.data);
export const sepResign = (body) => api.post(`${HSP}/resign`, body).then((r) => r.data);
export const sepWithdraw = (id) => api.post(`${HSP}/${id}/withdraw`).then((r) => r.data);
export const sepManager = (id, body) => api.post(`${HSP}/${id}/manager`, body).then((r) => r.data);
export const sepAccept = (id, body) => api.post(`${HSP}/${id}/accept`, body).then((r) => r.data);
export const sepBoard = () => api.get(`${HSP}/board`).then((r) => r.data);
export const sepOpenCase = (body) => api.post(`${HSP}/cases`, body).then((r) => r.data);
export const sepCaseStep = (id, step, body) => api.post(`${HSP}/cases/${id}/${step}`, body).then((r) => r.data);
export const sepFnf = (id, body) => api.post(`${HSP}/${id}/fnf`, body).then((r) => r.data);
export const sepLetter = (id) => api.get(`${HSP}/${id}/letter.pdf`, { responseType: "blob", timeout: 60000 }).then((r) => r.data);
// HRM recognition (backend/hrm_recognition.py) — amounts only for the employee and HR
const HRC = "/hrm/recognition";
export const recMine = () => api.get(`${HRC}/mine`).then((r) => r.data.rows || []);
export const recTeam = () => api.get(`${HRC}/team`).then((r) => r.data);
export const recShoutouts = () => api.get(`${HRC}/shoutouts`).then((r) => r.data.rows || []);
export const recGive = (body) => api.post(HRC, body).then((r) => r.data);
export const recSeen = (id) => api.post(`${HRC}/${id}/seen`).then((r) => r.data);
export const recWithdraw = (id) => api.post(`${HRC}/${id}/withdraw`).then((r) => r.data);
export const recCongrats = (id, body) => api.post(`${HRC}/${id}/congrats`, body).then((r) => r.data);
export const recCongratsUndo = (id) => api.post(`${HRC}/${id}/congrats/undo`).then((r) => r.data);
export const recCongratsList = (id) => api.get(`${HRC}/${id}/congrats`).then((r) => r.data);
export const recCongratsLog = () => api.get(`${HRC}/congrats/log`).then((r) => r.data.rows || []);
export const recCongratsHide = (cid, reason) => api.post(`${HRC}/congrats/${cid}/hide`, { reason }).then((r) => r.data);
export const recLetter = (id) => api.get(`${HRC}/${id}/letter.pdf`, { responseType: "blob", timeout: 60000 }).then((r) => r.data);
// HRM My profile (backend/hrm_profile.py): employee edits own; HR sees all; manager = emergency contacts only
export const profileMe = () => api.get("/hrm/profile/me").then((r) => r.data);
export const profileSave = (body) => api.put("/hrm/profile/me", body).then((r) => r.data);
export const profileOverview = () => api.get("/hrm/profile/overview").then((r) => r.data);   // HR: everyone's %, missing, changes
export const profileOf = (empId) => api.get(`/hrm/profile/${empId}`).then((r) => r.data);
// HRM leave (backend/hrm_leave.py)
const HL = "/hrm/leave";
export const leaveSummary = (empId, fy) => api.get(`${HL}/summary`, { params: { ...(empId ? { emp_id: empId } : {}), ...(fy ? { fy } : {}) } }).then((r) => r.data);
export const leaveApply = (body) => api.post(`${HL}/requests`, body).then((r) => r.data);
export const leaveCancel = (id) => api.post(`${HL}/requests/${id}/cancel`).then((r) => r.data);
export const leaveApprovals = () => api.get(`${HL}/approvals`).then((r) => r.data.rows || []);
export const leaveDecide = (id, body) => api.post(`${HL}/requests/${id}/decide`, body).then((r) => r.data);
export const leaveTeam = (start, end) => api.get(`${HL}/team`, { params: { start, end } }).then((r) => r.data);
export const leaveAdjustments = (empId) => api.get(`${HL}/adjustments`, { params: empId ? { emp_id: empId } : {} }).then((r) => r.data.rows || []);
export const leaveAdjust = (body) => api.post(`${HL}/adjustments`, body).then((r) => r.data);
export const leaveSetBalance = (body) => api.post(`${HL}/set-balance`, body).then((r) => r.data);
export const leaveBulk = (body) => api.post(`${HL}/bulk`, body).then((r) => r.data);   // preview: true (default) writes nothing
export const leaveExport = (month) => api.get(`${HL}/export.csv`, { params: { month }, responseType: "blob" }).then((r) => r.data);
export const whLookup = (code, id = "") => api.get("/warehouse/lookup", { params: id ? { id } : { code } }).then((r) => r.data);
// Titles carry HB / PB (lib/binding.js): one title can be on the shelf as both.
export const whBooks = (opts = {}) => api.get("/warehouse/books", { params: opts.all ? { all: true } : {} }).then((r) => tagBooks(r.data));
export const whUploadDoc = (direction, file, practice) => {
    const fd = new FormData();
    fd.append("direction", direction);
    fd.append("practice", practice ? "true" : "false");
    if (file) fd.append("file", file);
    // 3 min: a scanned courier sheet is now read up to 12 pages (was 3).
    return api.post("/warehouse/docs", fd, { timeout: 180000 }).then((r) => r.data);
};
// Amazon / Flipkart daily sheet (backend/warehouse_marketplace.py): preview, then confirm.
export const whMpPreview = (file, sheetDate = "") => {
    const fd = new FormData();
    fd.append("file", file);
    if (sheetDate) fd.append("sheet_date", sheetDate);
    return api.post("/warehouse/marketplace/preview", fd, { timeout: 60000 }).then((r) => r.data);
};
export const whMpConfirm = (id) => api.post(`/warehouse/marketplace/${id}/confirm`, {}, { timeout: 120000 }).then((r) => r.data);
// Short shipments — "label 9, only 7 sent" (backend/warehouse_shortship.py)
export const whOwed = () => api.get("/warehouse/owed").then((r) => r.data.rows || []);
export const whOwedSent = (id, note = "") => api.post(`/warehouse/owed/${id}/sent`, { note }).then((r) => r.data);
export const adminOwed = (status = "open") => api.get("/admin/warehouse/owed", { params: { status } }).then((r) => r.data);
export const adminOwedSent = (id, note = "") => api.post(`/admin/warehouse/owed/${id}/sent`, { note }).then((r) => r.data);
export const adminOwedCancel = (id, note = "") => api.post(`/admin/warehouse/owed/${id}/cancel`, { note }).then((r) => r.data);
export const adminOwedRefundDone = (id, note = "") => api.post(`/admin/warehouse/owed/${id}/refund-done`, { note }).then((r) => r.data);
export const whConfirmDoc = (id, body) => api.post(`/warehouse/docs/${id}/confirm`, body).then((r) => r.data);
export const whReport = (id, note, lineNo) =>
    api.post(`/warehouse/docs/${id}/report`, { note, line_no: lineNo ?? null }).then((r) => r.data);
export const whMove = (body) => api.post("/warehouse/move", body).then((r) => r.data);
export const whInbox = () => api.get("/warehouse/inbox").then((r) => r.data);
export const whOpenOrders = () => api.get("/warehouse/open-orders").then((r) => r.data);
export const whAck = (id, action) => api.post(`/warehouse/docs/${id}/ack`, { action }).then((r) => r.data);
export const whGetDoc = (id) => api.get(`/warehouse/docs/${id}`).then((r) => r.data);
export const whReopen = (id) => api.post(`/warehouse/docs/${id}/reopen`).then((r) => r.data);
export const whCancelledParcel = (orderId, stillHere) =>
    api.post(`/warehouse/orders/${orderId}/cancelled-parcel`, { still_here: stillHere }).then((r) => r.data);
export const whDocFile = (id, admin = false, page = 1) =>
    api.get(admin ? `/admin/warehouse/docs/${id}/file` : `/warehouse/docs/${id}/file`, { responseType: "blob", params: page > 1 ? { page } : {} })
        .then((r) => r.data);
// The next page of a bill / invoice / courier sheet (backend/warehouse_pages.py).
export const whAddPage = (id, file) => {
    const fd = new FormData();
    fd.append("file", file);
    return api.post(`/warehouse/docs/${id}/pages`, fd, { timeout: 180000 }).then((r) => r.data);
};
// Courier runs (Oct 2026): the office builds the label sheet in Admin and
// sends it to the phone already filled in — see backend/courier_runs.py.
const CR = "/admin/warehouse/courier-runs";
export const crList = () => api.get(CR).then((r) => r.data);
export const crCreate = (title) => api.post(CR, { title }).then((r) => r.data);
export const crGet = (id) => api.get(`${CR}/${id}`).then((r) => r.data);
export const crSave = (id, body) => api.put(`${CR}/${id}`, body).then((r) => r.data);
export const crOrders = (runId) => api.get(`${CR}/orders`, { params: { run_id: runId } }).then((r) => r.data);
export const crPaste = (id, text) => api.post(`${CR}/${id}/paste`, { text }).then((r) => r.data);
export const crSend = (id) => api.post(`${CR}/${id}/send`).then((r) => r.data);
export const crRecall = (id) => api.post(`${CR}/${id}/recall`).then((r) => r.data);
export const crDiscard = (id) => api.post(`${CR}/${id}/discard`).then((r) => r.data);
export const crSettings = () => api.get(`${CR}/settings`).then((r) => r.data);
export const crSaveSettings = (lines) => api.put(`${CR}/settings`, { lines }).then((r) => r.data);
export const crLabels = (id, fmt) => api.get(`${CR}/${id}/labels.${fmt}`, { responseType: "blob", timeout: 120000 }).then((r) => r.data);
export const whLabels = (docId, fmt) =>
    api.get(`/warehouse/docs/${docId}/labels.${fmt}`, { responseType: "blob", timeout: 120000 }).then((r) => r.data);
/** Hand a downloaded file to the browser: "Save as" for Word, opens for PDF (print from there). */
export const saveBlob = (blob, filename) => {
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
};
// Admin → Warehouse → Inventory: the warehouse's own counts (warehouse.py).
export const adminWhMpSheets = () => api.get("/admin/warehouse/marketplace/sheets").then((r) => r.data.rows || []);
export const adminWhMpUndo = (date) => api.post(`/admin/warehouse/marketplace/sheets/${date}/undo`).then((r) => r.data);
export const adminWhInventory = () => api.get("/admin/warehouse/inventory").then((r) => ({ ...r.data, rows: tagBooks(r.data?.rows) }));
export const adminWhSetCount = (bookId, count, note) =>
    api.post(`/admin/warehouse/inventory/${bookId}/count`, { count, note }).then((r) => r.data);
// Website stock out of step with the warehouse count: set the website number only (backend/warehouse_match.py).
export const adminWhMatchWebsite = (bookId, note) =>
    api.post(`/admin/warehouse/inventory/${bookId}/match-website`, { note }).then((r) => r.data);
// Shelf count AND website to the same number in one go (backend/warehouse_match.py set_both).
// Count today / reprint soon (backend/warehouse_cycle.py).
export const adminWhCountToday = (n = 10) => api.get("/admin/warehouse/count-today", { params: { n } }).then((r) => r.data);
export const adminWhReprint = (within = 45) => api.get("/admin/warehouse/reprint", { params: { within } }).then((r) => r.data);
export const adminWhSetBoth = (bookId, count, note) =>
    api.post(`/admin/warehouse/inventory/${bookId}/set-both`, { count, note }).then((r) => r.data);
// Files to share: Excel for founders/reports, a vendor catalogue PDF.
export const adminWhInventoryXlsx = () =>
    api.get("/admin/warehouse/inventory/export.xlsx", { responseType: "blob", timeout: 120000 }).then((r) => r.data);
export const adminWhBrochure = (params) =>
    api.get("/admin/warehouse/inventory/brochure.pdf", { params, responseType: "blob", timeout: 180000 }).then((r) => r.data);
export const adminWhInvMove = (bookId, qty, reason, note) =>
    api.post(`/admin/warehouse/inventory/${bookId}/move`, { qty, reason, note }).then((r) => r.data);
// … and the manager view.
export const adminWhOverview = () => api.get("/admin/warehouse/overview").then((r) => r.data);
// adminWhDocs("awaiting_approval") or adminWhDocs({ q, direction, practice, status, date_from, date_to, archived })
export const adminWhDocs = (filter) => {
    const raw = typeof filter === "string" ? { status: filter } : filter || {};
    const params = Object.fromEntries(Object.entries(raw).filter(([, v]) => v !== "" && v != null && v !== false));
    return api.get("/admin/warehouse/docs", { params }).then((r) => r.data);
};
export const adminWhCreateDoc = (direction, file) => {
    const fd = new FormData();
    fd.append("direction", direction);
    if (file) fd.append("file", file);
    return api.post("/admin/warehouse/docs", fd, { timeout: 180000 }).then((r) => r.data);
};
export const adminWhEditDoc = (id, body) => api.patch(`/admin/warehouse/docs/${id}`, body).then((r) => r.data);
// Correct one parcel of a confirmed courier sheet / run (warehouse.adm_edit_parcel):
// books, quantities, recipient, kind — stock moves by the difference.
export const adminWhEditParcel = (docId, no, body) => api.post(`/admin/warehouse/docs/${docId}/parcels/${no}`, body).then((r) => r.data);
export const adminWhEditLines = (id, lines, note) =>
    api.post(`/admin/warehouse/docs/${id}/lines`, { lines, note }).then((r) => r.data);
export const adminWhDeleteDoc = (id) => api.delete(`/admin/warehouse/docs/${id}`).then((r) => r.data);
export const adminWhRestoreDoc = (id) => api.post(`/admin/warehouse/docs/${id}/restore`).then((r) => r.data);
// A shipped carton came back undelivered: copies back to stock, document archived (backend/warehouse_undeliver.py).
export const adminWhNotDelivered = (id, note) => api.post(`/admin/warehouse/docs/${id}/not-delivered`, { note }).then((r) => r.data);
export const adminWhReview = (id, action, note) =>
    api.post(`/admin/warehouse/docs/${id}/review`, { action, note: note || null }).then((r) => r.data);
export const adminWhDoc = (id) => api.get(`/admin/warehouse/docs/${id}`).then((r) => r.data);
export const adminWhUndoDoc = (id) => api.post(`/admin/warehouse/docs/${id}/undo`).then((r) => r.data);
export const adminWhTestCase = (id, on) =>
    api.post(`/admin/warehouse/docs/${id}/test-case`, { on }).then((r) => r.data);
export const adminWhMovements = (bookId, q, before) =>
    api.get("/admin/warehouse/movements", {
        params: { ...(bookId ? { book_id: bookId } : {}), ...(q ? { q } : {}), ...(before ? { before } : {}) },
    }).then((r) => r.data);
export const adminWhUndoMove = (id) => api.post(`/admin/warehouse/movements/${id}/undo`).then((r) => r.data);
export const adminWhAccuracy = (days = 30) =>
    api.get("/admin/warehouse/accuracy", { params: { days } }).then((r) => r.data);
export const adminWhReplay = () => api.post("/admin/warehouse/replay", null, { timeout: 300000 }).then((r) => r.data);
export const adminWhMode = (mode, overrideReason) =>
    api.post("/admin/warehouse/mode", { mode, ...(overrideReason ? { override_reason: overrideReason } : {}) }).then((r) => r.data);
export const adminWhGoLiveCheck = () => api.get("/admin/warehouse/go-live-check").then((r) => r.data);
// Trial re-baseline: warehouse counts := the stock sheet (as synced to the website).
export const adminWhResetFromSheet = (body) => api.post("/admin/warehouse/reset-from-sheet", body, { timeout: 300000 }).then((r) => r.data);

// My account
export const fetchMyOrders = () => api.get("/my/orders").then((r) => r.data);
export const saveCart = (items) =>
    api.put("/my/cart", { items }).then((r) => r.data);
export const loadCart = () => api.get("/my/cart").then((r) => r.data);
export const adminRunCartReminders = () =>
    api.post("/admin/cart-reminders/run?force=true").then((r) => r.data);

// ====== Media library + site imagery ======
/* One request for everyone who asks at the same moment (Dec 2026): on a page
   load the header, footer, cart and page each asked for site content — 3
   identical requests. Only shares a request still in flight; anything later
   fetches fresh, so an admin's edit is never hidden. */
const inflight = {};
const shared = (key, fn) => {
    if (!inflight[key]) inflight[key] = fn().finally(() => { delete inflight[key]; });
    return inflight[key];
};
export const fetchSiteContent = () => shared("site-content", () => api.get("/site-content").then((r) => r.data));
export const adminSetSiteContent = (key, value) =>
    api.put("/admin/site-content", { key, value }).then((r) => r.data);
export const adminListMedia = () => api.get("/admin/media").then((r) => r.data);
export const adminUploadMedia = (file, alt = "") => {
    const form = new FormData();
    form.append("file", file);
    if (alt) form.append("alt", alt);
    return api
        .post("/admin/media", form, { headers: { "Content-Type": "multipart/form-data" } })
        .then((r) => r.data);
};
export const adminDeleteMedia = (id) =>
    api.delete(`/admin/media/${id}`).then((r) => r.data);
/** Photos inside one storage folder — powers Media & Gallery albums. */
export const fetchAlbumPhotos = (prefix) =>
    api.get("/media/album", { params: { prefix } }).then((r) => r.data);
/** Downloadable documents (company profile, price lists, press releases). */
export const adminUploadDoc = (file) => {
    const form = new FormData();
    form.append("file", file);
    return api
        .post("/admin/uploads/doc", form, { headers: { "Content-Type": "multipart/form-data" } })
        .then((r) => r.data);
};
export const adminUpdateCategoryImage = (id, image) =>
    api.patch(`/admin/categories/${id}`, { image }).then((r) => r.data);
/*
 * Where an uploaded file is loaded from.
 *
 * Uploads are stored in S3 and recorded as "/api/files/oakbridge/<folder>/…".
 * Without REACT_APP_MEDIA_BASE every one is fetched THROUGH the API server,
 * which reads it from S3 on each request — every image on the site passing
 * through a 512 MB Render instance.
 *
 * With REACT_APP_MEDIA_BASE set to the CloudFront domain, the public folders
 * below load straight from CloudFront instead. Nothing stored changes: the
 * same "/api/files/…" value is rewritten here at render time, and unsetting the
 * variable is the rollback.
 *
 * ALLOWLIST, NOT A BLANKET REWRITE. The bucket also holds applicants' CVs
 * (cv/) and gated eBook PDFs (ebooks/). Those must keep going through the API,
 * where the admin session / purchase check lives — CloudFront is configured to
 * serve only these folders, and this list must match it.
 */
const MEDIA_BASE = (process.env.REACT_APP_MEDIA_BASE || "").replace(/\/+$/, "");
export const PUBLIC_MEDIA_FOLDERS = ["covers", "media", "authors", "previews", "docs", "events"];
const PUBLIC_MEDIA_RE = new RegExp(`^/api/files/oakbridge/(${PUBLIC_MEDIA_FOLDERS.join("|")})/`);
export const mediaUrl = (u) => {
    if (!u || !u.startsWith("/api/")) return u;
    if (MEDIA_BASE && PUBLIC_MEDIA_RE.test(u)) return `${MEDIA_BASE}${u.slice("/api/files".length)}`;
    return `${BACKEND_URL}${u}`;
};
export const fetchSuggestIndex = () => api.get("/search/suggest-index").then((r) => r.data);
export const logSearch = (q, results, category, correctedTo) =>
    api
        .post("/search/log", {
            q,
            results,
            category: category || null,
            corrected_to: correctedTo || null,
        })
        .catch(() => {});
export const adminSearchLogs = (days = 30) =>
    api.get(`/admin/search-logs?days=${days}`).then((r) => r.data);
export const fetchBookPreview = (id) => api.get(`/books/${id}/preview`).then((r) => r.data);
/** onProgress(percent) — optional; 100 means sent, the server is now rendering the pages. */
export const adminUploadBookPreview = (id, file, onProgress) => {
    const fd = new FormData();
    fd.append("file", file);
    return api.post(`/admin/books/${id}/preview`, fd, onProgress
        ? { onUploadProgress: (e) => e.total && onProgress(Math.round((e.loaded / e.total) * 100)) }
        : undefined).then((r) => r.data);
};
/** {book_id: {pages, filename, uploaded_at}} for every book with "Look inside" pages. */
export const adminFetchBookPreviews = () => api.get("/admin/books/previews").then((r) => r.data);
export const adminRemoveBookPreview = (id) => api.delete(`/admin/books/${id}/preview`).then((r) => r.data);
export const fetchCollection = (key) => api.get(`/collections/${key}`).then((r) => r.data);
// Resolve a collection fetch to the list to render. Once an admin has saved the
// collection ("configured"), its items win even when empty — so a section the
// admin intentionally cleared stays cleared. Only an untouched collection falls
// back to the code defaults. Pass the raw fetchCollection result (or null while
// loading) as `d`.
export const resolveCollection = (d, defaults = []) =>
    d && d.configured ? (Array.isArray(d.items) ? d.items : []) : (d && Array.isArray(d.items) && d.items.length ? d.items : defaults);
/*
 * For Admin screens that read, change and write back. The public copies may be a
 * minute old in the browser (Cache-Control), so saving on top of one would undo
 * whatever was saved in that minute. A fresh address is never answered from there.
 */
const fresh = (path) => api.get(path, { params: { fresh: Date.now() } }).then((r) => r.data);
export const freshCollection = (key) => fresh(`/collections/${key}`);
export const freshSettings = () => fresh("/settings");
// Page content deleted in the last 30 days (backend/content_trash.py).
export const adminDeletedContent = (prefix) => api.get("/admin/collections/deleted", { params: { prefix } }).then((r) => r.data);
export const adminRestoreContent = (id) => api.post(`/admin/collections/deleted/${id}/restore`).then((r) => r.data);
export const adminSaveCollection = (key, items) =>
    api.put(`/admin/collections/${key}`, { items }).then((r) => r.data);
/** Per-book store links (Amazon/Flipkart/Kindle…) from a CSV/XLSX: an ISBN
 *  column plus one column per store (store id or name). dryRun previews only. */
export const adminImportStoreLinks = (file, dryRun = true) => {
    const fd = new FormData();
    fd.append("file", file);
    return api.post(`/admin/books/store-links/import?dry_run=${dryRun ? "true" : "false"}`, fd).then((r) => r.data);
};
export const fetchSettings = () => shared("settings", () => api.get("/settings").then((r) => r.data));
// Print on demand: holidays + cut-off for the dispatch dates (backend/pod.py).
export const fetchPodSchedule = () => api.get("/pod/schedule").then((r) => r.data);
export const adminPodHolidays = () => api.get("/admin/orders/pod-holidays").then((r) => r.data.holidays || []);
export const adminSavePodHolidays = (holidays) => api.put("/admin/orders/pod-holidays", { holidays }).then((r) => r.data.holidays || []);
export const adminPodSettings = () => api.get("/admin/orders/pod-holidays/settings").then((r) => r.data);
export const adminSavePodSettings = (body) => api.put("/admin/orders/pod-holidays/settings", body).then((r) => r.data);
// Festive promotion live right now, or null (backend/promotions.py).
export const fetchPromotion = () => api.get("/promotions/current").then((r) => r.data.promotion || null);
export const adminPromotions = () => api.get("/admin/coupons/promotions").then((r) => r.data.promotions || []);
export const adminSavePromotion = (body, id) =>
    (id ? api.put(`/admin/coupons/promotions/${id}`, body) : api.post("/admin/coupons/promotions", body)).then((r) => r.data);
export const adminDeletePromotion = (id) => api.delete(`/admin/coupons/promotions/${id}`).then((r) => r.data);
export const adminSetSetting = (key, value) =>
    api.put("/admin/settings", { key, value }).then((r) => r.data);

// FAQ / website assistant chatbot
export const sendChat = (message, history = [], extra = {}) =>
    api.post("/chat", { message, history, ...extra }).then((r) => r.data);
// 👍 / 👎 on one Asterisk answer (backend/chat_log.py).
export const sendChatFeedback = (session_id, turn, vote) =>
    api.post("/chat/feedback", { session_id, turn, vote }).then((r) => r.data);

// Contact / enquiry messages (admin)
export const adminListMessages = () => api.get("/admin/messages").then((r) => r.data);
// kind: "messages" | "submissions". force re-sends after the 409 "already sent" answer.
export const adminSendProposalForm = (kind, id, force = false) =>
    api.post(`/admin/${kind}/${id}/send-proposal-form`, { force }).then((r) => r.data);
export const adminDeleteMessage = (id) =>
    api.delete(`/admin/messages/${id}`).then((r) => r.data);

// Legal / policy pages
export const fetchLegal = () => api.get("/legal").then((r) => r.data);
export const fetchLegalPage = (slug) => api.get(`/legal/${slug}`).then((r) => r.data);
export const adminSaveLegal = (slug, content) =>
    api.put(`/admin/legal/${slug}`, { content }).then((r) => r.data);

// Admin
// `range` is {from, to} ISO instants from lib/dateRange, or null for all time.
// Sent as query params rather than a body because it is a GET, and omitted
// entirely when null so the request is byte-identical to the old one.
// The audit log. `period` is all|today|week|month; the server merges the
// audit collection with the payment history and paginates the result.
export const adminAudit = ({ period = "all", page = 1, action = "" } = {}) =>
    api.get("/admin/audit", { params: { period, page, ...(action ? { action } : {}) } })
       .then((r) => r.data);

export const adminStats = (range) =>
    api
        .get("/admin/stats", { params: range ? { from: range.from, to: range.to } : {} })
        .then((r) => r.data);
export const adminDeleteUser = (id) =>
    api.delete(`/admin/users/${id}`).then((r) => r.data);
export const adminDeleteSubmission = (id) =>
    api.delete(`/admin/submissions/${id}`).then((r) => r.data);
export const adminSpamReview = () => api.get("/admin/spam").then((r) => r.data);
export const adminSpamPurge = (payload) =>
    api.post("/admin/spam/purge", payload).then((r) => r.data);
export const adminSetTracking = (id, payload) =>
    api.post(`/admin/orders/${id}/tracking`, payload).then((r) => r.data);
export const adminSendPaymentLink = (id) =>
    api.post(`/admin/orders/${id}/payment-link`).then((r) => r.data);

/**
 * Upload an eBook price list keyed on ISBN.
 *
 * `dryRun` reports what would change without writing, so 110 live titles are
 * never moved on the strength of a column heading nobody checked.
 */
export const adminUploadEbookPriceList = (file, dryRun = false) => {
    const fd = new FormData();
    fd.append("file", file);
    return api
        .post(`/admin/ebooks/price-list?dry_run=${dryRun ? "true" : "false"}`, fd)
        .then((r) => r.data);
};

/**
 * Stamp release_rank onto every book from release_order.json.
 *
 * This is what the "Newest" and "New Arrivals" sorts run on, so an unranked
 * title never surfaces as new however recent it is. dryRun reports without
 * writing.
 */
// Both are additive/repair tools, superadmin-only, and dry-run unless confirmed.
export const adminImportAuthors = (confirm = false) =>
    api.post(`/admin/import-authors?confirm=${confirm ? "true" : "false"}`).then((r) => r.data);
export const adminRepairBookAuthors = (confirm = false) =>
    api.post(`/admin/repair-book-authors?confirm=${confirm ? "true" : "false"}`).then((r) => r.data);
// ---- Packs ----
export const fetchPackItems = (id) => api.get(`/packs/${id}/items`).then((r) => r.data);
export const adminListPacks = (params = {}) =>
    api.get("/admin/packs", { params }).then((r) => r.data);
export const adminCreatePack = (payload) => api.post("/admin/packs", payload).then((r) => r.data);
export const adminUpdatePack = (id, payload) =>
    api.patch(`/admin/packs/${id}`, payload).then((r) => r.data);
export const adminDeletePack = (id) => api.delete(`/admin/packs/${id}`).then((r) => r.data);
export const adminDuplicatePack = (id) =>
    api.post(`/admin/packs/${id}/duplicate`).then((r) => r.data);
export const adminReorderPacks = (ids) =>
    api.post("/admin/packs/reorder", { ids }).then((r) => r.data);

// ---- Gift hampers ----
export const listHampers = () => api.get("/hampers").then((r) => r.data);
export const getHamper = (id) => api.get(`/hampers/${id}`).then((r) => r.data);
export const adminListHampers = (q = "", enabled = "all") =>
    api.get("/admin/hampers", { params: { q, enabled } }).then((r) => r.data);
export const adminCreateHamper = (payload) =>
    api.post("/admin/hampers", payload).then((r) => r.data);
export const adminUpdateHamper = (id, payload) =>
    api.patch(`/admin/hampers/${id}`, payload).then((r) => r.data);
export const adminDeleteHamper = (id) =>
    api.delete(`/admin/hampers/${id}`).then((r) => r.data);
export const adminReorderHampers = (ids) =>
    api.post("/admin/hampers/reorder", { ids }).then((r) => r.data);
export const adminHamperDefaults = () =>
    api.get("/admin/hampers-copy-defaults").then((r) => r.data);

export const adminSendPurchaseNudge = (body = {}) =>
    api.post("/admin/send-purchase-nudge", {
        confirm: false, coupon_code: "", test_to: "", ...body,
    }).then((r) => r.data);
export const adminApplyReleaseOrder = (dryRun = true) =>
    api.post(`/admin/apply-release-order?dry_run=${dryRun ? "true" : "false"}`).then((r) => r.data);

// Asks Razorpay what it actually holds for an unpaid order. Can only move an
// order forward to paid — there is no path in it that marks anything failed.
export const adminReconcilePayment = (id) =>
    api.post(`/admin/orders/${id}/reconcile-payment`).then((r) => r.data);
export const adminListOrders = (archived = false) =>
    api.get("/admin/orders", { params: archived ? { archived: true } : {} }).then((r) => r.data);
// Bulk (backend/orders_cleanup.py, super admin): delete never-paid orders; archive / unarchive any.
export const adminBulkDeleteOrders = (ids, reason) => api.post("/admin/orders/bulk-delete", { ids, reason }).then((r) => r.data);
export const adminBulkArchiveOrders = (ids, archive = true) => api.post("/admin/orders/bulk-archive", { ids, archive }).then((r) => r.data);
/*
 * Accept that a bounced order's money is never arriving, or take that back.
 *
 * Nothing is deleted: the order keeps its row, its invoice number and its place
 * in the CSV, and only leaves the Not collected total. Superadmin only, and the
 * backend refuses it on anything that is paid or not already bounced.
 */
export const adminWriteOffOrder = (id, { written_off = true, note = "", notify = false } = {}) =>
    api.post(`/admin/orders/${id}/write-off`, { written_off, note, notify }).then((r) => r.data);
// "Returned — put back in stock" for a cancelled order whose parcel had left.
export const adminRestockOrder = (id) => api.post(`/admin/orders/${id}/restock`).then((r) => r.data);
export const adminUpdateOrder = (id, status, opts = {}) =>
    api
        .patch(`/admin/orders/${id}`, {
            status,
            // notify defaults to true server-side; sent explicitly so the
            // admin's choice is never inferred from an absent field.
            notify: opts.notify !== false,
            note: opts.note || "",
            ...(opts.courier !== undefined ? { courier: opts.courier } : {}),
            ...(opts.tracking_id !== undefined ? { tracking_id: opts.tracking_id } : {}),
        })
        .then((r) => r.data);
export const adminResendReceipt = (id) =>
    api.post(`/admin/orders/${id}/resend-receipt`).then((r) => r.data);
export const adminDownloadInvoice = async (id, orderNumber) => {
    const res = await api.get(`/admin/orders/${id}/invoice.pdf`, { responseType: "blob" });
    const url = window.URL.createObjectURL(new Blob([res.data], { type: "application/pdf" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `Invoice-${orderNumber || id}.pdf`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.URL.revokeObjectURL(url);
};
export const adminDeleteWaitlistEntry = (id) =>
    api.delete(`/admin/waitlists/${id}`).then((r) => r.data);
export const adminListWaitlists = (source) => {
    const q = source ? `?source=${encodeURIComponent(source)}` : "";
    return api.get(`/admin/waitlists${q}`).then((r) => r.data);
};
export const adminDraftAuthorBio = (bookId) =>
    api.post(`/admin/books/${bookId}/draft-author-bio`).then((r) => r.data);
export const adminBulkDraftAuthorBios = (overwrite = false) =>
    api
        .post(`/admin/books/bulk-draft-author-bios?overwrite=${overwrite}`, null, { timeout: 0 })
        .then((r) => r.data);
export const adminCreateBook = (payload) =>
    api.post("/admin/books", payload).then((r) => r.data);
export const adminUpdateBook = (id, payload) =>
    api.patch(`/admin/books/${id}`, payload).then((r) => r.data);
export const adminDeleteBook = (id) =>
    api.delete(`/admin/books/${id}`).then((r) => r.data);
// Formats: one title as Paperback / Hardback / … (backend/book_formats.py).
export const adminGetBookFormats = (id) =>
    api.get(`/admin/book-formats/${id}`).then((r) => r.data);
export const adminSaveBookFormats = (id, payload) =>
    api.put(`/admin/book-formats/${id}`, payload).then((r) => r.data);
export const adminLookupFormatIsbn = (isbn, bookId) =>
    api.get(`/admin/book-formats/isbn/${encodeURIComponent(String(isbn).trim())}`, { params: { book_id: bookId } }).then((r) => r.data);
export const adminListUsers = () =>
    api.get("/admin/users").then((r) => r.data);
export const adminCreateUser = (payload) =>
    api.post("/admin/users", payload).then((r) => r.data);
export const adminSetUserRole = (id, role) =>
    api.patch(`/admin/users/${id}/role`, { role }).then((r) => r.data);
export const adminSetUserSections = (id, sections) =>
    api.patch(`/admin/users/${id}/sections`, { sections }).then((r) => r.data);

// Coupons
export const validateCoupon = (code, subtotal) =>
    api.post("/coupons/validate", { code, subtotal }).then((r) => r.data);
export const adminListCoupons = () =>
    api.get("/admin/coupons").then((r) => r.data);
export const adminCreateCoupon = (payload) =>
    api.post("/admin/coupons", payload).then((r) => r.data);
export const adminUpdateCoupon = (id, payload) =>
    api.patch(`/admin/coupons/${id}`, payload).then((r) => r.data);
export const adminDeleteCoupon = (id) =>
    api.delete(`/admin/coupons/${id}`).then((r) => r.data);

export const adminUploadCover = (file) => {
    const form = new FormData();
    form.append("file", file);
    return api
        .post(`/admin/uploads/cover`, form, {
            headers: { "Content-Type": "multipart/form-data" },
        })
        .then((r) => r.data);
};

// ---- Careers ----
export const fetchJobs = () => api.get("/collections/careers_jobs").then((r) => r.data);
export const applyForJob = ({ name, phone, email, role, cv, consent, website, form_ms }) => {
    const form = new FormData();
    form.append("name", name);
    form.append("phone", phone);
    form.append("email", email);
    form.append("role", role || "");
    form.append("cv", cv);
    // DPDP tick + the bot screen (honeypot, time on form) — all checked server-side.
    form.append("consent", consent ? "true" : "false");
    form.append("website", website || "");
    if (form_ms != null) form.append("form_ms", String(form_ms));
    return api
        .post("/careers/apply", form, { headers: { "Content-Type": "multipart/form-data" } })
        .then((r) => r.data);
};
export const adminListJobApplications = () =>
    api.get("/admin/job-applications").then((r) => r.data);
// Removes the CV from the object store as well as the row. Superadmin only,
// and there is no undo — see the endpoint for why there is no tombstone.
export const adminDeleteJobApplication = (id) =>
    api.delete(`/admin/job-applications/${id}`).then((r) => r.data);
/*
 * A CV is personal data and no longer sits behind a public URL, so it cannot be
 * a plain <a href> — a browser sends no Authorization header on a navigation.
 * Same pattern as ExportButton and the invoice download: fetch it as a blob
 * with the session, then hand the blob to the browser.
 */
export const adminDownloadCv = async (id) => {
    const res = await api.get(`/admin/job-applications/${id}/cv`, { responseType: "blob" });
    downloadBlob(res, "CV.pdf");
};

// ---- Authors admin ----
export const adminListAuthors = () => api.get("/admin/authors").then((r) => r.data);
export const adminCreateAuthor = (payload) => api.post("/admin/authors", payload).then((r) => r.data);
export const adminUpdateAuthor = (id, payload) =>
    api.patch(`/admin/authors/${id}`, payload).then((r) => r.data);
export const adminDeleteAuthor = (id) => api.delete(`/admin/authors/${id}`).then((r) => r.data);
export const adminReorderAuthors = (ids) =>
    api.put("/admin/authors-order", { ids }).then((r) => r.data);
export const adminSetAuthorOrderMode = (mode) =>
    api.put(`/admin/authors-order-mode?mode=${mode}`).then((r) => r.data);
export const adminUploadAuthorPhoto = (file) => {
    const form = new FormData();
    form.append("file", file);
    return api
        .post(`/admin/uploads/author-photo`, form, {
            headers: { "Content-Type": "multipart/form-data" },
        })
        .then((r) => r.data);
};
export const adminBulkImportBooks = (file) => {
    const form = new FormData();
    form.append("file", file);
    return api
        .post(`/admin/books/bulk-import`, form, {
            headers: { "Content-Type": "multipart/form-data" },
        })
        .then((r) => r.data);
};
export const adminBulkDeleteBooks = (ids) =>
    api.post(`/admin/books/bulk-delete`, { ids }).then((r) => r.data);
export const adminDeleteAllBooks = (confirm) =>
    api
        .post(`/admin/books/bulk-delete`, { delete_all: true, confirm })
        .then((r) => r.data);

// eBook
export const adminUploadEbook = (bookId, file) => {
    const form = new FormData();
    form.append("file", file);
    return api
        .post(`/admin/books/${bookId}/ebook`, form, {
            headers: { "Content-Type": "multipart/form-data" },
        })
        .then((r) => r.data);
};
export const adminRemoveEbook = (bookId) =>
    api.delete(`/admin/books/${bookId}/ebook`).then((r) => r.data);

// Inventory
export const adminLowStock = (threshold = 10) =>
    api.get("/admin/inventory/low-stock", { params: { threshold } }).then((r) => r.data);

// Submissions
export const submitManuscript = (payload) =>
    api.post("/submissions", payload).then((r) => r.data);
export const adminListSubmissions = () =>
    api.get("/admin/submissions").then((r) => r.data);
export const adminUpdateSubmission = (id, status) =>
    api.patch(`/admin/submissions/${id}`, { status }).then((r) => r.data);

export const formatINR = (n) =>
    new Intl.NumberFormat("en-IN", {
        style: "currency",
        currency: "INR",
        maximumFractionDigits: 0,
    }).format(n);

/**
 * The shipping promise, derived from live settings rather than written out by
 * hand. A threshold of 0 means everything ships free — previously the PDP and
 * cart still advertised a ₹1,500 minimum that no longer existed, and the PDP
 * tile rendered the nonsense "On ₹0+".
 *
 * `short` is for the compact PDP tile; the long form is a full sentence.
 */
export const shippingPromise = (settings, { short = false } = {}) => {
    const thr = Number(settings?.free_ship_threshold ?? 0);
    if (!Number.isFinite(thr) || thr <= 0) {
        return short ? "On all orders" : "Free shipping on all orders.";
    }
    return short
        ? `On ${formatINR(thr)}+`
        : `Free shipping on orders over ${formatINR(thr)}.`;
};

/**
 * Save an axios blob response as a file.
 *
 * Honours the filename the SERVER chose. Those names carry a date, so two
 * downloads a week apart do not overwrite each other in the Downloads folder --
 * and the alternative is every screen inventing its own name.
 *
 * The object URL is revoked immediately after the click. It is not optional:
 * each one pins the whole blob in memory for the life of the document, and an
 * admin who exports the catalogue a few times is holding several copies of it.
 */
export const downloadBlob = (res, fallbackName = "download") => {
    const disp = res?.headers?.["content-disposition"] || "";
    const match = disp.match(/filename="?([^";]+)"?/);
    const url = URL.createObjectURL(res.data);
    const a = document.createElement("a");
    a.href = url;
    a.download = match ? match[1] : fallbackName;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
};

export const formatApiError = (err) => {
    const d = err?.response?.data?.detail;
    if (!d) return err?.message || "Something went wrong.";
    if (typeof d === "string") return d;
    if (Array.isArray(d))
        return d
            .map((e) => (e && typeof e.msg === "string" ? e.msg : JSON.stringify(e)))
            .filter(Boolean)
            .join(" ");
    if (d && typeof d.msg === "string") return d.msg;
    return String(d);
};

// Admin → WhatsApp (Interakt) — backend/interakt.py
export const adminWaStatus = () => api.get("/admin/interakt/status").then((r) => r.data);
export const adminWaConfig = (body) => api.put("/admin/interakt/config", body).then((r) => r.data);
export const adminWaTest = (kind) => api.post("/admin/interakt/test", { kind }).then((r) => r.data);
export const adminWaMessages = (params = {}) => api.get("/admin/interakt/messages", { params }).then((r) => r.data);
export const adminWaStats = (days = 30) => api.get("/admin/interakt/stats", { params: { days } }).then((r) => r.data);
export const adminWaReplies = (params = {}) => api.get("/admin/interakt/replies", { params }).then((r) => r.data);
export const adminWaReplyRead = (id) => api.post(`/admin/interakt/replies/${id}/read`).then((r) => r.data);
export const adminWaEvents = () => api.get("/admin/interakt/events").then((r) => r.data);

// Marketing (backend/marketing.py) — public unsubscribe / confirm
export const mkUnsubInfo = (s, t) => api.get(`/m/u/${encodeURIComponent(s)}/${encodeURIComponent(t)}`).then((r) => r.data);
export const mkUnsubscribe = (s, t) => api.post(`/m/u/${encodeURIComponent(s)}/${encodeURIComponent(t)}`).then((r) => r.data);
export const mkConfirm = (c, t) => api.post("/m/confirm", { c, t }).then((r) => r.data);
// … and Admin → Marketing
export const mkDashboard = (days = 30) => api.get("/admin/marketing/dashboard", { params: { days } }).then((r) => r.data);
export const mkHealth = () => api.get("/admin/marketing/health").then((r) => r.data);
/** What the checker learned per provider (bad providers, SES-unverifiable). */
/** Admin → Users: make a marketing list (and draft campaigns) from ticked people or all customers. */
export const mkListFromUsers = (body) => api.post("/admin/marketing/lists/from-users", body).then((r) => r.data);
export const mkProviders = () => api.get("/admin/marketing/providers").then((r) => r.data);
export const mkSettings = () => api.get("/admin/marketing/settings").then((r) => r.data);
export const mkSaveSettings = (body) => api.put("/admin/marketing/settings", body).then((r) => r.data);
export const mkVerify = (emails, autofix = true, ses = true) =>
    api.post("/admin/marketing/verify", { emails, autofix, ses }, { timeout: 120000 }).then((r) => r.data);
export const mkValidateEstimate = () => api.get("/admin/marketing/validate-pending").then((r) => r.data);
export const mkValidatePending = () => api.post("/admin/marketing/validate-pending").then((r) => r.data);
export const mkBulkContacts = (body) => api.post("/admin/marketing/contacts/bulk", body, { timeout: 300000 }).then((r) => r.data);
export const mkBulkDeleteLists = (ids) => api.post("/admin/marketing/lists/bulk-delete", { ids }).then((r) => r.data);
export const mkBulkDeleteCampaigns = (ids) => api.post("/admin/marketing/campaigns/bulk-delete", { ids }).then((r) => r.data);
export const mkDisposableRefresh = () => api.post("/admin/marketing/disposable-refresh", null, { timeout: 60000 }).then((r) => r.data);
export const nlOverview = () => api.get("/admin/marketing/newsletter").then((r) => r.data);
export const nlSave = (body) => api.put("/admin/marketing/newsletter", body).then((r) => r.data);
export const nlDraftNow = () => api.post("/admin/marketing/newsletter/draft-now").then((r) => r.data);
export const nlApprove = (id) => api.post(`/admin/marketing/newsletter/issues/${id}/approve`).then((r) => r.data);
export const nlSkip = (id) => api.post(`/admin/marketing/newsletter/issues/${id}/skip`).then((r) => r.data);
export const mkSystemHealth = () => api.get("/admin/marketing/system-health").then((r) => r.data);
export const mkLearn = () => api.post("/admin/marketing/learn", null, { timeout: 120000 }).then((r) => r.data);
export const mkDismissAlert = (id) => api.post(`/admin/marketing/alerts/${id}/dismiss`).then((r) => r.data);
export const mkSuppressionSync = () => api.post("/admin/marketing/suppression-sync", null, { timeout: 120000 }).then((r) => r.data);
export const mkImport = (file, opts) => {
    const fd = new FormData();
    fd.append("file", file);
    Object.entries(opts || {}).forEach(([k, v]) => fd.append(k, typeof v === "boolean" ? String(v) : v ?? ""));
    return api.post("/admin/marketing/import", fd, { timeout: 300000 }).then((r) => r.data);
};
// Cost of an Amazon SES check before anything is spent; import approval (marketing.py).
export const mkImportEstimate = ({ file, emails, autofix = true }) => {
    const fd = new FormData();
    if (file) fd.append("file", file);
    if (emails) fd.append("emails", emails);
    fd.append("autofix", String(autofix));
    return api.post("/admin/marketing/import/estimate", fd, { timeout: 120000 }).then((r) => r.data);
};
export const mkImports = (status = "pending") => api.get("/admin/marketing/imports", { params: { status } }).then((r) => r.data);
export const mkImportApprove = (id) => api.post(`/admin/marketing/imports/${id}/approve`, null, { timeout: 300000 }).then((r) => r.data);
// Addresses older imports dropped from shared cells: dry run = review list; false = stage for a second person's approval.
export const mkRecoverShared = (dryRun = true) => api.post("/admin/marketing/imports/recover-shared-cells", { dry_run: dryRun }, { timeout: 300000 }).then((r) => r.data);
export const mkImportReject = (id, note = "") => api.post(`/admin/marketing/imports/${id}/reject`, { note }).then((r) => r.data);
export const mkReverify = (listId) => api.post("/admin/marketing/reverify", null, { params: listId ? { list_id: listId } : {}, timeout: 300000 }).then((r) => r.data);
export const mkSync = () => api.post("/admin/marketing/sync", null, { timeout: 300000 }).then((r) => r.data);
export const mkContacts = (params) => api.get("/admin/marketing/contacts", { params }).then((r) => r.data);
export const mkPatchContact = (id, body) => api.patch(`/admin/marketing/contacts/${id}`, body).then((r) => r.data);
export const mkDeleteContact = (id, erase = false) => api.delete(`/admin/marketing/contacts/${id}`, { params: { erase } }).then((r) => r.data);
export const mkLists = () => api.get("/admin/marketing/lists").then((r) => r.data);
// Lists & segments → View / Export (who is in one list or segment).
export const mkListMembers = (id, params = {}) => api.get(`/admin/marketing/lists/${id}/members`, { params }).then((r) => r.data);
export const mkListAddMember = (id, body) => api.post(`/admin/marketing/lists/${id}/members`, body).then((r) => r.data);
export const mkListRemoveMembers = (id, ids) => api.post(`/admin/marketing/lists/${id}/members/remove`, { ids }).then((r) => r.data);
export const mkExportList = (id, format = "xlsx", q = "") =>
    api.get(`/admin/marketing/lists/${id}/export`, { params: { format, ...(q ? { q } : {}) }, responseType: "blob", timeout: 300000 })
        .then((r) => downloadBlob(r, `list.${format}`));
export const mkCreateList = (body) => api.post("/admin/marketing/lists", body).then((r) => r.data);
export const mkRenameList = (id, name) => api.patch(`/admin/marketing/lists/${id}`, { name }).then((r) => r.data);
export const mkRenameImport = (id, name) => api.patch(`/admin/marketing/imports/${id}`, { name }).then((r) => r.data);
export const mkCampaigns = () => api.get("/admin/marketing/campaigns").then((r) => r.data);
// Who got which email, and when (backend/marketing_people.py).
export const mkPeopleSearch = (q) => api.get("/admin/marketing/people", { params: { q } }).then((r) => r.data);
export const mkRecipients = (id, params) => api.get(`/admin/marketing/campaigns/${id}/recipients`, { params }).then((r) => r.data);
export const mkSendEmail = (sendId) => api.get(`/admin/marketing/sends/${sendId}/email`).then((r) => r.data);
export const mkNewCampaign = (body) => api.post("/admin/marketing/campaigns", body).then((r) => r.data);
export const mkCampaign = (id) => api.get(`/admin/marketing/campaigns/${id}`).then((r) => r.data);
export const mkSaveCampaign = (id, body) => api.patch(`/admin/marketing/campaigns/${id}`, body).then((r) => r.data);
export const mkRenameCampaign = (id, name) => api.patch(`/admin/marketing/campaigns/${id}/name`, { name }).then((r) => r.data);
export const mkDuplicate = (id) => api.post(`/admin/marketing/campaigns/${id}/duplicate`).then((r) => r.data);
export const mkAudience = (id) => api.get(`/admin/marketing/campaigns/${id}/audience`).then((r) => r.data);
export const mkPreview = (id) => api.get(`/admin/marketing/campaigns/${id}/preview`).then((r) => r.data);
// Custom fields (sheet columns like offer_link / pass_no) the campaign uses: who lacks one, which values are shared.
export const mkFieldCheck = (id) => api.get(`/admin/marketing/campaigns/${id}/fields`).then((r) => r.data);
// Email templates (marketing.py): saved + built-in starters, and the merge variables.
// Exports (Excel/CSV) and the post-send database clean-up (marketing.py).
export const mkExportCampaign = (id, format = "xlsx") =>
    api.get(`/admin/marketing/campaigns/${id}/export`, { params: { format }, responseType: "blob", timeout: 300000 })
        .then((r) => downloadBlob(r, `campaign-report.${format}`));
export const mkExportContacts = (params = {}, format = "xlsx") =>
    api.get("/admin/marketing/contacts/export", { params: { ...params, format }, responseType: "blob", timeout: 300000 })
        .then((r) => downloadBlob(r, `contacts.${format}`));
export const mkCleanup = (body) => api.post("/admin/marketing/contacts/cleanup", body, { timeout: 300000 }).then((r) => r.data);
// Growth (growth.py): channels funnel, partner links, automations, Merchant feed.
// `p`: a number of days, or { start, end } as YYYY-MM-DD (This month, Last month, Custom…).
const growthParams = (p) => (typeof p === "number" ? { days: p } : p || { days: 30 });
export const mkGrowthFunnel = (p = 30) => api.get("/admin/marketing/growth/funnel", { params: growthParams(p) }).then((r) => r.data);
export const mkGrowthInsights = (p = 30) => api.get("/admin/marketing/growth/insights", { params: growthParams(p) }).then((r) => r.data);
export const mkGrowthSettings = () => api.get("/admin/marketing/growth/settings").then((r) => r.data);
export const mkSaveGrowthSettings = (office_ips) => api.put("/admin/marketing/growth/settings", { office_ips }).then((r) => r.data);
export const mkMyIp = () => api.get("/admin/marketing/growth/my-ip").then((r) => r.data);
export const mkPartners = (days = 90) => api.get("/admin/marketing/growth/partners", { params: { days } }).then((r) => r.data);
export const mkNewPartner = (body) => api.post("/admin/marketing/growth/partners", body).then((r) => r.data);
export const mkSavePartner = (id, body) => api.patch(`/admin/marketing/growth/partners/${id}`, body).then((r) => r.data);
export const mkAutomations = () => api.get("/admin/marketing/growth/automations").then((r) => r.data);
export const mkSaveAutomations = (body) => api.put("/admin/marketing/growth/automations", body).then((r) => r.data);
export const mkAutomationsPreview = () => api.post("/admin/marketing/growth/automations/preview").then((r) => r.data);
export const MERCHANT_FEED_URL = `${API}/feeds/google-merchant.xml`;
export const mkTemplates = () => api.get("/admin/marketing/templates").then((r) => r.data);
export const mkNewTemplate = (body) => api.post("/admin/marketing/templates", body).then((r) => r.data);
export const mkSaveTemplate = (id, body) => api.patch(`/admin/marketing/templates/${encodeURIComponent(id)}`, body).then((r) => r.data);
export const mkDeleteTemplate = (id) => api.delete(`/admin/marketing/templates/${encodeURIComponent(id)}`).then((r) => r.data);
export const mkUseTemplate = (id, name) => api.post(`/admin/marketing/templates/${encodeURIComponent(id)}/use`, { name }).then((r) => r.data);
// Campaign attachments (backend/marketing_attachments.py): real files on every email.
export const mkAddAttachment = (cid, file) => {
    const fd = new FormData();
    fd.append("file", file);
    return api.post(`/admin/marketing/campaigns/${cid}/attachments`, fd, { timeout: 180000 }).then((r) => r.data.attachments || []);
};
export const mkRemoveAttachment = (cid, aid) =>
    api.post(`/admin/marketing/campaigns/${cid}/attachments/${aid}/remove`).then((r) => r.data.attachments || []);
export const mkUploadEmailImage = (file) => {
    const fd = new FormData();
    fd.append("file", file);
    return api.post("/admin/marketing/images", fd, { timeout: 120000 }).then((r) => r.data);
};
export const mkTemplatePreview = (body) => api.post("/admin/marketing/templates/preview", body).then((r) => r.data);
export const mkTestSend = (id, to) => api.post(`/admin/marketing/campaigns/${id}/test`, { to }).then((r) => r.data);
export const mkSend = (id, confirmCount, scheduleAt) =>
    api.post(`/admin/marketing/campaigns/${id}/send`, { confirm_count: confirmCount, schedule_at: scheduleAt || null }).then((r) => r.data);
export const mkCampaignAction = (id, action) => api.post(`/admin/marketing/campaigns/${id}/${action}`).then((r) => r.data);
export const mkReport = (id) => api.get(`/admin/marketing/campaigns/${id}/report`).then((r) => r.data);
// Who did what, when, to a campaign + where its audience came from.
export const mkActivity = (id) => api.get(`/admin/marketing/campaigns/${id}/activity`).then((r) => r.data);

// ====== Admin → Marketing → AI insights (backend/ai_insights.py) ======
// Code computes every number; the model only words it and is checked.
const AI = "/admin/marketing/ai";
const aiOpts = (params = {}) => ({ params, timeout: 60000 });
export const mkAiGrowth = (p = 30, refresh = false) => api.get(`${AI}/growth`, aiOpts({ ...growthParams(p), refresh })).then((r) => r.data);
export const mkAiCampaign = (id, refresh = false) => api.get(`${AI}/campaign/${id}`, aiOpts({ refresh })).then((r) => r.data);
export const mkAiDeliverability = (refresh = false) => api.get(`${AI}/deliverability`, aiOpts({ refresh })).then((r) => r.data);
export const mkAiSubject = (body) => api.post(`${AI}/subject`, body, { timeout: 60000 }).then((r) => r.data);
export const mkAiNextActions = () => api.get(`${AI}/next-actions`, { timeout: 60000 }).then((r) => r.data);
export const mkAiCreateAction = (key) => api.post(`${AI}/next-actions/${encodeURIComponent(key)}/create`).then((r) => r.data);
export const mkAiSettings = () => api.get(`${AI}/settings`).then((r) => r.data);
export const mkAiSaveSettings = (enabled) => api.put(`${AI}/settings`, { enabled }).then((r) => r.data);

// ====== Admin → Email Manager (backend/email_manager_api.py) ======
export const adminEmailManager = () => api.get("/admin/marketing/emails").then((r) => r.data);
export const adminSaveEmailManager = (config) => api.put("/admin/marketing/emails", { config }).then((r) => r.data);
export const adminPreviewEmail = (kind, config) => api.post("/admin/marketing/emails/preview", { kind, config }).then((r) => r.data);
export const adminTestEmail = (kind, config) => api.post("/admin/marketing/emails/test", { kind, config }).then((r) => r.data);
export const adminEmailLog = (kind) => api.get("/admin/marketing/emails/log", { params: kind ? { kind } : {} }).then((r) => r.data);
