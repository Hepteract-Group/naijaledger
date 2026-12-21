import { formatAnalyticsAmount } from "./helpers";

export type PaidMonthPoint = {
  key: string;
  value: number;
};

export type ChartSlot = {
  key: string;
  value: number | null;
};

export type ChartSegment = {
  key: string;
  value: number;
  index: number;
};

export type YearTick = {
  key: string;
  label: string;
  index: number;
};

export type LabelRow = "high" | "low" | "single";

const MONTH_SHORT = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
] as const;

const BILLION_NAIRA = 1_000_000_000;

export function parsePaidMonth(key: string): { year: number; month: number } | null {
  const match = /^(\d{4})-(\d{2})$/.exec(key);
  if (!match) {
    return null;
  }
  const year = Number(match[1]);
  const month = Number(match[2]);
  if (!Number.isInteger(year) || month < 1 || month > 12) {
    return null;
  }
  return { year, month };
}

export function paidMonthKey(year: number, month: number): string {
  return `${String(year).padStart(4, "0")}-${String(month).padStart(2, "0")}`;
}

export function storedPaidMonthPoints(
  points: readonly { key: string; value: number | null }[],
): PaidMonthPoint[] {
  return points.flatMap((point) => {
    if (point.value == null || parsePaidMonth(point.key) == null) {
      return [];
    }
    return [{ key: point.key, value: point.value }];
  });
}

export function calendarMonthsInclusive(fromKey: string, toKey: string): string[] {
  const from = parsePaidMonth(fromKey);
  const to = parsePaidMonth(toKey);
  if (!from || !to) {
    return [];
  }
  const months: string[] = [];
  let year = from.year;
  let month = from.month;
  while (year < to.year || (year === to.year && month <= to.month)) {
    months.push(paidMonthKey(year, month));
    month += 1;
    if (month === 13) {
      month = 1;
      year += 1;
    }
  }
  return months;
}

export function chartSlots(points: readonly PaidMonthPoint[]): ChartSlot[] {
  if (points.length === 0) {
    return [];
  }
  const byKey = new Map(points.map((point) => [point.key, point.value]));
  const keys = [...byKey.keys()].sort();
  const first = keys[0];
  const last = keys[keys.length - 1];
  if (!first || !last) {
    return [];
  }
  return calendarMonthsInclusive(first, last).map((key) => ({
    key,
    value: byKey.get(key) ?? null,
  }));
}

export function lineSegments(slots: readonly ChartSlot[]): ChartSegment[][] {
  const segments: ChartSegment[][] = [];
  let current: ChartSegment[] = [];
  slots.forEach((slot, index) => {
    if (slot.value == null) {
      if (current.length > 0) {
        segments.push(current);
        current = [];
      }
      return;
    }
    current.push({ key: slot.key, value: slot.value, index });
  });
  if (current.length > 0) {
    segments.push(current);
  }
  return segments;
}

export function nairaFromKobo(amountKobo: number): number {
  return Math.round(amountKobo / 100);
}

export function billionFromKobo(amountKobo: number): number {
  return nairaFromKobo(amountKobo) / BILLION_NAIRA;
}

export function niceBillionMax(maxKobo: number): number {
  const billions = billionFromKobo(maxKobo);
  if (billions <= 0) {
    return 1;
  }
  const padded = billions * 1.12;
  const magnitude = 10 ** Math.floor(Math.log10(padded));
  const step = magnitude >= 100 ? magnitude / 2 : magnitude;
  return Math.ceil(padded / step) * step;
}

export function billionAxisTicks(maxBillion: number): number[] {
  const tickCount = 4;
  return Array.from({ length: tickCount + 1 }, (_, index) => (maxBillion * index) / tickCount);
}

export function formatBillionTick(value: number): string {
  if (Number.isInteger(value)) {
    return String(value);
  }
  return value.toLocaleString("en", { maximumFractionDigits: 1 });
}

export function monthShortLabel(key: string): string {
  const parsed = parsePaidMonth(key);
  if (!parsed) {
    return key;
  }
  return MONTH_SHORT[parsed.month - 1] ?? key;
}

