"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { AlertOctagon, CheckCircle2, CircleDot, Gauge, X } from "lucide-react";
import Link from "next/link";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { Button } from "@/components/ui/button";
import { Card, CardTitle, Skeleton } from "@/components/ui/card";
import { DateField } from "@/components/ui/date-field";
import { Label } from "@/components/ui/form-controls";
import { useUrlState } from "@/hooks/useUrlState";
import { apiFetch } from "@/lib/api";
import {
  countWithUnit,
  formatDay,
  formatMinutes,
  formatTimeRange,
  plural,
  PRIORITY_LABELS,
  STATUS_LABELS,
} from "@/lib/format";
import { queryKeys } from "@/lib/query-keys";
import type {
  Category,
  CostsReport,
  DailyReport,
  DashboardReport,
  Page,
  PropertyOut,
  UtilizationReport,
  UtilizationTotals,
} from "@/lib/types";
import { useSession } from "@/providers/session";

import { ErrorCard, isIsoDate, PageTitle, Pager, useTechnicianOptions } from "./common";
import { FilterSelect } from "./StaffRequestList";

export const UTILIZATION_PAGE = 20;
const FILTER_KEYS = ["date_from", "date_to", "category_id", "property_id", "technician_id"] as const;

/** "16 Nov" for axis ticks. */
function shortDay(day: string): string {
  return new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", day: "numeric", month: "short" }).format(
    new Date(`${day}T00:00:00Z`),
  );
}

function pct(t: Pick<UtilizationTotals, "utilization_pct">): string {
  return t.utilization_pct === null ? "—" : `${t.utilization_pct.toFixed(1)} %`;
}

const AXIS = { fontSize: 12, fill: "var(--muted-foreground)" };
const TOOLTIP_STYLE = {
  background: "var(--popover)",
  border: "1px solid var(--border)",
  borderRadius: 6,
  color: "var(--popover-foreground)",
  fontSize: 12,
};

/**
 * Reports (REPORT-01..06): dashboard numbers, two charts, technician utilization and
 * approved / material amounts. Every number is computed by the server from the
 * database; filters live in the URL and go to every report unchanged.
 */
