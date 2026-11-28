import { useParams } from "react-router";

import { useWorkspace } from "../queries";
import { useSession } from "../session-context";
import { ErrorScreen, Loading, secondaryButtonClass } from "./ui";

export default function Home() {
  const { id = "" } = useParams();
  const { auth, user } = useSession();
  const workspace = useWorkspace(id);

  if (workspace.isPending) return <Loading />;
  if (workspace.isError) return <ErrorScreen error={workspace.error} />;

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="flex items-center justify-between border-b border-slate-200 bg-white px-4 py-3 sm:px-6">
        <div className="flex items-baseline gap-3">
          <span className="font-semibold">Storey</span>
          <h1 className="text-lg font-medium">{workspace.data.name}</h1>
        </div>
        <div className="flex items-center gap-3">
          <span className="hidden text-sm text-slate-600 sm:inline">{user?.profile.email}</span>
          <button
            type="button"
            className={secondaryButtonClass}
            onClick={() => void auth.signOut()}
          >
            Sign out
          </button>
        </div>
      </header>
      <main className="mx-auto flex max-w-3xl flex-col items-center gap-3 px-4 py-24 text-center">
        <h2 className="text-xl font-semibold">No dashboards yet</h2>
        <p className="text-slate-600">
          Upload a spreadsheet to start building your first dashboard. That arrives in the next
          release.
        </p>
      </main>
    </div>
  );
}
