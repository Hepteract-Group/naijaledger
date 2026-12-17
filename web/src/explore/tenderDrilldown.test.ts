import { afterEach, describe, expect, it, vi } from "vitest";
import { apiFailure } from "../api/client";
import type { PublicTender } from "../api/tenders";
import {
  EMPTY_ARCHIVE_LABEL,
  UNAVAILABLE_LABEL,
  formatAwardDateLabel,
  formatAwardValue,
  formatBiddingWindowSlot,
  formatContractSlot,
  formatStatusSlot,
  mapJourneyAwards,
  resolveTenderDrilldown,
} from "./tenderDrilldown";

const tender: PublicTender = {
  id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
  ocid: "ocds-ekiti-1",
  agency_id: "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
  title: "Ekiti road works",
  method: "open",
  value_amount: 100,
  currency: "NGN",
  bidding_opens_at: null,
  bidding_closes_at: null,
  state_code: "EK",
  lga: "Ado",
  fiscal_year: 2024,
  ocp_retrieved_on: "2024-05-01",
  portal_status: null,
  publication_date: null,
  portal_class: null,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("tender drill-down formatters", () => {
  it("labels missing bidding window/contract/status without inventing", () => {
    expect(formatBiddingWindowSlot(null, null)).toBe(EMPTY_ARCHIVE_LABEL);
    expect(formatContractSlot([])).toBe(EMPTY_ARCHIVE_LABEL);
    expect(formatStatusSlot([])).toBe(EMPTY_ARCHIVE_LABEL);
  });

  it("keeps contract Status separate from portal listing status", () => {
    expect(formatStatusSlot([])).toBe(EMPTY_ARCHIVE_LABEL);
    expect(
      formatStatusSlot([
        {
          id: "c1",
          award_id: null,
          supplier_id: "s1",
          agency_id: "a1",
          value_amount: 1,
          currency: "NGN",
          signed_at: null,
          status: "active",
          ocp_retrieved_on: null,
          created_at: "2026-01-01T00:00:00Z",
          updated_at: "2026-01-01T00:00:00Z",
        },
      ]),
    ).toBe("active");
  });

  it("prefixes bidding window when present", () => {
    expect(formatBiddingWindowSlot("2024-01-01T00:00:00Z", "2024-02-01T00:00:00Z")).toBe(
      "Bidding window 2024-01-01 → 2024-02-01",
    );
  });

  it("keeps retrieval-date honesty on award amounts (kobo → major)", () => {
    expect(formatAwardValue(5_000, "NGN", "2024-06-01")).toBe("50 NGN · as of 2024-06-01");
    expect(formatAwardValue(5_000, "NGN", null)).toBe("50 NGN");
    expect(formatAwardValue(37_500_000_000, "NGN", null)).toBe("375,000,000 NGN");
  });

  it("maps journey awards with supplier names and tender retrieval date", () => {
    const items = mapJourneyAwards(
      [
        {
          id: "award-1",
          awarded_at: "2024-06-15T12:00:00Z",
          value_amount: 5_000,
          currency: "NGN",
          supplier: {
            id: "supp-1",
            canonical_name: "Acme Builders",
            party_type: "company",
            roles: ["supplier"],
          },
        },
      ],
      "2024-05-01",
    );
    expect(items).toEqual([
      {
        id: "award-1",
        awardedAtLabel: "2024-06-15",
        supplierName: "Acme Builders",
        supplierRoles: ["supplier"],
        valueLabel: "50 NGN · as of 2024-05-01",
        placeAddress: null,
        communitySightingsLabel: "No community sightings yet",
        corroboratedSightings: false,
      },
    ]);
    expect(formatAwardDateLabel(null)).toBe(EMPTY_ARCHIVE_LABEL);
  });

  it("formats contract signed date without duplicating status", () => {
    expect(
      formatContractSlot([
        {
          id: "c1",
          award_id: null,
          supplier_id: "s1",
          agency_id: "a1",
          value_amount: 1,
          currency: "NGN",
          signed_at: "2024-08-01T00:00:00Z",
          status: "active",
          ocp_retrieved_on: null,
          created_at: "2026-01-01T00:00:00Z",
          updated_at: "2026-01-01T00:00:00Z",
        },
      ]),
    ).toBe("Signed 2024-08-01");
    expect(
      formatStatusSlot([
        {
          id: "c1",
          award_id: null,
          supplier_id: "s1",
          agency_id: "a1",
          value_amount: 1,
          currency: "NGN",
          signed_at: "2024-08-01T00:00:00Z",
          status: "active",
          ocp_retrieved_on: null,
          created_at: "2026-01-01T00:00:00Z",
          updated_at: "2026-01-01T00:00:00Z",
        },
      ]),
    ).toBe("active");
  });
});

describe("resolveTenderDrilldown", () => {
  it("uses journey DTO when available", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo) => {
        const url = String(input);
        if (url.includes("/journey")) {
          return {
            ok: true,
            json: async () => ({
              tender,
              agency: {
                id: tender.agency_id,
                canonical_name: "Ekiti State Ministry",
                party_type: "agency",
                roles: ["buyer", "procuringentity"],
              },
              awards: [
                {
                  id: "award-1",
                  awarded_at: "2024-06-15T00:00:00Z",
                  value_amount: 5_000,
                  currency: "NGN",
                  supplier: {
                    id: "supp-1",
                    canonical_name: "Acme Builders",
                    party_type: "company",
                    roles: ["supplier"],
                  },
                },
              ],
              contracts: [],
              payments: [],
              provenance: {
                edge_count: 1,
                status: "present",
                documents: [
                  {
                    id: "doc-1",
                    sha256: "abcdef0123456789",
                    format: "html",
                    source_id: "src-1",
                    source_name: "Ekiti OCDS Portal",
                    title: "Portal HTML",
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
              },
            }),
          };
        }
        throw apiFailure(500);
      }),
    );

    const view = await resolveTenderDrilldown(tender);
    expect(view.agencyName).toBe("Ekiti State Ministry");
    expect(view.agencyRoles).toEqual(["buyer", "procuringentity"]);
    expect(view.ocid).toBe("ocds-ekiti-1");
    expect(view.awardsApiReady).toBe(true);
    expect(view.awards[0]?.supplierName).toBe("Acme Builders");
    expect(view.awards[0]?.supplierRoles).toEqual(["supplier"]);
    expect(view.awards[0]?.awardedAtLabel).toBe("2024-06-15");
    expect(view.contractLabel).toBe(EMPTY_ARCHIVE_LABEL);
    expect(view.statusLabel).toBe(EMPTY_ARCHIVE_LABEL);
    expect(view.portalStatusLabel).toBe(EMPTY_ARCHIVE_LABEL);
    expect(view.publicationDateLabel).toBe(EMPTY_ARCHIVE_LABEL);
    expect(view.portalClassLabel).toBe(EMPTY_ARCHIVE_LABEL);
    expect(view.provenanceApiReady).toBe(true);
    expect(view.provenance?.status).toBe("present");
    expect(view.provenance?.documents[0]?.source_name).toBe("Ekiti OCDS Portal");
  });

  it("surfaces portal status, publication date, and class from journey tender", async () => {
    const enriched: PublicTender = {
      ...tender,
      portal_status: "Valid",
      publication_date: "2026-07-06",
      portal_class: "GOVERNMENT ORGANISATION (GO)",
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo) => {
        const url = String(input);
        if (url.includes("/journey")) {
          return {
            ok: true,
            json: async () => ({
              tender: enriched,
              agency: {
                id: tender.agency_id,
                canonical_name: "Ekiti State Ministry",
                party_type: "agency",
              },
              awards: [],
              contracts: [],
              payments: [],
              provenance: {
                edge_count: 0,
                status: "missing",
                documents: [],
                edges: [],
              },
            }),
          };
        }
        throw apiFailure(500);
      }),
    );

    const view = await resolveTenderDrilldown(enriched);
    expect(view.statusLabel).toBe(EMPTY_ARCHIVE_LABEL);
    expect(view.portalStatusLabel).toBe("Valid");
    expect(view.publicationDateLabel).toBe("2026-07-06");
    expect(view.portalClassLabel).toBe("GOVERNMENT ORGANISATION (GO)");
  });

  it("keeps contract status visible when portal status is also present", async () => {
    const enriched: PublicTender = {
      ...tender,
      portal_status: "Valid",
      publication_date: "2026-07-06",
      portal_class: null,
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo) => {
        const url = String(input);
        if (url.includes("/journey")) {
          return {
            ok: true,
            json: async () => ({
              tender: enriched,
              agency: {
                id: tender.agency_id,
                canonical_name: "Ekiti State Ministry",
                party_type: "agency",
              },
              awards: [],
              contracts: [
                {
                  id: "c1",
                  award_id: null,
                  supplier_id: "s1",
                  agency_id: tender.agency_id,
                  value_amount: 1,
                  currency: "NGN",
                  signed_at: "2024-08-01T00:00:00Z",
                  status: "active",
                  ocp_retrieved_on: null,
                  created_at: "2026-01-01T00:00:00Z",
                  updated_at: "2026-01-01T00:00:00Z",
                },
              ],
              payments: [],
              provenance: {
                edge_count: 0,
                status: "missing",
                documents: [],
                edges: [],
              },
            }),
          };
        }
        throw apiFailure(500);
      }),
    );

    const view = await resolveTenderDrilldown(enriched);
    expect(view.statusLabel).toBe("active");
    expect(view.portalStatusLabel).toBe("Valid");
  });

  it("falls back to party GET + awards list when journey is missing", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo) => {
        const url = String(input);
        if (url.includes("/journey")) {
          return { ok: false, status: 404 };
        }
        if (url.includes(`/v1/parties/${tender.agency_id}`)) {
          return {
            ok: true,
            json: async () => ({
              id: tender.agency_id,
              party_type: "agency",
              canonical_name: "Fallback Agency",
              aliases: [],
              roles: ["buyer"],
              merged_into_id: null,
              created_at: "2026-01-01T00:00:00Z",
              updated_at: "2026-01-01T00:00:00Z",
            }),
          };
        }
        if (url.includes("/v1/awards?") || url.endsWith("/v1/awards")) {
          return {
            ok: true,
            json: async () => ({
              items: [
                {
                  id: "award-2",
                  tender_id: tender.id,
                  supplier_id: "cccccccc-cccc-cccc-cccc-cccccccccccc",
                  value_amount: 7_500,
                  currency: "NGN",
                  awarded_at: "2024-07-01T00:00:00Z",
                  ocp_retrieved_on: "2024-07-02",
                  created_at: "2026-01-01T00:00:00Z",
                  updated_at: "2026-01-01T00:00:00Z",
                },
                {
                  id: "award-other",
                  tender_id: "dddddddd-dddd-dddd-dddd-dddddddddddd",
                  supplier_id: "cccccccc-cccc-cccc-cccc-cccccccccccc",
                  value_amount: 100,
                  currency: "NGN",
                  awarded_at: "2024-01-01T00:00:00Z",
                  ocp_retrieved_on: null,
                  created_at: "2026-01-01T00:00:00Z",
                  updated_at: "2026-01-01T00:00:00Z",
                },
              ],
              limit: 50,
              offset: 0,
              count: 2,
              total: 2,
            }),
          };
        }
        if (url.includes("/v1/parties/cccccccc-cccc-cccc-cccc-cccccccccccc")) {
          return {
            ok: true,
            json: async () => ({
              id: "cccccccc-cccc-cccc-cccc-cccccccccccc",
              party_type: "company",
              canonical_name: "Listed Supplier",
              aliases: [],
              roles: ["supplier"],
              merged_into_id: null,
              created_at: "2026-01-01T00:00:00Z",
              updated_at: "2026-01-01T00:00:00Z",
            }),
          };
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
        return { ok: false, status: 500 };
      }),
    );

    const view = await resolveTenderDrilldown(tender);
    expect(view.agencyName).toBe("Fallback Agency");
    expect(view.agencyRoles).toEqual(["buyer"]);
    expect(view.ocid).toBe("ocds-ekiti-1");
    expect(view.awardsApiReady).toBe(true);
    expect(view.awards).toEqual([
      {
        id: "award-2",
        awardedAtLabel: "2024-07-01",
        supplierName: "Listed Supplier",
        supplierRoles: ["supplier"],
        valueLabel: "75 NGN · as of 2024-07-02",
        placeAddress: null,
        communitySightingsLabel: "No community sightings yet",
        corroboratedSightings: false,
      },
    ]);
    expect(view.contractLabel).toBe(UNAVAILABLE_LABEL);
    expect(view.statusLabel).toBe(UNAVAILABLE_LABEL);
    expect(view.provenanceApiReady).toBe(true);
    expect(view.provenance?.status).toBe("missing");
  });

  it("ships name + OCID when awards APIs are absent without claiming empty archive", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo) => {
        const url = String(input);
        if (url.includes("/journey") || url.includes("/v1/awards") || url.includes("/provenance")) {
          return { ok: false, status: 404 };
        }
        if (url.includes(`/v1/parties/${tender.agency_id}`)) {
          return {
            ok: true,
            json: async () => ({
              id: tender.agency_id,
              party_type: "agency",
              canonical_name: "Name Only Agency",
              aliases: [],
              roles: [],
              merged_into_id: null,
              created_at: "2026-01-01T00:00:00Z",
              updated_at: "2026-01-01T00:00:00Z",
            }),
          };
        }
        return { ok: false, status: 500 };
      }),
    );

    const view = await resolveTenderDrilldown(tender);
    expect(view.agencyName).toBe("Name Only Agency");
    expect(view.ocid).toBe("ocds-ekiti-1");
    expect(view.awardsApiReady).toBe(false);
    expect(view.awards).toEqual([]);
    expect(view.statusLabel).toBe(UNAVAILABLE_LABEL);
    expect(view.contractLabel).toBe(UNAVAILABLE_LABEL);
    expect(view.biddingWindowLabel).toBe(EMPTY_ARCHIVE_LABEL);
    expect(view.provenanceApiReady).toBe(false);
    expect(view.provenance).toBeNull();
  });

  it("uses empty-archive copy when awards API returns zero rows", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo) => {
        const url = String(input);
        if (url.includes("/journey")) {
          return { ok: false, status: 404 };
        }
        if (url.includes(`/v1/parties/${tender.agency_id}`)) {
          return {
            ok: true,
            json: async () => ({
              id: tender.agency_id,
              party_type: "agency",
              canonical_name: "Empty Awards Agency",
              aliases: [],
              roles: [],
              merged_into_id: null,
              created_at: "2026-01-01T00:00:00Z",
              updated_at: "2026-01-01T00:00:00Z",
            }),
          };
        }
        if (url.includes("/v1/awards")) {
          return {
            ok: true,
            json: async () => ({ items: [], limit: 50, offset: 0, count: 0, total: 0 }),
          };
        }
        if (url.includes("/provenance")) {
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
        return { ok: false, status: 500 };
      }),
    );

    const view = await resolveTenderDrilldown(tender);
    expect(view.awardsApiReady).toBe(true);
    expect(view.awards).toEqual([]);
  });
});
