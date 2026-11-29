import type { BarWidget, LineWidget, Theme } from "@storey/dashboard-spec";
import { lazy, Suspense, useMemo, useState } from "react";

import type { ChartOption } from "../Chart";
import { formatValue, type MeasureFormat } from "../format";
import { colors } from "../theme";

const Chart = lazy(() =>
  import("../Chart").then(
    ({ Chart }) => ({ default: Chart }),
    () => ({
      default: () => (
        <p role="status" className="text-sm">
          Chart unavailable. You can still view the data as a table.
        </p>
      ),
    }),
  ),
);

function DataTable({
  columns,
  rows,
  caption,
  fmts,
}: {
  columns: string[];
  rows: unknown[][];
  caption: string;
  fmts: (MeasureFormat | undefined)[];
}) {
  return (
    <div className="h-full overflow-auto">
      <table className="w-full text-left text-sm">
        <caption className="sr-only">{caption}</caption>
        <thead className="sticky top-0" style={{ background: "var(--dash-surface)" }}>
          <tr>
            {columns.map((c) => (
              <th key={c} scope="col" className="px-2 py-1 font-medium">
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-t" style={{ borderColor: "var(--dash-grid)" }}>
              {r.map((v, j) => (
                <td
                  key={j}
                  className={`px-2 py-1 ${typeof v === "number" ? "text-right tabular-nums" : ""}`}
                >
                  {j === 0 ? formatValue(v) : formatValue(v, fmts[j - 1])}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export { DataTable };

/**
 * Bar and line charts per the dataviz mark specs: fixed palette order, thin marks,
 * 4px rounded data ends, 2px lines, recessive grid, legend for 2+ series, hover
 * tooltips, and a visible table view (relief for low-contrast light slots).
 */
export function SeriesChart({
  widget,
  columns,
  rows,
  theme,
  fmts,
}: {
  widget: BarWidget | LineWidget;
  columns: string[];
  rows: unknown[][];
  theme: Theme;
  fmts: (MeasureFormat | undefined)[];
}) {
  const [asTable, setAsTable] = useState(false);
  const c = colors(theme);
  const measures = columns.slice(1);
  const option = useMemo<ChartOption>(() => {
    const isBar = widget.type === "bar";
    const horizontal = isBar && widget.orientation === "horizontal";
    const categories = rows.map((r) => String(r[0] ?? "—"));
    const axisText = { color: c.textSecondary, fontSize: 11 };
    const category = {
      type: "category",
      data: categories,
      axisLabel: axisText,
      axisLine: { lineStyle: { color: c.grid } },
      axisTick: { show: false },
    };
    const value = {
      type: "value",
      axisLabel: { ...axisText, formatter: (v: number) => formatValue(v, fmts[0], true) },
      splitLine: { lineStyle: { color: c.grid } },
    };
    return {
      color: [...c.series],
      textStyle: { fontFamily: "inherit" },
      grid: {
        left: 8,
        right: 16,
        top: measures.length > 1 ? 32 : 12,
        bottom: 8,
        containLabel: true,
      },
      legend: measures.length > 1 ? { top: 0, textStyle: { color: c.textSecondary } } : undefined,
      tooltip: {
        trigger: "axis",
        axisPointer: { type: isBar ? "shadow" : "line" },
        valueFormatter: (v: number) => formatValue(v, fmts[0]),
      },
      xAxis: horizontal ? value : category,
      yAxis: horizontal ? category : value,
      series: measures.map((name, i) =>
        isBar
          ? {
              name,
              type: "bar",
              stack: widget.stacked ? "total" : undefined,
              data: rows.map((r) => r[i + 1]),
              barMaxWidth: 32,
              barGap: "10%",
              itemStyle: {
                borderRadius:
                  widget.stacked && i < measures.length - 1
                    ? 0
                    : horizontal
                      ? [0, 4, 4, 0]
                      : [4, 4, 0, 0],
                borderColor: c.surface,
                borderWidth: 2,
              },
            }
          : {
              name,
              type: "line",
              data: rows.map((r) => r[i + 1]),
              lineStyle: { width: 2 },
              symbol: "circle",
              symbolSize: 8,
              showSymbol: false,
              emphasis: { focus: "series" },
            },
      ),
    };
  }, [widget, rows, measures, c, fmts]);
  return (
    <div className="flex h-full flex-col">
      <div className="flex justify-end">
        <button
          type="button"
          aria-pressed={asTable}
          onClick={() => setAsTable((t) => !t)}
          className="rounded px-2 py-0.5 text-xs underline"
          style={{ color: "var(--dash-text-2)" }}
        >
          {asTable ? "Show as chart" : "Show as table"}
        </button>
      </div>
      <div className="min-h-0 flex-1">
        {asTable ? (
          <DataTable
            columns={columns}
            rows={rows}
            caption={widget.title ?? "Chart data"}
            fmts={fmts}
          />
        ) : (
          <Suspense
            fallback={
              <p role="status" className="text-sm">
                Loading chart…
              </p>
            }
          >
            <Chart
              option={option}
              label={`${widget.title ?? "Chart"}: ${measures.join(", ")} by ${columns[0]}`}
            />
          </Suspense>
        )}
      </div>
    </div>
  );
}
