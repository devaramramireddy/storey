import { Link, useParams } from "react-router";

import { useDatasets, useWorkspace } from "../queries";
import { canEdit, canReadData } from "../permissions";
import { Shell } from "./Shell";
import { buttonClass, ErrorScreen, Loading, secondaryButtonClass } from "./ui";

const formatRows = (n: number) => `${n.toLocaleString("en-US")} ${n === 1 ? "row" : "rows"}`;
const formatDate = (iso: string) =>
  new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });

export default function Home() {
  const { id = "" } = useParams();
  const workspace = useWorkspace(id);
  const readable = workspace.data ? canReadData(workspace.data) : false;
  const datasets = useDatasets(id, readable);

  if (workspace.isPending) return <Loading />;
  if (workspace.isError) return <ErrorScreen error={workspace.error} />;
  const ws = workspace.data;

  return (
    <Shell workspace={ws}>
      {readable && (
        <section aria-labelledby="datasets-heading" className="flex flex-col gap-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 id="datasets-heading" className="text-xl font-semibold">
              Datasets
            </h2>
            <div className="flex gap-2">
              <Link to={`/w/${ws.id}/model`} className={secondaryButtonClass}>
                Model
              </Link>
              {canEdit(ws) && (
                <Link to={`/w/${ws.id}/upload`} className={buttonClass}>
                  Upload data
                </Link>
              )}
            </div>
          </div>
          {datasets.isPending && <p role="status">Loading datasets…</p>}
          {datasets.isError && <p role="alert">We could not load your datasets.</p>}
          {datasets.data?.length === 0 && (
            <p className="rounded-lg border border-dashed border-slate-300 bg-white p-6 text-slate-600">
              No data yet. Upload a CSV, Excel or Parquet file to get started.
            </p>
          )}
          {datasets.data && datasets.data.length > 0 && (
            <ul className="divide-y divide-slate-200 rounded-lg border border-slate-200 bg-white">
              {datasets.data.map((d) => (
                <li key={d.id} className="flex flex-wrap items-baseline justify-between gap-2 p-4">
                  <span className="flex flex-wrap items-baseline gap-2">
                    <Link to={`/w/${ws.id}/datasets/${d.id}`} className="font-medium underline">
                      {d.name}
                    </Link>
                    {d.needs_review > 0 && (
                      <span className="rounded bg-amber-100 px-2 py-0.5 text-xs text-amber-900">
                        {d.needs_review} {d.needs_review === 1 ? "column" : "columns"} to review
                      </span>
                    )}
                  </span>
                  <span className="flex gap-2 text-sm text-slate-600">
                    {d.current_snapshot ? (
                      <>
                        <span>{formatRows(d.current_snapshot.row_count)}</span>
                        <span>updated {formatDate(d.current_snapshot.created_at)}</span>
                      </>
                    ) : (
                      <span>Processing…</span>
                    )}
                    {d.pinned && <span>pinned version</span>}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
      <section aria-labelledby="dashboards-heading" className="flex flex-col gap-2">
        <h2 id="dashboards-heading" className="text-xl font-semibold">
          Dashboards
        </h2>
        <p className="text-slate-600">No dashboards yet</p>
      </section>
    </Shell>
  );
}
