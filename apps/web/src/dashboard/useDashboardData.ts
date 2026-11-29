import { useCallback, useEffect, useState } from "react";

import { useSession } from "../session-context";
import type { FilterState, WidgetData } from "./types";

/** Widget data for one page; refetched when the page, filters or saved revision change. */
export function useDashboardData(
  ws: string,
  id: string,
  pageId: string | undefined,
  revision: number,
) {
  const { api } = useSession();
  const [filters, setFilters] = useState<Record<string, FilterState>>({});
  const key = JSON.stringify([pageId, filters, revision]);
  const [result, setResult] = useState<{ key: string; data: Record<string, WidgetData> }>({
    key: "",
    data: {},
  });

  useEffect(() => {
    if (!pageId) return;
    let active = true;
    api
      .dashboardData(ws, id, pageId, filters)
      .then((r) => active && setResult({ key, data: r.widgets }))
      .catch(() => active && setResult({ key, data: {} }));
    return () => {
      active = false;
    };
  }, [api, ws, id, pageId, filters, key]);

  const data = result.data;
  const loading = result.key !== key;
  const onFilterChange = useCallback(
    (widgetId: string, value: FilterState) => setFilters((f) => ({ ...f, [widgetId]: value })),
    [],
  );
  const loadOptions = useCallback(
    (widgetId: string) => api.filterOptions(ws, id, widgetId),
    [api, ws, id],
  );
  return { data, loading, filters, onFilterChange, loadOptions };
}
