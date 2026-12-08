"use client";

import { useMemo } from "react";
import { useRouter, useSearchParams } from "@/shared/i18n/navigation-client";
import { useFormatter, useTranslations } from "next-intl";
import { useDebouncedValue } from "@/shared/lib/use-debounced-value";
import { useTopics, usePlan } from "../api";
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
import { ActionLink, WizardColumns } from "@/shared/ui";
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

  const documentError = useApiErrorMessage(error);

  if (guardRedirected) return null;

  if (isLoading || (allowPlanning && topicsQuery.isPending)) {
    return (
      <p className={styles.panel} role="status">
        {tCommon("loading")}
      </p>
    );
  }

  if (topicsQuery.isError || error) {
    return (
      <div className={styles.panel}>
        <p role="alert" className={styles.message}>
          {error ? documentError : topicsError}
        </p>
        {error ? (
          <ActionLink href="/materials" variant="secondary">
            {tCommon("back")}
          </ActionLink>
        ) : (
          <button
            type="button"
            className={styles.toolbarButton}
            onClick={() => {
              void topicsQuery.refetch();
            }}
          >
            {tCommon("retry")}
          </button>
        )}
      </div>
    );
  }

  if (topics.length === 0) {
    return (
      <div className={styles.panel}>
        <p role="status" className={styles.message}>
          {t("emptyBlocked")}
        </p>
        <ActionLink href="/materials" variant="secondary">
          {tCommon("back")}
        </ActionLink>
      </div>
    );
  }

  return (
    <WizardColumns
      summary={
        <TopicSummary
          plan={plan}
          planLoading={planLoading}
          planError={
            hasSelection &&
            isCurrentSelection &&
            !planLoading &&
            planQuery.isError
              ? planError
              : null
          }
          selectedCount={selectedIds.size}
          quotaAvailable={quota?.available}
          quotaReset={
            quotaExhausted && quotaResetDate
              ? tMaterials("quotaPeriodEnd", {
                  date: dateTime(quotaResetDate, {
                    dateStyle: "long",
                    timeZone: "UTC",
                  }),
                })
              : null
          }
          quotaConflict={showQuotaError}
          onRetry={() => {
            void planQuery.refetch();
          }}
          actions={
            <>
              <ActionLink href={backHref} variant="secondary">
                <span aria-hidden="true">←</span> {tCommon("back")}
              </ActionLink>
              <button type="button" onClick={handleNext} disabled={!canProceed}>
                {tCommon("next")} <span aria-hidden="true">→</span>
              </button>
            </>
          }
        />
      }
    >
      <section className={styles.panel} aria-labelledby="topics-tree-heading">
        <div className={styles.toolbar}>
          <h2 id="topics-tree-heading">{t("treeTitle")}</h2>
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
      </section>
    </WizardColumns>
  );
}
