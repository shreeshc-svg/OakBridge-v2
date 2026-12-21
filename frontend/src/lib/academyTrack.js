import { API, api } from "./api";
import { isStaffBrowser } from "./attribution";

/*
 * Academy insights (Dec 2026; backend/academy_insights.py). Counts visits, clicks
 * and how far people get in registration, for Admin → Academy workshops → Insights.
 *
 * Anonymous visitors: sendBeacon, no sign-in token -> daily tallies only, nothing
 * about the person. Signed-in customers: the same call carries their token, so it
 * also builds their lead record (disclosed in the Privacy Policy). Staff browsers,
 * automated browsers (our prerenderer) and the staff preview send nothing.
 */
const url = `${API}/academy/t`;

export function trackAcademy(kind, key, signedIn = false) {
    try {
        if (typeof window === "undefined" || navigator.webdriver || isStaffBrowser()) return;
        // utm_source=email when they came from one of our campaigns (marketing adds it to the link).
        const utm = new URLSearchParams(window.location.search).get("utm_source") || "";
        const body = JSON.stringify({ kind, key: String(key || "").slice(0, 80), path: window.location.pathname, utm_source: utm.slice(0, 40) });
        if (signedIn) {
            // Through the shared API client, which adds the sign-in token (nothing else reads it).
            api.post("/academy/t", body, { headers: { "Content-Type": "text/plain" } }).catch(() => {});
            return;
        }
        const blob = new Blob([body], { type: "text/plain" });
        if (!(navigator.sendBeacon && navigator.sendBeacon(url, blob))) {
            fetch(url, { method: "POST", body, keepalive: true, headers: { "Content-Type": "text/plain" } }).catch(() => {});
        }
    } catch {
        /* tracking must never break the page */
    }
}

/** A visit / step once per browser session (refreshes and back-and-forth don't inflate it). */
export function trackAcademyOnce(kind, key, signedIn = false) {
    try {
        const k = `oakbridge_acad_${kind}_${key}`;
        if (sessionStorage.getItem(k)) return;
        sessionStorage.setItem(k, "1");
    } catch {
        /* private mode: count anyway */
    }
    trackAcademy(kind, key, signedIn);
}

/** The label of whatever was clicked inside the Academy page (button / link text, or data-track). */
export function clickLabel(target) {
    const el = target && target.closest ? target.closest("a,button,[role=tab]") : null;
    if (!el) return "";
    return (el.getAttribute("data-track") || el.getAttribute("aria-label") || el.textContent || "").replace(/\s+/g, " ").trim().slice(0, 60);
}
