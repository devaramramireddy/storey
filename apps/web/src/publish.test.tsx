import { emptyDashboard } from "@storey/dashboard-spec";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { delay, http, HttpResponse } from "msw";
import { createMemoryRouter, RouterProvider } from "react-router";

import App from "./App";
import { expectNoA11yViolations } from "./test/axe";
import { ALICE, API, FakeAuth, renderApp } from "./test/renderApp";
import { server } from "./test/server";

const WS = "0190a000-0000-7000-8000-000000000001";
const DS = "0190a000-0000-7000-8000-0000000000d1";
const DB = "0190a000-0000-7000-8000-0000000000b1";
const SLUG = "AbCdEfGhIjKlMnOpQrStUv";

function editorRoutes(check: () => object) {
  const spec = emptyDashboard("Sales");
  const published: {
    body?: Record<string, unknown>;
    status: string;
    chatEnabled: boolean;
    tokenBudget: number;
  } = { status: "none", chatEnabled: true, tokenBudget: 100_000 };
  server.use(
    http.get(`${API}/workspaces/${WS}`, () =>
      HttpResponse.json({ id: WS, name: "Acme", role: "owner" }),
    ),
    http.get(`${API}/workspaces/${WS}/model`, () =>
      HttpResponse.json({ datasets: [], relationships: [], functions: [] }),
    ),
    http.get(`${API}/workspaces/${WS}/dashboards/${DB}`, () =>
      HttpResponse.json({
        id: DB,
        name: "Sales",
        spec,
        revision: 1,
        updated_at: "2026-11-29T10:00:00Z",
      }),
    ),
    http.post(`${API}/workspaces/${WS}/dashboards/${DB}/publish/check`, () =>
      HttpResponse.json(check()),
    ),
    http.post(`${API}/workspaces/${WS}/dashboards/${DB}/publish`, async ({ request }) => {
      published.body = (await request.json()) as Record<string, unknown>;
      published.status = "live";
      return HttpResponse.json(
        {
          slug: SLUG,
          status: "building",
          visibility: published.body.visibility,
          url: `/p/${SLUG}`,
          k: 5,
        },
        { status: 202 },
      );
    }),
    http.get(`${API}/workspaces/${WS}/dashboards/${DB}/publication`, () =>
      published.status === "none"
        ? HttpResponse.json({ detail: "Not published" }, { status: 404 })
        : HttpResponse.json({
            slug: SLUG,
            status: published.status,
            visibility: "public",
            url: `/p/${SLUG}`,
            k: 5,
            emails: [],
            chat_enabled: published.chatEnabled,
            monthly_token_budget: published.tokenBudget,
          }),
    ),
    http.patch(`${API}/workspaces/${WS}/dashboards/${DB}/publication/chat`, async ({ request }) => {
      const body = (await request.json()) as {
        enabled: boolean;
        monthly_token_budget: number;
      };
      published.chatEnabled = body.enabled;
      published.tokenBudget = body.monthly_token_budget;
      return HttpResponse.json({
        slug: SLUG,
        status: published.status,
        visibility: "public",
        url: `/p/${SLUG}`,
        k: 5,
        chat_enabled: published.chatEnabled,
        monthly_token_budget: published.tokenBudget,
      });
    }),
    http.delete(`${API}/workspaces/${WS}/dashboards/${DB}/publication`, () => {
      published.status = "none";
      return new HttpResponse(null, { status: 204 });
    }),
  );
  return published;
}

const CLEAN = { issues: [], row_level_tables: [], combinations: 1, max_combinations: 2000 };
const BLOCKED = {
  ...CLEAN,
  issues: [
    {
      widget_id: "b1",
      column: "email",
      message: "[email] holds personal data (Email address), so its values can't be shown.",
      blocking: true,
      dataset_id: DS,
    },
  ],
};

async function openDialog() {
  renderApp(`/w/${WS}/dashboards/${DB}/edit`, new FakeAuth(ALICE));
  await userEvent.click(
    await screen.findByRole("button", { name: "Publish" }, { timeout: 5000 }), // lazy editor chunk
  );
  return screen.findByRole("dialog", { name: "Publish dashboard" });
}

test("publishing is blocked until privacy issues are fixed", async () => {
  let result: object = BLOCKED;
  editorRoutes(() => result);
  const dialog = await openDialog();
  const publish = within(dialog).getByRole("button", { name: "Publish now" });
  expect(publish).toBeDisabled();
  await userEvent.click(within(dialog).getByRole("button", { name: "Check privacy" }));
  expect(await within(dialog).findByText(/holds personal data/)).toBeInTheDocument();
  expect(within(dialog).getByRole("link", { name: /Fix on the dataset page/ })).toHaveAttribute(
    "href",
    `/w/${WS}/datasets/${DS}`,
  );
  expect(publish).toBeDisabled();
  result = CLEAN;
  await userEvent.click(within(dialog).getByRole("button", { name: "Check privacy" }));
  await waitFor(() => expect(publish).toBeEnabled());
  await expectNoA11yViolations(dialog);
});

