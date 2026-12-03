import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { useMutation, useQuery } from "@tanstack/react-query";
import { NextIntlClientProvider } from "next-intl";
import { SessionGate } from "../SessionGate";
import { AuthPage } from "../AuthPage";
import { apiClient, qk, unwrap } from "@/shared/api";
import { QueryProvider } from "@/shared/api/query-provider";
import messages from "@/shared/i18n/messages/en.json";

const { replace, router } = vi.hoisted(() => {
  const replace = vi.fn();
  return { replace, router: { replace } };
});

vi.mock("@/shared/i18n/navigation-client", () => ({
  useRootRouter: () => router,
  useRouter: () => router,
  useLocalizedPathname: () => window.location.pathname,
  useSearchParams: () => new URLSearchParams(location.search),
}));
vi.mock("@/shared/api/client");

const api = vi.mocked(apiClient);
const user = {
  id: "1",
  email: "student@example.com",
  display_name: null,
  created_at: "2026-12-03T00:00:00Z",
  locale: "en",
  notify_email: false,
  last_answers: null,
} as const;
const unauthorized = {
  error: { error_code: "not_authenticated" as const, detail: "Expired" },
  response: new Response(null, { status: 401 }),
};

function wrap(children: React.ReactNode) {
  return render(children, {
    reactStrictMode: true,
    wrapper: ({ children }) => (
      <QueryProvider>
        <NextIntlClientProvider locale="en" messages={messages} timeZone="UTC">
          {children}
        </NextIntlClientProvider>
      </QueryProvider>
    ),
  });
}

function ConcurrentQueries() {
  useQuery({
    queryKey: qk.quota,
    queryFn: () => unwrap(apiClient.GET("/api/v1/me/quota")),
  });
  useQuery({
    queryKey: qk.materials("mine"),
    queryFn: () =>
      unwrap(
        apiClient.GET("/api/v1/me/materials", {
          params: { query: { filter: "mine" } },
        })
      ),
  });
  return null;
}

function ProtectedMutation() {
  const update = useMutation({
    mutationFn: () =>
      unwrap(apiClient.PATCH("/api/v1/me", { body: { notify_email: false } })),
  });
  return (
    <button
      type="button"
      onClick={() => {
        update.mutate();
      }}
    >
      Update preferences
    </button>
  );
}

