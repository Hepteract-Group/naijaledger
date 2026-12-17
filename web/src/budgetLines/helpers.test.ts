import { describe, expect, it } from "vitest";
import {
  documentFilterOptions,
  formatBudgetAmount,
  officeNameOrBlank,
  parseBudgetLinesFilters,
  provenancePages,
  yearFilterOptions,
} from "./helpers";

describe("budget line helpers", () => {
  it("formats kobo as naira and leaves a missing amount blank", () => {
    expect(formatBudgetAmount(20_360_296_885_200, "NGN")).toBe("203,602,968,852 NGN");
    expect(formatBudgetAmount(null, "NGN")).toBe("—");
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
});
