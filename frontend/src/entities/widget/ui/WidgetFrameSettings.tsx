"use client";

import {
  createContext,
  useContext,
  useSyncExternalStore,
  type ReactNode,
} from "react";
import type { WidgetTheme } from "@grasp/primitives/widget-protocol";

const WidgetFrameContext = createContext<{
  productionOrigin: string | null;
  theme: WidgetTheme;
}>({ productionOrigin: null, theme: "light" });

function subscribeTheme(notify: () => void) {
  const observer = new MutationObserver(notify);
  observer.observe(document.documentElement, {
    attributes: true,
    attributeFilter: ["data-theme"],
  });
  return () => {
    observer.disconnect();
  };
}

function getTheme(): WidgetTheme {
  return document.documentElement.dataset.theme === "dark" ? "dark" : "light";
}

function getServerTheme(): WidgetTheme {
  return "light";
}

export function WidgetFrameSettings({
  productionOrigin,
  children,
}: {
  productionOrigin: string | null;
  children: ReactNode;
}) {
  const theme = useSyncExternalStore(subscribeTheme, getTheme, getServerTheme);
  return (
    <WidgetFrameContext.Provider value={{ productionOrigin, theme }}>
      {children}
    </WidgetFrameContext.Provider>
  );
}

export function useWidgetFrameSettings() {
  return useContext(WidgetFrameContext);
}