test("public tables of individual rows need explicit confirmation", async () => {
  editorRoutes(() => ({
    ...CLEAN,
    row_level_tables: [{ widget_id: "t1", title: "Listings", columns: ["community", "unit_type"] }],
  }));
  const dialog = await openDialog();
  await userEvent.click(within(dialog).getByRole("button", { name: "Check privacy" }));
  expect(await within(dialog).findByText(/Listings/)).toBeInTheDocument();
  expect(within(dialog).getByText(/community, unit_type/)).toBeInTheDocument();
  const publish = within(dialog).getByRole("button", { name: "Publish now" });
  expect(publish).toBeDisabled();
  await userEvent.click(
    within(dialog).getByRole("checkbox", { name: /I have checked exactly what will be shown/ }),
  );
  expect(publish).toBeEnabled();
});

test("invited links need at least one email", async () => {
  const published = editorRoutes(() => CLEAN);
  const dialog = await openDialog();
  await userEvent.click(within(dialog).getByRole("radio", { name: /Invited people/ }));
  await userEvent.click(within(dialog).getByRole("button", { name: "Check privacy" }));
  const publish = within(dialog).getByRole("button", { name: "Publish now" });
  await waitFor(() => expect(within(dialog).getByText(/No privacy issues/)).toBeInTheDocument());
  expect(publish).toBeDisabled();
  await userEvent.type(
    within(dialog).getByLabelText(/Email addresses/),
    "bob@example.com{enter}eve@example.com",
  );
  expect(publish).toBeEnabled();
  await userEvent.click(publish);
  await waitFor(() =>
    expect(published.body?.emails).toEqual(["bob@example.com", "eve@example.com"]),
  );
});

test("after publishing there is a copyable link and it can be unpublished", async () => {
  const writeText = vi.fn(async () => {});
  Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
  const published = editorRoutes(() => CLEAN);
  const dialog = await openDialog();
  await userEvent.click(within(dialog).getByRole("button", { name: "Check privacy" }));
  await waitFor(() =>
    expect(within(dialog).getByRole("button", { name: "Publish now" })).toBeEnabled(),
  );
  await userEvent.click(within(dialog).getByRole("button", { name: "Publish now" }));
  expect(published.body).toMatchObject({ visibility: "public", k: 5 });
  expect(await within(dialog).findByText("Live", {}, { timeout: 4000 })).toBeInTheDocument();
  const link = within(dialog).getByLabelText("Link");
  expect((link as HTMLInputElement).value).toBe(`${window.location.origin}/p/${SLUG}`);
  await userEvent.click(within(dialog).getByRole("button", { name: "Copy link" }));
  expect(writeText).toHaveBeenCalledWith(`${window.location.origin}/p/${SLUG}`);
  await userEvent.click(within(dialog).getByRole("button", { name: "Unpublish" }));
  await userEvent.click(within(dialog).getByRole("button", { name: "Yes, unpublish" }));
  await waitFor(() => expect(published.status).toBe("none"));
  expect(within(dialog).queryByLabelText("Link")).not.toBeInTheDocument();
}, 10_000);

test("an owner can disable viewer chat and set its monthly budget", async () => {
  const published = editorRoutes(() => CLEAN);
  const dialog = await openDialog();
  await userEvent.click(within(dialog).getByRole("button", { name: "Check privacy" }));
  await waitFor(() =>
    expect(within(dialog).getByRole("button", { name: "Publish now" })).toBeEnabled(),
  );
  await userEvent.click(within(dialog).getByRole("button", { name: "Publish now" }));
  expect(await within(dialog).findByText("Live", {}, { timeout: 4000 })).toBeInTheDocument();
  await userEvent.click(
    within(dialog).getByRole("checkbox", {
      name: "Let viewers ask questions about the published data",
    }),
  );
  const budget = within(dialog).getByLabelText("Monthly token budget");
  await userEvent.clear(budget);
  await userEvent.type(budget, "25000");
  await userEvent.click(within(dialog).getByRole("button", { name: "Save chat settings" }));
  await waitFor(() => {
    expect(published.chatEnabled).toBe(false);
    expect(published.tokenBudget).toBe(25_000);
  });
});

// --- viewer --------------------------------------------------------------------

const PAYLOAD = {
  title: "Dubai sales",
  chat_enabled: true,
  theme: { palette: "storey", mode: "light", font: "inter" },
  published_at: "2026-11-29T10:00:00Z",
  suppressed: true,
  k: 5,
  pages: [
    {
      id: "p1",
      title: "Overview",
      layout: {
        desktop: [
          { i: "f1", x: 0, y: 0, w: 4, h: 2 },
          { i: "k1", x: 4, y: 0, w: 4, h: 2 },
          { i: "t1", x: 0, y: 2, w: 8, h: 4 },
        ],
      },
      widgets: [
        { id: "f1", type: "filter", title: "Unit type", field: "unit_type", control: "dropdown" },
        { id: "k1", type: "kpi", title: "Total sales", measure: "Total" },
        {
          id: "t1",
          type: "table",
          title: "By type",
          dimensions: ["unit_type"],
          measures: ["Deals"],
        },
      ],
      filters: {
        f1: [
          { key: "all", label: "All" },
          { key: "v0", label: "Villa" },
        ],
      },
      formats: { k1: { Total: { format: "currency", decimals: 0, currency: "AED" } } },
      results: {
        all: {
          k1: { columns: ["Total"], rows: [[1300]] },
          t1: {
            columns: ["unit_type", "Deals"],
            rows: [
              ["Townhouse", 7],
              ["Villa", 6],
            ],
          },
        },
        "f1=v0": {
          k1: { hidden: true },
          t1: { columns: ["unit_type", "Deals"], rows: [["Villa", 6]] },
        },
      },
    },
  ],
};

