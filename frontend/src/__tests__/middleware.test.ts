import { describe, it, expect } from "vitest";

const locales = ["ru", "en"] as const;
const defaultLocale = "ru";

function extractLocale(pathname: string): string {
  const localeMatch = locales.find((l) => pathname.startsWith(`/${l}/`));
  return localeMatch || defaultLocale;
}

function getLocalePathname(pathname: string): string {
  const locale = extractLocale(pathname);
  const localePrefix = `/${locale}`;
  return pathname.slice(localePrefix.length) || "/";
}

describe("middleware locale logic", () => {
  it("extracts locale from pathname using routing locales", () => {
    expect(extractLocale("/ru/materials")).toBe("ru");
    expect(extractLocale("/en/upload")).toBe("en");
    expect(extractLocale("/ru/documents/123")).toBe("ru");
    expect(extractLocale("/invalid/path")).toBe("ru"); // default
    expect(extractLocale("/")).toBe("ru"); // default
  });

  it("strips locale prefix correctly", () => {
    expect(getLocalePathname("/ru/materials")).toBe("/materials");
    expect(getLocalePathname("/en/upload")).toBe("/upload");
    expect(getLocalePathname("/ru/documents/123/topics")).toBe(
      "/documents/123/topics"
    );
    expect(getLocalePathname("/ru/")).toBe("/");
  });
});
