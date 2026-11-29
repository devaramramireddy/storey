import { PALETTES, type Theme } from "@storey/dashboard-spec";

export const FONTS: Record<Theme["font"], { family: string }> = {
  inter: { family: "'Inter', system-ui, sans-serif" },
  plex: { family: "'IBM Plex Sans', system-ui, sans-serif" },
  "noto-arabic": {
    family: "'Noto Sans Arabic', 'Noto Sans', system-ui, sans-serif",
  },
};

export function colors(theme: Theme) {
  return PALETTES[theme.palette][theme.mode];
}

const FONT_LOADERS: Record<Theme["font"], () => Promise<unknown>> = {
  inter: () =>
    Promise.all([
      import("@fontsource/inter/400.css"),
      import("@fontsource/inter/500.css"),
      import("@fontsource/inter/600.css"),
    ]),
  plex: () =>
    Promise.all([
      import("@fontsource/ibm-plex-sans/400.css"),
      import("@fontsource/ibm-plex-sans/500.css"),
      import("@fontsource/ibm-plex-sans/600.css"),
    ]),
  "noto-arabic": () =>
    Promise.all([
      import("@fontsource/noto-sans-arabic/400.css"),
      import("@fontsource/noto-sans-arabic/600.css"),
    ]),
};
const loaded = new Set<string>();

/** Self-hosted fonts (no third-party requests that would reveal viewers' IPs). */
export async function loadFont(theme: Theme): Promise<void> {
  if (loaded.has(theme.font)) return;
  loaded.add(theme.font);
  await FONT_LOADERS[theme.font]().catch(() => loaded.delete(theme.font));
}

export function themeStyle(theme: Theme): Record<string, string> {
  const c = colors(theme);
  return {
    "--dash-surface": c.surface,
    "--dash-text": c.text,
    "--dash-text-2": c.textSecondary,
    "--dash-grid": c.grid,
    fontFamily: FONTS[theme.font].family,
    background: c.surface,
    color: c.text,
  };
}
