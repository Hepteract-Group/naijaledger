import { apiGet } from "./client";
import { buildQuery } from "./types";

export type AnalyticsHonesty = {
  metric: string;
  caption: string;
  unavailable_reason: string | null;
};

export type AnalyticsOverview = {
  money_in_kobo: number | null;
  federal_allocated_sum_kobo: number | null;
  federal_allocated_blank_count: number;
  federal_total_like_description_count: number;
  tender_totals_kobo: number | null;
  tender_count: number;
  tender_blank_amount_count: number;
  payments_recorded_kobo: number | null;
  payments_recorded_unavailable_reason: string | null;
  award_count: number | null;
  award_blank_year_count: number;
  award_blank_state_count: number;
  signed_deal_count: number | null;
  signed_deal_unavailable_reason: string | null;
  signed_deal_blank_year_count: number;
  signed_deal_blank_state_count: number;
  tender_blank_year_count: number;
  payments_blank_year_count: number;
  federal_allocated_blank_year_count: number;
  source_families: string[];
  compare: "none" | "previous_year" | "another_state";
  compare_overview: AnalyticsOverview | null;
  honesty: AnalyticsHonesty[];
};

export type AnalyticsSeriesPoint = {
  key: string;
  label: string;
  value: number | null;
  n: number;
};

export type AnalyticsSeries = {
  metric: "tender_totals" | "payments_recorded" | "federal_allocated" | "award_count";
  group_by: "state" | "year" | "agency" | "supplier" | "paid_month";
  points: AnalyticsSeriesPoint[];
  n: number;
  blank_count: number;
  truncated: boolean;
  caption: string;
  unavailable_reason: string | null;
};

export type AnalyticsOverviewParams = {
  state?: string;
  year?: number;
  record_type?: string;
  compare?: string;
  compare_state?: string;
};

export type AnalyticsSeriesParams = {
  metric: AnalyticsSeries["metric"];
  group_by: AnalyticsSeries["group_by"];
  state?: string;
  year?: number;
  record_type?: string;
};

export function fetchAnalyticsOverview(
  params: AnalyticsOverviewParams = {},
): Promise<AnalyticsOverview> {
  return apiGet<AnalyticsOverview>(`/v1/analytics/overview${buildQuery(params)}`);
}

export function fetchAnalyticsSeries(params: AnalyticsSeriesParams): Promise<AnalyticsSeries> {
  return apiGet<AnalyticsSeries>(`/v1/analytics/series${buildQuery(params)}`);
}
