import { apiGet } from "./client";
import { buildQuery, type Page } from "./types";

export type PublicParty = {
  id: string;
  party_type: string;
  canonical_name: string;
  aliases: string[];
  /** OCDS roles from meta.roles (buyer / procuringentity / supplier); empty when unknown. */
  roles: string[];
  merged_into_id: string | null;
  /** Portal-declared contractor class — not CAC. Blank when absent. */
  portal_class: string | null;
  /** Portal-declared asset range — not CAC. Blank when absent. */
  portal_asset_range: string | null;
  /** Portal-declared employee count string — not CAC. Blank when absent. */
  portal_employee_count: string | null;
  created_at: string;
  updated_at: string;
};

export type PartiesPage = Page<PublicParty>;

export type FetchPartiesParams = {
  party_type?: string;
  q?: string;
  limit?: number;
  offset?: number;
};

export function fetchParties(params: FetchPartiesParams = {}): Promise<PartiesPage> {
  return apiGet<PartiesPage>(`/v1/parties${buildQuery(params)}`);
}

export function fetchParty(id: string): Promise<PublicParty> {
  return apiGet<PublicParty>(`/v1/parties/${id}`);
}
