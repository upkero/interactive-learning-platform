"use client";

import { PartView } from "@/features/part-view";
import { ReportButton } from "@/features/widget-report";
import { ShareAction } from "@/features/share";
import { InlineQuiz } from "@/features/quiz";

export function PartPageClient({ partId }: { partId: string }) {
  return (
    <PartView
      partId={partId}
      renderWidgetActions={(widgetId, currentPartId) => (
        <ReportButton widgetId={widgetId} partId={currentPartId} />
      )}
      renderQuiz={(quiz) => (
        <InlineQuiz key={quiz.key} partId={partId} quiz={quiz} />
      )}
      renderShareAction={(documentId) => (
        <ShareAction documentId={documentId} />
      )}
    />
  );
}
