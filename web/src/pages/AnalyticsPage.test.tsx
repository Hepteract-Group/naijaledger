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
            years: [2026, 2025, 2018],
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
        const parsed = new URL(url, "http://localhost");
        const year = parsed.searchParams.get("year");
        const state = parsed.searchParams.get("state");
        if (state) {
          return {
            ok: true,
            json: async () => ({
              metric: "payments_recorded",
              group_by: "paid_month",
              points: [],
              n: 0,
              blank_count: 0,
              truncated: false,
              caption: "Payments recorded",
              unavailable_reason: "Payments have no state.",
            }),
          };
        }
        const points =
          year === "2025"
            ? [
                { key: "2025-02", label: "2025-02", value: 74069992421600, n: 1 },
                { key: "2025-03", label: "2025-03", value: 22084693457100, n: 1 },
                { key: "2025-04", label: "2025-04", value: 47988759806700, n: 1 },
                { key: "2025-05", label: "2025-05", value: 37063519108600, n: 1 },
                { key: "2025-06", label: "2025-06", value: 60028162378100, n: 1 },
                { key: "2025-07", label: "2025-07", value: 56921436917100, n: 1 },
                { key: "2025-08", label: "2025-08", value: 60882795109800, n: 1 },
                { key: "2025-09", label: "2025-09", value: 58180414902400, n: 1 },
                { key: "2025-10", label: "2025-10", value: 60211972876300, n: 1 },
                { key: "2025-11", label: "2025-11", value: 38763768976900, n: 1 },
                { key: "2025-12", label: "2025-12", value: 197720599163700, n: 1 },
              ]
            : year === "2026"
              ? [
                  { key: "2026-02", label: "2026-02", value: 25206194664100, n: 1 },
                  { key: "2026-03", label: "2026-03", value: 32356301752000, n: 1 },
                ]
              : [
                  { key: "2025-02", label: "2025-02", value: 74069992421600, n: 1 },
                  { key: "2025-04", label: "2025-04", value: 47988759806700, n: 1 },
                  { key: "2026-02", label: "2026-02", value: 25206194664100, n: 1 },
                ];
        return {
          ok: true,
          json: async () => ({
            metric: "payments_recorded",
            group_by: "paid_month",
            points,
            n: points.length,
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
    const year = screen.getByLabelText("Year") as HTMLSelectElement;
    expect(year.value).toBe("2026");
    expect([...year.options].map((option) => option.text)).toEqual([
      "All years",
      "2018",
      "2025",
      "2026",
    ]);
    expect(screen.getByRole("img", { name: /recorded payments by paid month/i })).toBeTruthy();
    expect(screen.getByText("₦252,061,946,641")).toBeTruthy();
    const fetchMock = globalThis.fetch as unknown as ReturnType<typeof vi.fn>;
    expect(
      fetchMock.mock.calls.some(
        (call) =>
          String(call[0]).includes("metric=payments_recorded") &&
          String(call[0]).includes("year=2026"),
      ),
    ).toBe(true);
    expect(screen.getByText(/each point is the sum of recorded payment amounts/i)).toBeTruthy();
    expect(screen.queryByText(/each bar is the sum of recorded payment amounts/i)).toBeNull();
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

  it("prints all eleven 2025 amounts with valley labels off the line", async () => {
    stubMatchMedia();
    stubAnalyticsApi();
    window.history.pushState({}, "", "/analytics?year=2025");
    render(<App />);

    await waitFor(() => {
      expect(screen.getByRole("img", { name: /recorded payments by paid month/i })).toBeTruthy();
    });
    expect((screen.getByLabelText("Year") as HTMLSelectElement).value).toBe("2025");
    for (const amount of [
      "₦740,699,924,216",
      "₦220,846,934,571",
      "₦479,887,598,067",
      "₦370,635,191,086",
      "₦600,281,623,781",
      "₦569,214,369,171",
      "₦608,827,951,098",
      "₦581,804,149,024",
      "₦602,119,728,763",
      "₦387,637,689,769",
      "₦1,977,205,991,637",
    ]) {
      expect(screen.getByText(amount)).toBeTruthy();
    }
    expect(screen.getByText("Mar")).toBeTruthy();
    expect(screen.getByText("Nov")).toBeTruthy();
  });

  it("choosing All years from the default 2026 control writes year=all and requests the unfiltered series", async () => {
    stubMatchMedia();
    stubAnalyticsApi();
    window.history.pushState({}, "", "/analytics");
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("₦252,061,946,641")).toBeTruthy();
    });
    fireEvent.change(screen.getByLabelText("Year"), { target: { value: "all" } });
    await waitFor(() => {
      expect((screen.getByLabelText("Year") as HTMLSelectElement).value).toBe("all");
    });
    expect(window.location.search).toContain("year=all");
    const fetchMock = globalThis.fetch as unknown as ReturnType<typeof vi.fn>;
    await waitFor(() => {
      const paymentCalls = fetchMock.mock.calls
        .map((call) => String(call[0]))
        .filter((url) => url.includes("metric=payments_recorded"));
      const last = paymentCalls[paymentCalls.length - 1] ?? "";
      expect(last).not.toMatch(/[?&]year=/);
    });
    expect(screen.queryByText("₦252,061,946,641")).toBeNull();
  });

  it("draws All years without printing every full naira label, and shows an amount on focus", async () => {
    stubMatchMedia();
    stubAnalyticsApi();
    window.history.pushState({}, "", "/analytics?year=all");
    render(<App />);

    await waitFor(() => {
      expect(screen.getByRole("img", { name: /recorded payments by paid month/i })).toBeTruthy();
    });
    expect((screen.getByLabelText("Year") as HTMLSelectElement).value).toBe("all");
    expect(screen.queryByText("₦252,061,946,641")).toBeNull();
    expect(screen.getAllByText("2025").length).toBeGreaterThan(0);
    expect(screen.getAllByText("2026").length).toBeGreaterThan(0);
    const point = screen.getByRole("button", { name: /Feb 2026, ₦252,061,946,641/ });
    fireEvent.focus(point);
    expect(screen.getByRole("status").textContent).toContain("₦252,061,946,641");
  });

  it("keeps the payments chart for Record type Payments and blanks it for a State filter", async () => {
    stubMatchMedia();
    stubAnalyticsApi();
    window.history.pushState({}, "", "/analytics");
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Payments recorded by paid month")).toBeTruthy();
    });
    fireEvent.change(screen.getByLabelText("Record type"), { target: { value: "payments" } });
    await waitFor(() => {
      expect(screen.getByText("Payments recorded by paid month")).toBeTruthy();
    });
    expect(screen.getByRole("img", { name: /recorded payments by paid month/i })).toBeTruthy();

    fireEvent.change(screen.getByLabelText("State"), { target: { value: "EK" } });
    await waitFor(() => {
      expect(screen.getByText("Payments have no state.")).toBeTruthy();
    });
    expect(screen.queryByRole("img", { name: /recorded payments by paid month/i })).toBeNull();
  });
});