export function yearTicks(slots: readonly ChartSlot[]): YearTick[] {
  if (slots.length === 0) {
    return [];
  }
  const ticks: YearTick[] = [];
  const first = parsePaidMonth(slots[0]?.key ?? "");
  if (first) {
    ticks.push({ key: slots[0].key, label: String(first.year), index: 0 });
  }
  slots.forEach((slot, index) => {
    const parsed = parsePaidMonth(slot.key);
    if (!parsed || parsed.month !== 7) {
      return;
    }
    if (ticks.some((tick) => tick.label === String(parsed.year))) {
      return;
    }
    ticks.push({ key: slot.key, label: String(parsed.year), index });
  });
  const last = parsePaidMonth(slots[slots.length - 1]?.key ?? "");
  if (last && !ticks.some((tick) => tick.label === String(last.year))) {
    ticks.push({
      key: slots[slots.length - 1].key,
      label: String(last.year),
      index: slots.length - 1,
    });
  }
  return ticks;
}

export function showPrintedPointAmounts(yearFilter: string): boolean {
  return yearFilter !== "";
}

export function labelRowForIndex(index: number, printedCount: number): LabelRow {
  if (printedCount <= 6) {
    return "single";
  }
  return index % 2 === 0 ? "high" : "low";
}

export function formatPointAmount(amountKobo: number): string {
  return formatAnalyticsAmount(amountKobo);
}

export function sortedYearOptions(years: readonly number[]): number[] {
  return [...years].sort((left, right) => left - right);
}

export const AMOUNT_LABEL_FONT_PX = 12;
export const CHART_FALLBACK_WIDTH = 920;

export type ChartPad = {
  left: number;
  right: number;
  top: number;
  bottom: number;
};

export type LabelBox = {
  left: number;
  top: number;
  right: number;
  bottom: number;
};

export type PlottedPoint = {
  key: string;
  value: number;
  index: number;
  x: number;
  y: number;
  amount: string;
  month: string;
};

export type PlacedLabel = {
  key: string;
  x: number;
  y: number;
  anchor: "start" | "middle" | "end";
  side: "above" | "below";
  box: LabelBox;
  amount: string;
  rotate: boolean;
};

export type AxisTick = {
  value: number;
  y: number;
  label: string;
};

export type PlottedYearTick = {
  label: string;
  x: number;
};

export type PaymentsChartLayout = {
  width: number;
  height: number;
  pad: ChartPad;
  maxBillion: number;
  ticks: AxisTick[];
  segments: PlottedPoint[][];
  labels: PlacedLabel[];
  yearTicks: PlottedYearTick[];
  printAmounts: boolean;
  rotateMonths: boolean;
  rotateAmounts: boolean;
  monthLabelY: number;
  captionY: number;
  baseline: number;
};

export const ROTATED_MONTH_EXTRA_PX = 52;
export const AXIS_CAPTION_INSET_PX = 8;

export function chartPixelHeight(width: number, printAmounts: boolean): number {
  if (!printAmounts) {
    return width < 480 ? 260 : Math.max(280, Math.round(width * 0.38));
  }
  if (width < 400) {
    return 640;
  }
  if (width < 720) {
    return 400;
  }
  return Math.max(400, Math.round((width * 400) / 920));
}

export function estimateAmountLabelWidth(text: string, fontPx = AMOUNT_LABEL_FONT_PX): number {
  // IBM Plex Sans 12px paints a 16-character naira amount at about 105px and the
  // 18-character December amount at about 115px. The span adds 2px padding each side.
  return Math.ceil(text.length * fontPx * 0.545) + 6;
}

export function isValleyPoint(
  previous: number | null,
  value: number,
  next: number | null,
): boolean {
  return previous != null && next != null && value < previous && value < next;
}

export function boxesOverlap(left: LabelBox, right: LabelBox, gap = 2): boolean {
  return !(
    left.right + gap <= right.left ||
    right.right + gap <= left.left ||
    left.bottom + gap <= right.top ||
    right.bottom + gap <= left.top
  );
}

function inflateBox(box: LabelBox, pad: number): LabelBox {
  return {
    left: box.left - pad,
    top: box.top - pad,
    right: box.right + pad,
    bottom: box.bottom + pad,
  };
}

