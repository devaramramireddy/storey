import { useCallback, useId, useState, type FormEvent } from "react";
import { useParams } from "react-router";

import type { FormulaCheck, MeasureFormat, ModelDataset, SemanticModel } from "../api";
import { FormulaEditor } from "../components/FormulaEditor";
import { canEdit } from "../permissions";
import { useModel, useModelActions, useWorkspace } from "../queries";
import { Shell } from "./Shell";
import { buttonClass, ErrorScreen, Loading, secondaryButtonClass } from "./ui";

type Form = { kind: "measure" | "calculated"; datasetId: string } | { kind: "relationship" } | null;

const fieldsOf = (ds: ModelDataset) => [
  ...ds.columns.map((c) => ({ name: c.name, detail: `column · ${c.type}` })),
  ...ds.calculated.map((c) => ({ name: c.name, detail: "calculated column" })),
  ...ds.measures.map((m) => ({ name: m.name, detail: "measure" })),
];

function FieldForm({
  workspaceId,
  model,
  dataset,
  kind,
  onDone,
}: {
  workspaceId: string;
  model: SemanticModel;
  dataset: ModelDataset;
  kind: "measure" | "calculated";
  onDone: () => void;
}) {
  const actions = useModelActions(workspaceId);
  const [name, setName] = useState("");
  const [formula, setFormula] = useState("");
  const [description, setDescription] = useState("");
  const [format, setFormat] = useState<MeasureFormat>("number");
  const [decimals, setDecimals] = useState(0);
  const [check, setCheck] = useState<FormulaCheck | null>(null);
  const nameId = useId();
  const descId = useId();
  const formatId = useId();
  const decimalsId = useId();
  const onChecked = useCallback((c: FormulaCheck | null) => setCheck(c), []);

  const wantKind = kind === "measure" ? "measure" : "column";
  const wrongKind = check?.ok && check.kind !== wantKind;
  const mutation = kind === "measure" ? actions.createMeasure : actions.createCalculated;

  function submit(e: FormEvent) {
    e.preventDefault();
    if (kind === "measure") {
      actions.createMeasure.mutate(
        {
          dataset_id: dataset.id,
          name: name.trim(),
          formula,
          description,
          format,
          decimals,
          currency: format === "currency" ? "AED" : null,
        },
        { onSuccess: onDone },
      );
    } else {
      actions.createCalculated.mutate(
        { datasetId: dataset.id, name: name.trim(), formula },
        { onSuccess: onDone },
      );
    }
  }

  return (
    <form
      onSubmit={submit}
      className="flex flex-col gap-3 rounded-lg border border-slate-300 bg-white p-4"
      aria-label={kind === "measure" ? "New measure" : "New calculated column"}
    >
      <h4 className="font-semibold">
        {kind === "measure" ? "New measure" : "New calculated column"} in {dataset.name}
      </h4>
      <label htmlFor={nameId} className="font-medium">
        Name
      </label>
      <input
        id={nameId}
        value={name}
        maxLength={63}
        onChange={(e) => setName(e.target.value)}
        className="rounded border border-slate-300 px-3 py-2"
      />
      <FormulaEditor
        workspaceId={workspaceId}
        datasetId={dataset.id}
        fields={fieldsOf(dataset)}
        functions={model.functions}
        value={formula}
        onChange={setFormula}
        onChecked={onChecked}
      />
      {wrongKind && (
        <p className="text-sm text-amber-800">
          {kind === "measure"
            ? "This formula works row by row, so it is a calculated column. A measure needs an aggregate such as SUM([column])."
            : "This formula adds up many rows, so it is a measure. A calculated column works row by row."}
        </p>
      )}
      {kind === "measure" && (
        <div className="flex flex-wrap gap-4">
          <div className="flex flex-col gap-1">
            <label htmlFor={descId} className="text-sm">
              Description
            </label>
            <input
              id={descId}
              value={description}
              maxLength={500}
              onChange={(e) => setDescription(e.target.value)}
              className="rounded border border-slate-300 px-2 py-1"
            />
          </div>
          <div className="flex flex-col gap-1">
            <label htmlFor={formatId} className="text-sm">
              Format
            </label>
            <select
              id={formatId}
              value={format}
              onChange={(e) => setFormat(e.target.value as MeasureFormat)}
              className="rounded border border-slate-300 px-2 py-1"
            >
              <option value="number">Number</option>
              <option value="currency">Currency (AED)</option>
              <option value="percent">Percent</option>
            </select>
          </div>
          <div className="flex flex-col gap-1">
            <label htmlFor={decimalsId} className="text-sm">
              Decimals
            </label>
            <input
              id={decimalsId}
              type="number"
              min={0}
              max={6}
              value={decimals}
              onChange={(e) => setDecimals(Number(e.target.value))}
              className="w-20 rounded border border-slate-300 px-2 py-1"
            />
          </div>
        </div>
      )}
      {mutation.isError && (
        <p role="alert" className="text-sm text-red-700">
          {mutation.error.message}
        </p>
      )}
      <div className="flex gap-2">
        <button
          type="submit"
          className={buttonClass}
          disabled={!name.trim() || !check?.ok || !!wrongKind || mutation.isPending}
        >
          {kind === "measure" ? "Save measure" : "Save calculated column"}
        </button>
        <button type="button" className={secondaryButtonClass} onClick={onDone}>
          Cancel
        </button>
      </div>
    </form>
  );
}

