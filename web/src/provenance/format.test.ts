import { describe, expect, it } from "vitest";
import type { PublicProvenance } from "../api/provenance";
import { formatConfidence, formatFetchedAt, shortSha, toProvenanceStripModel } from "./format";

const present: PublicProvenance = {
  edge_count: 1,
  status: "present",
  documents: [
    {
      id: "doc-1",
      sha256: "abcdef0123456789deadbeef",
      format: "html",
      source_id: "src-1",
      source_name: "Ekiti OCDS Portal",
      title: "Portal HTML archive",
      archive_available: true,
      source_url: "https://example.test/procurements",
      fetched_at: "2026-12-01T10:00:00Z",
    },
  ],
  edges: [
    {
      id: "edge-1",
      document_id: "doc-1",
      extraction_id: "ext-1",
      method: "json",
      derivation: "extracted",
      confidence: 1,
    },
  ],
};

describe("provenance format helpers", () => {
  it("shortens sha without inventing", () => {
    expect(shortSha("abcdef0123456789")).toBe("abcdef0123");
    expect(shortSha("  ")).toBeNull();
    expect(shortSha(null)).toBeNull();
  });

  it("formats confidence as percent", () => {
    expect(formatConfidence(1)).toBe("100%");
    expect(formatConfidence(0.9)).toBe("90%");
    expect(formatConfidence(null)).toBeNull();
  });

  it("formats fetched_at as a date without inventing", () => {
    expect(formatFetchedAt("2026-12-01T10:00:00Z")).toBe("2026-12-01");
    expect(formatFetchedAt("  ")).toBeNull();
    expect(formatFetchedAt(null)).toBeNull();
  });

  it("maps present provenance for the strip with external source URL", () => {
    const model = toProvenanceStripModel(present);
    expect(model.kind).toBe("present");
    if (model.kind !== "present") {
      return;
    }
    expect(model.sourceName).toBe("Ekiti OCDS Portal");
    expect(model.sourceHref).toBe("https://example.test/procurements");
    expect(model.sourceHrefExternal).toBe(true);
    expect(model.formatLabel).toBe("html");
    expect(model.shaShort).toBe("abcdef0123");
    expect(model.derivation).toBe("extracted");
    expect(model.confidenceLabel).toBe("100%");
    expect(model.archiveNote).toContain("Archived copy held");
    expect(model.archiveNote).toContain("public page");
    expect(model.documentTitle).toBe("Portal HTML archive");
    expect(model.fetchedAtLabel).toBe("2026-12-01");
  });

  it("does not treat non-http source_url as an external href", () => {
    const weird: PublicProvenance = {
      ...present,
      documents: [
        {
          ...present.documents[0],
          source_url: "javascript:alert(1)",
        },
      ],
    };
    const model = toProvenanceStripModel(weird);
    expect(model.kind).toBe("present");
    if (model.kind !== "present") {
      return;
    }
    expect(model.sourceHref).toBe("/sources/src-1");
    expect(model.sourceHrefExternal).toBe(false);
  });

  it("falls back to in-app source route when source_url is absent", () => {
    const withoutUrl: PublicProvenance = {
      ...present,
      documents: [
        {
          ...present.documents[0],
          source_url: null,
          fetched_at: null,
          archive_available: true,
        },
      ],
    };
    const model = toProvenanceStripModel(withoutUrl);
    expect(model.kind).toBe("present");
    if (model.kind !== "present") {
      return;
    }
    expect(model.sourceHref).toBe("/sources/src-1");
    expect(model.sourceHrefExternal).toBe(false);
    expect(model.archiveNote).toContain("download not published");
    expect(model.fetchedAtLabel).toBeNull();
  });

  it("pairs strip citation fields to edges[0].document_id, not documents[0]", () => {
    const multiDoc: PublicProvenance = {
      edge_count: 2,
      status: "present",
      // Sorted by id (API) — lowest id first, intentionally not the primary edge's doc.
      documents: [
        {
          id: "doc-aaa",
          sha256: "1111111111aaaaaaaaaa",
          format: "pdf",
          source_id: "src-aaa",
          source_name: "Wrong portal (documents[0])",
          title: "Unrelated PDF",
          archive_available: false,
          source_url: "https://example.test/wrong",
        },
        {
          id: "doc-zzz",
          sha256: "zzzzzzzzzz9999999999",
          format: "html",
          source_id: "src-zzz",
          source_name: "Correct OCDS portal",
          title: "Matching HTML archive",
          archive_available: true,
          source_url: "https://example.test/correct",
          fetched_at: "2026-11-15T08:00:00Z",
        },
      ],
      edges: [
        {
          id: "edge-oldest",
          document_id: "doc-zzz",
          extraction_id: "ext-zzz",
          method: "json",
          derivation: "extracted",
          confidence: 0.91,
        },
        {
          id: "edge-newer",
          document_id: "doc-aaa",
          extraction_id: "ext-aaa",
          method: "ocr",
          derivation: "inferred",
          confidence: 0.4,
        },
      ],
    };

    const model = toProvenanceStripModel(multiDoc);
    expect(model.kind).toBe("present");
    if (model.kind !== "present") {
      return;
    }
    expect(model.sourceName).toBe("Correct OCDS portal");
    expect(model.sourceHref).toBe("https://example.test/correct");
    expect(model.sourceHrefExternal).toBe(true);
    expect(model.formatLabel).toBe("html");
    expect(model.shaShort).toBe("zzzzzzzzzz");
    expect(model.documentTitle).toBe("Matching HTML archive");
    expect(model.derivation).toBe("extracted");
    expect(model.confidenceLabel).toBe("91%");
    expect(model.fetchedAtLabel).toBe("2026-11-15");
    expect(model.archiveNote).toContain("Archived copy held");
  });

  it("never invents citations when edges are missing", () => {
    expect(toProvenanceStripModel(null).kind).toBe("missing");
    expect(
      toProvenanceStripModel({
        edge_count: 0,
        status: "missing",
        documents: [],
        edges: [],
      }).kind,
    ).toBe("missing");
  });

  it("surfaces loading and unavailable without inventing docs", () => {
    expect(toProvenanceStripModel(present, { loading: true }).kind).toBe("loading");
    expect(toProvenanceStripModel(null, { unavailable: true }).kind).toBe("unavailable");
  });
});
