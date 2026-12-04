"use client";

import { useSyncExternalStore } from "react";
import {
  parseThemePreference,
  THEME_COOKIE,
  type ResolvedTheme,
  type ThemePreference,
} from "./theme";

const SYSTEM_DARK_QUERY = "(prefers-color-scheme: dark)";

function getThemePreference() {
  return parseThemePreference(document.documentElement.dataset.theme);
}

function getSystemThemeQuery() {
  if (typeof window.matchMedia !== "function") return null;
  return window.matchMedia(SYSTEM_DARK_QUERY);
}

function subscribeToPreference(notify: () => void) {
  const observer = new MutationObserver(notify);
  observer.observe(document.documentElement, {
    attributes: true,
    attributeFilter: ["data-theme"],
  });
  return () => {
    observer.disconnect();
  };
}

function subscribeToResolvedTheme(notify: () => void) {
  const unsubscribe = subscribeToPreference(notify);
  const media = getSystemThemeQuery();
  media?.addEventListener("change", notify);
  return () => {
    unsubscribe();
    media?.removeEventListener("change", notify);
  };
}

function getResolvedTheme(): ResolvedTheme {
  const preference = getThemePreference();
  if (preference !== "system") return preference;
  return getSystemThemeQuery()?.matches ? "dark" : "light";
}

export function useThemePreference() {
  return useSyncExternalStore(
    subscribeToPreference,
    getThemePreference,
    () => "system" as const
  );
}

export function setThemePreference(preference: ThemePreference) {
  const secure = window.location.protocol === "https:" ? "; Secure" : "";
  document.cookie = `${THEME_COOKIE}=${preference}; Path=/; Max-Age=31536000; SameSite=Lax${secure}`;
  document.documentElement.dataset.theme = preference;
}

export function useResolvedTheme() {
  return useSyncExternalStore(
    subscribeToResolvedTheme,
    getResolvedTheme,
    () => "light" as const
  );
}
