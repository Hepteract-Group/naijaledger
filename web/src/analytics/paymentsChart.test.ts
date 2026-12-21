import { describe, expect, it } from "vitest";
import {
  chartSlots,
  labelRowForIndex,
  lineSegments,
  showPrintedPointAmounts,
  sortedYearOptions,
  storedPaidMonthPoints,
  yearTicks,
} from "./paymentsChart";

describe("payments chart model", () => {
  it("keeps stored months and leaves a missing month empty so the line can break", () => {
    const points = storedPaidMonthPoints([
      { key: "2020-06", value: 100 },
      { key: "2020-10", value: 200 },
      { key: "2020-11", value: null },
    ]);
    const slots = chartSlots(points);
    expect(slots.map((slot) => slot.key)).toEqual([
      "2020-06",
      "2020-07",
      "2020-08",
      "2020-09",
      "2020-10",
    ]);
    expect(slots.filter((slot) => slot.value == null).map((slot) => slot.key)).toEqual([
      "2020-07",
      "2020-08",
      "2020-09",
    ]);
    expect(lineSegments(slots)).toEqual([
      [{ key: "2020-06", value: 100, index: 0 }],
      [{ key: "2020-10", value: 200, index: 4 }],
    ]);
  });

  it("prints full amounts on a year slice and staggers eleven labels", () => {
    expect(showPrintedPointAmounts("2025")).toBe(true);
    expect(showPrintedPointAmounts("")).toBe(false);
    expect(labelRowForIndex(0, 5)).toBe("single");
    expect(labelRowForIndex(0, 11)).toBe("high");
    expect(labelRowForIndex(1, 11)).toBe("low");
  });

  it("marks year ticks without inventing months", () => {
    const slots = chartSlots(
      storedPaidMonthPoints([
        { key: "2018-09", value: 1 },
        { key: "2019-07", value: 2 },
        { key: "2026-06", value: 3 },
      ]),
    );
    expect(yearTicks(slots).map((tick) => tick.label)).toEqual([
      "2018",
      "2019",
      "2020",
      "2021",
      "2022",
      "2023",
      "2024",
      "2025",
      "2026",
    ]);
  });

  it("sorts years A–Z", () => {
    expect(sortedYearOptions([2026, 2018, 2025])).toEqual([2018, 2025, 2026]);
  });
});
