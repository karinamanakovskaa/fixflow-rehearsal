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
  /** Candidates depend on the request state and on every other visit: live events refresh them. */
  candidatesAll: (orgId: string) => ["org", orgId, "candidates"] as const,
  candidates: (orgId: string, requestId: string, slot: Record<string, unknown>) =>
    ["org", orgId, "candidates", requestId, slot] as const,
  /** Smart Slot Finder: under `candidatesAll`, so live events and a 409 refresh it too. */
  slotSuggestions: (orgId: string, requestId: string) => ["org", orgId, "candidates", requestId, "suggestions"] as const,
  /** Every report of the org (dashboard, daily, utilization, costs). */
  reports: (orgId: string) => ["org", orgId, "reports"] as const,
  report: (orgId: string, kind: string, params: Record<string, unknown>) => ["org", orgId, "reports", kind, params] as const,
  schedules: (orgId: string) => ["org", orgId, "schedule"] as const,
  schedule: (orgId: string, params: Record<string, unknown>) => ["org", orgId, "schedule", params] as const,
  overdue: (orgId: string, params: Record<string, unknown>) => ["org", orgId, "overdue", params] as const,
  overdueAll: (orgId: string) => ["org", orgId, "overdue"] as const,
  notifications: (orgId: string) => ["org", orgId, "notifications"] as const,
  properties: (orgId: string) => ["org", orgId, "properties"] as const,
  propertyList: (orgId: string, params: Record<string, unknown>) =>
    ["org", orgId, "properties", "list", params] as const,
  property: (orgId: string, id: string) => ["org", orgId, "properties", "detail", id] as const,
  /** All asset data of the org (lists by property, asset pages, history). */
  assetsAll: (orgId: string) => ["org", orgId, "assets"] as const,
  assets: (orgId: string, propertyId: string) => ["org", orgId, "assets", propertyId] as const,
  asset: (orgId: string, id: string) => ["org", orgId, "assets", "detail", id] as const,
  assetHistory: (orgId: string, id: string, params: Record<string, unknown>) =>
    ["org", orgId, "assets", "detail", id, "history", params] as const,
  categories: (orgId: string) => ["org", orgId, "categories"] as const,
  technicianOptions: (orgId: string) => ["org", orgId, "schedule", "technician-options"] as const,
  /** Admin workspace (phase 10b): everything under one root per org. */
  admin: (orgId: string) => ["org", orgId, "admin"] as const,
  adminSettings: (orgId: string) => ["org", orgId, "admin", "settings"] as const,
  workingHours: (orgId: string) => ["org", orgId, "admin", "working-hours"] as const,
  holidays: (orgId: string) => ["org", orgId, "admin", "holidays"] as const,
  members: (orgId: string) => ["org", orgId, "admin", "members"] as const,
  memberList: (orgId: string, params: Record<string, unknown>) => ["org", orgId, "admin", "members", params] as const,
  skills: (orgId: string) => ["org", orgId, "admin", "skills"] as const,
  adminCategories: (orgId: string) => ["org", orgId, "admin", "categories"] as const,
  technicians: (orgId: string) => ["org", orgId, "admin", "technicians"] as const,
  timeOff: (orgId: string, technicianId: string) => ["org", orgId, "admin", "technicians", technicianId, "time-off"] as const,
  /** Stock items and their restock history (write-offs by technicians change them too). */
  inventory: (orgId: string) => ["org", orgId, "inventory"] as const,
  inventoryList: (orgId: string, params: Record<string, unknown>) => ["org", orgId, "inventory", "list", params] as const,
  restocks: (orgId: string, itemId: string) => ["org", orgId, "inventory", "restocks", itemId] as const,
  plans: (orgId: string) => ["org", orgId, "maintenance"] as const,
  planList: (orgId: string, params: Record<string, unknown>) => ["org", orgId, "maintenance", "list", params] as const,
  planRequests: (orgId: string, planId: string) => ["org", orgId, "maintenance", "requests", planId] as const,
  audit: (orgId: string, params: Record<string, unknown>) => ["org", orgId, "audit", params] as const,
  auditFacets: (orgId: string) => ["org", orgId, "audit", "facets"] as const,
};
