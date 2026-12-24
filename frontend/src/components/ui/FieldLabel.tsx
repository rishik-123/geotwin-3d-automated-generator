import type { ReactNode } from "react";

interface FieldLabelProps {
  htmlFor?: string;
  children: ReactNode;
  hint?: string;
}

/** Consistent form field label with optional muted helper text. */
export function FieldLabel({ htmlFor, children, hint }: FieldLabelProps) {
  return (
    <div className="mb-1.5 flex items-baseline justify-between gap-2">
      <label htmlFor={htmlFor} className="block text-sm font-medium text-slate-700">
        {children}
      </label>
      {hint && <span className="text-xs text-slate-400">{hint}</span>}
    </div>
  );
}
