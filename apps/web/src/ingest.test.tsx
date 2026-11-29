import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";

import { expectNoA11yViolations } from "./test/axe";
import { ALICE, API, FakeAuth, renderApp } from "./test/renderApp";
import { pollConfig } from "./queries";
import { CORS, server } from "./test/server";

const WS = "0190a000-0000-7000-8000-000000000001";
const UP = "0190a000-0000-7000-8000-0000000000u1";

function workspace(role = "owner") {
  return http.get(`${API}/workspaces/${WS}`, () =>
    HttpResponse.json({ id: WS, name: "Acme Realty", role }),
  );
}

function datasets(list: unknown[] = []) {
  return http.get(`${API}/workspaces/${WS}/datasets`, () => HttpResponse.json(list));
}

const column = (name: string, type: string, extra: object = {}) => ({
  name,
  original_name: name,
  type,
  nullable: false,
  sample: ["a", "b"],
  warnings: [],
  format: null,
  ...extra,
});

function upload(status: string, extra: object = {}) {
  return {
    id: UP,
    filename: "sales.csv",
    size_bytes: 120,
    status,
    error: null,
    proposal: null,
    dataset_id: null,
    created_at: "2026-11-29T10:00:00Z",
    ...extra,
  };
}

const PROPOSAL = {
  format: "csv",
  tables: [
    {
      key: "main",
      label: "Data",
      sheet: null,
      row_count: 2,
      warnings: [],
      columns: [
        column("City", "string"),
        column("Units", "integer"),
        column("Size", "string", { warnings: ["Mixed numbers and text: kept as text"] }),
      ],
    },
  ],
};

const DATASET = {
  id: "0190a000-0000-7000-8000-0000000000d1",
  name: "Transactions",
  pinned: false,
  current_snapshot: {
    id: "0190a000-0000-7000-8000-0000000000s1",
    row_count: 20000,
    created_at: "2026-11-29T10:00:00Z",
    columns: [],
  },
};

