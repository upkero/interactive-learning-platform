"use client";

import { useId, useRef, useState } from "react";
import { useTranslations } from "next-intl";
import { THEME_PREFERENCES } from "@/shared/lib/theme";
import { setThemePreference, useThemePreference } from "@/shared/lib/use-theme";
import { Dialog } from "@/shared/ui";
import styles from "./UserMenu.module.css";
import themeStyles from "./ThemeSwitch.module.css";

export function ThemeSwitch() {
  const t = useTranslations("theme");
  const preference = useThemePreference();
  const [isOpen, setIsOpen] = useState(false);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const selectedRef = useRef<HTMLInputElement>(null);
  const groupName = useId();

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        className={styles.button}
        aria-label={t("title")}
        aria-haspopup="dialog"
        aria-expanded={isOpen}
        title={t("title")}
        onClick={() => {
          setIsOpen(true);
        }}
      >
        <svg
          width="20"
          height="20"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          aria-hidden="true"
        >
          <circle cx="12" cy="12" r="9" />
          <path d="M12 3a9 9 0 0 1 0 18Z" fill="currentColor" />
        </svg>
      </button>
      <Dialog
        title={t("title")}
        size="sm"
        isOpen={isOpen}
        onClose={() => {
          setIsOpen(false);
        }}
        triggerRef={triggerRef}
        initialFocusRef={selectedRef}
      >
        <fieldset className={themeStyles.options}>
          <legend className="sr-only">{t("title")}</legend>
          {THEME_PREFERENCES.map((option) => (
            <label key={option} className={themeStyles.option}>
              <input
                ref={preference === option ? selectedRef : undefined}
                type="radio"
                name={groupName}
                checked={preference === option}
                onChange={() => {
                  setThemePreference(option);
                }}
              />
              {t(option)}
            </label>
          ))}
        </fieldset>
      </Dialog>
    </>
  );
}
