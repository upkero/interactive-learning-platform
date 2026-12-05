import "@grasp/primitives/tokens.css";
import "@/shared/styles/globals.css";
import { cookies } from "next/headers";
import { getLocale, getTranslations } from "next-intl/server";
import type { ReactNode } from "react";
import { QueryProvider } from "@/shared/api/query-provider";
import { parseThemePreference, THEME_COOKIE } from "@/shared/lib/theme";

export const runtime = "nodejs";

export default async function RootLayout({
  children,
}: {
  children: ReactNode;
}) {
  const [locale, cookieStore, t] = await Promise.all([
    getLocale(),
    cookies(),
    getTranslations("common"),
  ]);
  const theme = parseThemePreference(cookieStore.get(THEME_COOKIE)?.value);
  return (
    <html lang={locale} data-theme={theme}>
      <head>
        <meta charSet="utf-8" />
        <meta name="viewport" content="width=device-width, initial-scale=1" />
        {/* Keep the shared title in the persistent layout during navigation. */}
        <title>{t("appName")}</title>
      </head>
      <body>
        <QueryProvider>{children}</QueryProvider>
      </body>
    </html>
  );
}
