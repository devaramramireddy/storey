import type { ModelMeasure } from "../api";

export type MeasureFormat = Pick<ModelMeasure, "format" | "decimals" | "currency">;

const fixed = (n: number, d: number) =>
  n.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });

/** Format a measure value the way its definition says (SEM-2). */
export function formatValue(value: unknown, fmt?: MeasureFormat, compact = false): string {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value !== "number") return String(value);
  const d = fmt?.decimals ?? 0;
  if (fmt?.format === "percent") return `${fixed(value * 100, d)}%`;
  const body =
    compact && Math.abs(value) >= 1_000_000
      ? new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 }).format(
          value,
        )
      : fixed(value, d);
  return fmt?.format === "currency" ? `${fmt.currency ?? "AED"} ${body}` : body;
}

export function formatChange(
  current: number,
  previous: number,
): { abs: number; pct: number | null } {
  return {
    abs: current - previous,
    pct: previous === 0 ? null : (current - previous) / Math.abs(previous),
  };
}
