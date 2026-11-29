import type { LayoutItem, Page } from "@storey/dashboard-spec";

export const BREAKPOINTS = { lg: 1024, md: 640, sm: 0 };
export const COLS = { lg: 12, md: 8, sm: 1 };
export type BreakpointName = keyof typeof COLS;

/** Desktop layout adapted to tablet (8 columns) and mobile (stacked) until edited. */
export function layoutsFor(page: Page): Record<BreakpointName, LayoutItem[]> {
  const desktop = page.layout.desktop;
  const ordered = [...desktop].sort((a, b) => a.y - b.y || a.x - b.x);
  const tablet =
    page.layout.tablet ??
    desktop.map((i) => {
      const w = Math.max(1, Math.min(8, Math.round((i.w * 8) / 12)));
      return { ...i, x: Math.min(8 - w, Math.round((i.x * 8) / 12)), w };
    });
  let y = 0;
  const mobile =
    page.layout.mobile ??
    ordered.map((i) => {
      const item = { ...i, x: 0, w: 1, y };
      y += i.h;
      return item;
    });
  return { lg: desktop, md: tablet, sm: mobile };
}
