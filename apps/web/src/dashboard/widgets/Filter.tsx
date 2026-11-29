import type { FilterWidget } from "@storey/dashboard-spec";
import { useEffect, useId, useState } from "react";

import type { FilterState } from "../types";

export type OptionsLoader = (
  widgetId: string,
) => Promise<{ values?: unknown[]; min?: string | null; max?: string | null }>;

export function Filter({
  widget,
  value,
  onChange,
  loadOptions,
  revision,
}: {
  widget: FilterWidget;
  value: FilterState | undefined;
  onChange: (value: FilterState) => void;
  loadOptions: OptionsLoader;
  revision?: number;
}) {
  const id = useId();
  const [options, setOptions] = useState<string[]>([]);
  const [bounds, setBounds] = useState<{ min?: string; max?: string }>({});
  const [error, setError] = useState<string | null>(null);
  const label = widget.title || widget.field;

  useEffect(() => {
    let active = true;
    loadOptions(widget.id)
      .then((o) => {
        if (!active) return;
        setError(null);
        setOptions((o.values ?? []).map(String));
        setBounds({ min: o.min ?? undefined, max: o.max ?? undefined });
      })
      .catch(() => active && setError("Couldn't load the choices"));
    return () => {
      active = false;
    };
  }, [widget.id, widget.field, loadOptions, revision]);

  if (widget.control === "date_range") {
    const from = value?.from ?? "";
    const to = value?.to ?? "";
    const set = (next: { from: string; to: string }) => {
      if (next.from && next.to && next.from > next.to) {
        setError("The start date must be on or before the end date");
        return;
      }
      setError(null);
      onChange({ from: next.from || undefined, to: next.to || undefined });
    };
    return (
      <fieldset className="flex flex-wrap items-end gap-2 text-sm">
        <legend className="font-medium">{label}</legend>
        <label className="flex flex-col">
          From
          <input
            type="date"
            value={from}
            min={bounds.min}
            max={bounds.max}
            onChange={(e) => set({ from: e.target.value, to })}
            className="rounded border px-1 py-0.5"
            style={{ borderColor: "var(--dash-grid)" }}
          />
        </label>
        <label className="flex flex-col">
          To
          <input
            type="date"
            value={to}
            min={bounds.min}
            max={bounds.max}
            onChange={(e) => set({ from, to: e.target.value })}
            className="rounded border px-1 py-0.5"
            style={{ borderColor: "var(--dash-grid)" }}
          />
        </label>
        {error && (
          <p role="alert" className="w-full text-xs text-red-700">
            {error}
          </p>
        )}
      </fieldset>
    );
  }
  const selected = (value?.values ?? []).map(String);
  return (
    <div className="flex flex-col gap-1 text-sm">
      <label htmlFor={id} className="font-medium">
        {label}
      </label>
      <select
        id={id}
        multiple={widget.multiple}
        size={widget.multiple ? Math.min(4, Math.max(2, options.length)) : undefined}
        value={widget.multiple ? selected : (selected[0] ?? "")}
        onChange={(e) => {
          const chosen = Array.from(e.target.selectedOptions)
            .map((o) => o.value)
            .filter(Boolean);
          onChange({ values: chosen.length ? chosen : undefined });
        }}
        className="rounded border px-1 py-0.5"
        style={{
          borderColor: "var(--dash-grid)",
          background: "var(--dash-surface)",
          color: "var(--dash-text)",
        }}
      >
        {!widget.multiple && <option value="">All</option>}
        {options.map((o) => (
          <option key={o} value={o}>
            {o}
          </option>
        ))}
      </select>
      {error && <p className="text-xs text-red-700">{error}</p>}
    </div>
  );
}
