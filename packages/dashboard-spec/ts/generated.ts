/* Generated from dashboard.schema.json by scripts/generate.mjs. Do not edit. */

export type Widget = KpiWidget | BarWidget | LineWidget | TableWidget | TextWidget | FilterWidget;

/**
 * Storey Dashboard Spec (DSH-1). Data only: no HTML, no scripts.
 */
export interface Dashboard {
  version: 1;
  title: string;
  theme: Theme;
  /**
   * @minItems 1
   * @maxItems 20
   */
  pages: Page[];
}
export interface Theme {
  palette: "storey";
  mode: "light" | "dark";
  font: "inter" | "plex" | "noto-arabic";
}
export interface Page {
  id: string;
  title: string;
  /**
   * @maxItems 50
   */
  widgets: Widget[];
  layout: {
    /**
     * @maxItems 50
     */
    desktop: LayoutItem[];
    /**
     * @maxItems 50
     */
    tablet?: LayoutItem[];
    /**
     * @maxItems 50
     */
    mobile?: LayoutItem[];
  };
}
export interface KpiWidget {
  id: string;
  type: "kpi";
  title?: string;
  /**
   * Empty until a dataset is chosen
   */
  dataset_id: string;
  /**
   * Empty until chosen
   */
  measure: string;
  /**
   * Empty until chosen
   */
  time_field?: string;
  grain?: "day" | "week" | "month" | "quarter" | "year";
  comparison?:
    | {
        kind: "previous_period";
      }
    | {
        kind: "target";
        value: number;
      };
  sparkline?: boolean;
  /**
   * @maxItems 5
   */
  rules?: {
    op: "gt" | "gte" | "lt" | "lte";
    value: number;
    tone: "good" | "warning" | "bad" | "neutral";
  }[];
  style?: {
    icon?: "none" | "money" | "home" | "chart" | "users" | "key" | "building";
    align?: "left" | "center";
    emphasis?: "normal" | "large";
  };
}
export interface BarWidget {
  id: string;
  type: "bar";
  title?: string;
  /**
   * Empty until a dataset is chosen
   */
  dataset_id: string;
  /**
   * @minItems 1
   * @maxItems 5
   */
  measures: string[];
  /**
   * Empty until chosen
   */
  dimension: string;
  grain?: "day" | "week" | "month" | "quarter" | "year";
  stacked?: boolean;
  orientation?: "vertical" | "horizontal";
  sort?: {
    by: string;
    direction: "asc" | "desc";
  };
  limit?: number;
}
export interface LineWidget {
  id: string;
  type: "line";
  title?: string;
  /**
   * Empty until a dataset is chosen
   */
  dataset_id: string;
  /**
   * @minItems 1
   * @maxItems 5
   */
  measures: string[];
  /**
   * Empty until chosen
   */
  time_field: string;
  grain: "day" | "week" | "month" | "quarter" | "year";
}
export interface TableWidget {
  id: string;
  type: "table";
  title?: string;
  /**
   * Empty until a dataset is chosen
   */
  dataset_id: string;
  /**
   * @maxItems 10
   */
  measures?: string[];
  /**
   * @maxItems 5
   */
  dimensions?: string[];
  sort?: {
    by: string;
    direction: "asc" | "desc";
  };
  limit?: number;
}
export interface TextWidget {
  id: string;
  type: "text";
  title?: string;
  markdown: string;
}
export interface FilterWidget {
  id: string;
  type: "filter";
  title?: string;
  /**
   * Empty until a dataset is chosen
   */
  dataset_id: string;
  /**
   * Empty until chosen
   */
  field: string;
  control: "dropdown" | "date_range";
  multiple?: boolean;
}
export interface LayoutItem {
  i: string;
  x: number;
  y: number;
  w: number;
  h: number;
}
