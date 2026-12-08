import type { ReactNode } from "react";
import { AppShell } from "@/app/_components/AppShell";

export default function MaterialsLayout({
  children,
  params,
}: {
  children: ReactNode;
  params: Promise<{ locale: string }>;
}) {
  return (
    <AppShell params={params} variant="library">
      {children}
    </AppShell>
  );
}
