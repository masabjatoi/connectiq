// Two small single-series charts in plain HTML/SVG (no chart library): horizontal bars for categories and
// levels, columns for connections per month. One series colour, text in text colours, values reachable without
// hovering (direct labels on bars, the table view for months).

import { Tooltip } from "antd";
import { useEffect, useRef, useState } from "react";

import { columnPath, monthLabel, monthTickIndexes, niceScale, share } from "../../lib/charts";

export interface BarItem {
  key: string;
  label: string;
  value: number;
}

interface HBarProps {
  items: BarItem[];
  total: number; // what the share in the tooltip is a share of
  selected?: string[];
  onSelect?: (key: string) => void;
  ariaLabel: string;
}

export function HBarChart({ items, total, selected = [], onSelect, ariaLabel }: HBarProps) {
  const max = Math.max(1, ...items.map((i) => i.value));
  return (
    <div className="ciq-viz ciq-hbar" role="list" aria-label={ariaLabel}>
      {items.map((item) => {
        const pct = (item.value * 100) / max;
        const isSelected = selected.includes(item.key);
        const body = (
          <>
            <span className="ciq-hbar-label">{item.label}</span>
            <span className="ciq-hbar-track">
              <span className="ciq-hbar-bar" style={{ width: `calc((100% - 56px) * ${pct / 100})` }} />
              <span className="ciq-hbar-value">{item.value.toLocaleString()}</span>
            </span>
          </>
        );
        const tip = `${item.label}: ${item.value.toLocaleString()} (${share(item.value, total)})`;
        return (
          <Tooltip key={item.key} title={tip} mouseEnterDelay={0.05}>
            {onSelect ? (
              <button
                type="button"
                role="listitem"
                className={`ciq-hbar-row ciq-hbar-button${isSelected ? " is-selected" : ""}`}
                aria-pressed={isSelected}
                aria-label={`${tip}. Show these connections.`}
                onClick={() => onSelect(item.key)}
              >
                {body}
              </button>
            ) : (
              <div role="listitem" className="ciq-hbar-row" tabIndex={0} aria-label={tip}>
                {body}
              </div>
            )}
          </Tooltip>
        );
      })}
    </div>
  );
}

function useWidth<T extends HTMLElement>(): [React.RefObject<T>, number] {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    setWidth(el.clientWidth);
    const observer = new ResizeObserver((entries) => setWidth(entries[0]?.contentRect.width ?? el.clientWidth));
    observer.observe(el);
    return () => observer.disconnect();
  }, []);
  return [ref, width];
}

interface ColumnProps {
  months: { month: string; count: number }[];
  ariaLabel: string;
}

const HEIGHT = 220;
const PAD = { top: 12, right: 8, bottom: 26, left: 44 };

export function MonthColumnChart({ months, ariaLabel }: ColumnProps) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  const plotW = Math.max(0, width - PAD.left - PAD.right);
  const plotH = HEIGHT - PAD.top - PAD.bottom;
  const baseline = PAD.top + plotH;
  const { max, ticks } = niceScale(Math.max(0, ...months.map((m) => m.count)));
  const slot = months.length ? plotW / months.length : 0;
  const colW = Math.max(1, Math.min(24, slot - 2)); // a 2px surface gap at least between columns
  const labelAt = new Set(monthTickIndexes(months.map((m) => m.month), Math.max(2, Math.floor(plotW / 70))));
  const y = (v: number) => (v / max) * plotH;
  const hovered = hover !== null ? months[hover] : undefined;

  return (
    <div className="ciq-viz ciq-columns" ref={ref} onPointerLeave={() => setHover(null)}>
      {width > 0 && (
        <svg width={width} height={HEIGHT} role="img" aria-label={ariaLabel}>
          {ticks.map((t) => (
            <g key={t}>
              <line className="ciq-grid" x1={PAD.left} x2={PAD.left + plotW} y1={baseline - y(t)} y2={baseline - y(t)} />
              <text className="ciq-axis-text" x={PAD.left - 6} y={baseline - y(t)} dy="0.32em" textAnchor="end">
                {t.toLocaleString()}
              </text>
            </g>
          ))}
          <line className="ciq-baseline" x1={PAD.left} x2={PAD.left + plotW} y1={baseline} y2={baseline} />
          {months.map((m, i) => {
            const x = PAD.left + i * slot + (slot - colW) / 2;
            return (
              <g key={m.month}>
                <path className={`ciq-column${hover === i ? " is-hover" : ""}`} d={columnPath(x, baseline, colW, y(m.count))} />
                {labelAt.has(i) && (
                  <text className="ciq-axis-text" x={PAD.left + i * slot + slot / 2} y={baseline + 16} textAnchor="middle">
                    {monthLabel(m.month).replace(" 20", " '")}
                  </text>
                )}
                {/* The hit target is the whole slot, not just the painted column. */}
                <rect
                  className="ciq-hit"
                  x={PAD.left + i * slot}
                  y={PAD.top}
                  width={slot}
                  height={plotH}
                  tabIndex={0}
                  aria-label={`${monthLabel(m.month)}: ${m.count.toLocaleString()} connections`}
                  onPointerEnter={() => setHover(i)}
                  onFocus={() => setHover(i)}
                  onBlur={() => setHover(null)}
                />
              </g>
            );
          })}
        </svg>
      )}
      {hovered && hover !== null && (
        <div
          className="ciq-chart-tip"
          style={{
            left: Math.min(Math.max(PAD.left + hover * slot + slot / 2, 70), width - 70),
            top: Math.max(0, baseline - y(hovered.count) - 60),
          }}
        >
          <strong>{hovered.count.toLocaleString()}</strong>
          <span>connections in {monthLabel(hovered.month)}</span>
        </div>
      )}
    </div>
  );
}
