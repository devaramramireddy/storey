import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";

import { expectNoA11yViolations } from "./test/axe";
import { ALICE, API, FakeAuth, renderApp } from "./test/renderApp";
import { server } from "./test/server";

const WS = { id: "0190a000-0000-7000-8000-000000000001", name: "Acme Realty", role: "owner" };
const USER = {
  id: "0190a000-0000-7000-8000-0000000000aa",
  email: "alice@example.com",
  display_name: "Alice",
};

function meReturns(workspaces: unknown[]) {
  server.use(http.get(`${API}/me`, () => HttpResponse.json({ user: USER, workspaces })));
}

describe("signed out", () => {
  test("shows the product name with sign-in and sign-up buttons", async () => {
    const { container } = renderApp("/", new FakeAuth());
    expect(await screen.findByRole("heading", { name: "Storey" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sign in" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Create an account" })).toBeInTheDocument();
    await expectNoA11yViolations(container);
  });

  test("sign-up button starts registration", async () => {
    const auth = new FakeAuth();
    renderApp("/", auth);
    await userEvent.click(await screen.findByRole("button", { name: "Create an account" }));
    expect(auth.signUp).toHaveBeenCalledOnce();
  });

  test("protected routes send you to the landing page", async () => {
    renderApp("/workspaces/new", new FakeAuth());
    expect(await screen.findByRole("button", { name: "Sign in" })).toBeInTheDocument();
  });
});

describe("signed in", () => {
  test("callback completes sign-in and continues", async () => {
    meReturns([]);
    const auth = new FakeAuth();
    renderApp("/callback", auth);
    expect(
      await screen.findByRole("heading", { name: "Create your workspace" }),
    ).toBeInTheDocument();
    expect(auth.completeSignIn).toHaveBeenCalledOnce();
  });

  test("with no workspaces you are taken to the create form", async () => {
    meReturns([]);
    const { container } = renderApp("/", new FakeAuth(ALICE));
    expect(
      await screen.findByRole("heading", { name: "Create your workspace" }),
    ).toBeInTheDocument();
    await expectNoA11yViolations(container);
  });

  test("blank name shows an inline error and sends nothing", async () => {
    meReturns([]);
    let posted = false;
    server.use(
      http.post(`${API}/workspaces`, () => {
        posted = true;
        return HttpResponse.json(WS, { status: 201 });
      }),
    );
    renderApp("/workspaces/new", new FakeAuth(ALICE));
    await userEvent.type(await screen.findByLabelText("Workspace name"), "   ");
    await userEvent.click(screen.getByRole("button", { name: "Create workspace" }));
    expect(await screen.findByText("Enter a workspace name")).toBeInTheDocument();
    expect(screen.getByLabelText("Workspace name")).toHaveAttribute("aria-invalid", "true");
    expect(posted).toBe(false);
  });

  test("creating a workspace lands on its empty home", async () => {
    meReturns([]);
    let body: unknown;
    let authHeader: string | null = null;
    server.use(
      http.post(`${API}/workspaces`, async ({ request }) => {
        body = await request.json();
        authHeader = request.headers.get("Authorization");
        return HttpResponse.json(WS, { status: 201 });
      }),
      http.get(`${API}/workspaces/${WS.id}`, () => HttpResponse.json(WS)),
      http.get(`${API}/workspaces/${WS.id}/datasets`, () => HttpResponse.json([])),
      http.get(`${API}/workspaces/${WS.id}/dashboards`, () => HttpResponse.json([])),
    );
    const { container } = renderApp("/workspaces/new", new FakeAuth(ALICE));
    await userEvent.type(await screen.findByLabelText("Workspace name"), "Acme Realty");
    await userEvent.click(screen.getByRole("button", { name: "Create workspace" }));
    expect(await screen.findByRole("heading", { name: "Acme Realty" })).toBeInTheDocument();
    expect(await screen.findByText("No dashboards yet")).toBeInTheDocument();
    expect(body).toEqual({ name: "Acme Realty" });
    expect(authHeader).toBe("Bearer token-alice");
    await expectNoA11yViolations(container);
  });

  test("server validation errors are shown inline", async () => {
    meReturns([]);
    server.use(
      http.post(`${API}/workspaces`, () =>
        HttpResponse.json(
          { detail: [{ msg: "Value error, Workspace name must be between 1 and 80 characters" }] },
          { status: 422 },
        ),
      ),
    );
    renderApp("/workspaces/new", new FakeAuth(ALICE));
    await userEvent.type(await screen.findByLabelText("Workspace name"), "x");
    await userEvent.click(screen.getByRole("button", { name: "Create workspace" }));
    expect(
      await screen.findByText("Workspace name must be between 1 and 80 characters"),
    ).toBeInTheDocument();
  });

  test("with workspaces you land on the first one", async () => {
    meReturns([WS]);
    server.use(http.get(`${API}/workspaces/${WS.id}`, () => HttpResponse.json(WS)));
    renderApp("/", new FakeAuth(ALICE));
    expect(await screen.findByRole("heading", { name: "Acme Realty" })).toBeInTheDocument();
  });

  test("identity provider outage shows a friendly message", async () => {
    server.use(
      http.get(`${API}/me`, () =>
        HttpResponse.json({ detail: "Identity provider unavailable" }, { status: 503 }),
      ),
    );
    renderApp("/", new FakeAuth(ALICE));
    expect(
      await screen.findByText("Sign-in service unavailable, try again shortly"),
    ).toBeInTheDocument();
  });

  test("an expired session (401) signs you in again", async () => {
    server.use(http.get(`${API}/me`, () => HttpResponse.json({}, { status: 401 })));
    const auth = new FakeAuth(ALICE);
    renderApp("/", auth);
    await waitFor(() => expect(auth.signIn).toHaveBeenCalledOnce());
  });

  test("a repeated 401 right after re-sign-in stops instead of looping", async () => {
    sessionStorage.setItem("storey.reauthAt", String(Date.now()));
    server.use(http.get(`${API}/me`, () => HttpResponse.json({}, { status: 401 })));
    const auth = new FakeAuth(ALICE);
    renderApp("/", auth);
    const button = await screen.findByRole("button", { name: "Sign in again" });
    expect(screen.getByText("We couldn't restore your session.")).toBeInTheDocument();
    expect(auth.signIn).not.toHaveBeenCalled();
    await userEvent.click(button);
    expect(auth.signIn).toHaveBeenCalledOnce();
  });

  test("a workspace you cannot access shows not found", async () => {
    server.use(
      http.get(`${API}/workspaces/${WS.id}`, () =>
        HttpResponse.json({ detail: "Workspace not found" }, { status: 404 }),
      ),
    );
    renderApp(`/w/${WS.id}`, new FakeAuth(ALICE));
    expect(await screen.findByText("Workspace not found")).toBeInTheDocument();
  });

  test("sign out button signs you out", async () => {
    server.use(http.get(`${API}/workspaces/${WS.id}`, () => HttpResponse.json(WS)));
    const auth = new FakeAuth(ALICE);
    renderApp(`/w/${WS.id}`, auth);
    await userEvent.click(await screen.findByRole("button", { name: "Sign out" }));
    expect(auth.signOut).toHaveBeenCalledOnce();
  });
});

