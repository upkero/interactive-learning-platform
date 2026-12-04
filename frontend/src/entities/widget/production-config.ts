export function getWidgetProductionOrigin(
  enabled: string | undefined,
  configuredOrigin: string | undefined
): string | null {
  if (enabled !== "true" || !configuredOrigin) return null;

  try {
    const url = new URL(configuredOrigin);
    if (url.protocol === "https:" && configuredOrigin === url.origin)
      return url.origin;
  } catch {
    // An invalid origin leaves the static fallback enabled.
  }
  return null;
}
