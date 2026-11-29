import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";

import { expectNoA11yViolations } from "./test/axe";
import { ALICE, API, FakeAuth, renderApp } from "./test/renderApp";
import { server } from "./test/server";

const WS = "0190a000-0000-7000-8000-000000000001";
const DS = "0190a000-0000-7000-8000-0000000000d1";
const PR = "0190a000-0000-7000-8000-0000000000d2";

const MODEL = {
  datasets: [
    {
      id: DS,
      name: "Transactions",
      columns: [
        { name: "txn_id", type: "string", classification: "internal" },
        { name: "price_aed", type: "number", classification: "internal" },
        { name: "project_id", type: "string", classification: "internal" },
      ],
      calculated: [{ id: "c1", name: "Price x2", formula: "[price_aed] * 2", type: "number" }],
      measures: [
        {
          id: "m1",
          dataset_id: DS,
          name: "Deals",
          formula: "COUNT([txn_id])",
          description: "",
          format: "number",
          decimals: 0,
          currency: null,
          version: 1,
          certified: false,
        },
      ],
      errors: [],
    },
    {
      id: PR,
      name: "Projects",
      columns: [{ name: "project_id", type: "string", classification: "internal" }],
      calculated: [],
      measures: [],
      errors: [],
    },
  ],
  relationships: [],
  functions: [
    { name: "SUM", description: "Total of a column" },
    { name: "SUBSTITUTE_NOT_REAL", description: "x" },
    { name: "COUNT", description: "Number of non-blank values" },
  ],
};

function routes(overrides: Parameters<typeof server.use> = []) {
  server.use(
    http.get(`${API}/workspaces/${WS}`, () =>
      HttpResponse.json({ id: WS, name: "Acme", role: "owner" }),
    ),
    http.get(`${API}/workspaces/${WS}/model`, () => HttpResponse.json(MODEL)),
    http.post(`${API}/workspaces/${WS}/formulas/check`, async ({ request }) => {
      const { formula } = (await request.json()) as { formula: string };
      if (formula.includes("prise"))
        return HttpResponse.json({
          ok: false,
          kind: null,
          type: null,
          error: { message: "There is no column or measure called [prise]", start: 0, end: 7 },
        });
      const measure = /SUM|COUNT/.test(formula);
      return HttpResponse.json({
        ok: true,
        kind: measure ? "measure" : "column",
        type: "number",
        error: null,
      });
    }),
    http.post(`${API}/workspaces/${WS}/formulas/preview`, async ({ request }) => {
      const { formula } = (await request.json()) as { formula: string };
      return /SUM|COUNT/.test(formula)
        ? HttpResponse.json({ kind: "measure", columns: ["Result"], rows: [[123456.5]] })
        : HttpResponse.json({
            kind: "column",
            columns: ["price_aed", "Result"],
            rows: [
              [100, 200],
              [5, 10],
            ],
          });
    }),
    ...overrides,
  );
}

async function openMeasureForm() {
  renderApp(`/w/${WS}/model`, new FakeAuth(ALICE));
  await userEvent.click(await screen.findByRole("button", { name: "New measure in Transactions" }));
  return screen.getByRole("combobox", { name: "Formula" });
}

test("model page lists datasets, fields and measures", async () => {
  routes();
  const { container } = renderApp(`/w/${WS}/model`, new FakeAuth(ALICE));
  expect(await screen.findByRole("heading", { name: "Transactions" })).toBeInTheDocument();
  expect(screen.getByText("price_aed")).toBeInTheDocument();
  expect(screen.getByText("COUNT([txn_id])")).toBeInTheDocument();
  expect(screen.getByText("[price_aed] * 2")).toBeInTheDocument();
  await expectNoA11yViolations(container);
});

test("typing [ suggests fields and Enter inserts one", async () => {
  routes();
  const input = await openMeasureForm();
  await userEvent.type(input, "SUM([[pri"); // "[[" types a single "["
  const list = await screen.findByRole("listbox");
  expect(list).toHaveTextContent("price_aed");
  await userEvent.keyboard("{Enter}");
  expect(input).toHaveValue("SUM([price_aed]");
});

