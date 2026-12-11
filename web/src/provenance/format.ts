import type { PublicProvenance, PublicProvenanceDocument } from "../api/provenance";

/** Short content fingerprint for the strip — never invent when empty. */
export function shortSha(sha256: string | null | undefined, length = 10): string | null {
  const trimmed = sha256?.trim();
  if (!trimmed) {
    return null;
  }
  return trimmed.slice(0, length);
}

export function formatConfidence(confidence: number | null | undefined): string | null {
  if (confidence == null || Number.isNaN(confidence)) {
    return null;
  }
  return `${Math.round(confidence * 100)}%`;
}

export type ProvenanceStripModel =
  | { kind: "loading" }
  | { kind: "unavailable" }
  | { kind: "missing" }
  | {
      kind: "present";
      sourceName: string;
      sourceHref: string | null;
      formatLabel: string;
      shaShort: string | null;
      derivation: string | null;
      confidenceLabel: string | null;
      archiveNote: string | null;
      documentTitle: string | null;
    };

/**
 * Bind strip citation fields to the primary edge's document — never documents[0]
 * independently (API orders docs by id, edges by created_at).
 */
function documentForPrimaryEdge(
  documents: PublicProvenanceDocument[],
  documentId: string | null | undefined,
): PublicProvenanceDocument | null {
  if (!documentId) {
    return null;
  }
  return documents.find((doc) => doc.id === documentId) ?? null;
}

/**
 * Map API provenance → strip model. Zero edges → missing (never invent citations).
 * Signed archive download is out of scope — show follow-up when bytes are archived.
 */
export function toProvenanceStripModel(
  provenance: PublicProvenance | null | undefined,
  options?: { loading?: boolean; unavailable?: boolean },
): ProvenanceStripModel {
  if (options?.loading) {
    return { kind: "loading" };
  }
  if (options?.unavailable) {
    return { kind: "unavailable" };
  }
  if (!provenance || provenance.status === "missing" || provenance.edge_count === 0) {
    return { kind: "missing" };
  }

  const edge = provenance.edges[0] ?? null;
  const doc = documentForPrimaryEdge(provenance.documents, edge?.document_id);
  const sourceName = doc?.source_name.trim() || "Source document";
  const format = doc?.format.trim() || "unknown";
  const sha = shortSha(doc?.sha256);
  const archiveNote =
    doc?.archive_available === true
      ? "Archive follow-up — signed download not ready"
      : doc
        ? "Archive follow-up — bytes not linked yet"
        : null;

  return {
    kind: "present",
    sourceName,
    sourceHref: doc?.source_id ? `/sources/${doc.source_id}` : null,
    formatLabel: format,
    shaShort: sha,
    derivation: edge?.derivation?.trim() || null,
    confidenceLabel: formatConfidence(edge?.confidence),
    archiveNote,
    documentTitle: doc?.title?.trim() || null,
  };
}
