import React from "react";
import { BookOpen, Briefcase, Building2, Calendar, Cpu, Gift, Globe, GraduationCap, Mic, Scale, Sparkles, Users } from "lucide-react";

/** An icon chosen by name in Admin (lib/homeCards.js ICONS). An unknown name shows a book. */
const MAP = { BookOpen, Briefcase, Building2, Calendar, Cpu, Gift, Globe, GraduationCap, Mic, Scale, Sparkles, Users };
export default function HomeIcon({ name, ...p }) {
    const I = MAP[name] || BookOpen;
    return <I {...p} />;
}
