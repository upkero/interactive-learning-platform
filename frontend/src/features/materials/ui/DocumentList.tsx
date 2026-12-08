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
import { DocumentCover } from "./DocumentCover";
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
        {Array.from({ length: 3 }).map((_, i) => (
          <div key={i} className={styles.skeletonCard} />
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
    const emptyMessage = {
      all: "materialsAll",
      mine: "materialsMine",
      shared: "materialsShared",
    } as const;

    return (
      <div className={styles.emptyState}>
        <div className={styles.emptyIllustration} aria-hidden="true">
          <svg
            width="28"
            height="28"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <path d="M4 19V5a1 1 0 0 1 1-1h4v15H4Zm5 0V7h5v12H9Zm5-13 3.8-1 3.8 13.4-3.8 1.1L14 6Z" />
          </svg>
        </div>
        <h2 className={styles.emptyTitle}>{t(`emptyTitle.${scope}`)}</h2>
        <p className={styles.emptyText}>{tEmpty(emptyMessage[scope])}</p>
        <Link
          href={scope === "shared" ? "/materials?filter=all" : "/upload"}
          className={styles.actionLink}
          scroll={scope !== "shared"}
        >
          {scope === "shared" ? t("showAll") : t("uploadButton")}
        </Link>
      </div>
    );
  }

  return (
    <div className={styles.grid}>
      {documents.map((doc) => (
        <DocumentCard
          key={doc.document_id}
          doc={doc}
          format={format}
          renderShareAction={renderShareAction}
        />
      ))}
    </div>
  );
}

interface DocumentCardProps {
  doc: MaterialOut;
  format: ReturnType<typeof useFormatter>;
  renderShareAction: DocumentListProps["renderShareAction"];
}

function DocumentCard({ doc, format, renderShareAction }: DocumentCardProps) {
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

  const action: Record<MaterialOut["status"], string> = {
    uploaded: "actionParsing",
    parsing: "actionParsing",
    parsed: doc.role === "owner" ? "actionSetup" : "actionDetails",
    generating: "actionProgress",
    done: doc.parts_published > 0 ? "actionRead" : "actionProgress",
    failed: "actionDetails",
  };
  const actionLabel = t(action[doc.status] ?? "actionDetails");
  const actionName = t("actionForMaterial", {
    action: actionLabel,
    title: doc.title,
  });

  const statusStyle = STATUS_STYLES[doc.status] ?? "";
  const route = getMaterialRoute(doc);
  const statusLabel = getStatusLabel(t, doc);
  const roleLabel = getRoleLabel(t, doc);
  const formattedDate = format.dateTime(new Date(doc.updated_at), {
    day: "numeric",
    month: "short",
  });

  return (
    <article
      className={styles.card}
      aria-labelledby={`material-${doc.document_id}`}
    >
      <DocumentCover doc={doc} />
      <div className={styles.details}>
        <span className={`${styles.statusBadge} ${statusStyle}`}>
          {statusLabel}
        </span>
        <h3 id={`material-${doc.document_id}`} className={styles.title}>
          {doc.status === "done" && doc.parts_published > 0 ? (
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
        </h3>
        <div className={styles.meta}>
          <time dateTime={doc.updated_at}>{formattedDate}</time>
          <span aria-hidden="true"> · </span>
          <span>{roleLabel}</span>
        </div>
        {openError !== null && <span role="alert">{openErrorMessage}</span>}
        <div className={styles.actions}>
          {doc.status === "done" && doc.parts_published > 0 ? (
            <button
              type="button"
              className={styles.nextAction}
              aria-label={actionName}
              disabled={opening}
              onClick={() => void openPublishedPart()}
            >
              {actionLabel} <span aria-hidden="true">↗</span>
            </button>
          ) : (
            <Link
              href={route}
              className={styles.nextAction}
              aria-label={actionName}
            >
              {actionLabel} <span aria-hidden="true">↗</span>
            </Link>
          )}
          {doc.role === "owner" &&
            renderShareAction?.(doc.document_id, styles.actionLink, doc.title)}
        </div>
      </div>
    </article>
  );
}
