"use client";

import { Plus, Trash2 } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/form-controls";
import { messageFor } from "@/lib/errors";
import type { WeeklyInterval } from "@/lib/types";
import { newCommandId } from "@/lib/utils";

import { ConfirmDialog, FormError, WEEKDAYS } from "./common";

export interface IntervalRow {
  key: string;
  weekday: number;
  start: string; // "HH:MM"
  end: string;
}

export function toRows(intervals: WeeklyInterval[]): IntervalRow[] {
  return intervals.map((i) => ({
    key: newCommandId(),
    weekday: i.weekday,
    start: i.start_time.slice(0, 5),
    end: i.end_time.slice(0, 5),
  }));
}

export function toIntervals(rows: IntervalRow[]): WeeklyInterval[] {
  return [...rows]
    .sort((a, b) => a.weekday - b.weekday || a.start.localeCompare(b.start))
    .map((r) => ({ weekday: r.weekday, start_time: `${r.start}:00`, end_time: `${r.end}:00` }));
}

/**
 * The same rules as the server (schemas/admin.py WorkingHours): every interval ends after it
 * starts, intervals of one day do not overlap. Returns a message per row key.
 */
export function intervalProblems(rows: IntervalRow[]): Record<string, string> {
  const problems: Record<string, string> = {};
  for (const r of rows) {
    if (!/^\d{2}:\d{2}$/.test(r.start) || !/^\d{2}:\d{2}$/.test(r.end)) problems[r.key] = "Enter both times.";
    else if (r.end <= r.start) problems[r.key] = "The end must be after the start.";
  }
  for (let day = 0; day < 7; day++) {
    const items = rows.filter((r) => r.weekday === day && !problems[r.key]).sort((a, b) => a.start.localeCompare(b.start));
    for (let i = 1; i < items.length; i++) {
      if (items[i].start < items[i - 1].end) problems[items[i].key] = "Overlaps the previous interval of this day.";
    }
  }
  return problems;
}

/**
 * Weekly intervals per weekday (ORG-02 org working hours, SCHED-01 technician availability).
 * A day without intervals is a day off. `confirmText` asks before saving.
 */
export function WeeklyIntervalsEditor({
  idPrefix,
  initial,
  onSave,
  saveLabel,
  confirmText,
}: {
  idPrefix: string;
  initial: WeeklyInterval[];
  onSave: (intervals: WeeklyInterval[]) => Promise<void>;
  saveLabel: string;
  confirmText?: string;
}) {
  const [rows, setRows] = useState<IntervalRow[]>(() => toRows(initial));
  const [showProblems, setShowProblems] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const problems = intervalProblems(rows);
  const hasProblems = Object.keys(problems).length > 0;

  const update = (key: string, change: Partial<IntervalRow>) =>
    setRows((list) => list.map((r) => (r.key === key ? { ...r, ...change } : r)));

  const save = async () => {
    setSaving(true);
    setError(null);
    try {
      await onSave(toIntervals(rows));
    } catch (err) {
      setError(messageFor(err));
      throw err;
    } finally {
      setSaving(false);
    }
  };

  const submit = () => {
    setShowProblems(true);
    if (hasProblems) return;
    if (confirmText) setConfirming(true);
    else void save().catch(() => undefined);
  };

  return (
    <div className="flex flex-col gap-3">
      <ul className="flex flex-col gap-2" aria-label="Weekly intervals">
        {WEEKDAYS.map((dayName, day) => {
          const dayRows = rows.filter((r) => r.weekday === day);
          return (
            <li key={dayName} className="flex flex-col gap-2 rounded-md border p-3 sm:flex-row sm:items-start">
              <span className="w-28 shrink-0 pt-2 text-sm font-medium">{dayName}</span>
              <div className="flex flex-1 flex-col gap-2">
                {dayRows.length === 0 ? <span className="pt-2 text-sm text-muted-foreground">Day off</span> : null}
                {dayRows.map((r, index) => {
                  const problem = showProblems ? problems[r.key] : undefined;
                  const id = `${idPrefix}-${day}-${index}`;
                  return (
                    <div key={r.key} className="flex flex-col gap-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <label htmlFor={`${id}-start`} className="sr-only">
                          {dayName} interval {index + 1} start
                        </label>
                        <Input
                          id={`${id}-start`}
                          type="time"
                          className="w-32"
                          value={r.start}
                          aria-invalid={Boolean(problem)}
                          aria-describedby={problem ? `${id}-error` : undefined}
                          onChange={(e) => update(r.key, { start: e.target.value })}
                        />
                        <span aria-hidden="true">–</span>
                        <label htmlFor={`${id}-end`} className="sr-only">
                          {dayName} interval {index + 1} end
                        </label>
                        <Input
                          id={`${id}-end`}
                          type="time"
                          className="w-32"
                          value={r.end}
                          aria-invalid={Boolean(problem)}
                          aria-describedby={problem ? `${id}-error` : undefined}
                          onChange={(e) => update(r.key, { end: e.target.value })}
                        />
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon"
                          aria-label={`Remove ${dayName} interval ${index + 1}`}
                          onClick={() => setRows((list) => list.filter((x) => x.key !== r.key))}
                        >
                          <Trash2 aria-hidden="true" />
                        </Button>
                      </div>
                      {problem ? (
                        <p id={`${id}-error`} role="alert" className="text-sm text-destructive">
                          {problem}
                        </p>
                      ) : null}
                    </div>
                  );
                })}
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="w-fit"
                  onClick={() => {
                    const last = dayRows.at(-1);
                    const start = last && last.end < "23:00" ? last.end : "09:00";
                    const end = last && last.end < "23:00" ? "23:59" : "18:00";
                    setRows((list) => [...list, { key: newCommandId(), weekday: day, start, end }]);
                  }}
                >
                  <Plus aria-hidden="true" />
                  Add interval on {dayName}
                </Button>
              </div>
            </li>
          );
        })}
      </ul>
      <FormError message={error} />
      <Button type="button" className="w-fit" disabled={saving} onClick={submit}>
        {saving ? "Saving…" : saveLabel}
      </Button>
      {confirming ? (
        <ConfirmDialog
          title="Change the weekly schedule?"
          description={<p>{confirmText}</p>}
          confirmLabel={saveLabel}
          onConfirm={save}
          onClose={() => setConfirming(false)}
        />
      ) : null}
    </div>
  );
}
