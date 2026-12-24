import type { ReactNode } from "react";

type BadgeTone = "neutral" | "teal" | "amber" | "red" | "blue";

const TONE_CLASSES: Record<BadgeTone, string> = {
  neutral: "bg-slate-100 text-slate-700 border-slate-200",
  teal: "bg-teal-50 text-teal-800 border-teal-200",
  amber: "bg-amber-50 text-amber-800 border-amber-200",
  red: "bg-rose-50 text-rose-700 border-rose-200",
  blue: "bg-sky-50 text-sky-800 border-sky-200",
};

interface BadgeProps {
  children: ReactNode;
  tone?: BadgeTone;
  dot?: boolean;
  className?: string;
}

const DOT_COLOR: Record<BadgeTone, string> = {
  neutral: "bg-slate-400",
  teal: "bg-teal-600",
  amber: "bg-amber-500",
  red: "bg-rose-500",
  blue: "bg-sky-600",
};

/** Restraint-first status pill with subtle hairline border. */
export function Badge({ children, tone = "neutral", dot = false, className = "" }: BadgeProps) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-xs font-medium ${TONE_CLASSES[tone]} ${className}`}
    >
      {dot && <span className={`h-1.5 w-1.5 rounded-full ${DOT_COLOR[tone]}`} />}
      {children}
    </span>
  );
}
