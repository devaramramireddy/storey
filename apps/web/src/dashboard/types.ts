import type { ModelMeasure } from "../api";

export type WidgetData =
  | { columns: string[]; rows: unknown[][] }
  | { error: string }
  /** Published dashboards: nothing left after privacy suppression. */
  | { hidden: true };

export interface FilterState {
  values?: (string | number | boolean)[];
  from?: string;
  to?: string;
}

export type MeasureLookup = (
  datasetId: string,
  name: string,
  widgetId: string,
) => Pick<ModelMeasure, "format" | "decimals" | "currency"> | undefined;
