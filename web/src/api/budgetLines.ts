import { apiGet } from "./client";
import { buildQuery, type Page } from "./types";
import type { PublicProvenanceDocument } from "./provenance";

export type PublicBudgetLine = {
  id: string;
  fiscal_year: number;
  agency_id: string;
  agency_name: string | null;
  code: string;
  description: string | null;
  /** Integer minor units (kobo for NGN). Format with money/format.ts. */
  allocated_amount: number | null;
  revised_amount: number | null;
  released_amount: number | null;
  utilised_amount: number | null;
  currency: string;
  jurisdiction: string;
  region: string | null;
  source_id: string | null;
  source_name: string | null;
  row_class?: "leaf" | "parent" | "total" | "unclassified" | null;
  created_at: string;
  updated_at: string;
};

export type BudgetLinesPage = Page<PublicBudgetLine>;

export type FetchBudgetLinesParams = {
  limit?: number;
  offset?: number;
  q?: string;
  year?: number;
  agency_id?: string;
  jurisdiction?: string;
  document?: string;
  source_id?: string;
};

export type PublicBudgetLineProvenanceEdge = {
  id: string;
  document_id: string;
  extraction_id: string;
  method: string;
  derivation: string;
  confidence: number;
  page: number | null;
};

export type PublicBudgetLineProvenance = {
  subject_type: string;
  subject_id: string;
  edge_count: number;
  status: "present" | "missing";
  documents: PublicProvenanceDocument[];
  edges: PublicBudgetLineProvenanceEdge[];
};

export function fetchBudgetLines(params: FetchBudgetLinesParams = {}): Promise<BudgetLinesPage> {
  return apiGet<BudgetLinesPage>(`/v1/budget-lines${buildQuery(params)}`);
}

export function fetchBudgetLine(id: string): Promise<PublicBudgetLine> {
  return apiGet<PublicBudgetLine>(`/v1/budget-lines/${id}`);
}

export function fetchBudgetLineProvenance(id: string): Promise<PublicBudgetLineProvenance> {
  return apiGet<PublicBudgetLineProvenance>(`/v1/budget-lines/${id}/provenance`);
}
