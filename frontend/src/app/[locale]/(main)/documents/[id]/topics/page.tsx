import { getTranslations } from "next-intl/server";
import { PageShell } from "@/shared/ui";

export default async function TopicsPage({
  params,
}: {
  params: Promise<{ locale: string; id: string }>;
}) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "topics" });

  return <PageShell title={t("title")} />;
}
