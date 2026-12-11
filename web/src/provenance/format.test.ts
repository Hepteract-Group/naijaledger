import { describe, expect, it } from "vitest";
import type { PublicProvenance } from "../api/provenance";
import { formatConfidence, shortSha, toProvenanceStripModel } from "./format";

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

  it("maps present provenance for the strip", () => {
    const model = toProvenanceStripModel(present);
    expect(model.kind).toBe("present");
    if (model.kind !== "present") {
      return;
    }
    expect(model.sourceName).toBe("Ekiti OCDS Portal");
    expect(model.sourceHref).toBe("/sources/src-1");
    expect(model.formatLabel).toBe("html");
    expect(model.shaShort).toBe("abcdef0123");
    expect(model.derivation).toBe("extracted");
    expect(model.confidenceLabel).toBe("100%");
    expect(model.archiveNote).toContain("Archive follow-up");
    expect(model.documentTitle).toBe("Portal HTML archive");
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
        },
        {
          id: "doc-zzz",
          sha256: "zzzzzzzzzz9999999999",
          format: "html",
          source_id: "src-zzz",
          source_name: "Correct OCDS portal",
          title: "Matching HTML archive",
          archive_available: true,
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
    expect(model.sourceHref).toBe("/sources/src-zzz");
    expect(model.formatLabel).toBe("html");
    expect(model.shaShort).toBe("zzzzzzzzzz");
    expect(model.documentTitle).toBe("Matching HTML archive");
    expect(model.derivation).toBe("extracted");
    expect(model.confidenceLabel).toBe("91%");
    expect(model.archiveNote).toContain("signed download not ready");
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
