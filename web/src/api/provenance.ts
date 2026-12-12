import { apiGet } from "./client";

export type PublicProvenanceDocument = {
  id: string;
  sha256: string;
  format: string;
  source_id: string;
  source_name: string;
  title?: string | null;
  archive_available: boolean;
  /** Public portal/fetch URL when known — display only (#264). */
  source_url?: string | null;
  /** fetch_records.requested_at when known (#264). */
  fetched_at?: string | null;
};

export type PublicProvenanceEdgeStub = {
  id: string;
  document_id: string;
  extraction_id: string;
  method: string;
  derivation: string;
  confidence: number;
};

export type PublicProvenance = {
  edge_count: number;
  status: "present" | "missing";
  documents: PublicProvenanceDocument[];
  edges: PublicProvenanceEdgeStub[];
};

export type PublicSubjectProvenance = PublicProvenance & {
  subject_type: string;
  subject_id: string;
};

export type ProvenanceSubjectKind = "tender" | "award" | "party" | "payment";

export function fetchSubjectProvenance(
  kind: ProvenanceSubjectKind,
  id: string,
): Promise<PublicSubjectProvenance> {
  switch (kind) {
    case "tender":
      return apiGet<PublicSubjectProvenance>(`/v1/tenders/${id}/provenance`);
    case "award":
      return apiGet<PublicSubjectProvenance>(`/v1/awards/${id}/provenance`);
    case "party":
      return apiGet<PublicSubjectProvenance>(`/v1/parties/${id}/provenance`);
    case "payment":
      return apiGet<PublicSubjectProvenance>(`/v1/payments/${id}/provenance`);
    default: {
      const _exhaustive: never = kind;
      throw new Error(`unsupported provenance subject: ${_exhaustive}`);
    }
  }
}
