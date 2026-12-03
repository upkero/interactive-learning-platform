"use client";

import {
  QueryClient,
  QueryClientProvider,
  QueryCache,
  MutationCache,
} from "@tanstack/react-query";
import {
  createContext,
  type ReactNode,
  useContext,
  useEffect,
  useRef,
  useState,
} from "react";
import {
  useLocalizedPathname,
  useRootRouter,
} from "@/shared/i18n/navigation-client";
import { localeFromPath } from "@/shared/i18n/config";
import { apiClient } from "./client";
import { isApiError, unwrap } from "./errors";

function isAuthPage(pathname: string) {
  return /^(?:\/(?:ru|en))?\/(?:login|register)\/?$/.test(pathname);
}

const SessionContext = createContext<{
  ending: boolean;
  signOut: () => Promise<void>;
} | null>(null);

export function useSession() {
  const session = useContext(SessionContext);
  if (!session) throw new Error("Missing QueryProvider");
  return session;
}

export function QueryProvider({ children }: { children: ReactNode }) {
  const router = useRootRouter();
  const pathname = useLocalizedPathname();
  const [ending, setEnding] = useState(false);
  const leaving = useRef(false);
  const logoutRequest = useRef<Promise<unknown> | null>(null);

  function logout() {
    logoutRequest.current ??= unwrap(apiClient.POST("/api/v1/auth/logout"));
    return logoutRequest.current;
  }

  function goToLogin(next?: string) {
    const locale = localeFromPath(window.location.pathname);
    const search = next ? `?${new URLSearchParams({ next })}` : "";
    queryClient.clear();
    router.replace(`/${locale}/login${search}`);
  }

  function handleUnauthorized(error: unknown) {
    if (!isApiError(error) || error.status !== 401 || leaving.current) return;
    const { pathname, search } = window.location;
    // A 401 from the public auth page's session check is expected.
    if (isAuthPage(pathname)) return;
    leaving.current = true;
    setEnding(true);
    void (async () => {
      try {
        await logout();
      } catch {
        // Redirect even if the expired session could not be cleared remotely.
      }
      await queryClient.cancelQueries();
      goToLogin(pathname + search);
    })();
  }

  const [queryClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 30_000,
            retry: (count, error) =>
              count < 3 &&
              isApiError(error) &&
              (error.status >= 500 || error.code === "network_error"),
          },
        },
        queryCache: new QueryCache({ onError: handleUnauthorized }),
        mutationCache: new MutationCache({ onError: handleUnauthorized }),
      })
  );

  useEffect(() => {
    if (ending && isAuthPage(pathname)) {
      logoutRequest.current = null;
      leaving.current = false;
      setEnding(false);
    }
  }, [ending, pathname]);

  async function signOut() {
    try {
      await logout();
    } finally {
      if (!leaving.current) logoutRequest.current = null;
    }
    if (leaving.current) return;
    leaving.current = true;
    setEnding(true);
    await queryClient.cancelQueries();
    goToLogin();
  }

  return (
    <QueryClientProvider client={queryClient}>
      <SessionContext.Provider value={{ ending, signOut }}>
        {children}
      </SessionContext.Provider>
    </QueryClientProvider>
  );
}
