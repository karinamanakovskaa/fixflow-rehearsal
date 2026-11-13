/**
 * TanStack Query keys. Everything that belongs to an organization starts with
 * `["org", orgId]`, so data of one org can never be served under another org's key, and
 * `invalidateQueries({queryKey: ["org", orgId]})` refreshes one org at once (WEB-07).
 */
export const queryKeys = {
  me: ["me"] as const,
  org: (orgId: string) => ["org", orgId] as const,
  requests: (orgId: string) => ["org", orgId, "requests"] as const,
  requestList: (orgId: string, params: Record<string, unknown>) =>
    ["org", orgId, "requests", "list", params] as const,
  request: (orgId: string, id: string) => ["org", orgId, "requests", "detail", id] as const,
  estimates: (orgId: string, id: string) => ["org", orgId, "requests", "detail", id, "estimates"] as const,
  notes: (orgId: string, id: string) => ["org", orgId, "requests", "detail", id, "notes"] as const,
  notifications: (orgId: string) => ["org", orgId, "notifications"] as const,
  properties: (orgId: string) => ["org", orgId, "properties"] as const,
  assets: (orgId: string, propertyId: string) => ["org", orgId, "assets", propertyId] as const,
  categories: (orgId: string) => ["org", orgId, "categories"] as const,
};
