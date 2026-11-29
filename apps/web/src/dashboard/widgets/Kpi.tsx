import { STATUS, type KpiWidget } from "@storey/dashboard-spec";

import { formatChange, formatValue, type MeasureFormat } from "../format";

const TONES = {
  good: { label: "On track", color: STATUS.good, icon: "M5 10l3 3 7-7" },
  warning: { label: "Watch", color: STATUS.warning, icon: "M10 5v6M10 14v1" },
  bad: { label: "Off track", color: STATUS.bad, icon: "M6 6l8 8M14 6l-8 8" },
} as const;

function tone(widget: KpiWidget, value: number) {
  for (const rule of widget.rules ?? []) {
    const hit =
      (rule.op === "gt" && value > rule.value) ||
      (rule.op === "gte" && value >= rule.value) ||
      (rule.op === "lt" && value < rule.value) ||
      (rule.op === "lte" && value <= rule.value);
    if (hit) return rule.tone;
  }
  return null;
}

function Sparkline({ values }: { values: number[] }) {
  if (values.length < 2) return null;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const points = values
    .map((v, i) => `${(i / (values.length - 1)) * 100},${28 - ((v - min) / span) * 24}`)
    .join(" ");
  return (
    <svg viewBox="0 0 100 30" className="h-8 w-full" aria-hidden="true" preserveAspectRatio="none">
      <polyline
        points={points}
        fill="none"
        stroke="var(--dash-series-1, #2a78d6)"
        strokeWidth={2}
        vectorEffect="non-scaling-stroke"
      />
    </svg>
  );
}

export function Kpi({
  widget,
  rows,
  fmt,
}: {
  widget: KpiWidget;
  rows: unknown[][];
  fmt?: MeasureFormat;
}) {
  const timed = !!(widget.time_field && widget.grain);
  const current = Number((timed ? rows[0]?.[1] : rows[0]?.[0]) ?? NaN);
  const previous = timed ? Number(rows[1]?.[1] ?? NaN) : NaN;
  const hasValue = Number.isFinite(current);
  const t = hasValue ? tone(widget, current) : null;
  const comparison = widget.comparison;
  let compareText: string | null = null;
  let direction: "up" | "down" | "flat" = "flat";
  if (hasValue && comparison) {
    const base = comparison.kind === "target" ? comparison.value : previous;
    if (Number.isFinite(base)) {
      const { abs, pct } = formatChange(current, base);
      direction = abs > 0 ? "up" : abs < 0 ? "down" : "flat";
      const sign = abs > 0 ? "+" : abs < 0 ? "−" : "";
      const pctText = pct === null ? "" : ` (${sign}${Math.abs(pct * 100).toFixed(1)}%)`;
      const label =
        comparison.kind === "target" ? "vs target" : `vs previous ${widget.grain ?? "period"}`;
      compareText = `${sign}${formatValue(Math.abs(abs), fmt, true)}${pctText} ${label}`;
    }
  }
  const sparkValues =
    widget.sparkline && timed
      ? rows
          .map((r) => Number(r[1]))
          .filter(Number.isFinite)
          .reverse()
      : [];
  const large = widget.style?.emphasis !== "normal";
  return (
    <div
      className={`flex h-full flex-col justify-between gap-1 ${widget.style?.align === "center" ? "items-center text-center" : ""}`}
    >
      <p className={`${large ? "text-3xl" : "text-2xl"} font-semibold tabular-nums`}>
        {hasValue ? formatValue(current, fmt, true) : "—"}
      </p>
      {compareText && (
        <p className="text-sm" style={{ color: "var(--dash-text-2)" }}>
          <span aria-hidden="true">
            {direction === "up" ? "▲ " : direction === "down" ? "▼ " : ""}
          </span>
          <span className="sr-only">
            {direction === "up" ? "Up " : direction === "down" ? "Down " : ""}
          </span>
          {compareText}
        </p>
      )}
      {t && t !== "neutral" && (
        <p className="flex items-center gap-1 text-sm font-medium">
          <svg viewBox="0 0 20 20" className="h-4 w-4" aria-hidden="true">
            <circle cx="10" cy="10" r="9" fill={TONES[t].color} />
            <path
              d={TONES[t].icon}
              stroke="#fff"
              strokeWidth={2}
              fill="none"
              strokeLinecap="round"
            />
          </svg>
          {TONES[t].label}
        </p>
      )}
      {sparkValues.length > 1 && <Sparkline values={sparkValues} />}
    </div>
  );
}
