"use client";

import { useCallback, useEffect, useId, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useRouter, useSearchParams } from "@/shared/i18n/navigation-client";
import { useTranslations } from "next-intl";
import { useStartGeneration, usePlan } from "@/features/questions/api";
import { useMe, useUpdatePreferences } from "@/entities/user";
import { getRouteForStep, useDocumentStatusGuard } from "@/entities/document";
import { ApiError, qk, useApiErrorMessage } from "@/shared/api";
import { ActionLink, PageShell, Surface } from "@/shared/ui";
import styles from "./QuestionsFeature.module.css";

type Level = "novice" | "intermediate" | "advanced";
type Depth = "overview" | "standard" | "deep";
type Goal = "refresh" | "exam" | "understand";

interface FormData {
  level: Level | null;
  depth: Depth;
  goal: Goal;
}

const LEVELS: { value: Level; labelKey: string }[] = [
  { value: "novice", labelKey: "levelNovice" },
  { value: "intermediate", labelKey: "levelIntermediate" },
  { value: "advanced", labelKey: "levelAdvanced" },
];

const DEPTHS: { value: Depth; labelKey: string }[] = [
  { value: "overview", labelKey: "depthOverview" },
  { value: "standard", labelKey: "depthStandard" },
  { value: "deep", labelKey: "depthDeep" },
];

const GOALS: { value: Goal; labelKey: string }[] = [
  { value: "refresh", labelKey: "goalRefresh" },
  { value: "exam", labelKey: "goalExam" },
  { value: "understand", labelKey: "goalUnderstand" },
];

function getDocumentRecoveryStep(error: unknown): "upload" | "progress" | null {
  if (
    !(error instanceof ApiError) ||
    error.status !== 409 ||
    error.code !== "document_not_ready"
  )
    return null;

  switch (error.details?.status) {
    case "uploaded":
    case "parsing":
    case "failed":
      return "upload";
    case "generating":
      return "progress";
    default:
      return null;
  }
}