function pointInBox(x: number, y: number, box: LabelBox): boolean {
  return x >= box.left && x <= box.right && y >= box.top && y <= box.bottom;
}

function segmentsCross(
  ax: number,
  ay: number,
  bx: number,
  by: number,
  cx: number,
  cy: number,
  dx: number,
  dy: number,
): boolean {
  const orient = (px: number, py: number, qx: number, qy: number, rx: number, ry: number) =>
    (qy - py) * (rx - qx) - (qx - px) * (ry - qy);
  const o1 = orient(ax, ay, bx, by, cx, cy);
  const o2 = orient(ax, ay, bx, by, dx, dy);
  const o3 = orient(cx, cy, dx, dy, ax, ay);
  const o4 = orient(cx, cy, dx, dy, bx, by);
  return o1 * o2 < 0 && o3 * o4 < 0;
}

export function segmentHitsBox(
  x1: number,
  y1: number,
  x2: number,
  y2: number,
  box: LabelBox,
): boolean {
  if (pointInBox(x1, y1, box) || pointInBox(x2, y2, box)) {
    return true;
  }
  const edges: [number, number, number, number][] = [
    [box.left, box.top, box.right, box.top],
    [box.right, box.top, box.right, box.bottom],
    [box.right, box.bottom, box.left, box.bottom],
    [box.left, box.bottom, box.left, box.top],
  ];
  return edges.some(([ex1, ey1, ex2, ey2]) => segmentsCross(x1, y1, x2, y2, ex1, ey1, ex2, ey2));
}

export function labelHitsLine(
  label: PlacedLabel,
  segments: readonly (readonly PlottedPoint[])[],
  clearance = 3,
): boolean {
  const box = inflateBox(label.box, clearance);
  return segments.some((segment) =>
    segment.some((point, index) => {
      const next = segment[index + 1];
      if (!next) {
        return false;
      }
      return segmentHitsBox(point.x, point.y, next.x, next.y, box);
    }),
  );
}

function chartPad(width: number, printAmounts: boolean): ChartPad {
  return {
    left: width < 400 ? 42 : 56,
    right: width < 400 ? 12 : 18,
    top: printAmounts ? (width < 400 ? 108 : 64) : 24,
    bottom: printAmounts ? 78 : 46,
  };
}

function xForIndex(index: number, slotCount: number, width: number, pad: ChartPad): number {
  const plotW = width - pad.left - pad.right;
  if (slotCount <= 1) {
    return pad.left + plotW / 2;
  }
  return pad.left + (index * plotW) / (slotCount - 1);
}

function yForKobo(amountKobo: number, maxBillion: number, height: number, pad: ChartPad): number {
  const plotH = height - pad.top - pad.bottom;
  const ratio = maxBillion > 0 ? billionFromKobo(amountKobo) / maxBillion : 0;
  return pad.top + plotH * (1 - Math.min(Math.max(ratio, 0), 1));
}

function labelBox(
  x: number,
  top: number,
  width: number,
  height: number,
  anchor: PlacedLabel["anchor"],
): LabelBox {
  const left = anchor === "start" ? x : anchor === "end" ? x - width : x - width / 2;
  return { left, top, right: left + width, bottom: top + height };
}

function clampLabelX(
  x: number,
  boxWidth: number,
  chartWidth: number,
  preferred: PlacedLabel["anchor"],
): { x: number; anchor: PlacedLabel["anchor"] } {
  const half = boxWidth / 2;
  if (preferred === "start") {
    return { x: Math.min(x, chartWidth - boxWidth - 4), anchor: "start" };
  }
  if (preferred === "end") {
    return { x: Math.max(x, boxWidth + 4), anchor: "end" };
  }
  if (x - half < 4) {
    return { x: 4, anchor: "start" };
  }
  if (x + half > chartWidth - 4) {
    return { x: chartWidth - 4, anchor: "end" };
  }
  return { x, anchor: "middle" };
}

function neighborValues(
  segments: readonly (readonly PlottedPoint[])[],
  key: string,
): { previous: number | null; next: number | null } {
  for (const segment of segments) {
    const index = segment.findIndex((point) => point.key === key);
    if (index >= 0) {
      return {
        previous: segment[index - 1]?.value ?? null,
        next: segment[index + 1]?.value ?? null,
      };
    }
  }
  return { previous: null, next: null };
}

