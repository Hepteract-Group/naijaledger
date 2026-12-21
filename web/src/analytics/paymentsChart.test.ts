import { describe, expect, it } from "vitest";
import {
  boxesOverlap,
  chartPixelHeight,
  chartSlots,
  labelHitsLine,
  labelRowForIndex,
  layoutPaymentsChart,
  lineSegments,
  showPrintedPointAmounts,
  sortedYearOptions,
  storedPaidMonthPoints,
  yearTicks,
} from "./paymentsChart";

function assertYearSliceFits(width: number): void {
  const layout = layoutPaymentsChart({
    points: YEAR_2025_POINTS,
    yearFilter: "2025",
    width,
    height: chartPixelHeight(width, true),
  });
  expect(layout.labels).toHaveLength(11);
  expect(layout.rotateMonths).toBe(true);
  expect(layout.captionY - layout.monthLabelY).toBeGreaterThanOrEqual(40);
  const points = Object.fromEntries(layout.segments.flat().map((point) => [point.key, point]));
  for (const label of layout.labels) {
    const point = points[label.key];
    expect(point).toBeDefined();
    expect(label.box.bottom).toBeLessThanOrEqual(layout.baseline - 2);
    expect(labelHitsLine(label, layout.segments)).toBe(false);
    expect(label.box.left).toBeGreaterThanOrEqual(0);
    expect(label.box.right).toBeLessThanOrEqual(layout.width);
    if (point) {
      expect(label.box.left).toBeLessThanOrEqual(point.x + 2);
      expect(label.box.right).toBeGreaterThanOrEqual(point.x - 2);
      expect(label.rotate).toBe(false);
      const ownGap = label.side === "above" ? point.y - label.box.bottom : label.box.top - point.y;
      expect(ownGap).toBeGreaterThanOrEqual(12);
      expect(ownGap).toBeLessThanOrEqual(64);
      const center = (label.box.left + label.box.right) / 2;
      if (label.key === "2025-02") {
        expect(label.box.left).toBeLessThanOrEqual(point.x + 4);
      } else if (label.key === "2025-12") {
        expect(label.box.right).toBeGreaterThanOrEqual(point.x - 4);
      } else if (label.key === "2025-11") {
        expect(Math.abs(center - point.x)).toBeLessThanOrEqual(24);
      } else {
        expect(Math.abs(center - point.x)).toBeLessThanOrEqual(12);
      }
    }
  }
  expect(layout.rotateAmounts).toBe(false);
  for (let i = 0; i < layout.labels.length; i += 1) {
    for (let j = i + 1; j < layout.labels.length; j += 1) {
      const left = layout.labels[i];
      const right = layout.labels[j];
      if (left && right) {
        expect(boxesOverlap(left.box, right.box)).toBe(false);
      }
    }
  }
}

const YEAR_2025_POINTS = [
  { key: "2025-02", value: 74069992421600 },
  { key: "2025-03", value: 22084693457100 },
  { key: "2025-04", value: 47988759806700 },
  { key: "2025-05", value: 37063519108600 },
  { key: "2025-06", value: 60028162378100 },
  { key: "2025-07", value: 56921436917100 },
  { key: "2025-08", value: 60882795109800 },
  { key: "2025-09", value: 58180414902400 },
  { key: "2025-10", value: 60211972876300 },
  { key: "2025-11", value: 38763768976900 },
  { key: "2025-12", value: 197720599163700 },
];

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

  it("keeps every 2025 amount off the line on a desktop card", () => {
    const layout = layoutPaymentsChart({
      points: YEAR_2025_POINTS,
      yearFilter: "2025",
      width: 920,
      height: chartPixelHeight(920, true),
    });
    expect(layout.labels).toHaveLength(11);
    expect(layout.labels.map((label) => label.amount)).toEqual([
      "₦740,699,924,216",
      "₦220,846,934,571",
      "₦479,887,598,067",
      "₦370,635,191,086",
      "₦600,281,623,781",
      "₦569,214,369,171",
      "₦608,827,951,098",
      "₦581,804,149,024",
      "₦602,119,728,763",
      "₦387,637,689,769",
      "₦1,977,205,991,637",
    ]);
    for (const label of layout.labels) {
      expect(labelHitsLine(label, layout.segments)).toBe(false);
    }
    const march = layout.labels.find((label) => label.key === "2025-03");
    const november = layout.labels.find((label) => label.key === "2025-11");
    expect(march).toBeDefined();
    expect(november).toBeDefined();
    expect(march?.box.bottom).toBeLessThanOrEqual(layout.baseline - 2);
    expect(november?.box.bottom).toBeLessThanOrEqual(layout.baseline - 2);
  });

  it("keeps 2025 labels readable and uncrossed on a 360px card", () => {
    assertYearSliceFits(360);
  });

  it("keeps 2025 labels readable on phone card widths from 390, 375, and 360 viewports", () => {
    for (const width of [376, 361, 346]) {
      assertYearSliceFits(width);
    }
  });

  it("keeps 2026 amounts uncrossed on a 360px card", () => {
    const width = 360;
    const layout = layoutPaymentsChart({
      points: [
        { key: "2026-02", value: 25206194664100 },
        { key: "2026-03", value: 32356301752000 },
        { key: "2026-04", value: 53719919545500 },
        { key: "2026-05", value: 70996723709400 },
        { key: "2026-06", value: 42257626740200 },
      ],
      yearFilter: "2026",
      width,
      height: chartPixelHeight(width, true),
    });
    expect(layout.labels).toHaveLength(5);
    for (const label of layout.labels) {
      expect(labelHitsLine(label, layout.segments)).toBe(false);
    }
    for (let i = 0; i < layout.labels.length; i += 1) {
      for (let j = i + 1; j < layout.labels.length; j += 1) {
        const left = layout.labels[i];
        const right = layout.labels[j];
        if (left && right) {
          expect(boxesOverlap(left.box, right.box)).toBe(false);
        }
      }
    }
  });
});
