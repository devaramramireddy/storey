import { emptyDashboard } from "@storey/dashboard-spec";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";

import { expectNoA11yViolations } from "./test/axe";
import { ALICE, API, FakeAuth, renderApp } from "./test/renderApp";
import { server } from "./test/server";

const WS = "0190a000-0000-7000-8000-000000000001";
const DS = "0190a000-0000-7000-8000-0000000000d1";
const DB = "0190a000-0000-7000-8000-0000000000b1";

const MODEL = {
  datasets: [
    {
      id: DS,
      name: "Sales",
      columns: [
        { name: "unit_type", type: "string", classification: "internal" },
        { name: "d", type: "date", classification: "internal" },
        { name: "price", type: "number", classification: "internal" },
      ],
      calculated: [],
      measures: [
        {
          id: "m1",
          dataset_id: DS,
          name: "Total",
          formula: "SUM([price])",
          description: "",
          format: "currency",
          decimals: 0,
          currency: "AED",
          version: 1,
          certified: false,
        },
      ],
      errors: [],
    },
  ],
  relationships: [],
  functions: [],
};

function base() {
  const spec = emptyDashboard("Sales overview");
  const [first] = spec.pages;
  if (first) first.id = "p1";
  return { id: DB, name: "Sales overview", spec, revision: 1, updated_at: "2026-11-29T10:00:00Z" };
}

interface Saved {
  spec: ReturnType<typeof base>["spec"];
  revision: number;
}

function routes(opts: { onSave?: (b: Saved) => void; conflict?: boolean } = {}) {
  let current = base();
  const saves: Saved[] = [];
  server.use(
    http.get(`${API}/workspaces/${WS}`, () =>
      HttpResponse.json({ id: WS, name: "Acme", role: "owner" }),
    ),
    http.get(`${API}/workspaces/${WS}/model`, () => HttpResponse.json(MODEL)),
    http.get(`${API}/workspaces/${WS}/datasets`, () => HttpResponse.json([])),
    http.get(`${API}/workspaces/${WS}/dashboards`, () =>
      HttpResponse.json([{ id: DB, name: "Sales overview", updated_at: current.updated_at }]),
    ),
    http.get(`${API}/workspaces/${WS}/dashboards/${DB}`, () => HttpResponse.json(current)),
    http.put(`${API}/workspaces/${WS}/dashboards/${DB}/spec`, async ({ request }) => {
      const body = (await request.json()) as Saved;
      saves.push(body);
      opts.onSave?.(body);
      if (opts.conflict)
        return HttpResponse.json(
          {
            detail: {
              message: "This dashboard was changed elsewhere. Reload to see the latest version.",
              revision: 5,
            },
          },
          { status: 409 },
        );
      current = { ...current, spec: body.spec, revision: body.revision + 1 };
      return HttpResponse.json(current);
    }),
    http.post(`${API}/workspaces/${WS}/dashboards/${DB}/data`, () =>
      HttpResponse.json({ widgets: {} }),
    ),
    http.get(`${API}/workspaces/${WS}/dashboards/${DB}/versions`, () =>
      HttpResponse.json([{ number: 1, note: "first", created_at: "2026-11-29T10:00:00Z" }]),
    ),
    http.post(`${API}/workspaces/${WS}/dashboards/${DB}/versions/1/restore`, () => {
      current = {
        ...current,
        spec: { ...base().spec, title: "Restored" },
        revision: current.revision + 1,
      };
      return HttpResponse.json(current);
    }),
  );
  return saves;
}

const editorUrl = `/w/${WS}/dashboards/${DB}/edit`;

test("home lists dashboards and creates a new one", async () => {
  routes();
  let created = "";
  server.use(
    http.post(`${API}/workspaces/${WS}/dashboards`, async ({ request }) => {
      created = ((await request.json()) as { name: string }).name;
      return HttpResponse.json(base(), { status: 201 });
    }),
  );
  renderApp(`/w/${WS}`, new FakeAuth(ALICE));
  expect(await screen.findByRole("link", { name: "Sales overview" })).toHaveAttribute(
    "href",
    `/w/${WS}/dashboards/${DB}`,
  );
  await userEvent.click(screen.getByRole("button", { name: "New dashboard" }));
  await userEvent.type(screen.getByLabelText("Dashboard name"), "Q1 review");
  await userEvent.click(screen.getByRole("button", { name: "Create" }));
  await waitFor(() => expect(created).toBe("Q1 review"));
  expect(await screen.findByRole("button", { name: "Add KPI" })).toBeInTheDocument();
});

