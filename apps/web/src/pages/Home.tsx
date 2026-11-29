import { useId, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router";

import { useDashboards, useDatasets, useWorkspace } from "../queries";
import { useSession } from "../session-context";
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
      {readable && <DashboardsSection workspaceId={ws.id} editable={canEdit(ws)} />}
    </Shell>
  );
}

function DashboardsSection({ workspaceId, editable }: { workspaceId: string; editable: boolean }) {
  const dashboards = useDashboards(workspaceId);
  const { api } = useSession();
  const navigate = useNavigate();
  const [creating, setCreating] = useState(false);
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const nameId = useId();

  async function create(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return setError("Enter a dashboard name");
    try {
      const d = await api.createDashboard(workspaceId, name.trim());
      navigate(`/w/${workspaceId}/dashboards/${d.id}/edit`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't create the dashboard");
    }
  }

  return (
    <section aria-labelledby="dashboards-heading" className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="dashboards-heading" className="text-xl font-semibold">
          Dashboards
        </h2>
        {editable && !creating && (
          <button type="button" className={buttonClass} onClick={() => setCreating(true)}>
            New dashboard
          </button>
        )}
      </div>
      {creating && (
        <form onSubmit={create} className="flex flex-wrap items-end gap-2">
          <div className="flex flex-col gap-1">
            <label htmlFor={nameId} className="text-sm font-medium">
              Dashboard name
            </label>
            <input
              id={nameId}
              value={name}
              maxLength={120}
              onChange={(e) => setName(e.target.value)}
              className="rounded border border-slate-300 px-3 py-2"
            />
          </div>
          <button type="submit" className={buttonClass}>
            Create
          </button>
          <button type="button" className={secondaryButtonClass} onClick={() => setCreating(false)}>
            Cancel
          </button>
          {error && (
            <p role="alert" className="w-full text-sm text-red-700">
              {error}
            </p>
          )}
        </form>
      )}
      {dashboards.data?.length === 0 && <p className="text-slate-600">No dashboards yet</p>}
      {dashboards.data && dashboards.data.length > 0 && (
        <ul className="divide-y divide-slate-200 rounded-lg border border-slate-200 bg-white">
          {dashboards.data.map((d) => (
            <li key={d.id} className="flex items-center justify-between gap-2 p-4">
              <Link to={`/w/${workspaceId}/dashboards/${d.id}`} className="font-medium underline">
                {d.name}
              </Link>
              {editable && (
                <Link
                  to={`/w/${workspaceId}/dashboards/${d.id}/edit`}
                  className="text-sm underline"
                >
                  Edit
                </Link>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
