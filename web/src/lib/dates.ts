/**
 * Date and time text fields (WEB-05): the user types "dd.mm.yy" and "HH:MM" (24 h);
 * forms keep the ISO-like values they always had ("YYYY-MM-DD", "HH:MM",
 * "YYYY-MM-DDTHH:MM" wall-clock time in the org zone). Pure functions, unit-tested.
 */

export interface YearRange {
  min: number;
  max: number;
}

/** Allowed years: the previous year … two years ahead (relative to `now`). */
export function yearRange(now: Date = new Date()): YearRange {
  const year = now.getFullYear();
  return { min: year - 1, max: year + 2 };
}

const pad = (n: number) => String(n).padStart(2, "0");

export function isoDate(year: number, month: number, day: number): string {
  return `${year}-${pad(month)}-${pad(day)}`;
}

export function daysInMonth(year: number, month: number): number {
  return new Date(Date.UTC(year, month, 0)).getUTCDate();
}

/** "2026-11-25" -> "25.11.26"; anything else -> "". */
export function formatDateText(value: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  return m ? `${m[3]}.${m[2]}.${m[1].slice(2)}` : "";
}

/** Keep what the user types in the "dd.mm.yy" shape: digits only, dots added
 *  automatically ("2511" -> "25.11"). A pasted "25.11.2026" becomes "25.11.26". */
export function maskDateText(raw: string): string {
  const full = /^\s*(\d{1,2})\.(\d{1,2})\.(\d{4})\s*$/.exec(raw);
  if (full) return `${full[1].padStart(2, "0")}.${full[2].padStart(2, "0")}.${full[3].slice(2)}`;
  const digits = raw.replace(/\D/g, "").slice(0, 6);
  const parts = [digits.slice(0, 2), digits.slice(2, 4), digits.slice(4, 6)].filter(Boolean);
  return parts.join(".");
}

export type ParseResult = { ok: true; value: string } | { ok: false; error: string };

/** Strict "dd.mm.yy" -> "YYYY-MM-DD" (the day always comes first, never the month). */
export function parseDateText(text: string, range: YearRange): ParseResult {
  const m = /^(\d{2})\.(\d{2})\.(\d{2})$/.exec(text.trim());
  if (!m) return { ok: false, error: "Enter the date as dd.mm.yy, e.g. 25.11.26" };
  const day = Number(m[1]);
  const month = Number(m[2]);
  const year = 2000 + Number(m[3]);
  if (month < 1 || month > 12) return { ok: false, error: "The month must be 01–12" };
  if (day < 1 || day > daysInMonth(year, month)) return { ok: false, error: "This day does not exist in that month" };
  if (year < range.min || year > range.max) {
    return { ok: false, error: `The year must be between ${range.min} and ${range.max}` };
  }
  return { ok: true, value: isoDate(year, month, day) };
}

/** "1330" -> "13:30" while typing. */
export function maskTimeText(raw: string): string {
  const digits = raw.replace(/\D/g, "").slice(0, 4);
  return digits.length > 2 ? `${digits.slice(0, 2)}:${digits.slice(2)}` : digits;
}

/** Strict 24-hour "HH:MM". */
export function parseTimeText(text: string): ParseResult {
  const m = /^(\d{2}):(\d{2})$/.exec(text.trim());
  if (!m) return { ok: false, error: "Enter the time as HH:MM (24 h), e.g. 09:30" };
  const h = Number(m[1]);
  const min = Number(m[2]);
  if (h > 23 || min > 59) return { ok: false, error: "The time must be between 00:00 and 23:59" };
  return { ok: true, value: `${m[1]}:${m[2]}` };
}

/** "2026-11-25T09:30" -> ["2026-11-25", "09:30"]; "" -> ["", ""]. */
export function splitLocalDateTime(value: string): [string, string] {
  const m = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})/.exec(value);
  return m ? [m[1], m[2]] : ["", ""];
}

/** The calendar grid of a month, Monday first: 6 weeks of ISO dates (with the days of
 *  the neighbouring months so every row is full). */
export function monthGrid(year: number, month: number): string[] {
  const first = new Date(Date.UTC(year, month - 1, 1));
  const offset = (first.getUTCDay() + 6) % 7; // Monday = 0
  const cells: string[] = [];
  for (let i = 0; i < 42; i += 1) {
    const d = new Date(Date.UTC(year, month - 1, 1 - offset + i));
    cells.push(isoDate(d.getUTCFullYear(), d.getUTCMonth() + 1, d.getUTCDate()));
  }
  return cells;
}

/** ISO date `days` later (or earlier, if negative). */
export function addDaysIso(value: string, days: number): string {
  const [y, m, d] = value.split("-").map(Number);
  const date = new Date(Date.UTC(y, m - 1, d + days));
  return isoDate(date.getUTCFullYear(), date.getUTCMonth() + 1, date.getUTCDate());
}

export function todayIso(now: Date = new Date()): string {
  return isoDate(now.getFullYear(), now.getMonth() + 1, now.getDate());
}
