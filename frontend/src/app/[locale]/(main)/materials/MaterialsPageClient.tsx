"use client";

import { MaterialsContent } from "@/features/materials";
import { ShareAction } from "@/features/share";

export function MaterialsPageClient() {
  return (
    <MaterialsContent
      renderShareAction={(documentId, className, title) => (
        <ShareAction
          documentId={documentId}
          className={className}
          documentTitle={title}
        />
      )}
    />
  );
}
