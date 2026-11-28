import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useEffect, useMemo, useState, type ReactNode } from "react";

import { createApi } from "./api";
import type { AuthClient, AuthUser } from "./auth";
import { SessionContext, type Session, type Status } from "./session-context";

export function SessionProvider({
  auth,
  apiBaseUrl,
  children,
}: {
  auth: AuthClient;
  apiBaseUrl: string;
  children: ReactNode;
}) {
  const [user, setUserState] = useState<AuthUser | null>(null);
  const [status, setStatus] = useState<Status>("loading");
  const [queryClient] = useState(
    () => new QueryClient({ defaultOptions: { queries: { retry: false } } }),
  );

  useEffect(() => {
    let active = true;
    auth.getUser().then((u) => {
      if (!active) return;
      setUserState(u);
      setStatus(u ? "signedIn" : "signedOut");
    });
    return () => {
      active = false;
    };
  }, [auth]);

  const value = useMemo<Session>(() => {
    const api = createApi(apiBaseUrl, async () => (await auth.getUser())?.accessToken ?? null);
    return {
      status,
      user,
      auth,
      api,
      setUser: (u) => {
        setUserState(u);
        setStatus("signedIn");
      },
    };
  }, [auth, apiBaseUrl, status, user]);

  return (
    <QueryClientProvider client={queryClient}>
      <SessionContext.Provider value={value}>{children}</SessionContext.Provider>
    </QueryClientProvider>
  );
}
