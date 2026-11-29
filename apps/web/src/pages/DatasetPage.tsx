import { useId, useState, type FormEvent } from "react";
import { useParams } from "react-router";

import { LEVELS, type ClassifiedColumn, type Level, type PiiType } from "../api";
import { useClassifyColumn, useDataset, useMarkReviewed, useWorkspace } from "../queries";
import { LEVEL_LABELS, LEVEL_SHORT, PII_LABELS, levelRank } from "../sensitivity";
import { Shell } from "./Shell";
import { buttonClass, ErrorScreen, Loading, secondaryButtonClass } from "./ui";

interface Pending {
  column: ClassifiedColumn;
  classification: Level;
  pii_type: PiiType | null;
}

const PII_OPTIONS = Object.keys(PII_LABELS) as PiiType[];

function ReasonDialog({
  pending,
  onCancel,
  onSave,
  saving,
}: {
  pending: Pending;
  onCancel: () => void;
  onSave: (reason: string) => void;
  saving: boolean;
}) {
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const titleId = useId();
  const reasonId = useId();

  function submit(event: FormEvent) {
    event.preventDefault();
    if (reason.trim().length < 5) return setError("Write at least 5 characters");
    onSave(reason.trim());
  }

  return (
    <div className="fixed inset-0 z-10 flex items-center justify-center bg-slate-900/40 p-4">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className="w-full max-w-md rounded-lg bg-white p-6 shadow-lg"
      >
        <form onSubmit={submit} className="flex flex-col gap-3">
          <h3 id={titleId} className="text-lg font-semibold">
            Why is this column less sensitive?
          </h3>
          <p className="text-sm text-slate-600">
            We detected {pending.column.name} as{" "}
            {LEVEL_SHORT[pending.column.detected_classification]}. You are changing it to{" "}
            {LEVEL_SHORT[pending.classification]}. Your reason is kept in the audit log.
          </p>
          <label htmlFor={reasonId} className="font-medium">
            Reason
          </label>
          <textarea
            id={reasonId}
            value={reason}
            maxLength={500}
            autoFocus
            onChange={(e) => setReason(e.target.value)}
            className="min-h-24 rounded border border-slate-300 p-2"
          />
          {error && (
            <p role="alert" className="text-sm text-red-700">
              {error}
            </p>
          )}
          <div className="flex justify-end gap-2">
            <button type="button" className={secondaryButtonClass} onClick={onCancel}>
              Cancel
            </button>
            <button type="submit" className={buttonClass} disabled={saving}>
              Save
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

export default function DatasetPage() {
  const { id = "", datasetId = "" } = useParams();
  const workspace = useWorkspace(id);
  const dataset = useDataset(id, datasetId);
  const classify = useClassifyColumn(id, datasetId);
  const markReviewed = useMarkReviewed(id, datasetId);
  const [pending, setPending] = useState<Pending | null>(null);

  if (workspace.isPending || dataset.isPending) return <Loading />;
  if (workspace.isError) return <ErrorScreen error={workspace.error} />;
  if (dataset.isError) return <ErrorScreen error={dataset.error} />;
  const ds = dataset.data;

  function change(column: ClassifiedColumn, classification: Level, pii_type: PiiType | null) {
    if (levelRank(classification) < levelRank(column.detected_classification)) {
      setPending({ column, classification, pii_type });
      return;
    }
    classify.mutate({ column: column.name, body: { classification, pii_type } });
  }

  return (
    <Shell workspace={workspace.data}>
      <section className="flex flex-col gap-4">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-xl font-semibold">{ds.name}</h2>
          {ds.current_snapshot && (
            <span className="text-sm text-slate-600">
              {ds.current_snapshot.row_count.toLocaleString("en-US")} rows
            </span>
          )}
        </div>
        {ds.needs_review > 0 && (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-amber-300 bg-amber-50 p-4">
            <p>We found personal data in this dataset. Check each highlighted column.</p>
            <button
              type="button"
              className={secondaryButtonClass}
              onClick={() => markReviewed.mutate()}
              disabled={markReviewed.isPending}
            >
              Mark all as reviewed
            </button>
          </div>
        )}
        {classify.isError && (
          <p role="alert" className="text-red-700">
            {classify.error.message}
          </p>
        )}
        <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-50">
              <tr>
                <th scope="col" className="p-3">
                  Column
                </th>
                <th scope="col" className="p-3">
                  Sensitivity
                </th>
                <th scope="col" className="p-3">
                  Personal data
                </th>
              </tr>
            </thead>
            <tbody>
              {ds.columns.map((c) => {
                const highlight = !c.reviewed;
                const differs =
                  c.classification !== c.detected_classification ||
                  c.pii_type !== c.detected_pii_type;
                return (
                  <tr
                    key={c.name}
                    className={`border-t border-slate-200 align-top ${highlight ? "bg-amber-50" : ""}`}
                  >
                    <td className="p-3">
                      <div className="font-medium">{c.name}</div>
                      {c.quasi_identifier && (
                        <div className="text-xs text-slate-600">
                          Can identify people when combined with other columns
                        </div>
                      )}
                      {differs && (
                        <div className="text-xs text-slate-600">
                          Detected: {LEVEL_SHORT[c.detected_classification]}
                          {c.detected_pii_type ? ` (${PII_LABELS[c.detected_pii_type]})` : ""}
                        </div>
                      )}
                    </td>
                    <td className="p-3">
                      <select
                        aria-label={`Sensitivity for ${c.name}`}
                        value={c.classification}
                        onChange={(e) => change(c, e.target.value as Level, c.pii_type)}
                        className="rounded border border-slate-300 px-2 py-1"
                      >
                        {LEVELS.map((l) => (
                          <option key={l} value={l}>
                            {LEVEL_LABELS[l]}
                          </option>
                        ))}
                      </select>
                    </td>
                    <td className="p-3">
                      <select
                        aria-label={`Personal data type for ${c.name}`}
                        value={c.pii_type ?? ""}
                        onChange={(e) =>
                          change(c, c.classification, (e.target.value || null) as PiiType | null)
                        }
                        className="rounded border border-slate-300 px-2 py-1"
                      >
                        <option value="">None</option>
                        {PII_OPTIONS.map((p) => (
                          <option key={p} value={p}>
                            {PII_LABELS[p]}
                          </option>
                        ))}
                      </select>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>
      {pending && (
        <ReasonDialog
          pending={pending}
          saving={classify.isPending}
          onCancel={() => setPending(null)}
          onSave={(reason) =>
            classify.mutate(
              {
                column: pending.column.name,
                body: {
                  classification: pending.classification,
                  pii_type: pending.pii_type,
                  reason,
                },
              },
              { onSuccess: () => setPending(null) },
            )
          }
        />
      )}
    </Shell>
  );
}
