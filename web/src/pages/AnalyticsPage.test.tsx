import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.pushState({}, "", "/");
});

function stubMatchMedia(): void {
  vi.stubGlobal(
    "matchMedia",
    vi.fn().mockImplementation((query: string) => ({
      matches: false,
      media: query,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  );
}

const overview = {
  money_in_kobo: null,
  federal_allocated_sum_kobo: null,
  federal_allocated_blank_count: 1,
  federal_total_like_description_count: 1,
  tender_totals_kobo: 30000,
  tender_count: 4,
  tender_blank_amount_count: 1,
  payments_recorded_kobo: 1200,
  payments_recorded_unavailable_reason: null,
  award_count: 1,
  award_blank_year_count: 0,
  award_blank_state_count: 0,
  signed_deal_count: null,
  signed_deal_unavailable_reason: "no public signed-deal list",
  signed_deal_blank_year_count: 0,
  signed_deal_blank_state_count: 0,
  tender_blank_year_count: 0,
  payments_blank_year_count: 0,
  federal_allocated_blank_year_count: 0,
  source_families: ["tender records", "BudgIT GovSpend payments", "federal budget lines"],
  compare: "none",
  compare_overview: null,
  honesty: [
    {
      metric: "money_in",
      caption: "Money in",
      unavailable_reason: "FAAC and other receipt figures are not loaded.",
    },
    {
      metric: "federal_allocated",
      caption: "Budget allocated",
      unavailable_reason: "The stored federal amounts are being checked.",
    },
    { metric: "tender_totals", caption: "Tender totals", unavailable_reason: null },
    { metric: "payments_recorded", caption: "Payments recorded", unavailable_reason: null },
  ],
};

function stubAnalyticsApi(): void {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockImplementation(async (input: RequestInfo) => {
      const url = String(input);
      if (url.includes("/v1/facets")) {
        return {
          ok: true,
          json: async () => ({
            states: [
              { code: "EK", name: "Ekiti" },
              { code: "LA", name: "Lagos" },
            ],
            years: [2026, 2025],
            lgas: [],
          }),
        };
      }
      if (url.includes("/v1/analytics/overview")) {
        const parsed = new URL(url, "http://localhost");
        const recordType = parsed.searchParams.get("record_type") ?? "all";
        const compare = parsed.searchParams.get("compare") ?? "none";
        const year = parsed.searchParams.get("year");
        const body = {
          ...overview,
          tender_totals_kobo:
            recordType === "all" || recordType === "contracts" ? overview.tender_totals_kobo : null,
          payments_recorded_kobo:
            recordType === "all" || recordType === "payments"
              ? overview.payments_recorded_kobo
              : null,
          payments_recorded_unavailable_reason:
            recordType === "all" || recordType === "payments"
              ? null
              : "This record type does not report payments recorded.",
          honesty: overview.honesty.map((row) => {
            if (
              row.metric === "tender_totals" &&
              recordType !== "all" &&
              recordType !== "contracts"
            ) {
              return {
                ...row,
                unavailable_reason: "This record type does not report tender totals.",
              };
            }
            if (
              row.metric === "payments_recorded" &&
              recordType !== "all" &&
              recordType !== "payments"
            ) {
              return {
                ...row,
                unavailable_reason: "This record type does not report payments recorded.",
              };
            }
            return row;
          }),
          compare,
          compare_overview:
            compare === "previous_year" && year
              ? {
                  ...overview,
                  tender_totals_kobo: null,
                  payments_recorded_kobo: null,
                  payments_recorded_unavailable_reason: "No stored payment amount for this filter.",
                }
              : null,
        };
        return { ok: true, json: async () => body };
      }
      if (url.includes("metric=tender_totals")) {
        return {
          ok: true,
          json: async () => ({
            metric: "tender_totals",
            group_by: "state",
            points: [
              { key: "EK", label: "Ekiti", value: 20000, n: 1 },
              { key: "AB", label: "Abia", value: null, n: 1 },
            ],
            n: 2,
            blank_count: 1,
            truncated: false,
            caption: "Tender totals",
            unavailable_reason: null,
          }),
        };
      }
      if (url.includes("metric=payments_recorded")) {
        return {
          ok: true,
          json: async () => ({
            metric: "payments_recorded",
            group_by: "paid_month",
            points: [{ key: "2026-01", label: "2026-01", value: 500, n: 1 }],
            n: 1,
            blank_count: 0,
            truncated: false,
            caption: "Payments recorded",
            unavailable_reason: null,
          }),
        };
      }
      return {
        ok: true,
        json: async () => ({ items: [], limit: 50, offset: 0, count: 0, total: 0 }),
      };
    }),
  );
}

describe("Analytics Overview", () => {
  it("shows labelled tender totals, blank budget allocated, and A–Z View options", async () => {
    stubMatchMedia();
    stubAnalyticsApi();
    window.history.pushState({}, "", "/analytics");
    render(<App />);

    expect(await screen.findByRole("heading", { name: "Follow the public money" })).toBeTruthy();
    const view = screen.getByLabelText("View") as HTMLSelectElement;
    expect([...view.options].map((option) => option.text)).toEqual([
      "Build a chart",
      "Connections",
      "Map",
      "Overview",
    ]);
    expect(view.value).toBe("overview");

    await waitFor(() => {
      expect(screen.getByText("Tender totals")).toBeTruthy();
    });
    expect(screen.getByText("₦300")).toBeTruthy();
    const budgetCard = screen.getByText("Budget allocated").closest(".analytics-kpi");
    expect(budgetCard).toBeTruthy();
    expect(within(budgetCard as HTMLElement).getByText("—")).toBeTruthy();
    expect(screen.getByText(/The stored federal amounts are being checked/)).toBeTruthy();
    expect(screen.getAllByText(/not cash paid/i).length).toBeGreaterThan(0);
    expect(screen.getByText("States by tender totals")).toBeTruthy();
    expect(screen.getByText("Payments recorded by paid month")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Ekiti" })).toBeTruthy();
    const ranking = screen.getByText("Abia").closest("li");
    expect(ranking).toBeTruthy();
    expect(within(ranking as HTMLElement).getByText(/1 tenders/)).toBeTruthy();
  });

  it("hides leftover totals when Record type changes", async () => {
    stubMatchMedia();
    stubAnalyticsApi();
    window.history.pushState({}, "", "/analytics");
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("₦300")).toBeTruthy();
    });

    fireEvent.change(screen.getByLabelText("Record type"), { target: { value: "payments" } });
    await waitFor(() => {
      const tenderCard = screen.getByText("Tender totals").closest(".analytics-kpi");
      expect(tenderCard).toBeTruthy();
      expect(within(tenderCard as HTMLElement).getByText("—")).toBeTruthy();
    });
    expect(screen.queryByText("₦300")).toBeNull();
    expect(screen.getByText("₦12")).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Record type"), { target: { value: "contracts" } });
    await waitFor(() => {
      expect(screen.getByText("₦300")).toBeTruthy();
    });
    const paymentsCard = screen.getByText("Payments recorded").closest(".analytics-kpi");
    expect(paymentsCard).toBeTruthy();
    expect(within(paymentsCard as HTMLElement).getByText("—")).toBeTruthy();
    expect(screen.queryByText("₦12")).toBeNull();
  });

  it("draws both compare sides and keeps a missing side blank", async () => {
    stubMatchMedia();
    stubAnalyticsApi();
    window.history.pushState({}, "", "/analytics?year=2026&compare=previous_year");
    render(<App />);

    expect(await screen.findByRole("heading", { name: "2026" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "2025" })).toBeTruthy();
    await waitFor(() => {
      expect(screen.getAllByText("Tender totals").length).toBe(2);
    });
    const sides = screen
      .getAllByText("Tender totals")
      .map((node) => node.closest(".analytics-kpi"));
    expect(within(sides[0] as HTMLElement).getByText("₦300")).toBeTruthy();
    expect(within(sides[1] as HTMLElement).getByText("—")).toBeTruthy();
    const budgetCards = screen.getAllByText("Budget allocated");
    expect(budgetCards.length).toBe(2);
    for (const label of budgetCards) {
      const card = label.closest(".analytics-kpi");
      expect(within(card as HTMLElement).getByText("—")).toBeTruthy();
    }
  });

  it("keeps the selected year on ranking links", async () => {
    stubMatchMedia();
    stubAnalyticsApi();
    window.history.pushState({}, "", "/analytics?year=2026");
    render(<App />);

    const ekiti = await screen.findByRole("link", { name: "Ekiti" });
    expect(ekiti.getAttribute("href")).toBe("/explore?resource=tenders&state=EK&year=2026");
  });
});
