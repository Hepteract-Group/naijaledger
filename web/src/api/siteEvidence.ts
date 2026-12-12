import { apiGet } from "./client";

export type PublicSighting = {
  id: string;
  award_id: string;
  document_id: string;
  caption: string | null;
  capture_lat: number | null;
  capture_lng: number | null;
  capture_at: string | null;
  created_at: string;
};

export function fetchAwardSightings(awardId: string): Promise<PublicSighting[]> {
  return apiGet<PublicSighting[]>(`/v1/awards/${awardId}/site-evidence`);
}
