"use client";

import { useTranslations } from "next-intl";
import { useLogout } from "../api";
import { useApiErrorMessage } from "@/shared/api";
import { ThemeSwitch } from "./ThemeSwitch";
import styles from "./UserMenu.module.css";

export function UserMenu() {
  const t = useTranslations("common");
  const logoutMutation = useLogout();

  const errorMessage = useApiErrorMessage(logoutMutation.error);

  return (
    <div className={styles.menu}>
      <ThemeSwitch />
      <button
        type="button"
        onClick={() => {
          logoutMutation.mutate();
        }}
        disabled={logoutMutation.isPending}
        className={styles.button}
        aria-label={t("logout")}
        title={t("logout")}
      >
        <span className={styles.icon} aria-hidden="true">
          <svg
            width="18"
            height="18"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" />
            <polyline points="16 17 21 12 16 7" />
            <line x1="21" y1="12" x2="9" y2="12" />
          </svg>
        </span>
        <span className={styles.label}>{t("logout")}</span>
      </button>
      {logoutMutation.isError && <p role="alert">{errorMessage}</p>}
    </div>
  );
}
