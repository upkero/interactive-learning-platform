import { getTranslations } from "next-intl/server";
import { ActionLink, PageShell } from "@/shared/ui";
import { MaterialsPageClient } from "./MaterialsPageClient";

export default async function MaterialsPage({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "materials" });

  return (
    <PageShell
      title={t("title")}
      actions={<ActionLink href="/upload">{t("uploadButton")}</ActionLink>}
    >
      <MaterialsPageClient />
    </PageShell>
  );
}
