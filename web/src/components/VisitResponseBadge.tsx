import { CalendarCheck2, CalendarX2, type LucideIcon } from "lucide-react";

import { Badge } from "@/components/ui/card";
import { formatVisitWindow } from "@/lib/format";
import type { VisitAnswer, VisitResponse } from "@/lib/types";
import { cn } from "@/lib/utils";

const STYLE: Record<VisitResponse, { icon: LucideIcon; className: string }> = {
  CONFIRMED: {
    icon: CalendarCheck2,
    className: "border-emerald-300 bg-emerald-50 text-emerald-900 dark:bg-emerald-950 dark:text-emerald-100",
  },
  CANNOT_ATTEND: {
    icon: CalendarX2,
    className: "border-amber-400 bg-amber-50 text-amber-900 dark:bg-amber-950 dark:text-amber-100",
  },
};

/** The text staff see for the customer's answer, e.g. "Asks to reschedule: Tue 17.11.26, 14:00–17:00". */
export function visitAnswerText(answer: VisitAnswer, timeZone: string): string {
  if (answer.response === "CONFIRMED") return "Customer confirmed";
  return answer.window_start_at && answer.window_end_at
    ? `Asks to reschedule: ${formatVisitWindow(answer.window_start_at, answer.window_end_at, timeZone)}`
    : "Asks to reschedule";
}

/** Phase 14: the customer's answer to a planned visit, with an icon and text (color is only a hint). */
export function VisitResponseBadge({
  answer,
  timeZone,
  className,
}: {
  answer: VisitAnswer;
  timeZone: string;
  className?: string;
}) {
  const { icon: Icon, className: style } = STYLE[answer.response];
  return (
    <Badge className={cn(style, "whitespace-normal text-left", className)}>
      <Icon aria-hidden="true" />
      <span>{visitAnswerText(answer, timeZone)}</span>
    </Badge>
  );
}