describe("home datasets", () => {
  test("empty state invites an upload", async () => {
    server.use(workspace(), datasets());
    const { container } = renderApp(`/w/${WS}`, new FakeAuth(ALICE));
    expect(
      await screen.findByText("No data yet. Upload a CSV, Excel or Parquet file to get started."),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Upload data" })).toBeInTheDocument();
    await expectNoA11yViolations(container);
  });

  test("lists datasets with row counts", async () => {
    server.use(workspace(), datasets([DATASET]));
    renderApp(`/w/${WS}`, new FakeAuth(ALICE));
    expect(await screen.findByText("Transactions")).toBeInTheDocument();
    expect(screen.getByText("20,000 rows")).toBeInTheDocument();
  });

  test("viewers do not see upload or datasets", async () => {
    server.use(workspace("viewer"));
    renderApp(`/w/${WS}`, new FakeAuth(ALICE));
    expect(await screen.findByRole("heading", { name: "Acme Realty" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Upload data" })).not.toBeInTheDocument();
  });
});

describe("upload", () => {
  test("uploading a file leads to the confirm screen", async () => {
    let received: string | null = null;
    server.use(
      workspace(),
      datasets(),
      http.post(`${API}/workspaces/${WS}/uploads`, async ({ request }) => {
        // jsdom's multipart encoding can't be re-parsed by formData(); check the raw body.
        const raw = await request.text();
        received = /filename="([^"]+)"/.exec(raw)?.[1] ?? null;
        return HttpResponse.json(upload("pending"), { status: 202, headers: CORS });
      }),
      http.get(`${API}/workspaces/${WS}/uploads/${UP}`, () =>
        HttpResponse.json(upload("awaiting_confirmation", { proposal: PROPOSAL })),
      ),
    );
    const { container } = renderApp(`/w/${WS}/upload`, new FakeAuth(ALICE));
    await expectNoA11yViolations(container);
    const input = await screen.findByLabelText("Choose a file");
    await userEvent.upload(
      input,
      new File(["City,Units\nDubai,5\n"], "sales.csv", { type: "text/csv" }),
    );
    expect(
      await screen.findByRole("heading", { name: "Check your columns" }, { timeout: 3000 }),
    ).toBeInTheDocument();
    expect(received).toBe("sales.csv");
  });

  test("unsupported file types are rejected before uploading", async () => {
    server.use(workspace(), datasets());
    renderApp(`/w/${WS}/upload`, new FakeAuth(ALICE));
    const input = await screen.findByLabelText("Choose a file");
    await userEvent.upload(input, new File(["x"], "notes.pdf"), { applyAccept: false });
    expect(
      await screen.findByText("Upload a CSV, TSV, Excel (.xlsx) or Parquet file."),
    ).toBeInTheDocument();
  });

  test("a failed upload shows the reason and lets you try again", async () => {
    server.use(
      workspace(),
      datasets(),
      http.post(`${API}/workspaces/${WS}/uploads`, () =>
        HttpResponse.json(upload("pending"), { status: 202, headers: CORS }),
      ),
      http.get(`${API}/workspaces/${WS}/uploads/${UP}`, () =>
        HttpResponse.json(upload("failed", { error: "The file is empty" })),
      ),
    );
    renderApp(`/w/${WS}/upload`, new FakeAuth(ALICE));
    await userEvent.upload(await screen.findByLabelText("Choose a file"), new File([""], "a.csv"));
    expect(await screen.findByText("The file is empty", {}, { timeout: 3000 })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Try another file" }));
    expect(screen.getByLabelText("Choose a file")).toBeInTheDocument();
  });
});

describe("confirm schema", () => {
  function confirmRoutes(onConfirm: (body: unknown) => void, proposal: object = PROPOSAL) {
    let confirmed = false;
    server.use(
      workspace(),
      datasets([DATASET]),
      http.get(`${API}/workspaces/${WS}/uploads/${UP}`, () =>
        HttpResponse.json(
          confirmed ? upload("ready") : upload("awaiting_confirmation", { proposal }),
        ),
      ),
      http.post(`${API}/workspaces/${WS}/uploads/${UP}/confirm`, async ({ request }) => {
        onConfirm(await request.json());
        confirmed = true;
        return HttpResponse.json(upload("building"), { status: 202 });
      }),
    );
  }

  test("edits are sent and you return home when the dataset is ready", async () => {
    let sent: unknown;
    confirmRoutes((b) => (sent = b));
    const { container } = renderApp(`/w/${WS}/uploads/${UP}/confirm`, new FakeAuth(ALICE));
    const name = await screen.findByLabelText("Column name for Units");
    await expectNoA11yViolations(container);
    await userEvent.clear(name);
    await userEvent.type(name, "units sold");
    await userEvent.selectOptions(screen.getByLabelText("Type for Units"), "decimal");
    await userEvent.click(screen.getByLabelText("Include City"));
    expect(screen.getByText("Mixed numbers and text: kept as text")).toBeInTheDocument();
    const datasetName = screen.getByLabelText("Dataset name");
    await userEvent.clear(datasetName);
    await userEvent.type(datasetName, "Sales");
    await userEvent.click(screen.getByRole("button", { name: "Create dataset" }));

    await waitFor(() => expect(sent).toBeDefined());
    expect(sent).toEqual({
      table_key: "main",
      dataset: { new_name: "Sales" },
      columns: [
        { source: "City", name: "City", type: "string", include: false },
        { source: "Units", name: "units sold", type: "decimal", include: true },
        { source: "Size", name: "Size", type: "string", include: true },
      ],
    });
    expect(await screen.findByText("Transactions", {}, { timeout: 4000 })).toBeInTheDocument(); // back on Home
  });

  test("excluding every column blocks submit", async () => {
    let sent = false;
    confirmRoutes(() => (sent = true));
    renderApp(`/w/${WS}/uploads/${UP}/confirm`, new FakeAuth(ALICE));
    for (const c of ["City", "Units", "Size"]) {
      await userEvent.click(await screen.findByLabelText(`Include ${c}`));
    }
    await userEvent.click(screen.getByRole("button", { name: "Create dataset" }));
    expect(await screen.findByText("Include at least one column")).toBeInTheDocument();
    expect(sent).toBe(false);
  });

  test("several tables: pick one, and add a version to an existing dataset", async () => {
    let sent: { table_key?: string; dataset?: unknown } = {};
    const two = {
      format: "xlsx",
      tables: [
        { ...PROPOSAL.tables[0], key: "sheet1-table1", label: "Sales report (table 1)" },
        {
          ...PROPOSAL.tables[0],
          key: "sheet1-table2",
          label: "Sales report (table 2)",
          columns: [column("Agent", "string")],
        },
      ],
    };
    confirmRoutes((b) => (sent = b as typeof sent), two);
    renderApp(`/w/${WS}/uploads/${UP}/confirm`, new FakeAuth(ALICE));
    await userEvent.click(await screen.findByLabelText(/Sales report \(table 2\)/));
    expect(screen.getByLabelText("Column name for Agent")).toBeInTheDocument();
    await userEvent.click(screen.getByLabelText("Add a new version of an existing dataset"));
    await userEvent.selectOptions(screen.getByLabelText("Existing dataset"), DATASET.id);
    await userEvent.click(screen.getByRole("button", { name: "Create dataset" }));
    await waitFor(() => expect(sent.table_key).toBe("sheet1-table2"));
    expect(sent.dataset).toEqual({ dataset_id: DATASET.id });
  });

  test("server errors are shown inline", async () => {
    server.use(
      workspace(),
      datasets(),
      http.get(`${API}/workspaces/${WS}/uploads/${UP}`, () =>
        HttpResponse.json(upload("awaiting_confirmation", { proposal: PROPOSAL })),
      ),
      http.post(`${API}/workspaces/${WS}/uploads/${UP}/confirm`, () =>
        HttpResponse.json({ detail: 'A dataset named "Sales" already exists' }, { status: 422 }),
      ),
    );
    renderApp(`/w/${WS}/uploads/${UP}/confirm`, new FakeAuth(ALICE));
    await userEvent.click(await screen.findByRole("button", { name: "Create dataset" }));
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText('A dataset named "Sales" already exists')).toBeInTheDocument();
  });
});

describe("stuck and failed uploads (M1.1 review)", () => {
  test("a failed build shows the reason and a way out instead of the form", async () => {
    server.use(
      workspace(),
      datasets(),
      http.get(`${API}/workspaces/${WS}/uploads/${UP}`, () =>
        HttpResponse.json(
          upload("failed", { proposal: PROPOSAL, error: "We could not read this file." }),
        ),
      ),
    );
    renderApp(`/w/${WS}/uploads/${UP}/confirm`, new FakeAuth(ALICE));
    expect(await screen.findByText("We could not read this file.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Try another file" })).toHaveAttribute(
      "href",
      `/w/${WS}/upload`,
    );
    expect(screen.queryByRole("button", { name: "Create dataset" })).not.toBeInTheDocument();
  });

  test("polling stops after a limit with a message", async () => {
    const saved = { ...pollConfig };
    pollConfig.intervalMs = 10;
    pollConfig.maxPolls = 3;
    try {
      server.use(
        workspace(),
        datasets(),
        http.post(`${API}/workspaces/${WS}/uploads`, () =>
          HttpResponse.json(upload("pending"), { status: 202, headers: CORS }),
        ),
        http.get(`${API}/workspaces/${WS}/uploads/${UP}`, () =>
          HttpResponse.json(upload("processing")),
        ),
      );
      renderApp(`/w/${WS}/upload`, new FakeAuth(ALICE));
      await userEvent.upload(
        await screen.findByLabelText("Choose a file"),
        new File(["a"], "a.csv"),
      );
      expect(
        await screen.findByText(/taking longer than expected/, {}, { timeout: 3000 }),
      ).toBeInTheDocument();
    } finally {
      Object.assign(pollConfig, saved);
    }
  });
});
