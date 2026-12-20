import type { ReactNode } from "react";
import { Link } from "react-router-dom";

export interface StatItem {
  label: string;
  value: ReactNode;
  /** A short line under the number: what it's compared to, or a link to the people behind it. */
  hint?: ReactNode;
  /** Opens the records behind the number. */
  to?: string;
  /** The number needs attention (something overdue or conflicting). */
  warn?: boolean;
}

/** Numbers in a row of equal cells divided by hairlines. A cell with `to` opens what it counts. */
export function StatGrid({ items, min = 150 }: { items: StatItem[]; min?: number }) {
  return (
    <div className="stat-grid" style={{ gridTemplateColumns: `repeat(auto-fill, minmax(${min}px, 1fr))` }}>
      {items.map((s) => {
        const body = (
          <>
            <div className="stat-label">{s.label}</div>
            <div className={`stat-value${s.warn ? " is-warn" : ""}`}>{typeof s.value === "number" ? s.value.toLocaleString() : s.value}</div>
            {s.hint && <div className="stat-hint">{s.hint}</div>}
          </>
        );
        return s.to ? (
          <Link key={s.label} to={s.to} className="stat-cell is-link">
            {body}
          </Link>
        ) : (
          <div key={s.label} className="stat-cell">
            {body}
          </div>
        );
      })}
    </div>
  );
}