function candidateOffsets(valley: boolean, crowded: boolean, printedIndex: number): number[] {
  const stagger = printedIndex % 2 === 0 ? [28, 46, 64, 82] : [16, 34, 52, 70];
  if (valley) {
    return crowded ? [18, 36, 54, 72, 28, 46] : [18, 36, 28, 46];
  }
  if (crowded) {
    return stagger;
  }
  return printedIndex % 2 === 0 || !crowded ? [28, 46, 16, 64] : [16, 34, 52, 28];
}

function candidateSides(valley: boolean): Array<"above" | "below"> {
  return valley ? ["below", "above"] : ["above", "below"];
}

function makeLabel(input: {
  point: PlottedPoint;
  left: number;
  top: number;
  boxWidth: number;
  labelHeight: number;
  side: "above" | "below";
}): PlacedLabel {
  const box = {
    left: input.left,
    top: input.top,
    right: input.left + input.boxWidth,
    bottom: input.top + input.labelHeight,
  };
  return {
    key: input.point.key,
    x: input.left,
    y: input.top,
    anchor: "start",
    side: input.side,
    box,
    amount: input.point.amount,
    rotate: false,
  };
}

function monthAlignedLeft(
  pointX: number,
  boxWidth: number,
  chartWidth: number,
  printedIndex: number,
  printedCount: number,
): number {
  const minLeft = 4;
  const maxLeft = Math.max(minLeft, chartWidth - boxWidth - 4);
  const preferred =
    printedIndex === 0
      ? pointX
      : printedIndex === printedCount - 1
        ? pointX - boxWidth
        : pointX - boxWidth / 2;
  return Math.min(maxLeft, Math.max(minLeft, preferred));
}

function monthAlignedLefts(
  pointX: number,
  boxWidth: number,
  chartWidth: number,
  printedIndex: number,
  printedCount: number,
): number[] {
  const preferred = monthAlignedLeft(pointX, boxWidth, chartWidth, printedIndex, printedCount);
  const minLeft = 4;
  const maxLeft = Math.max(minLeft, chartWidth - boxWidth - 4);
  const coverMin = Math.max(minLeft, Math.ceil(pointX - boxWidth));
  const coverMax = Math.min(maxLeft, Math.floor(pointX));
  const lefts = new Set<number>();
  const add = (left: number) => {
    const clamped = Math.min(maxLeft, Math.max(minLeft, Math.round(left)));
    if (coverMin <= coverMax && clamped >= coverMin && clamped <= coverMax) {
      lefts.add(clamped);
    }
  };
  add(preferred);
  add(coverMin);
  add(coverMax);
  add(minLeft);
  add(maxLeft);
  if (coverMin <= coverMax) {
    for (let left = coverMin; left <= coverMax; left += 6) {
      add(left);
    }
  }
  return [...lefts].sort((left, right) => Math.abs(left - preferred) - Math.abs(right - preferred));
}

type MonthAlignedDraft = {
  point: PlottedPoint;
  printedIndex: number;
  boxWidth: number;
  lefts: number[];
  valley: boolean;
};

function preferredMonthSides(draft: MonthAlignedDraft): Array<"above" | "below"> {
  if (draft.valley) {
    return ["below", "above"];
  }
  return draft.printedIndex % 2 === 0 ? ["above", "below"] : ["below", "above"];
}

