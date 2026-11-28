import { InMemoryWebStorage, UserManager, WebStorageStateStore } from "oidc-client-ts";

export interface AuthUser {
  accessToken: string;
  profile: { email?: string; name?: string };
}

/** What the app needs from the identity provider. Swapped for a fake in tests. */
export interface AuthClient {
  getUser(): Promise<AuthUser | null>;
  signIn(): Promise<void>;
  signUp(): Promise<void>;
  signOut(): Promise<void>;
  completeSignIn(): Promise<AuthUser>;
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

  signIn() {
    return this.manager.signinRedirect();
  }

  /** Keycloak shows its registration page for prompt=create. */
  signUp() {
    return this.manager.signinRedirect({ prompt: "create" });
  }

  signOut() {
    return this.manager.signoutRedirect();
  }

  async completeSignIn() {
    return OidcAuthClient.toAuthUser(await this.manager.signinRedirectCallback());
  }
}
