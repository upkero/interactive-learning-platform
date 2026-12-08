import "@/shared/styles/tokens.css";
import "katex/dist/katex.min.css";
import { NextIntlClientProvider } from "next-intl";
import { getMessages } from "next-intl/server";
import { DocumentLanguage } from "@/shared/i18n/DocumentLanguage";
import type { ReactNode } from "react";

export default async function LocaleLayout({
  children,
  params,
}: {
  children: ReactNode;
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  const messages = await getMessages({ locale });

  return (
    <NextIntlClientProvider locale={locale} messages={messages} timeZone="UTC">
      <DocumentLanguage locale={locale} />
      {children}
    </NextIntlClientProvider>
  );
}
