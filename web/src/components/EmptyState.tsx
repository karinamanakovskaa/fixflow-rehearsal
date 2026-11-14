import { Inbox, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

import { Card } from "@/components/ui/card";
import { cn } from "@/lib/utils";

/**
 * One look for "nothing here": an icon, a short sentence, an optional hint and an optional
 * next step (e.g. "New request"), so an empty list never looks like a broken page.
 */
export function EmptyState({
  title,
  hint,
  action,
  icon: Icon = Inbox,
  className,
}: {
  title: string;
  hint?: ReactNode;
  action?: ReactNode;
  icon?: LucideIcon;
  className?: string;
}) {
  return (
    <Card className={cn("flex flex-col items-center gap-2 py-8 text-center", className)}>
      <Icon className="size-8 text-muted-foreground" aria-hidden="true" />
      <p className="text-sm font-medium">{title}</p>
      {hint ? <p className="max-w-prose text-sm text-muted-foreground">{hint}</p> : null}
      {action ? <div className="mt-2">{action}</div> : null}
    </Card>
  );
}
