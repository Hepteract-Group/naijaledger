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

const tenderId = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa";
const tenderB = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb";
const awardId = "cccccccc-cccc-cccc-cccc-cccccccccccc";
const awardB = "dddddddd-dddd-dddd-dddd-dddddddddddd";
const agencyId = "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee";
const partyId = "11111111-1111-1111-1111-111111111111";
const flagId = "22222222-2222-2222-2222-222222222222";
const paymentId = "33333333-3333-3333-3333-333333333333";
const lineId = "44444444-4444-4444-4444-444444444444";
const sightingId = "55555555-5555-5555-5555-555555555555";

const tender = {
  id: tenderId,
  ocid: "ocds-ekiti-1",
  agency_id: agencyId,
  title: "Land clearing package",
  method: "open",
  value_amount: 375_000_000_00,
  currency: "NGN",
  bidding_opens_at: null,
  bidding_closes_at: null,
  state_code: "EK",
  lga: "Ado",
  fiscal_year: 2026,
  ocp_retrieved_on: null,
  portal_status: null,
  publication_date: null,
  portal_class: null,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

function party(id: string, name: string, type = "agency") {
  return {
    id,
    party_type: type,
    canonical_name: name,
    aliases: [],
    roles: [],
    merged_into_id: null,
    portal_class: null,
    portal_asset_range: null,
    portal_employee_count: null,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
  };
}

function jsonOk(body: unknown) {
  return { ok: true, json: async () => body };
}

function stubRecordApi(options?: {
  sightings?: "empty" | "fail" | "photos";
  journeyFail?: boolean;
}): void {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockImplementation(async (input: RequestInfo) => {
      const url = String(input);
      if (url.includes("/v1/facets")) {
        return jsonOk({ states: ["EK"], years: [2026], lgas: ["Ado"] });
      }
      if (url.includes(`/v1/tenders/${tenderB}/journey`)) {
        return jsonOk({
          tender: { ...tender, id: tenderB, title: "Second page contract" },
          agency: { id: agencyId, canonical_name: "MAFS", party_type: "agency", roles: ["buyer"] },
          awards: [],
          contracts: [],
          payments: [],
          provenance: {
            subject_type: "tender",
            subject_id: tenderB,
            edge_count: 0,
            status: "missing",
            documents: [],
            edges: [],
          },
        });
      }
      if (options?.journeyFail && (url.includes("/journey") || url.includes("/v1/awards"))) {
        return { ok: false, status: 500 };
      }
      if (url.includes(`/v1/tenders/${tenderId}/journey`)) {
        return jsonOk({
          tender,
          agency: { id: agencyId, canonical_name: "MAFS", party_type: "agency", roles: ["buyer"] },
          awards: [
            {
              id: awardId,
              awarded_at: "2026-12-03",
              value_amount: 375_000_000_00,
              currency: "NGN",
              place_address: "Ado-Ekiti",
              supplier: {
                id: "66666666-6666-6666-6666-666666666666",
                canonical_name: "ONALAR FARMS",
                party_type: "company",
                roles: ["supplier"],
              },
            },
          ],
          contracts: [],
          payments: [],
          provenance: {
            subject_type: "tender",
            subject_id: tenderId,
            edge_count: 0,
            status: "missing",
            documents: [],
            edges: [],
          },
        });
      }
      if (url.includes(`/v1/tenders/${tenderId}/provenance`)) {
        return jsonOk({
          subject_type: "tender",
          subject_id: tenderId,
          edge_count: 0,
          status: "missing",
          documents: [],
          edges: [],
        });
      }
      if (
        url.includes(`/v1/tenders/${tenderId}`) &&
        !url.includes("/journey") &&
        !url.includes("/provenance")
      ) {
        return jsonOk(tender);
      }
      if (url.includes(`/v1/tenders/${tenderB}`)) {
        return jsonOk({ ...tender, id: tenderB, title: "Second page contract" });
      }
      if (url.includes("/v1/tenders/") && !url.includes("/v1/tenders?")) {
        return { ok: false, status: 404 };
      }
      if (url.includes("/v1/tenders")) {
        const parsed = new URL(url, "http://local.test");
        const offset = Number(parsed.searchParams.get("offset") ?? "0");
        const items =
          offset > 0
            ? [{ ...tender, id: tenderB, title: "Second page contract" }]
            : [
                tender,
                { ...tender, id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaab", title: "Other EK" },
              ];
        return jsonOk({
          items,
          limit: 50,
          offset,
          count: items.length,
          total: 51,
        });
      }
      if (
        url.includes(`/v1/awards/${awardId}/site-evidence`) ||
        url.includes(`/v1/awards/${awardB}/site-evidence`)
      ) {
        if (options?.sightings === "fail") {
          return { ok: false, status: 500 };
        }
        if (options?.sightings === "photos" && url.includes(awardId)) {
          return jsonOk([
            {
              id: sightingId,
              award_id: awardId,
              document_id: "77777777-7777-7777-7777-777777777777",
              caption: "Cleared strip",
              capture_lat: 7.62,
              capture_lng: 5.22,
              capture_at: "2026-12-03T10:00:00Z",
              created_at: "2026-12-03T11:00:00Z",
            },
          ]);
        }
        return jsonOk([]);
      }
      if (url.includes("/v1/awards")) {
        return jsonOk({ items: [], limit: 50, offset: 0, count: 0, total: 0 });
      }
      if (url.includes(`/v1/parties/${partyId}/provenance`)) {
        return jsonOk({
          subject_type: "party",
          subject_id: partyId,
          edge_count: 0,
          status: "missing",
          documents: [],
          edges: [],
        });
      }
      if (url.includes(`/v1/parties/${partyId}`)) {
        return jsonOk(party(partyId, "Ministry A"));
      }
      if (url.includes(`/v1/parties/${agencyId}`)) {
        return jsonOk(party(agencyId, "MAFS"));
      }
      if (url.includes("/v1/parties/") && !url.includes("/v1/parties?")) {
        return { ok: false, status: 404 };
      }
      if (url.includes("/v1/parties")) {
        return jsonOk({
          items: [
            party(partyId, "Ministry A"),
            party("11111111-1111-1111-1111-111111111112", "Vendor B", "company"),
          ],
          limit: 50,
          offset: 0,
          count: 2,
          total: 2,
        });
      }
      if (url.includes(`/v1/flags/${flagId}`)) {
        return jsonOk({
          id: flagId,
          subject_type: "tender",
          subject_id: tenderId,
          rule: "single_bidder",
          severity: "high",
          evidence: {},
          status: "open",
          created_at: "2026-01-01T00:00:00Z",
          updated_at: "2026-01-01T00:00:00Z",
        });
      }
      if (url.includes("/v1/flags/") && !url.includes("/v1/flags?")) {
        return { ok: false, status: 404 };
      }
      if (url.includes("/v1/flags")) {
        return jsonOk({
          items: [
            {
              id: flagId,
              subject_type: "tender",
              subject_id: tenderId,
              rule: "single_bidder",
              severity: "high",
              evidence: {},
              status: "open",
              created_at: "2026-01-01T00:00:00Z",
              updated_at: "2026-01-01T00:00:00Z",
            },
          ],
          limit: 50,
          offset: 0,
          count: 1,
          total: 1,
        });
      }
      if (url.includes(`/v1/payments/${paymentId}/provenance`)) {
        return jsonOk({
          subject_type: "payment",
          subject_id: paymentId,
          edge_count: 0,
          status: "missing",
          documents: [],
          edges: [],
        });
      }
      if (url.includes(`/v1/payments/${paymentId}`)) {
        return jsonOk({
          id: paymentId,
          contract_id: null,
          agency_id: agencyId,
          beneficiary_id: null,
          amount: 100_00,
          currency: "NGN",
          paid_at: "2026-06-19T00:00:00Z",
          purpose: "Office cleaning",
          source_ref: "govspend:1",
          created_at: "2026-12-11T00:00:00Z",
          updated_at: "2026-12-11T00:00:00Z",
        });
      }
      if (url.includes("/v1/payments/filter-options")) {
        return jsonOk({ agencies: [], beneficiaries: [], source_prefixes: [] });
      }
      if (url.includes("/v1/payments")) {
        return jsonOk({
          items: [
            {
              id: paymentId,
              contract_id: null,
              agency_id: agencyId,
              beneficiary_id: null,
              amount: 100_00,
              currency: "NGN",
              paid_at: "2026-06-19T00:00:00Z",
              purpose: "Office cleaning",
              source_ref: "govspend:1",
              created_at: "2026-12-11T00:00:00Z",
              updated_at: "2026-12-11T00:00:00Z",
            },
          ],
          limit: 50,
          offset: 0,
          count: 1,
          total: 1,
        });
      }
      if (url.includes(`/v1/budget-lines/${lineId}/provenance`)) {
        return jsonOk({
          subject_type: "budget_line",
          subject_id: lineId,
          edge_count: 0,
          status: "missing",
          documents: [],
          edges: [],
        });
      }
      if (url.includes(`/v1/budget-lines/${lineId}`)) {
        return jsonOk({
          id: lineId,
          fiscal_year: 2026,
          agency_id: agencyId,
          agency_name: "Sports Commission",
          code: "0513001001",
          description: null,
          allocated_amount: 100_00,
          revised_amount: null,
          released_amount: null,
          utilised_amount: null,
          currency: "NGN",
          jurisdiction: "federal",
          region: null,
          source_id: null,
          source_name: null,
          created_at: "2026-12-12T00:00:00Z",
          updated_at: "2026-12-12T00:00:00Z",
        });
      }
      if (url.includes("/v1/budget-lines")) {
        return jsonOk({
          items: [
            {
              id: lineId,
              fiscal_year: 2026,
              agency_id: agencyId,
              agency_name: "Sports Commission",
              code: "0513001001",
              description: null,
              allocated_amount: 100_00,
              revised_amount: null,
              released_amount: null,
              utilised_amount: null,
              currency: "NGN",
              jurisdiction: "federal",
              region: null,
              source_id: null,
              source_name: null,
              created_at: "2026-12-12T00:00:00Z",
              updated_at: "2026-12-12T00:00:00Z",
            },
          ],
          limit: 50,
          offset: 0,
          count: 1,
          total: 1,
        });
      }
      return jsonOk({ items: [], limit: 50, offset: 0, count: 0, total: 0 });
    }),
  );
}

describe("own-page records", () => {
  it("opens each table on its own page and leaves the list without a rail", async () => {
    stubMatchMedia();
    stubRecordApi();
    window.history.pushState({}, "", "/explore?resource=tenders");
    render(<App />);
    expect(await screen.findByRole("button", { name: "Land clearing package" })).toBeTruthy();
    expect(screen.queryByLabelText("Row detail")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Land clearing package" }));
    expect(await screen.findByRole("heading", { name: "Land clearing package" })).toBeTruthy();
    expect(window.location.pathname).toBe(`/explore/tenders/${tenderId}`);
    expect(screen.queryByRole("table")).toBeNull();

    cleanup();
    stubRecordApi();
    window.history.pushState({}, "", "/explore?resource=parties");
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Ministry A" }));
    expect(await screen.findByRole("heading", { name: "Ministry A" })).toBeTruthy();
    expect(window.location.pathname).toBe(`/explore/parties/${partyId}`);

    cleanup();
    stubRecordApi();
    window.history.pushState({}, "", "/explore?resource=flags");
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "single_bidder" }));
    expect(await screen.findByRole("heading", { name: "single_bidder" })).toBeTruthy();
    expect(
      screen.getAllByText("Automated open question — needs human review before any claim.").length,
    ).toBeGreaterThan(0);
    expect(screen.queryByText("Provenance missing")).toBeNull();

    cleanup();
    stubRecordApi();
    window.history.pushState({}, "", "/payments");
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Office cleaning" }));
    expect(await screen.findByRole("heading", { name: "Office cleaning" })).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();

    cleanup();
    stubRecordApi();
    window.history.pushState({}, "", "/budget-lines");
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "0513001001" }));
    expect(await screen.findByRole("heading", { name: "0513001001" })).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("does not open a party record from Type", async () => {
    stubMatchMedia();
    stubRecordApi();
    window.history.pushState({}, "", "/explore?resource=parties");
    render(<App />);
    expect(await screen.findByText("Ministry A")).toBeTruthy();
    fireEvent.click(screen.getByText("agency"));
    expect(window.location.pathname).toBe("/explore");
    expect(screen.getByRole("table")).toBeTruthy();
  });

  it("writes row onto the list, copies the query onto the record, and restores Back", async () => {
    const scrollIntoView = vi.fn();
    HTMLElement.prototype.scrollIntoView = scrollIntoView;
    stubMatchMedia();
    stubRecordApi();
    window.history.pushState(
      {},
      "",
      `/explore?resource=tenders&state=EK&offset=50&compare=${tenderId},${tenderB}`,
    );
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Second page contract" }));
    expect(await screen.findByRole("heading", { name: "Second page contract" })).toBeTruthy();
    expect(window.location.pathname).toBe(`/explore/tenders/${tenderB}`);
    const recordQuery = new URLSearchParams(window.location.search);
    expect(recordQuery.get("state")).toBe("EK");
    expect(recordQuery.get("offset")).toBe("50");
    expect(recordQuery.get("compare")).toBe(`${tenderId},${tenderB}`);
    expect(recordQuery.get("row")).toBe(tenderB);

    fireEvent.click(screen.getByRole("link", { name: "Back to contracts" }));
    expect(await screen.findByRole("heading", { name: "Follow a trail" })).toBeTruthy();
    await waitFor(() => {
      const listQuery = new URLSearchParams(window.location.search);
      expect(listQuery.get("state")).toBe("EK");
      expect(listQuery.get("offset")).toBe("50");
      expect(listQuery.get("compare")).toBe(`${tenderId},${tenderB}`);
      expect(listQuery.get("row")).toBe(tenderB);
    });
    expect(await screen.findByRole("button", { name: "Second page contract" })).toBeTruthy();
    expect(screen.getByRole("checkbox", { name: /compare second page contract/i })).toHaveProperty(
      "checked",
      true,
    );
    expect(document.querySelector(`tr[data-record-row="${tenderB}"].is-active`)).toBeTruthy();
    expect(scrollIntoView).toHaveBeenCalled();
  });

  it("restores the same list state from browser Back", async () => {
    const scrollIntoView = vi.fn();
    HTMLElement.prototype.scrollIntoView = scrollIntoView;
    stubMatchMedia();
    stubRecordApi();
    window.history.pushState(
      {},
      "",
      `/explore?resource=tenders&state=EK&offset=50&compare=${tenderId},${tenderB}`,
    );
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Second page contract" }));
    expect(await screen.findByRole("heading", { name: "Second page contract" })).toBeTruthy();
    window.history.back();
    expect(await screen.findByRole("heading", { name: "Follow a trail" })).toBeTruthy();
    await waitFor(() => {
      const listQuery = new URLSearchParams(window.location.search);
      expect(listQuery.get("state")).toBe("EK");
      expect(listQuery.get("offset")).toBe("50");
      expect(listQuery.get("compare")).toBe(`${tenderId},${tenderB}`);
      expect(listQuery.get("row")).toBe(tenderB);
    });
    expect(await screen.findByRole("button", { name: "Second page contract" })).toBeTruthy();
    expect(screen.getByRole("checkbox", { name: /compare second page contract/i })).toHaveProperty(
      "checked",
      true,
    );
    expect(document.querySelector(`tr[data-record-row="${tenderB}"].is-active`)).toBeTruthy();
    expect(scrollIntoView).toHaveBeenCalled();
  });

  it("keeps compare and row across page changes and clears them when the resource changes", async () => {
    stubMatchMedia();
    stubRecordApi();
    window.history.pushState(
      {},
      "",
      `/explore?resource=tenders&compare=${tenderId}&row=${tenderId}`,
    );
    render(<App />);
    expect(await screen.findByRole("button", { name: "Land clearing package" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Page 2" }));
    await waitFor(() => {
      expect(window.location.search).toContain("offset=50");
      expect(window.location.search).toContain(`compare=${tenderId}`);
      expect(window.location.search).toContain(`row=${tenderId}`);
    });
    fireEvent.click(screen.getByRole("tab", { name: "People & orgs" }));
    await waitFor(() => {
      expect(window.location.search).toContain("resource=parties");
      expect(window.location.search).not.toContain("compare=");
      expect(window.location.search).not.toContain("row=");
    });
  });

  it("clears compare from the URL", async () => {
    stubMatchMedia();
    stubRecordApi();
    window.history.pushState({}, "", `/explore?resource=tenders&compare=${tenderId}`);
    render(<App />);
    expect(await screen.findByRole("button", { name: "Clear selection" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Clear selection" }));
    await waitFor(() => {
      expect(window.location.search).not.toContain("compare=");
    });
  });

  it("sends a shared record URL back to the default list with row only", async () => {
    stubMatchMedia();
    stubRecordApi();
    window.history.pushState({}, "", `/explore/tenders/${tenderId}`);
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Land clearing package" })).toBeTruthy();
    const back = screen.getByRole("link", { name: "Back to contracts" });
    expect(back.getAttribute("href")).toBe(`/explore?resource=tenders&row=${tenderId}`);
  });

  it("shows the not-in-archive sentence for a missing id and keeps Back", async () => {
    stubMatchMedia();
    stubRecordApi();
    window.history.pushState({}, "", "/explore/tenders/not-a-uuid");
    render(<App />);
    expect(
      await screen.findByRole("heading", { name: "This contract is not in the archive." }),
    ).toBeTruthy();
    expect(screen.getByRole("link", { name: "Back to contracts" })).toBeTruthy();

    cleanup();
    stubRecordApi();
    window.history.pushState({}, "", "/explore/parties/not-a-uuid");
    render(<App />);
    expect(
      await screen.findByRole("heading", {
        name: "This person or organisation is not in the archive.",
      }),
    ).toBeTruthy();
    expect(screen.getByRole("link", { name: "Back to people & orgs" })).toBeTruthy();

    cleanup();
    stubRecordApi();
    window.history.pushState({}, "", "/explore/flags/not-a-uuid");
    render(<App />);
    expect(
      await screen.findByRole("heading", { name: "This open question is not in the archive." }),
    ).toBeTruthy();
    expect(screen.getByRole("link", { name: "Back to open questions" })).toBeTruthy();
  });

  it("places empty sightings after Award and before Contract, with no upload control", async () => {
    stubMatchMedia();
    stubRecordApi({ sightings: "empty" });
    window.history.pushState({}, "", `/explore/tenders/${tenderId}`);
    render(<App />);
    const award = await screen.findByRole("heading", { name: "Award" });
    const sightings = await screen.findByRole("heading", { name: "Community sightings" });
    const contract = await screen.findByRole("heading", { name: "Contract" });
    expect(
      award.compareDocumentPosition(sightings) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(
      sightings.compareDocumentPosition(contract) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(await screen.findByText("No community sightings yet.")).toBeTruthy();
    expect(
      screen.getByText("Community photos are soft sightings, not a completion verdict."),
    ).toBeTruthy();
    expect(screen.queryByText(/verified complete/i)).toBeNull();
    expect(screen.queryByLabelText(/upload/i)).toBeNull();
    expect(document.querySelector('input[type="file"]')).toBeNull();
    expect(screen.getByRole("link", { name: "Browse sources" })).toBeTruthy();
    expect(screen.queryByText("Source registry")).toBeNull();
  });

  it("shows Not available yet when the awards read fails, not the empty sentence", async () => {
    stubMatchMedia();
    stubRecordApi({ journeyFail: true });
    window.history.pushState({}, "", `/explore/tenders/${tenderId}`);
    render(<App />);
    const sightings = await screen.findByRole("heading", { name: "Community sightings" });
    const block = sightings.closest("section");
    expect(block).toBeTruthy();
    expect(await within(block as HTMLElement).findByText("Not available yet")).toBeTruthy();
    expect(screen.queryByText("No community sightings yet.")).toBeNull();
  });

  it("shows Not available yet when sightings fail, not the empty sentence", async () => {
    stubMatchMedia();
    stubRecordApi({ sightings: "fail" });
    window.history.pushState({}, "", `/explore/tenders/${tenderId}`);
    render(<App />);
    const sightings = await screen.findByRole("heading", { name: "Community sightings" });
    const block = sightings.closest("section");
    expect(block).toBeTruthy();
    expect(await within(block as HTMLElement).findByText("Not available yet")).toBeTruthy();
    expect(screen.queryByText("No community sightings yet.")).toBeNull();
  });

  it("renders published photos from the sighting photo route", async () => {
    stubMatchMedia();
    stubRecordApi({ sightings: "photos" });
    window.history.pushState({}, "", `/explore/tenders/${tenderId}`);
    render(<App />);
    expect(await screen.findByText("1 community sighting")).toBeTruthy();
    const image = await screen.findByRole("img", { name: "Cleared strip" });
    expect(image.getAttribute("src")).toContain(`/v1/site-evidence/${sightingId}/photo`);
    expect(image.getAttribute("src")).not.toContain("document");
    expect(screen.getAllByText("2026-12-03").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("Ado-Ekiti")).toBeTruthy();
    expect(screen.getByText("7.62, 5.22")).toBeTruthy();
    expect(screen.queryByText(/device_hash/i)).toBeNull();
  });

  it("does not fetch the payments list when a shared payment record opens", async () => {
    stubMatchMedia();
    stubRecordApi();
    window.history.pushState({}, "", `/payments/${paymentId}`);
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Office cleaning" })).toBeTruthy();
    const urls = vi.mocked(fetch).mock.calls.map((call) => String(call[0]));
    expect(urls.some((url) => url.includes("/v1/payments?") || url.endsWith("/v1/payments"))).toBe(
      false,
    );
    expect(screen.getByRole("link", { name: "Browse sources" })).toBeTruthy();
  });
});
