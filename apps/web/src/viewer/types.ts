import type { Theme } from "@storey/dashboard-spec";

import type { MeasureFormat } from "../dashboard/format";
import type { WidgetData } from "../dashboard/types";

export interface PublishedPage {
  id: string;
  title: string;
  layout: { desktop: { i: string; x: number; y: number; w: number; h: number }[] };
  widgets: ({ id: string; type: string; title?: string } & Record<string, unknown>)[];
  filters: Record<string, { key: string; label: string }[]>;
  formats: Record<string, Record<string, MeasureFormat>>;
  results: Record<string, Record<string, WidgetData>>;
}

export interface PublishedDashboardData {
  title: string;
  theme: Theme;
  pages: PublishedPage[];
  published_at?: string | null;
  k?: number;
  suppressed?: boolean;
  chat_enabled?: boolean;
}

/** Same as storey_api.extract.combination_key: sorted, "All" choices omitted. */
export function combinationKey(choices: Record<string, string>): string {
  const parts = Object.entries(choices)
    .filter(([, key]) => key !== "all")
    .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
    .map(([fid, key]) => `${fid}=${key}`);
  return parts.join("|") || "all";
}
