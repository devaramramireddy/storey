import type { Dashboard } from "@storey/dashboard-spec";
import { useCallback, useId, useMemo, useState } from "react";

import { Renderer } from "../dashboard/Renderer";
import type { MeasureLookup } from "../dashboard/types";
import type { PublishedDashboardData } from "./types";
import { combinationKey } from "./types";

const noOptions = async () => ({});
const noop = () => {};

function ChoiceFilter({
  label,
  choices,
  value,
  onChange,
}: {
  label: string;
  choices: { key: string; label: string }[];
  value: string;
  onChange: (key: string) => void;
}) {
  const id = useId();
  return (
    <div className="flex flex-col gap-1 text-sm">
      <label htmlFor={id} className="font-medium">
        {label}
      </label>
      <select
        id={id}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="rounded border px-2 py-1"
        style={{ borderColor: "var(--dash-grid)", background: "var(--dash-surface)" }}
      >
        {choices.map((c) => (
          <option key={c.key} value={c.key}>
            {c.label}
          </option>
        ))}
      </select>
    </div>
  );
}

/** Renders a published extract: every number was computed (and k-suppressed) at publish time. */
export function PublishedDashboard({ data }: { data: PublishedDashboardData }) {
  const [pageId, setPageId] = useState(data.pages[0]?.id ?? "");
  const [choices, setChoices] = useState<Record<string, Record<string, string>>>({});
  const page = data.pages.find((p) => p.id === pageId) ?? data.pages[0];
  const spec = useMemo(
    () =>
      ({
        version: 1,
        title: data.title,
        theme: data.theme,
        pages: data.pages.map((p) => ({
          id: p.id,
          title: p.title,
          layout: p.layout,
          widgets: p.widgets,
        })),
      }) as unknown as Dashboard,
    [data],
  );
  const pageChoices = useMemo(() => (page ? (choices[page.id] ?? {}) : {}), [choices, page]);
  const results = page ? (page.results[combinationKey(pageChoices)] ?? {}) : {};
  const measure = useCallback<MeasureLookup>(
    (_ds, name, widgetId) => page?.formats[widgetId]?.[name],
    [page],
  );
  if (!page) return null;
  return (
    <div className="flex flex-col gap-4">
      <header className="flex flex-col gap-1">
        <h1 className="text-2xl font-semibold">{data.title}</h1>
        {data.published_at && (
          <p className="text-sm text-slate-600">
            Published {new Date(data.published_at).toLocaleDateString()}
          </p>
        )}
      </header>
      {data.pages.length > 1 && (
        <nav aria-label="Pages" className="flex flex-wrap gap-2">
          {data.pages.map((p) => (
            <button
              key={p.id}
              type="button"
              aria-current={p.id === page.id ? "page" : undefined}
              onClick={() => setPageId(p.id)}
              className={`rounded-lg px-3 py-1.5 text-sm ${p.id === page.id ? "bg-slate-900 text-white" : "border border-slate-300 bg-white"}`}
            >
              {p.title}
            </button>
          ))}
        </nav>
      )}
      <h2 className={data.pages.length > 1 ? "text-lg font-medium" : "sr-only"}>{page.title}</h2>
      <Renderer
        spec={spec}
        pageId={page.id}
        data={results}
        measure={measure}
        filters={{}}
        onFilterChange={noop}
        loadOptions={noOptions}
        renderFilter={(w) => (
          <ChoiceFilter
            label={w.title || w.field || "Filter"}
            choices={page.filters[w.id] ?? [{ key: "all", label: "All" }]}
            value={pageChoices[w.id] ?? "all"}
            onChange={(key) =>
              setChoices((c) => ({ ...c, [page.id]: { ...(c[page.id] ?? {}), [w.id]: key } }))
            }
          />
        )}
      />
      {data.suppressed && (
        <p className="text-sm text-slate-600">
          Some small groups are hidden to protect privacy
          {data.k ? ` (groups of fewer than ${data.k} records)` : ""}.
        </p>
      )}
    </div>
  );
}
