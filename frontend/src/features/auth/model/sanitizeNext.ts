import { locales } from "@/shared/i18n/config";

export function sanitizeNextUrl(next: string | null): string {
  const fallback = "/materials";
  if (
    !next?.startsWith("/") ||
    next.startsWith("//") ||
    /[\\\s]/.test(next.split(/[?#]/)[0])
  ) {
    return fallback;
  }
  const url = new URL(next, "https://app.invalid");
  if (url.origin !== "https://app.invalid") return fallback;
  const segments = url.pathname.split("/");
  if (locales.some((locale) => locale === segments[1])) segments.splice(1, 1);
  const pathname = segments.join("/") || fallback;
  if (
    pathname.startsWith("//") ||
    /^\/(?:login|register)(?:\/|$)/.test(pathname)
  ) {
    return fallback;
  }
  return pathname + url.search + url.hash;
}
