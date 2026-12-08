import { getTranslations } from "next-intl/server";
import { GenerationWizard } from "@/app/_components/GenerationWizard";
import { QuestionsFeature } from "@/features/questions";

export default async function QuestionsPage({
  params,
}: {
  params: Promise<{ locale: string; id: string }>;
}) {
  const { id, locale } = await params;
  const t = await getTranslations({ locale, namespace: "questions" });

  return (
    <GenerationWizard locale={locale} current="questions" title={t("title")}>
      <QuestionsFeature documentId={id} />
    </GenerationWizard>
  );
}