export function ReportsPage() {
  const { orgId, membership } = useSession();
  const timeZone = membership?.timezone ?? "UTC";
  const url = useUrlState();

  const filters: Record<string, string> = {};
  for (const key of FILTER_KEYS) {
    const value = url.get(key);
    if (value && (!key.startsWith("date_") || isIsoDate(value))) filters[key] = value;
  }
  const offset = Math.max(0, Number.parseInt(url.get("offset") || "0", 10) || 0);
  const enabled = Boolean(orgId);
  const report = <T,>(kind: string, path: string, params: Record<string, string | number>) => ({
    queryKey: queryKeys.report(orgId ?? "", kind, params),
    queryFn: ({ signal }: { signal: AbortSignal }) => apiFetch<T>(path, { orgId, signal, query: params }),
    enabled,
    placeholderData: keepPreviousData,
  });

  const dashboard = useQuery(report<DashboardReport>("dashboard", "/reports/dashboard", filters));
  const daily = useQuery(report<DailyReport>("daily", "/reports/daily", filters));
  const costs = useQuery(report<CostsReport>("costs", "/reports/costs", filters));
  const utilization = useQuery(
    report<UtilizationReport>("utilization", "/reports/utilization", { ...filters, limit: UTILIZATION_PAGE, offset }),
  );

  const categories = useQuery({
    queryKey: queryKeys.categories(orgId ?? ""),
    queryFn: ({ signal }) => apiFetch<Page<Category>>("/categories", { orgId, signal, query: { limit: 100 } }),
    enabled,
  });
  const properties = useQuery({
    queryKey: queryKeys.propertyList(orgId ?? "", { limit: 100 }),
    queryFn: ({ signal }) => apiFetch<Page<PropertyOut>>("/properties", { orgId, signal, query: { limit: 100 } }),
    enabled,
  });
  const technicians = useTechnicianOptions(orgId, timeZone);

  if (!orgId || !membership) return null;
  const period = dashboard.data?.period ?? daily.data?.period;
  const hasFilters = FILTER_KEYS.some((k) => url.get(k));

  return (
    <div className="flex flex-col gap-4">
      <PageTitle>Reports</PageTitle>

      <form
        aria-label="Report filters"
        className="flex flex-wrap items-end gap-3"
        onSubmit={(e) => e.preventDefault()}
      >
        <div className="flex flex-col gap-1">
          <Label htmlFor="r-from">From</Label>
          <DateField
            id="r-from"
            className="w-40"
            value={url.get("date_from") || period?.date_from || ""}
            onChange={(v, text) => {
              // Only a complete date (or an emptied field) changes the filter, not half-typed text.
              if (v || !text) url.set({ date_from: v });
            }}
          />
        </div>
        <div className="flex flex-col gap-1">
          <Label htmlFor="r-to">To</Label>
          <DateField
            id="r-to"
            className="w-40"
            value={url.get("date_to") || period?.date_to || ""}
            onChange={(v, text) => {
              if (v || !text) url.set({ date_to: v });
            }}
          />
        </div>
        <FilterSelect id="r-category" label="Category" value={url.get("category_id")} onChange={(v) => url.set({ category_id: v })}>
          <option value="">Any category</option>
          {categories.data?.items.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </FilterSelect>
        <FilterSelect id="r-property" label="Property" value={url.get("property_id")} onChange={(v) => url.set({ property_id: v })}>
          <option value="">Any property</option>
          {properties.data?.items.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </FilterSelect>
        <FilterSelect
          id="r-technician"
          label="Technician"
          value={url.get("technician_id")}
          onChange={(v) => url.set({ technician_id: v })}
        >
          <option value="">Any technician</option>
          {technicians.data?.map((t) => (
            <option key={t.id} value={t.id}>
              {t.name}
              {t.isActive ? "" : " (disabled)"}
            </option>
          ))}
        </FilterSelect>
        {hasFilters ? (
          <Button type="button" variant="outline" onClick={url.clear}>
            <X aria-hidden="true" />
            Reset filters
          </Button>
        ) : null}
      </form>
      {period ? (
        <p className="text-sm text-muted-foreground" aria-live="polite">
          Period {formatDay(period.date_from)} – {formatDay(period.date_to)} ({plural(period.days, "day")}, time zone{" "}
          {period.timezone}). Status counts, open and overdue are the current state; the rest is for the period.
        </p>
      ) : null}

      <DashboardSection query={dashboard} timeZone={timeZone} />

      <div className="grid gap-4 lg:grid-cols-2">
        <DailyChart query={daily} />
        <PriorityChart query={daily} />
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <UtilizationSection
            query={utilization}
            onPage={(next) => url.set({ offset: next ? String(next) : null })}
          />
        </div>
        <CostsSection query={costs} />
      </div>
    </div>
  );
}

type Q<T> = { data: T | undefined; isError: boolean; error: unknown; isPending: boolean; refetch: () => unknown };

function Loading({ label, className = "h-40" }: { label: string; className?: string }) {
  return (
    <div aria-busy="true" aria-label={label}>
      <Skeleton className={className} />
    </div>
  );
}

function Tile({ label, value, hint, icon: Icon }: { label: string; value: string | number; hint: string; icon: typeof Gauge }) {
  return (
    <li className="flex flex-col gap-1 rounded-lg border bg-card p-4">
      <span className="flex items-center gap-2 text-sm font-medium">
        <Icon className="size-4" aria-hidden="true" />
        {label}
      </span>
      <span className="text-3xl font-semibold tabular-nums">{value}</span>
      <span className="text-xs text-muted-foreground">{hint}</span>
    </li>
  );
}

function DashboardSection({ query, timeZone }: { query: Q<DashboardReport>; timeZone: string }) {
  if (query.isError) return <ErrorCard title="Dashboard" error={query.error} onRetry={() => void query.refetch()} />;
  if (!query.data) return <Loading label="Loading the dashboard" className="h-28" />;
  const d = query.data;
  const statuses = d.by_status.filter((s) => s.count > 0);
  return (
    <>
      <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4" aria-label="Key numbers">
        <Tile label="Open requests" value={d.open_count} hint="Not completed, closed or canceled (now)" icon={CircleDot} />
        <Tile label="SLA overdue" value={d.overdue_count} hint="Open and past the deadline (now)" icon={AlertOctagon} />
        <Tile label="Completed" value={d.completed_in_period} hint="Requests completed in the period" icon={CheckCircle2} />
        <Tile
          label="Technician load"
          value={pct(d.utilization)}
          hint={`${formatMinutes(d.utilization.scheduled_minutes)} booked of ${formatMinutes(d.utilization.available_minutes)} available, ${plural(d.utilization.technicians, "technician")}`}
          icon={Gauge}
        />
      </ul>
      <div className="grid gap-4 md:grid-cols-2">
        <Card>
          <CardTitle>Requests by status (now)</CardTitle>
          {statuses.length === 0 ? (
            <p className="text-sm">No requests match the filters.</p>
          ) : (
            <table className="w-full text-sm">
              <thead className="sr-only">
                <tr>
                  <th>Status</th>
                  <th>Requests</th>
                </tr>
              </thead>
              <tbody>
                {statuses.map((s) => (
                  <tr key={s.status} className="border-b last:border-0">
                    <td className="py-1.5">
                      <Link
                        href={`/requests?status=${s.status}`}
                        className="text-primary underline-offset-4 hover:underline"
                      >
                        {STATUS_LABELS[s.status] ?? s.status}
                      </Link>
                    </td>
                    <td className="py-1.5 text-right tabular-nums">{s.count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Card>
        <Card>
          <CardTitle>Upcoming visits</CardTitle>
          {d.upcoming_visits.length === 0 ? (
            <p className="text-sm">No visits planned.</p>
          ) : (
            <ul className="flex flex-col gap-2 text-sm" aria-label="Upcoming visits">
              {d.upcoming_visits.map((v) => (
                <li key={v.assignment_id} className="flex flex-col">
                  <Link href={`/requests/${v.request_id}`} className="text-primary underline-offset-4 hover:underline">
                    {v.request_title}
                  </Link>
                  <span className="text-muted-foreground">
                    {formatTimeRange(v.start_at, v.end_at, timeZone)} · {v.technician_name}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </>
  );
}

function ChartBox({ children, label }: { children: React.ReactElement; label: string }) {
  return (
    <div className="h-64 w-full" role="img" aria-label={label}>
      <ResponsiveContainer width="100%" height="100%" initialDimension={{ width: 600, height: 256 }}>
        {children}
      </ResponsiveContainer>
    </div>
  );
}

function DailyChart({ query }: { query: Q<DailyReport> }) {
  if (query.isError) return <ErrorCard title="New and completed per day" error={query.error} onRetry={() => void query.refetch()} />;
  if (!query.data) return <Loading label="Loading the daily chart" />;
  const d = query.data;
  const created = d.days.reduce((n, p) => n + p.created, 0);
  const completed = d.days.reduce((n, p) => n + p.completed, 0);
  return (
    <Card>
      <CardTitle>New and completed requests per day</CardTitle>
      <p className="mb-2 text-xs text-muted-foreground">
        Unit: {d.unit} per local day ({d.period.timezone}). Total: {created} new, {completed} completed.
      </p>
      <ChartBox label={`Line chart: ${created} new and ${completed} completed requests over ${plural(d.days.length, "day")}`}>
        <LineChart data={d.days} margin={{ top: 8, right: 12, bottom: 4, left: 0 }}>
          <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
          <XAxis dataKey="date" tickFormatter={shortDay} tick={AXIS} tickLine={false} axisLine={false} minTickGap={16} />
          <YAxis
            allowDecimals={false}
            tick={AXIS}
            tickLine={false}
            axisLine={false}
            width={40}
            label={{ value: d.unit, angle: -90, position: "insideLeft", fill: "var(--muted-foreground)", fontSize: 12 }}
          />
          <Tooltip
            contentStyle={TOOLTIP_STYLE}
            labelFormatter={(label) => formatDay(String(label))}
            formatter={(value, name) => [countWithUnit(Number(value), d.unit), name]}
          />
          <Legend wrapperStyle={{ fontSize: 12 }} />
          <Line type="monotone" dataKey="created" name="New" stroke="var(--chart-1)" strokeWidth={2} dot={{ r: 3 }} />
          <Line type="monotone" dataKey="completed" name="Completed" stroke="var(--chart-2)" strokeWidth={2} dot={{ r: 3 }} />
        </LineChart>
      </ChartBox>
      <details className="mt-2 text-sm">
        <summary className="cursor-pointer">Show as a table</summary>
        <table className="mt-2 w-full text-sm">
          <thead>
            <tr className="text-left text-muted-foreground">
              <th className="font-normal">Day</th>
              <th className="text-right font-normal">New</th>
              <th className="text-right font-normal">Completed</th>
            </tr>
          </thead>
          <tbody>
            {d.days.map((p) => (
              <tr key={p.date}>
                <td>{formatDay(p.date)}</td>
                <td className="text-right tabular-nums">{p.created}</td>
                <td className="text-right tabular-nums">{p.completed}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </Card>
  );
}

function PriorityChart({ query }: { query: Q<DailyReport> }) {
  if (query.isError) return <ErrorCard title="New requests by priority" error={query.error} onRetry={() => void query.refetch()} />;
  if (!query.data) return <Loading label="Loading the priority chart" />;
  const d = query.data;
  const rows = d.by_priority.map((p) => ({ label: PRIORITY_LABELS[p.priority] ?? p.priority, count: p.count }));
  const total = rows.reduce((n, r) => n + r.count, 0);
  const categories = d.by_category.filter((c) => c.count > 0);
  return (
    <Card>
      <CardTitle>New requests by priority</CardTitle>
      <p className="mb-2 text-xs text-muted-foreground">
        Unit: {d.unit} created in the period. Total: {total}.
      </p>
      {total === 0 ? (
        <p className="text-sm">No requests were created in this period.</p>
      ) : (
        <ChartBox label={`Bar chart: ${rows.map((r) => `${r.label} ${r.count}`).join(", ")} ${d.unit}`}>
          <BarChart data={rows} margin={{ top: 16, right: 12, bottom: 4, left: 0 }}>
            <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
            <XAxis dataKey="label" tick={AXIS} tickLine={false} axisLine={false} />
            <YAxis
              allowDecimals={false}
              tick={AXIS}
              tickLine={false}
              axisLine={false}
              width={40}
              label={{ value: d.unit, angle: -90, position: "insideLeft", fill: "var(--muted-foreground)", fontSize: 12 }}
            />
            <Tooltip
              contentStyle={TOOLTIP_STYLE}
              cursor={{ fill: "var(--muted)" }}
              formatter={(value) => [countWithUnit(Number(value), d.unit), "Created"]}
            />
            <Bar
              dataKey="count"
              name="Created"
              fill="var(--chart-1)"
              radius={[4, 4, 0, 0]}
              maxBarSize={56}
              label={{ position: "top", fontSize: 12, fill: "var(--foreground)" }}
            />
          </BarChart>
        </ChartBox>
      )}
      {categories.length > 0 ? (
        <>
          <h3 className="mt-3 mb-1 text-sm font-medium">By category</h3>
          <table className="w-full text-sm" aria-label="New requests by category">
            <tbody>
              {categories.map((c) => (
                <tr key={c.category_id} className="border-b last:border-0">
                  <td className="py-1">{c.category_name}</td>
                  <td className="py-1 text-right tabular-nums">
                    {countWithUnit(c.count, d.unit)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      ) : null}
    </Card>
  );
}

function UtilizationSection({ query, onPage }: { query: Q<UtilizationReport>; onPage: (offset: number) => void }) {
  if (query.isError) return <ErrorCard title="Technician utilization" error={query.error} onRetry={() => void query.refetch()} />;
  if (!query.data) return <Loading label="Loading utilization" />;
  const u = query.data;
  return (
    <Card>
      <CardTitle>Technician utilization</CardTitle>
      <p className="mb-3 text-xs text-muted-foreground">{u.methodology}</p>
      {u.items.length === 0 ? (
        <p className="text-sm">No active technicians match the filters.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b text-left text-muted-foreground">
                <th className="py-1.5 font-normal">Technician</th>
                <th className="py-1.5 text-right font-normal">Booked</th>
                <th className="py-1.5 text-right font-normal">Available</th>
                <th className="py-1.5 text-right font-normal">Utilization</th>
              </tr>
            </thead>
            <tbody>
              {u.items.map((t) => (
                <tr key={t.technician_id} className="border-b last:border-0">
                  <td className="py-1.5">{t.name}</td>
                  <td className="py-1.5 text-right tabular-nums">{formatMinutes(t.scheduled_minutes)}</td>
                  <td className="py-1.5 text-right tabular-nums">{formatMinutes(t.available_minutes)}</td>
                  <td className="py-1.5 text-right tabular-nums">
                    {pct(t)}
                    {t.overloaded ? (
                      <span className="ml-2 text-amber-900 dark:text-amber-200">overloaded</span>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr className="font-medium">
                <td className="pt-2">All {plural(u.totals.technicians, "technician")}</td>
                <td className="pt-2 text-right tabular-nums">{formatMinutes(u.totals.scheduled_minutes)}</td>
                <td className="pt-2 text-right tabular-nums">{formatMinutes(u.totals.available_minutes)}</td>
                <td className="pt-2 text-right tabular-nums">{pct(u.totals)}</td>
              </tr>
            </tfoot>
          </table>
        </div>
      )}
      <div className="mt-3">
        <Pager total={u.total} limit={u.limit} offset={u.offset} onChange={onPage} />
      </div>
    </Card>
  );
}

function CostsSection({ query }: { query: Q<CostsReport> }) {
  if (query.isError) return <ErrorCard title="Amounts" error={query.error} onRetry={() => void query.refetch()} />;
  if (!query.data) return <Loading label="Loading amounts" />;
  const c = query.data;
  return (
    <Card>
      <CardTitle>Amounts in the period</CardTitle>
      <dl className="flex flex-col gap-3 text-sm">
        <div>
          <dt className="text-muted-foreground">Approved estimates ({c.approved_estimates_count})</dt>
          <dd className="text-2xl font-semibold tabular-nums">{c.approved_estimates_total_display}</dd>
        </div>
        <div>
          <dt className="text-muted-foreground">Materials used ({plural(c.materials_used_count, "write-off")})</dt>
          <dd className="text-2xl font-semibold tabular-nums">{c.materials_used_total_display}</dd>
        </div>
      </dl>
      <p className="mt-3 text-xs text-muted-foreground">
        Approved estimates are what customers agreed to, not money received. Materials are valued at the unit price
        at the time of use. Currency {c.currency}.
      </p>
    </Card>
  );
}
