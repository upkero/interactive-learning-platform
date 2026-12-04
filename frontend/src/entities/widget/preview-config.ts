export function isLoopbackHostname(hostname: string): boolean {
  return (
    hostname === "localhost" || hostname === "127.0.0.1" || hostname === "[::1]"
  );
}

export function getWidgetPreviewOrigin(): string | null {
  if (
    process.env.NODE_ENV !== "development" ||
    process.env.NEXT_PUBLIC_ENABLE_WIDGET_PREVIEW !== "true"
  ) {
    return null;
  }

  const configuredOrigin = process.env.NEXT_PUBLIC_WIDGET_HOST_URL;
  if (!configuredOrigin) return null;

  try {
    const url = new URL(configuredOrigin);
    if (
      (url.protocol === "http:" || url.protocol === "https:") &&
      isLoopbackHostname(url.hostname) &&
      (configuredOrigin === url.origin || configuredOrigin === `${url.origin}/`)
    ) {
      return url.origin;
    }
  } catch {
    return null;
  }
  return null;
}
