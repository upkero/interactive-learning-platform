"use client";

import { useCallback, useMemo } from "react";
import { useRouter, useSearchParams } from "@/shared/i18n/navigation-client";
import { useFormatter, useTranslations } from "next-intl";
import { useDebouncedValue } from "@/shared/lib/use-debounced-value";
import { useTopics, usePlan } from "@/features/topics/api";
import { useDocumentStatusGuard } from "@/entities/document";
import { useQuota } from "@/entities/user";
import { useApiErrorMessage } from "@/shared/api";
import {
  collectLeafTopicIds,
  findTopicById,
  getTopicSelectionState,
  toggleTopicSelection,
} from "../model/tree";
import { TopicTree } from "./TopicTree";
import { TopicSummary } from "./TopicSummary";
import { ActionLink, PageShell, Surface } from "@/shared/ui";
import styles from "./TopicsFeature.module.css";

function getSelectedLeafIds(param: string | null, leafIds: Set<string>) {
  return new Set(param?.split(",").filter((id) => leafIds.has(id)));
}

function getSelectionKey(selectedIds: Set<string>) {
  return [...selectedIds].sort().join(",");
}

export function TopicsFeature({ documentId }: { documentId: string }) {
  const t = useTranslations("topics");
  const tCommon = useTranslations("common");
  const tErrors = useTranslations("errors");
  const tMaterials = useTranslations("materials");
  const { dateTime } = useFormatter();

  const router = useRouter();
  const searchParams = useSearchParams();

  const selectedTopicParam = searchParams.get("topics");
  const {
    status,
    isLoading,
    error,
    hasRedirected: guardRedirected,
  } = useDocumentStatusGuard({
    documentId,
    currentStep: "topics",
  });

  const allowPlanning = !isLoading && !error && !guardRedirected;
  const topicsQuery = useTopics(allowPlanning ? documentId : null);
  const { data: quota } = useQuota();
  const topicsError = useApiErrorMessage(topicsQuery.error);
  const topics = useMemo(() => topicsQuery.data ?? [], [topicsQuery.data]);
  const leafIds = useMemo(() => collectLeafTopicIds(topics), [topics]);
  const selectedIds = useMemo(
    () => getSelectedLeafIds(selectedTopicParam, leafIds),
    [leafIds, selectedTopicParam]
  );
  const selectionKey = useMemo(
    () => getSelectionKey(selectedIds),
    [selectedIds]
  );
  const debouncedKey = useDebouncedValue(selectionKey, 300);
  const planTopicIds = useMemo(
    () => (debouncedKey ? debouncedKey.split(",") : null),
    [debouncedKey]
  );
  const planQuery = usePlan(allowPlanning ? documentId : null, planTopicIds);
  const planError = useApiErrorMessage(planQuery.error);

  const isCurrentSelection = selectionKey === debouncedKey;
  const hasSelection = selectedIds.size > 0;
  const planLoading =
    hasSelection &&
    (!isCurrentSelection ||
      planQuery.isPending ||
      planQuery.fetchStatus !== "idle");
  const plan =
    hasSelection && isCurrentSelection && planQuery.isSuccess && !planLoading
      ? planQuery.data
      : undefined;
  const canProceed = !!plan && plan.cost <= plan.available;
  const quotaExhausted = (plan?.available ?? quota?.available) === 0;
  const quotaResetDate = quota ? new Date(quota.period_end) : null;

  const backHref =
    status === "failed" ? "/upload" : `/upload?document=${documentId}`;
  const showQuotaError = searchParams.get("error") === "quota_exceeded";

  const updateSelection = (next: Set<string>) => {
    const currentUrl = new URL(window.location.href);
    if (next.size) currentUrl.searchParams.set("topics", getSelectionKey(next));
    else currentUrl.searchParams.delete("topics");
    currentUrl.searchParams.delete("error");
    window.history.replaceState(null, "", currentUrl);
  };

  // Next.js can render the updated search params after the native URL changes.
  const getCurrentSelection = () =>
    getSelectedLeafIds(
      new URLSearchParams(window.location.search).get("topics"),
      leafIds
    );

  const handleNext = () => {
    if (!canProceed) return;
    if (getSelectionKey(getCurrentSelection()) !== selectionKey) return;
    router.push(
      `/documents/${documentId}/questions?topics=${encodeURIComponent(selectionKey)}`
    );
  };

  const handleTopicToggle = (id: string) => {
    const topic = findTopicById(topics, id);
    if (!topic) return;
    const currentSelection = getCurrentSelection();
    const checked =
      getTopicSelectionState(topic, currentSelection) !== "checked";
    updateSelection(toggleTopicSelection(currentSelection, topic, checked));
  };

  const handleRetryTopics = useCallback(() => {
    void topicsQuery.refetch();
  }, [topicsQuery]);

  if (guardRedirected) return null;

  if (isLoading || (allowPlanning && topicsQuery.isPending)) {
    return (
      <PageShell title={t("title")}>
        <TopicsSkeleton tCommon={tCommon} />
      </PageShell>
    );
  }

  // Error state for topics
  if (topicsQuery.isError) {
    return (
      <PageShell title={t("title")}>
        <Surface>
          <div className={styles.errorState} role="alert">
            <p className={styles.errorMessage}>{topicsError}</p>
            <button
              type="button"
              className={styles.retryButton}
              onClick={handleRetryTopics}
            >
              {tCommon("retry")}
            </button>
          </div>
        </Surface>
      </PageShell>
    );
  }

  // Error state for guard
  if (error) {
    return (
      <PageShell title={t("title")}>
        <Surface>
          <div className={styles.errorState} role="alert">
            <p className={styles.errorMessage}>
              {tErrors("document_not_found")}
            </p>
            <ActionLink
              href="/materials"
              variant="secondary"
              className={styles.retryButton}
            >
              {tCommon("back")}
            </ActionLink>
          </div>
        </Surface>
      </PageShell>
    );
  }

  // Empty topics - block proceeding to questions
  if (topics.length === 0) {
    return (
      <PageShell title={t("title")}>
        <Surface title={t("planPreviewTitle")}>
          <div className={styles.errorState} role="alert">
            <p className={styles.errorMessage}>{t("emptyBlocked")}</p>
          </div>
        </Surface>
        <div className={styles.actions}>
          <ActionLink href="/materials" variant="secondary">
            {tCommon("back")}
          </ActionLink>
        </div>
      </PageShell>
    );
  }

  return (
    <PageShell
      title={t("title")}
      actions={
        <>
          <ActionLink href={backHref} variant="secondary">
            {tCommon("back")}
          </ActionLink>
          <button
            type="button"
            className={styles.proceedButton}
            onClick={handleNext}
            disabled={!canProceed}
          >
            {tCommon("next")}
          </button>
        </>
      }
    >
      <div className={styles.selectionLayout}>
        <Surface title={t("planPreviewTitle")}>
          <div className={styles.toolbar}>
            <div className={styles.toolbarActions}>
              <button
                type="button"
                className={styles.toolbarButton}
                onClick={() => {
                  updateSelection(leafIds);
                }}
                disabled={selectedIds.size === leafIds.size}
              >
                {t("selectAll")}
              </button>
              <button
                type="button"
                className={styles.toolbarButton}
                onClick={() => {
                  updateSelection(new Set());
                }}
                disabled={!hasSelection}
              >
                {t("deselectAll")}
              </button>
            </div>
          </div>

          <TopicTree
            topics={topics}
            selectedIds={selectedIds}
            onToggle={handleTopicToggle}
          />
        </Surface>

        <TopicSummary
          plan={plan ?? null}
          planLoading={planLoading}
          planError={
            hasSelection && isCurrentSelection && planQuery.isError
              ? planError
              : null
          }
          selectedCount={selectedIds.size}
          onRetry={() => {
            void planQuery.refetch();
          }}
        />
      </div>

      {quotaExhausted && (
        <div className={styles.quotaErrorBanner} role="status">
          {tMaterials("quotaExhausted")}
          {quotaResetDate && (
            <p>
              {tMaterials("quotaPeriodEnd", {
                date: dateTime(quotaResetDate, {
                  dateStyle: "long",
                  timeZone: "UTC",
                }),
              })}
            </p>
          )}
        </div>
      )}

      {showQuotaError && (
        <div className={styles.quotaErrorBanner} role="alert">
          {tErrors("quota_exceeded")}
        </div>
      )}
    </PageShell>
  );
}

