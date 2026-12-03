import { getTranslations } from "next-intl/server";
import { PageShell } from "@/shared/ui";

export default async function QuestionsPage({
  params,
}: {
  params: Promise<{ locale: string; id: string }>;
}) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "questions" });

  return <PageShell title={t("title")} />;
}
