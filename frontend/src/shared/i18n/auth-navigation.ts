import { routing } from "./routing";

export function isAuthPage(pathname: string) {
  const segments = pathname.split("/").filter(Boolean);
  if (routing.locales.some((locale) => locale === segments[0]))
    segments.shift();
  return (
    segments.length === 1 &&
    (segments[0] === "login" || segments[0] === "register")
  );
}

export function loginPath(pathname: string, next?: string) {
  const locale =
    routing.locales.find((candidate) => pathname.split("/")[1] === candidate) ??
    routing.defaultLocale;
  const search = next ? `?${new URLSearchParams({ next })}` : "";
  return `/${locale}/login${search}`;
}
