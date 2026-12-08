import { getTranslations } from "next-intl/server";
import { MaterialsHero } from "@/features/materials";
import { Link } from "@/shared/i18n/navigation";
import { MaterialsPageClient } from "./MaterialsPageClient";
import styles from "./page.module.css";

export default async function MaterialsPage({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "materials" });

  return (
    <section className={styles.page} data-materials-page>
      <section className={styles.hero} aria-labelledby="materials-title">
        <MaterialsHero />
        <div className={styles.copy}>
          <div className={styles.eyebrow}>{t("library")}</div>
          <h1 id="materials-title">{t("title")}</h1>
          <p>{t("subtitle")}</p>
          <Link className={styles.upload} href="/upload">
            <span aria-hidden="true">＋</span> {t("uploadButton")}
          </Link>
        </div>
      </section>
      <MaterialsPageClient />
    </section>
  );
}
