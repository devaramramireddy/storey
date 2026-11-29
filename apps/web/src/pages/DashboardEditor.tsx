import {
  DEFAULT_SIZE,
  emptyPage,
  newWidget,
  type Dashboard,
  type LayoutItem,
  type Widget,
  type WidgetType,
} from "@storey/dashboard-spec";
import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";

import { PublishDialog } from "../publish/PublishDialog";

import { ApiError, type DashboardRecord, type DashboardVersionInfo } from "../api";
import { initHistory, record, redo, undo, type History } from "../dashboard/history";
import type { BreakpointName } from "../dashboard/layout";
import { measureLookup } from "../dashboard/measures";
import { DashboardProperties, WidgetProperties } from "../dashboard/Properties";
import { Renderer } from "../dashboard/Renderer";
import { useDashboardData } from "../dashboard/useDashboardData";
import { useModel, useWorkspace } from "../queries";
import { useSession } from "../session-context";
import { Shell } from "./Shell";
import { buttonClass, ErrorScreen, Loading, secondaryButtonClass } from "./ui";

const PALETTE: { type: WidgetType; label: string }[] = [
  { type: "kpi", label: "KPI" },
  { type: "bar", label: "bar chart" },
  { type: "line", label: "line chart" },
  { type: "table", label: "table" },
  { type: "text", label: "text" },
  { type: "filter", label: "filter" },
];

type SaveState = "idle" | "saving" | "saved" | "retrying" | "conflict" | "rejected";

/** Text input that only commits non-blank values, so clearing it to retype works. */
function DraftInput({
  id,
  value,
  max,
  onCommit,
}: {
  id: string;
  value: string;
  max: number;
  onCommit: (v: string) => void;
}) {
  const [draft, setDraft] = useState(value);
  const [synced, setSynced] = useState(value);
  if (value !== synced) {
    setSynced(value);
    setDraft(value);
  }
  return (
    <input
      id={id}
      value={draft}
      maxLength={max}
      onChange={(e) => {
        setDraft(e.target.value);
        if (e.target.value.trim()) onCommit(e.target.value.trim());
      }}
      className="rounded border border-slate-300 px-2 py-1 text-sm"
    />
  );
}

