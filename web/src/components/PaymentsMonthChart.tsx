import { useEffect, useMemo, useRef, useState } from "react";
import type { AnalyticsSeries } from "../api/analytics";
import {
  CHART_FALLBACK_WIDTH,
  layoutPaymentsChart,
  placeFocusCallout,
} from "../analytics/paymentsChart";

export function PaymentsMonthChart({
  series,
  yearFilter,
}: {
  series: AnalyticsSeries;
  yearFilter: string;
}) {
  const wrapRef = useRef<HTMLDivElement | null>(null);
  const [width, setWidth] = useState(CHART_FALLBACK_WIDTH);
  const [activeKey, setActiveKey] = useState<string | null>(null);
  const layout = useMemo(
    () =>
      layoutPaymentsChart({
        points: series.points,
        yearFilter,
        width,
      }),
    [series.points, yearFilter, width],
  );
  const printedPoints = layout.segments.flat();
  const rotateMonths = layout.rotateMonths;
  const active = printedPoints.find((point) => point.key === activeKey) ?? null;
  const focusText = active ? `${active.month} ${active.key.slice(0, 4)} · ${active.amount}` : "";
  const callout =
    active && !layout.printAmounts
      ? placeFocusCallout({
          point: active,
          width: layout.width,
          height: layout.height,
          text: focusText,
        })
      : null;

  useEffect(() => {
    const el = wrapRef.current;
    if (!el) {
      return;
    }
    const applyWidth = (next: number) => {
      if (next > 0) {
        setWidth(Math.floor(next));
      }
    };
    applyWidth(el.clientWidth);
    if (typeof ResizeObserver === "undefined") {
      return;
    }
    const observer = new ResizeObserver((entries) => {
      const entry = entries[0];
      if (entry) {
        applyWidth(entry.contentRect.width);
      }
    });
    observer.observe(el);
    return () => {
      observer.disconnect();
    };
  }, []);

  if (layout.segments.length === 0) {
    return null;
  }

  return (
    <div className="analytics-series" ref={wrapRef} style={{ height: layout.height }}>
      <svg
        className="analytics-series__svg"
        viewBox={`0 0 ${layout.width} ${layout.height}`}
        width={layout.width}
        height={layout.height}
        role="img"
        aria-label="Line and area chart of recorded payments by paid month"
      >
        <text x={layout.pad.left} y={16} className="analytics-series__axis-caption">
          Recorded payments, ₦ billion
        </text>
        {layout.ticks.map((tick) => (
          <g key={`tick-${tick.value}`}>
            <line
              x1={layout.pad.left}
              y1={tick.y}
              x2={layout.width - layout.pad.right}
              y2={tick.y}
              className="analytics-series__grid"
            />
            <text
              x={layout.pad.left - (layout.rotateAmounts ? 16 : 8)}
              y={tick.y + 4}
              className="analytics-series__tick"
              textAnchor="end"
            >
              {tick.label}
            </text>
          </g>
        ))}
        {layout.segments.map((segment) => {
          const first = segment[0];
          const last = segment[segment.length - 1];
          if (!first || !last) {
            return null;
          }
          const line = segment
            .map((point, index) => `${index === 0 ? "M" : "L"} ${point.x} ${point.y}`)
            .join(" ");
          const area = `M ${first.x} ${layout.baseline} ${segment
            .map((point) => `L ${point.x} ${point.y}`)
            .join(" ")} L ${last.x} ${layout.baseline} Z`;
          return (
            <g key={`seg-${first.key}`}>
              <path d={area} className="analytics-series__area" />
              <path d={line} className="analytics-series__line" />
            </g>
          );
        })}
        {layout.labels.map((label) => {
          const point = printedPoints.find((item) => item.key === label.key);
          if (!point) {
            return null;
          }
          const leaderY = label.side === "above" ? label.box.bottom : label.box.top;
          const leaderX = label.rotate
            ? point.x
            : Math.min(Math.max(point.x, label.box.left + 4), label.box.right - 4);
          return (
            <line
              key={`leader-${label.key}`}
              x1={point.x}
              y1={label.side === "above" ? point.y - 6 : point.y + 6}
              x2={leaderX}
              y2={leaderY}
              className="analytics-series__leader"
            />
          );
        })}
        {layout.rotateAmounts
          ? layout.labels.map((label) => {
              const point = printedPoints.find((item) => item.key === label.key);
              if (!point) {
                return null;
              }
              const textX = (label.box.left + label.box.right) / 2;
              const textY = (label.box.top + label.box.bottom) / 2;
              return (
                <text
                  key={`amount-${label.key}`}
                  className="analytics-series__amount-svg"
                  x={textX}
                  y={textY}
                  textAnchor="middle"
                  dominantBaseline="middle"
                  transform={`rotate(-90 ${textX} ${textY})`}
                >
                  {label.amount}
                </text>
              );
            })
          : null}
        {printedPoints.map((point) => (
          <g key={point.key}>
            {layout.printAmounts ? (
              <text
                x={point.x}
                y={layout.monthLabelY}
                className="analytics-series__month"
                textAnchor={rotateMonths ? "end" : "middle"}
                transform={
                  rotateMonths ? `rotate(-55 ${point.x} ${layout.monthLabelY})` : undefined
                }
              >
                {point.month}
              </text>
            ) : null}
            <circle
              cx={point.x}
              cy={point.y}
              r={activeKey === point.key ? 5 : 3.5}
              className="analytics-series__point"
              tabIndex={0}
              role="button"
              aria-label={`${point.month} ${point.key.slice(0, 4)}, ${point.amount}`}
              onMouseEnter={() => setActiveKey(point.key)}
              onMouseLeave={() =>
                setActiveKey((current) => (current === point.key ? null : current))
              }
              onFocus={() => setActiveKey(point.key)}
              onBlur={() => setActiveKey((current) => (current === point.key ? null : current))}
            />
          </g>
        ))}
        {layout.yearTicks.map((tick) => (
          <text
            key={`year-${tick.label}`}
            x={tick.x}
            y={layout.monthLabelY}
            className="analytics-series__month"
            textAnchor="middle"
          >
            {tick.label}
          </text>
        ))}
        <text
          x={(layout.pad.left + layout.width - layout.pad.right) / 2}
          y={layout.captionY}
          className="analytics-series__axis-caption"
          textAnchor="middle"
        >
          Paid month. A missing month breaks the line.
        </text>
      </svg>
      {layout.rotateAmounts
        ? null
        : layout.labels.map((label) => (
            <span
              key={`amount-${label.key}`}
              className="analytics-series__amount"
              style={{
                left: label.box.left,
                top: label.box.top,
                width: label.box.right - label.box.left,
              }}
            >
              {label.amount}
            </span>
          ))}
      {callout && active ? (
        <p
          className="analytics-series__callout"
          role="status"
          style={{ left: callout.left, top: callout.top }}
        >
          {focusText}
        </p>
      ) : null}
    </div>
  );
}
