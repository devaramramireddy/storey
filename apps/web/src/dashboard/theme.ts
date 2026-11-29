import { PALETTES, type Theme } from "@storey/dashboard-spec";

export const FONTS: Record<Theme["font"], { family: string; css: string }> = {
  inter: { family: "'Inter', system-ui, sans-serif", css: "Inter:wght@400;500;600" },
  plex: { family: "'IBM Plex Sans', system-ui, sans-serif", css: "IBM+Plex+Sans:wght@400;500;600" },
  "noto-arabic": {
    family: "'Noto Sans Arabic', 'Noto Sans', system-ui, sans-serif",
    css: "Noto+Sans+Arabic:wght@400;500;600",
  },
};

export function colors(theme: Theme) {
  return PALETTES[theme.palette][theme.mode];
}

/** Load the theme font once (Google Fonts is the only allowed stylesheet host). */
export function loadFont(theme: Theme) {
  const id = `storey-font-${theme.font}`;
  if (typeof document === "undefined" || document.getElementById(id)) return;
  const link = document.createElement("link");
  link.id = id;
  link.rel = "stylesheet";
  link.href = `https://fonts.googleapis.com/css2?family=${FONTS[theme.font].css}&display=swap`;
  document.head.appendChild(link);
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
