import { BarChart, LineChart } from "echarts/charts";
import { GridComponent, LegendComponent, TooltipComponent } from "echarts/components";
import * as echarts from "echarts/core";
import { SVGRenderer } from "echarts/renderers";
import { useEffect, useRef } from "react";

echarts.use([BarChart, LineChart, GridComponent, LegendComponent, TooltipComponent, SVGRenderer]);

export type ChartOption = echarts.EChartsCoreOption;

/** Thin wrapper: one ECharts instance per element, resized with its container. */
export function Chart({ option, label }: { option: ChartOption; label: string }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    let chart: echarts.ECharts | undefined;
    try {
      chart = echarts.init(el, undefined, { renderer: "svg" });
      chart.setOption(option, true);
    } catch {
      return; // environments without layout (tests) still get the table view
    }
    const observer =
      typeof ResizeObserver !== "undefined" ? new ResizeObserver(() => chart?.resize()) : null;
    observer?.observe(el);
    return () => {
      observer?.disconnect();
      chart?.dispose();
    };
  }, [option]);
  return <div ref={ref} role="img" aria-label={label} className="h-full min-h-32 w-full" />;
}
