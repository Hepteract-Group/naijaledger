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
  place_lat?: number | null;
  place_lng?: number | null;
  place_address?: string | null;
  place_confidence?: string;
  community_sightings_devices?: number;
  corroborated_sightings?: boolean;
  community_sightings_label?: string;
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
