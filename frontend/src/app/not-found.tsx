import { NextIntlClientProvider } from "next-intl";
import { getLocale, getTranslations } from "next-intl/server";
import { ActionLink } from "@/shared/ui";
import styles from "./not-found.module.css";

export default async function NotFound() {
  const locale = await getLocale();
  const t = await getTranslations({ locale, namespace: "common" });

  return (
    <main className={styles.page}>
      <h1>{t("notFound")}</h1>
      <p>{t("notFoundDescription")}</p>
      <NextIntlClientProvider locale={locale} messages={null}>
        <ActionLink href="/materials">{t("goToMaterials")}</ActionLink>
      </NextIntlClientProvider>
    </main>
  );
}
