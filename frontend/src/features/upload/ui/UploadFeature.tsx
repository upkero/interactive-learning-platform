"use client";

import { useState } from "react";
import { useSearchParams } from "@/shared/i18n/navigation-client";
import { UploadDropzone } from "./UploadDropzone";
import { ParsingCard } from "./ParsingCard";
import type { UploadFileDetails } from "./UploadStage";

export function UploadFeature() {
  const searchParams = useSearchParams();
  const documentId = searchParams.get("document");
  const [submission, setSubmission] = useState<{
    id: string;
    file: UploadFileDetails | null;
  } | null>(null);

  if (documentId) {
    return (
      <ParsingCard
        key={documentId}
        documentId={documentId}
        file={submission?.id === documentId ? submission.file : null}
      />
    );
  }

  return (
    <UploadDropzone
      onCreated={(id, file) => {
        setSubmission({ id, file });
      }}
    />
  );
}
