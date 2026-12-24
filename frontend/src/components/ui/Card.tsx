import type { ReactNode } from "react";

interface CardProps {
  children: ReactNode;
  className?: string;
}

/** Clean bordered surface card used across the GeoTwin studio. */
export function Card({ children, className = "" }: CardProps) {
  return (
    <div className={`rounded-xl border border-slate-200/90 bg-white shadow-card ${className}`}>
      {children}
    </div>
  );
}
