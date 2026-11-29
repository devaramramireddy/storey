import {
  ErrorResponse,
  InMemoryWebStorage,
  UserManager,
  WebStorageStateStore,
} from "oidc-client-ts";

export interface AuthUser {
  accessToken: string;
  profile: { email?: string; name?: string };
}

/** What the app needs from the identity provider. Swapped for a fake in tests. */
export interface AuthClient {
  getUser(): Promise<AuthUser | null>;
  signIn(returnTo?: string): Promise<void>;
  signUp(returnTo?: string): Promise<void>;
  signOut(): Promise<void>;
  /** Try a silent sign-in (prompt=none) once; true if the browser is being redirected. */
  restore(returnTo: string): Promise<boolean>;
  /** user is null when the identity provider says the person must sign in. */
  completeSignIn(): Promise<{ user: AuthUser | null; returnTo: string }>;
}

export const SILENT_KEY = "storey.silentTried";
const SILENT_WINDOW_MS = 5 * 60_000;

type KeyValueStorage = Pick<Storage, "getItem" | "setItem">;

/** At most one silent sign-in per tab every five minutes, so a failure can never loop. */
export function shouldTrySilent(storage: KeyValueStorage, now = Date.now()): boolean {
  try {
    const last = Number(storage.getItem(SILENT_KEY));
    if (Number.isFinite(last) && last > 0 && now - last < SILENT_WINDOW_MS) return false;
    storage.setItem(SILENT_KEY, String(now));
    return true;
  } catch {
    return false;
  }
}

/** Signed in: the next reload may try again (the window only stops failure loops). */
export function silentSucceeded(storage: Pick<Storage, "removeItem">): void {
  try {
    storage.removeItem(SILENT_KEY);
  } catch {
    // storage unavailable: nothing to clear
  }
}

/** Only same-origin paths; anything else (or the callback itself) goes home. */
export function safeReturnTo(value: unknown): string {
  if (typeof value !== "string") return "/";
  if (!value.startsWith("/") || value.startsWith("//") || value.startsWith("/\\")) return "/";
  if (value === "/callback" || value.startsWith("/callback?")) return "/";
  return value;
}

function returnToOf(state: unknown): string {
  return safeReturnTo((state as { returnTo?: unknown } | null | undefined)?.returnTo);
}

interface OidcConfig {
  issuer: string;
  clientId: string;
  appUrl: string;
}

/** Keycloak via Authorization Code + PKCE. Tokens live in memory only (never localStorage). */
export class OidcAuthClient implements AuthClient {
  private readonly manager: UserManager;

  constructor({ issuer, clientId, appUrl }: OidcConfig) {
    this.manager = new UserManager({
      authority: issuer,
      client_id: clientId,
      redirect_uri: `${appUrl}/callback`,
      post_logout_redirect_uri: `${appUrl}/`,
      response_type: "code",
      scope: "openid profile email",
      userStore: new WebStorageStateStore({ store: new InMemoryWebStorage() }),
      automaticSilentRenew: true,
    });
  }

  private static toAuthUser(user: {
    access_token: string;
    profile: { email?: string; name?: string };
  }): AuthUser {
    return {
      accessToken: user.access_token,
      profile: { email: user.profile.email, name: user.profile.name },
    };
  }

  async getUser() {
    const user = await this.manager.getUser();
    return user && !user.expired ? OidcAuthClient.toAuthUser(user) : null;
  }

  signIn(returnTo = "/") {
    return this.manager.signinRedirect({ state: { returnTo: safeReturnTo(returnTo) } });
  }

  /** Keycloak shows its registration page for prompt=create. */
  signUp(returnTo = "/") {
    return this.manager.signinRedirect({
      prompt: "create",
      state: { returnTo: safeReturnTo(returnTo) },
    });
  }

  async restore(returnTo: string) {
    if (!shouldTrySilent(window.sessionStorage)) return false;
    await this.manager.signinRedirect({
      prompt: "none",
      state: { returnTo: safeReturnTo(returnTo) },
    });
    return true;
  }

  signOut() {
    return this.manager.signoutRedirect();
  }

  async completeSignIn() {
    try {
      const user = await this.manager.signinRedirectCallback();
      silentSucceeded(window.sessionStorage);
      return { user: OidcAuthClient.toAuthUser(user), returnTo: returnToOf(user.state) };
    } catch (err) {
      if (
        err instanceof ErrorResponse &&
        (err.error === "login_required" || err.error === "interaction_required")
      )
        return { user: null, returnTo: returnToOf(err.state) };
      throw err;
    }
  }
}
