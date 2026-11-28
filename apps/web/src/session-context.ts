import { createContext, useContext } from "react";

import type { Api } from "./api";
import type { AuthClient, AuthUser } from "./auth";

export type Status = "loading" | "signedOut" | "signedIn";

export interface Session {
  status: Status;
  user: AuthUser | null;
  auth: AuthClient;
  api: Api;
  setUser(user: AuthUser): void;
}

export const SessionContext = createContext<Session | null>(null);

export function useSession(): Session {
  const session = useContext(SessionContext);
  if (!session) throw new Error("useSession must be used inside <SessionProvider>");
  return session;
}
