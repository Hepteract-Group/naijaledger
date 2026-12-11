import { describe, expect, it } from "vitest";

import {
  formatAmountFromKobo,
  formatMoneyFromKobo,
  formatNairaSymbolFromKobo,
  koboToMajor,
} from "./format";

/** Founder bug sample: portal ₦375,000,000.00 → DB 37_500_000_000 kobo. */
const ONALAR_KOBO = 37_500_000_000;

describe("koboToMajor", () => {
  it("converts ONALAR kobo to portal naira", () => {
    expect(koboToMajor(ONALAR_KOBO)).toBe(375_000_000);
  });

  it("preserves kobo fractional naira (2dp)", () => {
    expect(koboToMajor(94_755_405)).toBe(947_554.05);
  });
});

describe("formatMoneyFromKobo", () => {
  it("labels ONALAR as 375,000,000 NGN not 37.5B", () => {
    expect(formatMoneyFromKobo(ONALAR_KOBO, "NGN")).toBe("375,000,000 NGN");
  });

  it("keeps two decimal places when kobo is not divisible by 100", () => {
    expect(formatMoneyFromKobo(94_755_405, "NGN")).toBe("947,554.05 NGN");
  });

  it("appends archive retrieval date when present", () => {
    expect(formatMoneyFromKobo(5_000, "NGN", { retrievedOn: "2024-06-01" })).toBe(
      "50 NGN · as of 2024-06-01",
    );
  });

  it("returns null for missing amounts by default", () => {
    expect(formatMoneyFromKobo(null, "NGN")).toBeNull();
    expect(formatMoneyFromKobo(undefined, "NGN")).toBeNull();
  });

  it("supports empty placeholder", () => {
    expect(formatMoneyFromKobo(null, "NGN", { empty: "—" })).toBe("—");
  });
});

describe("formatAmountFromKobo", () => {
  it("uses em dash for null Explore cells", () => {
    expect(formatAmountFromKobo(null, "NGN")).toBe("—");
  });

  it("formats whole naira without trailing zeros", () => {
    expect(formatAmountFromKobo(25_000_000_00, "NGN")).toBe("25,000,000 NGN");
  });
});

describe("formatNairaSymbolFromKobo", () => {
  it("formats Map-style ₦ for ONALAR kobo", () => {
    expect(formatNairaSymbolFromKobo(ONALAR_KOBO)).toBe("₦375,000,000");
  });

  it("is source-agnostic (same math for any loader)", () => {
    expect(formatNairaSymbolFromKobo(100_00)).toBe("₦100");
  });
});
