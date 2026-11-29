import type { SemanticModel } from "../api";

/** Fields a widget can group by: its dataset's columns plus many-to-one related columns. */
export function fieldOptions(model: SemanticModel, datasetId: string) {
  const ds = model.datasets.find((d) => d.id === datasetId);
  if (!ds) return { dims: [], dates: [], measures: [] };
  const own = [
    ...ds.columns.map((c) => ({ name: c.name, type: c.type })),
    ...ds.calculated.map((c) => ({ name: c.name, type: c.type })),
  ];
  const related = model.relationships
    .filter((r) => r.from_dataset_id === datasetId && !("error" in r && r.error))
    .flatMap((r) => {
      const target = model.datasets.find((d) => d.id === r.to_dataset_id);
      return target
        ? target.columns.map((c) => ({ name: `${target.name}.${c.name}`, type: c.type }))
        : [];
    });
  const all = [...own, ...related];
  return {
    dims: all.map((f) => ({ value: f.name, label: f.name })),
    dates: all
      .filter((f) => f.type === "date" || f.type === "datetime")
      .map((f) => ({ value: f.name, label: f.name })),
    measures: ds.measures.map((m) => ({ value: m.name, label: m.name })),
  };
}
