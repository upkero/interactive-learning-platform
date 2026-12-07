"use client";

import { useLocale, useTranslations } from "next-intl";
import { useRouter, usePathname } from "@/shared/i18n/navigation-client";
import { getPathname } from "@/shared/i18n/navigation";
import { useLocaleTransition } from "@/shared/api/query-provider";
import styles from "./LocaleSwitch.module.css";

export function LocaleSwitch() {
  const t = useTranslations("common");
  const locale = useLocale();
  const localeLabel = locale.toUpperCase();
  const router = useRouter();
  const pathname = usePathname();
  const { pending, changeLocale } = useLocaleTransition();

  const toggleLocale = () => {
    const nextLocale = locale === "ru" ? "en" : "ru";

    changeLocale(getPathname({ locale: nextLocale, href: pathname }), () => {
      const { search, hash } = window.location;
      router.replace(pathname + search + hash, { locale: nextLocale });
    });
  };

  return (
    <button
      type="button"
      onClick={toggleLocale}
      disabled={pending}
      className={styles.button}
      aria-label={t("switchLocale", { locale: localeLabel })}
      title={t("switchLocale", { locale: localeLabel })}
    >
      <span className={styles.current} aria-hidden="true">
        {localeLabel}
      </span>
      <span className={styles.hint} aria-hidden="true">
        {locale === "ru" ? "EN" : "RU"}
      </span>
    </button>
  );
}
