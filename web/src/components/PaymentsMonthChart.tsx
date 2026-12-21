import { useMemo, useState } from "react";
import type { AnalyticsSeries } from "../api/analytics";
import {
  billionAxisTicks,
  billionFromKobo,
  chartSlots,
  formatBillionTick,
  formatPointAmount,
  labelRowForIndex,
  lineSegments,
  monthShortLabel,
  niceBillionMax,
  showPrintedPointAmounts,
  storedPaidMonthPoints,
  yearTicks,
} from "../analytics/paymentsChart";

const VIEW_W = 920;
const VIEW_H = 380;
const PAD_L = 64;
const PAD_R = 20;
const PAD_T = 72;
const PAD_B = 52;

function xForIndex(index: number, slotCount: number): number {
  const plotW = VIEW_W - PAD_L - PAD_R;
  if (slotCount <= 1) {
    return PAD_L + plotW / 2;
  }
  return PAD_L + (index * plotW) / (slotCount - 1);
}

function yForKobo(amountKobo: number, maxBillion: number): number {
  const plotH = VIEW_H - PAD_T - PAD_B;
  const ratio = maxBillion > 0 ? billionFromKobo(amountKobo) / maxBillion : 0;
  return PAD_T + plotH * (1 - Math.min(Math.max(ratio, 0), 1));
}

export function PaymentsMonthChart({
  series,
  yearFilter,
}: {
  series: AnalyticsSeries;
  yearFilter: string;
}) {
  const [activeKey, setActiveKey] = useState<string | null>(null);
  const model = useMemo(() => {
    const points = storedPaidMonthPoints(series.points);
    const slots = chartSlots(points);
    const segments = lineSegments(slots);
    const maxKobo = Math.max(0, ...points.map((point) => point.value));
    const maxBillion = niceBillionMax(maxKobo);
    return { points, slots, segments, maxBillion };
  }, [series.points]);

  const printAmounts = showPrintedPointAmounts(yearFilter);
  const printedPoints = model.segments.flat();
  const baseline = VIEW_H - PAD_B;
  const active = printedPoints.find((point) => point.key === activeKey) ?? null;

  if (model.slots.length === 0) {
    return null;
  }

  return (
    <div className="analytics-series">
      <svg
        className="analytics-series__svg"
        viewBox={`0 0 ${VIEW_W} ${VIEW_H}`}
        role="img"
        aria-label="Line and area chart of recorded payments by paid month"
      >
        <text x={PAD_L} y={18} className="analytics-series__axis-caption">
          Recorded payments, ₦ billion
        </text>
        {billionAxisTicks(model.maxBillion).map((tick) => {
          const y = yForKobo(tick * 1_000_000_000 * 100, model.maxBillion);
          return (
            <g key={`tick-${tick}`}>
              <line
                x1={PAD_L}
                y1={y}
                x2={VIEW_W - PAD_R}
                y2={y}
                className="analytics-series__grid"
              />
              <text x={PAD_L - 8} y={y + 4} className="analytics-series__tick" textAnchor="end">
                {formatBillionTick(tick)}
              </text>
            </g>
          );
        })}
        {model.segments.map((segment) => {
          const line = segment
            .map((point, index) => {
              const command = index === 0 ? "M" : "L";
              return `${command} ${xForIndex(point.index, model.slots.length)} ${yForKobo(point.value, model.maxBillion)}`;
            })
            .join(" ");
          const first = segment[0];
          const last = segment[segment.length - 1];
          if (!first || !last) {
            return null;
          }
          const area = `M ${xForIndex(first.index, model.slots.length)} ${baseline} ${segment
            .map(
              (point) =>
                `L ${xForIndex(point.index, model.slots.length)} ${yForKobo(point.value, model.maxBillion)}`,
            )
            .join(" ")} L ${xForIndex(last.index, model.slots.length)} ${baseline} Z`;
          return (
            <g key={`seg-${first.key}`}>
              <path d={area} className="analytics-series__area" />
              <path d={line} className="analytics-series__line" />
            </g>
          );
        })}
        {printedPoints.map((point, printedIndex) => {
          const x = xForIndex(point.index, model.slots.length);
          const y = yForKobo(point.value, model.maxBillion);
          const row = labelRowForIndex(printedIndex, printedPoints.length);
          const labelY = row === "low" ? y - 16 : row === "high" ? y - 34 : y - 28;
          return (
            <g key={point.key}>
              {printAmounts ? (
                <>
                  <line
                    x1={x}
                    y1={y - 6}
                    x2={x}
                    y2={labelY + 4}
                    className="analytics-series__leader"
                  />
                  <text
                    x={x}
                    y={labelY}
                    className="analytics-series__amount"
                    textAnchor={
                      printedIndex === 0
                        ? "start"
                        : printedIndex === printedPoints.length - 1
                          ? "end"
                          : "middle"
                    }
                  >
                    {formatPointAmount(point.value)}
                  </text>
                </>
              ) : null}
              {printAmounts ? (
                <text x={x} y={VIEW_H - 28} className="analytics-series__month" textAnchor="middle">
                  {monthShortLabel(point.key)}
                </text>
              ) : null}
              <circle
                cx={x}
                cy={y}
                r={activeKey === point.key ? 5 : 3.5}
                className="analytics-series__point"
                tabIndex={0}
                role="button"
                aria-label={`${monthShortLabel(point.key)} ${point.key.slice(0, 4)}, ${formatPointAmount(point.value)}`}
                onMouseEnter={() => setActiveKey(point.key)}
                onMouseLeave={() =>
                  setActiveKey((current) => (current === point.key ? null : current))
                }
                onFocus={() => setActiveKey(point.key)}
                onBlur={() => setActiveKey((current) => (current === point.key ? null : current))}
              />
            </g>
          );
        })}
        {!printAmounts
          ? yearTicks(model.slots).map((tick) => (
              <text
                key={`year-${tick.label}`}
                x={xForIndex(tick.index, model.slots.length)}
                y={VIEW_H - 28}
                className="analytics-series__month"
                textAnchor="middle"
              >
                {tick.label}
              </text>
            ))
          : null}
        <text
          x={(PAD_L + VIEW_W - PAD_R) / 2}
          y={VIEW_H - 8}
          className="analytics-series__axis-caption"
          textAnchor="middle"
        >
          Paid month. A missing month breaks the line.
        </text>
      </svg>
      {!printAmounts && active ? (
        <p className="analytics-series__focus" role="status">
          {monthShortLabel(active.key)} {active.key.slice(0, 4)} · {formatPointAmount(active.value)}
        </p>
      ) : null}
    </div>
  );
}
