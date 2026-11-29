import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router";

import App from "../App";
import type { AuthClient, AuthUser } from "../auth";

export const API = "http://api.test";

export const ALICE: AuthUser = {
  accessToken: "token-alice",
  profile: { email: "alice@example.com", name: "Alice" },
};

export class FakeAuth implements AuthClient {
  user: AuthUser | null;
  signIn = vi.fn<(returnTo?: string) => Promise<void>>(async () => {});
  signUp = vi.fn<(returnTo?: string) => Promise<void>>(async () => {});
  signOut = vi.fn(async (): Promise<void> => {});
  restore = vi.fn<(returnTo: string) => Promise<boolean>>(async () => false);
  completeSignIn = vi.fn(async (): Promise<{ user: AuthUser | null; returnTo: string }> => {
    this.user = ALICE;
    return { user: ALICE, returnTo: "/" };
  });

  constructor(user: AuthUser | null = null) {
    this.user = user;
  }

  async getUser() {
    return this.user;
  }
}

export function renderApp(path: string, auth: AuthClient) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App auth={auth} apiBaseUrl={API} />
    </MemoryRouter>,
  );
}
