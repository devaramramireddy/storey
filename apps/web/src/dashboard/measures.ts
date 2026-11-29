import type { SemanticModel } from "../api";
import type { MeasureLookup } from "./types";

export const measureLookup =
  (model: SemanticModel | undefined): MeasureLookup =>
  (datasetId, name) =>
    model?.datasets
      .find((d) => d.id === datasetId)
      ?.measures.find((m) => m.name.toLowerCase() === name.toLowerCase());
