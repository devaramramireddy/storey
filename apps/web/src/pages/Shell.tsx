import type { ReactNode } from "react";
import { Link } from "react-router";

import type { Workspace } from "../api";
import { useSession } from "../session-context";
import { secondaryButtonClass } from "./ui";

/** Page frame for everything inside a workspace. */
export function Shell({
  workspace,
  children,
  wide = false,
}: {
  workspace: Workspace;
  children: ReactNode;
  wide?: boolean;
}) {
  const { auth, user } = useSession();
  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="flex items-center justify-between gap-3 border-b border-slate-200 bg-white px-4 py-3 sm:px-6">
        <div className="flex min-w-0 items-baseline gap-3">
          <Link to={`/w/${workspace.id}`} className="font-semibold">
            Storey
          </Link>
          <h1 className="truncate text-lg font-medium">{workspace.name}</h1>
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
      <main
        className={`mx-auto flex ${wide ? "max-w-screen-2xl" : "max-w-5xl"} flex-col gap-8 px-4 py-8 sm:px-6`}
      >
        {children}
      </main>
    </div>
  );
}
