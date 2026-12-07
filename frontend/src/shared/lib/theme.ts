export const THEME_COOKIE = "grasp_theme";
export const THEME_PREFERENCES = ["system", "light", "dark"] as const;

export type ThemePreference = (typeof THEME_PREFERENCES)[number];
export type ResolvedTheme = Exclude<ThemePreference, "system">;

export function parseThemePreference(
  value: string | undefined
): ThemePreference {
  return value === "light" || value === "dark" ? value : "system";
}
