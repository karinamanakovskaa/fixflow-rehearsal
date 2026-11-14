import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactElement, ReactNode } from "react";

import type { Me, Membership } from "@/lib/types";
import { SessionTestProvider, type SessionValue } from "@/providers/session";

export const ORG_A = "11111111-1111-4111-8111-111111111111";
export const ORG_B = "22222222-2222-4222-8222-222222222222";

export function membership(role: Membership["role"], orgId = ORG_A, name = "Org A"): Membership {
  return {
    membership_id: `m-${orgId}`,
    organization_id: orgId,
    organization_name: name,
    organization_slug: name.toLowerCase().replace(/\s+/g, "-"),
    timezone: "Asia/Bishkek",
    role,
  };
}

export function makeMe(memberships: Membership[]): Me {
  return {
    user: { id: "u-1", email: "customer.a@demo.fixflow.local", full_name: "Kanykei Customer" },
    memberships,
    session: { client: "web", expires_at: "2099-01-01T00:00:00Z" },
  };
}

export function jsonResponse(status: number, body: unknown): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

export function testQueryClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
}

/** Renders `ui` with a query client and a ready, signed-in customer session in org A. */
export function renderWithSession(
  ui: ReactElement,
  session: Partial<SessionValue> = {},
  client: QueryClient = testQueryClient(),
) {
  const m = membership("CUSTOMER");
  const value: Partial<SessionValue> & Pick<SessionValue, "status"> = {
    status: "authenticated",
    me: makeMe([m]),
    membership: m,
    orgId: m.organization_id,
    ...session,
  };
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>
      <SessionTestProvider value={value}>{children}</SessionTestProvider>
    </QueryClientProvider>
  );
  return { client, ...render(ui, { wrapper }) };
}

/** A fetch mock routed by "METHOD /path" (path without the /api/v1 prefix and query). */
export function routeFetch(routes: Record<string, (init: RequestInit) => Response | Promise<Response>>) {
  return async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = new URL(String(input));
    const path = url.pathname.replace(/^\/api\/v1/, "");
    const key = `${init.method ?? "GET"} ${path}`;
    const handler = routes[key];
    if (!handler) return jsonResponse(404, { error: { code: "NOT_FOUND", message: `no mock for ${key}` } });
    return handler(init);
  };
}
