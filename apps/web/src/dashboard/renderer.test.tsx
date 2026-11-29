import { emptyDashboard, type Dashboard, type Page, type Widget } from "@storey/dashboard-spec";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { expectNoA11yViolations } from "../test/axe";
import { formatValue } from "./format";
import { Markdown } from "./markdown";
import { layoutsFor } from "./layout";
import { Renderer, type RendererProps } from "./Renderer";
import type { WidgetData } from "./types";

const DS = "0190a000-0000-7000-8000-0000000000d1";
const money = { format: "currency" as const, decimals: 0, currency: "AED" };

function firstPage(d: Dashboard): Page {
  const [page] = d.pages;
  if (!page) throw new Error("no page");
  return page;
}

function dashboard(widgets: Widget[]): Dashboard {
  const d = emptyDashboard("Sales");
  const page = firstPage(d);
  page.widgets = widgets;
  page.layout.desktop = widgets.map((w, i) => ({ i: w.id, x: 0, y: i * 3, w: 6, h: 3 }));
  return d;
}

function renderDashboard(
  widgets: Widget[],
  data: Record<string, WidgetData>,
  extra: Partial<RendererProps> = {},
) {
  const spec = dashboard(widgets);
  const props: RendererProps = {
    spec,
    pageId: firstPage(spec).id,
    data,
    measure: (_ds, name) =>
      name === "Total"
        ? {
            id: "m",
            dataset_id: DS,
            name,
            formula: "",
            description: "",
            version: 1,
            certified: false,
            ...money,
          }
        : undefined,
    filters: {},
    onFilterChange: vi.fn(),
    loadOptions: vi.fn(async () => ({ values: ["Apartment", "Villa"] })),
    ...extra,
  };
  return { ...render(<Renderer {...props} />), props };
}

const kpi: Widget = {
  id: "k1",
  type: "kpi",
  title: "Total sales",
  dataset_id: DS,
  measure: "Total",
  time_field: "d",
  grain: "month",
  comparison: { kind: "previous_period" },
  sparkline: true,
  rules: [{ op: "gt", value: 200, tone: "good" }],
};

test("formats values from the measure definition", () => {
  expect(formatValue(1234.5, money)).toBe("AED 1,235");
  expect(formatValue(2_500_000, money, true)).toBe("AED 2.5M");
  expect(formatValue(0.256, { format: "percent", decimals: 1, currency: null })).toBe("25.6%");
  expect(formatValue(null)).toBe("—");
});

test("KPI shows value, change vs previous period and tone with a label", () => {
  renderDashboard([kpi], {
    k1: {
      columns: ["d (month)", "Total"],
      rows: [
        ["2025-02-01", 250],
        ["2025-01-01", 100],
      ],
    },
  });
  const card = screen.getByRole("region", { name: "Total sales" });
  expect(within(card).getByText("AED 250")).toBeInTheDocument();
  expect(within(card).getByText("+AED 150 (+150.0%) vs previous month")).toBeInTheDocument();
  expect(within(card).getByText("On track")).toBeInTheDocument();
});

test("KPI compares with a target", () => {
  const target: Widget = {
    ...kpi,
    id: "k2",
    title: "Vs target",
    comparison: { kind: "target", value: 300 },
    rules: [],
  };
  renderDashboard([target], {
    k2: { columns: ["d (month)", "Total"], rows: [["2025-02-01", 250]] },
  });
  expect(screen.getByText("−AED 50 (−16.7%) vs target")).toBeInTheDocument();
});

test("bar chart offers a visible table view", async () => {
  const bar: Widget = {
    id: "b1",
    type: "bar",
    title: "Deals by type",
    dataset_id: DS,
    measures: ["Total"],
    dimension: "unit_type",
    stacked: false,
    orientation: "vertical",
    limit: 10,
  };
  renderDashboard([bar], {
    b1: {
      columns: ["unit_type", "Total"],
      rows: [
        ["Villa", 300],
        ["Apartment", 50],
      ],
    },
  });
  expect(
    await screen.findByRole("img", { name: "Deals by type: Total by unit_type" }),
  ).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Show as table" }));
  const table = screen.getByRole("table", { name: "Deals by type" });
  expect(within(table).getByText("AED 300")).toBeInTheDocument();
});

