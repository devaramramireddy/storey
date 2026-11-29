import type { Dashboard, LayoutItem, Widget } from "@storey/dashboard-spec";
import { useId, useState, type ReactNode } from "react";

import type { SemanticModel } from "../api";
import { fieldOptions } from "./fields";

type Patch = (change: Record<string, unknown>) => void;

function Field({ label, children }: { label: string; children: (id: string) => ReactNode }) {
  const id = useId();
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-xs font-medium text-slate-700">
        {label}
      </label>
      {children(id)}
    </div>
  );
}

const input = "rounded border border-slate-300 px-2 py-1 text-sm";

function Select({
  label,
  value,
  options,
  onChange,
  empty = "Choose…",
}: {
  label: string;
  value: string;
  options: { value: string; label: string }[];
  onChange: (v: string) => void;
  empty?: string | null;
}) {
  return (
    <Field label={label}>
      {(id) => (
        <select id={id} value={value} onChange={(e) => onChange(e.target.value)} className={input}>
          {empty !== null && <option value="">{empty}</option>}
          {options.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
      )}
    </Field>
  );
}

function NumberField({
  label,
  value,
  min,
  max,
  onChange,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  onChange: (v: number) => void;
}) {
  const [draft, setDraft] = useState(String(value));
  const [synced, setSynced] = useState(value);
  if (value !== synced) {
    setSynced(value);
    setDraft(String(value));
  }
  return (
    <Field label={label}>
      {(id) => (
        <input
          id={id}
          type="number"
          min={min}
          max={max}
          value={draft}
          onChange={(e) => {
            setDraft(e.target.value);
            const n = Number(e.target.value);
            if (e.target.value !== "" && Number.isFinite(n) && n >= min && n <= max)
              onChange(Math.round(n));
          }}
          className={input}
        />
      )}
    </Field>
  );
}

const GRAINS = ["day", "week", "month", "quarter", "year"].map((g) => ({
  value: g,
  label: g.charAt(0).toUpperCase() + g.slice(1),
}));

export function WidgetProperties({
  widget,
  layout,
  model,
  onChange,
  onLayout,
  onDelete,
}: {
  widget: Widget;
  layout: LayoutItem | undefined;
  model: SemanticModel;
  onChange: Patch;
  onLayout: (item: LayoutItem) => void;
  onDelete: () => void;
}) {
  const datasets = model.datasets.map((d) => ({ value: d.id, label: d.name }));
  const ds = "dataset_id" in widget ? widget.dataset_id : "";
  const f = fieldOptions(model, ds);
  return (
    <div className="flex flex-col gap-3">
      <h3 className="font-semibold">Widget</h3>
      <Field label="Title">
        {(id) => (
          <input
            id={id}
            value={widget.title ?? ""}
            maxLength={120}
            onChange={(e) => onChange({ title: e.target.value })}
            className={input}
          />
        )}
      </Field>
      {"dataset_id" in widget && (
        <Select
          label="Dataset"
          value={ds}
          options={datasets}
          onChange={(v) => onChange({ dataset_id: v })}
        />
      )}
      {widget.type === "kpi" && (
        <>
          <Select
            label="Measure"
            value={widget.measure}
            options={f.measures}
            onChange={(v) => onChange({ measure: v })}
          />
          <Select
            label="Date column"
            value={widget.time_field ?? ""}
            options={f.dates}
            empty="None (single value)"
            onChange={(v) =>
              onChange(
                v
                  ? { time_field: v, grain: widget.grain ?? "month" }
                  : { time_field: undefined, grain: undefined, comparison: undefined },
              )
            }
          />
          {widget.time_field && (
            <Select
              label="Period"
              value={widget.grain ?? "month"}
              options={GRAINS}
              empty={null}
              onChange={(v) => onChange({ grain: v })}
            />
          )}
          <Select
            label="Compare with"
            value={widget.comparison?.kind ?? ""}
            options={[
              ...(widget.time_field
                ? [{ value: "previous_period", label: "Previous period" }]
                : []),
              { value: "target", label: "A target" },
            ]}
            empty="Nothing"
            onChange={(v) =>
              onChange({
                comparison:
                  v === "previous_period"
                    ? { kind: "previous_period" }
                    : v === "target"
                      ? { kind: "target", value: 0 }
                      : undefined,
              })
            }
          />
          {widget.comparison?.kind === "target" && (
            <Field label="Target">
              {(id) => (
                <input
                  id={id}
                  type="number"
                  value={widget.comparison?.kind === "target" ? widget.comparison.value : 0}
                  onChange={(e) =>
                    onChange({ comparison: { kind: "target", value: Number(e.target.value) || 0 } })
                  }
                  className={input}
                />
              )}
            </Field>
          )}
          {widget.time_field && (
            <label className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={!!widget.sparkline}
                onChange={(e) => onChange({ sparkline: e.target.checked })}
              />
              Show trend line
            </label>
          )}
          <Field label="Mark as on track when above">
            {(id) => (
              <input
                id={id}
                type="number"
                value={widget.rules?.[0]?.value ?? ""}
                onChange={(e) =>
                  onChange({
                    rules:
                      e.target.value === ""
                        ? []
                        : [
                            { op: "gt", value: Number(e.target.value), tone: "good" },
                            { op: "lte", value: Number(e.target.value), tone: "bad" },
                          ],
                  })
                }
                className={input}
              />
            )}
          </Field>
        </>
      )}
      {(widget.type === "bar" || widget.type === "line") && (
        <Select
          label="Measure"
          value={widget.measures[0] ?? ""}
          options={f.measures}
          onChange={(v) => onChange({ measures: [v, ...widget.measures.slice(1)] })}
        />
      )}
      {(widget.type === "bar" || widget.type === "line") && (
        <Select
          label="Second measure"
          value={widget.measures[1] ?? ""}
          options={f.measures}
          empty="None"
          onChange={(v) =>
            onChange({ measures: v ? [widget.measures[0] ?? "", v] : widget.measures.slice(0, 1) })
          }
        />
      )}
      {widget.type === "bar" && (
        <>
          <Select
            label="Group by"
            value={widget.dimension}
            options={f.dims}
            onChange={(v) =>
              onChange({
                dimension: v,
                grain: f.dates.some((d) => d.value === v) ? (widget.grain ?? "month") : undefined,
              })
            }
          />
          {widget.grain && (
            <Select
              label="Period"
              value={widget.grain}
              options={GRAINS}
              empty={null}
              onChange={(v) => onChange({ grain: v })}
            />
          )}
          <Select
            label="Sort"
            value={widget.sort ? `${widget.sort.by}|${widget.sort.direction}` : ""}
            empty="As returned"
            options={[
              ...(widget.measures[0]
                ? [
                    { value: `${widget.measures[0]}|desc`, label: "Largest first" },
                    { value: `${widget.measures[0]}|asc`, label: "Smallest first" },
                  ]
                : []),
              ...(widget.dimension ? [{ value: `${widget.dimension}|asc`, label: "By name" }] : []),
            ]}
            onChange={(v) => {
              const [by, direction] = v.split("|");
              onChange({ sort: v ? { by, direction } : undefined });
            }}
          />
          <NumberField
            label="Show at most"
            value={widget.limit ?? 10}
            min={1}
            max={50}
            onChange={(v) => onChange({ limit: v })}
          />
          <Select
            label="Direction"
            value={widget.orientation ?? "vertical"}
            empty={null}
            options={[
              { value: "vertical", label: "Vertical bars" },
              { value: "horizontal", label: "Horizontal bars" },
            ]}
            onChange={(v) => onChange({ orientation: v })}
          />
          {widget.measures.length > 1 && (
            <label className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={!!widget.stacked}
                onChange={(e) => onChange({ stacked: e.target.checked })}
              />
              Stack bars
            </label>
          )}
        </>
      )}
      {widget.type === "line" && (
        <>
          <Select
            label="Date column"
            value={widget.time_field}
            options={f.dates}
            onChange={(v) => onChange({ time_field: v })}
          />
          <Select
            label="Period"
            value={widget.grain}
            options={GRAINS}
            empty={null}
            onChange={(v) => onChange({ grain: v })}
          />
        </>
      )}
      {widget.type === "table" && (
        <>
          <Select
            label="Rows"
            value={widget.dimensions?.[0] ?? ""}
            options={f.dims}
            empty="None"
            onChange={(v) => onChange({ dimensions: v ? [v] : [] })}
          />
          <Select
            label="Measure"
            value={widget.measures?.[0] ?? ""}
            options={f.measures}
            empty="None"
            onChange={(v) =>
              onChange({
                measures: v ? [v] : [],
                sort: v ? { by: v, direction: "desc" } : undefined,
              })
            }
          />
          <NumberField
            label="Show at most"
            value={widget.limit ?? 100}
            min={1}
            max={500}
            onChange={(v) => onChange({ limit: v })}
          />
        </>
      )}
      {widget.type === "text" && (
        <Field label="Text (# heading, **bold**, - list)">
          {(id) => (
            <textarea
              id={id}
              value={widget.markdown}
              maxLength={10000}
              rows={6}
              onChange={(e) => onChange({ markdown: e.target.value })}
              className={input}
            />
          )}
        </Field>
      )}
      {widget.type === "filter" && (
        <>
          <Select
            label="Field"
            value={widget.field}
            options={f.dims}
            onChange={(v) =>
              onChange({
                field: v,
                control: f.dates.some((d) => d.value === v) ? "date_range" : "dropdown",
              })
            }
          />
          {widget.control === "dropdown" && (
            <label className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={!!widget.multiple}
                onChange={(e) => onChange({ multiple: e.target.checked })}
              />
              Allow several choices
            </label>
          )}
        </>
      )}
      {layout && (
        <fieldset className="grid grid-cols-2 gap-2">
          <legend className="text-xs font-medium text-slate-700">
            Position (keyboard alternative to dragging)
          </legend>
          <NumberField
            label="Column"
            value={layout.x}
            min={0}
            max={11}
            onChange={(x) => onLayout({ ...layout, x: Math.min(x, 12 - layout.w) })}
          />
          <NumberField
            label="Row"
            value={layout.y}
            min={0}
            max={1000}
            onChange={(y) => onLayout({ ...layout, y })}
          />
          <NumberField
            label="Width (columns)"
            value={layout.w}
            min={1}
            max={12}
            onChange={(w) => onLayout({ ...layout, w, x: Math.min(layout.x, 12 - w) })}
          />
          <NumberField
            label="Height (rows)"
            value={layout.h}
            min={1}
            max={40}
            onChange={(h) => onLayout({ ...layout, h })}
          />
        </fieldset>
      )}
      <button
        type="button"
        onClick={onDelete}
        className="self-start text-sm text-red-700 underline"
      >
        Remove widget
      </button>
    </div>
  );
}

export function DashboardProperties({
  spec,
  onChange,
}: {
  spec: Dashboard;
  onChange: (spec: Dashboard) => void;
}) {
  return (
    <div className="flex flex-col gap-3">
      <h3 className="font-semibold">Dashboard</h3>
      <Field label="Dashboard title">
        {(id) => (
          <input
            id={id}
            value={spec.title}
            maxLength={120}
            onChange={(e) => onChange({ ...spec, title: e.target.value })}
            className={input}
          />
        )}
      </Field>
      <Select
        label="Background"
        value={spec.theme.mode}
        empty={null}
        options={[
          { value: "light", label: "Light" },
          { value: "dark", label: "Dark" },
        ]}
        onChange={(v) =>
          onChange({ ...spec, theme: { ...spec.theme, mode: v as "light" | "dark" } })
        }
      />
      <Select
        label="Font"
        value={spec.theme.font}
        empty={null}
        options={[
          { value: "inter", label: "Inter" },
          { value: "plex", label: "IBM Plex Sans" },
          { value: "noto-arabic", label: "Noto Sans Arabic" },
        ]}
        onChange={(v) =>
          onChange({ ...spec, theme: { ...spec.theme, font: v as Dashboard["theme"]["font"] } })
        }
      />
      <p className="text-xs text-slate-500">Select a widget to change its settings.</p>
    </div>
  );
}
