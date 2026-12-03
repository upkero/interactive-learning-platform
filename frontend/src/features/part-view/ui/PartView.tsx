"use client";

import { useState } from "react";
import { useTranslations } from "next-intl";
import { Link } from "@/shared/i18n/navigation";
import { ActionLink } from "@/shared/ui/action-link/ActionLink";
import { usePart } from "@/entities/part";
import { useDocument } from "@/entities/document";
import { PartMarkdown, type MarkdownHeading } from "./PartMarkdown";
import { useApiErrorMessage } from "@/shared/api";
import { PageShell } from "@/shared/ui/page-shell/PageShell";
import { Surface } from "@/shared/ui/surface/Surface";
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
  const [headings, setHeadings] = useState<MarkdownHeading[]>([]);
  const partQuery = usePart(partId);
  const part = partQuery.data;

  const documentQuery = useDocument(part?.document_id ?? null, {
    enabled: !!part?.document_id,
  });
  const document = documentQuery.data;

  const partContent = part?.content;

  const images = partContent?.images ?? {};
  const quizzes = partContent?.quizzes ?? [];
  const sections = partContent?.sections ?? [];
  const keyTerms = partContent?.key_terms ?? [];
  const markdown = partContent?.markdown ?? "";
  const documentParts = document?.parts ?? [];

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
  if (partQuery.isError) {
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

  if (part?.document_id && documentQuery.isError) {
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

  const isOwner = document?.role === "owner";
  const hasHeadings = Boolean(markdown) && headings.length > 0;
  const hasTOC = documentParts.length > 1 || hasHeadings;
  const sourceUrl = document?.source_url;
  const hasSource = sourceUrl && /^https?:\/\//i.test(sourceUrl);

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
      <div className={styles.layout}>
        {showTOC && hasTOC && (
          <aside className={styles.toc} aria-label={t("tocTitle")}>
            <Surface title={t("tocTitle")}>
              <nav className={styles.tocNav}>
                {documentParts.length > 1 && (
                  <>
                    <h3 className={styles.tocSectionTitle}>
                      {t("documentParts")}
                    </h3>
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
                                className={`${styles.tocLink} ${docPart.id === partId ? styles.active : ""}`}
                                aria-current={
                                  docPart.id === partId ? "page" : undefined
                                }
                              >
                                {docPart.title}
                              </Link>
                            ) : (
                              <span className={styles.tocLink}>
                                <span className={styles.tocTitle}>
                                  {docPart.title}
                                </span>
                                <span className={styles.tocStatus}>
                                  {status}
                                </span>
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
                    <h3 className={styles.tocSectionTitle}>
                      {t("currentPartSections")}
                    </h3>
                    <ul className={styles.tocList} role="list">
                      {headings.map((heading) => (
                        <li key={heading.id} className={styles.tocItem}>
                          <a
                            href={`#${encodeURIComponent(heading.id)}`}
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

              {(documentParts.length > 1 || sections.length > 0) && (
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
              )}
            </Surface>
          </aside>
        )}

        <div className={styles.content}>
          {!showTOC && hasTOC && (
            <button
              type="button"
              className={styles.tocReopen}
              onClick={() => {
                setShowTOC(true);
              }}
              aria-label={t("tocTitle")}
            >
              {t("tocTitle")}
            </button>
          )}

          <Surface>
            {partContent?.title && (
              <h1 className={styles.partTitle}>{partContent.title}</h1>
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

            {sections.length > 0 && hasSource && (
              <section
                className={styles.sources}
                aria-labelledby="sources-heading"
              >
                <h2 id="sources-heading" className={styles.sourcesTitle}>
                  {t("sourcesTitle")}
                </h2>
                <ul className={styles.sourcesList} role="list">
                  {sections.map((section) => {
                    const page = section.page;
                    const href =
                      page != null &&
                      /\.pdf(?:[?#]|$)/i.test(sourceUrl) &&
                      !sourceUrl.includes("#")
                        ? `${sourceUrl}#page=${String(page)}`
                        : sourceUrl;
                    return (
                      <li key={section.anchor} className={styles.sourceItem}>
                        <a
                          href={href}
                          target="_blank"
                          rel="noopener noreferrer"
                          className={styles.sourceLink}
                        >
                          {page == null
                            ? section.title
                            : t("sourcePage", { page })}
                        </a>
                      </li>
                    );
                  })}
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
            {document?.status === "generating" && isOwner && (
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
      <main className={styles.contentSkeleton}>
        <Surface>
          <div className={styles.skeletonPartHeader} />
          <div className={styles.skeletonContent} />
          <div className={styles.skeletonContent} />
          <div className={styles.skeletonContent} />
        </Surface>
      </main>
    </div>
  );
}
