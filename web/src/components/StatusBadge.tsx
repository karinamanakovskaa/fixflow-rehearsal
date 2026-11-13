import {
  AlertOctagon,
  AlertTriangle,
  Ban,
  CalendarCheck,
  CheckCircle2,
  CircleDot,
  Hammer,
  Lock,
  PauseCircle,
  RotateCcw,
  Search,
  ThumbsUp,
  type LucideIcon,
} from "lucide-react";

import { Badge } from "@/components/ui/card";
import { PRIORITY_LABELS, STATUS_LABELS } from "@/lib/format";
import type { Priority, RequestStatus, Sla, SlaStatus } from "@/lib/types";
import { cn } from "@/lib/utils";

// WEB-06: every status has a text label and an icon; color is only an extra hint.
const STATUS_STYLE: Record<RequestStatus, { icon: LucideIcon; className: string }> = {
  SUBMITTED: { icon: CircleDot, className: "border-sky-300 bg-sky-50 text-sky-900 dark:bg-sky-950 dark:text-sky-100" },
  TRIAGED: { icon: Search, className: "border-indigo-300 bg-indigo-50 text-indigo-900 dark:bg-indigo-950 dark:text-indigo-100" },
  SCHEDULED: { icon: CalendarCheck, className: "border-violet-300 bg-violet-50 text-violet-900 dark:bg-violet-950 dark:text-violet-100" },
  ACCEPTED: { icon: ThumbsUp, className: "border-violet-300 bg-violet-50 text-violet-900 dark:bg-violet-950 dark:text-violet-100" },
  IN_PROGRESS: { icon: Hammer, className: "border-amber-300 bg-amber-50 text-amber-900 dark:bg-amber-950 dark:text-amber-100" },
  BLOCKED: { icon: PauseCircle, className: "border-orange-400 bg-orange-50 text-orange-900 dark:bg-orange-950 dark:text-orange-100" },
  COMPLETED: { icon: CheckCircle2, className: "border-emerald-300 bg-emerald-50 text-emerald-900 dark:bg-emerald-950 dark:text-emerald-100" },
  REOPENED: { icon: RotateCcw, className: "border-rose-300 bg-rose-50 text-rose-900 dark:bg-rose-950 dark:text-rose-100" },
  CLOSED: { icon: Lock, className: "border-zinc-300 bg-zinc-100 text-zinc-800 dark:bg-zinc-800 dark:text-zinc-100" },
  CANCELED: { icon: Ban, className: "border-zinc-300 bg-zinc-100 text-zinc-700 line-through dark:bg-zinc-800 dark:text-zinc-200" },
};

export function StatusBadge({ status }: { status: RequestStatus }) {
  const { icon: Icon, className } = STATUS_STYLE[status];
  return (
    <Badge className={className}>
      <Icon aria-hidden="true" />
      <span>{STATUS_LABELS[status]}</span>
    </Badge>
  );
}

export function PriorityBadge({ priority }: { priority: Priority }) {
  return (
    <Badge
      className={cn(
        priority === "HIGH" && "border-red-300 bg-red-50 text-red-900 dark:bg-red-950 dark:text-red-100",
        priority !== "HIGH" && "bg-background text-foreground",
      )}
    >
      {priority === "HIGH" ? <AlertTriangle aria-hidden="true" /> : null}
      <span>Priority: {PRIORITY_LABELS[priority]}</span>
    </Badge>
  );
}

const SLA_STYLE: Record<SlaStatus, { icon: LucideIcon; label: string; className: string }> = {
  ON_TRACK: { icon: CheckCircle2, label: "On track", className: "border-emerald-300 text-emerald-900 dark:text-emerald-100" },
  AT_RISK: { icon: AlertTriangle, label: "At risk", className: "border-amber-400 bg-amber-50 text-amber-900 dark:bg-amber-950 dark:text-amber-100" },
  OVERDUE: { icon: AlertOctagon, label: "Overdue", className: "border-red-400 bg-red-50 text-red-900 dark:bg-red-950 dark:text-red-100" },
};

/** SLA state from a list item (status only) or from details (paused / final). */
export function SlaBadge({ status, sla }: { status: SlaStatus; sla?: Pick<Sla, "paused" | "final"> }) {
  if (sla?.paused) {
    return (
      <Badge className="border-zinc-300 text-zinc-800 dark:text-zinc-100">
        <PauseCircle aria-hidden="true" />
        <span>SLA paused</span>
      </Badge>
    );
  }
  const { icon: Icon, label, className } = SLA_STYLE[status];
  const text = sla?.final ? (status === "OVERDUE" ? "SLA missed" : "SLA met") : `SLA: ${label}`;
  return (
    <Badge className={className}>
      <Icon aria-hidden="true" />
      <span>{text}</span>
    </Badge>
  );
}
