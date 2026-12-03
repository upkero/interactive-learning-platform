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
  useTransition,
} from "react";
import {
  useLocalizedPathname,
  useRootRouter,
} from "@/shared/i18n/navigation-client";
import { isAuthPage, loginPath } from "@/shared/i18n/auth-navigation";
import { apiClient } from "./client";
import { ApiError, isApiError, unwrap } from "./errors";

const LOGOUT_TIMEOUT_MS = 4_000;

async function requestLogout() {
  const controller = new AbortController();
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    await Promise.race([
      unwrap(
        apiClient.POST("/api/v1/auth/logout", { signal: controller.signal })
      ),
      new Promise<never>((_, reject) => {
        timer = setTimeout(() => {
          reject(new ApiError(0, "network_error", "Logout timed out"));
          controller.abort();
        }, LOGOUT_TIMEOUT_MS);
      }),
    ]);
  } finally {
    clearTimeout(timer);
  }
}

const LocaleTransitionContext = createContext<{
  pending: boolean;
  changeLocale: (target: string, navigate: () => void) => void;
} | null>(null);

export function useLocaleTransition() {
  const transition = useContext(LocaleTransitionContext);
  if (!transition) throw new Error("Missing QueryProvider");
  return transition;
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
  const [localePending, startLocaleTransition] = useTransition();
  const localeNavigation = useRef<{
    from: string;
    to: string;
    expiresAt: number;
  } | null>(null);
  const [ending, setEnding] = useState(false);
  const leaving = useRef(false);
  const logoutRequest = useRef<Promise<void> | null>(null);

  function logout() {
    logoutRequest.current ??= requestLogout();
    return logoutRequest.current;
  }

  function goToLogin(next?: string) {
    queryClient.clear();
    router.replace(loginPath(window.location.pathname, next));
  }

  function handleUnauthorized(error: unknown) {
    if (!isApiError(error) || error.status !== 401 || leaving.current) return;
    const { pathname, search, hash } = window.location;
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
      goToLogin(pathname + search + hash);
    })();
  }

  const [queryClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 30_000,
            // A locale change remounts observers; cached data is shared.
            refetchOnMount: (query) => {
              const navigation = localeNavigation.current;
              if (navigation && performance.now() < navigation.expiresAt) {
                const current = window.location.pathname;
                if (current === navigation.from || current === navigation.to)
                  return false;
              }
              return query.meta?.refreshOnMount === true ? "always" : true;
            },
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

  useEffect(() => {
    const navigation = localeNavigation.current;
    if (navigation && pathname !== navigation.from) {
      // Keep the marker through the destination's observer subscriptions.
      const clear = setTimeout(() => {
        if (localeNavigation.current === navigation)
          localeNavigation.current = null;
      }, 0);
      return () => {
        clearTimeout(clear);
      };
    }
  }, [pathname]);

  function changeLocale(target: string, navigate: () => void) {
    localeNavigation.current = {
      from: window.location.pathname,
      to: target,
      expiresAt: performance.now() + 30_000,
    };
    startLocaleTransition(navigate);
  }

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
      <LocaleTransitionContext.Provider
        value={{ pending: localePending, changeLocale }}
      >
        <SessionContext.Provider value={{ ending, signOut }}>
          {children}
        </SessionContext.Provider>
      </LocaleTransitionContext.Provider>
    </QueryClientProvider>
  );
}