function RelationshipForm({
  workspaceId,
  model,
  onDone,
}: {
  workspaceId: string;
  model: SemanticModel;
  onDone: () => void;
}) {
  const { createRelationship } = useModelActions(workspaceId);
  const [from, setFrom] = useState("");
  const [fromColumn, setFromColumn] = useState("");
  const [to, setTo] = useState("");
  const [toColumn, setToColumn] = useState("");
  const [cardinality, setCardinality] = useState<"many_to_one" | "one_to_one">("many_to_one");
  const ids = { from: useId(), fromCol: useId(), to: useId(), toCol: useId(), card: useId() };
  const columns = (id: string) => model.datasets.find((d) => d.id === id)?.columns ?? [];

  function submit(e: FormEvent) {
    e.preventDefault();
    createRelationship.mutate(
      {
        from_dataset_id: from,
        from_column: fromColumn,
        to_dataset_id: to,
        to_column: toColumn,
        cardinality,
      },
      { onSuccess: onDone },
    );
  }

  const select = (
    id: string,
    label: string,
    value: string,
    set: (v: string) => void,
    options: { value: string; label: string }[],
  ) => (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-sm">
        {label}
      </label>
      <select
        id={id}
        value={value}
        onChange={(e) => set(e.target.value)}
        className="rounded border border-slate-300 px-2 py-1"
      >
        <option value="">Choose…</option>
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </div>
  );
  const datasetOptions = model.datasets.map((d) => ({ value: d.id, label: d.name }));

  return (
    <form
      onSubmit={submit}
      aria-label="New relationship"
      className="flex flex-col gap-3 rounded-lg border border-slate-300 bg-white p-4"
    >
      <h4 className="font-semibold">New relationship</h4>
      <p className="text-sm text-slate-600">
        Link each row of one dataset to one row of another, for example each transaction to its
        project.
      </p>
      <div className="flex flex-wrap gap-4">
        {select(ids.from, "From dataset", from, setFrom, datasetOptions)}
        {select(
          ids.fromCol,
          "From column",
          fromColumn,
          setFromColumn,
          columns(from).map((c) => ({ value: c.name, label: c.name })),
        )}
        {select(ids.to, "To dataset", to, setTo, datasetOptions)}
        {select(
          ids.toCol,
          "To column",
          toColumn,
          setToColumn,
          columns(to).map((c) => ({ value: c.name, label: c.name })),
        )}
        <div className="flex flex-col gap-1">
          <label htmlFor={ids.card} className="text-sm">
            Each row matches
          </label>
          <select
            id={ids.card}
            value={cardinality}
            onChange={(e) => setCardinality(e.target.value as typeof cardinality)}
            className="rounded border border-slate-300 px-2 py-1"
          >
            <option value="many_to_one">one row there (many to one)</option>
            <option value="one_to_one">exactly one row both ways (one to one)</option>
          </select>
        </div>
      </div>
      {createRelationship.isError && (
        <p role="alert" className="text-sm text-red-700">
          {createRelationship.error.message}
        </p>
      )}
      <div className="flex gap-2">
        <button
          type="submit"
          className={buttonClass}
          disabled={!from || !fromColumn || !to || !toColumn}
        >
          Save relationship
        </button>
        <button type="button" className={secondaryButtonClass} onClick={onDone}>
          Cancel
        </button>
      </div>
    </form>
  );
}

