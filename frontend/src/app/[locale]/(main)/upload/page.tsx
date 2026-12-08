import { Suspense } from "react";
import { getTranslations } from "next-intl/server";
import { UploadFeature } from "@/features/upload";
import { Link } from "@/shared/i18n/navigation";
import styles from "./page.module.css";

export default async function UploadPage({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "upload" });
  const tCommon = await getTranslations({ locale, namespace: "common" });

  return (
    <section className={styles.page} data-upload-page>
      <Link href="/materials" className={styles.back}>
        <span aria-hidden="true">←</span> {tCommon("back")}
      </Link>
      <h1 className={styles.title}>{t("title")}</h1>
      <Suspense fallback={<p role="status">{tCommon("loading")}</p>}>
        <UploadFeature />
      </Suspense>
    </section>
  );
}