function TopicsSkeleton({
  tCommon,
}: {
  tCommon: ReturnType<typeof import("next-intl").useTranslations>;
}) {
  return (
    <div
      className={styles.skeleton}
      role="status"
      aria-label={tCommon("loading")}
    >
      <Surface>
        <div className={styles.skeletonToolbar}>
          <div className={styles.skeletonButton} />
          <div className={styles.skeletonButton} />
        </div>
        <div className={styles.skeletonTree}>
          {Array.from({ length: 5 }).map((_, i) => (
            <div key={i} className={styles.skeletonItem}>
              <div className={styles.skeletonCheckbox} />
              <div className={styles.skeletonTitle} style={{ width: "60%" }} />
              <div className={styles.skeletonCost} />
            </div>
          ))}
        </div>
      </Surface>
      <div className={styles.skeletonSummary}>
        <Surface>
          <div className={styles.skeletonRow}>
            <div className={styles.skeletonLabel} />
            <div className={styles.skeletonValue} />
          </div>
          <div className={styles.skeletonRow}>
            <div className={styles.skeletonLabel} />
            <div className={styles.skeletonValue} />
          </div>
          <div className={styles.skeletonRow}>
            <div className={styles.skeletonLabel} />
            <div className={styles.skeletonValue} />
          </div>
        </Surface>
      </div>
    </div>
  );
}