test("table, text and empty and error states", () => {
  const table: Widget = {
    id: "t1",
    type: "table",
    title: "By community",
    dataset_id: DS,
    measures: ["Total"],
    dimensions: ["community"],
    limit: 10,
  };
  const text: Widget = {
    id: "x1",
    type: "text",
    title: "Notes",
    markdown: "# Notes\n\n<script>alert(1)</script> **bold**\n\n- one\n- two",
  };
  const empty: Widget = { ...table, id: "t2", title: "Empty" };
  const broken: Widget = { ...kpi, id: "k9", title: "Broken" };
  renderDashboard([table, text, empty, broken], {
    t1: { columns: ["community", "Total"], rows: [["Marina", 1000]] },
    t2: { columns: ["community", "Total"], rows: [] },
    k9: { error: "There is no measure called [Gone] in Sales" },
  });
  expect(
    within(screen.getByRole("region", { name: "By community" })).getByText("AED 1,000"),
  ).toBeInTheDocument();
  const notes = screen.getByRole("region", { name: "Notes" });
  expect(within(notes).getByText(/<script>alert\(1\)<\/script>/)).toBeInTheDocument();
  expect(notes.querySelector("script")).toBeNull();
  expect(within(notes).getByText("bold").tagName).toBe("STRONG");
  expect(
    within(screen.getByRole("region", { name: "Empty" })).getByText("No data for these filters"),
  ).toBeInTheDocument();
  expect(
    within(screen.getByRole("region", { name: "Broken" })).getByText(/no measure called \[Gone\]/),
  ).toBeInTheDocument();
});

test("dropdown filter loads options and reports changes", async () => {
  const filter: Widget = {
    id: "f1",
    type: "filter",
    title: "Unit type",
    dataset_id: DS,
    field: "unit_type",
    control: "dropdown",
    multiple: false,
  };
  const { props } = renderDashboard([filter], {});
  const select = await screen.findByRole("combobox", { name: "Unit type" });
  await screen.findByRole("option", { name: "Villa" });
  await userEvent.selectOptions(select, "Villa");
  expect(props.onFilterChange).toHaveBeenCalledWith("f1", { values: ["Villa"] });
});

test("date range rejects a start after the end", async () => {
  const filter: Widget = {
    id: "f2",
    type: "filter",
    title: "Dates",
    dataset_id: DS,
    field: "d",
    control: "date_range",
  };
  const { props } = renderDashboard([filter], {}, { filters: { f2: { to: "2025-01-31" } } });
  await userEvent.type(screen.getByLabelText("From"), "2025-03-01");
  expect(
    await screen.findByText("The start date must be on or before the end date"),
  ).toBeInTheDocument();
  expect(props.onFilterChange).not.toHaveBeenCalled();
});

test("markdown never produces HTML elements from text", () => {
  const { container } = render(
    <Markdown source={'<img src=x onerror="alert(1)"> [x](javascript:alert(1))'} />,
  );
  expect(container.querySelector("img")).toBeNull();
  expect(container.querySelector("a")).toBeNull();
});

test("mobile layout stacks widgets in one column", () => {
  const spec = dashboard([kpi, { ...kpi, id: "k2" }]);
  const { sm, md } = layoutsFor(firstPage(spec));
  expect(sm.map((i) => [i.x, i.w])).toEqual([
    [0, 1],
    [0, 1],
  ]);
  expect(md.every((i) => i.x + i.w <= 8)).toBe(true);
});

test("a full dashboard has no accessibility violations", async () => {
  const bar: Widget = {
    id: "b1",
    type: "bar",
    title: "Deals",
    dataset_id: DS,
    measures: ["Total"],
    dimension: "unit_type",
    stacked: false,
    orientation: "vertical",
    limit: 10,
  };
  const { container } = renderDashboard([kpi, bar], {
    k1: {
      columns: ["d (month)", "Total"],
      rows: [
        ["2025-02-01", 250],
        ["2025-01-01", 100],
      ],
    },
    b1: { columns: ["unit_type", "Total"], rows: [["Villa", 300]] },
  });
  await expectNoA11yViolations(container);
});
