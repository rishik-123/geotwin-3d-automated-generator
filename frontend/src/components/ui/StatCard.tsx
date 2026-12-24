import type { ReactNode } from "react";

interface StatCardProps {
  label: string;
  value: ReactNode;
  accent?: "default" | "teal" | "amber" | "rose";
  icon?: ReactNode;
}

const VALUE_COLOR: Record<NonNullable<StatCardProps["accent"]>, string> = {
  default: "text-slate-900",
  teal: "text-teal-700",
  amber: "text-amber-700",
  rose: "text-rose-600",
};

/** Compact KPI metric card for studio dashboards. */
export function StatCard({ label, value, accent = "default", icon }: StatCardProps) {
  return (
    <div className="studio-card p-3.5 text-xs">
      <div className="flex items-center gap-1.5 text-slate-500">
        {icon}
        <span>{label}</span>
      </div>
      <p className={`mt-1 text-lg font-semibold tabular-nums ${VALUE_COLOR[accent]}`}>{value}</p>
    </div>
  );
}
