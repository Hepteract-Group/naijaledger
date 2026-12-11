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

/** Date-only label for fetch freshness — never invent. */
export function formatFetchedAt(fetchedAt: string | null | undefined): string | null {
  const trimmed = fetchedAt?.trim();
  if (!trimmed) {
    return null;
  }
  const date = trimmed.slice(0, 10);
  return date || null;
}

function isExternalHttpUrl(url: string): boolean {
  try {
    const parsed = new URL(url);
    return parsed.protocol === "http:" || parsed.protocol === "https:";
  } catch {
    return false;
  }
}

export type ProvenanceStripModel =
  | { kind: "loading" }
  | { kind: "unavailable" }
  | { kind: "missing" }
  | {
      kind: "present";
      sourceName: string;
      /** Prefer external source_url; else in-app /sources/{id}. */
      sourceHref: string | null;
      sourceHrefExternal: boolean;
      formatLabel: string;
      shaShort: string | null;
      derivation: string | null;
      confidenceLabel: string | null;
      archiveNote: string | null;
      documentTitle: string | null;
      fetchedAtLabel: string | null;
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

function archiveFollowUpNote(
  doc: PublicProvenanceDocument | null,
  hasSourceUrl: boolean,
): string | null {
  if (!doc) {
    return null;
  }
  if (doc.archive_available === true) {
    if (hasSourceUrl) {
      return "Archived copy held — source link opens the public page; file download not published yet";
    }
    return "Archived copy held — download not published yet";
  }
  return "Archive follow-up — bytes not linked yet";
}

/**
 * Map API provenance → strip model. Zero edges → missing (never invent citations).
 * v0.1: external source_url + fetched_at; no MinIO archive GET (#264).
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
  const externalUrl = doc?.source_url?.trim() || "";
  const hasExternal = Boolean(externalUrl && isExternalHttpUrl(externalUrl));
  const sourceHref = hasExternal
    ? externalUrl
    : doc?.source_id
      ? `/sources/${doc.source_id}`
      : null;

  return {
    kind: "present",
    sourceName,
    sourceHref,
    sourceHrefExternal: hasExternal,
    formatLabel: format,
    shaShort: sha,
    derivation: edge?.derivation?.trim() || null,
    confidenceLabel: formatConfidence(edge?.confidence),
    archiveNote: archiveFollowUpNote(doc, hasExternal),
    documentTitle: doc?.title?.trim() || null,
    fetchedAtLabel: formatFetchedAt(doc?.fetched_at),
  };
}
