export const dynamic = "force-dynamic";

import { getTranslations } from "next-intl/server";
import { Link } from "@/shared/i18n/navigation";

export default async function NotFound() {
  const t = await getTranslations("common");

  return (
    <div style={{ padding: "2rem", textAlign: "center" }}>
      <h1 style={{ fontSize: "2rem", marginBottom: "1rem" }}>
        {t("notFound")}
      </h1>
      <p style={{ marginBottom: "2rem" }}>{t("notFoundDescription")}</p>
      <Link
        href="/materials"
        style={{
          display: "inline-block",
          padding: "0.5rem 1rem",
          backgroundColor: "#0066cc",
          color: "white",
          borderRadius: "4px",
          textDecoration: "none",
        }}
      >
        {t("goToMaterials")}
      </Link>
    </div>
  );
}