describe("API session", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    window.history.replaceState(null, "", "/en/materials?filter=shared");
  });

  it("renders a protected page after GET /me succeeds without a frontend cookie", async () => {
    api.GET.mockResolvedValue({ data: user, response: new Response() });
    wrap(<SessionGate>Private screen</SessionGate>);
    expect(await screen.findByText("Private screen")).toBeInTheDocument();
    expect(api.GET.mock.calls.flat()).toContain("/api/v1/me");
    expect(api.POST).not.toHaveBeenCalled();
    expect(replace).not.toHaveBeenCalled();
  });

  it("waits for one logout before redirecting an expired session with its query string", async () => {
    api.GET.mockResolvedValue(unauthorized);
    let resolveLogout!: (
      response: Awaited<ReturnType<typeof api.POST>>
    ) => void;
    const logout = new Promise<Awaited<ReturnType<typeof api.POST>>>(
      (resolve) => {
        resolveLogout = resolve;
      }
    );
    api.POST.mockReturnValue(logout);
    wrap(<SessionGate>Private screen</SessionGate>);

    await waitFor(() => {
      expect(api.POST).toHaveBeenCalledTimes(1);
    });
    expect(screen.queryByText("Private screen")).toBeNull();
    expect(replace).not.toHaveBeenCalled();
    await act(async () => {
      resolveLogout({ data: { status: "ok" }, response: new Response() });
      await logout;
    });
    expect(replace).toHaveBeenCalledExactlyOnceWith(
      "/en/login?next=%2Fen%2Fmaterials%3Ffilter%3Dshared"
    );
    expect(api.POST).toHaveBeenCalledTimes(1);
  });

  it("coalesces concurrent background 401s even when logout fails", async () => {
    api.GET.mockImplementation(async (path) => {
      await Promise.resolve();
      return path === "/api/v1/me"
        ? { data: user, response: new Response() }
        : unauthorized;
    });
    api.POST.mockRejectedValue(new Error("offline"));
    wrap(
      <SessionGate>
        <ConcurrentQueries />
      </SessionGate>
    );
    await waitFor(() => {
      expect(replace).toHaveBeenCalledExactlyOnceWith(
        "/en/login?next=%2Fen%2Fmaterials%3Ffilter%3Dshared"
      );
    });
    expect(api.POST).toHaveBeenCalledTimes(1);
    expect(api.GET.mock.calls.flat()).toContain("/api/v1/me/quota");
  });

  it("allows login while the session check is pending after logout times out", async () => {
    window.history.replaceState(null, "", "/en/materials?filter=shared#panel");
    const loginUrl =
      "/en/login?next=%2Fen%2Fmaterials%3Ffilter%3Dshared%23panel";
    const pendingMe = new Promise<never>(() => {});
    let resolveExpired!: (result: typeof unauthorized) => void;
    const expired = new Promise<typeof unauthorized>((resolve) => {
      resolveExpired = resolve;
    });
    let signedIn = false;
    let checkedLoginSession = false;
    api.GET.mockImplementation(async (path) => {
      if (path !== "/api/v1/me") return expired;
      if (window.location.pathname === "/en/login" && !signedIn) {
        checkedLoginSession = true;
        return pendingMe;
      }
      return { data: user, response: new Response() };
    });
    api.PATCH.mockReturnValue(expired);
    let signal: AbortSignal | null | undefined;
    api.POST.mockImplementation((...args: unknown[]) => {
      const [path, options] = args;
      if (path === "/api/v1/auth/login") {
        signedIn = true;
        return Promise.resolve({ data: user, response: new Response() });
      }
      if (
        options &&
        typeof options === "object" &&
        "signal" in options &&
        options.signal instanceof AbortSignal
      ) {
        signal = options.signal;
      }
      return new Promise<never>(() => {});
    });
    vi.useFakeTimers();
    try {
      const { rerender } = wrap(
        <SessionGate>
          <ConcurrentQueries />
          <ProtectedMutation />
        </SessionGate>
      );
      await act(async () => vi.advanceTimersByTimeAsync(100));
      expect(api.GET.mock.calls.flat()).toContain("/api/v1/me/quota");
      expect(api.GET.mock.calls.flat()).toContain("/api/v1/me/materials");
      fireEvent.click(
        screen.getByRole("button", { name: "Update preferences" })
      );
      await act(async () => vi.advanceTimersByTimeAsync(0));
      expect(api.PATCH).toHaveBeenCalledTimes(1);
      await act(async () => {
        resolveExpired(unauthorized);
        await vi.advanceTimersByTimeAsync(0);
      });
      expect(api.POST).toHaveBeenCalledTimes(1);

      await act(async () => vi.advanceTimersByTimeAsync(1_000));
      expect(replace).not.toHaveBeenCalled();
      await act(async () => vi.advanceTimersByTimeAsync(4_000));
      expect(signal?.aborted).toBe(true);
      expect(api.POST).toHaveBeenCalledTimes(1);
      expect(replace).toHaveBeenCalledExactlyOnceWith(loginUrl);

      window.history.replaceState(null, "", loginUrl);
      rerender(<AuthPage mode="login" />);
      await act(async () => vi.advanceTimersByTimeAsync(100));
      expect(checkedLoginSession).toBe(true);
      expect(replace).toHaveBeenCalledExactlyOnceWith(loginUrl);

      const email = screen.getByRole("textbox", {
        name: messages.auth.emailLabel,
      });
      expect(email).toBeEnabled();
      fireEvent.change(email, { target: { value: user.email } });
      fireEvent.change(screen.getByLabelText(messages.auth.passwordLabel), {
        target: { value: "password123" },
      });
      fireEvent.click(
        screen.getByRole("button", { name: messages.auth.loginButton })
      );
      await act(async () => vi.advanceTimersByTimeAsync(100));
      expect(api.POST).toHaveBeenCalledTimes(2);
      expect(api.POST).toHaveBeenNthCalledWith(2, "/api/v1/auth/login", {
        body: { email: user.email, password: "password123" },
      });
      expect(replace.mock.calls).toEqual([
        [loginUrl],
        ["/materials?filter=shared#panel"],
      ]);
    } finally {
      vi.useRealTimers();
    }
  });

  it("signs out once after a protected mutation's 401", async () => {
    api.GET.mockResolvedValue({ data: user, response: new Response() });
    api.PATCH.mockResolvedValue(unauthorized);
    api.POST.mockResolvedValue({
      data: { status: "ok" },
      response: new Response(),
    });
    wrap(
      <SessionGate>
        <ProtectedMutation />
      </SessionGate>
    );

    fireEvent.click(
      await screen.findByRole("button", { name: "Update preferences" })
    );

    await waitFor(() => {
      expect(replace).toHaveBeenCalledExactlyOnceWith(
        "/en/login?next=%2Fen%2Fmaterials%3Ffilter%3Dshared"
      );
    });
    expect(api.PATCH).toHaveBeenCalledTimes(1);
    expect(api.POST).toHaveBeenCalledTimes(1);
  });

  it("shows login on the public page's 401 without triggering logout again", async () => {
    window.history.replaceState(null, "", "/en/login");
    const me = Promise.resolve(unauthorized);
    api.GET.mockReturnValue(me);
    await act(async () => {
      wrap(<AuthPage mode="login" />);
      await me;
    });
    expect(
      screen.getByRole("textbox", { name: messages.auth.emailLabel })
    ).toBeInTheDocument();
    expect(api.POST).not.toHaveBeenCalled();
    expect(replace).not.toHaveBeenCalled();
  });

  it("redirects an authenticated visitor from login to a safe destination", async () => {
    window.history.replaceState(
      null,
      "",
      "/en/login?next=%2F%2Fexternal.example"
    );
    api.GET.mockResolvedValue({ data: user, response: new Response() });
    wrap(<AuthPage mode="login" />);
    await waitFor(() => {
      expect(replace).toHaveBeenCalledExactlyOnceWith("/materials");
    });
  });
});
