import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";

import { expectNoA11yViolations } from "./test/axe";
import { ALICE, API, FakeAuth, renderApp } from "./test/renderApp";
import { server } from "./test/server";

const WS = "0190a000-0000-7000-8000-000000000001";
const DS = "0190a000-0000-7000-8000-0000000000d1";
const UP = "0190a000-0000-7000-8000-0000000000a1";

const workspace = () =>
  http.get(`${API}/workspaces/${WS}`, () =>
    HttpResponse.json({ id: WS, name: "Acme Realty", role: "owner" }),
  );

const col = (name: string, classification: string, pii: string | null, extra: object = {}) => ({
  name,
  type: "string",
  classification,
  pii_type: pii,
  quasi_identifier: false,
  detected_classification: classification,
  detected_pii_type: pii,
  source: "detected",
  reviewed: pii === null,
  ...extra,
});

function detail(
  needsReview = 2,
  columns = [
    col("email", "confidential", "email"),
    col("emirates_id", "restricted", "national_id"),
    col("lead_id", "internal", null),
  ],
) {
  return {
    id: DS,
    name: "Leads",
    pinned: false,
    needs_review: needsReview,
    current_snapshot: {
      id: "s1",
      row_count: 5000,
      created_at: "2026-11-29T10:00:00Z",
      columns: [],
    },
    columns,
  };
}

test("confirm screen shows sensitivity badges", async () => {
  const column = (name: string, classification: string, pii: string | null) => ({
    name,
    original_name: name,
    type: "string",
    nullable: false,
    sample: ["x"],
    warnings: [],
    format: null,
    classification,
    pii_type: pii,
    quasi_identifier: false,
  });
  server.use(
    workspace(),
    http.get(`${API}/workspaces/${WS}/datasets`, () => HttpResponse.json([])),
    http.get(`${API}/workspaces/${WS}/uploads/${UP}`, () =>
      HttpResponse.json({
        id: UP,
        filename: "leads.csv",
        size_bytes: 1,
        status: "awaiting_confirmation",
        error: null,
        dataset_id: null,
        created_at: "2026-11-29T10:00:00Z",
        proposal: {
          format: "csv",
          tables: [
            {
              key: "main",
              label: "Data",
              sheet: null,
              row_count: 1,
              warnings: [],
              columns: [
                column("email", "confidential", "email"),
                column("eid", "restricted", "national_id"),
                column("lead_id", "internal", null),
              ],
            },
          ],
        },
      }),
    ),
  );
  renderApp(`/w/${WS}/uploads/${UP}/confirm`, new FakeAuth(ALICE));
  expect(await screen.findByText("Personal data: email")).toBeInTheDocument();
  expect(screen.getByText("Restricted: Emirates ID")).toBeInTheDocument();
});

test("home links to datasets and shows how many columns need review", async () => {
  server.use(
    workspace(),
    http.get(`${API}/workspaces/${WS}/datasets`, () =>
      HttpResponse.json([{ ...detail(), columns: undefined }]),
    ),
  );
  renderApp(`/w/${WS}`, new FakeAuth(ALICE));
  const link = await screen.findByRole("link", { name: "Leads" });
  expect(link).toHaveAttribute("href", `/w/${WS}/datasets/${DS}`);
  expect(screen.getByText("2 columns to review")).toBeInTheDocument();
});

describe("dataset page", () => {
  function routes(onPatch: (column: string, body: unknown) => void = () => {}, needs = 2) {
    let reviewed = false;
    server.use(
      workspace(),
      http.get(`${API}/workspaces/${WS}/datasets/${DS}`, () =>
        HttpResponse.json(detail(reviewed ? 0 : needs)),
      ),
      http.patch(
        `${API}/workspaces/${WS}/datasets/${DS}/columns/:column`,
        async ({ params, request }) => {
          const body = await request.json();
          onPatch(String(params.column), body);
          return HttpResponse.json(
            col(String(params.column), "internal", null, { source: "user", reviewed: true }),
          );
        },
      ),
      http.post(`${API}/workspaces/${WS}/datasets/${DS}/columns/review`, () => {
        reviewed = true;
        return HttpResponse.json(detail(0));
      }),
    );
  }

  test("lists columns with their sensitivity and a review banner", async () => {
    routes();
    const { container } = renderApp(`/w/${WS}/datasets/${DS}`, new FakeAuth(ALICE));
    expect(await screen.findByRole("heading", { name: "Leads" })).toBeInTheDocument();
    expect(
      screen.getByText("We found personal data in this dataset. Check each highlighted column."),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Sensitivity for email")).toHaveValue("confidential");
    expect(screen.getByLabelText("Personal data type for emirates_id")).toHaveValue("national_id");
    await expectNoA11yViolations(container);
  });

  test("raising sensitivity saves straight away", async () => {
    let sent: unknown;
    routes((_, b) => (sent = b));
    renderApp(`/w/${WS}/datasets/${DS}`, new FakeAuth(ALICE));
    await userEvent.selectOptions(
      await screen.findByLabelText("Sensitivity for lead_id"),
      "confidential",
    );
    await waitFor(() => expect(sent).toEqual({ classification: "confidential", pii_type: null }));
  });

  test("lowering below detected asks for a reason", async () => {
    let sent: { column?: string; body?: unknown } = {};
    routes((column, body) => (sent = { column, body }));
    renderApp(`/w/${WS}/datasets/${DS}`, new FakeAuth(ALICE));
    await userEvent.selectOptions(
      await screen.findByLabelText("Sensitivity for email"),
      "internal",
    );
    const dialog = await screen.findByRole("dialog", {
      name: "Why is this column less sensitive?",
    });
    await userEvent.type(within(dialog).getByLabelText("Reason"), "ok");
    await userEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    expect(await within(dialog).findByText("Write at least 5 characters")).toBeInTheDocument();
    expect(sent.column).toBeUndefined();
    await userEvent.type(within(dialog).getByLabelText("Reason"), " - shared team inbox");
    await userEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(sent).toEqual({
        column: "email",
        body: { classification: "internal", pii_type: "email", reason: "ok - shared team inbox" },
      }),
    );
  });

  test("clearing detected personal data asks for a reason", async () => {
    routes();
    renderApp(`/w/${WS}/datasets/${DS}`, new FakeAuth(ALICE));
    await userEvent.selectOptions(await screen.findByLabelText("Personal data type for email"), "");
    expect(
      await screen.findByRole("dialog", { name: "Why is this column less sensitive?" }),
    ).toBeInTheDocument();
  });

  test("cancelling the reason dialog keeps the old value", async () => {
    let sent = false;
    routes(() => (sent = true));
    renderApp(`/w/${WS}/datasets/${DS}`, new FakeAuth(ALICE));
    await userEvent.selectOptions(await screen.findByLabelText("Sensitivity for email"), "public");
    await userEvent.click(await screen.findByRole("button", { name: "Cancel" }));
    expect(screen.getByLabelText("Sensitivity for email")).toHaveValue("confidential");
    expect(sent).toBe(false);
  });

  test("mark all as reviewed clears the banner", async () => {
    routes();
    renderApp(`/w/${WS}/datasets/${DS}`, new FakeAuth(ALICE));
    await userEvent.click(await screen.findByRole("button", { name: "Mark all as reviewed" }));
    await waitFor(() =>
      expect(screen.queryByText(/We found personal data/)).not.toBeInTheDocument(),
    );
  });
});
