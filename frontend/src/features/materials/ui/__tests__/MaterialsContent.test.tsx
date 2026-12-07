import type { ComponentProps } from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { MaterialOut } from "@/entities/document";
import {
  QueryProvider,
  useLocaleTransition,
} from "@/shared/api/query-provider";
import en from "@/shared/i18n/messages/en.json";
import ru from "@/shared/i18n/messages/ru.json";
import { MaterialsContent } from "../MaterialsContent";

const { get } = vi.hoisted(() => ({
  get: vi.fn<
    (
      path: string,
      options?: { params?: { query?: { filter?: string } } }
    ) => Promise<{ data: unknown; response: Response }>
  >(),
}));
vi.mock("@/shared/api/client", () => ({ apiClient: { GET: get } }));
vi.mock("@/shared/i18n/navigation", () => ({
  Link: (props: ComponentProps<"a">) => <a {...props} />,
}));
vi.mock("@/shared/i18n/navigation-client", () => ({
  useLocalizedPathname: () => window.location.pathname,
  useRootRouter: () => ({}),
  useRouter: () => ({}),
  useSearchParams: () => new URLSearchParams(window.location.search),
}));

const material: MaterialOut = {
  document_id: "document-id",
  title: "Sample material",
  status: "generating",
  parts_published: 2,
  parts_total: 3,
  parts_failed: 0,
  role: "owner",
  shared_by_email: null,
  source_type: "pdf",
  updated_at: "2026-12-03T00:00:00Z",
};
const quota = {
  available: 2,
  monthly_limit: 3,
  period_start: "2026-12-01",
  period_end: "2027-01-01",
};

function TestLocaleSwitch() {
  const { changeLocale } = useLocaleTransition();
  return (
    <button
      type="button"
      onClick={() => {
        changeLocale("/ru/materials", () => {
          window.history.replaceState(null, "", "/ru/materials");
        });
      }}
    >
      Switch language
    </button>
  );
}

function app() {
  const pathname = window.location.pathname;
  const locale = pathname.startsWith("/ru/") ? "ru" : "en";
  return (
    <QueryProvider>
      <TestLocaleSwitch />
      <NextIntlClientProvider
        key={locale}
        locale={locale}
        messages={locale === "en" ? en : ru}
        timeZone="America/Los_Angeles"
      >
        {pathname.endsWith("/materials") ? <MaterialsContent /> : "Progress"}
      </NextIntlClientProvider>
    </QueryProvider>
  );
}

describe("materials", () => {
  let published: number;

  beforeEach(() => {
    published = 2;
    window.history.replaceState(null, "", "/en/materials");
    get.mockReset().mockImplementation((path, options) => {
      if (path === "/api/v1/me/quota") {
        return Promise.resolve({ data: quota, response: new Response() });
      }
      if (path === "/api/v1/me/materials") {
        const data =
          options?.params?.query?.filter === "mine"
            ? [{ ...material, parts_published: published }]
            : [];
        return Promise.resolve({ data, response: new Response() });
      }
      return Promise.reject(new Error(`Unexpected request: ${path}`));
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("refreshes both material lists after returning from progress with a fresh cache", async () => {
    const { rerender } = render(app());
    expect(await screen.findByText("Generating: 2/3")).toBeInTheDocument();
    expect(get).toHaveBeenCalledTimes(3);

    window.history.replaceState(null, "", "/en/documents/document-id/progress");
    rerender(app());
    expect(screen.getByText("Progress")).toBeInTheDocument();

    published = 3;
    window.history.replaceState(null, "", "/en/materials");
    rerender(app());

    expect(await screen.findByText("Generating: 3/3")).toBeInTheDocument();
    expect(get).toHaveBeenCalledTimes(5);
    expect(get).toHaveBeenNthCalledWith(
      4,
      "/api/v1/me/materials",
      expect.objectContaining({ params: { query: { filter: "mine" } } })
    );
    expect(get).toHaveBeenNthCalledWith(
      5,
      "/api/v1/me/materials",
      expect.objectContaining({ params: { query: { filter: "shared" } } })
    );
  });

  it("reuses the material and quota caches when switching locales after they age", async () => {
    const { rerender } = render(app());
    expect(await screen.findByText("Generating: 2/3")).toBeInTheDocument();
    expect(get).toHaveBeenCalledTimes(3);

    vi.spyOn(Date, "now").mockReturnValue(Date.now() + 31_000);
    fireEvent.click(screen.getByRole("button", { name: "Switch language" }));
    rerender(app());

    expect(screen.getByText("Генерация: 2/3")).toBeInTheDocument();
    expect(screen.getByText("Обновление: 01.01.2027")).toBeInTheDocument();
    expect(get).toHaveBeenCalledTimes(3);
  });

  it("uses the UTC reset date supplied by the quota API", async () => {
    render(app());
    const reset = await screen.findByText("Resets: 01/01/2027");
    expect(reset).toHaveAttribute("datetime", "2027-01-01");
  });
});
