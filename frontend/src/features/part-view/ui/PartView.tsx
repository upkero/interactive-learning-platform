"use client";

import { useEffect, useRef, useState, type MouseEvent } from "react";
import { useTranslations } from "next-intl";
import { Link } from "@/shared/i18n/navigation";
import { ActionLink, Dialog, PageShell, Surface } from "@/shared/ui";
import { isTerminalLoadError, usePart } from "@/entities/part";
import { useDocument } from "@/entities/document";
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
  const tEmpty = useTranslations("empty");

  const [showTOC, setShowTOC] = useState(true);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const drawerTriggerRef = useRef<HTMLButtonElement>(null);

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
  const documentParts = sourceDocument?.parts ?? [];

  // Get error message for part query error at top level (hook rules)
  const partQueryErrorMessage = useApiErrorMessage(partQuery.error);
  const documentQueryErrorMessage = useApiErrorMessage(documentQuery.error);

  // Loading state
  if (partQuery.isPending || (part?.document_id && documentQuery.isPending)) {
    return (
      <PageShell title={t("materialTitle")}>
        <PartViewSkeleton />
      </PageShell>
    );
  }

  // Error state
  if (partQuery.isError && (!part || isTerminalLoadError(partQuery.error))) {
    return (
      <PageShell title={t("materialTitle")}>
        <Surface>
          <div className={styles.errorState} role="alert">
            <h2 className={styles.errorTitle}>{t("loadError")}</h2>
            <p className={styles.errorMessage}>{partQueryErrorMessage}</p>
            <button
              type="button"
              className={styles.retryBtn}
              onClick={() => void partQuery.refetch()}
            >
              {tCommon("retry")}
            </button>
            <ActionLink href="/materials" className={styles.backLink}>
              {tCommon("back")}
            </ActionLink>
          </div>
        </Surface>
      </PageShell>
    );
  }

  if (
    part?.document_id &&
    documentQuery.isError &&
    (!sourceDocument || isTerminalLoadError(documentQuery.error))
  ) {
    return (
      <PageShell title={t("materialTitle")}>
        <Surface>
          <div className={styles.errorState} role="alert">
            <h2 className={styles.errorTitle}>{t("loadError")}</h2>
            <p className={styles.errorMessage}>{documentQueryErrorMessage}</p>
            <button
              type="button"
              className={styles.retryBtn}
              onClick={() => void documentQuery.refetch()}
            >
              {tCommon("retry")}
            </button>
            <ActionLink href="/materials" className={styles.backLink}>
              {tCommon("back")}
            </ActionLink>
          </div>
        </Surface>
      </PageShell>
    );
  }

  if (!part) {
    return (
      <PageShell title={t("materialTitle")}>
        <Surface>
          <div className={styles.emptyState} role="status">
            <p>{tEmpty("materialsAll")}</p>
            <ActionLink href="/materials" className={styles.backLink}>
              {tCommon("back")}
            </ActionLink>
          </div>
        </Surface>
      </PageShell>
    );
  }

  const isOwner = sourceDocument?.role === "owner";
  const hasHeadings = Boolean(markdown) && headings.length > 0;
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
    setDrawerOpen(false);
    requestAnimationFrame(() => {
      window.document.getElementById(headingId)?.focus();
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
                      className={`${styles.tocLink} ${docPart.id === partId ? styles.active : ""}`}
                      aria-current={docPart.id === partId ? "page" : undefined}
                    >
                      {docPart.title}
                    </Link>
                  ) : (
                    <span className={styles.tocLink}>
                      <span className={styles.tocTitle}>{docPart.title}</span>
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
          <ul className={styles.tocList} role="list">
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
          </ul>
        </>
      )}
    </nav>
  );

  return (
    <PageShell
      title={part.title}
      actions={
        <>
          <ActionLink
            href="/materials"
            variant="secondary"
            className={styles.backLink}
          >
            {tCommon("back")}
          </ActionLink>
          {isOwner && renderShareAction?.(part.document_id)}
        </>
      }
    >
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
        {showTOC && hasTOC && (
          <aside className={styles.toc} aria-label={t("tocTitle")}>
            <Surface title={t("tocTitle")}>
              {renderTOC()}

              <button
                type="button"
                className={styles.tocToggle}
                onClick={() => {
                  setShowTOC(false);
                }}
                aria-label={t("closeTOC")}
              >
                {t("closeTOC")}
              </button>
            </Surface>
          </aside>
        )}

        <div className={styles.content}>
          {hasTOC && (
            <button
              type="button"
              ref={drawerTriggerRef}
              className={`${styles.tocReopen} ${styles.drawerTrigger}`}
              onClick={() => {
                setDrawerOpen(true);
              }}
              aria-haspopup="dialog"
              aria-expanded={drawerOpen}
            >
              {t("openTOC")}
            </button>
          )}
          {!showTOC && hasTOC && (
            <button
              type="button"
              className={`${styles.tocReopen} ${styles.desktopTrigger}`}
              onClick={() => {
                setShowTOC(true);
              }}
            >
              {t("openTOC")}
            </button>
          )}

          <Surface>
            {partContent?.title && (
              <h2 className={styles.partTitle}>{partContent.title}</h2>
            )}

            {markdown && (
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
                      <span className={styles.keyTermName}>{term}</span>
                    </li>
                  ))}
                </ul>
              </section>
            )}

            {!partContent && (
              <p role="status">
                {tProgress(
                  `partStatus.${part.status === "main_pass" ? "mainPass" : part.status}`
                )}
              </p>
            )}
            {sourceDocument?.status === "generating" && isOwner && (
              <Link href={`/documents/${part.document_id}/progress`}>
                {t("backToProgress")}
              </Link>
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
          </Surface>
        </div>
      </div>
    </PageShell>
  );
}

function PartViewSkeleton() {
  const tProgress = useTranslations("progress");

  return (
    <div
      className={styles.skeleton}
      role="status"
      aria-label={tProgress("loading")}
    >
      <aside className={styles.tocSkeleton}>
        <Surface>
          <div className={styles.skeletonTocItem} />
          <div className={styles.skeletonTocItem} />
          <div className={styles.skeletonTocItem} />
        </Surface>
      </aside>
      <div>
        <Surface>
          <div className={styles.skeletonPartHeader} />
          <div className={styles.skeletonContent} />
          <div className={styles.skeletonContent} />
          <div className={styles.skeletonContent} />
        </Surface>
      </div>
    </div>
  );
}
