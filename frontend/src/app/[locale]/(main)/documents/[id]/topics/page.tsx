import { getTranslations } from "next-intl/server";
import { GenerationWizard } from "@/app/_components/GenerationWizard";
import { TopicsFeature } from "@/features/topics";

export default async function TopicsPage({
  params,
}: {
  params: Promise<{ locale: string; id: string }>;
}) {
  const { id, locale } = await params;
  const t = await getTranslations({ locale, namespace: "topics" });

  return (
    <GenerationWizard locale={locale} current="topics" title={t("title")}>
      <TopicsFeature documentId={id} />
    </GenerationWizard>
  );
}
