import { lazy, Suspense, useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Route, Routes, useLocation } from "react-router";

import type { AuthClient } from "./auth";
import Callback from "./pages/Callback";
import ConfirmSchema from "./pages/ConfirmSchema";
import CreateWorkspace from "./pages/CreateWorkspace";
import Home from "./pages/Home";
import Landing from "./pages/Landing";
import Start from "./pages/Start";
import UploadPage from "./pages/Upload";
import { Loading } from "./pages/ui";
import { SessionProvider } from "./session";

// Builder pages load on demand, so a public link never downloads the builder.
const DashboardEditor = lazy(() => import("./pages/DashboardEditor"));
const DashboardView = lazy(() => import("./pages/DashboardView"));
const ModelPage = lazy(() => import("./pages/Model"));
const DatasetPage = lazy(() => import("./pages/DatasetPage"));
const ViewerPage = lazy(() => import("./viewer/ViewerPage"));
import { useSession } from "./session-context";

function SignedIn({ children }: { children: ReactNode }) {
  const { status, auth } = useSession();
  const location = useLocation();
  const [restored, setRestored] = useState(false); // true once a silent sign-in was ruled out
  const started = useRef(false);
  const here = `${location.pathname}${location.search}${location.hash}`;
  useEffect(() => {
    if (status !== "signedOut" || started.current) return;
    started.current = true;
    auth
      .restore(here)
      .then((redirecting) => !redirecting && setRestored(true))
      .catch(() => setRestored(true));
  }, [status, auth, here]);
  if (status === "loading") return <Loading />;
  if (status === "signedOut") return restored ? <Landing /> : <Loading />;
  return <Suspense fallback={<Loading />}>{children}</Suspense>;
}

function InvitedViewer({ apiBaseUrl }: { apiBaseUrl: string }) {
  const { auth } = useSession();
  const getToken = useCallback(async () => (await auth.getUser())?.accessToken ?? null, [auth]);
  return <ViewerPage apiBaseUrl={apiBaseUrl} getToken={getToken} />;
}

export default function App({ auth, apiBaseUrl }: { auth: AuthClient; apiBaseUrl: string }) {
  return (
    <SessionProvider auth={auth} apiBaseUrl={apiBaseUrl}>
      <Routes>
        <Route path="/callback" element={<Callback />} />
        <Route
          path="/p/:slug"
          element={
            <Suspense fallback={<Loading />}>
              <ViewerPage apiBaseUrl={apiBaseUrl} />
            </Suspense>
          }
        />
        <Route
          path="/v/:slug"
          element={
            <SignedIn>
              <InvitedViewer apiBaseUrl={apiBaseUrl} />
            </SignedIn>
          }
        />
        <Route
          path="/"
          element={
            <SignedIn>
              <Start />
            </SignedIn>
          }
        />
        <Route
          path="/workspaces/new"
          element={
            <SignedIn>
              <CreateWorkspace />
            </SignedIn>
          }
        />
        <Route
          path="/w/:id"
          element={
            <SignedIn>
              <Home />
            </SignedIn>
          }
        />
        <Route
          path="/w/:id/upload"
          element={
            <SignedIn>
              <UploadPage />
            </SignedIn>
          }
        />
        <Route
          path="/w/:id/uploads/:uploadId/confirm"
          element={
            <SignedIn>
              <ConfirmSchema />
            </SignedIn>
          }
        />
        <Route
          path="/w/:id/datasets/:datasetId"
          element={
            <SignedIn>
              <DatasetPage />
            </SignedIn>
          }
        />
        <Route
          path="/w/:id/model"
          element={
            <SignedIn>
              <ModelPage />
            </SignedIn>
          }
        />
        <Route
          path="/w/:id/dashboards/:dashboardId/edit"
          element={
            <SignedIn>
              <DashboardEditor />
            </SignedIn>
          }
        />
        <Route
          path="/w/:id/dashboards/:dashboardId"
          element={
            <SignedIn>
              <DashboardView />
            </SignedIn>
          }
        />
        <Route
          path="*"
          element={
            <SignedIn>
              <Start />
            </SignedIn>
          }
        />
      </Routes>
    </SessionProvider>
  );
}
