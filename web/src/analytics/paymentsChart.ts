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
