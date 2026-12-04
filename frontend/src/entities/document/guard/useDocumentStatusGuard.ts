"use client";

import { useCallback, useEffect, useRef } from "react";
import { useRouter } from "@/shared/i18n/navigation-client";
import { getFirstPublishedPart, useDocument } from "../model/useDocument";
import type { MaterialStatus } from "./types";
import {
  getRedirectForStatus,
  getRouteForStep,
  type WizardStep,
} from "./types";

interface UseDocumentStatusGuardOptions {
  documentId: string;
  /** The wizard step this screen corresponds to */
  currentStep: WizardStep;
  /** Callback when redirect is triggered (optional, for analytics etc.) */
  onRedirect?: (fromStep: WizardStep, toStep: WizardStep) => void;
  /** If true, redirect will use router.replace instead of router.push */
  useReplace?: boolean;
  suspendRedirect?: boolean;
}

interface UseDocumentStatusGuardResult {
  /** Current material status (null while loading) */
  status: MaterialStatus | null;
  /** True while document is loading */
  isLoading: boolean;
  /** Error if document failed to load */
  error: Error | null;
  /** True if a redirect has been triggered */
  hasRedirected: boolean;
}

/**
 * Centralized document status guard for wizard screens.
 *
 * This hook:
 * - Fetches the document status
 * - Checks if the current wizard step is allowed for the document's status
 * - Automatically redirects to the correct step if not allowed
 * - Shows loading state while checking
 * - Prevents content flashing during redirect
 *
 * Usage:
 *   const { status, isLoading, hasRedirected } = useDocumentStatusGuard({
 *     documentId,
 *     currentStep: 'topics',
 *   });
 *
 *   if (isLoading) return <Skeleton />;
 *   if (hasRedirected) return null; // Redirect in progress
 *   // Render your feature
 */
export function useDocumentStatusGuard({
  documentId,
  currentStep,
  onRedirect,
  useReplace = true,
  suspendRedirect = false,
}: UseDocumentStatusGuardOptions): UseDocumentStatusGuardResult {
  const router = useRouter();

  const {
    data: document,
    isLoading,
    isFetching,
    error,
  } = useDocument(documentId);

  const status = document?.status ?? null;
  const isFailedParse = status === "failed" && !!document?.error_code;
  const isGenerationStep =
    currentStep === "topics" || currentStep === "questions";
  const isSharedGenerationStep =
    document?.role === "shared" && isGenerationStep;
  const redirectStep = (() => {
    if (status === null || suspendRedirect) return null;
    if (isFailedParse) return currentStep === "upload" ? null : "upload";
    if (isSharedGenerationStep) return "progress";
    return getRedirectForStatus(status, currentStep);
  })();
  const redirectRef = useRef<string | null>(null);

  // Check if redirect is needed and perform it
  useEffect(() => {
    if (isFetching || error || !document) return;

    if (redirectStep) {
      const partId =
        redirectStep === "document"
          ? getFirstPublishedPart(document.parts)?.id
          : undefined;
      const targetRoute =
        (redirectStep === "document" && !partId) ||
        (isSharedGenerationStep && status === "parsed")
          ? "/materials"
          : getRouteForStep(redirectStep, documentId, partId);

      if (redirectRef.current === targetRoute) return;
      redirectRef.current = targetRoute;
      onRedirect?.(currentStep, redirectStep);
      if (useReplace) {
        router.replace(targetRoute);
      } else {
        router.push(targetRoute);
      }
    } else {
      redirectRef.current = null;
    }
  }, [
    document,
    redirectStep,
    isSharedGenerationStep,
    status,
    isFetching,
    error,
    currentStep,
    documentId,
    router,
    onRedirect,
    useReplace,
  ]);

  return {
    status,
    isLoading: isLoading || (isFetching && redirectStep !== null),
    error,
    hasRedirected: !isFetching && !error && redirectStep !== null,
  };
}

/**
 * Hook for screens that need to handle document not found / access denied.
 * Returns a redirect function to materials page.
 */
export function useDocumentErrorRedirect() {
  const router = useRouter();

  const redirectToMaterials = useCallback(() => {
    router.push("/materials");
  }, [router]);

  return { redirectToMaterials };
}
