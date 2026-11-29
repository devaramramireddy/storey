import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";

import type { FormulaCheck, QueryResult } from "../api";
import { tokenAt, formatValue } from "../formula-utils";
import { useSession } from "../session-context";

export interface Suggestion {
  label: string;
  insert: string; // text that replaces the partial token
  detail: string;
}

export function FormulaEditor({
  workspaceId,
  datasetId,
  fields,
  functions,
  value,
  onChange,
  onChecked,
}: {
  workspaceId: string;
  datasetId: string;
  fields: { name: string; detail: string }[];
  functions: { name: string; description: string }[];
  value: string;
  onChange: (value: string) => void;
  onChecked?: (check: FormulaCheck | null) => void;
}) {
  const { api } = useSession();
  const inputId = useId();
  const listId = useId();
  const errorId = useId();
  const input = useRef<HTMLInputElement>(null);
  const [cursor, setCursor] = useState(0);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const [check, setCheck] = useState<FormulaCheck | null>(null);
  const [preview, setPreview] = useState<(QueryResult & { kind: string }) | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);

  const token = tokenAt(value, cursor);
  const suggestions: Suggestion[] = !token
    ? []
    : token.kind === "ref"
      ? fields
          .filter((f) => f.name.toLowerCase().includes(token.query.toLowerCase()))
          .slice(0, 8)
          .map((f) => ({
            label: f.name,
            insert: `[${f.name.replaceAll("]", "]]")}]`,
            detail: f.detail,
          }))
      : token.query.length >= 1
        ? functions
            .filter((f) => f.name.startsWith(token.query.toUpperCase()))
            .slice(0, 8)
            .map((f) => ({ label: f.name, insert: `${f.name}(`, detail: f.description }))
        : [];
  const showList = open && suggestions.length > 0;

  useEffect(() => {
    if (!value.trim()) {
      onChecked?.(null);
      return;
    }
    let cancelled = false;
    const timer = setTimeout(async () => {
      try {
        const result = await api.checkFormula(workspaceId, datasetId, value);
        if (cancelled) return;
        setCheck(result);
        onChecked?.(result);
        if (!result.ok) {
          setPreview(null);
          return;
        }
        try {
          const rows = await api.previewFormula(workspaceId, datasetId, value);
          if (!cancelled) {
            setPreview(rows);
            setPreviewError(null);
          }
        } catch (err) {
          if (!cancelled) setPreviewError(err instanceof Error ? err.message : "Preview failed");
        }
      } catch {
        if (!cancelled) setCheck(null);
      }
    }, 300);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [value, workspaceId, datasetId, api, onChecked]);

  function choose(s: Suggestion) {
    if (!token) return;
    const next = value.slice(0, token.start) + s.insert + value.slice(cursor);
    const position = token.start + s.insert.length;
    onChange(next);
    setOpen(false);
    setCursor(position);
    requestAnimationFrame(() => input.current?.setSelectionRange(position, position));
  }

  function onKeyDown(e: KeyboardEvent<HTMLInputElement>) {
    if (!showList) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActive((a) => (a + 1) % suggestions.length);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((a) => (a - 1 + suggestions.length) % suggestions.length);
    } else if (e.key === "Enter" || e.key === "Tab") {
      e.preventDefault();
      const chosen = suggestions[Math.min(active, suggestions.length - 1)];
      if (chosen) choose(chosen);
    } else if (e.key === "Escape") {
      setOpen(false);
    }
  }

  const blank = !value.trim();
  const error = !blank && check && !check.ok ? check.error : null;
  return (
    <div className="flex flex-col gap-2">
      <label htmlFor={inputId} className="font-medium">
        Formula
      </label>
      <div className="relative">
        <input
          ref={input}
          id={inputId}
          role="combobox"
          aria-expanded={showList}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={showList ? `${listId}-${active}` : undefined}
          aria-invalid={error ? "true" : "false"}
          aria-describedby={error ? errorId : undefined}
          value={value}
          spellCheck={false}
          autoComplete="off"
          onChange={(e) => {
            onChange(e.target.value);
            setCursor(e.target.selectionStart ?? e.target.value.length);
            setOpen(true);
            setActive(0);
          }}
          onKeyDown={onKeyDown}
          onClick={(e) => setCursor(e.currentTarget.selectionStart ?? 0)}
          onBlur={() => setTimeout(() => setOpen(false), 150)}
          placeholder="e.g. SUM([price_aed])"
          className="w-full rounded border border-slate-300 px-3 py-2 font-mono text-sm"
        />
        {showList && (
          <ul
            id={listId}
            role="listbox"
            className="absolute z-10 mt-1 max-h-64 w-full overflow-auto rounded border border-slate-200 bg-white shadow"
          >
            {suggestions.map((s, i) => (
              <li
                key={s.label}
                id={`${listId}-${i}`}
                role="option"
                aria-selected={i === active}
                onMouseDown={(e) => {
                  e.preventDefault();
                  choose(s);
                }}
                className={`cursor-pointer px-3 py-1.5 text-sm ${i === active ? "bg-slate-100" : ""}`}
              >
                <span className="font-mono">{s.label}</span>{" "}
                <span className="text-xs text-slate-500">{s.detail}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
      {error && (
        <div id={errorId} className="text-sm text-red-700">
          <p>{error.message}</p>
          <p className="font-mono text-xs text-slate-600" aria-hidden="true">
            {value.slice(0, error.start)}
            <mark className="bg-red-100 text-red-800">
              {value.slice(error.start, error.end) || " "}
            </mark>
            {value.slice(error.end)}
          </p>
        </div>
      )}
      {previewError && <p className="text-sm text-red-700">{previewError}</p>}
      {!blank && preview && check?.ok && (
        <div className="overflow-x-auto rounded border border-slate-200">
          <table aria-label="Preview" className="w-full text-left text-sm">
            <thead className="bg-slate-50">
              <tr>
                {preview.columns.map((c) => (
                  <th key={c} scope="col" className="px-3 py-1.5">
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {preview.rows.map((row, i) => (
                <tr key={i} className="border-t border-slate-200">
                  {row.map((v, j) => (
                    <td key={j} className="px-3 py-1.5">
                      {formatValue(v)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
