import React from "react";

/*
 * "Aster" — the assistant's face: the asterisk itself with a small face in the
 * middle, navy on the amber launcher. Blinks and turns a sixth now and then
 * (index.css .aster-*); still for reduced-motion users.
 */
export default function Aster({ size = 34 }) {
    return (
        <svg className="aster-char" width={size} height={size} viewBox="0 0 46 46" aria-hidden="true" focusable="false">
            <g className="aster-arms" fill="#002B5C">
                <rect x="20" y="2" width="6" height="42" rx="3" />
                <rect x="20" y="2" width="6" height="42" rx="3" transform="rotate(60 23 23)" />
                <rect x="20" y="2" width="6" height="42" rx="3" transform="rotate(-60 23 23)" />
            </g>
            <circle cx="23" cy="23" r="11" fill="#FBF8F1" />
            <g className="aster-eyes" fill="#002B5C">
                <ellipse cx="19.3" cy="22" rx="1.9" ry="2.6" />
                <ellipse cx="26.7" cy="22" rx="1.9" ry="2.6" />
            </g>
            <path d="M19.5 26.6q3.5 2.6 7 0" stroke="#CC0033" strokeWidth="1.6" fill="none" strokeLinecap="round" />
        </svg>
    );
}
