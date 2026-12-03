"use client";

import { useTranslations } from "next-intl";
import { isApiError } from "./errors";

export function useApiErrorMessage(error: unknown): string {
  const tErrors = useTranslations("errors");

  return isApiError(error) && tErrors.has(error.code)
    ? tErrors(error.code)
    : tErrors("unknown_error");
}
