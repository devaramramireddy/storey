import { useEffect, useId, useMemo, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router";

import { COLUMN_TYPES, type ColumnType, type TableProposal } from "../api";
import { useConfirmUpload, useDatasets, useUpload, useWorkspace } from "../queries";
import { piiBadge } from "../sensitivity";
import { Shell } from "./Shell";
import { buttonClass, ErrorScreen, Loading } from "./ui";

interface ColumnEdit {
  source: string;
  original: string;
  name: string;
  type: ColumnType;
  include: boolean;
}

const TYPE_LABELS: Record<ColumnType, string> = {
  string: "Text",
  integer: "Whole number",
  decimal: "Decimal number",
  boolean: "Yes / no",
  date: "Date",
  datetime: "Date and time",
};

const edits = (table: TableProposal): ColumnEdit[] =>
  table.columns.map((c) => ({
    source: c.name,
    original: c.original_name || c.name,
    name: c.name,
    type: c.type,
    include: true,
  }));

const stem = (filename: string) => filename.replace(/\.[^.]+$/, "").slice(0, 120);

export default function ConfirmSchema() {
  const { id = "", uploadId = "" } = useParams();
  const navigate = useNavigate();
  const workspace = useWorkspace(id);
  const datasets = useDatasets(id);
  const [submitted, setSubmitted] = useState(false);
  const upload = useUpload(
    id,
    uploadId,
    submitted ? ["ready", "failed"] : ["awaiting_confirmation", "ready", "failed"],
  );
  const confirm = useConfirmUpload(id, uploadId);
  const tables = useMemo(() => upload.data?.proposal?.tables ?? [], [upload.data]);
  const [tableKey, setTableKey] = useState<string | null>(null);
  const [editsByTable, setEditsByTable] = useState<Record<string, ColumnEdit[]>>({});
  const [target, setTarget] = useState<"new" | "existing">("new");
  const [datasetName, setDatasetName] = useState<string | null>(null);
  const [datasetId, setDatasetId] = useState("");
  const [localError, setLocalError] = useState<string | null>(null);
  const nameId = useId();
  const existingId = useId();

  const table = tables.find((t) => t.key === tableKey) ?? tables[0];
  const columns = table ? (editsByTable[table.key] ?? edits(table)) : [];

  useEffect(() => {
    if (submitted && upload.data?.status === "ready") navigate(`/w/${id}`, { replace: true });
  }, [submitted, upload.data, id, navigate]);

  if (workspace.isPending || upload.isPending) return <Loading />;
  if (workspace.isError) return <ErrorScreen error={workspace.error} />;
  if (upload.isError) return <ErrorScreen error={upload.error} />;

  const status = upload.data.status;
  const name = datasetName ?? stem(table?.sheet ? table.label : upload.data.filename);
  const error =
    localError ??
    (confirm.isError ? confirm.error.message : null) ??
    (status === "failed" ? upload.data.error : null);

  function pickTable(key: string) {
    setTableKey(key);
  }

  function update(index: number, change: Partial<ColumnEdit>) {
    if (!table) return;
    const next = columns.map((c, i) => (i === index ? { ...c, ...change } : c));
    setEditsByTable((all) => ({ ...all, [table.key]: next }));
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!table) return;
    if (!columns.some((c) => c.include)) return setLocalError("Include at least one column");
    if (columns.some((c) => c.include && !c.name.trim()))
      return setLocalError("Every included column needs a name");
    if (target === "new" && !name.trim()) return setLocalError("Enter a dataset name");
    if (target === "existing" && !datasetId) return setLocalError("Choose a dataset");
    setLocalError(null);
    confirm.mutate(
      {
        table_key: table.key,
        dataset: target === "new" ? { new_name: name.trim() } : { dataset_id: datasetId },
        columns: columns.map((c) => ({
          source: c.source,
          name: c.name.trim(),
          type: c.type,
          include: c.include,
        })),
      },
      { onSuccess: () => setSubmitted(true) },
    );
  }

  if (status === "failed" || upload.timedOut) {
    return (
      <Shell workspace={workspace.data}>
        <div className="flex flex-col items-start gap-3">
          <p role="alert" className="text-red-700">
            {status === "failed"
              ? (upload.data.error ?? "This upload failed.")
              : "This is taking longer than expected. Refresh the page in a minute to check again."}
          </p>
          <Link to={`/w/${id}/upload`} className={buttonClass}>
            Try another file
          </Link>
        </div>
      </Shell>
    );
  }

  if (submitted) {
    return (
      <Shell workspace={workspace.data}>
        <p role="status" className="text-lg">
          Building your dataset…
        </p>
      </Shell>
    );
  }

  if (!table || status !== "awaiting_confirmation") {
    return (
      <Shell workspace={workspace.data}>
        <p role="status">This upload is {status.replace("_", " ")}.</p>
      </Shell>
    );
  }

  return (
    <Shell workspace={workspace.data}>
      <form onSubmit={submit} noValidate className="flex flex-col gap-6">
        <div>
          <h2 className="text-xl font-semibold">Check your columns</h2>
          <p className="text-slate-600">
            {upload.data.filename}: {table.row_count.toLocaleString("en-US")} rows. Rename columns,
            change their types, or leave some out.
          </p>
        </div>

        {tables.length > 1 && (
          <fieldset className="flex flex-col gap-2">
            <legend className="font-medium">
              This file has {tables.length} tables. Which one?
            </legend>
            {tables.map((t) => (
              <label key={t.key} className="flex items-center gap-2">
                <input
                  type="radio"
                  name="table"
                  checked={t.key === table.key}
                  onChange={() => pickTable(t.key)}
                />
                {t.label}
                <span className="text-sm text-slate-500">
                  ({t.row_count.toLocaleString("en-US")} rows)
                </span>
              </label>
            ))}
          </fieldset>
        )}

        {table.warnings.map((w) => (
          <p key={w} className="text-sm text-amber-800">
            {w}
          </p>
        ))}

        <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-50">
              <tr>
                <th scope="col" className="p-3">
                  Include
                </th>
                <th scope="col" className="p-3">
                  Column name
                </th>
                <th scope="col" className="p-3">
                  Type
                </th>
                <th scope="col" className="p-3">
                  Examples
                </th>
              </tr>
            </thead>
            <tbody>
              {columns.map((c, i) => {
                const proposal = table.columns[i];
                return (
                  <tr key={c.source} className="border-t border-slate-200 align-top">
                    <td className="p-3">
                      <input
                        type="checkbox"
                        aria-label={`Include ${c.original}`}
                        checked={c.include}
                        onChange={(e) => update(i, { include: e.target.checked })}
                      />
                    </td>
                    <td className="p-3">
                      <input
                        aria-label={`Column name for ${c.original}`}
                        value={c.name}
                        maxLength={63}
                        disabled={!c.include}
                        onChange={(e) => update(i, { name: e.target.value })}
                        className="w-full rounded border border-slate-300 px-2 py-1"
                      />
                      {piiBadge(proposal?.classification, proposal?.pii_type) && (
                        <p className="mt-1 inline-block rounded bg-amber-100 px-2 py-0.5 text-xs text-amber-900">
                          {piiBadge(proposal?.classification, proposal?.pii_type)}
                        </p>
                      )}
                      {proposal?.warnings.map((w) => (
                        <p key={w} className="mt-1 text-xs text-amber-800">
                          {w}
                        </p>
                      ))}
                    </td>
                    <td className="p-3">
                      <select
                        aria-label={`Type for ${c.original}`}
                        value={c.type}
                        disabled={!c.include}
                        onChange={(e) => update(i, { type: e.target.value as ColumnType })}
                        className="rounded border border-slate-300 px-2 py-1"
                      >
                        {COLUMN_TYPES.map((t) => (
                          <option key={t} value={t}>
                            {TYPE_LABELS[t]}
                          </option>
                        ))}
                      </select>
                    </td>
                    <td className="p-3 text-slate-600">
                      {proposal?.sample
                        .filter((v) => v !== null)
                        .slice(0, 3)
                        .join(", ")}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        <fieldset className="flex flex-col gap-3">
          <legend className="font-medium">Save as</legend>
          <label className="flex items-center gap-2">
            <input
              type="radio"
              name="target"
              checked={target === "new"}
              onChange={() => setTarget("new")}
            />
            A new dataset
          </label>
          {target === "new" && (
            <div className="ml-6 flex flex-col gap-1">
              <label htmlFor={nameId} className="text-sm">
                Dataset name
              </label>
              <input
                id={nameId}
                value={name}
                maxLength={120}
                onChange={(e) => setDatasetName(e.target.value)}
                className="max-w-sm rounded border border-slate-300 px-2 py-1"
              />
            </div>
          )}
          {(datasets.data?.length ?? 0) > 0 && (
            <label className="flex items-center gap-2">
              <input
                type="radio"
                name="target"
                checked={target === "existing"}
                onChange={() => setTarget("existing")}
              />
              Add a new version of an existing dataset
            </label>
          )}
          {target === "existing" && (
            <div className="ml-6 flex flex-col gap-1">
              <label htmlFor={existingId} className="text-sm">
                Existing dataset
              </label>
              <select
                id={existingId}
                value={datasetId}
                onChange={(e) => setDatasetId(e.target.value)}
                className="max-w-sm rounded border border-slate-300 px-2 py-1"
              >
                <option value="">Choose…</option>
                {datasets.data?.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name}
                  </option>
                ))}
              </select>
            </div>
          )}
        </fieldset>

        {error && (
          <p role="alert" className="text-red-700">
            {error}
          </p>
        )}
        <div>
          <button type="submit" className={buttonClass} disabled={confirm.isPending}>
            {confirm.isPending ? "Saving…" : "Create dataset"}
          </button>
        </div>
      </form>
    </Shell>
  );
}