function monthAlignedCandidates(input: {
  draft: MonthAlignedDraft;
  labelHeight: number;
  maxBottom: number;
  maxGap: number;
  placed: readonly PlacedLabel[];
  segments: readonly (readonly PlottedPoint[])[];
}): Array<{ label: PlacedLabel; gap: number }> {
  const found: Array<{ label: PlacedLabel; gap: number }> = [];
  const preferred = preferredMonthSides(input.draft)[0];
  for (const side of preferredMonthSides(input.draft)) {
    for (let gap = 16; gap <= input.maxGap; gap += 4) {
      const top =
        side === "above"
          ? input.draft.point.y - gap - input.labelHeight
          : input.draft.point.y + gap;
      if (top < 4 || top + input.labelHeight > input.maxBottom) {
        continue;
      }
      for (const left of input.draft.lefts) {
        const candidate = makeLabel({
          point: input.draft.point,
          left,
          top,
          boxWidth: input.draft.boxWidth,
          labelHeight: input.labelHeight,
          side,
        });
        const hitsLabel = input.placed.some((other) => boxesOverlap(candidate.box, other.box, 3));
        if (!hitsLabel && !labelHitsLine(candidate, input.segments, 4)) {
          found.push({ label: candidate, gap });
        }
      }
    }
  }
  return found.sort((left, right) => {
    const leftShift = Math.abs(
      (left.label.box.left + left.label.box.right) / 2 - input.draft.point.x,
    );
    const rightShift = Math.abs(
      (right.label.box.left + right.label.box.right) / 2 - input.draft.point.x,
    );
    return (
      left.gap - right.gap ||
      Number(right.label.side === preferred) - Number(left.label.side === preferred) ||
      leftShift - rightShift
    );
  });
}

function besideMonthLeft(
  pointX: number,
  boxWidth: number,
  chartWidth: number,
  printedIndex: number,
  printedCount: number,
): number {
  const minLeft = 4;
  const maxLeft = Math.max(minLeft, chartWidth - boxWidth - 4);
  const preferred =
    printedIndex === 0
      ? pointX
      : printedIndex === printedCount - 1
        ? pointX - boxWidth
        : pointX - boxWidth / 2;
  return Math.min(maxLeft, Math.max(minLeft, Math.round(preferred)));
}

function besideMonthCandidates(input: {
  point: PlottedPoint;
  printedIndex: number;
  printedCount: number;
  boxWidth: number;
  width: number;
  labelHeight: number;
  maxBottom: number;
  maxGap: number;
  maxCenterDx: number;
  segments: readonly (readonly PlottedPoint[])[];
}): Array<{ label: PlacedLabel; gap: number; dx: number; shift: number }> {
  const preferred = besideMonthLeft(
    input.point.x,
    input.boxWidth,
    input.width,
    input.printedIndex,
    input.printedCount,
  );
  const boundDx = Math.abs(preferred + input.boxWidth / 2 - input.point.x);
  const dxLimit = Math.max(input.maxCenterDx, boundDx + 1);
  const found: Array<{ label: PlacedLabel; gap: number; dx: number; shift: number }> = [];
  for (const side of ["above", "below"] as const) {
    for (let gap = 16; gap <= input.maxGap; gap += 4) {
      const top = side === "above" ? input.point.y - gap - input.labelHeight : input.point.y + gap;
      if (top < 4 || top + input.labelHeight > input.maxBottom) {
        continue;
      }
      for (let shift = 0; shift <= 28; shift += 2) {
        for (const rawLeft of shift === 0 ? [preferred] : [preferred - shift, preferred + shift]) {
          const left = Math.min(
            Math.max(4, Math.round(rawLeft)),
            Math.max(4, input.width - input.boxWidth - 4),
          );
          if (left - 1 > input.point.x || input.point.x > left + input.boxWidth + 1) {
            continue;
          }
          const dx = Math.abs(left + input.boxWidth / 2 - input.point.x);
          if (dx > dxLimit) {
            continue;
          }
          const label = makeLabel({
            point: input.point,
            left,
            top,
            boxWidth: input.boxWidth,
            labelHeight: input.labelHeight,
            side,
          });
          if (labelHitsLine(label, input.segments, 4)) {
            continue;
          }
          found.push({ label, gap, dx, shift: Math.abs(left - preferred) });
        }
      }
    }
  }
  const seen = new Set<string>();
  const unique = found.filter((candidate) => {
    const key = `${candidate.label.box.left}|${candidate.label.box.top}|${candidate.label.side}`;
    if (seen.has(key)) {
      return false;
    }
    seen.add(key);
    return true;
  });
  const edge = input.printedIndex === 0 || input.printedIndex === input.printedCount - 1;
  return unique.sort((left, right) =>
    edge
      ? left.shift - right.shift || left.gap - right.gap || left.dx - right.dx
      : left.dx - right.dx || left.gap - right.gap || left.shift - right.shift,
  );
}

