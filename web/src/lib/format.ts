/** Dates are stored in UTC and shown in the organization's IANA time zone. */

export function formatDateTime(iso: string | null | undefined, timeZone: string): string {
  if (!iso) return "—";
  return new Intl.DateTimeFormat("en-GB", {
    timeZone,
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(iso));
}

export function formatTimeRange(startIso: string, endIso: string, timeZone: string): string {
  const time = new Intl.DateTimeFormat("en-GB", { timeZone, hour: "2-digit", minute: "2-digit" });
  return `${formatDateTime(startIso, timeZone)} – ${time.format(new Date(endIso))}`;
}

/** "5 h 20 min" of working time; negative values are shown as "… late". */
export function formatWorkingDuration(seconds: number): string {
  const abs = Math.abs(seconds);
  const hours = Math.floor(abs / 3600);
  const minutes = Math.floor((abs % 3600) / 60);
  const text = hours > 0 ? `${hours} h ${minutes} min` : `${minutes} min`;
  return seconds < 0 ? `${text} late` : text;
}

function zoneOffsetMs(date: Date, timeZone: string): number {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone,
    hourCycle: "h23",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  }).formatToParts(date);
  const get = (type: string) => Number(parts.find((p) => p.type === type)?.value);
  const asUtc = Date.UTC(get("year"), get("month") - 1, get("day"), get("hour"), get("minute"), get("second"));
  return asUtc - date.getTime();
}

/**
 * `<input type="datetime-local">` value ("2026-11-20T10:00") read as wall-clock time in the
 * organization's zone -> ISO string in UTC.
 */
export function zonedLocalToIso(local: string, timeZone: string): string {
  const [datePart, timePart] = local.split("T");
  const [y, m, d] = datePart.split("-").map(Number);
  const [hh, mm] = timePart.split(":").map(Number);
  const guess = Date.UTC(y, m - 1, d, hh, mm);
  let ts = guess - zoneOffsetMs(new Date(guess), timeZone);
  ts = guess - zoneOffsetMs(new Date(ts), timeZone); // second pass handles DST edges
  return new Date(ts).toISOString();
}

/** ISO instant -> "2026-11-20T10:00" wall-clock time in the zone (for datetime-local inputs). */
export function isoToZonedLocal(iso: string, timeZone: string): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone,
    hourCycle: "h23",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).formatToParts(new Date(iso));
  const get = (type: string) => parts.find((p) => p.type === type)?.value ?? "00";
  return `${get("year")}-${get("month")}-${get("day")}T${get("hour")}:${get("minute")}`;
}

export function formatTime(iso: string, timeZone: string): string {
  return new Intl.DateTimeFormat("en-GB", { timeZone, hour: "2-digit", minute: "2-digit" }).format(new Date(iso));
}

/** "Mon 16 Nov" for a local date "2026-11-16". */
export function formatDay(day: string): string {
  return new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", weekday: "short", day: "numeric", month: "short" }).format(
    new Date(`${day}T00:00:00Z`),
  );
}

export function formatMinutes(minutes: number): string {
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  if (h === 0) return `${m} min`;
  return m === 0 ? `${h} h` : `${h} h ${m} min`;
}

export const STATUS_LABELS: Record<string, string> = {
  SUBMITTED: "Submitted",
  TRIAGED: "Triaged",
  SCHEDULED: "Scheduled",
  ACCEPTED: "Accepted",
  IN_PROGRESS: "In progress",
  BLOCKED: "Blocked",
  COMPLETED: "Completed",
  REOPENED: "Rework requested",
  CLOSED: "Closed",
  CANCELED: "Canceled",
};

export const PRIORITY_LABELS: Record<string, string> = {
  LOW: "Low",
  NORMAL: "Normal",
  HIGH: "High",
};

/** English count with the right noun form: plural(1, "request") -> "1 request",
 *  plural(2, "request") -> "2 requests", plural(2, "entry", "entries") -> "2 entries". */
export function plural(count: number, one: string, many: string = `${one}s`): string {
  return `${count} ${count === 1 ? one : many}`;
}

/** Same for a unit the API sends in plural form ("requests"): 1 -> "1 request". */
export function countWithUnit(count: number, unitPlural: string): string {
  const one = unitPlural.endsWith("s") ? unitPlural.slice(0, -1) : unitPlural;
  return plural(count, one, unitPlural);
}

/** "Mon 16.11.26" for an instant, in the zone. */
export function formatShortDate(iso: string, timeZone: string): string {
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone,
    weekday: "short",
    day: "2-digit",
    month: "2-digit",
    year: "2-digit",
  }).formatToParts(new Date(iso));
  const get = (type: string) => parts.find((p) => p.type === type)?.value ?? "";
  return `${get("weekday")} ${get("day")}.${get("month")}.${get("year")}`;
}

/** Visit or wished window: "Mon 16.11.26, 09:00–11:00"; over midnight both dates are shown. */
export function formatVisitWindow(startIso: string, endIso: string, timeZone: string): string {
  const startDay = formatShortDate(startIso, timeZone);
  const endDay = formatShortDate(endIso, timeZone);
  const from = formatTime(startIso, timeZone);
  const to = formatTime(endIso, timeZone);
  return startDay === endDay ? `${startDay}, ${from}–${to}` : `${startDay}, ${from} – ${endDay}, ${to}`;
}
