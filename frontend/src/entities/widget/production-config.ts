export function getWidgetProductionOrigin(
  format: string | undefined,
  configuredOrigin: string | undefined
): string | null {
  if (format !== "grasp-json" || !configuredOrigin) return null;

  try {
    const url = new URL(configuredOrigin);
    if (url.protocol === "https:" && configuredOrigin === url.origin)
      return url.origin;
  } catch {
    // An invalid origin leaves the static fallback enabled.
  }
  return null;
}
