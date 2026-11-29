import { render } from "@testing-library/react";

const init = vi.fn(() => ({ setOption: vi.fn(), resize: vi.fn(), dispose: vi.fn() }));
vi.mock("echarts/core", () => ({ use: vi.fn(), init }));

const { Chart } = await import("./Chart");

test("re-rendering with new options updates the chart instead of rebuilding it", () => {
  const { rerender } = render(<Chart option={{ series: [] }} label="x" />);
  rerender(<Chart option={{ series: [{ type: "bar" }] }} label="x" />);
  rerender(<Chart option={{ series: [{ type: "bar" }] }} label="x" />);
  expect(init).toHaveBeenCalledTimes(1);
});
