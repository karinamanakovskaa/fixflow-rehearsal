"use client";

import { CalendarDays, ChevronLeft, ChevronRight } from "lucide-react";
import { Popover as PopoverPrimitive } from "radix-ui";
import * as React from "react";

import { Input } from "@/components/ui/form-controls";
import {
  addDaysIso,
  formatDateText,
  maskDateText,
  maskTimeText,
  monthGrid,
  parseDateText,
  parseTimeText,
  splitLocalDateTime,
  todayIso,
  yearRange,
  type YearRange,
} from "@/lib/dates";
import { cn } from "@/lib/utils";

/*
 * Date fields that behave the same in every browser (no native date inputs, whose
 * segment order depends on the browser locale): typed text "dd.mm.yy" / "HH:MM" (24 h)
 * plus a pop-up calendar. Values stay "YYYY-MM-DD", "HH:MM" and "YYYY-MM-DDTHH:MM".
 */

const MONTHS = [
  "January",
  "February",
  "March",
  "April",
  "May",
  "June",
  "July",
  "August",
  "September",
  "October",
  "November",
  "December",
];
const WEEKDAYS: [string, string][] = [
  ["Mo", "Monday"],
  ["Tu", "Tuesday"],
  ["We", "Wednesday"],
  ["Th", "Thursday"],
  ["Fr", "Friday"],
  ["Sa", "Saturday"],
  ["Su", "Sunday"],
];

function longDate(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return `${d} ${MONTHS[m - 1]} ${y}`;
}

function joinIds(...ids: (string | undefined | null | false)[]): string | undefined {
  const list = ids.filter(Boolean) as string[];
  return list.length ? list.join(" ") : undefined;
}

// --- calendar ---------------------------------------------------------------------------------

interface CalendarProps {
  value: string;
  onSelect: (iso: string) => void;
  range: YearRange;
  today: string;
}

