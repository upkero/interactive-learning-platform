import "@grasp/primitives/tokens.css";
import "@/shared/styles/globals.css";
import { cookies } from "next/headers";
import { getLocale } from "next-intl/server";
import type { ReactNode } from "react";
import { QueryProvider } from "@/shared/api/query-provider";
import { parseThemePreference, THEME_COOKIE } from "@/shared/lib/theme";

export const runtime = "nodejs";

export default async function RootLayout({
  children,
}: {
  children: ReactNode;
}) {
  const [locale, cookieStore] = await Promise.all([getLocale(), cookies()]);
  const theme = parseThemePreference(cookieStore.get(THEME_COOKIE)?.value);
  return (
    <html lang={locale} data-theme={theme}>
      <head>
        <meta charSet="utf-8" />
        <meta name="viewport" content="width=device-width, initial-scale=1" />
      </head>
      <body>
        <QueryProvider>{children}</QueryProvider>
      </body>
    </html>
  );
}
