import { fireEvent, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, expect, it, vi } from "vitest";
import { ApiError } from "@/shared/api";
import messages from "@/shared/i18n/messages/en.json";
import { PartView } from "../PartView";

const { usePart, useDocument } = vi.hoisted(() => ({
  usePart: vi.fn(),
  useDocument: vi.fn(),
}));

vi.mock("@/entities/part", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/entities/part")>()),
  usePart,
}));

vi.mock("@/entities/document", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/entities/document")>()),
  useDocument,
}));

afterEach(() => vi.clearAllMocks());

function renderPart(error: ApiError) {
  const refetch = vi.fn();
  usePart.mockReturnValue({
    data: {
      id: "part-1",
      document_id: "doc-1",
      title: "Test part",
      status: "published",
      content: { markdown: "Text already loaded." },
    },
    isPending: false,
    isError: true,
    error,
    refetch,
  });
  useDocument.mockReturnValue({
    data: { id: "doc-1", role: "owner", status: "done", parts: [] },
    isPending: false,
    isError: false,
  });
  render(
    <NextIntlClientProvider locale="en" messages={messages} timeZone="UTC">
      <PartView partId="part-1" />
    </NextIntlClientProvider>
  );
  return refetch;
}

it("keeps the text available and retries the part after a transient polling error", () => {
  const refetch = renderPart(new ApiError(503, "queue_unavailable"));
  expect(screen.getByText("Text already loaded.")).toBeVisible();
  expect(screen.getByRole("alert")).toHaveTextContent(
    messages.errors.queue_unavailable
  );
  fireEvent.click(screen.getByRole("button", { name: messages.common.retry }));
  expect(refetch).toHaveBeenCalledOnce();
});

it("hides stale content when the part is no longer available", () => {
  renderPart(new ApiError(404, "part_not_found"));
  expect(screen.queryByText("Text already loaded.")).toBeNull();
  expect(screen.getByRole("alert")).toHaveTextContent(
    messages.errors.part_not_found
  );
});

it.each([
  ["shared", "generating", true],
  ["shared", "done", true],
  ["owner", "failed", true],
  ["owner", "parsed", false],
])(
  "uses the progress route for a %s reader when the document is %s",
  (role, status, hasProgress) => {
    usePart.mockReturnValue({
      data: {
        id: "part-1",
        document_id: "doc-1",
        title: "Test part",
        status: "published",
        content: { markdown: "Text already loaded." },
      },
    });
    useDocument.mockReturnValue({
      data: { id: "doc-1", role, status, parts: [] },
    });
    render(
      <NextIntlClientProvider locale="en" messages={messages} timeZone="UTC">
        <PartView
          partId="part-1"
          renderShareAction={() => <button>Share test</button>}
        />
      </NextIntlClientProvider>
    );

    const progress = screen.queryByRole("link", {
      name: messages.viewer.backToProgress,
    });
    if (hasProgress) {
      expect(progress).toHaveAttribute("href", "/en/documents/doc-1/progress");
    } else {
      expect(progress).toBeNull();
    }
    expect(Boolean(screen.queryByRole("button", { name: "Share test" }))).toBe(
      role === "owner"
    );
  }
);
