import { connection } from "next/server";
import {
  getWidgetProductionOrigin,
  WidgetFrameSettings,
} from "@/entities/widget";
import { PartPageClient } from "./PartPageClient";

export default async function PartPage({
  params,
}: {
  params: Promise<{ locale: string; id: string }>;
}) {
  const { id } = await params;
  await connection();
  const productionOrigin = getWidgetProductionOrigin(
    process.env.WIDGET_ROLLOUT_FORMAT,
    process.env.WIDGET_HOST_ORIGIN
  );
  return (
    <WidgetFrameSettings productionOrigin={productionOrigin}>
      <PartPageClient partId={id} />
    </WidgetFrameSettings>
  );
}
