/**
 * A workshop's day in words: "Fri, 5 February 2027" / "5 Feb".
 *
 * Spelled out by hand, never toLocaleDateString: its wording depends on the
 * browser. The build's Chrome wrote "Fri 5 February, 2027" into /academy and
 * visitors' Chrome wrote "Fri, 5 February 2027", so React threw the whole
 * prerendered page away and drew it again (error #418, seen live 28 Dec 2026).
 */
const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

function parts(iso) {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || ""));
    if (!m) return null;
    const at = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]));
    return at.getUTCMonth() === +m[2] - 1 ? { d: at.getUTCDate(), w: DAYS[at.getUTCDay()], m: MONTHS[at.getUTCMonth()], y: +m[1] } : null;
}

export const longDay = (iso) => { const p = parts(iso); return p ? `${p.w}, ${p.d} ${p.m} ${p.y}` : ""; };
export const shortDay = (iso) => { const p = parts(iso); return p ? `${p.d} ${p.m.slice(0, 3)}` : ""; };
