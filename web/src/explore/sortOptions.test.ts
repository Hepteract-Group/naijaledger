import { describe, expect, it } from "vitest";
import { compareDisplayLabels, sortByDisplayLabel } from "./sortOptions";

describe("sortOptions", () => {
  it("orders English labels A–Z (Bayelsa before Borno)", () => {
    const names = ["Borno", "Abia", "Ekiti", "Bayelsa", "Zamfara"];
    expect(sortByDisplayLabel(names, (name) => name)).toEqual([
      "Abia",
      "Bayelsa",
      "Borno",
      "Ekiti",
      "Zamfara",
    ]);
  });

  it("sorts objects by display name without promoting a used state", () => {
    const states = [
      { code: "EK", name: "Ekiti" },
      { code: "BO", name: "Borno" },
      { code: "BY", name: "Bayelsa" },
      { code: "AB", name: "Abia" },
    ];
    expect(sortByDisplayLabel(states, (row) => row.name).map((row) => row.code)).toEqual([
      "AB",
      "BY",
      "BO",
      "EK",
    ]);
  });

  it("compares case-insensitively under en", () => {
    expect(compareDisplayLabels("ado-ekiti", "IKEJA")).toBeLessThan(0);
    expect(compareDisplayLabels("Lagos", "lagos")).toBe(0);
  });
});
