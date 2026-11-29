import { lazy, Suspense } from "react";
import { Route, Routes } from "react-router";

import type { AuthClient } from "./auth";
import { Loading } from "./pages/ui";

const ViewerPage = lazy(() => import("./viewer/ViewerPage"));
const WorkspaceApp = lazy(() => import("./WorkspaceApp"));

export default function App({ auth, apiBaseUrl }: { auth?: AuthClient; apiBaseUrl: string }) {
  return (
    <Suspense fallback={<Loading />}>
      <Routes>
        <Route path="/p/:slug" element={<ViewerPage apiBaseUrl={apiBaseUrl} />} />
        <Route path="*" element={<WorkspaceApp auth={auth} apiBaseUrl={apiBaseUrl} />} />
      </Routes>
    </Suspense>
  );
}