export default function ModelPage() {
  const { id = "" } = useParams();
  const workspace = useWorkspace(id);
  const model = useModel(id);
  const actions = useModelActions(id);
  const [form, setForm] = useState<Form>(null);

  if (workspace.isPending || model.isPending) return <Loading />;
  if (workspace.isError) return <ErrorScreen error={workspace.error} />;
  if (model.isError) return <ErrorScreen error={model.error} />;
  const editable = canEdit(workspace.data);
  const m = model.data;
  const deleteError =
    actions.deleteMeasure.error ??
    actions.deleteCalculated.error ??
    actions.deleteRelationship.error;
  const name = (dsId: string) => m.datasets.find((d) => d.id === dsId)?.name ?? "?";

  return (
    <Shell workspace={workspace.data}>
      <section className="flex flex-col gap-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-xl font-semibold">Model</h2>
          {editable && (
            <button
              type="button"
              className={secondaryButtonClass}
              onClick={() => setForm({ kind: "relationship" })}
            >
              New relationship
            </button>
          )}
        </div>
        {deleteError && (
          <p role="alert" className="text-red-700">
            {deleteError.message}
          </p>
        )}
        {form?.kind === "relationship" && (
          <RelationshipForm workspaceId={id} model={m} onDone={() => setForm(null)} />
        )}
        {m.relationships.length > 0 && (
          <ul className="flex flex-col gap-1 text-sm">
            {m.relationships.map((r) => (
              <li key={r.id} className="flex items-center gap-2">
                <span>
                  {name(r.from_dataset_id)}.{r.from_column} → {name(r.to_dataset_id)}.{r.to_column}{" "}
                  ({r.cardinality.replaceAll("_", " ")})
                </span>
                {editable && (
                  <button
                    type="button"
                    className="text-red-700 underline"
                    onClick={() => actions.deleteRelationship.mutate(r.id)}
                  >
                    Remove
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}
        {m.datasets.length === 0 && <p className="text-slate-600">Upload a dataset first.</p>}
        {m.datasets.map((ds) => (
          <article
            key={ds.id}
            className="flex flex-col gap-3 rounded-lg border border-slate-200 bg-white p-4"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-lg font-semibold">{ds.name}</h3>
              {editable && (
                <div className="flex gap-2">
                  <button
                    type="button"
                    className={buttonClass}
                    aria-label={`New measure in ${ds.name}`}
                    onClick={() => setForm({ kind: "measure", datasetId: ds.id })}
                  >
                    New measure
                  </button>
                  <button
                    type="button"
                    className={secondaryButtonClass}
                    aria-label={`New calculated column in ${ds.name}`}
                    onClick={() => setForm({ kind: "calculated", datasetId: ds.id })}
                  >
                    New calculated column
                  </button>
                </div>
              )}
            </div>
            {ds.errors.map((e) => (
              <p key={e} className="text-sm text-amber-800">
                {e}
              </p>
            ))}
            {form && form.kind !== "relationship" && form.datasetId === ds.id && (
              <FieldForm
                workspaceId={id}
                model={m}
                dataset={ds}
                kind={form.kind}
                onDone={() => setForm(null)}
              />
            )}
            <div className="grid gap-4 md:grid-cols-3">
              <div>
                <h4 className="mb-1 text-sm font-semibold text-slate-700">Columns</h4>
                <ul className="text-sm">
                  {ds.columns.map((c) => (
                    <li key={c.name}>
                      <span className="font-mono">{c.name}</span>{" "}
                      <span className="text-xs text-slate-500">{c.type}</span>
                    </li>
                  ))}
                </ul>
              </div>
              <div>
                <h4 className="mb-1 text-sm font-semibold text-slate-700">Calculated columns</h4>
                <ul className="flex flex-col gap-1 text-sm">
                  {ds.calculated.length === 0 && <li className="text-slate-500">None yet</li>}
                  {ds.calculated.map((c) => (
                    <li key={c.id}>
                      <div className="font-medium">{c.name}</div>
                      <code className="text-xs text-slate-600">{c.formula}</code>
                      {editable && (
                        <button
                          type="button"
                          aria-label={`Delete calculated column ${c.name}`}
                          className="ml-2 text-xs text-red-700 underline"
                          onClick={() =>
                            actions.deleteCalculated.mutate({ datasetId: ds.id, id: c.id })
                          }
                        >
                          Delete
                        </button>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
              <div>
                <h4 className="mb-1 text-sm font-semibold text-slate-700">Measures</h4>
                <ul className="flex flex-col gap-1 text-sm">
                  {ds.measures.length === 0 && <li className="text-slate-500">None yet</li>}
                  {ds.measures.map((ms) => (
                    <li key={ms.id}>
                      <div className="font-medium">{ms.name}</div>
                      <code className="text-xs text-slate-600">{ms.formula}</code>
                      {editable && (
                        <button
                          type="button"
                          aria-label={`Delete measure ${ms.name}`}
                          className="ml-2 text-xs text-red-700 underline"
                          onClick={() => actions.deleteMeasure.mutate(ms.id)}
                        >
                          Delete
                        </button>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          </article>
        ))}
      </section>
    </Shell>
  );
}
