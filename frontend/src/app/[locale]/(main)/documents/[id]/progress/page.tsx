import { getTranslations } from "next-intl/server";
import { GenerationWizard } from "@/app/_components/GenerationWizard";
import { ProgressFeature } from "@/features/progress";

export default async function ProgressPage({
  params,
}: {
  params: Promise<{ locale: string; id: string }>;
}) {
  const { id, locale } = await params;
  const t = await getTranslations({ locale, namespace: "progress" });

  return (
    <GenerationWizard locale={locale} current="progress" title={t("title")}>
      <ProgressFeature documentId={id} />
    </GenerationWizard>
  );
}
