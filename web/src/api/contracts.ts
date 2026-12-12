import { apiGet } from "./client";

export type PublicContract = {
  id: string;
  award_id: string | null;
  supplier_id: string;
  agency_id: string;
  value_amount: number | null;
  currency: string;
  signed_at: string | null;
  status: string | null;
  ocp_retrieved_on: string | null;
  created_at: string;
  updated_at: string;
};

export function fetchContract(id: string): Promise<PublicContract> {
  return apiGet<PublicContract>(`/v1/contracts/${id}`);
}