function Versions({
  ws,
  id,
  onRestored,
  flush,
}: {
  ws: string;
  id: string;
  onRestored: (r: DashboardRecord) => void;
  flush: () => Promise<void>;
}) {
  const { api } = useSession();
  const [versions, setVersions] = useState<DashboardVersionInfo[] | null>(null);
  const [note, setNote] = useState("");
  const [confirming, setConfirming] = useState<number | null>(null);
  const noteId = useId();
  const load = useCallback(
    () => api.listDashboardVersions(ws, id).then(setVersions),
    [api, ws, id],
  );
  useEffect(() => {
    void load();
  }, [load]);
  return (
    <div className="flex flex-col gap-3">
      <h3 className="font-semibold">Versions</h3>
      <div className="flex gap-2">
        <label htmlFor={noteId} className="sr-only">
          Version note
        </label>
        <input
          id={noteId}
          placeholder="Note (optional)"
          value={note}
          maxLength={200}
          onChange={(e) => setNote(e.target.value)}
          className="min-w-0 flex-1 rounded border border-slate-300 px-2 py-1 text-sm"
        />
        <button
          type="button"
          className={secondaryButtonClass}
          onClick={() =>
            flush()
              .then(() => api.createDashboardVersion(ws, id, note))
              .then(() => {
                setNote("");
                void load();
              })
          }
        >
          Save version
        </button>
      </div>
      {versions?.length === 0 && <p className="text-sm text-slate-500">No saved versions yet.</p>}
      <ul className="flex flex-col gap-2 text-sm">
        {versions?.map((v) => (
          <li key={v.number} className="flex flex-wrap items-center justify-between gap-2">
            <span>
              Version {v.number}
              {v.note && ` · ${v.note}`}
            </span>
            {confirming === v.number ? (
              <span className="flex gap-2">
                <button
                  type="button"
                  className="text-red-700 underline"
                  onClick={() =>
                    api.restoreDashboardVersion(ws, id, v.number).then((r) => {
                      setConfirming(null);
                      onRestored(r);
                      void load();
                    })
                  }
                >
                  Yes, restore
                </button>
                <button type="button" className="underline" onClick={() => setConfirming(null)}>
                  Cancel
                </button>
              </span>
            ) : (
              <button
                type="button"
                className="underline"
                aria-label={`Restore version ${v.number}`}
                onClick={() => setConfirming(v.number)}
              >
                Restore
              </button>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}

function Editor({
  record: initial,
  ws,
  canManageChat,
}: {
  record: DashboardRecord;
  ws: string;
  canManageChat: boolean;
}) {
  const { api } = useSession();
  const navigate = useNavigate();
  const model = useModel(ws);
  const [history, setHistory] = useState<History<Dashboard>>(() => initHistory(initial.spec));
  const [pageId, setPageId] = useState(initial.spec.pages[0]?.id ?? "");
  const [selected, setSelected] = useState<string | null>(null);
  const [panel, setPanel] = useState<"properties" | "versions">("properties");
  const [publishing, setPublishing] = useState(false);
  const [save, setSave] = useState<SaveState>("idle");
  const [savedRevision, setSavedRevision] = useState(initial.revision);
  const revision = useRef(initial.revision);
  const [savedSpec, setSavedSpec] = useState(initial.spec);
  const pageTitleId = useId();
  const spec = history.present;
  const page = spec.pages.find((p) => p.id === pageId) ?? spec.pages[0];
  const { data, loading, filters, onFilterChange, loadOptions } = useDashboardData(
    ws,
    initial.id,
    page?.id,
    savedRevision,
  );

  const change = useCallback(
    (next: Dashboard, key: string) => setHistory((h) => record(h, next, key)),
    [],
  );

  // Autosave (DSH-7): one request in flight at a time; newer edits wait for it,
  // then save with the new revision, so slow saves never cause false conflicts.
  const specRef = useRef(spec);
  const savedRef = useRef(initial.spec);
  const inFlight = useRef<Promise<void> | null>(null);
  const terminal = useRef(false); // a conflict stops autosave until reload
  const [saveError, setSaveError] = useState<string | null>(null);
  useEffect(() => {
    specRef.current = spec;
  });

  const flush = useCallback(async (): Promise<void> => {
    while (inFlight.current) await inFlight.current;
    const target = specRef.current;
    if (target === savedRef.current || terminal.current) return;
    setSave("saving");
    const request = (async () => {
      try {
        const saved = await api.saveDashboardSpec(ws, initial.id, target, revision.current);
        revision.current = saved.revision;
        savedRef.current = target;
        setSavedSpec(target);
        setSavedRevision(saved.revision);
        setSaveError(null);
        setSave("saved");
      } catch (err) {
        if (err instanceof ApiError && err.status === 409) {
          terminal.current = true;
          setSave("conflict");
        } else if (err instanceof ApiError && err.status >= 400 && err.status < 500) {
          savedRef.current = target; // don't resend the same rejected spec
          setSaveError(err.message);
          setSave("rejected");
        } else {
          setSave("retrying");
        }
      } finally {
        inFlight.current = null;
      }
    })();
    inFlight.current = request;
    await request;
  }, [api, ws, initial.id]);

  useEffect(() => {
    if (spec === savedRef.current && save !== "retrying") return;
    const timer = setTimeout(() => void flush(), save === "retrying" ? 5000 : 1000);
    return () => clearTimeout(timer);
  }, [spec, save, flush]);

  useEffect(() => () => void flush(), [flush]); // save pending edits when leaving

  const updatePage = useCallback(
    (fn: (p: NonNullable<typeof page>) => NonNullable<typeof page>, key: string) => {
      if (!page) return;
      change({ ...spec, pages: spec.pages.map((p) => (p.id === page.id ? fn(p) : p)) }, key);
    },
    [page, spec, change],
  );

  function addWidget(type: WidgetType) {
    const widget = newWidget(type, model.data?.datasets[0]?.id ?? "");
    const bottom = Math.max(0, ...(page?.layout.desktop ?? []).map((i) => i.y + i.h));
    updatePage(
      (p) => ({
        ...p,
        widgets: [...p.widgets, widget],
        layout: {
          ...p.layout,
          desktop: [...p.layout.desktop, { i: widget.id, x: 0, y: bottom, ...DEFAULT_SIZE[type] }],
        },
      }),
      `add-${widget.id}`,
    );
    setSelected(widget.id);
  }

  function patchWidget(id: string, changes: Record<string, unknown>) {
    updatePage(
      (p) => ({
        ...p,
        widgets: p.widgets.map((w) => {
          if (w.id !== id) return w;
          const next = Object.fromEntries(
            Object.entries({ ...w, ...changes }).filter(([, v]) => v !== undefined),
          );
          return next as unknown as Widget;
        }),
      }),
      `widget-${id}-${Object.keys(changes).join(",")}`,
    );
  }

  function removeWidget(id: string) {
    updatePage(
      (p) => ({
        ...p,
        widgets: p.widgets.filter((w) => w.id !== id),
        layout: { desktop: p.layout.desktop.filter((i) => i.i !== id) },
      }),
      `remove-${id}`,
    );
    setSelected(null);
  }

  function setLayoutItem(item: LayoutItem) {
    updatePage(
      (p) => ({
        ...p,
        layout: { ...p.layout, desktop: p.layout.desktop.map((i) => (i.i === item.i ? item : i)) },
      }),
      `layout-${item.i}`,
    );
  }

  const onLayoutChange = useCallback(
    (layouts: Record<BreakpointName, LayoutItem[]>) => {
      if (!page) return;
      const next = layouts.lg;
      const same =
        next.length === page.layout.desktop.length &&
        next.every((n) =>
          page.layout.desktop.some(
            (o) => o.i === n.i && o.x === n.x && o.y === n.y && o.w === n.w && o.h === n.h,
          ),
        );
      if (!same) updatePage((p) => ({ ...p, layout: { desktop: next } }), "drag");
    },
    [page, updatePage],
  );

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const typing =
        e.target instanceof HTMLElement && /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName);
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "z" && !typing) {
        e.preventDefault();
        setHistory((h) => (e.shiftKey ? redo(h) : undo(h)));
      } else if (e.key === "Delete" && selected && !typing) {
        removeWidget(selected);
      } else if (e.key === "Escape") {
        setSelected(null);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const measure = useMemo(() => measureLookup(model.data), [model.data]);
  const selectedWidget = page?.widgets.find((w) => w.id === selected);
  const dirty = spec !== savedSpec;
  const status =
    save === "saving"
      ? "Saving…"
      : save === "rejected"
        ? `Couldn't save: ${saveError ?? "the change was rejected"}`
        : save === "retrying"
          ? "Couldn't save, retrying"
          : save === "conflict"
            ? ""
            : dirty
              ? "Unsaved changes"
              : save === "saved"
                ? "Saved"
                : "";

  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          className={secondaryButtonClass}
          disabled={!history.past.length}
          onClick={() => setHistory(undo)}
        >
          Undo
        </button>
        <button
          type="button"
          className={secondaryButtonClass}
          disabled={!history.future.length}
          onClick={() => setHistory(redo)}
        >
          Redo
        </button>
        <button
          type="button"
          className={secondaryButtonClass}
          aria-pressed={panel === "versions"}
          onClick={() => setPanel(panel === "versions" ? "properties" : "versions")}
        >
          Versions
        </button>
        <Link
          to={`/w/${ws}/dashboards/${initial.id}`}
          className={secondaryButtonClass}
          onClick={async (e) => {
            e.preventDefault();
            await flush();
            navigate(`/w/${ws}/dashboards/${initial.id}`);
          }}
        >
          Preview
        </Link>
        <button type="button" className={secondaryButtonClass} onClick={() => setPublishing(true)}>
          Publish
        </button>
        <span role="status" className="text-sm text-slate-600">
          {status}
        </span>
        {publishing && (
          <PublishDialog
            ws={ws}
            dashboardId={initial.id}
            beforePublish={flush}
            canManageChat={canManageChat}
            onClose={() => setPublishing(false)}
          />
        )}
      </div>
      {save === "conflict" && (
        <div
          role="alert"
          className="flex flex-wrap items-center gap-3 rounded border border-amber-300 bg-amber-50 p-3"
        >
          <span>
            This dashboard was changed elsewhere. Reload to see the latest version; your unsaved
            changes here will be lost.
          </span>
          <button type="button" className={buttonClass} onClick={() => window.location.reload()}>
            Reload
          </button>
        </div>
      )}
      <div className="flex flex-wrap items-end gap-2 border-b border-slate-200">
        <div role="tablist" aria-label="Pages" className="flex flex-wrap items-center gap-1">
          {spec.pages.map((p) => (
            <button
              key={p.id}
              role="tab"
              type="button"
              aria-selected={p.id === page?.id}
              onClick={() => {
                setPageId(p.id);
                setSelected(null);
              }}
              className={`rounded-t px-3 py-1.5 text-sm ${p.id === page?.id ? "bg-white font-medium shadow-sm" : "text-slate-600"}`}
            >
              {p.title}
            </button>
          ))}
        </div>
        <button
          type="button"
          className="px-2 text-sm underline"
          onClick={() => {
            const np = emptyPage(`Page ${spec.pages.length + 1}`);
            change({ ...spec, pages: [...spec.pages, np] }, `page-${np.id}`);
            setPageId(np.id);
          }}
          disabled={spec.pages.length >= 20}
        >
          Add page
        </button>
      </div>
      <div className="grid gap-4 lg:grid-cols-[10rem_1fr_18rem]">
        <nav aria-label="Add widgets" className="flex flex-row flex-wrap gap-2 lg:flex-col">
          {PALETTE.map((p) => (
            <button
              key={p.type}
              type="button"
              className={secondaryButtonClass}
              onClick={() => addWidget(p.type)}
              disabled={(page?.widgets.length ?? 0) >= 50}
            >
              Add {p.label}
            </button>
          ))}
        </nav>
        <div className="min-w-0 rounded-lg border border-dashed border-slate-300 bg-slate-100 p-2">
          {page && (
            <Renderer
              spec={spec}
              pageId={page.id}
              data={data}
              loading={loading}
              measure={measure}
              filters={filters}
              onFilterChange={onFilterChange}
              loadOptions={loadOptions}
              editor={{ selected, onSelect: setSelected, onLayoutChange }}
              breakpoint="lg"
              revision={savedRevision}
            />
          )}
        </div>
        <aside className="flex flex-col gap-4 rounded-lg border border-slate-200 bg-white p-4">
          {panel === "versions" ? (
            <Versions
              ws={ws}
              id={initial.id}
              flush={flush}
              onRestored={(r) => {
                revision.current = r.revision;
                savedRef.current = r.spec;
                setSavedSpec(r.spec);
                setSavedRevision(r.revision);
                setHistory(initHistory(r.spec));
                setPageId(r.spec.pages[0]?.id ?? "");
                setPanel("properties");
              }}
            />
          ) : selectedWidget && model.data ? (
            <WidgetProperties
              widget={selectedWidget}
              layout={page?.layout.desktop.find((i) => i.i === selectedWidget.id)}
              model={model.data}
              onChange={(c) => patchWidget(selectedWidget.id, c)}
              onLayout={setLayoutItem}
              onDelete={() => removeWidget(selectedWidget.id)}
            />
          ) : (
            <>
              <DashboardProperties spec={spec} onChange={(s) => change(s, "dashboard")} />
              {page && (
                <div className="flex flex-col gap-1">
                  <label htmlFor={pageTitleId} className="text-xs font-medium text-slate-700">
                    Page title
                  </label>
                  <DraftInput
                    id={pageTitleId}
                    value={page.title}
                    max={80}
                    onCommit={(title) =>
                      updatePage((p) => ({ ...p, title }), `page-title-${page.id}`)
                    }
                  />
                  {spec.pages.length > 1 && (
                    <button
                      type="button"
                      className="mt-1 self-start text-sm text-red-700 underline"
                      onClick={() => {
                        change(
                          { ...spec, pages: spec.pages.filter((p) => p.id !== page.id) },
                          `page-delete-${page.id}`,
                        );
                        setPageId(spec.pages.find((p) => p.id !== page.id)?.id ?? "");
                      }}
                    >
                      Delete this page
                    </button>
                  )}
                </div>
              )}
            </>
          )}
        </aside>
      </div>
    </div>
  );
}

export default function DashboardEditor() {
  const { id = "", dashboardId = "" } = useParams();
  const workspace = useWorkspace(id);
  const { api } = useSession();
  const [rec, setRec] = useState<DashboardRecord | null>(null);
  const [error, setError] = useState<unknown>(null);
  useEffect(() => {
    api.getDashboard(id, dashboardId).then(setRec).catch(setError);
  }, [api, id, dashboardId]);
  if (error) return <ErrorScreen error={error} />;
  if (workspace.isPending || !rec) return <Loading />;
  if (workspace.isError) return <ErrorScreen error={workspace.error} />;
  return (
    <Shell workspace={workspace.data} wide>
      <h2 className="text-xl font-semibold">{rec.name}</h2>
      <Editor record={rec} ws={id} canManageChat={workspace.data.role === "owner"} />
    </Shell>
  );
}
