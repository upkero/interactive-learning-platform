/// <reference types="vitest/globals" />
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import {
  render,
  screen,
  fireEvent,
  waitFor,
  act,
  cleanup,
} from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { TopicsFeature } from "../TopicsFeature";
import { useSyncExternalStore } from "react";
import { usePlan } from "@/features/topics/api";

// Hoisted mocks to ensure they're applied before imports
const {
  mockUseRouter,
  mockUseSearchParams,
  mockUseTopics,
  mockUsePlan,
  mockUseDocumentStatusGuard,
} = vi.hoisted(() => ({
  mockUseRouter: vi.fn(() => ({ replace: vi.fn(), push: vi.fn() })),
  mockUseSearchParams: vi.fn(() => new URLSearchParams()),
  mockUseTopics: vi.fn(),
  mockUsePlan: vi.fn(),
  mockUseDocumentStatusGuard: vi.fn(),
}));

vi.mock("@/features/topics/api", () => ({
  useTopics: mockUseTopics,
  usePlan: mockUsePlan,
}));

vi.mock("@/entities/user", () => ({
  useQuota: () => ({ data: undefined }),
}));

vi.mock("@/entities/document", () => ({
  useDocumentStatusGuard: mockUseDocumentStatusGuard,
}));

vi.mock("@/shared/i18n/navigation-client", () => ({
  useRouter: mockUseRouter,
  useSearchParams: mockUseSearchParams,
}));

// Test messages
const messages = {
  materials: {},
  topics: {
    title: "Select topics for your study guide",
    selectAll: "Select all",
    deselectAll: "Deselect all",
    selectedSummary: "Selected: {topics} ({parts})",
    costSummary: "Cost: {cost}",
    quotaWarning:
      "Not enough generations for the selected volume. Deselect some topics to continue.",
    planPreviewTitle: "Study guide part structure",
    empty: "No topics found in this document.",
    emptyBlocked:
      "Generation is impossible: no topics were extracted from this document. Please upload a different material or contact support.",
    costLabel: "Cost",
    treeTitle: "Document topics",
    summaryTitle: "Selection summary",
    planUpdating: "Recalculating the plan…",
    selectForPreview: "Select topics to see the parts in your study guide.",
    selectedLabel: "Selected",
    quotaLabel: "Remaining generations",
    quotaUnknown: "Unknown",
    quotaError: "Failed to load quota",
    singleTopicNote: "Document will be a single topic",
    expand: "Expand",
    collapse: "Collapse",
    partsPreviewTitle: "Study guide part structure",
    partTokens: "{tokens} tokens",
  },
  errors: {
    unsupported_file_type: "Unsupported file type",
    file_too_large: "File too large",
    invalid_gdocs_url: "Invalid Google Docs URL",
    gdocs_not_public: "Google Docs not public",
    gdocs_import_failed: "Google Docs import failed",
    queue_unavailable: "Queue unavailable",
    network_error: "Network error",
    unknown_error: "Unknown error",
    document_not_found: "The requested material was not found.",
    quota_exceeded:
      "Not enough available generations to complete this operation.",
  },
  common: {
    cancel: "Cancel",
    loading: "Loading...",
    retry: "Retry",
    back: "Back",
    next: "Next",
    generationsCount:
      "{count, plural, one {# generation} other {# generations}}",
  },
  empty: {
    topicsNone: "No topics could be extracted from this document.",
  },
};

// Mock data
const mockTopics = [
  {
    id: "topic-1",
    title: "Topic 1",
    tokens: 100,
    children: [
      { id: "topic-1-1", title: "Topic 1.1", tokens: 50, children: [] },
      { id: "topic-1-2", title: "Topic 1.2", tokens: 50, children: [] },
    ],
  },
  {
    id: "topic-2",
    title: "Topic 2",
    tokens: 200,
    children: [],
  },
];

