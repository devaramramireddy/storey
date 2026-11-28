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
  signIn = vi.fn(async () => {});
  signUp = vi.fn(async () => {});
  signOut = vi.fn(async () => {});
  completeSignIn = vi.fn(async () => {
    this.user = ALICE;
    return ALICE;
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
