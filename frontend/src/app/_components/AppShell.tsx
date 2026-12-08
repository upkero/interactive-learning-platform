import { Link } from "@/shared/i18n/navigation";
import { BookMark } from "@/shared/ui";
import { getTranslations } from "next-intl/server";
import { QuotaBadge } from "@/features/materials";
import { LocaleSwitch } from "@/features/locale";
import { UserMenu } from "@/features/auth";
import styles from "./AppShell.module.css";

interface AppShellProps {
  children: React.ReactNode;
  params: Promise<{ locale: string }>;
  variant: "library" | "upload" | "study";
}

export async function AppShell({ children, params, variant }: AppShellProps) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "common" });

  return (
    <div className={styles.shell} data-variant={variant}>
      <a href="#main-content" className={styles.skipLink}>
        {t("skipToContent")}
      </a>
      <header className={styles.topBar}>
        <Link href="/materials" className={styles.brand}>
          <BookMark />
          <span>{t("appName")}</span>
        </Link>
        <div className={styles.account}>
          <LocaleSwitch />
          <UserMenu />
        </div>
        {variant === "upload" && (
          <div className={styles.shellQuota}>
            <QuotaBadge />
          </div>
        )}
      </header>
      <main id="main-content" tabIndex={-1} className={styles.content}>
        {children}
      </main>
    </div>
  );
}
