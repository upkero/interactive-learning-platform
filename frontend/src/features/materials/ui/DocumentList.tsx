"use client";

import { useMemo, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "@/shared/i18n/navigation-client";
import { Link } from "@/shared/i18n/navigation";
import { useFormatter, useTranslations } from "next-intl";
import {
  useMaterials,
  type MaterialOut,
  getMaterialRoute,
  documentQuery,
  getFirstPublishedPart,
} from "@/entities/document";
import { useApiErrorMessage } from "@/shared/api";
import styles from "./DocumentList.module.css";

type Scope = "mine" | "shared" | "all";

interface DocumentListProps {
  scope?: Scope;
  renderShareAction?: (
    documentId: string,
    className: string,
    title: string
  ) => React.ReactNode;
}

const STATUS_STYLES: Record<MaterialOut["status"], string> = {
  uploaded: styles.statusParsing,
  parsing: styles.statusParsing,
  parsed: styles.statusTopics,
  generating: styles.statusGenerating,
  done: styles.statusReady,
  failed: styles.statusError,
};

function getStatusLabel(
  t: ReturnType<typeof useTranslations>,
  doc: MaterialOut
): string {
  const { status, parts_published, parts_total } = doc;
  if (status === "generating") {
    return t(`status.${status}`, {
      published: parts_published,
      total: parts_total,
    });
  }
  return t.has(`status.${status}`) ? t(`status.${status}`) : t("statusUnknown");
}

function getRoleLabel(
  t: ReturnType<typeof useTranslations>,
  doc: MaterialOut
): string {
  if (doc.role === "owner") {
    return t("ownerLabel");
  }
  return t("sharedByLabel", { email: doc.shared_by_email || "—" });
}

export function DocumentList({
  scope = "all",
  renderShareAction,
}: DocumentListProps) {
  const t = useTranslations("materials");
  const tCommon = useTranslations("common");
  const tEmpty = useTranslations("empty");
  const format = useFormatter();

  // For "all" scope, we need to fetch both mine and shared
  const mineQuery = useMaterials("mine");
  const sharedQuery = useMaterials("shared");

  const showMine = scope !== "shared";
  const showShared = scope !== "mine";
  const isPending =
    (showMine && mineQuery.isPending) || (showShared && sharedQuery.isPending);
  const mineError = showMine ? mineQuery.error : null;
  const sharedError = showShared ? sharedQuery.error : null;
  const error = mineError ?? sharedError;
  const errorMessage = useApiErrorMessage(error);

  // Combine and deduplicate documents for "all" scope
  const documents = useMemo(() => {
    if (scope === "mine") return mineQuery.data || [];
    if (scope === "shared") return sharedQuery.data || [];

    // scope === "all"
    const mine = mineQuery.data || [];
    const shared = sharedQuery.data || [];
    const seen = new Set<string>();
    const combined: MaterialOut[] = [];

    for (const doc of [...mine, ...shared]) {
      if (!seen.has(doc.document_id)) {
        seen.add(doc.document_id);
        combined.push(doc);
      }
    }

    // Sort by updated_at descending
    combined.sort(
      (a, b) =>
        new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime()
    );
    return combined;
  }, [scope, mineQuery.data, sharedQuery.data]);

  if (isPending) {
    return (
      <div
        className={styles.skeletonList}
        role="status"
        aria-label={tCommon("loading")}
      >
        {Array.from({ length: 5 }).map((_, i) => (
          <div key={i} className={styles.skeletonRow}>
            {Array.from({ length: 6 }).map((_, column) => (
              <div key={column} className={styles.skeletonCell} />
            ))}
          </div>
        ))}
      </div>
    );
  }

  if (error) {
    return (
      <div className={styles.errorState} role="alert">
        <p className={styles.errorMessage}>{errorMessage}</p>
        <button
          type="button"
          className={styles.retryButton}
          onClick={() => {
            if (mineError) void mineQuery.refetch();
            if (sharedError) void sharedQuery.refetch();
          }}
        >
          {tCommon("retry")}
        </button>
      </div>
    );
  }

  if (documents.length === 0) {
    let emptyKey: string;
    let actionLink: React.ReactNode | null = null;

    if (scope === "shared") {
      emptyKey = "materialsShared";
    } else if (scope === "mine") {
      emptyKey = "materialsMine";
      actionLink = (
        <Link href="/upload" className={styles.emptyAction}>
          {t("uploadButton")}
        </Link>
      );
    } else {
      emptyKey = "materialsAll";
      actionLink = (
        <Link href="/upload" className={styles.emptyAction}>
          {t("uploadButton")}
        </Link>
      );
    }

    return (
      <div className={styles.emptyState}>
        <p className={styles.emptyText}>{tEmpty(emptyKey)}</p>
        {actionLink}
      </div>
    );
  }

  return (
    <div className={styles.tableWrapper}>
      <table className={styles.table} role="table">
        <thead className={styles.tableHead} role="rowgroup">
          <tr role="row">
            <th scope="col" role="columnheader" className={styles.headerCell}>
              {t("titleLabel")}
            </th>
            <th scope="col" role="columnheader" className={styles.headerCell}>
              {t("partsLabel")}
            </th>
            <th scope="col" role="columnheader" className={styles.headerCell}>
              {t("statusLabel")}
            </th>
            <th scope="col" role="columnheader" className={styles.headerCell}>
              {t("roleLabel")}
            </th>
            <th scope="col" role="columnheader" className={styles.headerCell}>
              {t("createdAtLabel")}
            </th>
            <th scope="col" role="columnheader" className={styles.headerCell}>
              {t("actionsLabel")}
            </th>
          </tr>
        </thead>
        <tbody className={styles.tableBody} role="rowgroup">
          {documents.map((doc) => (
            <DocumentRow
              key={doc.document_id}
              doc={doc}
              format={format}
              renderShareAction={renderShareAction}
            />
          ))}
        </tbody>
      </table>
    </div>
  );
}

interface DocumentRowProps {
  doc: MaterialOut;
  format: ReturnType<typeof useFormatter>;
  renderShareAction: DocumentListProps["renderShareAction"];
}

function DocumentRow({ doc, format, renderShareAction }: DocumentRowProps) {
  const t = useTranslations("materials");
  const queryClient = useQueryClient();
  const router = useRouter();
  const [opening, setOpening] = useState(false);
  const [openError, setOpenError] = useState<unknown>(null);
  const openErrorMessage = useApiErrorMessage(openError);

  async function openPublishedPart() {
    setOpening(true);
    setOpenError(null);
    try {
      const document = await queryClient.query(documentQuery(doc.document_id));
      const firstPart = getFirstPublishedPart(document.parts);
      router.push(firstPart ? `/parts/${firstPart.id}` : route);
    } catch (error) {
      setOpenError(error);
    } finally {
      setOpening(false);
    }
  }

  const statusStyle = STATUS_STYLES[doc.status] ?? "";
  const route = getMaterialRoute(doc);
  const statusLabel = getStatusLabel(t, doc);
  const roleLabel = getRoleLabel(t, doc);
  const formattedDate = format.dateTime(new Date(doc.updated_at), {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });

  return (
    <tr className={styles.row} role="row">
      <td className={`${styles.cell} ${styles.titleCell}`} role="cell">
        {doc.status === "done" ? (
          <button
            type="button"
            className={styles.titleLink}
            disabled={opening}
            onClick={() => void openPublishedPart()}
          >
            {doc.title}
          </button>
        ) : (
          <Link href={route} className={styles.titleLink}>
            {doc.title}
          </Link>
        )}
        {openError !== null && <span role="alert">{openErrorMessage}</span>}
      </td>
      <td className={styles.cell} role="cell">
        <span className={styles.cardLabel} aria-hidden="true">
          {t("partsLabel")}
        </span>
        <span className={styles.partsCount}>
          {doc.parts_published}/{doc.parts_total}
        </span>
      </td>
      <td className={styles.cell} role="cell">
        <span className={styles.cardLabel} aria-hidden="true">
          {t("statusLabel")}
        </span>
        <span className={`${styles.statusBadge} ${statusStyle}`}>
          {statusLabel}
        </span>
      </td>
      <td className={styles.cell} role="cell">
        <span className={styles.cardLabel} aria-hidden="true">
          {t("roleLabel")}
        </span>
        <span className={styles.roleBadge}>{roleLabel}</span>
      </td>
      <td className={styles.cell} role="cell">
        <span className={styles.cardLabel} aria-hidden="true">
          {t("createdAtLabel")}
        </span>
        <time dateTime={doc.updated_at}>{formattedDate}</time>
      </td>
      <td className={`${styles.cell} ${styles.actionCell}`} role="cell">
        {doc.role === "owner" &&
          renderShareAction?.(doc.document_id, styles.actionLink, doc.title)}
      </td>
    </tr>
  );
}
