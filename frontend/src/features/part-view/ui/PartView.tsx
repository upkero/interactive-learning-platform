"use client";

import { useEffect, useId, useRef, useState, type MouseEvent } from "react";
import { useTranslations } from "next-intl";
import { Link } from "@/shared/i18n/navigation";
import { ActionLink, Dialog } from "@/shared/ui";
import { isTerminalLoadError, usePart } from "@/entities/part";
import { getRedirectForStatus, useDocument } from "@/entities/document";
import { PartMarkdown, type MarkdownHeading } from "./PartMarkdown";
import { useApiErrorMessage } from "@/shared/api";
import type { Quiz } from "@/entities/part";
import styles from "./PartView.module.css";

interface PartViewProps {
  partId: string;
  renderWidgetActions?: (widgetId: string, partId: string) => React.ReactNode;
  renderQuiz?: (quiz: Quiz) => React.ReactNode;
  renderShareAction?: (documentId: string) => React.ReactNode;
}

export function PartView({
  partId,
  renderWidgetActions,
  renderQuiz,
  renderShareAction,
}: PartViewProps) {
  const t = useTranslations("viewer");
  const tCommon = useTranslations("common");
  const tProgress = useTranslations("progress");

  const [showTOC, setShowTOC] = useState(true);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const drawerTriggerRef = useRef<HTMLButtonElement>(null);
  const tocId = useId();

  useEffect(() => {
    if (!drawerOpen) return;

    const desktop = window.matchMedia("(min-width: 1024px)");
    const closeOnDesktop = () => {
      if (desktop.matches) setDrawerOpen(false);
    };
    closeOnDesktop();
    desktop.addEventListener("change", closeOnDesktop);
    return () => {
      desktop.removeEventListener("change", closeOnDesktop);
    };
  }, [drawerOpen]);
  const [headings, setHeadings] = useState<MarkdownHeading[]>([]);
  const fragmentHandledForPart = useRef<string | null>(null);

  useEffect(() => {
    if (!headings.length || fragmentHandledForPart.current === partId) return;

    // Headings arrive via API, after the browser's initial fragment lookup.
    let id: string;
    try {
      id = decodeURIComponent(window.location.hash.slice(1));
    } catch {
      return;
    }
    if (!id) {
      fragmentHandledForPart.current = partId;
      return;
    }
    if (!headings.some((heading) => heading.id === id)) return;
    const target = window.document.getElementById(id);
    if (!target) return;
    fragmentHandledForPart.current = partId;
    target.scrollIntoView({ block: "center" });
  }, [headings, partId]);

  const partQuery = usePart(partId);
  const part = partQuery.data;

  const documentQuery = useDocument(part?.document_id ?? null);
  const sourceDocument = documentQuery.data;

  const partContent = part?.content;

  const images = partContent?.images ?? {};
  const quizzes = partContent?.quizzes ?? [];
  const sections = partContent?.sections ?? [];
  const keyTerms = partContent?.key_terms ?? [];
  const markdown = partContent?.markdown ?? "";
  const hasMarkdown = Boolean(markdown.trim());
  const documentParts = sourceDocument?.parts ?? [];

  // Get error message for part query error at top level (hook rules)
  const partQueryErrorMessage = useApiErrorMessage(partQuery.error);
  const documentQueryErrorMessage = useApiErrorMessage(documentQuery.error);

  if (partQuery.isPending || (part?.document_id && documentQuery.isPending)) {
    return (
      <ReaderState title={t("materialTitle")}>
        <PartViewSkeleton label={tCommon("loading")} />
      </ReaderState>
    );
  }

  const partUnavailable =
    partQuery.isError && (!part || isTerminalLoadError(partQuery.error));
  const documentUnavailable =
    !!part?.document_id &&
    documentQuery.isError &&
    (!sourceDocument || isTerminalLoadError(documentQuery.error));

  if (partUnavailable || documentUnavailable) {
    return (
      <ReaderState title={t("materialTitle")}>
        <div className={styles.statePanel} role="alert">
          <h2>{t("loadError")}</h2>
          <p>
            {partUnavailable
              ? partQueryErrorMessage
              : documentQueryErrorMessage}
          </p>
          <div className={styles.actions}>
            <button
              type="button"
              className={styles.retryBtn}
              onClick={() => {
                void (partUnavailable
                  ? partQuery.refetch()
                  : documentQuery.refetch());
              }}
            >
              {tCommon("retry")}
            </button>
            <ActionLink href="/materials" variant="secondary">
              {tCommon("back")}
            </ActionLink>
          </div>
        </div>
      </ReaderState>
    );
  }

  if (!part) {
    return (
      <ReaderState title={t("materialTitle")}>
        <div className={styles.statePanel} role="status">
          <p>{t("emptyPart")}</p>
          <ActionLink href="/materials" variant="secondary">
            {tCommon("back")}
          </ActionLink>
        </div>
      </ReaderState>
    );
  }

  const isOwner = sourceDocument?.role === "owner";
  const canViewProgress =
    sourceDocument &&
    !sourceDocument.error_code &&
    !getRedirectForStatus(sourceDocument.status, "progress");
  const documentTitle =
    sourceDocument?.title && sourceDocument.title !== part.title
      ? sourceDocument.title
      : null;
  const contentTitle =
    partContent?.title && partContent.title !== part.title
      ? partContent.title
      : null;
  const hasHeadings = hasMarkdown && headings.length > 0;
  const hasTOC = documentParts.length > 1 || hasHeadings;
  const refreshError = partQuery.isError
    ? partQueryErrorMessage
    : documentQuery.isError
      ? documentQueryErrorMessage
      : null;
  const retryRefresh = partQuery.isError
    ? partQuery.refetch
    : documentQuery.refetch;

  const closeDrawerAtHeading = (
    event: MouseEvent<HTMLAnchorElement>,
    headingId: string
  ) => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey)
      return;
    const heading = window.document.getElementById(headingId);
    if (!heading) return;
    event.preventDefault();
    window.history.pushState(null, "", event.currentTarget.hash);
    setDrawerOpen(false);
    requestAnimationFrame(() => {
      heading.focus({ preventScroll: true });
      heading.scrollIntoView({ block: "start" });
    });
  };

  const renderTOC = (inDrawer = false) => (
    <nav className={styles.tocNav} aria-label={t("tocTitle")}>
      {documentParts.length > 1 && (
        <>
          <h3 className={styles.tocSectionTitle}>{t("documentParts")}</h3>
          <ul className={styles.tocList} role="list">
            {documentParts.map((docPart) => {
              const status = tProgress(
                `partStatus.${docPart.status === "main_pass" ? "mainPass" : docPart.status}`
              );
              return (
                <li key={docPart.id} className={styles.tocItem}>
                  {docPart.status === "published" ? (
                    <Link
                      href={`/parts/${docPart.id}`}
                      onNavigate={
                        inDrawer
                          ? () => {
                              setDrawerOpen(false);
                            }
                          : undefined
                      }
                      className={styles.tocLink}
                      aria-current={docPart.id === partId ? "page" : undefined}
                    >
                      {docPart.title}
                    </Link>
                  ) : (
                    <span className={styles.tocLink}>
                      <span>{docPart.title}</span>
                      <span className={styles.tocStatus}>{status}</span>
                    </span>
                  )}
                </li>
              );
            })}
          </ul>
        </>
      )}

      {hasHeadings && (
        <>
          <h3 className={styles.tocSectionTitle}>{t("currentPartSections")}</h3>
          <ol className={styles.tocList} role="list">
            {headings.map((heading) => (
              <li key={heading.id} className={styles.tocItem}>
                <a
                  href={`#${encodeURIComponent(heading.id)}`}
                  onClick={
                    inDrawer
                      ? (event) => {
                          closeDrawerAtHeading(event, heading.id);
                        }
                      : undefined
                  }
                  className={styles.tocLink}
                >
                  {heading.title}
                </a>
              </li>
            ))}
          </ol>
        </>
      )}
    </nav>
  );

  return (
    <section className={styles.reader} data-reading-page>
      <header className={styles.header}>
        {documentTitle && (
          <p className={styles.documentTitle}>{documentTitle}</p>
        )}
        <h1>{part.title}</h1>
        <div className={styles.actions}>
          <ActionLink href="/materials" variant="secondary">
            <span aria-hidden="true">←</span> {t("backToMaterials")}
          </ActionLink>
          {canViewProgress && (
            <ActionLink
              href={`/documents/${part.document_id}/progress`}
              variant="secondary"
            >
              {t("backToProgress")}
            </ActionLink>
          )}
          {isOwner && renderShareAction?.(part.document_id)}
          {hasTOC && (
            <>
              <button
                type="button"
                ref={drawerTriggerRef}
                className={styles.drawerTrigger}
                onClick={() => {
                  setDrawerOpen(true);
                }}
                aria-haspopup="dialog"
                aria-expanded={drawerOpen}
              >
                <span aria-hidden="true">☰</span> {t("tocTitle")}
              </button>
              <button
                type="button"
                className={styles.desktopTrigger}
                onClick={() => {
                  setShowTOC((visible) => !visible);
                }}
                aria-expanded={showTOC}
                aria-controls={tocId}
              >
                {t(showTOC ? "closeTOC" : "openTOC")}
              </button>
            </>
          )}
        </div>
      </header>
      {refreshError && (
        <div className={styles.refreshError} role="alert">
          <p>{refreshError}</p>
          <button
            type="button"
            className={styles.retryBtn}
            onClick={() => void retryRefresh()}
          >
            {tCommon("retry")}
          </button>
        </div>
      )}
      {hasTOC && (
        <Dialog
          isOpen={drawerOpen}
          onClose={() => {
            setDrawerOpen(false);
          }}
          title={t("tocTitle")}
          triggerRef={drawerTriggerRef}
          placement="end"
        >
          {renderTOC(true)}
        </Dialog>
      )}
      <div
        className={`${styles.layout} ${showTOC && hasTOC ? styles.layoutWithToc : ""}`}
      >
        {hasTOC && (
          <aside
            id={tocId}
            className={styles.toc}
            aria-label={t("tocTitle")}
            hidden={!showTOC}
          >
            <h2>{t("tocTitle")}</h2>
            {renderTOC()}
          </aside>
        )}

        <article className={styles.content} aria-label={part.title}>
          {contentTitle && <h2 className={styles.partTitle}>{contentTitle}</h2>}

          {hasMarkdown && (
            <PartMarkdown
              markdown={markdown}
              widgets={partContent?.widgets ?? {}}
              images={images}
              quizzes={quizzes}
              renderQuiz={renderQuiz}
              renderWidgetActions={renderWidgetActions}
              partId={partId}
              sections={sections}
              sourceUrl={sourceDocument?.source_url}
              onHeadings={setHeadings}
            />
          )}

          {keyTerms.length > 0 && (
            <section
              className={styles.keyTerms}
              aria-labelledby="key-terms-heading"
            >
              <h2 id="key-terms-heading" className={styles.keyTermsTitle}>
                {t("keyTermsTitle")}
              </h2>
              <ul className={styles.keyTermsList} role="list">
                {keyTerms.map((term, index) => (
                  <li key={index} className={styles.keyTermItem}>
                    {term}
                  </li>
                ))}
              </ul>
            </section>
          )}

          {!hasMarkdown && (
            <p className={styles.emptyText} role="status">
              {part.status === "published"
                ? t("emptyPart")
                : tProgress(
                    `partStatus.${part.status === "main_pass" ? "mainPass" : part.status}`
                  )}
            </p>
          )}
          {quizzes.length > 0 && (
            <footer className={styles.footer}>
              <Link
                href={`/parts/${partId}/quiz`}
                className={styles.quizButton}
                aria-label={t("startQuizButton")}
              >
                {t("startQuizButton")}
              </Link>
            </footer>
          )}
        </article>
      </div>
    </section>
  );
}

function ReaderState({
  title,
  children,
}: {
  title: string;
  children: React.ReactNode;
}) {
  return (
    <section className={styles.reader} data-reading-page>
      <header className={styles.header}>
        <h1>{title}</h1>
      </header>
      {children}
    </section>
  );
}

function PartViewSkeleton({ label }: { label: string }) {
  return (
    <div className={styles.skeleton} role="status" aria-label={label}>
      <div className={styles.skeletonTitle} />
      <div className={styles.skeletonLine} />
      <div className={styles.skeletonLine} />
      <div className={styles.skeletonLine} />
    </div>
  );
}
