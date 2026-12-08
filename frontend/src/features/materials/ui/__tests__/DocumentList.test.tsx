import type { ComponentProps } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { MaterialOut } from "@/entities/document";
import en from "@/shared/i18n/messages/en.json";
import { DocumentList } from "../DocumentList";

const { get, push } = vi.hoisted(() => ({ get: vi.fn(), push: vi.fn() }));

vi.mock("@/shared/api/client", () => ({ apiClient: { GET: get } }));
vi.mock("@/shared/i18n/navigation", () => ({
  Link: (props: ComponentProps<"a">) => <a {...props} />,
}));
vi.mock("@/shared/i18n/navigation-client", () => ({
  useRouter: () => ({ push }),
}));

const owner: MaterialOut = {
  document_id: "owner-doc",
  title: "Owned material",
  status: "generating",
  parts_published: 1,
  parts_total: 3,
  parts_failed: 0,
  role: "owner",
  shared_by_email: null,
  source_type: "pdf",
  updated_at: "2026-12-01T00:00:00Z",
};

const recipient: MaterialOut = {
  ...owner,
  document_id: "shared-doc",
  title: "Received material",
  status: "done",
  role: "shared",
  shared_by_email: "owner@example.com",
};

function renderList(
  renderShareAction?: ComponentProps<typeof DocumentList>["renderShareAction"]
) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={queryClient}>
      <NextIntlClientProvider locale="en" messages={en} timeZone="UTC">
        <DocumentList renderShareAction={renderShareAction} />
      </NextIntlClientProvider>
    </QueryClientProvider>
  );
}

describe("DocumentList", () => {
  beforeEach(() => {
    push.mockReset();
    get.mockReset().mockImplementation((path, options) => {
      if (path === "/api/v1/me/materials") {
        const material =
          options.params.query.filter === "mine" ? owner : recipient;
        return Promise.resolve({ data: [material], response: new Response() });
      }
      if (path === "/api/v1/documents/{document_id}") {
        return Promise.resolve({
          data: {
            parts: [
              { id: "second-part", index: 2, status: "published" },
              { id: "draft", index: 0, status: "pending" },
              { id: "first-part", index: 1, status: "published" },
            ],
          },
          response: new Response(),
        });
      }
      return Promise.reject(new Error(`Unexpected request: ${path}`));
    });
  });

  it("gives the owner share action the matching document and omits it for the recipient", async () => {
    const showShare = vi.fn();
    renderList((documentId, className, title) => (
      <button
        type="button"
        className={className}
        onClick={() => showShare(documentId, title)}
      >
        Share {title}
      </button>
    ));

    const ownerRow = await screen.findByRole("article", { name: /Owned material/ });
    const recipientRow = await screen.findByRole("article", {
      name: /Received material/,
    });

    fireEvent.click(
      within(ownerRow).getByRole("button", { name: "Share Owned material" })
    );
    expect(showShare).toHaveBeenCalledExactlyOnceWith(
      owner.document_id,
      owner.title
    );
    expect(
      within(recipientRow).queryByRole("button", { name: /share/i })
    ).toBeNull();
    expect(screen.queryByRole("link", { name: /share/i })).toBeNull();
  });

  it("routes generating and completed materials by status", async () => {
    renderList();

    expect(
      await screen.findByRole("link", { name: owner.title })
    ).toHaveAttribute("href", `/documents/${owner.document_id}/progress`);
    fireEvent.click(
      await screen.findByRole("button", { name: recipient.title })
    );

    await waitFor(() => expect(push).toHaveBeenCalledWith("/parts/first-part"));
    expect(get).toHaveBeenCalledWith(
      "/api/v1/documents/{document_id}",
      expect.objectContaining({
        params: { path: { document_id: recipient.document_id } },
      })
    );
  });
});
