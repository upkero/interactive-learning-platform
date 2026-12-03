"use client";

import { useLayoutEffect } from "react";

export function DocumentLanguage({ locale }: { locale: string }) {
  useLayoutEffect(() => {
    document.documentElement.lang = locale;
  }, [locale]);
  return null;
}
