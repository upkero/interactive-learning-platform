import { Link } from "@/shared/i18n/navigation";
import { BookMark } from "@/shared/ui";
import { getTranslations } from "next-intl/server";
import { NavLinks } from "./NavLinks";
import { ShellQuota } from "./ShellQuota";
import { LocaleSwitch } from "@/features/locale";
import { UserMenu } from "@/features/auth";
import styles from "./AppShell.module.css";

interface AppShellProps {
  children: React.ReactNode;
  locale: string;
}

export async function AppShell({ children, locale }: AppShellProps) {
  const t = await getTranslations({ locale, namespace: "common" });
  const brand = (
    <Link href="/materials" className={styles.brand}>
      <span className={styles.brandMark} aria-hidden="true">
        <svg
          width="20"
          height="20"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.75"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <path d="M5 6.5A3.5 3.5 0 0 1 8.5 3H19v17H8.5a3.5 3.5 0 0 1 0-7H19M5 6.5v10M9 7h6" />
        </svg>
      </span>
      <BookMark className={styles.libraryBrandMark} />
      <span>{t("appName")}</span>
    </Link>
  );

  return (
    <div className={styles.shell}>
      <a href="#main-content" className={styles.skipLink}>
        {t("skipToContent")}
      </a>
      <aside className={styles.sidebar}>
        {brand}
        <NavLinks />
      </aside>

      <div className={styles.workspace}>
        <header className={styles.topBar}>
          <div className={styles.mobileBrand}>{brand}</div>
          <div className={styles.account}>
            <LocaleSwitch />
            <UserMenu />
          </div>
          <ShellQuota />
        </header>
        <main id="main-content" tabIndex={-1} className={styles.content}>
          {children}
        </main>
      </div>

      <div className={styles.mobileNav}>
        <NavLinks mobile />
      </div>
    </div>
  );
}
