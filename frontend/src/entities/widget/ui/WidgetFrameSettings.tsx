"use client";

import { createContext, useContext, type ReactNode } from "react";
import type { WidgetTheme } from "@grasp/primitives/widget-protocol";
import { useResolvedTheme } from "@/shared/lib/use-theme";

const WidgetFrameContext = createContext<{
  productionOrigin: string | null;
  theme: WidgetTheme;
}>({ productionOrigin: null, theme: "light" });

export function WidgetFrameSettings({
  productionOrigin,
  children,
}: {
  productionOrigin: string | null;
  children: ReactNode;
}) {
  const theme = useResolvedTheme();
  return (
    <WidgetFrameContext.Provider value={{ productionOrigin, theme }}>
      {children}
    </WidgetFrameContext.Provider>
  );
}

export function useWidgetFrameSettings() {
  return useContext(WidgetFrameContext);
}