const mockPlan = {
  cost: 2,
  available: 10,
  parts: [
    { index: 1, title: "Part 1", tokens: 150 },
    { index: 2, title: "Part 2", tokens: 150 },
  ],
};

function renderWithIntl(ui: React.ReactElement) {
  return render(
    <NextIntlClientProvider locale="en" messages={messages}>
      {ui}
    </NextIntlClientProvider>
  );
}

describe("TopicsFeature", () => {
  const mockRouter = { replace: vi.fn(), push: vi.fn() };
  let notifySearchParamsOnReplace: boolean;

  beforeEach(() => {
    vi.clearAllMocks();
    mockUseRouter.mockReturnValue(mockRouter);
    notifySearchParamsOnReplace = true;
    const replaceState = window.history.replaceState.bind(window.history);
    vi.spyOn(window.history, "replaceState").mockImplementation((...args) => {
      replaceState(...args);
      if (notifySearchParamsOnReplace)
        window.dispatchEvent(new PopStateEvent("popstate"));
    });
    mockUseSearchParams.mockImplementation(
      () =>
        new URLSearchParams(
          useSyncExternalStore(
            (listener) => {
              window.addEventListener("popstate", listener);
              return () => {
                window.removeEventListener("popstate", listener);
              };
            },
            () => window.location.search
          )
        )
    );
    mockUseDocumentStatusGuard.mockReturnValue({
      isLoading: false,
      error: null,
      hasRedirected: false,
    });
    mockUseTopics.mockReturnValue({
      data: mockTopics,
      isLoading: false,
      isError: false,
      error: null,
      refetch: vi.fn(),
    });
    mockUsePlan.mockReturnValue({
      data: mockPlan,
      isLoading: false,
      isSuccess: true,
      fetchStatus: "idle",
      isError: false,
      error: null,
    });
  });

  afterEach(() => {
    cleanup();
    vi.useRealTimers();
    vi.restoreAllMocks();
    vi.resetAllMocks();
    window.history.replaceState(null, "", "/");
  });

  function renderComponent() {
    return renderWithIntl(<TopicsFeature documentId="doc-123" />);
  }

  async function advanceTime(ms: number) {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(ms);
    });
  }

  it("blocks the old affordable plan immediately and keeps blocking when the new plan is over quota", async () => {
    vi.useFakeTimers();
    let planBReady = false;
    mockUsePlan.mockImplementation((_documentId, ids: string[] | null) => {
      if (!ids) return { isPending: true };
      if (ids.length === 1)
        return { data: mockPlan, isSuccess: true, fetchStatus: "idle" };
      return planBReady
        ? {
            data: { cost: 15, available: 10, parts: [] },
            isSuccess: true,
            fetchStatus: "idle",
          }
        : { isPending: true, fetchStatus: "fetching" };
    });

    const view = renderComponent();
    const next = screen.getByRole("button", { name: "Next" });
    fireEvent.click(screen.getByRole("checkbox", { name: /^Topic 2/ }));
    await advanceTime(300);
    expect(next).toBeEnabled();
    expect(screen.getByText("Part 1")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("checkbox", { name: "Topic 1" }));
    expect(next).toBeDisabled();
    fireEvent.click(next);
    expect(mockRouter.push).not.toHaveBeenCalled();
    expect(screen.queryByText("Part 1")).not.toBeInTheDocument();

    await advanceTime(300);
    expect(usePlan).toHaveBeenLastCalledWith("doc-123", [
      "topic-1-1",
      "topic-1-2",
      "topic-2",
    ]);
    expect(next).toBeDisabled();
    planBReady = true;
    view.rerender(
      <NextIntlClientProvider locale="en" messages={messages}>
        <TopicsFeature documentId="doc-123" />
      </NextIntlClientProvider>
    );
    expect(screen.getByRole("alert")).toHaveTextContent(
      messages.topics.quotaWarning
    );
    fireEvent.click(next);
    expect(mockRouter.push).not.toHaveBeenCalled();
  });

  it("uses the current URL for rapid toggles and blocks navigation before the router rerenders", async () => {
    vi.useFakeTimers();
    window.history.replaceState(null, "", "/?topics=topic-2");
    renderComponent();
    await advanceTime(300);
    const next = screen.getByRole("button", { name: "Next" });
    const firstChild = screen.getByRole("checkbox", { name: "Topic 1.1" });
    const secondChild = screen.getByRole("checkbox", { name: "Topic 1.2" });
    expect(next).toBeEnabled();

    notifySearchParamsOnReplace = false;
    fireEvent.click(firstChild);
    fireEvent.click(next);
    expect(mockRouter.push).not.toHaveBeenCalled();
    fireEvent.click(secondChild);
    expect(new URLSearchParams(location.search).get("topics")).toBe(
      "topic-1-1,topic-1-2,topic-2"
    );
    fireEvent.keyDown(firstChild, { key: " " });
    expect(new URLSearchParams(location.search).get("topics")).toBe(
      "topic-1-2,topic-2"
    );

    notifySearchParamsOnReplace = true;
    act(() => window.dispatchEvent(new PopStateEvent("popstate")));
    expect(next).toBeDisabled();
    await advanceTime(150);
    fireEvent.click(firstChild);
    await advanceTime(299);
    expect(next).toBeDisabled();
    expect(usePlan).toHaveBeenLastCalledWith("doc-123", ["topic-2"]);
    await advanceTime(1);
    expect(usePlan).toHaveBeenLastCalledWith("doc-123", [
      "topic-1-1",
      "topic-1-2",
      "topic-2",
    ]);
    expect(next).toBeEnabled();
  });

  it("waits for a refetch even when the current selection has affordable cached plan data", async () => {
    vi.useFakeTimers();
    mockUsePlan.mockReturnValue({
      data: mockPlan,
      isSuccess: true,
      fetchStatus: "fetching",
    });
    window.history.replaceState(null, "", "/?topics=topic-2");
    renderComponent();
    await advanceTime(300);

    const next = screen.getByRole("button", { name: "Next" });
    expect(next).toBeDisabled();
    expect(screen.queryByText("Part 1")).not.toBeInTheDocument();
    fireEvent.click(next);
    expect(mockRouter.push).not.toHaveBeenCalled();
  });

  it("keeps the debounce deadline and stays idle when the selection is unchanged", async () => {
    vi.useFakeTimers();
    const view = renderComponent();
    fireEvent.click(screen.getByRole("button", { name: "Select all" }));
    await advanceTime(150);
    fireEvent.click(screen.getByRole("button", { name: "Collapse" }));
    view.rerender(
      <NextIntlClientProvider locale="en" messages={messages}>
        <TopicsFeature documentId="doc-123" />
      </NextIntlClientProvider>
    );
    await advanceTime(150);
    expect(usePlan).toHaveBeenLastCalledWith("doc-123", [
      "topic-1-1",
      "topic-1-2",
      "topic-2",
    ]);
    const renderCount = mockUsePlan.mock.calls.length;
    await advanceTime(900);
    expect(mockUsePlan).toHaveBeenCalledTimes(renderCount);
  });

  it("moves keyboard focus, toggles leaves, and derives the parent's mixed state", () => {
    renderComponent();
    const parent = screen.getByRole("checkbox", { name: "Topic 1" });
    const firstChild = screen.getByRole("checkbox", { name: /^Topic 1.1/ });
    act(() => parent.focus());
    fireEvent.keyDown(parent, { key: "ArrowDown" });
    expect(firstChild).toHaveFocus();
    fireEvent.keyDown(firstChild, { key: " " });
    expect(firstChild).toBeChecked();
    expect(parent).toBePartiallyChecked();
    fireEvent.keyDown(firstChild, { key: "ArrowLeft" });
    expect(parent).toHaveFocus();
    fireEvent.keyDown(parent, { key: "ArrowLeft" });
    expect(firstChild).not.toBeVisible();
  });

  it("uses the server plan and sends only the selected leaf IDs to the questions route", async () => {
    vi.useFakeTimers();
    renderComponent();
    fireEvent.click(screen.getByRole("checkbox", { name: "Topic 1" }));
    await advanceTime(300);
    expect(usePlan).toHaveBeenLastCalledWith("doc-123", [
      "topic-1-1",
      "topic-1-2",
    ]);
    expect(screen.getByText("Cost").nextElementSibling).toHaveTextContent("2");
    expect(screen.getByText("Selected").nextElementSibling).toHaveTextContent("2");
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(mockRouter.push).toHaveBeenCalledWith(
      "/documents/doc-123/questions?topics=topic-1-1%2Ctopic-1-2"
    );
    expect(new URLSearchParams(location.search).get("topics")).toBe(
      "topic-1-1,topic-1-2"
    );
  });

  it("restores multiple selected leaves from the encoded quota recovery URL after remount", () => {
    window.history.replaceState(
      null,
      "",
      "/?error=quota_exceeded&topics=topic-1-1%2Ctopic-2"
    );
    const first = renderComponent();
    expect(screen.getByRole("alert")).toHaveTextContent(
      messages.errors.quota_exceeded
    );
    expect(screen.getByRole("checkbox", { name: "Topic 1.1" })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Topic 2" })).toBeChecked();
    first.unmount();
    renderComponent();
    expect(screen.getByRole("checkbox", { name: "Topic 1.1" })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Topic 2" })).toBeChecked();
    fireEvent.click(screen.getByRole("button", { name: "Deselect all" }));
    expect(new URLSearchParams(location.search).has("topics")).toBe(false);
    expect(new URLSearchParams(location.search).has("error")).toBe(false);
  });

  it("counts unique valid leaves and enables bulk actions independently of plan cost", async () => {
    vi.useFakeTimers();
    window.history.replaceState(
      null,
      "",
      "/?topics=topic-1,topic-1-1,missing,topic-1-1"
    );
    renderComponent();
    await advanceTime(300);

    const selectAll = screen.getByRole("button", { name: "Select all" });
    const deselectAll = screen.getByRole("button", { name: "Deselect all" });
    expect(screen.getByText("Selected").nextElementSibling).toHaveTextContent("1");
    expect(screen.getByText("Cost").nextElementSibling).toHaveTextContent("2");
    expect(selectAll).toBeEnabled();
    expect(deselectAll).toBeEnabled();

    fireEvent.click(selectAll);
    expect(selectAll).toBeDisabled();
    expect(deselectAll).toBeEnabled();
    expect(new URLSearchParams(location.search).get("topics")).toBe(
      "topic-1-1,topic-1-2,topic-2"
    );
    await advanceTime(300);
    expect(screen.getByText("Selected").nextElementSibling).toHaveTextContent("3");

    fireEvent.click(deselectAll);
    expect(selectAll).toBeEnabled();
    expect(deselectAll).toBeDisabled();
    expect(screen.getByText("Selected").nextElementSibling).toHaveTextContent("0");
  });

  describe("Empty topics", () => {
    it("should block proceeding to questions and show emptyBlocked message when topics array is empty", async () => {
      mockUseTopics.mockReturnValue({
        data: [],
        isLoading: false,
        isError: false,
        error: null,
        refetch: vi.fn(),
      });

      renderComponent();

      // Should show the emptyBlocked message
      await waitFor(() => {
        expect(
          screen.getByText(
            "Generation is impossible: no topics were extracted from this document. Please upload a different material or contact support."
          )
        ).toBeInTheDocument();
      });

      // Should NOT have a Next button (only Back button)
      const nextButtons = screen.queryAllByRole("button", { name: /next/i });
      expect(nextButtons).toHaveLength(0);

      // Should have a Back button
      expect(screen.getByRole("link", { name: /back/i })).toBeInTheDocument();

      // Router push should not be called
      expect(mockRouter.push).not.toHaveBeenCalled();
    });
  });
});
