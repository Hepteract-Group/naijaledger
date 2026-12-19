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

const agencyId = "d6fd01cb-67c9-4c9a-a175-a780bb125ddd";
const beneficiaryId = "3db01221-9eb2-4c21-92a7-77aacbf9eb3a";
const paymentId = "075a95fc-48e9-47aa-9216-30e12c801290";

const livePayment = {
  id: paymentId,
  contract_id: null,
  agency_id: agencyId,
  beneficiary_id: beneficiaryId,
  amount: 883_721_000,
  currency: "NGN",
  paid_at: "2026-06-19T00:00:00Z",
  purpose:
    "Being payment iro Provision of Janitorial Cleaning Landscaping gardening and fumigation services at Bayelsa State Office for the month of MAY 2026",
  source_ref: "govspend:1001450332-40",
  created_at: "2026-12-11T23:35:28.272021Z",
  updated_at: "2026-12-11T23:35:28.272021Z",
};

const blankPayment = {
  ...livePayment,
  id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
  beneficiary_id: null,
  paid_at: null,
  purpose: null,
  source_ref: null,
};

function party(id: string, name: string) {
  return {
    id,
    party_type: "agency",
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

function stubPaymentsApi(options?: {
  items?: (typeof livePayment)[];
  laterPageItems?: (typeof livePayment)[];
  listTotal?: number;
  listStatus?: number;
  networkFail?: boolean;
  paymentStatus?: number;
  provenance?: "present" | "missing" | "fail";
  partyLookupFail?: boolean;
}): void {
  const items = options?.items ?? [livePayment];
  vi.stubGlobal(
    "fetch",
    vi.fn().mockImplementation(async (input: RequestInfo) => {
      const url = String(input);
      if (options?.networkFail) {
        throw new TypeError("Failed to fetch");
      }
      if (url.includes("/v1/payments/filter-options")) {
        return {
          ok: true,
          json: async () => ({
            agencies: [
              {
                id: agencyId,
                name: "OFFICE OF THE SPECIAL ADVISER TO THE PRESIDENT ON NIGER DELTA",
              },
              { id: "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbb1", name: "AAA Paying Agency" },
            ],
            beneficiaries: [
              { id: beneficiaryId, name: "JONAI NIGERIA ENTERPRISES LTD" },
              { id: "cccccccc-cccc-cccc-cccc-ccccccccccc1", name: "AAA Recipient Co" },
            ],
            source_prefixes: ["govspend:"],
          }),
        };
      }
      if (url.includes("/v1/payments?") || url.endsWith("/v1/payments")) {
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
      if (url.includes(`/v1/payments/${paymentId}/provenance`)) {
        if (options?.provenance === "fail") {
          return { ok: false, status: 500 };
        }
        if (options?.provenance === "missing") {
          return {
            ok: true,
            json: async () => ({
              subject_type: "payment",
              subject_id: paymentId,
              edge_count: 0,
              status: "missing",
              documents: [],
              edges: [],
            }),
          };
        }
        return {
          ok: true,
          json: async () => ({
            subject_type: "payment",
            subject_id: paymentId,
            edge_count: 1,
            status: "present",
            documents: [
              {
                id: "873836e0-a658-46dd-87fc-4d743ecbdf89",
                sha256: "95ce787369dc61f3dd3b1f55189e433461d656224f8bb416d4686e4746e6974c",
                format: "json",
                source_id: "1712f00e-de6e-4173-9b13-c7ca066d1d00",
                source_name: "BudgIT GovSpend federal payments",
                title: "GovSpend payments page 1",
                archive_available: true,
                source_url: "https://app.govspend.ng/api/payments/?page=1",
                fetched_at: "2026-12-11T23:35:28.272389Z",
              },
            ],
            edges: [
              {
                id: "dfe7f2ee-822b-46cd-8f49-98df26b7d3cb",
                document_id: "873836e0-a658-46dd-87fc-4d743ecbdf89",
                extraction_id: "a54bb55d-85f4-4451-98ca-aead077953b7",
                method: "json",
                derivation: "extracted",
                confidence: 1,
              },
            ],
          }),
        };
      }
      if (url.includes(`/v1/payments/${paymentId}`)) {
        if (options?.paymentStatus) {
          return { ok: false, status: options.paymentStatus };
        }
        return { ok: true, json: async () => livePayment };
      }
      if (url.includes("/v1/payments/not-a-uuid")) {
        return { ok: false, status: 422 };
      }
      if (url.includes("/v1/payments/")) {
        return { ok: false, status: 404 };
      }
      if (
        options?.partyLookupFail &&
        url.includes("/v1/parties/") &&
        !url.includes("/v1/parties?")
      ) {
        return { ok: false, status: 404 };
      }
      if (url.includes(`/v1/parties/${agencyId}`)) {
        return {
          ok: true,
          json: async () =>
            party(agencyId, "OFFICE OF THE SPECIAL ADVISER TO THE PRESIDENT ON NIGER DELTA"),
        };
      }
      if (url.includes(`/v1/parties/${beneficiaryId}`)) {
        return {
          ok: true,
          json: async () => party(beneficiaryId, "JONAI NIGERIA ENTERPRISES LTD"),
        };
      }
      if (url.includes("/v1/parties")) {
        return {
          ok: true,
          json: async () => ({
            items: [
              party(agencyId, "OFFICE OF THE SPECIAL ADVISER TO THE PRESIDENT ON NIGER DELTA"),
              party(beneficiaryId, "JONAI NIGERIA ENTERPRISES LTD"),
            ],
            limit: 50,
            offset: 0,
            count: 2,
            total: 2,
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

describe("Payments page", () => {
  it("lists live payments with civic copy, kobo amounts, and GovSpend credit", async () => {
    stubMatchMedia();
    stubPaymentsApi();
    window.history.pushState({}, "", "/payments");
    render(<App />);

    expect(await screen.findByRole("heading", { name: "Follow the payment" })).toBeTruthy();
    expect(screen.getByText("Payments from the public archive.")).toBeTruthy();
    expect(screen.getByText("Live")).toBeTruthy();
    expect(await screen.findByText("8,837,210 NGN")).toBeTruthy();
    expect(screen.getByText("19 Jun 2026")).toBeTruthy();
    const table = await screen.findByRole("table");
    expect(
      await within(table).findByText(
        "OFFICE OF THE SPECIAL ADVISER TO THE PRESIDENT ON NIGER DELTA",
      ),
    ).toBeTruthy();
    expect(within(table).getByText("JONAI NIGERIA ENTERPRISES LTD")).toBeTruthy();
    expect(within(table).getByText("BudgIT GovSpend")).toBeTruthy();
    expect(screen.queryByText(/20,?000/)).toBeNull();
    expect(screen.queryByText(/demo/i)).toBeNull();
    expect(screen.queryByText(/sample/i)).toBeNull();
    expect(screen.queryByText(/fixture/i)).toBeNull();
    expect(screen.queryByText(/seed/i)).toBeNull();
    expect(screen.getByRole("navigation", { name: "Primary" }).textContent).toContain("Payments");
    const footer = screen.getByRole("contentinfo");
    expect(within(footer).getByRole("link", { name: "Payments" }).getAttribute("href")).toBe(
      "/payments",
    );
  });

  it("leaves unknown facts blank and does not show party ids as names", async () => {
    stubMatchMedia();
    stubPaymentsApi({ items: [blankPayment] });
    window.history.pushState({}, "", "/payments");
    render(<App />);

    expect(await screen.findByRole("heading", { name: "Follow the payment" })).toBeTruthy();
    const table = await screen.findByRole("table");
    expect(within(table).getAllByText("—").length).toBeGreaterThanOrEqual(3);
    expect(within(table).queryByText(agencyId)).toBeNull();
    expect(within(table).queryByText("JONAI NIGERIA ENTERPRISES LTD")).toBeNull();
  });

  it("opens shareable detail and the existing provenance strip", async () => {
    stubMatchMedia();
    stubPaymentsApi();
    window.history.pushState({}, "", "/payments");
    render(<App />);

    fireEvent.click(await screen.findByRole("button", { name: /janitorial cleaning/i }));
    const detail = await screen.findByLabelText("This payment");
    expect(within(detail).getByText("8,837,210 NGN")).toBeTruthy();
    expect(within(detail).getByText("govspend:1001450332-40")).toBeTruthy();
    expect(within(detail).getByText("—")).toBeTruthy();
    expect(await within(detail).findByText("BudgIT GovSpend federal payments")).toBeTruthy();
    expect(within(detail).getByText(/GovSpend payments page 1/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Browse sources" }).getAttribute("href")).toBe(
      "/sources",
    );
    expect(screen.queryByText("Source registry")).toBeNull();
    expect(screen.queryByRole("table")).toBeNull();
    expect(window.location.pathname).toBe(`/payments/${paymentId}`);
  });

  it("says a missing payment is not in the archive", async () => {
    stubMatchMedia();
    stubPaymentsApi();
    window.history.pushState({}, "", "/payments/bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb");
    render(<App />);

    expect(await screen.findByText("This payment is not in the archive.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Back to payments" })).toBeTruthy();
  });

  it("shows empty-archive and filtered-empty copy without sample rows", async () => {
    stubMatchMedia();
    stubPaymentsApi({ items: [] });
    window.history.pushState({}, "", "/payments");
    render(<App />);
    expect(await screen.findByText("No payments are in this archive yet.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Meet the sources" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Follow a trail" })).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();

    cleanup();
    stubPaymentsApi({ items: [] });
    window.history.pushState({}, "", "/payments?q=zzzz-no-match");
    render(<App />);
    expect(
      await screen.findByText(
        "No payments match these filters. Clear a filter or try fewer words from the purpose.",
      ),
    ).toBeTruthy();
  });

  it("keeps Live off a failed load and uses the Explore error copy", async () => {
    stubMatchMedia();
    stubPaymentsApi({ networkFail: true });
    window.history.pushState({}, "", "/payments");
    render(<App />);
    expect(await screen.findByText(/could not reach the api/i)).toBeTruthy();
    expect(screen.queryByText("Live")).toBeNull();
    expect(screen.getByText("make dev-engine")).toBeTruthy();

    cleanup();
    stubPaymentsApi({ listStatus: 429 });
    window.history.pushState({}, "", "/payments");
    render(<App />);
    expect(await screen.findByText(/too many requests right now/i)).toBeTruthy();
    expect(screen.queryByText("Live")).toBeNull();

    cleanup();
    stubPaymentsApi({ listStatus: 500 });
    window.history.pushState({}, "", "/payments");
    render(<App />);
    expect(await screen.findByText(/api hit a server error/i)).toBeTruthy();
  });

  it("sends purpose and source filters in the list request and URL", async () => {
    stubMatchMedia();
    stubPaymentsApi();
    window.history.pushState({}, "", "/payments");
    render(<App />);
    await screen.findByRole("table");

    fireEvent.change(screen.getByPlaceholderText("Words from the purpose"), {
      target: { value: "janitorial" },
    });
    await waitFor(() => {
      expect(window.location.search).toContain("q=janitorial");
    });

    fireEvent.change(screen.getByLabelText("Source"), { target: { value: "govspend:" } });
    await waitFor(() => {
      expect(window.location.search).toContain("source_ref_prefix=govspend%3A");
    });

    const fetchMock = vi.mocked(fetch);
    await waitFor(() => {
      const urls = fetchMock.mock.calls.map((call) => String(call[0]));
      expect(urls.some((url) => url.includes("q=janitorial"))).toBe(true);
      expect(urls.some((url) => url.includes("source_ref_prefix=govspend"))).toBe(true);
    });
  });

  it("keeps a typed space in purpose search and sends the phrase", async () => {
    stubMatchMedia();
    stubPaymentsApi();
    window.history.pushState({}, "", "/payments");
    render(<App />);
    await screen.findByRole("table");

    const purpose = screen.getByPlaceholderText("Words from the purpose") as HTMLInputElement;
    fireEvent.change(purpose, { target: { value: "janitorial " } });
    expect(purpose.value).toBe("janitorial ");
    fireEvent.change(purpose, { target: { value: "janitorial cleaning" } });
    expect(purpose.value).toBe("janitorial cleaning");
    await waitFor(() => {
      expect(window.location.search).toContain("q=janitorial");
    });
    expect(new URLSearchParams(window.location.search).get("q")).toBe("janitorial cleaning");
  });

  it("shows page count and jumps to a numbered page", async () => {
    stubMatchMedia();
    const fullPage = Array.from({ length: 50 }, (_, index) => ({
      ...livePayment,
      id: `11111111-1111-1111-1111-${String(index).padStart(12, "0")}`,
      purpose: `Archive payment ${index}`,
    }));
    const secondPage = [
      {
        ...livePayment,
        id: "22222222-2222-2222-2222-222222222222",
        purpose: "Second page payment",
      },
    ];
    stubPaymentsApi({ items: fullPage, laterPageItems: secondPage, listTotal: 51 });
    window.history.pushState({}, "", "/payments");
    render(<App />);
    await screen.findByRole("table");
    expect(await screen.findByText(/Page 1 of 2/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Page 2" })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Page 2" }));
    expect(await screen.findByText("Second page payment")).toBeTruthy();
    expect(await screen.findByText(/Page 2 of 2/)).toBeTruthy();
    expect(window.location.search).toContain("offset=50");

    fireEvent.click(screen.getByRole("button", { name: "Previous" }));
    expect(await screen.findByRole("table")).toBeTruthy();
    expect(await screen.findByText(/Page 1 of 2/)).toBeTruthy();
  });

  it("restores payment filters, page, and row after Back", async () => {
    const scrollIntoView = vi.fn();
    HTMLElement.prototype.scrollIntoView = scrollIntoView;
    stubMatchMedia();
    stubPaymentsApi({
      items: [livePayment],
      laterPageItems: [livePayment],
      listTotal: 51,
    });
    window.history.pushState({}, "", "/payments?q=janitorial&offset=50");
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: /janitorial cleaning/i }));
    expect(await screen.findByRole("heading", { name: /janitorial cleaning/i })).toBeTruthy();
    expect(window.location.pathname).toBe(`/payments/${paymentId}`);
    expect(window.location.search).toContain("q=janitorial");
    expect(window.location.search).toContain("offset=50");
    expect(window.location.search).toContain(`row=${paymentId}`);

    fireEvent.click(screen.getByRole("link", { name: "Back to payments" }));
    expect(await screen.findByRole("heading", { name: "Follow the payment" })).toBeTruthy();
    await waitFor(() => {
      expect(window.location.search).toContain("q=janitorial");
      expect(window.location.search).toContain("offset=50");
      expect(window.location.search).toContain(`row=${paymentId}`);
    });
    expect(document.querySelector(`tr[data-record-row="${paymentId}"].is-active`)).toBeTruthy();
    expect(scrollIntoView).toHaveBeenCalled();

    fireEvent.click(await screen.findByRole("button", { name: /janitorial cleaning/i }));
    expect(await screen.findByRole("heading", { name: /janitorial cleaning/i })).toBeTruthy();
    window.history.back();
    expect(await screen.findByRole("heading", { name: "Follow the payment" })).toBeTruthy();
    await waitFor(() => {
      expect(window.location.search).toContain("q=janitorial");
      expect(window.location.search).toContain("offset=50");
      expect(window.location.search).toContain(`row=${paymentId}`);
    });
    expect(document.querySelector(`tr[data-record-row="${paymentId}"].is-active`)).toBeTruthy();
  });

  it("lists real paying organisations and recipients in the filters", async () => {
    stubMatchMedia();
    stubPaymentsApi();
    window.history.pushState({}, "", "/payments");
    render(<App />);
    await screen.findByRole("table");

    const paidBy = screen.getByRole("combobox", { name: "Paid by" }) as HTMLSelectElement;
    await waitFor(() => {
      expect(within(paidBy).getByText("AAA Paying Agency")).toBeTruthy();
      expect(
        within(paidBy).getByText("OFFICE OF THE SPECIAL ADVISER TO THE PRESIDENT ON NIGER DELTA"),
      ).toBeTruthy();
    });
    const paidByLabels = [...paidBy.querySelectorAll("option")].map((option) => option.textContent);
    expect(paidByLabels[0]).toBe("All paying organisations");
    expect(paidByLabels.slice(1)).toEqual([
      "AAA Paying Agency",
      "OFFICE OF THE SPECIAL ADVISER TO THE PRESIDENT ON NIGER DELTA",
    ]);

    fireEvent.change(paidBy, { target: { value: agencyId } });
    await waitFor(() => {
      expect(window.location.search).toContain(`agency_id=${agencyId}`);
    });

    const paidTo = screen.getByRole("combobox", { name: "Paid to" }) as HTMLSelectElement;
    await waitFor(() => {
      expect(within(paidTo).getByText("AAA Recipient Co")).toBeTruthy();
      expect(within(paidTo).getByText("JONAI NIGERIA ENTERPRISES LTD")).toBeTruthy();
    });
    fireEvent.change(paidTo, { target: { value: beneficiaryId } });
    await waitFor(() => {
      expect(window.location.search).toContain(`beneficiary_id=${beneficiaryId}`);
    });

    const source = screen.getByRole("combobox", { name: "Source" }) as HTMLSelectElement;
    const sourceLabels = [...source.querySelectorAll("option")].map((option) => option.textContent);
    expect(sourceLabels).toEqual(["All sources", "BudgIT GovSpend"]);

    cleanup();
    stubPaymentsApi({ partyLookupFail: true });
    window.history.pushState({}, "", `/payments?agency_id=${agencyId}`);
    render(<App />);
    expect(await screen.findByRole("table")).toBeTruthy();
    const paidByAgain = screen.getByRole("combobox", { name: "Paid by" }) as HTMLSelectElement;
    expect(paidByAgain.value).toBe(agencyId);
    expect(
      within(paidByAgain).getByText(
        "OFFICE OF THE SPECIAL ADVISER TO THE PRESIDENT ON NIGER DELTA",
      ),
    ).toBeTruthy();
    expect(within(paidByAgain).queryByText(agencyId)).toBeNull();
    expect(within(paidByAgain).queryByText("Selected organisation")).toBeNull();
  });

  it("treats a malformed payment id as not in the archive", async () => {
    stubMatchMedia();
    stubPaymentsApi();
    window.history.pushState({}, "", "/payments/not-a-uuid");
    render(<App />);
    expect(await screen.findByText("This payment is not in the archive.")).toBeTruthy();
  });

  it("shows provenance missing and unavailable states on the strip", async () => {
    stubMatchMedia();
    stubPaymentsApi({ provenance: "missing" });
    window.history.pushState({}, "", `/payments/${paymentId}`);
    render(<App />);
    expect(await screen.findByText("Provenance missing")).toBeTruthy();

    cleanup();
    stubPaymentsApi({ provenance: "fail" });
    window.history.pushState({}, "", `/payments/${paymentId}`);
    render(<App />);
    expect(await screen.findByText("Provenance not available yet")).toBeTruthy();
  });
});
