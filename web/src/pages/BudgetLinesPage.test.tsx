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

const agencyId = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa";
const bppAgencyId = "fccb2e1b-db59-4502-a8ab-017b61d3f377";
const sourceId = "bab8c012-7a49-4059-8428-2daa4c403308";
const lineId = "1118ce8d-1bdf-404d-afb6-6ef45806bc58";
const bppLineId = "23625bed-903c-487c-bff9-7229f06a1778";

const liveLine = {
  id: lineId,
  fiscal_year: 2026,
  agency_id: agencyId,
  agency_name: "NATIONAL SPORTS COMMISSION HQTRS",
  code: "0513001001 NATIONAL SPORTS COMMISSION HQTRS",
  description: null,
  allocated_amount: 20_360_296_885_200,
  revised_amount: null,
  released_amount: null,
  utilised_amount: null,
  currency: "NGN",
  jurisdiction: "federal",
  region: null,
  source_id: sourceId,
  source_name: "Budget Office of the Federation — Budget Documents",
  created_at: "2026-12-12T14:43:20.667973Z",
  updated_at: "2026-12-12T14:43:20.667973Z",
};

const bppLine = {
  ...liveLine,
  id: bppLineId,
  agency_id: bppAgencyId,
  agency_name: "BUREAU OF PUBLIC PROCUREMENT (BPP)",
  code: "0111010001",
  allocated_amount: 402_022_115_400,
};

function stubBudgetApi(options?: {
  items?: (typeof liveLine)[];
  laterPageItems?: (typeof liveLine)[];
  listTotal?: number;
  line?: typeof liveLine;
  payments?: boolean;
  provenance?: "present" | "missing" | "fail" | "multi";
  listStatus?: number;
  networkFail?: boolean;
}): void {
  const items = options?.items ?? [liveLine];
  vi.stubGlobal(
    "fetch",
    vi.fn().mockImplementation(async (input: RequestInfo) => {
      const url = String(input);
      if (options?.networkFail) {
        throw new TypeError("Failed to fetch");
      }
      if (url.includes("/v1/budget-lines?") || url.endsWith("/v1/budget-lines")) {
        if (options?.listStatus) {
          return { ok: false, status: options.listStatus };
        }
        const parsed = new URL(url, "http://local.test");
        const offset = Number(parsed.searchParams.get("offset") ?? "0");
        const pageItems = offset > 0 && options?.laterPageItems ? options.laterPageItems : items;
        const total =
          options?.listTotal ??
          (options?.laterPageItems != null ? items.length + 1 : pageItems.length);
        return {
          ok: true,
          json: async () => ({
            items: pageItems,
            limit: 50,
            offset,
            count: pageItems.length,
            total,
          }),
        };
      }
      if (
        url.includes(`/v1/budget-lines/${lineId}/provenance`) ||
        url.includes(`/v1/budget-lines/${bppLineId}/provenance`)
      ) {
        if (options?.provenance === "fail") {
          return { ok: false, status: 500 };
        }
        if (options?.provenance === "missing") {
          return {
            ok: true,
            json: async () => ({
              subject_type: "budget_line",
              subject_id: lineId,
              edge_count: 0,
              status: "missing",
              documents: [],
              edges: [],
            }),
          };
        }
        const docA = {
          id: "873836e0-a658-46dd-87fc-4d743ecbdf89",
          sha256: "d209f7ccc323031b6b6d94d026d446861ea6379c8a80aca846ec672a2ae4e8f5",
          format: "pdf",
          source_id: sourceId,
          source_name: "Budget Office of the Federation — Budget Documents",
          title: "download",
          archive_available: true,
          source_url:
            "https://budgetoffice.gov.ng/index.php/2026-appropriation-bill-details/2026-appropriation-bill-details/download",
          fetched_at: "2026-12-12T14:43:20.667973Z",
        };
        const docB = {
          ...docA,
          id: "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
          sha256: "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
          source_url:
            "https://budgetoffice.gov.ng/index.php/2026-appropriation-act-details-pdf/2026-appropriation-act-details-pdf/download",
        };
        const edges =
          options?.provenance === "multi"
            ? [
                {
                  id: "dfe7f2ee-822b-46cd-8f49-98df26b7d3cb",
                  document_id: docA.id,
                  extraction_id: "a54bb55d-85f4-4451-98ca-aead077953b7",
                  method: "pdf_table",
                  derivation: "extracted",
                  confidence: 1,
                  page: 1567,
                },
                {
                  id: "bbbbbbbb-cccc-dddd-eeee-ffffffffffff",
                  document_id: docB.id,
                  extraction_id: "cccccccc-dddd-eeee-ffff-000000000000",
                  method: "pdf_table",
                  derivation: "extracted",
                  confidence: 1,
                  page: 4,
                },
              ]
            : [
                {
                  id: "dfe7f2ee-822b-46cd-8f49-98df26b7d3cb",
                  document_id: docA.id,
                  extraction_id: "a54bb55d-85f4-4451-98ca-aead077953b7",
                  method: "pdf_table",
                  derivation: "extracted",
                  confidence: 1,
                  page: 1567,
                },
              ];
        return {
          ok: true,
          json: async () => ({
            subject_type: "budget_line",
            subject_id: lineId,
            edge_count: edges.length,
            status: "present",
            documents: options?.provenance === "multi" ? [docA, docB] : [docA],
            edges,
          }),
        };
      }
      if (
        url.includes(`/v1/budget-lines/${lineId}`) ||
        url.includes(`/v1/budget-lines/${bppLineId}`)
      ) {
        return { ok: true, json: async () => options?.line ?? liveLine };
      }
      if (url.includes("/v1/budget-lines/")) {
        return { ok: false, status: 404 };
      }
      if (url.includes("/v1/payments")) {
        const hasPayments = options?.payments === true;
        return {
          ok: true,
          json: async () => ({
            items: hasPayments ? [{ id: "pay-1" }] : [],
            limit: 1,
            offset: 0,
            count: hasPayments ? 1 : 0,
          }),
        };
      }
      if (url.includes("/v1/parties")) {
        return {
          ok: true,
          json: async () => ({ items: [], limit: 50, offset: 0, count: 0, total: 0 }),
        };
      }
      return {
        ok: true,
        json: async () => ({ items: [], limit: 50, offset: 0, count: 0, total: 0 }),
      };
    }),
  );
}

