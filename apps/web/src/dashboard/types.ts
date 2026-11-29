import type { ModelMeasure } from "../api";

export type WidgetData = { columns: string[]; rows: unknown[][] } | { error: string };

export interface FilterState {
  values?: (string | number | boolean)[];
  from?: string;
  to?: string;
}

export type MeasureLookup = (datasetId: string, name: string) => ModelMeasure | undefined;
