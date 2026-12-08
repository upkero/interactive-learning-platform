"use client";

import { useCallback, useEffect, useId, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useRouter, useSearchParams } from "@/shared/i18n/navigation-client";
import { useTranslations } from "next-intl";
import { useStartGeneration, usePlan } from "../api";
import { useMe, useUpdatePreferences } from "@/entities/user";
import { getRouteForStep, useDocumentStatusGuard } from "@/entities/document";
import { ApiError, qk, useApiErrorMessage } from "@/shared/api";
import {
  ActionLink,
  PlanPreview,
  WizardColumns,
  WizardSummary,
} from "@/shared/ui";
import type { components } from "@/shared/api/schema";
import styles from "./QuestionsFeature.module.css";

type Answers = components["schemas"]["GenerationAnswersIn"];
type Level = Answers["level"];
type Depth = Answers["depth"];
type Goal = Answers["goal"];
type FormData = Omit<Answers, "level"> & { level: Level | null };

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
  const planUpdating = planQuery.fetchStatus !== "idle";
  const plan = planUpdating ? undefined : planQuery.data;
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
  const documentError = useApiErrorMessage(error);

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
      if (error instanceof ApiError && error.code === "queue_unavailable") {
        await Promise.all([
          queryClient.invalidateQueries({
            queryKey: qk.document(documentId),
            exact: true,
          }),
          queryClient.invalidateQueries({ queryKey: qk.quota, exact: true }),
        ]);
      }
      setSubmitError(error ?? new Error());
      inFlightRef.current = false;
      setIsSubmitting(false);
    }
  };

  if (guardRedirected || planRecoveryStep) return null;

  if (isLoading || planQuery.isLoading || meQuery.isLoading) {
    return (
      <p className={styles.statePanel} role="status">
        {tCommon("loading")}
      </p>
    );
  }

  if (error) {
    return (
      <div className={styles.statePanel}>
        <p role="alert">{documentError}</p>
        <ActionLink href="/materials" variant="secondary">
          {tCommon("back")}
        </ActionLink>
      </div>
    );
  }

  if (selectedTopicIds.length === 0) {
    return (
      <div className={styles.statePanel}>
        <p role="alert">{t("noTopicsSelected")}</p>
        <ActionLink href={topicsHref}>{t("backToTopics")}</ActionLink>
      </div>
    );
  }

  const backHref = `${topicsHref}?${selectionParam}`;
  if (planQuery.isError || meQuery.isError) {
    const failedQuery = planQuery.isError ? planQuery : meQuery;
    return (
      <div className={styles.statePanel}>
        <p role="alert">{planQuery.isError ? planError : preferenceError}</p>
        <div className={styles.stateActions}>
          <ActionLink href={backHref} variant="secondary">
            {tCommon("back")}
          </ActionLink>
          <button
            type="button"
            className={styles.retry}
            disabled={failedQuery.isFetching}
            onClick={() => {
              void failedQuery.refetch();
            }}
          >
            {tCommon("retry")}
          </button>
        </div>
      </div>
    );
  }

  return (
    <WizardColumns
      summary={
        <WizardSummary
          title={t("summaryTitle")}
          metrics={[
            { label: t("costLabel"), value: plan?.cost ?? "—" },
            { label: t("remainingLabel"), value: plan?.available ?? "—" },
          ]}
          actions={
            <>
              <ActionLink
                href={backHref}
                variant="secondary"
                disabled={isSubmitting}
              >
                <span aria-hidden="true">←</span> {tCommon("back")}
              </ActionLink>
              <button
                type="button"
                onClick={() => {
                  void handleSubmit();
                }}
                disabled={!canSubmit}
              >
                {isSubmitting ? tCommon("loading") : t("startButton")}
              </button>
            </>
          }
        >
          {planUpdating && (
            <p className={styles.status} role="status">
              {tCommon("loading")}
            </p>
          )}
          {isOverQuota && (
            <p className={styles.summaryError} role="alert">
              {tErrors("quota_exceeded")}
            </p>
          )}
          {submitError !== null && (
            <p className={styles.summaryError} role="alert">
              {submitErrorMessage}
            </p>
          )}
          <PlanPreview title={t("planPreviewTitle")} parts={plan?.parts} />
        </WizardSummary>
      }
    >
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

      <div className={styles.emailPanel}>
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
          <span>{t("notifyEmailLabel")}</span>
        </label>
        {updatePreferencesMutation.isError && (
          <p id={notifyErrorId} className={styles.emailError} role="alert">
            {notifyError}
          </p>
        )}
      </div>
    </WizardColumns>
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
    <fieldset
      className={styles.radioGroup}
      data-field={name}
      disabled={disabled}
    >
      <legend>{label}</legend>
      <div className={styles.choices}>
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
              className={styles.radio}
            />
            <span>{t(option.labelKey)}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}
