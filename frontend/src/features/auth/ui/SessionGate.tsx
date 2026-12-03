"use client";

import { useTranslations } from "next-intl";
import { type ReactNode } from "react";
import { useMe } from "@/entities/user";
import { isApiError, useApiErrorMessage } from "@/shared/api";
import { useSession } from "@/shared/api/query-provider";
import styles from "./SessionGate.module.css";

export function SessionGate({ children }: { children: ReactNode }) {
  const { ending } = useSession();
  const { isPending, isError, error, refetch } = useMe(!ending);
  const tCommon = useTranslations("common");
  const message = useApiErrorMessage(error);
  const isUnauthorized = isApiError(error) && error.status === 401;

  if (ending || isPending || isUnauthorized) {
    return (
      <div className={styles.gate}>
        <div
          className={styles.spinner}
          role="status"
          aria-label={tCommon("loading")}
        />
      </div>
    );
  }

  if (isError) {
    return (
      <div className={styles.gate}>
        <div className={styles.errorBox} role="alert">
          <p className={styles.errorText}>{message}</p>
          <button
            type="button"
            className={styles.retry}
            onClick={() => void refetch()}
          >
            {tCommon("retry")}
          </button>
        </div>
      </div>
    );
  }

  return <>{children}</>;
}
