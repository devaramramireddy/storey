import { lazy, Suspense, useEffect, useState } from "react";
import { useParams } from "react-router";

import { Centered, Loading } from "../pages/ui";
import { PublishedDashboard } from "./PublishedDashboard";
import type { PublishedDashboardData } from "./types";

type State =
  | { kind: "loading" }
  | { kind: "ready"; data: PublishedDashboardData }
  | { kind: "missing" }
  | { kind: "error"; message: string };

const ChatPanel = lazy(() => import("./ChatPanel"));

/**
 * Lightweight published viewer (PUB-2, PUB-4): loaded as its own chunk and
 * never imports builder modules. Public links need no sign-in; invited and
 * private links send the viewer's token.
 */
export default function ViewerPage({
  apiBaseUrl,
  getToken,
}: {
  apiBaseUrl: string;
  getToken?: () => Promise<string | null>;
}) {
  const { slug = "" } = useParams();
  return <PublicationView key={slug} slug={slug} apiBaseUrl={apiBaseUrl} getToken={getToken} />;
}

function PublicationView({
  slug,
  apiBaseUrl,
  getToken,
}: {
  slug: string;
  apiBaseUrl: string;
  getToken?: () => Promise<string | null>;
}) {
  const [state, setState] = useState<State>({ kind: "loading" });
  const [chatOpen, setChatOpen] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    (async () => {
      const headers: Record<string, string> = { Accept: "application/json" };
      const token = getToken ? await getToken() : null;
      if (signal.aborted) return;
      if (token) headers.Authorization = `Bearer ${token}`;
      const path = getToken ? "viewer" : "public";
      const response = await fetch(`${apiBaseUrl}/${path}/p/${encodeURIComponent(slug)}`, {
        headers,
        signal,
      });
      if (signal.aborted) return;
      if (response.status === 404 || response.status === 401) setState({ kind: "missing" });
      else if (response.status === 429)
        setState({ kind: "error", message: "Too many requests. Please wait a minute." });
      else if (!response.ok)
        setState({ kind: "error", message: "This dashboard couldn't be loaded. Try again." });
      else {
        const data = (await response.json()) as PublishedDashboardData;
        if (!signal.aborted) setState({ kind: "ready", data });
      }
    })().catch(
      () =>
        !signal.aborted &&
        setState({ kind: "error", message: "This dashboard couldn't be loaded. Try again." }),
    );
    return () => controller.abort();
  }, [apiBaseUrl, slug, getToken]);

  if (state.kind === "loading") return <Loading />;
  if (state.kind !== "ready")
    return (
      <Centered>
        <p role="alert" className="text-lg">
          {state.kind === "missing" ? "This dashboard isn't available" : state.message}
        </p>
      </Centered>
    );
  return (
    <main className="mx-auto flex max-w-screen-2xl flex-col gap-6 px-4 py-8 text-slate-900 sm:px-6">
      <PublishedDashboard data={state.data} />
      {state.data.chat_enabled &&
        (chatOpen ? (
          <Suspense fallback={<p role="status">Loading chat…</p>}>
            <ChatPanel apiBaseUrl={apiBaseUrl} slug={slug} getToken={getToken} />
          </Suspense>
        ) : (
          <button
            type="button"
            onClick={() => setChatOpen(true)}
            className="self-start rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white"
          >
            Ask about this data
          </button>
        ))}
      <footer className="text-xs text-slate-500">Made with Storey</footer>
    </main>
  );
}
