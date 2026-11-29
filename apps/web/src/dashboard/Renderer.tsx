import type { Dashboard, LayoutItem, Widget } from "@storey/dashboard-spec";
import { useEffect, type ReactNode } from "react";
import { ResponsiveGridLayout, useContainerWidth, type Layout } from "react-grid-layout";
import "react-grid-layout/css/styles.css";

import { BREAKPOINTS, COLS, layoutsFor, type BreakpointName } from "./layout";
import { Markdown } from "./markdown";
import { loadFont, themeStyle } from "./theme";
import type { FilterState, MeasureLookup, WidgetData } from "./types";
import { Filter, type OptionsLoader } from "./widgets/Filter";
import { Kpi } from "./widgets/Kpi";
import { DataTable, SeriesChart } from "./widgets/Series";

function fieldsOf(widget: Widget): string[] {
  if (widget.type === "kpi") return [widget.measure];
  if (widget.type === "bar" || widget.type === "line") return widget.measures;
  if (widget.type === "table") return widget.measures ?? [];
  return [];
}

export interface RendererProps {
  spec: Dashboard;
  pageId: string;
  data: Record<string, WidgetData | undefined>;
  loading?: boolean;
  measure: MeasureLookup;
  filters: Record<string, FilterState>;
  onFilterChange: (widgetId: string, value: FilterState) => void;
  loadOptions: OptionsLoader;
  editor?: {
    selected: string | null;
    onSelect: (widgetId: string) => void;
    onLayoutChange: (layouts: Record<BreakpointName, LayoutItem[]>) => void;
  };
}

function Body({ widget, props }: { widget: Widget; props: RendererProps }): ReactNode {
  if (widget.type === "text") return <Markdown source={widget.markdown} />;
  if (widget.type === "filter") {
    if (!widget.field)
      return (
        <p className="text-sm" style={{ color: "var(--dash-text-2)" }}>
          Choose a field for this filter
        </p>
      );
    return (
      <Filter
        widget={widget}
        value={props.filters[widget.id]}
        onChange={(v) => props.onFilterChange(widget.id, v)}
        loadOptions={props.loadOptions}
      />
    );
  }
  const d = props.data[widget.id];
  if (!d)
    return (
      <p role="status" className="text-sm" style={{ color: "var(--dash-text-2)" }}>
        {props.loading ? "Loading…" : ""}
      </p>
    );
  if ("error" in d)
    return (
      <p className="text-sm" style={{ color: "var(--dash-text-2)" }}>
        {d.error}
      </p>
    );
  if (d.rows.length === 0)
    return (
      <p className="text-sm" style={{ color: "var(--dash-text-2)" }}>
        No data for these filters
      </p>
    );
  const fmts = fieldsOf(widget).map((m) =>
    "dataset_id" in widget ? props.measure(widget.dataset_id, m) : undefined,
  );
  if (widget.type === "kpi") return <Kpi widget={widget} rows={d.rows} fmt={fmts[0]} />;
  if (widget.type === "table") {
    const dims = widget.dimensions?.length ?? 0;
    const tableFmts = [...Array(Math.max(0, dims - 1)).fill(undefined), ...fmts];
    return (
      <DataTable
        columns={d.columns}
        rows={d.rows}
        caption={widget.title ?? "Table"}
        fmts={tableFmts}
      />
    );
  }
  return (
    <SeriesChart
      widget={widget}
      columns={d.columns}
      rows={d.rows}
      theme={props.spec.theme}
      fmts={fmts}
    />
  );
}

export function Renderer(props: RendererProps) {
  const { spec, pageId, editor } = props;
  const page = spec.pages.find((p) => p.id === pageId) ?? spec.pages[0];
  const { width, containerRef } = useContainerWidth();
  useEffect(() => loadFont(spec.theme), [spec.theme]);
  if (!page) return null;
  const layouts = layoutsFor(page);
  return (
    <div
      ref={containerRef}
      style={themeStyle(spec.theme)}
      className="min-h-full rounded-lg p-2"
      data-testid="dashboard"
    >
      {page.widgets.length === 0 && (
        <p className="p-8 text-center" style={{ color: "var(--dash-text-2)" }}>
          {editor ? "Add a widget from the left to start." : "This page is empty."}
        </p>
      )}
      <ResponsiveGridLayout
        width={width || 1200}
        layouts={layouts}
        breakpoints={BREAKPOINTS}
        cols={COLS}
        rowHeight={72}
        margin={[12, 12]}
        dragConfig={{ enabled: !!editor, cancel: "button,select,input,textarea,a" }}
        resizeConfig={{ enabled: !!editor }}
        onLayoutChange={(_: Layout, all: Partial<Record<BreakpointName, Layout>>) => {
          if (!editor) return;
          const strip = (l?: Layout) => (l ?? []).map(({ i, x, y, w, h }) => ({ i, x, y, w, h }));
          editor.onLayoutChange({ lg: strip(all.lg), md: strip(all.md), sm: strip(all.sm) });
        }}
      >
        {page.widgets.map((w) => (
          <section
            key={w.id}
            aria-label={w.title || w.type}
            onClick={editor ? () => editor.onSelect(w.id) : undefined}
            className={`flex flex-col overflow-hidden rounded-lg border p-3 ${editor?.selected === w.id ? "ring-2 ring-offset-1" : ""}`}
            style={{ borderColor: "var(--dash-grid)", background: "var(--dash-surface)" }}
          >
            {w.title && w.type !== "filter" && (
              <h3 className="mb-1 text-sm font-medium" style={{ color: "var(--dash-text-2)" }}>
                {w.title}
              </h3>
            )}
            <div className="min-h-0 flex-1">
              <Body widget={w} props={props} />
            </div>
          </section>
        ))}
      </ResponsiveGridLayout>
    </div>
  );
}
