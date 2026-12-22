import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { applyTheme, resolveInitialTheme, toggleTheme } from "./theme";

vi.mock("react-force-graph-2d", () => ({
  default: (props: {
    graphData?: { nodes?: { id: string; name?: string }[] };
    onNodeClick?: (node: { id: string; name?: string }) => void;
  }) => (
    <div data-testid="graph-canvas-mock">
      {(props.graphData?.nodes ?? []).map((node) => (
        <button key={node.id} type="button" onClick={() => props.onNodeClick?.(node)}>
          {node.name ?? node.id}
        </button>
      ))}
    </div>
  ),
}));

vi.mock("./components/NigeriaMap", () => ({
  NigeriaMap: (props: {
    focusId?: string | null;
    selectedId?: string | null;
    coverageMode?: boolean;
  }) => (
    <div
      data-testid="nigeria-map"
      data-focus-id={props.focusId ?? ""}
      data-selected-id={props.selectedId ?? ""}
      data-coverage-mode={props.coverageMode ? "true" : "false"}
    >
      map canvas
    </div>
  ),
}));

vi.mock("./components/MoneyFlowScene", () => ({
  MoneyFlowScene: () => <div data-testid="money-flow-mock" aria-hidden />,
  LivingLedger: () => <div data-testid="living-ledger-mock" aria-hidden />,
  StoryTrail: () => <div data-testid="story-trail-mock" aria-hidden />,
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
  document.documentElement.removeAttribute("data-theme");
  vi.unstubAllGlobals();
});

function stubMatchMedia(dark = false): void {
  vi.stubGlobal(
    "matchMedia",
    vi.fn().mockImplementation((query: string) => ({
      matches: dark && query.includes("dark"),
      media: query,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  );
}

function stubIntersectionObserver(): void {
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      observe(): void {}
      unobserve(): void {}
      disconnect(): void {}
    },
  );
}

function stubResizeObserver(): void {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe(): void {}
      unobserve(): void {}
      disconnect(): void {}
    },
  );
}

function stubObservers(): void {
  stubIntersectionObserver();
  stubResizeObserver();
}

function clickNav(name: string): void {
  const nav = screen.getByRole("navigation", { name: "Primary" });
  fireEvent.click(within(nav).getByRole("link", { name }));
}

describe("theme", () => {
  it("applies light or dark to documentElement", () => {
    stubMatchMedia(false);
    applyTheme("light");
    expect(document.documentElement.dataset.theme).toBe("light");
    applyTheme("dark");
    expect(document.documentElement.dataset.theme).toBe("dark");
  });

  it("toggles and persists", () => {
    stubMatchMedia(false);
    applyTheme("light");
    expect(toggleTheme("light")).toBe("dark");
    expect(localStorage.getItem("naijaledger-theme")).toBe("dark");
    expect(resolveInitialTheme()).toBe("dark");
  });
});

