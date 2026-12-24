import { describe, expect, it } from "vitest";

import { selectedFactsForNode } from "./selectedFacts";
import type { ForceGraphNode } from "./types";

const ONALAR_KOBO = 37_500_000_000;

function node(partial: Partial<ForceGraphNode> & Pick<ForceGraphNode, "kind">): ForceGraphNode {
  return {
    id: "n1",
    name: "Example",
    labels: [],
    ...partial,
  };
}

describe("selectedFactsForNode", () => {
  it("shows award date and naira value when present", () => {
    const facts = selectedFactsForNode(
      node({
        kind: "award",
        awarded_at: "2026-11-02",
        value_amount: ONALAR_KOBO,
        currency: "NGN",
      }),
    );
    expect(facts).toEqual([
      { label: "Awarded", value: "2026-11-02" },
      { label: "Value", value: "375,000,000 NGN" },
    ]);
  });

  it("prefers state_name over code for tender place", () => {
    const facts = selectedFactsForNode(
      node({
        kind: "tender",
        value_amount: 100_00,
        currency: "NGN",
        state_code: "EK",
        state_name: "Ekiti",
        lga: "Ado-Ekiti",
        fiscal_year: 2026,
        ocid: "ocds-ek-1",
      }),
    );
    expect(facts).toEqual([
      { label: "Value", value: "100 NGN" },
      { label: "Place", value: "Ekiti · Ado-Ekiti" },
      { label: "Fiscal year", value: "2026" },
      { label: "OCID", value: "ocds-ek-1" },
    ]);
  });

  it("falls back to state_code when name is missing", () => {
    const facts = selectedFactsForNode(
      node({
        kind: "tender",
        state_code: "EK",
      }),
    );
    expect(facts).toEqual([{ label: "Place", value: "EK" }]);
  });

  it("returns no invented facts for blank award/tender", () => {
    expect(selectedFactsForNode(node({ kind: "award" }))).toEqual([]);
    expect(selectedFactsForNode(node({ kind: "tender" }))).toEqual([]);
    expect(selectedFactsForNode(node({ kind: "party" }))).toEqual([]);
  });

  it("does not invent NGN when currency is missing", () => {
    expect(
      selectedFactsForNode(
        node({
          kind: "award",
          awarded_at: "2026-11-02",
          value_amount: ONALAR_KOBO,
        }),
      ),
    ).toEqual([{ label: "Awarded", value: "2026-11-02" }]);
  });
});
