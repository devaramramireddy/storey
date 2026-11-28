import { useEffect, useState, type ReactNode } from "react";

import { ApiError } from "../api";
import { useSession } from "../session-context";

export function Centered({ children }: { children: ReactNode }) {
  return (
    <main className="flex min-h-screen flex-col items-center justify-center gap-6 bg-slate-50 p-4 text-slate-900">
      {children}
    </main>
  );
}

export function Loading() {
  return (
    <Centered>
      <p role="status" className="text-slate-600">
        Loading…
      </p>
    </Centered>
  );
}

export const buttonClass =
  "rounded-lg bg-slate-900 px-5 py-2.5 font-medium text-white hover:bg-slate-700 disabled:opacity-60 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-slate-900";

export const secondaryButtonClass =
  "rounded-lg border border-slate-300 bg-white px-5 py-2.5 font-medium text-slate-900 hover:bg-slate-100 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-slate-900";

const REAUTH_KEY = "storey.reauthAt";
const REAUTH_WINDOW_MS = 60_000;

/** True if we already sent the user to sign in again within the last minute. */
function recentlyReauthenticated(): boolean {
  try {
    const at = Number(sessionStorage.getItem(REAUTH_KEY));
    return Number.isFinite(at) && Date.now() - at < REAUTH_WINDOW_MS;
  } catch {
    return false;
  }
}

function markReauthentication() {
  try {
    sessionStorage.setItem(REAUTH_KEY, String(Date.now()));
  } catch {
    // storage unavailable: worst case is one extra redirect
  }
}

/**
 * Shows API failures in plain English. An expired session goes back to sign-in
 * once; a second 401 within a minute (for example a misconfigured audience) shows
 * a button instead of redirecting forever.
 */
export function ErrorScreen({ error }: { error: unknown }) {
  const { auth } = useSession();
  const status = error instanceof ApiError ? error.status : 0;
  const [looping] = useState(() => status === 401 && recentlyReauthenticated());

  useEffect(() => {
    if (status === 401 && !looping) {
      markReauthentication();
      void auth.signIn();
    }
  }, [status, looping, auth]);

  if (looping) {
    return (
      <Centered>
        <p role="alert" className="text-slate-700">
          We couldn't restore your session.
        </p>
        <button type="button" className={buttonClass} onClick={() => void auth.signIn()}>
          Sign in again
        </button>
      </Centered>
    );
  }

  const message =
    status === 503
      ? "Sign-in service unavailable, try again shortly"
      : status === 404
        ? "Workspace not found"
        : status === 401
          ? "Your session has ended. Signing you in again…"
          : "Something went wrong. Please try again.";
  return (
    <Centered>
      <p role="alert" className="text-slate-700">
        {message}
      </p>
    </Centered>
  );
}
