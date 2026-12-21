/*
 * Fills in the 4 homepage hero banners (headline, subtitle, chips, buttons,
 * 3D cover, cover-glow background). Run ONCE, AFTER the hero update is deployed:
 *   1. Sign in to Admin on https://www.oakbridge.in
 *   2. Open DevTools (F12) -> Console, paste this whole file, press Enter.
 * It only ADDS these fields to the existing banners (matched by id); images,
 * phone images, alt text and on/off switches are kept, so you can undo it by
 * clearing the Headline in Admin. Your sign-in token is read from this
 * browser and is never printed.
 */
(async () => {
  const API = "https://api.oakbridge.in/api";
  const token = localStorage.getItem("oakbridge_token");
  if (!token) return console.error("Sign in to Admin on www.oakbridge.in first, then run this again.");
  const drafts = [
  {
    "id": "m-1789023190267",
    "bg": "cover",
    "cover": "/api/files/oakbridge/covers/e62358df-f237-4c65-9500-7e2abc54e311.jpg",
    "eyebrow": "New release",
    "title": "Gendering Climate *Futures*",
    "subtitle": "Power, finance and justice in a warming world — why South Asia's women stand at the centre of the climate crisis, and who decides how its money is spent.",
    "chips": "Kalyani Shukla & Sandra V Kurian | Paperback",
    "cta_label": "Order now",
    "link": "/books/542f89b1-9329-4cdf-8e8e-36cb048e336c",
    "cta2_label": "All new releases",
    "cta2_link": "/books",
    "accent": "#F59E0B"
  },
  {
    "id": "m-1789021647414",
    "bg": "cover",
    "cover": "/api/files/oakbridge/covers/2a37c656-14cb-4877-83e7-5ca02cb3a164.png",
    "eyebrow": "New release · 2nd edition",
    "title": "Practical Guide to the *DPDP Act, 2023*",
    "subtitle": "Law and compliance under India's Digital Personal Data Protection Act — a fully revised second edition.",
    "chips": "Puneet Bhasin | Second edition | Paperback",
    "cta_label": "Order now",
    "link": "/books/c3e3e8a8-9f73-4198-ac8f-6ddfa6f58e88",
    "cta2_label": "All new releases",
    "cta2_link": "/books",
    "accent": "#38bdf8"
  },
  {
    "id": "m-1789023152607",
    "bg": "cover",
    "cover": "/api/files/oakbridge/covers/12645822-75d2-44f7-bf6b-6c1be8a4f81e.png",
    "eyebrow": "New release · UPSC",
    "title": "International *Relations*",
    "subtitle": "The essential handbook for UPSC and State Civil Services — aligned with the GS Paper II syllabus on bilateral, regional and global groupings.",
    "chips": "Achal Priyadarshy | UPSC & State PSC | Paperback",
    "cta_label": "Order now",
    "link": "/books/de7e6b37-720b-4549-ac8f-c7bf4c88f776",
    "cta2_label": "All new releases",
    "cta2_link": "/books",
    "accent": "#34d399"
  },
  {
    "id": "m-1789023227924",
    "bg": "cover",
    "cover": "/api/files/oakbridge/covers/7cd92751-380b-4bd8-8808-778f8036363b.png",
    "eyebrow": "New release · தமிழ்",
    "title": "POSH Act — *in Tamil*",
    "subtitle": "A clear Tamil guide to the Sexual Harassment of Women at Workplace Act, 2013 — from the Vishaka guidelines to how complaints are inquired into and resolved.",
    "chips": "தன மாத்ரி குருசாமி | Advocate, Madras High Court | Paperback",
    "cta_label": "Order now",
    "link": "/books/9bc9447e-a8f9-4365-8f1f-4fafb257f49b",
    "cta2_label": "All new releases",
    "cta2_link": "/books",
    "accent": "#fb7185"
  }
];
  const cur = await fetch(`${API}/collections/home_hero_slides`).then((r) => r.json());
  const ids = new Set(cur.items.map((s) => s.id));
  const missing = drafts.filter((d) => !ids.has(d.id)).map((d) => d.title);
  if (missing.length) return console.error("These banners no longer exist — nothing changed:", missing);
  const items = cur.items.map((s) => ({ ...s, ...(drafts.find((d) => d.id === s.id) || {}) }));
  const r = await fetch(`${API}/admin/collections/home_hero_slides`, {
    method: "PUT",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
    body: JSON.stringify({ items }),
  });
  console.log(r.ok ? "Done — reload the homepage." : `Not saved: ${r.status} ${await r.text()}`);
})();
