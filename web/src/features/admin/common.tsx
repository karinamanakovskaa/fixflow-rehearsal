"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { type ReactNode, useState } from "react";
import type { FieldValues, Path, UseFormSetError } from "react-hook-form";

import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogTitle,
  DialogFooter,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { AuthGate } from "@/features/auth/AuthGate";
import { ApiError } from "@/lib/api";
import { applyFieldErrors, messageFor } from "@/lib/errors";
import type { Role } from "@/lib/types";
import { cn } from "@/lib/utils";

export const ADMIN_ROLES: readonly Role[] = ["ADMIN"];

/** Admin pages. Hiding is a convenience: every admin endpoint answers 403 to other roles (ROLE-04). */
export function AdminOnly({ children }: { children: ReactNode }) {
  return (
    <AuthGate roles={ADMIN_ROLES}>
      <div className="flex flex-col gap-4">
        <AdminNav />
        {children}
      </div>
    </AuthGate>
  );
}

export const ADMIN_SECTIONS = [
  { href: "/admin", label: "Settings" },
  { href: "/admin/staff", label: "Staff" },
  { href: "/admin/catalog", label: "Categories & skills" },
  { href: "/admin/inventory", label: "Inventory" },
  { href: "/admin/maintenance", label: "Maintenance plans" },
  { href: "/admin/audit", label: "Audit" },
] as const;

export function AdminNav() {
  const pathname = usePathname() ?? "";
  const active =
    [...ADMIN_SECTIONS]
      .filter((s) => pathname === s.href || (s.href !== "/admin" && pathname.startsWith(`${s.href}/`)))
      .sort((a, b) => b.href.length - a.href.length)[0]?.href ?? null;
  return (
    <nav aria-label="Administration">
      <ul className="flex flex-wrap gap-1 border-b pb-2">
        {ADMIN_SECTIONS.map((s) => (
          <li key={s.href}>
            <Link
              href={s.href}
              aria-current={active === s.href ? "page" : undefined}
              className={cn(
                "inline-block rounded-md px-3 py-1.5 text-sm hover:bg-accent",
                active === s.href && "bg-accent font-semibold underline underline-offset-4",
              )}
            >
              {s.label}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}

/**
 * 409 codes that belong to one form field: the message is shown under that field
 * instead of at the top of the form (WEB-05).
 */
export const CONFLICT_FIELDS: Record<string, string> = {
  ITEM_CODE_TAKEN: "code",
  SKILL_EXISTS: "name",
  CATEGORY_EXISTS: "name",
  HOLIDAY_EXISTS: "day",
  MEMBERSHIP_EXISTS: "email",
  USER_EXISTS: "email",
  PASSWORD_REQUIRED: "password",
  LAST_ADMIN: "role",
  STOCK_LIMIT: "quantity",
  ASSET_NOT_ACTIVE: "asset_id",
  ASSET_RETIRED: "asset_id",
  CATEGORY_INACTIVE: "category_id",
};

/**
 * Shows a server error next to the right field: 422 field errors (by `loc`) and the
 * known 409 conflicts above. Returns the form-level message when no field matched.
 */
export function serverErrorToFields<T extends FieldValues>(
  error: unknown,
  setError: UseFormSetError<T>,
  fields: readonly Path<T>[],
): string | null {
  if (applyFieldErrors(error, setError, fields)) return null;
  if (error instanceof ApiError) {
    const field = CONFLICT_FIELDS[error.code];
    if (field && (fields as readonly string[]).includes(field)) {
      setError(field as Path<T>, { type: "server", message: messageFor(error) });
      return null;
    }
  }
  return messageFor(error);
}

export function FormError({ message }: { message: string | null | undefined }) {
  if (!message) return null;
  return (
    <p role="alert" className="text-sm text-destructive">
      {message}
    </p>
  );
}

/**
 * A dangerous or far-reaching action asks first (WEB-05). `onConfirm` may throw: the
 * dialog stays open and shows the error, so nothing fails silently.
 */
export function ConfirmDialog({
  title,
  description,
  confirmLabel,
  destructive,
  onConfirm,
  onClose,
}: {
  title: string;
  description: ReactNode;
  confirmLabel: string;
  destructive?: boolean;
  onConfirm: () => Promise<void>;
  onClose: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const confirm = async () => {
    setBusy(true);
    setError(null);
    try {
      await onConfirm();
      onClose();
    } catch (err) {
      setError(messageFor(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <AlertDialog open onOpenChange={(open) => !open && !busy && onClose()}>
      <AlertDialogContent>
        <AlertDialogTitle>{title}</AlertDialogTitle>
        <AlertDialogDescription asChild>
          <div className="flex flex-col gap-2 text-sm text-muted-foreground">{description}</div>
        </AlertDialogDescription>
        <FormError message={error} />
        <DialogFooter>
          <AlertDialogCancel disabled={busy}>Cancel</AlertDialogCancel>
          {/* A plain button: the dialog must stay open until the server answered. */}
          <Button variant={destructive ? "destructive" : "default"} disabled={busy} onClick={() => void confirm()}>
            {busy ? "Working…" : confirmLabel}
          </Button>
        </DialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}

export const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"] as const;

export const ROLE_LABELS: Record<Role, string> = {
  ADMIN: "Admin",
  DISPATCHER: "Dispatcher",
  TECHNICIAN: "Technician",
  CUSTOMER: "Customer",
};

/** The SLA warning shown before changing anything the deadlines depend on (ORG-02). */
export const SLA_RECALC_WARNING =
  "SLA deadlines of all open requests will be recalculated with the new calendar. Requests may become at risk or overdue.";
