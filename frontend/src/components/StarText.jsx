import React from "react";

/** Admin's *word* → the accent colour. Used by the homepage and by Admin's preview of it. */
export default function renderRich(text, cls = "text-[#CC0033] not-italic") {
    return String(text || "")
        .split(/(\*[^*]+\*)/g)
        .map((p, i) =>
            p.length > 2 && p.startsWith("*") && p.endsWith("*") ? (
                <em key={i} className={cls}>{p.slice(1, -1)}</em>
            ) : (
                <React.Fragment key={i}>{p}</React.Fragment>
            ),
        );
}
