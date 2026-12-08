import type { ReactNode } from "react";
import { AppShell } from "@/app/_components/AppShell";

export default function DocumentsLayout({
  children,
  params,
}: {
  children: ReactNode;
  params: Promise<{ locale: string }>;
}) {
  return (
    <AppShell params={params} variant="study">
      {children}
    </AppShell>
  );
}