test("adding and configuring a widget autosaves the spec with its revision", async () => {
  const saves = routes();
  const { container } = renderApp(editorUrl, new FakeAuth(ALICE));
  await userEvent.click(await screen.findByRole("button", { name: "Add KPI" }));
  await userEvent.selectOptions(screen.getByLabelText("Measure"), "Total");
  await userEvent.selectOptions(screen.getByLabelText("Date column"), "d");
  await userEvent.selectOptions(screen.getByLabelText("Compare with"), "previous_period");
  await waitFor(() => expect(saves.length).toBeGreaterThan(0), { timeout: 3000 });
  const last = saves[saves.length - 1];
  const widget = last?.spec.pages[0]?.widgets[0];
  expect(widget).toMatchObject({
    type: "kpi",
    dataset_id: DS,
    measure: "Total",
    time_field: "d",
    grain: "month",
    comparison: { kind: "previous_period" },
  });
  expect(last?.spec.pages[0]?.layout.desktop[0]).toMatchObject({ i: widget?.id, w: 3, h: 2 });
  expect(await screen.findByText("Saved")).toBeInTheDocument();
  await expectNoA11yViolations(container);
});

test("undo and redo", async () => {
  routes();
  renderApp(editorUrl, new FakeAuth(ALICE));
  await userEvent.click(await screen.findByRole("button", { name: "Add text" }));
  const canvas = screen.getByTestId("dashboard");
  expect(within(canvas).getAllByRole("region")).toHaveLength(1);
  await userEvent.click(screen.getByRole("button", { name: "Undo" }));
  expect(within(canvas).queryAllByRole("region")).toHaveLength(0);
  await userEvent.click(screen.getByRole("button", { name: "Redo" }));
  expect(within(canvas).getAllByRole("region")).toHaveLength(1);
});

