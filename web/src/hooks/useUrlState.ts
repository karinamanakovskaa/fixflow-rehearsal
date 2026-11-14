"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useMemo } from "react";

export type UrlValue = string | string[] | null | undefined;

/**
 * Filters, search, sorting and paging live in the URL (REQ-04): a reload, the back
 * button or a copied link show the same list. `set` replaces the given keys (empty
 * values are removed) and, unless `offset` itself is set, goes back to the first page.
 */
export function useUrlState() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();

  const get = useCallback((key: string) => searchParams.get(key) ?? "", [searchParams]);
  const getAll = useCallback((key: string) => searchParams.getAll(key), [searchParams]);

  const set = useCallback(
    (changes: Record<string, UrlValue>) => {
      const next = new URLSearchParams(searchParams.toString());
      for (const [key, value] of Object.entries(changes)) {
        next.delete(key);
        if (Array.isArray(value)) value.filter(Boolean).forEach((v) => next.append(key, v));
        else if (value) next.set(key, value);
      }
      if (!("offset" in changes)) next.delete("offset");
      const query = next.toString();
      router.replace(query ? `${pathname}?${query}` : pathname, { scroll: false });
    },
    [router, pathname, searchParams],
  );

  const clear = useCallback(() => router.replace(pathname, { scroll: false }), [router, pathname]);

  return useMemo(() => ({ get, getAll, set, clear, searchParams }), [get, getAll, set, clear, searchParams]);
}
