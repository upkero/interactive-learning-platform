export const locales = ["ru", "en"] as const;
export type Locale = (typeof locales)[number];
export const defaultLocale: Locale = "ru";

export function localeFromPath(pathname: string): Locale {
  return (
    locales.find((locale) => pathname.split("/")[1] === locale) ?? defaultLocale
  );
}