describe("session restore", () => {
  test("a reload tries a silent sign-in once, returning to the same page", async () => {
    const auth = new FakeAuth();
    auth.restore.mockResolvedValueOnce(true);
    renderApp("/w/x/dashboards/y", auth);
    await waitFor(() => expect(auth.restore).toHaveBeenCalledWith("/w/x/dashboards/y"));
    expect(screen.queryByRole("button", { name: "Sign in" })).not.toBeInTheDocument();
  });

  test("when the silent sign-in was already tried, the landing page shows", async () => {
    const auth = new FakeAuth();
    renderApp("/w/x", auth);
    expect(await screen.findByRole("button", { name: "Sign in" })).toBeInTheDocument();
    expect(auth.restore).toHaveBeenCalledOnce();
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(auth.signIn).toHaveBeenCalledWith("/w/x");
  });

  test("the callback returns to the deep link", async () => {
    server.use(
      http.get(`${API}/workspaces/x`, () =>
        HttpResponse.json({ id: "x", name: "Acme", role: "owner" }),
      ),
      http.get(`${API}/workspaces/x/datasets`, () => HttpResponse.json([])),
      http.get(`${API}/workspaces/x/dashboards`, () => HttpResponse.json([])),
    );
    const auth = new FakeAuth();
    auth.completeSignIn.mockImplementationOnce(async () => {
      auth.user = ALICE;
      return { user: ALICE, returnTo: "/w/x" };
    });
    renderApp("/callback", auth);
    expect(await screen.findByRole("heading", { name: "Acme" })).toBeInTheDocument();
  });

  test("a callback that says login is required lands signed out on the deep link", async () => {
    const auth = new FakeAuth();
    auth.completeSignIn.mockImplementationOnce(async () => ({ user: null, returnTo: "/w/x" }));
    renderApp("/callback", auth);
    expect(await screen.findByRole("button", { name: "Sign in" })).toBeInTheDocument();
  });

  test("public links load without checking the workspace session", async () => {
    server.use(
      http.get(`${API}/public/p/abc`, () => HttpResponse.json({ detail: "x" }, { status: 404 })),
    );
    const auth = new FakeAuth();
    const getUser = vi.spyOn(auth, "getUser");
    renderApp("/p/abc", auth);
    expect(await screen.findByText("This dashboard isn't available")).toBeInTheDocument();
    expect(getUser).not.toHaveBeenCalled();
    expect(auth.restore).not.toHaveBeenCalled();
  });
});
