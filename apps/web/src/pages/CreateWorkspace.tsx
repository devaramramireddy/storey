import { useId, useState, type FormEvent } from "react";
import { useNavigate } from "react-router";

import { useCreateWorkspace } from "../queries";
import { buttonClass, Centered } from "./ui";

const MAX = 80;

export default function CreateWorkspace() {
  const [name, setName] = useState("");
  const [localError, setLocalError] = useState<string | null>(null);
  const create = useCreateWorkspace();
  const navigate = useNavigate();
  const inputId = useId();
  const errorId = useId();

  const error = localError ?? (create.isError ? create.error.message : null);

  function submit(event: FormEvent) {
    event.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) return setLocalError("Enter a workspace name");
    if (trimmed.length > MAX) return setLocalError(`Use ${MAX} characters or fewer`);
    setLocalError(null);
    create.mutate(trimmed, {
      onSuccess: (ws) => navigate(`/w/${ws.id}`, { replace: true }),
    });
  }

  return (
    <Centered>
      <form onSubmit={submit} noValidate className="flex w-full max-w-sm flex-col gap-4">
        <h1 className="text-2xl font-semibold">Create your workspace</h1>
        <p className="text-slate-600">
          A workspace holds your data, dashboards and team. You can rename it later.
        </p>
        <label htmlFor={inputId} className="font-medium">
          Workspace name
        </label>
        <input
          id={inputId}
          value={name}
          onChange={(e) => setName(e.target.value)}
          maxLength={MAX + 20}
          aria-invalid={error ? "true" : "false"}
          aria-describedby={error ? errorId : undefined}
          className="rounded-lg border border-slate-300 px-3 py-2 focus-visible:outline-2 focus-visible:outline-slate-900"
          placeholder="e.g. Marina Realty"
        />
        {error && (
          <p id={errorId} role="alert" className="text-sm text-red-700">
            {error}
          </p>
        )}
        <button type="submit" className={buttonClass} disabled={create.isPending}>
          {create.isPending ? "Creating…" : "Create workspace"}
        </button>
      </form>
    </Centered>
  );
}
