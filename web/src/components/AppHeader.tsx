"use client";

import { LogOut, Radio, WifiOff } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { NotificationBell } from "@/components/NotificationBell";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/form-controls";
import type { LiveState } from "@/hooks/useLiveEvents";
import type { Role } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useSession } from "@/providers/session";

interface NavItem {
  href: string;
  label: string;
}

/** WEB-01: navigation depends on the role in the selected organization. */
export function navFor(role: Role): NavItem[] {
  if (role === "CUSTOMER") {
    return [
      { href: "/requests", label: "My requests" },
      { href: "/requests/new", label: "New request" },
    ];
  }
  return [
    { href: "/", label: "Workspace" },
    { href: "/requests", label: "Requests" },
  ];
}

const LIVE_TEXT: Record<LiveState, string> = {
  off: "Live updates off",
  connecting: "Connecting…",
  live: "Live",
  reconnecting: "Reconnecting…",
};

export function AppHeader({ live }: { live: LiveState }) {
  const { me, membership, switchOrg, logout } = useSession();
  const pathname = usePathname();
  if (!me || !membership) return null;
  const items = navFor(membership.role);
  const isActive = (href: string) =>
    href === "/" ? pathname === "/" : pathname === href || (href !== "/requests" && pathname.startsWith(href));

  return (
    <header className="border-b bg-card">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3">
        <Link href="/" className="text-lg font-bold tracking-tight">
          FixFlow
        </Link>
        <nav aria-label="Main" className="order-last w-full sm:order-none sm:w-auto">
          <ul className="flex flex-wrap gap-1">
            {items.map((item) => (
              <li key={item.href}>
                <Link
                  href={item.href}
                  aria-current={isActive(item.href) ? "page" : undefined}
                  className={cn(
                    "inline-block rounded-md px-3 py-1.5 text-sm hover:bg-accent",
                    isActive(item.href) && "bg-accent font-semibold underline underline-offset-4",
                  )}
                >
                  {item.label}
                </Link>
              </li>
            ))}
          </ul>
        </nav>
        <div className="ml-auto flex items-center gap-2">
          <span
            className="hidden items-center gap-1 text-xs text-muted-foreground md:inline-flex"
            role="status"
            title="Live updates"
          >
            {live === "live" ? <Radio className="size-3.5 text-emerald-600" aria-hidden="true" /> : <WifiOff className="size-3.5" aria-hidden="true" />}
            {LIVE_TEXT[live]}
          </span>
          {me.memberships.length > 1 ? (
            <>
              <label htmlFor="org-switcher" className="sr-only">
                Organization
              </label>
              <Select
                id="org-switcher"
                className="h-9 w-auto max-w-56"
                value={membership.organization_id}
                onChange={(e) => switchOrg(e.target.value)}
              >
                {me.memberships.map((m) => (
                  <option key={m.organization_id} value={m.organization_id}>
                    {m.organization_name} ({m.role.toLowerCase()})
                  </option>
                ))}
              </Select>
            </>
          ) : (
            <span className="text-sm text-muted-foreground">{membership.organization_name}</span>
          )}
          <NotificationBell orgId={membership.organization_id} timeZone={membership.timezone} />
          <span className="hidden text-sm sm:inline" title={me.user.email}>
            {me.user.full_name}
            <span className="text-muted-foreground"> · {membership.role.toLowerCase()}</span>
          </span>
          <Button variant="outline" size="sm" onClick={() => void logout()}>
            <LogOut aria-hidden="true" />
            Sign out
          </Button>
        </div>
      </div>
    </header>
  );
}
