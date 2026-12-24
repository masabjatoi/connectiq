/** A date in the user's own time zone, as YYYY-MM-DD (not UTC, which can be a day off). */
export function localDate(d: Date = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** A date-only value (YYYY-MM-DD) is a calendar day, not midnight UTC: read it as a local date. */
function toDate(value: string | Date): Date {
  if (value instanceof Date) return value;
  const day = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  return day ? new Date(Number(day[1]), Number(day[2]) - 1, Number(day[3])) : new Date(value);
}

/** One date format everywhere, whatever the browser's locale: "20 Dec 2026". Empty for no value. */
export function showDate(value: string | Date | null | undefined): string {
  if (!value) return "";
  const d = toDate(value);
  return Number.isNaN(d.getTime()) ? "" : `${d.getDate()} ${MONTHS[d.getMonth()]} ${d.getFullYear()}`;
}

/** A moment, in the same format plus a 24-hour time: "20 Dec 2026, 14:05". */
export function showDateTime(value: string | Date | null | undefined): string {
  if (!value) return "";
  const d = toDate(value);
  if (Number.isNaN(d.getTime())) return "";
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${showDate(d)}, ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
