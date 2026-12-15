import React from "react";

/* "Ask Asterisk" anywhere on the site (Dec 2026): opens the chat (and, with a
   prompt, asks it straight away) via the "asterisk:open" event ChatWidget
   listens for. Asterisk is our in-house AI agent (we built the agent; the
   language model underneath is an outside provider's — so "built in-house",
   never "trained in-house"); for signed-in customers it can see their orders. */
export function openAsterisk(prompt, source = "button") {
    window.dispatchEvent(new CustomEvent("asterisk:open", { detail: { prompt, source } }));
}

export default function AskAsterisk({ title = "Questions? Ask Asterisk", text, prompt, source, className = "" }) {
    return (
        <div className={`border border-[#D6E4F5] bg-[#F0F5FF] p-4 md:p-5 flex flex-col sm:flex-row sm:items-center gap-3 ${className}`} data-testid="ask-asterisk">
            <div className="flex-1">
                <div className="font-mono text-[10px] uppercase tracking-widest text-[#0B4A8B]">✳ Asterisk · our in-house AI agent</div>
                <div className="font-serif text-lg text-[#002B5C] mt-1 leading-snug">{title}</div>
                <p className="text-sm text-[#4B5563] mt-1">
                    {text || "Built in-house by Oakbridge. It can check your order's status and answer most questions straight away — any time."}
                </p>
            </div>
            <button type="button" onClick={() => openAsterisk(prompt, source)}
                className="shrink-0 inline-flex items-center justify-center min-h-[48px] px-5 bg-[#002B5C] text-white text-sm font-medium hover:bg-[#0B4A8B]">
                Ask Asterisk →
            </button>
        </div>
    );
}
