import type { ReactNode } from "react";
import { getTranslations } from "next-intl/server";
import { ThemeSwitch } from "@/features/auth";
import { LocaleSwitch } from "@/features/locale";
import { MaterialsHero } from "@/features/materials";
import { Link } from "@/shared/i18n/navigation";
import { BookMark } from "@/shared/ui";
import styles from "./layout.module.css";

interface AuthLayoutProps {
  children: ReactNode;
  params: Promise<{ locale: string }>;
}

export default async function AuthLayout({
  children,
  params,
}: AuthLayoutProps) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "common" });

  return (
    <div className={styles.page}>
      <div className={styles.formPanel}>
        <header className={styles.header}>
          <Link href="/materials" className={styles.brand}>
            <BookMark />
            <span>{t("appName")}</span>
          </Link>
          <div className={styles.preferences}>
            <LocaleSwitch />
            <ThemeSwitch />
          </div>
        </header>
        <main className={styles.main}>
          <div className={styles.content}>{children}</div>
        </main>
      </div>
      <div className={styles.artPanel} aria-hidden="true">
        <MaterialsHero placement="panel" />
      </div>
    </div>
  );
}
