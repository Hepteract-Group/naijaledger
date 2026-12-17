import { describe, expect, it } from "vitest";
import {
  BLANK,
  contractSlot,
  formatPaidDay,
  formatPaymentAmount,
  hasPaymentsFilters,
  pageRowCopy,
  parseOffset,
  parsePaymentsFilters,
  partyNameOrBlank,
  paymentSourceLabel,
  sourceFilterOptionsFromPrefixes,
  uniquePartyIds,
} from "./helpers";

describe("payments helpers", () => {
  it("formats paid day in UTC and blanks missing dates", () => {
    expect(formatPaidDay("2026-06-19T00:00:00Z")).toBe("19 Jun 2026");
    expect(formatPaidDay(null)).toBe(BLANK);
    expect(formatPaidDay("not-a-date")).toBe(BLANK);
  });

  it("converts kobo to major units with the currency code", () => {
    expect(formatPaymentAmount(883_721_000, "NGN")).toBe("8,837,210 NGN");
  });

  it("credits BudgIT GovSpend and blanks a missing source", () => {
    expect(paymentSourceLabel("govspend:1001450332-40")).toBe("BudgIT GovSpend");
    expect(paymentSourceLabel("other:abc")).toBe("other:abc");
    expect(paymentSourceLabel(null)).toBe(BLANK);
  });

  it("does not show a party UUID when the name lookup failed", () => {
    expect(partyNameOrBlank("d6fd01cb-67c9-4c9a-a175-a780bb125ddd", {})).toBe(BLANK);
    expect(
      partyNameOrBlank("d6fd01cb-67c9-4c9a-a175-a780bb125ddd", {
        "d6fd01cb-67c9-4c9a-a175-a780bb125ddd": "OFFICE OF THE SPECIAL ADVISER",
      }),
    ).toBe("OFFICE OF THE SPECIAL ADVISER");
    expect(partyNameOrBlank(null, {})).toBe(BLANK);
  });

  it("keeps contract blank when the id is missing or lookup failed", () => {
    expect(contractSlot(null, { status: "signed", signed_at: "2026-01-02T00:00:00Z" })).toBe(BLANK);
    expect(contractSlot("c1", null)).toBe(BLANK);
    expect(contractSlot("c1", { status: "signed", signed_at: "2026-01-02T00:00:00Z" })).toBe(
      "signed · 2 Jan 2026",
    );
    expect(contractSlot("c1", { status: null, signed_at: null })).toBe(BLANK);
  });

  it("lists only stored source prefixes, All first, A–Z, with GovSpend credit when present", () => {
    const options = sourceFilterOptionsFromPrefixes(["treasury:", "govspend:"], "");
    expect(options.map((option) => option.label)).toEqual([
      "All sources",
      "BudgIT GovSpend",
      "treasury:",
    ]);
    expect(sourceFilterOptionsFromPrefixes([], "").map((option) => option.label)).toEqual([
      "All sources",
    ]);
  });

  it("parses URL filters and page size honesty copy", () => {
    const params = new URLSearchParams(
      "q=janitorial%20cleaning&agency_id=a1&beneficiary_id=b1&source_ref_prefix=govspend:&offset=50",
    );
    const filters = parsePaymentsFilters(params);
    expect(filters).toEqual({
      q: "janitorial cleaning",
      agencyId: "a1",
      beneficiaryId: "b1",
      sourceRefPrefix: "govspend:",
      offset: 50,
    });
    expect(hasPaymentsFilters(filters)).toBe(true);
    expect(parseOffset("-3")).toBe(0);
    expect(pageRowCopy(50)).toBe("50 rows on this page. Newest paid date first.");
    expect(
      uniquePartyIds([
        {
          id: "p1",
          contract_id: null,
          agency_id: "a1",
          beneficiary_id: "b1",
          amount: 100,
          currency: "NGN",
          paid_at: null,
          purpose: null,
          source_ref: null,
          created_at: "2026-01-01T00:00:00Z",
          updated_at: "2026-01-01T00:00:00Z",
        },
      ]),
    ).toEqual(["a1", "b1"]);
  });
});
