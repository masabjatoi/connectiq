// Pure helpers for the Overview charts. No drawing here, so they can be tested.

/** A round axis maximum at or above `value`, and the gridline steps up to it (0 excluded). */
export function niceScale(value: number, maxTicks = 4): { max: number; ticks: number[] } {
  if (value <= 0) return { max: 1, ticks: [1] };
  const rough = value / maxTicks;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * power).find((s) => s >= rough) ?? 10 * power;
  const max = Math.ceil(value / step) * step;
  const ticks: number[] = [];
  for (let t = step; t <= max + step / 1e6; t += step) ticks.push(Math.round(t * 1e6) / 1e6);
  return { max, ticks };
}

/**
 * SVG path of a column standing on the baseline: square at the bottom, `radius` rounded corners at the top.
 * The radius shrinks for columns too short or narrow to hold it.
 */
export function columnPath(x: number, baseline: number, width: number, height: number, radius = 4): string {
  if (height <= 0 || width <= 0) return "";
  const r = Math.max(0, Math.min(radius, width / 2, height));
  const top = baseline - height;
  return [
    `M${x},${baseline}`,
    `V${top + r}`,
    `Q${x},${top} ${x + r},${top}`,
    `H${x + width - r}`,
    `Q${x + width},${top} ${x + width},${top + r}`,
    `V${baseline}`,
    "Z",
  ].join(" ");
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "2025-03" -> "Mar 2025". */
export function monthLabel(month: string): string {
  const [year, m] = month.split("-");
  return `${MONTHS[Number(m) - 1] ?? m} ${year}`;
}

/**
 * Which month positions get an axis label, so labels never crowd: January of each year when there are many
 * months, otherwise every k-th month.
 */
export function monthTickIndexes(months: string[], maxLabels = 8): number[] {
  if (months.length <= maxLabels) return months.map((_, i) => i);
  const januaries = months.flatMap((m, i) => (m.endsWith("-01") ? [i] : []));
  if (januaries.length >= 2 && januaries.length <= maxLabels) return januaries;
  const every = Math.ceil(months.length / maxLabels);
  return months.flatMap((_, i) => (i % every === 0 ? [i] : []));
}

/** A share as a whole percentage, with "<1%" for small non-zero shares. */
export function share(part: number, whole: number): string {
  if (whole <= 0 || part <= 0) return "0%";
  const pct = (part * 100) / whole;
  return pct < 1 ? "<1%" : `${Math.round(pct)}%`;
}
