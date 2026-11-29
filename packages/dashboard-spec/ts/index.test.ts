import { readFile } from "node:fs/promises";

import Ajv2020 from "ajv/dist/2020";

import schema from "../src/storey_dashboard_spec/dashboard.schema.json";
import { emptyDashboard, newWidget, PALETTES, type WidgetType } from "./index";
// @ts-expect-error -- plain ESM script without types
import { generate } from "../scripts/generate.mjs";

const ajv = new Ajv2020({ allErrors: true });
const check = ajv.compile(schema);

test("generated types are up to date with the schema", async () => {
  const committed = await readFile(new URL("./generated.ts", import.meta.url), "utf8");
  expect(committed).toBe(await generate());
});

test("an empty dashboard is valid", () => {
  expect(check(emptyDashboard("Sales"))).toBe(true);
});

test.each(["kpi", "bar", "line", "table", "text", "filter"] as WidgetType[])(
  "a new %s widget is valid once its data fields are filled",
  (type) => {
    const dashboard = emptyDashboard("x");
    const widget = { ...newWidget(type, "0190a000-0000-7000-8000-0000000000d1") } as Record<string, unknown>;
    for (const key of ["measure", "dimension", "time_field", "field"]) if (key in widget) widget[key] = "f";
    if (Array.isArray(widget.measures) && type !== "table") widget.measures = ["m"];
    dashboard.pages[0]!.widgets.push(widget as never);
    expect(check(dashboard), JSON.stringify(check.errors)).toBe(true);
  },
);

test("palette slots are fixed and distinct", () => {
  for (const mode of ["light", "dark"] as const) {
    const series = PALETTES.storey[mode].series;
    expect(series).toHaveLength(8);
    expect(new Set(series).size).toBe(8);
  }
});
