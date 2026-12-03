import { act, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { useQuery } from "@tanstack/react-query";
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
  error: { error_code: "not_authenticated", detail: "Expired" },
  response: new Response(null, { status: 401 }),
};

function wrap(children: React.ReactNode) {
  return render(
    <QueryProvider>
      <NextIntlClientProvider locale="en" messages={messages} timeZone="UTC">
        {children}
      </NextIntlClientProvider>
    </QueryProvider>,
    { reactStrictMode: true }
  );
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
      expect(api.POST).toHaveBeenCalledExactlyOnceWith("/api/v1/auth/logout");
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
    expect(api.POST).toHaveBeenCalledExactlyOnceWith("/api/v1/auth/logout");
    expect(api.GET.mock.calls.flat()).toContain("/api/v1/me/quota");
  });

  it("shows login on the public page's 401 without triggering logout again", async () => {
    window.history.replaceState(null, "", "/en/login");
    api.GET.mockResolvedValue(unauthorized);
    wrap(<AuthPage mode="login" />);
    expect(
      await screen.findByRole("textbox", { name: messages.auth.emailLabel })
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
