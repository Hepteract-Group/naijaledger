import { describe, expect, it } from "vitest";
import {
  documentFilterOptions,
  formatBudgetAmount,
  formatBudgetLineAmount,
  officeNameOrBlank,
  parseBudgetLinesFilters,
  provenanceByEdge,
  provenancePages,
  yearFilterOptions,
} from "./helpers";

describe("budget line helpers", () => {
  it("formats kobo as naira and leaves a missing amount blank", () => {
    expect(formatBudgetAmount(20_360_296_885_200, "NGN")).toBe("203,602,968,852 NGN");
    expect(formatBudgetAmount(null, "NGN")).toBe("—");
  });

  it("labels parent and printed-total rows so they are not extra line money", () => {
    expect(formatBudgetLineAmount(85_869_315_358_500, "NGN", "leaf")).toBe("858,693,153,585 NGN");
    expect(formatBudgetLineAmount(85_869_315_358_500, "NGN", "parent")).toBe(
      "858,693,153,585 NGN (heading on the page)",
    );
    expect(formatBudgetLineAmount(85_869_315_358_500, "NGN", "total")).toBe(
      "858,693,153,585 NGN (printed total)",
    );
  });

  it("shows the stored office name and does not invent one", () => {
    expect(officeNameOrBlank("NATIONAL SPORTS COMMISSION HQTRS")).toBe(
      "NATIONAL SPORTS COMMISSION HQTRS",
    );
    expect(officeNameOrBlank("0")).toBe("0");
    expect(officeNameOrBlank("")).toBe("—");
    expect(officeNameOrBlank(null)).toBe("—");
  });

  it("keeps All first, then document slugs A–Z", () => {
    const options = documentFilterOptions();
    expect(options[0]).toEqual({ value: "", label: "All documents" });
    expect(options.slice(1).map((option) => option.label)).toEqual([
      "2024-appropriation-act",
      "2024-appropriation-bill",
      "2025-appropriation-act",
      "2025-appropriation-act-as-passed",
      "2026-appropriation-act-details-pdf",
      "2026-appropriation-bill-details",
    ]);
    expect(yearFilterOptions()[0]?.label).toBe("All years");
  });

  it("reads shareable filters from the URL", () => {
    const filters = parseBudgetLinesFilters(
      new URLSearchParams(
        "q=sports&year=2026&agency_id=abc&document=2026-appropriation-bill-details",
      ),
    );
    expect(filters.q).toBe("sports");
    expect(filters.year).toBe("2026");
    expect(filters.agencyId).toBe("abc");
    expect(filters.document).toBe("2026-appropriation-bill-details");
  });

  it("lists each archived page once", () => {
    expect(provenancePages([{ page: 1567 }, { page: 1567 }, { page: null }, { page: 4 }])).toEqual([
      1567, 4,
    ]);
  });

  it("keeps each provenance edge with its own document", () => {
    const slices = provenanceByEdge({
      status: "present" as const,
      edge_count: 2,
      documents: [{ id: "doc-a" }, { id: "doc-b" }],
      edges: [
        { id: "edge-a", document_id: "doc-a" },
        { id: "edge-b", document_id: "doc-b" },
      ],
    });
    expect(slices).toHaveLength(2);
    expect(slices[0]?.documents.map((doc) => doc.id)).toEqual(["doc-a"]);
    expect(slices[1]?.documents.map((doc) => doc.id)).toEqual(["doc-b"]);
  });
});
