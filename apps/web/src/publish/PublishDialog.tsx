import { useEffect, useId, useRef, useState } from "react";
import { Link } from "react-router";

import { ApiError, type PublicationInfo, type PublishCheck, type Visibility } from "../api";
import { buttonClass, secondaryButtonClass } from "../pages/ui";
import { useSession } from "../session-context";

const VISIBILITY: { value: Visibility; label: string; hint: string }[] = [
  { value: "private", label: "Workspace members", hint: "Only people in this workspace" },
  { value: "invited", label: "Invited people", hint: "Only the email addresses you list" },
  { value: "public", label: "Public", hint: "Anyone with the link, no sign-in" },
];

const STATUS_LABEL: Record<PublicationInfo["status"], string> = {
  building: "Building…",
  live: "Live",
  failed: "Failed",
  unpublished: "Unpublished",
};

function parseEmails(text: string): string[] {
  const out: string[] = [];
  for (const raw of text.split(/[\s,;]+/)) {
    const email = raw.trim().toLowerCase();
    if (email && !out.includes(email)) out.push(email);
  }
  return out;
}

export function PublishDialog({
  ws,
  dashboardId,
  onClose,
  beforePublish,
  canManageChat = false,
}: {
  ws: string;
  dashboardId: string;
  onClose: () => void;
  /** Save pending edits first, so viewers get what the editor shows. */
  beforePublish?: () => Promise<void>;
  canManageChat?: boolean;
}) {
  const { api } = useSession();
  const titleId = useId();
  const ref = useRef<HTMLDialogElement>(null);
  const [visibility, setVisibility] = useState<Visibility>("public");
  const [k, setK] = useState(5);
  const [emailText, setEmailText] = useState("");
  const [check, setCheck] = useState<PublishCheck | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [publication, setPublication] = useState<PublicationInfo | null>(null);
  const [confirmUnpublish, setConfirmUnpublish] = useState(false);
  const [chatEnabled, setChatEnabled] = useState(true);
  const [tokenBudget, setTokenBudget] = useState(100_000);

  useEffect(() => {
    const dialog = ref.current;
    if (dialog && !dialog.open) {
      if (typeof dialog.showModal === "function") dialog.showModal();
      else dialog.setAttribute("open", "");
    }
  }, []);

  useEffect(() => {
    let active = true;
    api
      .getPublication(ws, dashboardId)
      .then((p) => {
        if (!active || !p || p.status === "unpublished") return;
        setPublication(p);
        setVisibility(p.visibility);
        setK(p.k);
        setEmailText((p.emails ?? []).join("\n"));
        setChatEnabled(p.chat_enabled ?? true);
        setTokenBudget(p.monthly_token_budget ?? 100_000);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [api, ws, dashboardId]);

  // Follow the build until it is live or failed.
  const building = publication?.status === "building";
  useEffect(() => {
    if (!building) return;
    const timer = setInterval(() => {
      api
        .getPublication(ws, dashboardId)
        .then((p) => p && setPublication(p))
        .catch(() => {});
    }, 1000);
    return () => clearInterval(timer);
  }, [building, api, ws, dashboardId]);

  const emails = parseEmails(emailText);
  const blocking = check?.issues.filter((i) => i.blocking) ?? [];
  const rowLevel = check?.row_level_tables ?? [];
  const needsConfirm = visibility === "public" && rowLevel.length > 0;
  const tooMany = !!check && check.combinations > check.max_combinations;
  const canPublish =
    !!check &&
    !busy &&
    blocking.length === 0 &&
    !tooMany &&
    (!needsConfirm || confirmed) &&
    (visibility !== "invited" || emails.length > 0) &&
    k >= 5;

  function resetCheck() {
    setCheck(null);
    setConfirmed(false);
  }

  async function runCheck() {
    setBusy(true);
    setError(null);
    try {
      await beforePublish?.();
      setCheck(await api.checkPublish(ws, dashboardId, { visibility, k }));
      setConfirmed(false);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't check this dashboard");
    } finally {
      setBusy(false);
    }
  }

  async function publish() {
    setBusy(true);
    setError(null);
    try {
      await beforePublish?.();
      const p = await api.publish(ws, dashboardId, {
        visibility,
        k,
        emails: visibility === "invited" ? emails : [],
        confirm_row_level: confirmed,
      });
      setPublication(p);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't publish");
    } finally {
      setBusy(false);
    }
  }

  async function unpublish() {
    setBusy(true);
    try {
      await api.unpublish(ws, dashboardId);
      setPublication(null);
      setConfirmUnpublish(false);
      resetCheck();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't unpublish");
    } finally {
      setBusy(false);
    }
  }

  async function saveChatSettings() {
    setBusy(true);
    setError(null);
    try {
      const updated = await api.setPublicationChat(ws, dashboardId, {
        enabled: chatEnabled,
        monthly_token_budget: tokenBudget,
      });
      setPublication(updated);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save chat settings");
    } finally {
      setBusy(false);
    }
  }

  const link = publication ? `${window.location.origin}${publication.url}` : "";

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      onCancel={onClose}
      className="w-full max-w-lg rounded-xl border border-slate-200 p-0 text-slate-900 shadow-xl backdrop:bg-slate-900/40"
    >
      <div className="flex max-h-[85vh] flex-col gap-4 overflow-y-auto p-6">
        <h2 id={titleId} className="text-lg font-semibold">
          Publish dashboard
        </h2>

        <fieldset className="flex flex-col gap-2">
          <legend className="mb-1 font-medium">Who can see it</legend>
          {VISIBILITY.map((v) => (
            <label key={v.value} className="flex items-start gap-2">
              <input
                type="radio"
                name="visibility"
                value={v.value}
                checked={visibility === v.value}
                onChange={() => {
                  setVisibility(v.value);
                  resetCheck();
                }}
                className="mt-1"
              />
              <span>
                {v.label}
                <span className="block text-sm text-slate-600">{v.hint}</span>
              </span>
            </label>
          ))}
        </fieldset>

        {visibility === "invited" && (
          <label className="flex flex-col gap-1">
            <span className="font-medium">Email addresses (one per line)</span>
            <textarea
              value={emailText}
              onChange={(e) => setEmailText(e.target.value)}
              rows={4}
              className="rounded-lg border border-slate-300 px-3 py-2"
            />
            <span className="text-sm text-slate-600">
              Invited people sign in with these addresses to see the dashboard.
            </span>
          </label>
        )}

        <label className="flex flex-col gap-1">
          <span className="font-medium">Minimum group size</span>
          <input
            type="number"
            min={5}
            max={1000}
            value={k}
            onChange={(e) => {
              setK(Math.max(0, Number(e.target.value) || 0));
              resetCheck();
            }}
            className="w-28 rounded-lg border border-slate-300 px-3 py-2"
          />
          <span className="text-sm text-slate-600">
            Groups with fewer rows than this are hidden (at least 5).
          </span>
        </label>

        <div className="flex flex-col gap-2">
          <button
            type="button"
            className={secondaryButtonClass}
            onClick={runCheck}
            disabled={busy || k < 5}
          >
            Check privacy
          </button>
          {check && blocking.length === 0 && !tooMany && (
            <p role="status" className="text-sm text-slate-700">
              No privacy issues found. {check.combinations} filter combination
              {check.combinations === 1 ? "" : "s"} will be prepared.
            </p>
          )}
          {tooMany && (
            <p role="alert" className="text-sm text-red-800">
              This dashboard has too many filter combinations to publish ({check?.combinations} of
              at most {check?.max_combinations}). Use fewer filters or filters with fewer values.
            </p>
          )}
          {blocking.length > 0 && (
            <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm">
              <p className="mb-2 font-medium text-red-900">Fix these before publishing:</p>
              <ul className="flex flex-col gap-2">
                {blocking.map((i) => (
                  <li key={`${i.widget_id}-${i.column}`}>
                    {i.message}{" "}
                    {i.dataset_id && (
                      <Link to={`/w/${ws}/datasets/${i.dataset_id}`} className="underline">
                        Fix on the dataset page
                      </Link>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}
          {rowLevel.length > 0 && blocking.length === 0 && (
            <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm">
              <p className="mb-2 font-medium">These tables list individual rows:</p>
              <ul className="mb-2 list-disc pl-5">
                {rowLevel.map((t) => (
                  <li key={t.widget_id}>
                    {t.title}: {t.columns.join(", ")}
                  </li>
                ))}
              </ul>
              {needsConfirm && (
                <label className="flex items-start gap-2">
                  <input
                    type="checkbox"
                    checked={confirmed}
                    onChange={(e) => setConfirmed(e.target.checked)}
                    className="mt-1"
                  />
                  <span>I have checked exactly what will be shown</span>
                </label>
              )}
            </div>
          )}
        </div>

        {error && (
          <p role="alert" className="text-sm text-red-800">
            {error}
          </p>
        )}

        {publication && (
          <div className="flex flex-col gap-2 rounded-lg border border-slate-200 p-3">
            <p className="text-sm">
              Status: <span className="font-medium">{STATUS_LABEL[publication.status]}</span>
            </p>
            {publication.status === "failed" && publication.error && (
              <p className="text-sm text-red-800">{publication.error}</p>
            )}
            <label className="flex flex-col gap-1 text-sm">
              Link
              <input
                readOnly
                value={link}
                className="rounded border border-slate-300 px-2 py-1"
                onFocus={(e) => e.target.select()}
              />
            </label>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                className={secondaryButtonClass}
                onClick={() => void navigator.clipboard?.writeText(link)}
              >
                Copy link
              </button>
              {confirmUnpublish ? (
                <>
                  <span className="self-center text-sm">Viewers lose access.</span>
                  <button
                    type="button"
                    className={secondaryButtonClass}
                    onClick={unpublish}
                    disabled={busy}
                  >
                    Yes, unpublish
                  </button>
                  <button
                    type="button"
                    className={secondaryButtonClass}
                    onClick={() => setConfirmUnpublish(false)}
                  >
                    Keep it
                  </button>
                </>
              ) : (
                <button
                  type="button"
                  className={secondaryButtonClass}
                  onClick={() => setConfirmUnpublish(true)}
                >
                  Unpublish
                </button>
              )}
            </div>
            {canManageChat && publication.status === "live" && (
              <fieldset className="mt-2 flex flex-col gap-2 border-t border-slate-200 pt-3">
                <legend className="font-medium">Dashboard chat</legend>
                <label className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={chatEnabled}
                    onChange={(event) => setChatEnabled(event.target.checked)}
                  />
                  Let viewers ask questions about the published data
                </label>
                <label className="flex flex-col gap-1 text-sm">
                  Monthly token budget
                  <input
                    type="number"
                    min={0}
                    max={100_000_000}
                    value={tokenBudget}
                    onChange={(event) =>
                      setTokenBudget(Math.max(0, Number(event.target.value) || 0))
                    }
                    className="w-40 rounded border border-slate-300 px-2 py-1"
                  />
                </label>
                <button
                  type="button"
                  className={secondaryButtonClass}
                  onClick={saveChatSettings}
                  disabled={busy}
                >
                  Save chat settings
                </button>
              </fieldset>
            )}
          </div>
        )}

        <div className="flex justify-end gap-2">
          <button type="button" className={secondaryButtonClass} onClick={onClose}>
            Close
          </button>
          <button type="button" className={buttonClass} onClick={publish} disabled={!canPublish}>
            {publication ? "Publish again" : "Publish now"}
          </button>
        </div>
      </div>
    </dialog>
  );
}
