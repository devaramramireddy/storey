import { useEffect, useId, useState, type ChangeEvent, type DragEvent } from "react";
import { useNavigate, useParams } from "react-router";

import { ApiError } from "../api";
import { useUpload, useWorkspace } from "../queries";
import { ACCEPT, checkFile, DEFAULT_LIMIT_MB } from "../upload-check";
import { useSession } from "../session-context";
import { Shell } from "./Shell";
import { buttonClass, ErrorScreen, Loading } from "./ui";

export default function UploadPage() {
  const { id = "" } = useParams();
  const workspace = useWorkspace(id);
  const { api } = useSession();
  const navigate = useNavigate();
  const inputId = useId();
  const [uploadId, setUploadId] = useState<string | null>(null);
  const [progress, setProgress] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const upload = useUpload(id, uploadId);

  useEffect(() => {
    if (upload.data?.status === "awaiting_confirmation") {
      navigate(`/w/${id}/uploads/${upload.data.id}/confirm`, { replace: true });
    }
  }, [upload.data, id, navigate]);

  async function send(file: File) {
    const problem = checkFile(file);
    if (problem) return setError(problem);
    setError(null);
    setProgress(0);
    try {
      const created = await api.uploadFile(id, file, setProgress);
      setUploadId(created.id);
    } catch (err) {
      setProgress(null);
      setError(err instanceof ApiError ? err.message : "The upload failed. Please try again.");
    }
  }

  function onPick(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (file) void send(file);
  }

  function onDrop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    const file = event.dataTransfer.files[0];
    if (file) void send(file);
  }

  function reset() {
    setUploadId(null);
    setProgress(null);
    setError(null);
  }

  if (workspace.isPending) return <Loading />;
  if (workspace.isError) return <ErrorScreen error={workspace.error} />;

  const failed =
    upload.data?.status === "failed"
      ? upload.data.error
      : upload.timedOut
        ? "This is taking longer than expected. Refresh the page in a minute to check again."
        : null;
  const busy = progress !== null && !failed && !error;

  return (
    <Shell workspace={workspace.data}>
      <section className="flex flex-col gap-4">
        <h2 className="text-xl font-semibold">Upload data</h2>
        {failed || (error && !busy) ? (
          <div className="flex flex-col items-start gap-3">
            <p role="alert" className="text-red-700">
              {failed ?? error}
            </p>
            {failed ? (
              <button type="button" className={buttonClass} onClick={reset}>
                Try another file
              </button>
            ) : null}
          </div>
        ) : null}
        {busy ? (
          <div className="flex flex-col gap-2">
            <p role="status">
              {progress !== null && progress < 1 ? "Uploading…" : "Reading your file…"}
            </p>
            <progress
              className="w-full"
              max={1}
              value={progress ?? undefined}
              aria-label="Upload progress"
            />
          </div>
        ) : !failed ? (
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={onDrop}
            className={`flex flex-col items-center gap-3 rounded-lg border-2 border-dashed p-10 text-center ${dragging ? "border-slate-900 bg-slate-100" : "border-slate-300 bg-white"}`}
          >
            <p>Drag a file here, or</p>
            <label htmlFor={inputId} className={`${buttonClass} cursor-pointer`}>
              Choose a file
            </label>
            <input id={inputId} type="file" accept={ACCEPT} className="sr-only" onChange={onPick} />
            <p className="text-sm text-slate-600">
              CSV, TSV, Excel (.xlsx) or Parquet, up to {DEFAULT_LIMIT_MB} MB.
            </p>
          </div>
        ) : null}
      </section>
    </Shell>
  );
}
