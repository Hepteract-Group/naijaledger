import { describe, expect, it } from "vitest";
import { formatPartyRoleLabel, formatPartyRoleLabels } from "./roles";

describe("party role labels", () => {
  it("maps known OCDS codes to title-case civic labels", () => {
    expect(formatPartyRoleLabel("buyer")).toBe("Buyer");
    expect(formatPartyRoleLabel("procuringentity")).toBe("Procuring entity");
    expect(formatPartyRoleLabel("supplier")).toBe("Supplier");
    expect(formatPartyRoleLabel(" BUYER ")).toBe("Buyer");
  });

  it("title-cases unknown codes without inventing roles", () => {
    expect(formatPartyRoleLabel("")).toBe("");
    expect(formatPartyRoleLabel("  ")).toBe("");
    expect(formatPartyRoleLabel("custom_role")).toBe("Custom Role");
  });

  it("dedupes labels and skips blanks", () => {
    expect(formatPartyRoleLabels(null)).toEqual([]);
    expect(formatPartyRoleLabels([])).toEqual([]);
    expect(formatPartyRoleLabels(["buyer", "procuringentity", "buyer", ""])).toEqual([
      "Buyer",
      "Procuring entity",
    ]);
  });
});