export function Calendar({ value, onSelect, range, today }: CalendarProps) {
  const inRange = (iso: string) => {
    const y = Number(iso.slice(0, 4));
    return y >= range.min && y <= range.max;
  };
  const clamp = (iso: string) => {
    if (inRange(iso)) return iso;
    return Number(iso.slice(0, 4)) < range.min ? `${range.min}-01-01` : `${range.max}-12-31`;
  };
  const [focused, setFocused] = React.useState(() => clamp(value || today));
  const [moved, setMoved] = React.useState(false);
  const year = Number(focused.slice(0, 4));
  const month = Number(focused.slice(5, 7));
  const grid = monthGrid(year, month);
  const gridRef = React.useRef<HTMLTableElement>(null);

  React.useEffect(() => {
    if (!moved) return;
    gridRef.current?.querySelector<HTMLButtonElement>(`button[data-iso="${focused}"]`)?.focus();
  }, [focused, moved]);

  const go = (iso: string, byKeyboard: boolean) => {
    setFocused(clamp(iso));
    setMoved(byKeyboard);
  };
  const shiftMonth = (delta: number) => {
    const d = new Date(Date.UTC(year, month - 1 + delta, 1));
    const last = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 0)).getUTCDate();
    const day = Math.min(Number(focused.slice(8, 10)), last);
    go(`${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}`, false);
  };

  const onKeyDown = (e: React.KeyboardEvent) => {
    const steps: Record<string, number> = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 };
    if (e.key in steps) {
      e.preventDefault();
      go(addDaysIso(focused, steps[e.key]), true);
    } else if (e.key === "PageUp" || e.key === "PageDown") {
      e.preventDefault();
      shiftMonth(e.key === "PageUp" ? -1 : 1);
      setMoved(true);
    }
  };

  const years: number[] = [];
  for (let y = range.min; y <= range.max; y += 1) years.push(y);
  const firstOfRange = year === range.min && month === 1;
  const lastOfRange = year === range.max && month === 12;

  return (
    <div className="flex w-72 flex-col gap-2">
      <div className="flex items-center gap-1">
        <button
          type="button"
          className="inline-flex size-8 items-center justify-center rounded-md hover:bg-accent disabled:opacity-40"
          aria-label="Previous month"
          disabled={firstOfRange}
          onClick={() => shiftMonth(-1)}
        >
          <ChevronLeft className="size-4" aria-hidden="true" />
        </button>
        <select
          aria-label="Month"
          className="h-8 flex-1 rounded-md border border-input bg-background px-1 text-sm"
          value={month}
          onChange={(e) => go(`${year}-${String(e.target.value).padStart(2, "0")}-01`, false)}
        >
          {MONTHS.map((name, i) => (
            <option key={name} value={i + 1}>
              {name}
            </option>
          ))}
        </select>
        <select
          aria-label="Year"
          className="h-8 w-20 rounded-md border border-input bg-background px-1 text-sm"
          value={year}
          onChange={(e) => go(`${e.target.value}-${String(month).padStart(2, "0")}-01`, false)}
        >
          {years.map((y) => (
            <option key={y} value={y}>
              {y}
            </option>
          ))}
        </select>
        <button
          type="button"
          className="inline-flex size-8 items-center justify-center rounded-md hover:bg-accent disabled:opacity-40"
          aria-label="Next month"
          disabled={lastOfRange}
          onClick={() => shiftMonth(1)}
        >
          <ChevronRight className="size-4" aria-hidden="true" />
        </button>
      </div>
      <table ref={gridRef} role="grid" aria-label={`${MONTHS[month - 1]} ${year}`} className="w-full table-fixed text-center text-sm" onKeyDown={onKeyDown}>
        <thead>
          <tr>
            {WEEKDAYS.map(([short, full]) => (
              <th key={short} scope="col" abbr={full} className="pb-1 text-xs font-medium text-muted-foreground">
                {short}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {Array.from({ length: 6 }, (_, row) => (
            <tr key={row}>
              {grid.slice(row * 7, row * 7 + 7).map((iso) => {
                const outside = Number(iso.slice(5, 7)) !== month;
                const selected = iso === value;
                return (
                  <td key={iso} role="gridcell" aria-selected={selected} className="p-0.5">
                    <button
                      type="button"
                      data-iso={iso}
                      tabIndex={iso === focused ? 0 : -1}
                      disabled={!inRange(iso)}
                      aria-label={longDate(iso)}
                      aria-current={iso === today ? "date" : undefined}
                      onClick={() => onSelect(iso)}
                      onFocus={() => setFocused(iso)}
                      className={cn(
                        "inline-flex size-8 items-center justify-center rounded-md tabular-nums hover:bg-accent focus-visible:outline-2 focus-visible:outline-ring disabled:opacity-30",
                        outside && "text-muted-foreground",
                        iso === today && !selected && "border border-primary",
                        selected && "bg-primary font-semibold text-primary-foreground hover:bg-primary",
                      )}
                    >
                      {Number(iso.slice(8, 10))}
                    </button>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="text-xs text-muted-foreground">Arrow keys move by day, Page Up/Down by month.</p>
    </div>
  );
}

// --- text fields ------------------------------------------------------------------------------

interface BaseFieldProps {
  id: string;
  /** Current value: "" when empty or not valid yet. */
  value: string;
  /** `value` is "" while the text is empty, incomplete or invalid; `text` is what is typed. */
  onChange: (value: string, text: string) => void;
  onBlur?: () => void;
  invalid?: boolean;
  describedBy?: string;
  disabled?: boolean;
  className?: string;
  "aria-label"?: string;
}

interface DateFieldProps extends BaseFieldProps {
  range?: YearRange;
  /** For tests: the day shown as "today" in the calendar. */
  now?: Date;
}

/**
 * Typed text kept in sync with the value. The value only changes for complete, valid
 * text; while the text is incomplete or invalid the value is "" and an error is shown.
 */
const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;
const HH_MM = /^\d{2}:\d{2}$/;
const LOCAL_DATE_TIME = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/;

function useSyncedText(
  value: string,
  format: (v: string) => string,
  parse: (t: string) => string | null,
  wellFormed: RegExp,
) {
  const [text, setText] = React.useState(() => (wellFormed.test(value) ? format(value) : ""));
  const [last, setLast] = React.useState(value);
  if (value !== last) {
    // React's "adjust state while rendering" pattern (no effect): an outside change
    // (calendar pick, form reset) replaces the text; our own "" or raw text for bad
    // input (a form may store the raw text so its validation fails) does not.
    setLast(value);
    if (wellFormed.test(value) && parse(text) !== value) setText(format(value));
    else if (!value && parse(text) !== null) setText("");
  }
  return [text, setText] as const;
}

export function DateField({
  id,
  value,
  onChange,
  onBlur,
  invalid,
  describedBy,
  disabled,
  className,
  range: rangeProp,
  now,
  "aria-label": ariaLabel,
}: DateFieldProps) {
  const range = rangeProp ?? yearRange(now);
  const parse = (t: string) => {
    const r = parseDateText(t, range);
    return r.ok ? r.value : null;
  };
  const [text, setText] = useSyncedText(value, formatDateText, parse, ISO_DATE);
  const [error, setError] = React.useState<string | null>(null);
  const [open, setOpen] = React.useState(false);
  const inputRef = React.useRef<HTMLInputElement>(null);
  const errorId = `${id}-format-error`;

  const handle = (raw: string) => {
    const masked = maskDateText(raw);
    setText(masked);
    if (masked.length === 8) {
      const r = parseDateText(masked, range);
      setError(r.ok ? null : r.error);
      onChange(r.ok ? r.value : "", masked);
    } else {
      setError(null);
      onChange("", masked);
    }
  };

  return (
    <div className={cn("flex flex-col gap-1", className)}>
      <div className="relative">
        <Input
          ref={inputRef}
          id={id}
          value={text}
          inputMode="numeric"
          autoComplete="off"
          placeholder="dd.mm.yy"
          maxLength={10}
          disabled={disabled}
          aria-label={ariaLabel}
          aria-invalid={invalid || Boolean(error)}
          aria-describedby={joinIds(describedBy, error && errorId)}
          onChange={(e) => handle(e.target.value)}
          onBlur={() => {
            if (text && text.length < 8) setError("Enter the date as dd.mm.yy, e.g. 25.11.26");
            onBlur?.();
          }}
          className="pr-10 tabular-nums"
        />
        <PopoverPrimitive.Root open={open} onOpenChange={setOpen}>
          <PopoverPrimitive.Trigger asChild>
            <button
              type="button"
              disabled={disabled}
              aria-label={`Open calendar${ariaLabel ? ` for ${ariaLabel}` : ""}`}
              className="absolute inset-y-0 right-0 flex w-10 items-center justify-center rounded-r-md text-muted-foreground hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-ring disabled:opacity-50"
            >
              <CalendarDays className="size-4" aria-hidden="true" />
            </button>
          </PopoverPrimitive.Trigger>
          <PopoverPrimitive.Portal>
            <PopoverPrimitive.Content
              align="end"
              sideOffset={6}
              aria-label="Choose a date"
              className="z-50 rounded-lg border bg-card p-3 text-card-foreground shadow-lg"
              onCloseAutoFocus={(e) => {
                e.preventDefault();
                inputRef.current?.focus();
              }}
            >
              <Calendar
                value={value}
                range={range}
                today={todayIso(now)}
                onSelect={(iso) => {
                  setText(formatDateText(iso));
                  setError(null);
                  onChange(iso, formatDateText(iso));
                  setOpen(false);
                }}
              />
            </PopoverPrimitive.Content>
          </PopoverPrimitive.Portal>
        </PopoverPrimitive.Root>
      </div>
      {error ? (
        <p id={errorId} role="alert" className="text-sm text-destructive">
          {error}
        </p>
      ) : null}
    </div>
  );
}

export function TimeField({
  id,
  value,
  onChange,
  onBlur,
  invalid,
  describedBy,
  disabled,
  className,
  "aria-label": ariaLabel,
}: BaseFieldProps) {
  const parse = (t: string) => {
    const r = parseTimeText(t);
    return r.ok ? r.value : null;
  };
  const [text, setText] = useSyncedText(value, (v) => v, parse, HH_MM);
  const [error, setError] = React.useState<string | null>(null);
  const errorId = `${id}-format-error`;

  const handle = (raw: string) => {
    const masked = maskTimeText(raw);
    setText(masked);
    if (masked.length === 5) {
      const r = parseTimeText(masked);
      setError(r.ok ? null : r.error);
      onChange(r.ok ? r.value : "", masked);
    } else {
      setError(null);
      onChange("", masked);
    }
  };

  return (
    <div className={cn("flex flex-col gap-1", className)}>
      <Input
        id={id}
        value={text}
        inputMode="numeric"
        autoComplete="off"
        placeholder="HH:MM"
        maxLength={5}
        disabled={disabled}
        aria-label={ariaLabel}
        aria-invalid={invalid || Boolean(error)}
        aria-describedby={joinIds(describedBy, error && errorId)}
        onChange={(e) => handle(e.target.value)}
        onBlur={() => {
          if (text && text.length < 5) setError("Enter the time as HH:MM (24 h), e.g. 09:30");
          onBlur?.();
        }}
        className="tabular-nums"
      />
      {error ? (
        <p id={errorId} role="alert" className="text-sm text-destructive">
          {error}
        </p>
      ) : null}
    </div>
  );
}

interface DateTimeFieldProps extends Omit<DateFieldProps, "onChange"> {
  onChange: (value: string) => void;
  /** Accessible name of the time part, e.g. "Start time". */
  timeLabel?: string;
}

/**
 * Date + time. The value is "YYYY-MM-DDTHH:MM" once both parts are valid, "" when both
 * are empty, and otherwise the typed text itself (e.g. "31.02.26 10:00"), which matches
 * no date pattern - so a form's validation fails instead of silently dropping the time.
 */
export function DateTimeField({ id, value, onChange, onBlur, timeLabel = "Time (24 h)", className, ...rest }: DateTimeFieldProps) {
  const [parts, setParts] = React.useState<[string, string]>(() => splitLocalDateTime(value));
  const [texts, setTexts] = React.useState<[string, string]>(["", ""]);
  const [last, setLast] = React.useState(value);
  if (value !== last) {
    setLast(value);
    const current = parts[0] && parts[1] ? `${parts[0]}T${parts[1]}` : "";
    if (LOCAL_DATE_TIME.test(value) && value !== current) setParts(splitLocalDateTime(value));
    else if (!value && current) setParts(["", ""]);
  }
  const update = (next: [string, string], nextTexts: [string, string]) => {
    setParts(next);
    setTexts(nextTexts);
    if (next[0] && next[1]) onChange(`${next[0]}T${next[1]}`);
    else onChange(nextTexts.join(" ").trim());
  };
  return (
    <div className={cn("flex flex-wrap items-start gap-2", className)}>
      <DateField
        {...rest}
        id={id}
        value={parts[0]}
        onChange={(d, text) => update([d, parts[1]], [text, texts[1] || parts[1]])}
        onBlur={onBlur}
        className="w-36"
      />
      <TimeField
        id={`${id}-time`}
        aria-label={timeLabel}
        value={parts[1]}
        invalid={rest.invalid}
        describedBy={rest.describedBy}
        disabled={rest.disabled}
        onChange={(t, text) => update([parts[0], t], [texts[0] || formatDateText(parts[0]), text])}
        onBlur={onBlur}
        className="w-24"
      />
    </div>
  );
}