function placeNarrowYearSliceLabels(input: {
  points: readonly PlottedPoint[];
  segments: readonly (readonly PlottedPoint[])[];
  width: number;
  maxBottom: number;
}): PlacedLabel[] {
  const labelHeight = AMOUNT_LABEL_FONT_PX + 4;
  const drafts = input.points.map((point, printedIndex) => ({
    point,
    printedIndex,
    boxWidth: estimateAmountLabelWidth(point.amount),
  }));
  const gapLimits = [48, 56, 64, 72];
  for (const maxGap of gapLimits) {
    const pool = new Map(
      drafts.map((draft) => [
        draft.point.key,
        besideMonthCandidates({
          point: draft.point,
          printedIndex: draft.printedIndex,
          printedCount: input.points.length,
          boxWidth: draft.boxWidth,
          width: input.width,
          labelHeight,
          maxBottom: input.maxBottom,
          maxGap,
          maxCenterDx: 12,
          segments: input.segments,
        }),
      ]),
    );
    if ([...pool.values()].some((candidates) => candidates.length === 0)) {
      continue;
    }
    const budget = { left: 160000 };
    const found: { labels: PlacedLabel[] | null } = { labels: null };
    const openFor = (
      draft: (typeof drafts)[number],
      placed: readonly PlacedLabel[],
    ): Array<{ label: PlacedLabel; gap: number; dx: number; shift: number }> =>
      (pool.get(draft.point.key) ?? []).filter(
        (candidate) => !placed.some((other) => boxesOverlap(candidate.label.box, other.box, 3)),
      );
    const search = (placed: readonly PlacedLabel[]): void => {
      if (found.labels || budget.left <= 0) {
        return;
      }
      budget.left -= 1;
      if (placed.length >= drafts.length) {
        found.labels = [...placed];
        return;
      }
      const remaining = drafts.filter(
        (draft) => !placed.some((label) => label.key === draft.point.key),
      );
      let chosenDraft: (typeof drafts)[number] | null = null;
      let chosenOpen: Array<{ label: PlacedLabel; gap: number; dx: number; shift: number }> = [];
      for (const draft of remaining) {
        const open = openFor(draft, placed);
        if (open.length === 0) {
          return;
        }
        if (!chosenDraft || open.length < chosenOpen.length) {
          chosenDraft = draft;
          chosenOpen = open;
        }
      }
      for (const candidate of chosenOpen) {
        search([...placed, candidate.label]);
        if (found.labels) {
          return;
        }
      }
    };
    search([]);
    if (found.labels) {
      const placed = found.labels;
      return input.points
        .map((point) => placed.find((label) => label.key === point.key))
        .filter((label): label is PlacedLabel => label != null);
    }
  }
  return [];
}

function placeMonthAlignedYearSliceLabels(input: {
  points: readonly PlottedPoint[];
  segments: readonly (readonly PlottedPoint[])[];
  width: number;
  maxBottom: number;
}): PlacedLabel[] {
  const labelHeight = AMOUNT_LABEL_FONT_PX + 4;
  const drafts = input.points.map((point, printedIndex) => {
    const neighbors = neighborValues(input.segments, point.key);
    const boxWidth = estimateAmountLabelWidth(point.amount);
    return {
      point,
      printedIndex,
      boxWidth,
      lefts: monthAlignedLefts(point.x, boxWidth, input.width, printedIndex, input.points.length),
      valley: isValleyPoint(neighbors.previous, point.value, neighbors.next),
    };
  });
  const gapLimits = [36, 48, 64, 80, 104, 140];
  for (const maxGap of gapLimits) {
    const pool = new Map(
      drafts.map((draft) => [
        draft.point.key,
        monthAlignedCandidates({
          draft,
          labelHeight,
          maxBottom: input.maxBottom,
          maxGap,
          placed: [],
          segments: input.segments,
        }),
      ]),
    );
    if ([...pool.values()].some((candidates) => candidates.length === 0)) {
      continue;
    }
    const order = [...drafts].sort(
      (left, right) =>
        (pool.get(left.point.key)?.length ?? 0) - (pool.get(right.point.key)?.length ?? 0) ||
        left.point.x - right.point.x,
    );
    const best = {
      labels: null as PlacedLabel[] | null,
      maxGap: Number.POSITIVE_INFINITY,
    };
    const budget = { left: 250000 };
    const search = (index: number, placed: readonly PlacedLabel[], currentMax: number): void => {
      if (budget.left <= 0 || currentMax >= best.maxGap) {
        return;
      }
      budget.left -= 1;
      if (index >= order.length) {
        best.labels = [...placed];
        best.maxGap = currentMax;
        return;
      }
      const draft = order[index];
      if (!draft) {
        return;
      }
      const candidates = (pool.get(draft.point.key) ?? []).filter(
        (candidate) =>
          candidate.gap < best.maxGap &&
          !placed.some((other) => boxesOverlap(candidate.label.box, other.box, 3)),
      );
      for (const candidate of candidates) {
        search(index + 1, [...placed, candidate.label], Math.max(currentMax, candidate.gap));
        if (best.maxGap <= 20) {
          return;
        }
      }
    };
    search(0, [], 0);
    if (best.labels) {
      const placed = best.labels;
      return input.points
        .map((point) => placed.find((label) => label.key === point.key))
        .filter((label): label is PlacedLabel => label != null);
    }
  }
  return [];
}