export function QuestionsFeature({ documentId }: { documentId: string }) {
  const t = useTranslations("questions");
  const tTopics = useTranslations("topics");
  const tCommon = useTranslations("common");
  const tErrors = useTranslations("errors");

  const router = useRouter();
  const queryClient = useQueryClient();
  const searchParams = useSearchParams();

  // Get user preferences for initial form values
  const meQuery = useMe();
  const updatePreferencesMutation = useUpdatePreferences();

  const selectedTopicIds = [
    ...new Set(searchParams.get("topics")?.split(",").filter(Boolean)),
  ].sort();
  const topicsHref = `/documents/${documentId}/topics`;
  const selectionParam = `topics=${encodeURIComponent(selectedTopicIds.join(","))}`;
  const planQuery = usePlan(documentId, selectedTopicIds);
  const generateMutation = useStartGeneration();

  const [isSubmitting, setIsSubmitting] = useState(false);

  // Centralized status guard - questions step allows 'parsed' status
  const {
    isLoading,
    error,
    hasRedirected: guardRedirected,
  } = useDocumentStatusGuard({
    documentId,
    currentStep: "questions",
    suspendRedirect: isSubmitting,
  });

  const recoverDocument = useCallback(
    (step: "upload" | "progress") => {
      // Refresh the snapshot on the destination without redirecting the current screen twice.
      void queryClient.invalidateQueries({
        queryKey: qk.document(documentId),
        exact: true,
        refetchType: "none",
      });
      router.replace(getRouteForStep(step, documentId));
    },
    [documentId, queryClient, router]
  );
  const planRecoveryStep =
    !isSubmitting &&
    !isLoading &&
    !error &&
    !guardRedirected &&
    planQuery.fetchStatus === "idle"
      ? getDocumentRecoveryStep(planQuery.error)
      : null;

  useEffect(() => {
    if (planRecoveryStep) recoverDocument(planRecoveryStep);
  }, [planRecoveryStep, recoverDocument]);

  const [formOverrides, setFormOverrides] = useState<Partial<FormData>>({});
  const savedAnswers = meQuery.data?.last_answers;
  const formData: FormData = {
    level: savedAnswers?.level ?? null,
    depth: savedAnswers?.depth ?? "standard",
    goal: savedAnswers?.goal ?? "exam",
    ...formOverrides,
  };

  const [submitError, setSubmitError] = useState<unknown>(null);
  const notifyErrorId = useId();
  const inFlightRef = useRef(false);
  const plan = planQuery.data;
  const isOverQuota = !!plan && plan.cost > plan.available;
  const canSubmit =
    !isSubmitting &&
    !updatePreferencesMutation.isPending &&
    formData.level !== null &&
    planQuery.isSuccess &&
    planQuery.fetchStatus === "idle" &&
    !isOverQuota;
  const planError = useApiErrorMessage(planQuery.error);
  const submitErrorMessage = useApiErrorMessage(submitError);
  const notifyError = useApiErrorMessage(updatePreferencesMutation.error);
  const preferenceError = useApiErrorMessage(meQuery.error);

  const handleChange = <K extends keyof FormData>(
    field: K,
    value: FormData[K]
  ) => {
    setFormOverrides((previous) => ({ ...previous, [field]: value }));
    setSubmitError(null);
  };

  const handleSubmit = async () => {
    if (
      !canSubmit ||
      formData.level === null ||
      inFlightRef.current ||
      selectedTopicIds.length === 0
    )
      return;
    inFlightRef.current = true;
    setIsSubmitting(true);
    setSubmitError(null);

    const { level, depth, goal } = formData;
    const answers = { level, depth, goal };
    try {
      await generateMutation.mutateAsync({
        documentId,
        topicIds: selectedTopicIds,
        answers,
      });
      router.replace(`/documents/${documentId}/progress?${selectionParam}`);
    } catch (error) {
      if (error instanceof ApiError && error.code === "quota_exceeded") {
        router.replace(`${topicsHref}?error=quota_exceeded&${selectionParam}`);
        return;
      }
      const step = getDocumentRecoveryStep(error);
      if (step) {
        recoverDocument(step);
        return;
      }
      setSubmitError(error ?? new Error());
      inFlightRef.current = false;
      setIsSubmitting(false);
    }
  };

  if (guardRedirected || planRecoveryStep) return null;

  // Loading state
  if (isLoading) {
    return (
      <PageShell title={t("title")}>
        <QuestionsSkeleton tCommon={tCommon} />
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
              className={styles.actionButton}
            >
              {tCommon("back")}
            </ActionLink>
          </div>
        </Surface>
      </PageShell>
    );
  }

  // If no topics selected, show warning and redirect option
  if (selectedTopicIds.length === 0) {
    return (
      <PageShell title={t("title")}>
        <Surface>
          <div className={styles.emptyState} role="alert">
            <p className={styles.emptyMessage}>{t("noTopicsSelected")}</p>
            <ActionLink href={topicsHref} variant="primary">
              {t("backToTopics")}
            </ActionLink>
          </div>
        </Surface>
      </PageShell>
    );
  }

  if (planQuery.isLoading || meQuery.isLoading) {
    return (
      <PageShell title={t("title")}>
        <QuestionsSkeleton tCommon={tCommon} />
      </PageShell>
    );
  }

  if (planQuery.isError || meQuery.isError) {
    const failedQuery = planQuery.isError ? planQuery : meQuery;
    return (
      <PageShell title={t("title")}>
        <Surface>
          <div className={styles.errorState} role="alert">
            <p className={styles.errorMessage}>
              {planQuery.isError ? planError : preferenceError}
            </p>
            <button
              type="button"
              className={styles.retryButton}
              onClick={() => {
                void failedQuery.refetch();
              }}
            >
              {tCommon("retry")}
            </button>
            <ActionLink
              href={`${topicsHref}?${selectionParam}`}
              variant="secondary"
            >
              {tCommon("back")}
            </ActionLink>
          </div>
        </Surface>
      </PageShell>
    );
  }

  return (
    <PageShell title={t("title")}>
      <Surface title={t("levelLabel")}>
        <RadioGroup
          name="level"
          label={t("levelLabel")}
          required
          options={LEVELS}
          value={formData.level}
          onChange={(v) => {
            handleChange("level", v);
          }}
          disabled={isSubmitting}
        />
      </Surface>

      <Surface title={t("depthLabel")}>
        <RadioGroup
          name="depth"
          label={t("depthLabel")}
          options={DEPTHS}
          value={formData.depth}
          onChange={(v) => {
            handleChange("depth", v);
          }}
          disabled={isSubmitting}
        />
      </Surface>

      <Surface title={t("goalLabel")}>
        <RadioGroup
          name="goal"
          label={t("goalLabel")}
          options={GOALS}
          value={formData.goal}
          onChange={(v) => {
            handleChange("goal", v);
          }}
          disabled={isSubmitting}
        />
      </Surface>

      <Surface title={t("notifyEmailLabel")}>
        <label className={styles.checkboxLabel}>
          <input
            type="checkbox"
            checked={
              (updatePreferencesMutation.isPending
                ? updatePreferencesMutation.variables.notify_email
                : meQuery.data?.notify_email) ?? false
            }
            onChange={(e) => {
              if (updatePreferencesMutation.isPending) return;
              setSubmitError(null);
              updatePreferencesMutation.mutate({
                notify_email: e.target.checked,
              });
            }}
            disabled={isSubmitting}
            aria-disabled={updatePreferencesMutation.isPending || undefined}
            aria-invalid={updatePreferencesMutation.isError}
            aria-describedby={
              updatePreferencesMutation.isError ? notifyErrorId : undefined
            }
            className={styles.checkbox}
          />
          <span className={styles.checkboxText}>{t("notifyEmailLabel")}</span>
        </label>
        {updatePreferencesMutation.isError && (
          <p id={notifyErrorId} className={styles.submitError} role="alert">
            {notifyError}
          </p>
        )}
      </Surface>

      {/* Plan summary from server */}
      {plan && (
        <div className={styles.quotaSummary}>
          <Surface>
            <div className={styles.quotaRow}>
              <span className={styles.quotaLabel}>{t("costLabel")}</span>
              <span
                className={`${styles.quotaValue} ${styles.cost} ${isOverQuota ? styles.overQuota : ""}`}
              >
                {plan.cost}
              </span>
            </div>
            <div className={styles.quotaRow}>
              <span className={styles.quotaLabel}>{t("remainingLabel")}</span>
              <span
                className={`${styles.quotaValue} ${isOverQuota ? styles.overQuota : ""}`}
              >
                {plan.available}
              </span>
            </div>
            {isOverQuota && (
              <div className={styles.quotaWarning} role="alert">
                {tErrors("quota_exceeded")}
              </div>
            )}
            {/* Plan parts preview */}
            {plan.parts.length > 0 && (
              <div className={styles.planPartsPreview}>
                <div className={styles.planPartsTitle}>
                  {tTopics("planPreviewTitle")}
                </div>
                <ul className={styles.planPartsList}>
                  {plan.parts.map((part) => (
                    <li key={part.index} className={styles.planPartItem}>
                      <span className={styles.planPartIndex}>
                        #{part.index}
                      </span>
                      <span className={styles.planPartTitle}>{part.title}</span>
                      <span className={styles.planPartTokens}>
                        {tTopics("partTokens", { tokens: part.tokens })}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </Surface>
        </div>
      )}

      {submitError !== null && (
        <div className={styles.errorSurface} role="alert">
          <Surface>
            <p className={styles.submitError}>{submitErrorMessage}</p>
          </Surface>
        </div>
      )}

      <div className={styles.pageActions}>
        <ActionLink
          href={`${topicsHref}?${selectionParam}`}
          variant="secondary"
          disabled={isSubmitting}
        >
          {tCommon("back")}
        </ActionLink>
        <button
          type="button"
          className={`${styles.startButton} ${isSubmitting ? styles.submitting : ""} ${!canSubmit ? styles.disabled : ""}`}
          onClick={() => {
            void handleSubmit();
          }}
          disabled={!canSubmit || isSubmitting}
          aria-disabled={!canSubmit || isSubmitting}
        >
          {isSubmitting ? tCommon("loading") : t("startButton")}
        </button>
      </div>
    </PageShell>
  );
}

interface RadioGroupProps<T extends string> {
  name: string;
  label: string;
  options: { value: T; labelKey: string }[];
  value: T | null;
  onChange: (value: T) => void;
  disabled?: boolean;
  required?: boolean;
}

function RadioGroup<T extends string>({
  name,
  label,
  options,
  value,
  onChange,
  disabled,
  required,
}: RadioGroupProps<T>) {
  const t = useTranslations("questions");

  return (
    <fieldset className={styles.radioGroup} disabled={disabled}>
      <legend className="sr-only">{label}</legend>
      {options.map((option) => (
        <label key={option.value} className={styles.radioLabel}>
          <input
            type="radio"
            name={name}
            value={option.value}
            checked={value === option.value}
            required={required}
            onChange={() => {
              onChange(option.value);
            }}
            disabled={disabled}
            className={styles.radio}
          />
          <span className={styles.radioText}>{t(option.labelKey)}</span>
        </label>
      ))}
    </fieldset>
  );
}

function QuestionsSkeleton({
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
        <div className={styles.skeletonRadioGroup}>
          {Array.from({ length: 3 }).map((_, i) => (
            <div key={i} className={styles.skeletonRadio} />
          ))}
        </div>
      </Surface>
      <Surface>
        <div className={styles.skeletonRadioGroup}>
          {Array.from({ length: 3 }).map((_, i) => (
            <div key={i} className={styles.skeletonRadio} />
          ))}
        </div>
      </Surface>
      <Surface>
        <div className={styles.skeletonRadioGroup}>
          {Array.from({ length: 3 }).map((_, i) => (
            <div key={i} className={styles.skeletonRadio} />
          ))}
        </div>
      </Surface>
      <Surface>
        <div className={styles.skeletonCheckbox} />
      </Surface>
    </div>
  );
}
