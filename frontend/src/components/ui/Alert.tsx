import type { ReactNode } from "react";

type AlertTone = "error" | "warning" | "info" | "success";

const ALERT_CLASSES: Record<AlertTone, string> = {
  error: "border-rose-200 bg-rose-50 text-rose-700",
  warning: "border-amber-200 bg-amber-50 text-amber-800",
  info: "border-sky-200 bg-sky-50 text-sky-800",
  success: "border-teal-200 bg-teal-50 text-teal-800",
};

interface AlertProps {
  tone?: AlertTone;
  children: ReactNode;
  className?: string;
}

/** Clean inline notification banner. */
export function Alert({ tone = "info", children, className = "" }: AlertProps) {
  return (
    <div
      role={tone === "error" ? "alert" : "status"}
      className={`rounded-lg border px-3.5 py-2.5 text-xs ${ALERT_CLASSES[tone]} ${className}`}
    >
      {children}
    </div>
  );
}
