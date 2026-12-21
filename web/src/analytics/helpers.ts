import { sortByDisplayLabel } from "../explore/sortOptions";
import { formatNairaSymbolFromKobo } from "../money/format";

export const BLANK = "—";

/** Presentable Overview slice accepted on 21 Dec 2026. */
export const DEFAULT_OVERVIEW_YEAR = "2026";

export const ALL_YEARS = "all";

export const VIEW_OPTIONS = [
  { value: "build", label: "Build a chart" },
  { value: "connections", label: "Connections" },
  { value: "map", label: "Map" },
  { value: "overview", label: "Overview" },
] as const;

export type AnalyticsView = (typeof VIEW_OPTIONS)[number]["value"];

export const RECORD_TYPE_OPTIONS = [
  { value: "all", label: "All records" },
  { value: "awards", label: "Awards" },
  { value: "budget_lines", label: "Budget lines" },
  { value: "contracts", label: "Contracts" },
  { value: "payments", label: "Payments" },
  { value: "signed_deals", label: "Signed deals" },
] as const;

export const COMPARE_OPTIONS = [
  { value: "none", label: "None" },
  { value: "another_state", label: "Another state" },
  { value: "previous_year", label: "Previous year" },
] as const;

export type AnalyticsFilters = {
  view: AnalyticsView;
  state: string;
  year: string;
  recordType: string;
  compare: string;
  compareState: string;
};

export function parseAnalyticsView(raw: string | null): AnalyticsView {
  const value = raw?.trim() ?? "";
  return VIEW_OPTIONS.some((option) => option.value === value)
    ? (value as AnalyticsView)
    : "overview";
}

export function parseAnalyticsYear(raw: string | null): string {
  const value = raw?.trim() ?? "";
  if (value === ALL_YEARS) {
    return "";
  }
  if (/^\d{4}$/.test(value)) {
    return value;
  }
  return DEFAULT_OVERVIEW_YEAR;
}

export function parseAnalyticsFilters(params: URLSearchParams): AnalyticsFilters {
  const recordType = params.get("record_type")?.trim() || "all";
  const compare = params.get("compare")?.trim() || "none";
  return {
    view: parseAnalyticsView(params.get("view")),
    state: params.get("state")?.trim().toUpperCase() ?? "",
    year: parseAnalyticsYear(params.get("year")),
    recordType: RECORD_TYPE_OPTIONS.some((option) => option.value === recordType)
      ? recordType
      : "all",
    compare: COMPARE_OPTIONS.some((option) => option.value === compare) ? compare : "none",
    compareState: params.get("compare_state")?.trim().toUpperCase() ?? "",
  };
}

export function sortedStateOptions(
  states: readonly { code: string; name: string }[],
): { code: string; name: string }[] {
  return sortByDisplayLabel(states, (row) => row.name);
}

export function formatAnalyticsAmount(amountKobo: number | null | undefined): string {
  return formatNairaSymbolFromKobo(amountKobo, { empty: BLANK, maximumFractionDigits: 0 });
}

export function honestyReason(
  honesty: readonly { metric: string; unavailable_reason: string | null }[],
  metric: string,
): string | null {
  return honesty.find((row) => row.metric === metric)?.unavailable_reason ?? null;
}

export function compareIsReady(filters: AnalyticsFilters): boolean {
  if (filters.compare === "previous_year") {
    return Boolean(filters.year);
  }
  if (filters.compare === "another_state") {
    return Boolean(filters.state && filters.compareState);
  }
  return true;
}

export function viewHref(view: AnalyticsView, filters: AnalyticsFilters): string {
  const params = new URLSearchParams();
  if (view !== "overview") {
    params.set("view", view);
  }
  if (filters.state) {
    params.set("state", filters.state);
  }
  if (filters.year) {
    params.set("year", filters.year);
  }
  if (filters.recordType && filters.recordType !== "all") {
    params.set("record_type", filters.recordType);
  }
  const query = params.toString();
  return query ? `/analytics?${query}` : "/analytics";
}