function labelCoversPointX(label: PlacedLabel, point: PlottedPoint, slack = 2): boolean {
  return label.box.left - slack <= point.x && point.x <= label.box.right + slack;
}

function candidateScore(
  candidate: PlacedLabel,
  point: PlottedPoint,
  placed: readonly PlacedLabel[],
  segments: readonly (readonly PlottedPoint[])[],
): number {
  const hitsLine = labelHitsLine(candidate, segments, 5);
  const hitsLabel = placed.some((other) => boxesOverlap(candidate.box, other.box, 4));
  const horizontal = Math.abs((candidate.box.left + candidate.box.right) / 2 - point.x);
  const vertical =
    candidate.side === "above" ? point.y - candidate.box.bottom : candidate.box.top - point.y;
  const awayFromMonth = labelCoversPointX(candidate, point) ? 0 : 200;
  return (
    (hitsLine ? 100 : 0) +
    (hitsLabel ? 40 : 0) +
    awayFromMonth +
    horizontal / 80 +
    Math.max(vertical, 0) / 40
  );
}

function candidateFits(score: number): boolean {
  return score < 40;
}

export function placeYearSliceLabels(input: {
  points: readonly PlottedPoint[];
  segments: readonly (readonly PlottedPoint[])[];
  width: number;
  height: number;
  pad: ChartPad;
  maxBottom?: number;
}): PlacedLabel[] {
  const maxBottom = input.maxBottom ?? input.height - 36;
  const crowded =
    input.points.length > 1 &&
    (input.width - input.pad.left - input.pad.right) / (input.points.length - 1) <
      estimateAmountLabelWidth("₦000,000,000,000");
  if (crowded && input.width < 400) {
    const narrow = placeNarrowYearSliceLabels({
      points: input.points,
      segments: input.segments,
      width: input.width,
      maxBottom,
    });
    if (narrow.length === input.points.length) {
      return narrow;
    }
  }
  if (crowded) {
    return placeMonthAlignedYearSliceLabels({
      points: input.points,
      segments: input.segments,
      width: input.width,
      maxBottom,
    });
  }
  const placed: PlacedLabel[] = [];
  const labelHeight = AMOUNT_LABEL_FONT_PX + 4;

  input.points.forEach((point, printedIndex) => {
    const boxWidth = estimateAmountLabelWidth(point.amount);
    const neighbors = neighborValues(input.segments, point.key);
    const valley = isValleyPoint(neighbors.previous, point.value, neighbors.next);
    const preferredAnchor: PlacedLabel["anchor"] =
      printedIndex === 0 ? "start" : printedIndex === input.points.length - 1 ? "end" : "middle";
    let best: PlacedLabel | null = null;
    let bestScore = Number.POSITIVE_INFINITY;

    const consider = (candidate: PlacedLabel) => {
      const score = candidateScore(candidate, point, placed, input.segments);
      if (score < bestScore) {
        best = candidate;
        bestScore = score;
      }
      return candidateFits(score);
    };

    {
      const shifts = [0, -20, 20];
      for (const side of candidateSides(valley)) {
        for (const offset of candidateOffsets(valley, false, printedIndex)) {
          const top = side === "above" ? point.y - offset - labelHeight : point.y + offset;
          if (top < 4 || top + labelHeight > maxBottom) {
            continue;
          }
          for (const shift of shifts) {
            const clamped = clampLabelX(
              point.x + shift,
              boxWidth,
              input.width,
              shift === 0 ? preferredAnchor : "middle",
            );
            const box = labelBox(clamped.x, top, boxWidth, labelHeight, clamped.anchor);
            const candidate: PlacedLabel = {
              key: point.key,
              x: clamped.x,
              y: top,
              anchor: clamped.anchor,
              side,
              box,
              amount: point.amount,
              rotate: false,
            };
            if (consider(candidate)) {
              placed.push(candidate);
              return;
            }
          }
        }
      }
    }
    if (best) {
      placed.push(best);
    }
  });
  return placed;
}