test("typing letters suggests functions", async () => {
  routes();
  const input = await openMeasureForm();
  await userEvent.type(input, "SU");
  await userEvent.click(await screen.findByRole("option", { name: /^SUM/ }));
  expect(input).toHaveValue("SUM(");
});

test("errors are shown inline in plain English", async () => {
  routes();
  const input = await openMeasureForm();
  await userEvent.type(input, "[[prise] + 1");
  expect(
    await screen.findByText("There is no column or measure called [prise]"),
  ).toBeInTheDocument();
  expect(input).toHaveAttribute("aria-invalid", "true");
});

test("preview shows the measure value, and saving sends the measure", async () => {
  let saved: unknown;
  routes([
    http.post(`${API}/workspaces/${WS}/measures`, async ({ request }) => {
      saved = await request.json();
      return HttpResponse.json(
        { ...MODEL.datasets[0]?.measures[0], id: "m2", name: "Total" },
        { status: 201 },
      );
    }),
  ]);
  const input = await openMeasureForm();
  await userEvent.type(screen.getByLabelText("Name"), "Total");
  await userEvent.type(input, "SUM([[price_aed])");
  await userEvent.keyboard("{Escape}");
  expect(await screen.findByText("123,456.5")).toBeInTheDocument();
  await userEvent.selectOptions(screen.getByLabelText("Format"), "currency");
  await userEvent.click(screen.getByRole("button", { name: "Save measure" }));
  await waitFor(() =>
    expect(saved).toEqual({
      dataset_id: DS,
      name: "Total",
      formula: "SUM([price_aed])",
      description: "",
      format: "currency",
      decimals: 0,
      currency: "AED",
    }),
  );
});

test("a calculated-column formula can't be saved as a measure", async () => {
  routes();
  const input = await openMeasureForm();
  await userEvent.type(screen.getByLabelText("Name"), "Double");
  await userEvent.type(input, "[[price_aed] * 2");
  await userEvent.keyboard("{Escape}");
  expect(await screen.findByText(/This formula works row by row/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Save measure" })).toBeDisabled();
  expect(await screen.findByRole("table", { name: "Preview" })).toBeInTheDocument();
});

test("deleting a measure others depend on explains why it failed", async () => {
  routes([
    http.delete(`${API}/workspaces/${WS}/measures/m1`, () =>
      HttpResponse.json(
        { detail: "Can't delete [Deals]; it is used by [Avg Price]" },
        { status: 409 },
      ),
    ),
  ]);
  renderApp(`/w/${WS}/model`, new FakeAuth(ALICE));
  await userEvent.click(await screen.findByRole("button", { name: "Delete measure Deals" }));
  expect(
    await screen.findByText("Can't delete [Deals]; it is used by [Avg Price]"),
  ).toBeInTheDocument();
});

test("relationships can be added", async () => {
  let sent: unknown;
  routes([
    http.post(`${API}/workspaces/${WS}/relationships`, async ({ request }) => {
      sent = await request.json();
      return HttpResponse.json({ id: "r1", ...(sent as object) }, { status: 201 });
    }),
  ]);
  renderApp(`/w/${WS}/model`, new FakeAuth(ALICE));
  await userEvent.click(await screen.findByRole("button", { name: "New relationship" }));
  await userEvent.selectOptions(screen.getByLabelText("From dataset"), DS);
  await userEvent.selectOptions(screen.getByLabelText("From column"), "project_id");
  await userEvent.selectOptions(screen.getByLabelText("To dataset"), PR);
  await userEvent.selectOptions(screen.getByLabelText("To column"), "project_id");
  await userEvent.click(screen.getByRole("button", { name: "Save relationship" }));
  await waitFor(() =>
    expect(sent).toEqual({
      from_dataset_id: DS,
      from_column: "project_id",
      to_dataset_id: PR,
      to_column: "project_id",
      cardinality: "many_to_one",
    }),
  );
});