test("the public viewer shows precomputed results and switches them with filters", async () => {
  server.use(http.get(`${API}/public/p/${SLUG}`, () => HttpResponse.json(PAYLOAD)));
  const { container } = renderApp(`/p/${SLUG}`, new FakeAuth(null));
  expect(await screen.findByRole("heading", { name: "Dubai sales" })).toBeInTheDocument();
  expect(await screen.findByText("AED 1,300")).toBeInTheDocument();
  expect(screen.getByRole("cell", { name: "Townhouse" })).toBeInTheDocument();
  expect(screen.getByText(/Some small groups are hidden to protect privacy/)).toBeInTheDocument();
  await userEvent.selectOptions(screen.getByRole("combobox", { name: "Unit type" }), "Villa");
  expect(await screen.findByText("Hidden for privacy")).toBeInTheDocument();
  expect(screen.queryByRole("cell", { name: "Townhouse" })).not.toBeInTheDocument();
  await expectNoA11yViolations(container);
});

test("public chat shows exploratory provenance from the published data", async () => {
  let requestBody: Record<string, unknown> = {};
  server.use(
    http.get(`${API}/public/p/${SLUG}`, () => HttpResponse.json(PAYLOAD)),
    http.post(`${API}/public/p/${SLUG}/chat`, async ({ request }) => {
      requestBody = (await request.json()) as Record<string, unknown>;
      return HttpResponse.json({
        answer: "There are 13 deals.",
        status: "exploratory",
        refusal_code: null,
        provenance: [
          {
            source_id: "t1",
            label: "By type",
            measures: ["Deals"],
            dimensions: ["unit_type"],
            filters: [],
            time_range: null,
          },
        ],
      });
    }),
  );
  renderApp(`/p/${SLUG}`, new FakeAuth(null));
  await userEvent.click(await screen.findByRole("button", { name: "Ask about this data" }));
  const question = await screen.findByLabelText("Question about this dashboard");
  await userEvent.type(question, "How many deals are there?");
  await userEvent.click(screen.getByRole("button", { name: "Ask" }));
  expect(await screen.findByText("There are 13 deals.")).toBeInTheDocument();
  expect(screen.getByText("Exploratory")).toBeInTheDocument();
  await userEvent.click(screen.getByText("Data sources"));
  expect(
    within(screen.getByRole("list", { name: "Conversation" })).getByText("By type"),
  ).toBeInTheDocument();
  expect(requestBody.question).toBe("How many deals are there?");
  expect(requestBody.session_id).toMatch(/^[0-9a-f-]{36}$/);
});

test("a missing dashboard says it isn't available", async () => {
  server.use(
    http.get(`${API}/public/p/${SLUG}`, () =>
      HttpResponse.json({ detail: "This dashboard isn't available" }, { status: 404 }),
    ),
  );
  renderApp(`/p/${SLUG}`, new FakeAuth(null));
  expect(await screen.findByText("This dashboard isn't available")).toBeInTheDocument();
});

test("the previous publication is cleared while a different link loads", async () => {
  server.use(
    http.get(`${API}/public/p/${SLUG}`, () => HttpResponse.json(PAYLOAD)),
    http.get(`${API}/public/p/missing`, async () => {
      await delay(300);
      return new HttpResponse(null, { status: 404 });
    }),
  );
  const router = createMemoryRouter([{ path: "*", element: <App apiBaseUrl={API} /> }], {
    initialEntries: [`/p/${SLUG}`],
  });
  render(<RouterProvider router={router} />);
  expect(await screen.findByText("Dubai sales")).toBeInTheDocument();
  await act(() => router.navigate("/p/missing"));
  expect(screen.queryByText("Dubai sales")).not.toBeInTheDocument();
  expect(await screen.findByText("This dashboard isn't available")).toBeInTheDocument();
});

test("invited links ask the viewer to sign in, then load with their token", async () => {
  let auth = "";
  server.use(
    http.get(`${API}/viewer/p/${SLUG}`, ({ request }) => {
      auth = request.headers.get("Authorization") ?? "";
      return HttpResponse.json(PAYLOAD);
    }),
  );
  renderApp(`/v/${SLUG}`, new FakeAuth(ALICE));
  expect(await screen.findByRole("heading", { name: "Dubai sales" })).toBeInTheDocument();
  expect(auth).toBe("Bearer token-alice");
});