describe("Budget lines page", () => {
  it("lists live lines with civic copy and kobo amounts", async () => {
    stubMatchMedia();
    stubBudgetApi();
    window.history.pushState({}, "", "/budget-lines");
    render(<App />);

    expect(await screen.findByRole("heading", { name: "Follow the budget" })).toBeTruthy();
    expect(screen.getByText("Budget lines from the public archive.")).toBeTruthy();
    expect(await screen.findByText("203,602,968,852 NGN")).toBeTruthy();
    expect(screen.getByText("NATIONAL SPORTS COMMISSION HQTRS")).toBeTruthy();
    expect(screen.queryByText(/demo/i)).toBeNull();
    expect(screen.queryByText(/sample/i)).toBeNull();
    expect(screen.queryByText(/fixture/i)).toBeNull();
    expect(screen.queryByText(/seed/i)).toBeNull();
    expect(screen.getByRole("navigation", { name: "Primary" }).textContent).toContain(
      "Budget lines",
    );
    const footer = screen.getByRole("contentinfo");
    expect(within(footer).getByRole("link", { name: "Budget lines" }).getAttribute("href")).toBe(
      "/budget-lines",
    );
  });

  it("opens a line, keeps blanks, and does not offer payments when none exist", async () => {
    stubMatchMedia();
    stubBudgetApi({ payments: false });
    window.history.pushState({}, "", "/budget-lines");
    render(<App />);

    fireEvent.click(await screen.findByRole("button", { name: liveLine.code }));
    const detail = await screen.findByLabelText("This budget line");
    expect(within(detail).getByText("NATIONAL SPORTS COMMISSION HQTRS")).toBeTruthy();
    expect(within(detail).getAllByText("—").length).toBeGreaterThanOrEqual(4);
    expect(within(detail).getByRole("link", { name: "Other lines for this office" })).toBeTruthy();
    expect(
      within(detail).queryByRole("link", { name: "Payments recorded for this office" }),
    ).toBeNull();
    expect(within(detail).queryByRole("link", { name: /explore/i })).toBeNull();
    expect(await within(detail).findByText("page 1567")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Browse sources" }).getAttribute("href")).toBe(
      "/sources",
    );
    expect(screen.queryByText("Source registry")).toBeNull();
    expect(screen.queryByRole("table")).toBeNull();
    expect(window.location.pathname).toBe(`/budget-lines/${lineId}`);
  });

  it("offers same-office payments only when they exist, without a funding claim", async () => {
    stubMatchMedia();
    stubBudgetApi({ items: [bppLine], line: bppLine, payments: true });
    window.history.pushState({}, "", `/budget-lines/${bppLineId}`);
    render(<App />);

    const detail = await screen.findByLabelText("This budget line");
    const payments = within(detail).getByRole("link", {
      name: "Payments recorded for this office",
    });
    expect(payments.getAttribute("href")).toBe(`/payments?agency_id=${bppAgencyId}`);
    expect(
      within(detail).getByText(
        "These payments are recorded for this office. The archive does not show that they were paid from this line.",
      ),
    ).toBeTruthy();
    expect(within(detail).queryByText(/funded/i)).toBeNull();
  });

  it("says a missing line is not in the archive", async () => {
    stubMatchMedia();
    stubBudgetApi();
    window.history.pushState({}, "", "/budget-lines/bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb");
    render(<App />);

    expect(await screen.findByText("This budget line is not in the archive.")).toBeTruthy();
  });

  it("restores budget-line filters, page, and row after Back", async () => {
    const scrollIntoView = vi.fn();
    HTMLElement.prototype.scrollIntoView = scrollIntoView;
    stubMatchMedia();
    stubBudgetApi({
      items: [liveLine],
      laterPageItems: [liveLine],
      listTotal: 51,
    });
    window.history.pushState({}, "", "/budget-lines?q=0513001001&year=2026&offset=50");
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: liveLine.code }));
    expect(await screen.findByRole("heading", { name: liveLine.code })).toBeTruthy();
    expect(window.location.pathname).toBe(`/budget-lines/${lineId}`);
    expect(window.location.search).toContain("q=0513001001");
    expect(window.location.search).toContain("year=2026");
    expect(window.location.search).toContain("offset=50");
    expect(window.location.search).toContain(`row=${lineId}`);

    fireEvent.click(screen.getByRole("link", { name: "Back to budget lines" }));
    expect(await screen.findByRole("heading", { name: "Follow the budget" })).toBeTruthy();
    await waitFor(() => {
      expect(window.location.search).toContain("q=0513001001");
      expect(window.location.search).toContain("year=2026");
      expect(window.location.search).toContain("offset=50");
      expect(window.location.search).toContain(`row=${lineId}`);
    });
    expect(document.querySelector(`tr[data-record-row="${lineId}"].is-active`)).toBeTruthy();
    expect(scrollIntoView).toHaveBeenCalled();

    fireEvent.click(await screen.findByRole("button", { name: liveLine.code }));
    expect(await screen.findByRole("heading", { name: liveLine.code })).toBeTruthy();
    window.history.back();
    expect(await screen.findByRole("heading", { name: "Follow the budget" })).toBeTruthy();
    await waitFor(() => {
      expect(window.location.search).toContain("q=0513001001");
      expect(window.location.search).toContain("year=2026");
      expect(window.location.search).toContain("offset=50");
      expect(window.location.search).toContain(`row=${lineId}`);
    });
    expect(document.querySelector(`tr[data-record-row="${lineId}"].is-active`)).toBeTruthy();
  });

  it("shows empty-archive copy without substitute rows", async () => {
    stubMatchMedia();
    stubBudgetApi({ items: [] });
    window.history.pushState({}, "", "/budget-lines");
    render(<App />);

    expect(await screen.findByText("No budget lines are in this archive yet.")).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("replaces Explore data on a source that has budget lines", async () => {
    stubMatchMedia();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(async (input: RequestInfo) => {
        const url = String(input);
        if (url.includes("/v1/sources/") && !url.endsWith("/v1/sources")) {
          return {
            ok: true,
            json: async () => ({
              id: sourceId,
              name: "Budget Office of the Federation — Budget Documents",
              url: "https://budgetoffice.gov.ng/index.php/resources/internal-resources/budget-documents",
              jurisdiction: "federal",
              region: null,
              category: "budget",
              format: "html",
              fetch_method: "http",
              status: "approved",
              health_status: "unknown",
              expected_cadence: 604800,
              created_at: "2026-12-11T23:21:56.266964Z",
              updated_at: "2026-12-12T14:43:20.667973Z",
            }),
          };
        }
        if (url.includes("/v1/budget-lines")) {
          return {
            ok: true,
            json: async () => ({
              items: [liveLine],
              limit: 1,
              offset: 0,
              count: 1,
              total: 1,
            }),
          };
        }
        return {
          ok: true,
          json: async () => ({ items: [], limit: 50, offset: 0, count: 0, total: 0 }),
        };
      }),
    );
    window.history.pushState({}, "", `/sources/${sourceId}`);
    render(<App />);

    expect(
      await screen.findByRole("heading", { name: "Budget lines from this source" }),
    ).toBeTruthy();
    expect(
      screen.getByRole("link", { name: "Explore the budget lines" }).getAttribute("href"),
    ).toBe(`/budget-lines?source_id=${sourceId}`);
    expect(screen.queryByRole("link", { name: "Explore data" })).toBeNull();
  });

  it("keeps Explore data on a source with no budget lines", async () => {
    stubMatchMedia();
    const otherSourceId = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa";
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(async (input: RequestInfo) => {
        const url = String(input);
        if (url.includes("/v1/sources/") && !url.endsWith("/v1/sources")) {
          return {
            ok: true,
            json: async () => ({
              id: otherSourceId,
              name: "Open Treasury portal",
              url: "https://example.test/treasury",
              jurisdiction: "federal",
              region: null,
              category: "payments",
              format: "html",
              fetch_method: "http",
              status: "approved",
              health_status: "ok",
              expected_cadence: 86400,
              created_at: "2026-01-01T00:00:00Z",
              updated_at: "2026-01-02T00:00:00Z",
            }),
          };
        }
        if (url.includes("/v1/budget-lines")) {
          return {
            ok: true,
            json: async () => ({ items: [], limit: 1, offset: 0, count: 0, total: 0 }),
          };
        }
        return {
          ok: true,
          json: async () => ({ items: [], limit: 50, offset: 0, count: 0, total: 0 }),
        };
      }),
    );
    window.history.pushState({}, "", `/sources/${otherSourceId}`);
    render(<App />);

    expect(await screen.findByRole("heading", { name: "Open Treasury portal" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Explore data" }).getAttribute("href")).toBe(
      "/explore",
    );
    expect(screen.queryByRole("link", { name: "Explore the budget lines" })).toBeNull();
  });

  it("shows a stored office name 0 as 0, not blank", async () => {
    stubMatchMedia();
    stubBudgetApi({
      items: [{ ...liveLine, agency_name: "0" }],
      line: { ...liveLine, agency_name: "0" },
    });
    window.history.pushState({}, "", "/budget-lines");
    render(<App />);

    expect(await screen.findByRole("heading", { name: "Follow the budget" })).toBeTruthy();
    expect(await screen.findByText("0")).toBeTruthy();
    fireEvent.click(await screen.findByRole("button", { name: liveLine.code }));
    const detail = await screen.findByLabelText("This budget line");
    expect(within(detail).getByText("0")).toBeTruthy();
  });

  it("cites each provenance edge with its own page and fetch URL", async () => {
    stubMatchMedia();
    stubBudgetApi({ provenance: "multi" });
    window.history.pushState({}, "", `/budget-lines/${lineId}`);
    render(<App />);

    const detail = await screen.findByLabelText("This budget line");
    expect(await within(detail).findByText("page 1567")).toBeTruthy();
    expect(within(detail).getByText("page 4")).toBeTruthy();
    expect(within(detail).getByText("Also cited")).toBeTruthy();
    expect(
      within(detail).getAllByRole("link", {
        name: "Budget Office of the Federation — Budget Documents",
      }).length,
    ).toBeGreaterThanOrEqual(2);
    const links = within(detail)
      .getAllByRole("link")
      .map((node) => node.getAttribute("href"));
    expect(links).toContain(
      "https://budgetoffice.gov.ng/index.php/2026-appropriation-bill-details/2026-appropriation-bill-details/download",
    );
    expect(links).toContain(
      "https://budgetoffice.gov.ng/index.php/2026-appropriation-act-details-pdf/2026-appropriation-act-details-pdf/download",
    );
  });

  it("does not send Explore data when the budget-lines probe fails", async () => {
    stubMatchMedia();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(async (input: RequestInfo) => {
        const url = String(input);
        if (url.includes("/v1/sources/") && !url.endsWith("/v1/sources")) {
          return {
            ok: true,
            json: async () => ({
              id: sourceId,
              name: "Budget Office of the Federation — Budget Documents",
              url: "https://budgetoffice.gov.ng/index.php/resources/internal-resources/budget-documents",
              jurisdiction: "federal",
              region: null,
              category: "budget",
              format: "html",
              fetch_method: "http",
              status: "approved",
              health_status: "unknown",
              expected_cadence: 604800,
              created_at: "2026-12-11T23:21:56.266964Z",
              updated_at: "2026-12-12T14:43:20.667973Z",
            }),
          };
        }
        if (url.includes("/v1/budget-lines")) {
          return { ok: false, status: 500 };
        }
        return {
          ok: true,
          json: async () => ({ items: [], limit: 50, offset: 0, count: 0, total: 0 }),
        };
      }),
    );
    window.history.pushState({}, "", `/sources/${sourceId}`);
    render(<App />);

    expect(
      await screen.findByText(
        "Could not check whether this source has budget lines. Try again in a moment.",
      ),
    ).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Explore data" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Explore the budget lines" })).toBeNull();
  });
});
