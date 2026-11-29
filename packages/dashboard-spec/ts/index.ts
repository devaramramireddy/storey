import type { Dashboard, Page, Widget } from "./generated";

export type * from "./generated";

export type WidgetType = Widget["type"];
export type LayoutItem = Page["layout"]["desktop"][number];

/**
 * Categorical palette (dataviz reference instance), validated with the dataviz
 * validator in both modes: assign in this fixed order, never cycled.
 * Light slots 3, 4 and 5 are below 3:1 on the light surface, so every chart
 * offers a visible table view (the relief rule).
 */
export const PALETTES = {
  storey: {
    light: {
      surface: "#fcfcfb",
      text: "#0b0b0b",
      textSecondary: "#52514e",
      grid: "#e6e5e1",
      series: ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"],
    },
    dark: {
      surface: "#1a1a19",
      text: "#f0efec",
      textSecondary: "#c3c2b7",
      grid: "#383835",
      series: ["#3987e5", "#d95926", "#199e70", "#c98500", "#d55181", "#0ca30c", "#9085e9", "#e66767"],
    },
  },
} as const;

/** Status colours are reserved for KPI tones and always ship with an icon and a label. */
export const STATUS = {
  good: "#0ca30c",
  warning: "#fab219",
  bad: "#d03b3b",
} as const;

let counter = 0;
export function newId(prefix: string): string {
  counter += 1;
  return `${prefix}${Date.now().toString(36)}${counter.toString(36)}`.slice(0, 40);
}

export function emptyPage(title = "Page 1"): Page {
  return { id: newId("p"), title, widgets: [], layout: { desktop: [] } };
}

export function emptyDashboard(title: string): Dashboard {
  return {
    version: 1,
    title,
    theme: { palette: "storey", mode: "light", font: "inter" },
    pages: [emptyPage()],
  };
}

export const DEFAULT_SIZE: Record<WidgetType, { w: number; h: number }> = {
  kpi: { w: 3, h: 2 },
  bar: { w: 6, h: 4 },
  line: { w: 6, h: 4 },
  table: { w: 6, h: 5 },
  text: { w: 4, h: 2 },
  filter: { w: 3, h: 1 },
};

/** A new widget with sensible defaults; data fields are filled in the properties panel. */
export function newWidget(type: WidgetType, datasetId = ""): Widget {
  const id = newId("w");
  switch (type) {
    case "kpi":
      return { id, type, dataset_id: datasetId, measure: "", sparkline: false, rules: [] };
    case "bar":
      return {
        id, type, dataset_id: datasetId, measures: [""], dimension: "", stacked: false,
        orientation: "vertical", limit: 10,
      };
    case "line":
      return { id, type, dataset_id: datasetId, measures: [""], time_field: "", grain: "month" };
    case "table":
      return { id, type, dataset_id: datasetId, measures: [], dimensions: [], limit: 100 };
    case "text":
      return { id, type, markdown: "## Heading\n\nWrite something here." };
    case "filter":
      return { id, type, dataset_id: datasetId, field: "", control: "dropdown", multiple: true };
  }
}
