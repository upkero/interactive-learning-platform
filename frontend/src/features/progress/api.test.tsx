import {
  QueryClient,
  QueryClientProvider,
  useQuery,
} from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import type { ReactNode } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { DocumentOut } from "@/entities/document";
import type { PartOut } from "@/entities/part";
import { qk } from "@/shared/api";
import { useProgressState } from "./api";

const { fetchDocument } = vi.hoisted(() => ({ fetchDocument: vi.fn() }));

vi.mock("@/entities/document", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/entities/document")>()),
  documentQuery: (id: string) => ({
    queryKey: qk.document(id),
    queryFn: fetchDocument,
  }),
}));

const documentId = "df662b91-5f8c-4980-ae80-1405fe6ca8ea";
const partId = "6d2fb2ff-8358-4831-aed5-448461ad2073";
const otherId = "9772a873-3159-4677-8750-d6e101c07623";
const documentKey = qk.document(documentId);
const partKey = qk.part(partId);
const otherKey = qk.part(otherId);
const partSummary = { id: partId, index: 0, title: "Test part" };
const generating = {
  id: documentId,
  title: "Test document",
  status: "generating",
  role: "owner",
  page_count: null,
  source_url: null,
  parts: [{ ...partSummary, status: "main_pass" }],
} satisfies DocumentOut;

const processingPart = {
  ...partSummary,
  document_id: documentId,
  status: "main_pass",
  content: null,
} satisfies PartOut;

beforeEach(() => {
  fetchDocument.mockResolvedValue(generating);
});

afterEach(() => {
  vi.resetAllMocks();
  vi.unstubAllGlobals();
});

async function observeProgress() {
  const stream = new EventTarget();
  const openedUrls: string[] = [];
  vi.stubGlobal(
    "EventSource",
    class {
      addEventListener = stream.addEventListener.bind(stream);
      close = vi.fn();

      constructor(url: string) {
        openedUrls.push(url);
      }
    }
  );
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: 30_000 } },
  });
  queryClient.setQueryData(partKey, processingPart);
  queryClient.setQueryData(otherKey, { ...processingPart, id: otherId });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <NextIntlClientProvider locale="en">
      <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
    </NextIntlClientProvider>
  );
  const hook = renderHook(() => useProgressState(documentId), {
    wrapper,
  });
  await waitFor(() => {
    expect(hook.result.current.state.parts[0]?.status).toBe("main_pass");
  });
  return { queryClient, stream, wrapper, openedUrls, ...hook };
}

function emitPublication(stream: EventTarget, event: string) {
  act(() => {
    stream.dispatchEvent(
      new MessageEvent(event, {
        data: JSON.stringify({
          type: event,
          part_id: partId,
          stage: "published",
          ts: "2026-12-03T22:39:00Z",
          message: "Ready",
        }),
        lastEventId: "1-0",
      })
    );
  });
}

it.each(["part_ready", "part_status"])(
  "invalidates an unfinished cached part when SSE reports publication via %s",
  async (event) => {
    const { queryClient, stream, result, unmount, wrapper, openedUrls } =
      await observeProgress();

    expect(openedUrls).toEqual([
      `/api/v1/documents/${documentId}/events?locale=en`,
    ]);
    emitPublication(stream, event);

    expect(result.current.state.parts[0]?.status).toBe("published");
    expect(queryClient.getQueryState(partKey)?.isInvalidated).toBe(true);
    expect(queryClient.getQueryState(otherKey)?.isInvalidated).toBe(false);
    unmount();

    const publishedPart = { ...processingPart, status: "published" };
    const fetchPart = vi.fn().mockResolvedValue(publishedPart);
    const reopenedPart = renderHook(
      () => useQuery({ queryKey: partKey, queryFn: fetchPart }),
      { wrapper }
    );
    await waitFor(() => {
      expect(reopenedPart.result.current.data).toEqual(publishedPart);
    });
    expect(fetchPart).toHaveBeenCalledOnce();
    reopenedPart.unmount();
    queryClient.clear();
  }
);

it("invalidates the cached part when a document refresh first reports publication", async () => {
  const { queryClient, result, unmount } = await observeProgress();
  fetchDocument.mockResolvedValue({
    ...generating,
    status: "done",
    parts: [{ ...partSummary, status: "published" }],
  } satisfies DocumentOut);

  await act(() => queryClient.refetchQueries({ queryKey: documentKey }));

  await waitFor(() => {
    expect(result.current.state.parts[0]?.status).toBe("published");
  });
  expect(queryClient.getQueryState(partKey)?.isInvalidated).toBe(true);
  expect(queryClient.getQueryState(otherKey)?.isInvalidated).toBe(false);
  unmount();
  queryClient.clear();
});

it("restarts an initial part request that was already running before publication", async () => {
  const { queryClient, stream, wrapper, unmount } = await observeProgress();
  queryClient.removeQueries({ queryKey: partKey, exact: true });
  const publishedPart = {
    ...processingPart,
    status: "published",
  } satisfies PartOut;
  const abort = vi.fn();
  const fetchPart = vi
    .fn()
    .mockImplementationOnce(
      ({ signal }: { signal: AbortSignal }) =>
        new Promise<PartOut>((_resolve, reject) => {
          signal.addEventListener("abort", () => {
            abort();
            reject(new DOMException("Aborted", "AbortError"));
          });
        })
    )
    .mockResolvedValue(publishedPart);
  const part = renderHook(
    () => useQuery({ queryKey: partKey, queryFn: fetchPart }),
    { wrapper }
  );

  await waitFor(() => {
    expect(fetchPart).toHaveBeenCalledOnce();
  });
  emitPublication(stream, "part_ready");

  await waitFor(() => {
    expect(part.result.current.data).toEqual(publishedPart);
  });
  expect(abort).toHaveBeenCalledOnce();
  expect(fetchPart).toHaveBeenCalledTimes(2);
  part.unmount();
  unmount();
  queryClient.clear();
});
