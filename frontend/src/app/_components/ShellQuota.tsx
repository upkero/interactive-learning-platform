"use client";

import { QuotaBadge } from "@/features/materials";
import { usePathname } from "@/shared/i18n/navigation-client";
import styles from "./AppShell.module.css";

export function ShellQuota() {
  const pathname = usePathname();
  return pathname === "/materials" ? null : (
    <div className={styles.shellQuota}>
      <QuotaBadge />
    </div>
  );
}
