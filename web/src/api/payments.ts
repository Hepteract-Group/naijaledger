import { apiGet } from "./client";
import { buildQuery, type Page } from "./types";

export type PublicPayment = {
  id: string;
  contract_id: string | null;
  agency_id: string;
  beneficiary_id: string | null;
  /** Integer minor units (kobo for NGN). Format with money/format.ts — never label raw. */
  amount: number;
  currency: string;
  paid_at: string | null;
  purpose: string | null;
  source_ref: string | null;
  created_at: string;
  updated_at: string;
};

export type PaymentsPage = Page<PublicPayment>;

export type FetchPaymentsParams = {
  limit?: number;
  offset?: number;
  agency_id?: string;
  beneficiary_id?: string;
  q?: string;
  source_ref_prefix?: string;
};

export type PaymentFilterParty = {
  id: string;
  name: string;
};

export type PaymentFilterOptions = {
  agencies: PaymentFilterParty[];
  beneficiaries: PaymentFilterParty[];
  source_prefixes: string[];
};

export type FetchPaymentFilterOptionsParams = {
  beneficiary_q?: string;
  beneficiary_limit?: number;
};

export function fetchPayments(params: FetchPaymentsParams = {}): Promise<PaymentsPage> {
  return apiGet<PaymentsPage>(`/v1/payments${buildQuery(params)}`);
}

export function fetchPaymentFilterOptions(
  params: FetchPaymentFilterOptionsParams = {},
): Promise<PaymentFilterOptions> {
  return apiGet<PaymentFilterOptions>(`/v1/payments/filter-options${buildQuery(params)}`);
}

export function fetchPayment(id: string): Promise<PublicPayment> {
  return apiGet<PublicPayment>(`/v1/payments/${id}`);
}
