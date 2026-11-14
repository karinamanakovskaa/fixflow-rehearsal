import { Suspense } from "react";

import { AppShell } from "@/components/AppShell";

export default function AppLayout({ children }: LayoutProps<"/">) {
  // The shell reads the URL and the session in the browser, so it streams in after the
  // static part of the page (cacheComponents).
  return (
    <Suspense fallback={<p className="p-6 text-muted-foreground">Loading…</p>}>
      <AppShell>{children}</AppShell>
    </Suspense>
  );
}
