import { API, api } from "./api";
import { isStaffBrowser, oncePerSession, whenPerson } from "./attribution";

/*
 * Academy insights (Dec 2026; backend/academy_insights.py). Counts visits, clicks
 * and how far people get in registration, for Admin → Academy workshops → Insights.
 *
 * Anonymous visitors: sendBeacon, no sign-in token -> daily tallies only, nothing
 * about the person. Signed-in customers: the same call carries their token, so it
 * also builds their lead record (disclosed in the Privacy Policy). Staff browsers,
 * automated browsers (our prerenderer) and the staff preview send nothing.
 *
 * Nothing is sent until the session has proved to be a person's — the rule, and
 * the queue these wait in, are lib/attribution.js "PEOPLE, NOT MACHINES".
 */
const url = `${API}/academy/t`;

const off = () => typeof window === "undefined" || navigator.webdriver || isStaffBrowser();

/** The page and campaign are read NOW; the returned function sends them whenever proof comes. */
function counter(kind, key, signedIn) {
    // utm_source=email when they came from one of our campaigns (marketing adds it to the link).
    const utm = new URLSearchParams(window.location.search).get("utm_source") || "";
    const body = JSON.stringify({ kind, key: String(key || "").slice(0, 80), path: window.location.pathname, utm_source: utm.slice(0, 40), proven: 1 });
    return () => {
        if (signedIn) {
            // Through the shared API client, which adds the sign-in token (nothing else reads it).
            api.post("/academy/t", body, { headers: { "Content-Type": "text/plain" } }).catch(() => {});
            return;
        }
        const blob = new Blob([body], { type: "text/plain" });
        if (!(navigator.sendBeacon && navigator.sendBeacon(url, blob))) {
            fetch(url, { method: "POST", body, keepalive: true, headers: { "Content-Type": "text/plain" } }).catch(() => {});
        }
    };
}

export function trackAcademy(kind, key, signedIn = false) {
    try {
        if (!off()) whenPerson(counter(kind, key, signedIn));
    } catch {
        /* tracking must never break the page */
    }
}

/** A visit / step once per browser session (refreshes and back-and-forth don't inflate it). */
export function trackAcademyOnce(kind, key, signedIn = false) {
    try {
        if (!off()) oncePerSession(`oakbridge_acad_${kind}_${key}`, counter(kind, key, signedIn));
    } catch {
        /* as above */
    }
}

/*
 * Step 1 of the registration is filled in: keep it, so the team can help somebody
 * who then stops (backend/academy_starts.py; the notice is above the button in
 * RegisterModal). `step` is the step they are going to.
 */
export function academyStarted(details, signedIn = false) {
    try {
        if (off()) return;
        whenPerson(() => {
            const body = JSON.stringify({ ...details, proven: 1 });
            const headers = { "Content-Type": "text/plain" };
            if (signedIn) api.post("/academy/start", body, { headers }).catch(() => {});
            else fetch(`${API}/academy/start`, { method: "POST", body, keepalive: true, headers }).catch(() => {});
        });
    } catch {
        /* the registration must never fail because of this */
    }
}

/** The label of whatever was clicked inside the Academy page (button / link text, or data-track). */
export function clickLabel(target) {
    const el = target && target.closest ? target.closest("a,button,[role=tab]") : null;
    if (!el) return "";
    return (el.getAttribute("data-track") || el.getAttribute("aria-label") || el.textContent || "").replace(/\s+/g, " ").trim().slice(0, 60);
}
