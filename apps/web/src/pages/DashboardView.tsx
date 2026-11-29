import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router";

import type { DashboardRecord } from "../api";
import { measureLookup } from "../dashboard/measures";
import { Renderer } from "../dashboard/Renderer";
import { useDashboardData } from "../dashboard/useDashboardData";
import { canEdit } from "../permissions";
import { useModel, useWorkspace } from "../queries";
import { useSession } from "../session-context";
import { Shell } from "./Shell";
import { ErrorScreen, Loading, secondaryButtonClass } from "./ui";

export default function DashboardView() {
  const { id = "", dashboardId = "" } = useParams();
  const workspace = useWorkspace(id);
  const model = useModel(id);
  const { api } = useSession();
  const [rec, setRec] = useState<DashboardRecord | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [pageId, setPageId] = useState<string | undefined>();
  useEffect(() => {
    api.getDashboard(id, dashboardId).then(setRec).catch(setError);
  }, [api, id, dashboardId]);
  const page = rec?.spec.pages.find((p) => p.id === pageId) ?? rec?.spec.pages[0];
  const { data, loading, filters, onFilterChange, loadOptions } = useDashboardData(
    id,
    dashboardId,
    page?.id,
    rec?.revision ?? 0,
  );
  const measure = useMemo(() => measureLookup(model.data), [model.data]);
  if (error) return <ErrorScreen error={error} />;
  if (workspace.isPending || !rec) return <Loading />;
  if (workspace.isError) return <ErrorScreen error={workspace.error} />;
  return (
    <Shell workspace={workspace.data} wide>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-xl font-semibold">{rec.spec.title}</h2>
        {canEdit(workspace.data) && (
          <Link to={`/w/${id}/dashboards/${dashboardId}/edit`} className={secondaryButtonClass}>
            Edit
          </Link>
        )}
      </div>
      {rec.spec.pages.length > 1 && (
        <div
          role="tablist"
          aria-label="Pages"
          className="flex flex-wrap gap-1 border-b border-slate-200"
        >
          {rec.spec.pages.map((p) => (
            <button
              key={p.id}
              role="tab"
              type="button"
              aria-selected={p.id === page?.id}
              onClick={() => setPageId(p.id)}
              className={`rounded-t px-3 py-1.5 text-sm ${p.id === page?.id ? "bg-white font-medium shadow-sm" : "text-slate-600"}`}
            >
              {p.title}
            </button>
          ))}
        </div>
      )}
      {page && (
        <Renderer
          spec={rec.spec}
          pageId={page.id}
          data={data}
          loading={loading}
          measure={measure}
          filters={filters}
          onFilterChange={onFilterChange}
          loadOptions={loadOptions}
        />
      )}
    </Shell>
  );
}
