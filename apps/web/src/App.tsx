import type { ReactNode } from "react";
import { Route, Routes } from "react-router";

import type { AuthClient } from "./auth";
import Callback from "./pages/Callback";
import ConfirmSchema from "./pages/ConfirmSchema";
import CreateWorkspace from "./pages/CreateWorkspace";
import DashboardEditor from "./pages/DashboardEditor";
import DashboardView from "./pages/DashboardView";
import DatasetPage from "./pages/DatasetPage";
import Home from "./pages/Home";
import Landing from "./pages/Landing";
import ModelPage from "./pages/Model";
import Start from "./pages/Start";
import UploadPage from "./pages/Upload";
import { Loading } from "./pages/ui";
import { SessionProvider } from "./session";
import { useSession } from "./session-context";

function SignedIn({ children }: { children: ReactNode }) {
  const { status } = useSession();
  if (status === "loading") return <Loading />;
  if (status === "signedOut") return <Landing />;
  return children;
}

export default function App({ auth, apiBaseUrl }: { auth: AuthClient; apiBaseUrl: string }) {
  return (
    <SessionProvider auth={auth} apiBaseUrl={apiBaseUrl}>
      <Routes>
        <Route path="/callback" element={<Callback />} />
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
