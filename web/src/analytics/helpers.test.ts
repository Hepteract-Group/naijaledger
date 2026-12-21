import { describe, expect, it } from "vitest";
import {
  COMPARE_OPTIONS,
  RECORD_TYPE_OPTIONS,
  VIEW_OPTIONS,
  compareIsReady,
  parseAnalyticsFilters,
} from "./helpers";

describe("analytics helpers", () => {
  it("sorts View options A–Z and has no All view", () => {
    expect(VIEW_OPTIONS.map((option) => option.label)).toEqual([
      "Build a chart",
      "Connections",
      "Map",
      "Overview",
    ]);
  });

  it("puts All records first, then record types A–Z", () => {
    expect(RECORD_TYPE_OPTIONS.map((option) => option.label)).toEqual([
      "All records",
      "Awards",
      "Budget lines",
      "Contracts",
      "Payments",
      "Signed deals",
    ]);
  });

  it("puts None first on Compare, then A–Z", () => {
    expect(COMPARE_OPTIONS.map((option) => option.label)).toEqual([
      "None",
      "Another state",
      "Previous year",
    ]);
  });

  it("defaults to Overview and Year 2026, and keeps Previous year unused on All years", () => {
    const filters = parseAnalyticsFilters(new URLSearchParams("compare=previous_year"));
    expect(filters.view).toBe("overview");
    expect(filters.year).toBe("2026");
    expect(compareIsReady(filters)).toBe(true);

    const allYears = parseAnalyticsFilters(new URLSearchParams("year=all&compare=previous_year"));
    expect(allYears.year).toBe("");
    expect(compareIsReady(allYears)).toBe(false);
  });
});
