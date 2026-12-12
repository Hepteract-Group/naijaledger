import { apiGet } from "./client";
import type { PublicProvenance, PublicProvenanceDocument } from "./provenance";
import { buildQuery, type Page } from "./types";

export type PublicTender = {
  id: string;
  ocid: string | null;
  agency_id: string;
  title: string;
  method: string | null;
  /** Integer minor units (kobo for NGN). Format with money/format.ts — never label raw. */
  value_amount: number | null;
  currency: string;
  bidding_opens_at: string | null;
  bidding_closes_at: string | null;
  state_code: string | null;
  lga: string | null;
  fiscal_year: number | null;
  /** ISO date when amount is from OCP archive (source_kind=ocp_registry). */
  ocp_retrieved_on: string | null;
  /** Portal-declared listing status (human-readable when known). Not contract.status. */
  portal_status: string | null;
  /** Portal publication date (ISO YYYY-MM-DD) when present. */
  publication_date: string | null;
  /** Portal-declared contractor class — not CAC. */
  portal_class: string | null;
  created_at: string;
  updated_at: string;
};

export type TendersPage = Page<PublicTender>;

export type TenderListParams = {
  limit?: number;
  offset?: number;
  state?: string;
  lga?: string;
  year?: number | string;
};

export function fetchTenders(
  params: TenderListParams | number = 50,
  offset = 0,
): Promise<TendersPage> {
  if (typeof params === "number") {
    return apiGet<TendersPage>(`/v1/tenders${buildQuery({ limit: params, offset })}`);
  }
  return apiGet<TendersPage>(`/v1/tenders${buildQuery(params)}`);
}

export function fetchTender(id: string): Promise<PublicTender> {
  return apiGet<PublicTender>(`/v1/tenders/${id}`);
}

/** Minimal party identity on journey embeds (spec 0023: no identifiers/address). */
export type PublicPartySummary = {
  id: string;
  canonical_name: string;
  party_type: string;
  roles: string[];
};

export type PublicJourneyAward = {
  id: string;
  awarded_at: string | null;
  /** Integer minor units (kobo for NGN). Format with money/format.ts — never label raw. */
  value_amount: number | null;
  currency: string;
  place_lat?: number | null;
  place_lng?: number | null;
  place_address?: string | null;
  place_confidence?: string;
  supplier: PublicPartySummary;
};

export type PublicJourneyContract = {
  id: string;
  award_id: string | null;
  supplier_id: string;
  agency_id: string;
  /** Integer minor units (kobo for NGN). Format with money/format.ts — never label raw. */
  value_amount: number | null;
  currency: string;
  signed_at: string | null;
  status: string | null;
  ocp_retrieved_on: string | null;
  created_at: string;
  updated_at: string;
};

export type PublicJourneyDocument = PublicProvenanceDocument;

export type PublicTenderJourney = {
  tender: PublicTender;
  agency: PublicPartySummary;
  awards: PublicJourneyAward[];
  contracts: PublicJourneyContract[];
  payments: unknown[];
  provenance: PublicProvenance;
};

/** Allocation journey (#227) — agency, awards+suppliers, empty contracts/payments. */
export function fetchTenderJourney(id: string): Promise<PublicTenderJourney> {
  return apiGet<PublicTenderJourney>(`/v1/tenders/${id}/journey`);
}
