import { apiGet } from "./client";
import { buildQuery, type Page } from "./types";

export type PublicAward = {
  id: string;
  tender_id: string;
  supplier_id: string;
  /** Integer minor units (kobo for NGN). Format with money/format.ts — never label raw. */
  value_amount: number | null;
  currency: string;
  awarded_at: string | null;
  ocp_retrieved_on: string | null;
  created_at: string;
  updated_at: string;
};

export type AwardsPage = Page<PublicAward>;

export type FetchAwardsParams = {
  tender_id?: string;
  supplier_id?: string;
  limit?: number;
  offset?: number;
};

export function fetchAwards(params: FetchAwardsParams = {}): Promise<AwardsPage> {
  return apiGet<AwardsPage>(`/v1/awards${buildQuery(params)}`);
}

export function fetchAward(id: string): Promise<PublicAward> {
  return apiGet<PublicAward>(`/v1/awards/${id}`);
}
