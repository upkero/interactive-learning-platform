"use client";

import { createNavigation } from "next-intl/navigation";
import { routing } from "./routing";
import { useSearchParams as useNextSearchParams } from "next/navigation";
export {
  usePathname as useLocalizedPathname,
  useRouter as useRootRouter,
} from "next/navigation";

export const { usePathname, useRouter } = createNavigation(routing);
export const useSearchParams = useNextSearchParams;
