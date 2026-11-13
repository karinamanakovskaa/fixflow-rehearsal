"use client";

import { useQuery } from "@tanstack/react-query";

import { API_BASE_URL, fetchReadiness } from "@/lib/api";

export const READINESS_POLL_MS = 5000;

export function ApiStatus() {
  const { data, isPending } = useQuery({
    queryKey: ["health", "ready"],
    queryFn: ({ signal }) => fetchReadiness(signal),
    refetchInterval: READINESS_POLL_MS,
    retry: false,
  });

  let label: string;
  let tone: string;
  let detail: string | null = null;
  if (isPending || !data) {
    label = "Checking API…";
    tone = "bg-zinc-100 text-zinc-700 dark:bg-zinc-800 dark:text-zinc-200";
  } else if (data.ready) {
    label = "API ready";
    tone = "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200";
  } else {
    label = "API not ready";
    tone = "bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-200";
    detail = [data.status ? `HTTP ${data.status}` : null, data.code].filter(Boolean).join(" · ");
  }

  return (
    <section aria-live="polite" className="flex flex-col items-center gap-2">
      <p role="status" className={`rounded-full px-4 py-2 text-lg font-medium ${tone}`}>
        {label}
      </p>
      {detail ? <p className="text-sm text-zinc-600 dark:text-zinc-400">{detail}</p> : null}
      <p className="text-xs text-zinc-500">{API_BASE_URL}/api/v1/health/ready</p>
    </section>
  );
}