test("a save conflict shows a reload banner", async () => {
  routes({ conflict: true });
  renderApp(editorUrl, new FakeAuth(ALICE));
  await userEvent.click(await screen.findByRole("button", { name: "Add text" }));
  expect(await screen.findByText(/changed elsewhere/, {}, { timeout: 3000 })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Reload" })).toBeInTheDocument();
});

test("pages can be added and renamed", async () => {
  const saves = routes();
  renderApp(editorUrl, new FakeAuth(ALICE));
  await userEvent.click(await screen.findByRole("button", { name: "Add page" }));
  expect(screen.getByRole("tab", { name: "Page 2" })).toHaveAttribute("aria-selected", "true");
  const title = screen.getByLabelText("Page title");
  await userEvent.clear(title);
  await userEvent.type(title, "Detail");
  expect(screen.getByRole("tab", { name: "Detail" })).toBeInTheDocument();
  await waitFor(
    () => expect(saves.at(-1)?.spec.pages.map((p) => p.title)).toEqual(["Page 1", "Detail"]),
    { timeout: 3000 },
  );
});

test("position fields move a widget without dragging", async () => {
  const saves = routes();
  renderApp(editorUrl, new FakeAuth(ALICE));
  await userEvent.click(await screen.findByRole("button", { name: "Add text" }));
  const width = screen.getByLabelText("Width (columns)");
  await userEvent.clear(width);
  await userEvent.type(width, "8");
  await waitFor(() => expect(saves.at(-1)?.spec.pages[0]?.layout.desktop[0]?.w).toBe(8), {
    timeout: 3000,
  });
});

test("versions can be restored", async () => {
  routes();
  renderApp(editorUrl, new FakeAuth(ALICE));
  await userEvent.click(await screen.findByRole("button", { name: "Versions" }));
  await userEvent.click(await screen.findByRole("button", { name: "Restore version 1" }));
  await userEvent.click(screen.getByRole("button", { name: "Yes, restore" }));
  expect(await screen.findByLabelText("Dashboard title")).toHaveValue("Restored");
});

test("the viewer shows the dashboard read-only with page tabs", async () => {
  routes();
  renderApp(`/w/${WS}/dashboards/${DB}`, new FakeAuth(ALICE));
  expect(await screen.findByRole("heading", { name: "Sales overview" })).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Edit" })).toHaveAttribute("href", editorUrl);
  expect(screen.queryByRole("button", { name: "Add KPI" })).not.toBeInTheDocument();
});

// --- M1.4 review fixes -------------------------------------------------------

test("a rejected save shows the reason and stops retrying", async () => {
  let attempts = 0;
  routes();
  server.use(
    http.put(`${API}/workspaces/${WS}/dashboards/${DB}/spec`, () => {
      attempts += 1;
      return HttpResponse.json({ detail: "pages[0]: something is wrong" }, { status: 422 });
    }),
  );
  renderApp(editorUrl, new FakeAuth(ALICE));
  await userEvent.click(await screen.findByRole("button", { name: "Add text" }));
  expect(
    await screen.findByText(/Couldn't save: pages\[0\]: something is wrong/, {}, { timeout: 3000 }),
  ).toBeInTheDocument();
  await new Promise((r) => setTimeout(r, 1500));
  expect(attempts).toBe(1);
});

test("slow saves never cause a false conflict", async () => {
  let current = base();
  const revisions: number[] = [];
  routes();
  server.use(
    http.put(`${API}/workspaces/${WS}/dashboards/${DB}/spec`, async ({ request }) => {
      const body = (await request.json()) as Saved;
      revisions.push(body.revision);
      await new Promise((r) => setTimeout(r, 1300));
      if (body.revision !== current.revision)
        return HttpResponse.json(
          { detail: { message: "changed elsewhere", revision: current.revision } },
          { status: 409 },
        );
      current = { ...current, spec: body.spec, revision: current.revision + 1 };
      return HttpResponse.json(current);
    }),
  );
  renderApp(editorUrl, new FakeAuth(ALICE));
  await userEvent.click(await screen.findByRole("button", { name: "Add text" }));
  await new Promise((r) => setTimeout(r, 1200)); // first save now in flight
  await userEvent.click(screen.getByRole("button", { name: "Add KPI" }));
  await waitFor(() => expect(current.spec.pages[0]?.widgets).toHaveLength(2), { timeout: 6000 });
  expect(screen.queryByText(/changed elsewhere/)).not.toBeInTheDocument();
  expect(revisions).toEqual([1, 2]);
}, 10_000);

test("preview saves pending edits first", async () => {
  const saves = routes();
  renderApp(editorUrl, new FakeAuth(ALICE));
  await userEvent.click(await screen.findByRole("button", { name: "Add text" }));
  await userEvent.click(screen.getByRole("link", { name: "Preview" }));
  await waitFor(() => expect(saves.at(-1)?.spec.pages[0]?.widgets).toHaveLength(1));
});

test("keyboard users can select and deselect widgets", async () => {
  routes();
  renderApp(editorUrl, new FakeAuth(ALICE));
  await userEvent.click(await screen.findByRole("button", { name: "Add text" }));
  await userEvent.keyboard("{Escape}");
  expect(screen.queryByLabelText("Width (columns)")).not.toBeInTheDocument();
  const select = screen.getByRole("button", { name: "Edit widget text" });
  select.focus();
  await userEvent.keyboard("{Enter}");
  expect(select).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByLabelText("Width (columns)")).toBeInTheDocument();
});

test("filter choices load once the filter is saved", async () => {
  let saved = false;
  routes({ onSave: () => (saved = true) });
  server.use(
    http.post(`${API}/workspaces/${WS}/dashboards/${DB}/filters/:wid/options`, () =>
      saved
        ? HttpResponse.json({ values: ["Villa"] })
        : HttpResponse.json({ detail: "Filter not found" }, { status: 404 }),
    ),
  );
  renderApp(editorUrl, new FakeAuth(ALICE));
  await userEvent.click(await screen.findByRole("button", { name: "Add filter" }));
  await userEvent.selectOptions(screen.getByLabelText("Field"), "unit_type");
  expect(
    await screen.findByRole("option", { name: "Villa" }, { timeout: 4000 }),
  ).toBeInTheDocument();
});