describe("App routes", () => {
  it("renders brand-first home and navigates to explore", async () => {
    stubMatchMedia(false);
    stubObservers();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({ items: [], limit: 50, offset: 0, count: 0, total: 0 }),
      }),
    );

    render(<App />);
    expect(screen.getAllByText("NaijaLedger").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByRole("heading", { name: /the money is ours/i })).toBeTruthy();
    expect(screen.getByRole("link", { name: /enter the ledger/i })).toBeTruthy();

    clickNav("Explore");
    expect(await screen.findByRole("heading", { name: "Follow a trail" })).toBeTruthy();
    expect(await screen.findByText(/ledger empty/i)).toBeTruthy();
    expect(screen.getByRole("link", { name: /meet the sources/i })).toBeTruthy();
    expect(screen.getByRole("link", { name: /read a cited story/i })).toBeTruthy();
    expect(screen.getByRole("link", { name: /watch the map fill/i })).toBeTruthy();
    expect(screen.getByRole("tab", { name: "People & orgs" })).toBeTruthy();
    expect(screen.getByRole("tab", { name: "Contracts" })).toBeTruthy();
    expect(screen.getByRole("tab", { name: "Open questions" })).toBeTruthy();
    expect(screen.queryByText(/seed data/i)).toBeNull();
  });

  it("opens methodology and shows a real 404 page", async () => {
    stubMatchMedia(false);
    stubObservers();
    render(<App />);
    clickNav("Method");
    expect(
      await screen.findByRole("heading", { name: /from public file to trusted figure/i }),
    ).toBeTruthy();
    expect(screen.getByText(/archive before we read/i)).toBeTruthy();

    cleanup();
    window.history.pushState({}, "", "/no-such-route");
    render(<App />);
    expect(await screen.findByRole("heading", { name: /this trail ends here/i })).toBeTruthy();
  });

  it("toggles mobile nav and closes it on navigate", async () => {
    stubMatchMedia(false);
    stubObservers();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({ items: [], limit: 50, offset: 0, count: 0, total: 0 }),
      }),
    );
    render(<App />);
    const toggle = screen.getByRole("button", { name: "Menu" });
    expect(toggle.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(toggle);
    expect(toggle.getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByRole("button", { name: "Close" })).toBeTruthy();
    clickNav("Explore");
    expect(await screen.findByRole("heading", { name: "Follow a trail" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Menu" }).getAttribute("aria-expanded")).toBe(
      "false",
    );
  });

  it("switches explore resource and shows open-question hypothesis copy", async () => {
    stubMatchMedia(false);
    stubObservers();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({ items: [], limit: 50, offset: 0, count: 0, total: 0 }),
      }),
    );

    render(<App />);
    clickNav("Explore");
    await screen.findByRole("heading", { name: "Follow a trail" });
    fireEvent.click(screen.getByRole("tab", { name: "Open questions" }));
    expect(await screen.findByText(/open questions are hypotheses with evidence/i)).toBeTruthy();
  });

  it("shows rate-limit copy on Explore for HTTP 429, not engine-start advice", async () => {
    stubMatchMedia(false);
    stubObservers();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 429,
      }),
    );

    render(<App />);
    clickNav("Explore");
    expect(await screen.findByRole("heading", { name: "Follow a trail" })).toBeTruthy();
    expect(await screen.findByText(/too many requests right now/i)).toBeTruthy();
    expect(screen.queryByText(/make dev-engine/i)).toBeNull();
    expect(screen.queryByText(/HTTP 429/i)).toBeNull();
  });

  it("keeps engine-start advice on Explore when the API is unreachable", async () => {
    stubMatchMedia(false);
    stubObservers();
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));

    render(<App />);
    clickNav("Explore");
    expect(await screen.findByRole("heading", { name: "Follow a trail" })).toBeTruthy();
    expect(await screen.findByText(/could not reach the api/i)).toBeTruthy();
    expect(screen.getByText("make dev-engine")).toBeTruthy();
  });

  it("shows server-error copy on Explore for HTTP 500, not engine-start advice", async () => {
    stubMatchMedia(false);
    stubObservers();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 500,
      }),
    );

    render(<App />);
    clickNav("Explore");
    expect(await screen.findByRole("heading", { name: "Follow a trail" })).toBeTruthy();
    expect(await screen.findByText(/api hit a server error/i)).toBeTruthy();
    expect(screen.queryByText(/make dev-engine/i)).toBeNull();
    expect(screen.queryByText(/Could not reach the API/i)).toBeNull();
  });

  it("uses plain-language rate-limit reason on Map sample banner", async () => {
    stubMatchMedia(false);
    stubObservers();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 429,
      }),
    );

    render(<App />);
    clickNav("Map");
    expect(await screen.findByRole("heading", { name: "Where the money lands" })).toBeTruthy();
    expect(await screen.findByText(/rate limited — try again shortly/i)).toBeTruthy();
    expect(screen.queryByText(/HTTP 429/i)).toBeNull();
    expect(screen.queryByText(/make dev-engine/i)).toBeNull();
  });

  it("compares two parties side by side", async () => {
    stubMatchMedia(false);
    stubObservers();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({
          items: [
            {
              id: "11111111-1111-1111-1111-111111111111",
              party_type: "agency",
              canonical_name: "Ministry A",
              aliases: [],
              roles: ["buyer", "procuringentity"],
              merged_into_id: null,
              portal_class: null,
              portal_asset_range: null,
              portal_employee_count: null,
              created_at: "2026-01-01T00:00:00Z",
              updated_at: "2026-01-02T00:00:00Z",
            },
            {
              id: "22222222-2222-2222-2222-222222222222",
              party_type: "company",
              canonical_name: "Vendor B",
              aliases: ["VB"],
              roles: ["supplier"],
              merged_into_id: null,
              portal_class: "LIMITED LIABILITY COMPANY (LIMITED BY SHARES)",
              portal_asset_range: "₦5,000,001 to ₦10,000,000",
              portal_employee_count: "8",
              created_at: "2026-01-01T00:00:00Z",
              updated_at: "2026-01-03T00:00:00Z",
            },
          ],
          limit: 50,
          offset: 0,
          count: 2,
          total: 2,
        }),
      }),
    );

    render(<App />);
    clickNav("Explore");
    expect(await screen.findByText("Ministry A")).toBeTruthy();
    fireEvent.click(screen.getByRole("checkbox", { name: /compare ministry a/i }));
    fireEvent.click(screen.getByRole("checkbox", { name: /compare vendor b/i }));
    const compare = await screen.findByLabelText("Compare selection");
    expect(within(compare).getByRole("heading", { name: "Compare" })).toBeTruthy();
    expect(within(compare).getByText("Vendor B")).toBeTruthy();
    expect(within(compare).getByText("Ministry A")).toBeTruthy();
    // Distribution chart stays hidden until ≥3 rows.
    expect(screen.queryByLabelText("Org types")).toBeNull();
    expect(screen.queryByLabelText("Party types")).toBeNull();
  });

  it("compares two contracts above the table (not below the fold)", async () => {
    stubMatchMedia(false);
    stubObservers();
    const previousScrollIntoView = Element.prototype.scrollIntoView;
    const scrollIntoView = vi.fn();
    Object.defineProperty(Element.prototype, "scrollIntoView", {
      configurable: true,
      writable: true,
      value: scrollIntoView,
    });
    const tenders = [
      {
        id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
        ocid: "ocds-a",
        agency_id: "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
        title: "Road package A",
        method: "open",
        value_amount: 100_000_00,
        currency: "NGN",
        bidding_opens_at: null,
        bidding_closes_at: null,
        state_code: "EK",
        lga: "Ado",
        fiscal_year: 2024,
        ocp_retrieved_on: null,
        portal_status: null,
        publication_date: null,
        portal_class: null,
        created_at: "2026-01-01T00:00:00Z",
        updated_at: "2026-01-02T00:00:00Z",
      },
      {
        id: "cccccccc-cccc-cccc-cccc-cccccccccccc",
        ocid: "ocds-b",
        agency_id: "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
        title: "Clinic package B",
        method: "selective",
        value_amount: 250_000_00,
        currency: "NGN",
        bidding_opens_at: null,
        bidding_closes_at: null,
        state_code: "OS",
        lga: "Osogbo",
        fiscal_year: 2025,
        ocp_retrieved_on: null,
        portal_status: null,
        publication_date: null,
        portal_class: null,
        created_at: "2026-01-01T00:00:00Z",
        updated_at: "2026-01-03T00:00:00Z",
      },
    ];
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(async (input: RequestInfo) => {
        const url = String(input);
        if (url.includes("/v1/facets")) {
          return { ok: true, json: async () => ({ states: [], years: [], lgas: [] }) };
        }
        if (url.includes("/v1/tenders")) {
          return {
            ok: true,
            json: async () => ({ items: tenders, limit: 50, offset: 0, count: 2, total: 2 }),
          };
        }
        return {
          ok: true,
          json: async () => ({ items: [], limit: 50, offset: 0, count: 0, total: 0 }),
        };
      }),
    );

    try {
      render(<App />);
      clickNav("Explore");
      await screen.findByRole("heading", { name: "Follow a trail" });
      fireEvent.click(screen.getByRole("tab", { name: "Contracts" }));
      expect(await screen.findByText("Road package A")).toBeTruthy();

      const compare = screen.getByLabelText("Compare selection");
      const table = screen.getByRole("table");
      expect(
        compare.compareDocumentPosition(table) & Node.DOCUMENT_POSITION_FOLLOWING,
      ).toBeTruthy();
      expect(within(compare).getByText(/check two rows/i)).toBeTruthy();

      fireEvent.click(screen.getByRole("checkbox", { name: /compare road package a/i }));
      expect(within(compare).getByText(/one row selected/i)).toBeTruthy();

      fireEvent.click(screen.getByRole("checkbox", { name: /compare clinic package b/i }));
      expect(within(compare).getByText("Road package A")).toBeTruthy();
      expect(within(compare).getByText("Clinic package B")).toBeTruthy();
      expect(within(compare).getByText(/Place: EK · Ado/i)).toBeTruthy();
      expect(within(compare).getByText(/Place: OS · Osogbo/i)).toBeTruthy();
      expect(within(compare).getByText(/Year: 2024/i)).toBeTruthy();
      expect(within(compare).getByText(/Year: 2025/i)).toBeTruthy();
      expect(scrollIntoView).toHaveBeenCalled();

      fireEvent.click(within(compare).getByRole("button", { name: /clear selection/i }));
      expect(within(compare).getByText(/check two rows/i)).toBeTruthy();
    } finally {
      Object.defineProperty(Element.prototype, "scrollIntoView", {
        configurable: true,
        writable: true,
        value: previousScrollIntoView,
      });
    }
  });

  it("shows portal Class / Asset / Employees on company detail cards", async () => {
    stubMatchMedia(false);
    stubObservers();
    const companyId = "22222222-2222-2222-2222-222222222222";
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(async (input: RequestInfo) => {
        const url = String(input);
        if (url.includes("/v1/facets")) {
          return { ok: true, json: async () => ({ states: [], years: [], lgas: [] }) };
        }
        if (url.includes(`/v1/parties/${companyId}/provenance`)) {
          return {
            ok: true,
            json: async () => ({
              subject_type: "party",
              subject_id: companyId,
              edge_count: 0,
              status: "missing",
              documents: [],
              edges: [],
            }),
          };
        }
        if (url.includes(`/v1/parties/${companyId}`)) {
          return {
            ok: true,
            json: async () => ({
              id: companyId,
              party_type: "company",
              canonical_name: "Vendor B",
              aliases: ["VB"],
              merged_into_id: null,
              portal_class: "LIMITED LIABILITY COMPANY (LIMITED BY SHARES)",
              portal_asset_range: "₦5,000,001 to ₦10,000,000",
              portal_employee_count: "8",
              created_at: "2026-01-01T00:00:00Z",
              updated_at: "2026-01-03T00:00:00Z",
            }),
          };
        }
        if (url.includes("/v1/parties")) {
          return {
            ok: true,
            json: async () => ({
              items: [
                {
                  id: companyId,
                  party_type: "company",
                  canonical_name: "Vendor B",
                  aliases: ["VB"],
                  merged_into_id: null,
                  portal_class: "LIMITED LIABILITY COMPANY (LIMITED BY SHARES)",
                  portal_asset_range: "₦5,000,001 to ₦10,000,000",
                  portal_employee_count: "8",
                  created_at: "2026-01-01T00:00:00Z",
                  updated_at: "2026-01-03T00:00:00Z",
                },
              ],
              limit: 50,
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

    render(<App />);
    clickNav("Explore");
    expect(await screen.findByText("Vendor B")).toBeTruthy();
    expect(screen.queryByLabelText("Row detail")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Vendor B" }));
    expect(await screen.findByRole("heading", { name: "Vendor B" })).toBeTruthy();
    expect(screen.getByText("Portal class")).toBeTruthy();
    expect(screen.getByText("LIMITED LIABILITY COMPANY (LIMITED BY SHARES)")).toBeTruthy();
    expect(screen.getByText("Portal asset range")).toBeTruthy();
    expect(screen.getByText("₦5,000,001 to ₦10,000,000")).toBeTruthy();
    expect(screen.getByText("Portal employees")).toBeTruthy();
    expect(screen.getByText("8")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Browse sources" }).getAttribute("href")).toBe(
      "/sources",
    );
    expect(screen.queryByText("Source registry")).toBeNull();
    expect(window.location.pathname).toBe(`/explore/parties/${companyId}`);
  });

  it("shows agency name, OCID, and empty journey slots on tender detail", async () => {
    stubMatchMedia(false);
    stubObservers();
    const agencyId = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb";
    const tender = {
      id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
      ocid: "ocds-ekiti-road-1",
      agency_id: agencyId,
      title: "Ekiti road works",
      method: "open",
      value_amount: 1_000_000,
      currency: "NGN",
      bidding_opens_at: null,
      bidding_closes_at: null,
      state_code: "EK",
      lga: "Ado",
      fiscal_year: 2024,
      ocp_retrieved_on: null,
      portal_status: "Valid",
      publication_date: "2024-06-01",
      portal_class: "LIMITED LIABILITY COMPANY (LIMITED BY SHARES)",
      created_at: "2026-01-01T00:00:00Z",
      updated_at: "2026-01-01T00:00:00Z",
    };
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(async (input: RequestInfo) => {
        const url = String(input);
        if (url.includes("/v1/facets")) {
          return { ok: true, json: async () => ({ states: [], years: [], lgas: [] }) };
        }
        if (url.includes("/journey")) {
          return { ok: false, status: 404 };
        }
        if (url.includes(`/v1/parties/${agencyId}`)) {
          return {
            ok: true,
            json: async () => ({
              id: agencyId,
              party_type: "agency",
              canonical_name: "Ekiti State Ministry of Works",
              aliases: [],
              roles: ["buyer"],
              merged_into_id: null,
              portal_class: null,
              portal_asset_range: null,
              portal_employee_count: null,
              created_at: "2026-01-01T00:00:00Z",
              updated_at: "2026-01-01T00:00:00Z",
            }),
          };
        }
        if (url.includes("/v1/awards")) {
          return { ok: false, status: 404 };
        }
        if (
          url.includes(`/v1/tenders/${tender.id}`) &&
          !url.includes("/provenance") &&
          !url.includes("/journey")
        ) {
          return { ok: true, json: async () => tender };
        }
        if (url.includes(`/v1/tenders/${tender.id}/provenance`)) {
          return {
            ok: true,
            json: async () => ({
              subject_type: "tender",
              subject_id: tender.id,
              edge_count: 0,
              status: "missing",
              documents: [],
              edges: [],
            }),
          };
        }
        if (url.includes("/v1/tenders")) {
          return {
            ok: true,
            json: async () => ({ items: [tender], limit: 50, offset: 0, count: 1, total: 1 }),
          };
        }
        return {
          ok: true,
          json: async () => ({ items: [], limit: 50, offset: 0, count: 0, total: 0 }),
        };
      }),
    );

    render(<App />);
    clickNav("Explore");
    await screen.findByRole("heading", { name: "Follow a trail" });
    fireEvent.click(screen.getByRole("tab", { name: "Contracts" }));
    expect(await screen.findByText("Ekiti road works")).toBeTruthy();
    expect(screen.queryByLabelText("Row detail")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Ekiti road works" }));

    expect(await screen.findByRole("heading", { name: "Ekiti road works" })).toBeTruthy();
    expect(await screen.findByText("Ekiti State Ministry of Works")).toBeTruthy();
    expect(screen.getByText("ocds-ekiti-road-1")).toBeTruthy();
    expect(screen.getByText("Agency")).toBeTruthy();
    expect(screen.getByText("OCID")).toBeTruthy();
    expect(screen.getByText("Bidding window")).toBeTruthy();
    expect(screen.getByText("Portal status")).toBeTruthy();
    expect(screen.getByText("Publication date")).toBeTruthy();
    expect(screen.getByText("Portal class")).toBeTruthy();
    // Portal listing fields come from the tender DTO even when journey fails.
    expect(await screen.findByText("Valid")).toBeTruthy();
    expect(screen.getByText("2024-06-01")).toBeTruthy();
    expect(screen.getByText("LIMITED LIABILITY COMPANY (LIMITED BY SHARES)")).toBeTruthy();
    // Awards/contract/Status APIs absent → unavailable; portal fields stay separate.
    expect(screen.getAllByText("Not available yet").length).toBeGreaterThanOrEqual(3);
    expect(screen.getByText("Not in this archive yet")).toBeTruthy();
    expect(await screen.findByText("Provenance missing")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Community sightings" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Browse sources" }).getAttribute("href")).toBe(
      "/sources",
    );
    expect(screen.queryByText("Source registry")).toBeNull();
    expect(window.location.pathname).toBe(`/explore/tenders/${tender.id}`);
  });

  it("lists sources and drills into detail", async () => {
    stubMatchMedia(false);
    stubObservers();
    const source = {
      id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
      name: "Open Treasury demo",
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
    };
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(async (input: RequestInfo) => {
        const url = String(input);
        if (url.includes("/v1/facets")) {
          return {
            ok: true,
            json: async () => ({ states: [], years: [], lgas: [] }),
          };
        }
        if (url.includes("/v1/sources/") && !url.endsWith("/v1/sources")) {
          return { ok: true, json: async () => source };
        }
        if (url.includes("/v1/sources")) {
          return {
            ok: true,
            json: async () => ({ items: [source], limit: 50, offset: 0, count: 1, total: 1 }),
          };
        }
        return {
          ok: true,
          json: async () => ({ items: [], limit: 50, offset: 0, count: 0, total: 0 }),
        };
      }),
    );

    render(<App />);
    clickNav("Sources");
    expect(await screen.findByRole("heading", { name: "Sources" })).toBeTruthy();
    expect(await screen.findByRole("button", { name: "Page 1" })).toBeTruthy();
    expect(screen.getByText("Page 1 of 1")).toBeTruthy();
    fireEvent.click(screen.getByRole("link", { name: /open treasury demo/i }));
    expect(await screen.findByRole("heading", { name: "Open Treasury demo" })).toBeTruthy();
    expect(screen.getByText("https://example.test/treasury")).toBeTruthy();
  });

  it("lists published stories and does not fall back to sample narratives", async () => {
    stubMatchMedia(false);
    stubObservers();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((input: RequestInfo) => {
        const url = String(input);
        if (url.includes("/v1/stories/by-slug/")) {
          return Promise.resolve({
            ok: true,
            json: async () => ({
              id: "11111111-1111-1111-1111-111111111111",
              slug: "nelfund-student-loan",
              title: "NELFUND dismisses political influence claims in student loan approvals",
              lede: "Punch reports NELFUND’s statement on student loan approvals.",
              demo: false,
              category: "loan",
              published_at: "2026-12-12T07:32:41Z",
              steps: [
                {
                  id: "source",
                  headline:
                    "NELFUND dismisses political influence claims in student loan approvals",
                  body: "Punch reports NELFUND’s statement on student loan approvals.",
                  visual: { kind: "placeholder", title: "Source enhancer", detail: "loan" },
                  citations: [
                    {
                      id: "fa3627f8-b933-4e6d-a2ae-1f55be66716b",
                      label: "Punch",
                      href: "https://punchng.com/nelfund-dismisses-political-influence-claims-in-student-loan-approvals/",
                    },
                  ],
                },
              ],
              next: { label: "Explore the ledger", to: "/explore" },
            }),
          });
        }
        if (url.includes("/v1/stories")) {
          return Promise.resolve({
            ok: true,
            json: async () => ({
              items: [
                {
                  id: "11111111-1111-1111-1111-111111111111",
                  slug: "nelfund-student-loan",
                  title: "NELFUND dismisses political influence claims in student loan approvals",
                  lede: "Punch reports NELFUND’s statement on student loan approvals.",
                  demo: false,
                  category: "loan",
                  published_at: "2026-12-12T07:32:41Z",
                  steps: [],
                  next: { label: "Explore the ledger", to: "/explore" },
                },
              ],
              limit: 50,
              offset: 0,
              count: 1,
              total: 1,
            }),
          });
        }
        return Promise.resolve({
          ok: true,
          json: async () => ({ items: [], limit: 50, offset: 0, count: 0, total: 0 }),
        });
      }),
    );

    render(<App />);
    clickNav("Stories");
    expect(await screen.findByRole("heading", { name: "Stories" })).toBeTruthy();
    expect(
      await screen.findByText(
        "NELFUND dismisses political influence claims in student loan approvals",
      ),
    ).toBeTruthy();
    expect(screen.getByText("Loan")).toBeTruthy();
    expect(screen.queryByText(/demo narrative/i)).toBeNull();
    expect(screen.queryByText("Follow the ledger")).toBeNull();

    fireEvent.click(
      screen.getByRole("link", {
        name: /nelfund dismisses political influence claims in student loan approvals/i,
      }),
    );
    expect(
      await screen.findAllByRole("heading", {
        name: "NELFUND dismisses political influence claims in student loan approvals",
      }),
    ).not.toHaveLength(0);
    expect(screen.queryByText(/not a published claim/i)).toBeNull();
    expect(screen.getByRole("link", { name: "Punch" })).toBeTruthy();
  });

  it("shows a civic empty state when no stories are published", async () => {
    stubMatchMedia(false);
    stubObservers();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((input: RequestInfo) => {
        const url = String(input);
        if (url.includes("/v1/stories")) {
          return Promise.resolve({
            ok: true,
            json: async () => ({ items: [], limit: 50, offset: 0, count: 0, total: 0 }),
          });
        }
        return Promise.resolve({
          ok: true,
          json: async () => ({ items: [], limit: 50, offset: 0, count: 0, total: 0 }),
        });
      }),
    );

    render(<App />);
    clickNav("Stories");
    expect(await screen.findByRole("heading", { name: "Stories" })).toBeTruthy();
    expect(await screen.findByText(/no published stories yet/i)).toBeTruthy();
    expect(screen.queryByText("Follow the ledger")).toBeNull();
    expect(screen.queryByText(/demo/i)).toBeNull();
  });

  it("shows not-found for unknown story slugs", async () => {
    stubMatchMedia(false);
    stubObservers();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false, status: 404 }));
    window.history.pushState({}, "", "/stories/does-not-exist");

    render(<App />);
    expect(await screen.findByRole("heading", { name: "Story not found" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Back to stories" })).toBeTruthy();
  });

  it("shows a load error when a story request fails for a reason other than 404", async () => {
    stubMatchMedia(false);
    stubObservers();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false, status: 503 }));
    window.history.pushState({}, "", "/stories/nelfund-student-loan");

    render(<App />);
    expect(await screen.findByRole("heading", { name: "Story unavailable" })).toBeTruthy();
    expect(screen.getByText(/server error/i)).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Story not found" })).toBeNull();
  });

  it("opens the demo graph page from nav", async () => {
    stubMatchMedia(false);
    stubObservers();
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
    render(<App />);
    clickNav("Graph");
    expect(await screen.findByRole("heading", { name: "Who connects to whom" })).toBeTruthy();
    expect(await screen.findByText(/labelled sample/i)).toBeTruthy();
    expect(screen.getByText("Guided sample")).toBeTruthy();
    expect(screen.getByTestId("graph-canvas")).toBeTruthy();
    expect(screen.getByPlaceholderText(/search people, orgs, contracts/i)).toBeTruthy();
    expect(screen.getByRole("button", { name: "People & orgs" })).toBeTruthy();
  });

  it("keeps a live empty graph empty instead of swapping in the sample", async () => {
    stubMatchMedia(false);
    stubObservers();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(async (input: RequestInfo) => {
        const url = String(input);
        if (url.includes("/v1/graph/subgraph")) {
          return {
            ok: true,
            json: async () => ({
              id: "empty-live",
              title: "Empty finance graph",
              demo: false,
              available: true,
              nodes: [],
              links: [],
            }),
          };
        }
        return { ok: false, status: 404, json: async () => ({}) };
      }),
    );
    render(<App />);
    clickNav("Graph");
    expect(await screen.findByRole("heading", { name: "Who connects to whom" })).toBeTruthy();
    expect(await screen.findByText(/no stored connections match these filters/i)).toBeTruthy();
    expect(screen.queryByText("Guided sample")).toBeNull();
    expect(screen.queryByText(/projection has no geo props/i)).toBeNull();
    expect(screen.queryByText(/memgraph/i)).toBeNull();
    expect(screen.getByTestId("graph-canvas")).toBeTruthy();
  });

  it("uses live graph when the API returns nodes", async () => {
    stubMatchMedia(false);
    stubObservers();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(async (input: RequestInfo) => {
        const url = String(input);
        if (url.includes("/v1/graph/subgraph")) {
          return {
            ok: true,
            json: async () => ({
              id: "live-sample",
              title: "Live finance graph",
              demo: false,
              available: true,
              nodes: [
                {
                  id: "a1",
                  labels: ["Agency", "FinanceParty"],
                  name: "Live Agency",
                  kind: "party",
                },
              ],
              links: [],
            }),
          };
        }
        return { ok: false, status: 404, json: async () => ({}) };
      }),
    );
    render(<App />);
    clickNav("Graph");
    expect(await screen.findByRole("heading", { name: "Who connects to whom" })).toBeTruthy();
    expect(await screen.findByText(/live network of agencies/i)).toBeTruthy();
    expect(screen.getByText("Live")).toBeTruthy();
    expect(screen.getByTestId("graph-canvas")).toBeTruthy();
    const starter = screen.getByLabelText("Start from");
    expect((starter as HTMLSelectElement).value).toBe("live");
    fireEvent.change(starter, { target: { value: "sample" } });
    expect(
      await screen.findByText(/showing a labelled sample\. these are not published claims/i),
    ).toBeTruthy();
    expect(screen.queryByText(/live network has no connections yet/i)).toBeNull();
  });

  it("shows unavailable provenance for sample and live contract seeds", async () => {
    stubMatchMedia(false);
    stubObservers();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(async (input: RequestInfo) => {
        const url = String(input);
        if (url.includes("/v1/graph/subgraph")) {
          return {
            ok: true,
            json: async () => ({
              id: "live-with-contract",
              title: "Live finance graph",
              demo: false,
              available: true,
              nodes: [
                {
                  id: "c-live",
                  labels: ["Contract"],
                  name: "Live signed deal",
                  kind: "contract",
                },
              ],
              links: [],
            }),
          };
        }
        return { ok: false, status: 404, json: async () => ({}) };
      }),
    );

    render(<App />);
    clickNav("Graph");
    expect(await screen.findByRole("heading", { name: "Who connects to whom" })).toBeTruthy();
    expect(await screen.findByText(/live network of agencies/i)).toBeTruthy();

    fireEvent.click(await screen.findByRole("button", { name: /Live signed deal/i }));
    expect(await screen.findByText("Signed contract record")).toBeTruthy();
    expect(screen.getByText("Provenance not available yet")).toBeTruthy();
    expect(screen.queryByText("Provenance missing")).toBeNull();

    fireEvent.change(screen.getByLabelText("Start from"), { target: { value: "sample" } });
    expect(
      await screen.findByText(/showing a labelled sample\. these are not published claims/i),
    ).toBeTruthy();
    fireEvent.change(screen.getByPlaceholderText(/search people, orgs, contracts/i), {
      target: { value: "Sample contract" },
    });
    fireEvent.click(await screen.findByRole("button", { name: /Sample contract/i }));
    expect(await screen.findByText(/Sample contract · illustrative \(sample\)/)).toBeTruthy();
    expect(screen.getByText("Provenance not available yet")).toBeTruthy();
    expect(screen.queryByText("Provenance missing")).toBeNull();
  });

  it("opens the demo map page from nav", async () => {
    stubMatchMedia(false);
    stubObservers();
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
    render(<App />);
    clickNav("Map");
    expect(await screen.findByRole("heading", { name: "Where the money lands" })).toBeTruthy();
    expect(await screen.findByText(/guided sample map/i)).toBeTruthy();
    expect(screen.getByText("Guided sample")).toBeTruthy();
    expect(screen.getByTestId("nigeria-map")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Contract value" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Open questions" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: /top /i })).toBeTruthy();
  });

  it("focuses the map from the state facet URL", async () => {
    stubMatchMedia(false);
    stubObservers();
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
    window.history.pushState({}, "", "/map?state=BY");
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Where the money lands" })).toBeTruthy();
    expect(await screen.findByText(/guided sample map/i)).toBeTruthy();
    // Selection syncs in an effect after demo rows load — wait rather than race.
    await waitFor(() => {
      const canvas = screen.getByTestId("nigeria-map");
      expect(canvas.getAttribute("data-focus-id")).toBe("BY");
      expect(canvas.getAttribute("data-selected-id")).toBe("BY");
    });
    expect(screen.getByDisplayValue("Bayelsa")).toBeTruthy();
  });

  it("keeps LIVE when only the active metric is zero", async () => {
    stubMatchMedia(false);
    stubObservers();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(async (input: RequestInfo) => {
        const url = String(input);
        if (url.includes("/v1/map/states")) {
          return {
            ok: true,
            json: async () => ({
              items: [
                {
                  id: "LA",
                  name: "Lagos",
                  lat: 6.5,
                  lng: 3.3,
                  contract_volume: 100000,
                  tender_count: 2,
                  open_flag_count: 0,
                  anomaly_density: 0,
                  ocp_archive_tender_count: 0,
                  ocp_retrieved_on_min: null,
                  ocp_retrieved_on_max: null,
                },
              ],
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
    render(<App />);
    clickNav("Map");
    expect(await screen.findByText(/live map/i)).toBeTruthy();
    expect(screen.getByText("Live")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Open questions" }));
    expect(await screen.findByText(/no open questions recorded yet/i)).toBeTruthy();
    expect(screen.getByText("Live")).toBeTruthy();
    expect(screen.queryByText(/waiting on ingest/i)).toBeNull();
    expect(screen.getByTestId("nigeria-map").getAttribute("data-coverage-mode")).toBe("false");
  });

  it("does not show LIVE for all-zero map metrics", async () => {
    stubMatchMedia(false);
    stubObservers();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(async (input: RequestInfo) => {
        const url = String(input);
        if (url.includes("/v1/facets")) {
          return {
            ok: true,
            json: async () => ({ states: [], years: [], lgas: [] }),
          };
        }
        if (url.includes("/v1/map/states")) {
          return {
            ok: true,
            json: async () => ({
              items: [
                {
                  id: "LA",
                  name: "Lagos",
                  lat: 6.5,
                  lng: 3.3,
                  contract_volume: 0,
                  tender_count: 0,
                  open_flag_count: 0,
                  anomaly_density: 0,
                  ocp_archive_tender_count: 0,
                  ocp_retrieved_on_min: null,
                  ocp_retrieved_on_max: null,
                },
                {
                  id: "FC",
                  name: "FCT",
                  lat: 9.0,
                  lng: 7.4,
                  contract_volume: 0,
                  tender_count: 0,
                  open_flag_count: 0,
                  anomaly_density: 0,
                  ocp_archive_tender_count: 0,
                  ocp_retrieved_on_min: null,
                  ocp_retrieved_on_max: null,
                },
              ],
              limit: 2,
              offset: 0,
              count: 2,
              total: 2,
            }),
          };
        }
        if (url.includes("/v1/sources")) {
          return {
            ok: true,
            json: async () => ({
              items: [
                {
                  id: "src-1",
                  name: "Lagos PPA",
                  url: "https://example.test",
                  jurisdiction: "state",
                  region: "Lagos",
                  category: "procurement",
                  format: "html",
                  fetch_method: "http",
                  status: "approved",
                  health_status: "ok",
                  expected_cadence: null,
                  created_at: "2026-01-01T00:00:00Z",
                  updated_at: "2026-01-01T00:00:00Z",
                },
              ],
              limit: 100,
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
    render(<App />);
    clickNav("Map");
    expect(await screen.findByRole("heading", { name: "Where the money lands" })).toBeTruthy();
    expect(await screen.findByText(/waiting on ingest/i)).toBeTruthy();
    expect(screen.queryByText(/^Live$/)).toBeNull();
    expect(screen.getByRole("heading", { name: /^coverage$/i })).toBeTruthy();
    expect(screen.queryByRole("heading", { name: /top /i })).toBeNull();
    expect(screen.getByTestId("nigeria-map").getAttribute("data-coverage-mode")).toBe("true");
  });

  it("uses live map aggregates when the API responds with values", async () => {
    stubMatchMedia(false);
    stubObservers();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(async (input: RequestInfo) => {
        const url = String(input);
        if (url.includes("/v1/facets")) {
          return {
            ok: true,
            json: async () => ({ states: [], years: [2025, 2026], lgas: [] }),
          };
        }
        if (url.includes("/v1/map/states")) {
          return {
            ok: true,
            json: async () => ({
              items: [
                {
                  id: "LA",
                  name: "Lagos",
                  lat: 6.5,
                  lng: 3.3,
                  contract_volume: 100000,
                  tender_count: 2,
                  open_flag_count: 1,
                  anomaly_density: 0.5,
                  ocp_archive_tender_count: 0,
                  ocp_retrieved_on_min: null,
                  ocp_retrieved_on_max: null,
                },
              ],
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
    window.history.pushState({}, "", "/map?year=2026");
    render(<App />);
    expect(await screen.findByText(/live map/i)).toBeTruthy();
    expect(screen.getByText("Live")).toBeTruthy();
    expect(screen.getByText(/fiscal year 2026/i)).toBeTruthy();
    expect(screen.getByDisplayValue("2026")).toBeTruthy();
    expect(screen.getByTestId("nigeria-map").getAttribute("data-focus-id")).toBe("");
    expect(screen.getByTestId("nigeria-map").getAttribute("data-coverage-mode")).toBe("false");
  });
});
