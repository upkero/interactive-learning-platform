"use client";

import { useEffect } from "react";
import { useRouter, useSearchParams } from "@/shared/i18n/navigation-client";
import { useMe } from "@/entities/user";
import { useSession } from "@/shared/api/query-provider";
import { sanitizeNextUrl } from "../model/sanitizeNext";
import { LoginForm } from "./LoginForm";

export function AuthPage({ mode }: { mode: "login" | "register" }) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const next = sanitizeNextUrl(searchParams.get("next"));
  const { ending } = useSession();
  const { isSuccess, isPending, isFetching } = useMe(!ending);
  const authenticated = isSuccess && !isFetching && !ending;

  useEffect(() => {
    if (authenticated) router.replace(next);
  }, [authenticated, next, router]);

  if (isPending || authenticated || ending) return null;
  return <LoginForm mode={mode} />;
}