export function placeFocusCallout(input: {
  point: PlottedPoint;
  width: number;
  height: number;
  text: string;
}): { left: number; top: number } {
  const boxWidth = estimateAmountLabelWidth(input.text) + 12;
  const boxHeight = 36;
  const preferLeft = input.point.x > input.width * 0.62;
  let left = preferLeft ? input.point.x - boxWidth - 10 : input.point.x + 10;
  left = Math.min(Math.max(left, 8), input.width - boxWidth - 8);
  let top = input.point.y - boxHeight - 10;
  if (top < 8) {
    top = Math.min(input.point.y + 12, input.height - boxHeight - 8);
  }
  return { left, top };
}

export function layoutPaymentsChart(input: {
  points: readonly { key: string; value: number | null }[];
  yearFilter: string;
  width: number;
  height?: number;
}): PaymentsChartLayout {
  const stored = storedPaidMonthPoints(input.points);
  const slots = chartSlots(stored);
  const segments = lineSegments(slots);
  const printAmounts = showPrintedPointAmounts(input.yearFilter);
  const width = Math.max(input.width, 240);
  const basePad = chartPad(width, printAmounts);
  const printedCount = segments.flat().length;
  const monthSlot =
    printedCount > 1 ? (width - basePad.left - basePad.right) / (printedCount - 1) : width;
  const rotateMonths = printAmounts && monthSlot < 36;
  const rotateAmounts = false;
  const extraBottom = rotateMonths ? ROTATED_MONTH_EXTRA_PX : 0;
  const height = (input.height ?? chartPixelHeight(width, printAmounts)) + extraBottom;
  const pad = { ...basePad, bottom: basePad.bottom + extraBottom };
  const maxKobo = Math.max(0, ...stored.map((point) => point.value));
  const maxBillion = niceBillionMax(maxKobo);
  const plotted = segments.map((segment) =>
    segment.map((point) => ({
      key: point.key,
      value: point.value,
      index: point.index,
      x: xForIndex(point.index, slots.length, width, pad),
      y: yForKobo(point.value, maxBillion, height, pad),
      amount: formatPointAmount(point.value),
      month: monthShortLabel(point.key),
    })),
  );
  const printed = plotted.flat();
  const baseline = height - pad.bottom;
  const monthLabelY = rotateMonths ? baseline + 50 : height - 28;
  return {
    width,
    height,
    pad,
    maxBillion,
    ticks: billionAxisTicks(maxBillion).map((tick) => ({
      value: tick,
      y: yForKobo(tick * 1_000_000_000 * 100, maxBillion, height, pad),
      label: formatBillionTick(tick),
    })),
    segments: plotted,
    labels: printAmounts
      ? placeYearSliceLabels({
          points: printed,
          segments: plotted,
          width,
          height,
          pad,
          maxBottom: baseline - 4,
        })
      : [],
    yearTicks: printAmounts
      ? []
      : yearTicks(slots).map((tick) => ({
          label: tick.label,
          x: xForIndex(tick.index, slots.length, width, pad),
        })),
    printAmounts,
    rotateMonths,
    rotateAmounts,
    monthLabelY,
    captionY: height - AXIS_CAPTION_INSET_PX,
    baseline,
  };
}
