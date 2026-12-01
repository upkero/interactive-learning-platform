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
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { TopicsFeature } from "../TopicsFeature";
import { ApiError } from "@/shared/api/errors";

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

// Hoisted mocks to ensure they're applied before imports
const {
  mockUseDocumentStatusGuard,
  mockUseTopics,
  mockUsePlan,
  mockUseRouter,
  mockUseSearchParams,
  mockUseQuota,
} = vi.hoisted(() => ({
  mockUseDocumentStatusGuard: vi.fn(() => ({
    isLoading: false,
    error: null,
    hasRedirected: false,
  })),
  mockUseTopics: vi.fn(() => ({
    data: mockTopics,
    isLoading: false,
    isError: false,
    error: null,
    refetch: vi.fn(),
  })),
  mockUsePlan: vi.fn(() => ({
    data: mockPlan,
    isLoading: false,
    isError: false,
    error: null,
  })),
  mockUseRouter: vi.fn(() => ({ replace: vi.fn(), push: vi.fn() })),
  mockUseSearchParams: vi.fn(() => new URLSearchParams()),
  mockUseQuota: vi.fn(() => ({
    data: { available: 10, total: 20, resets_at: "2024-12-31" },
    isLoading: false,
    isError: false,
    error: null,
    isPending: false,
  })),
}));

// Mock modules
vi.mock("@/entities/document", () => ({
  useDocumentStatusGuard: mockUseDocumentStatusGuard,
}));

vi.mock("@/features/topics/api", () => ({
  useTopics: mockUseTopics,
  usePlan: mockUsePlan,
}));

vi.mock("@/entities/user", () => ({
  useQuota: mockUseQuota,
}));

vi.mock("@/shared/i18n/navigation-client", () => ({
  useRouter: mockUseRouter,
  useSearchParams: mockUseSearchParams,
}));

// Test messages
const messages = {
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
    costLabel: "Cost: {cost}",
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
const mockPlan = {
  cost: 2,
  available: 10,
  parts: [
    { index: 1, title: "Part 1", tokens: 150 },
    { index: 2, title: "Part 2", tokens: 150 },
  ],
};

function renderWithIntl(ui: React.ReactElement) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <NextIntlClientProvider locale="en" messages={messages}>
        {ui}
      </NextIntlClientProvider>
    </QueryClientProvider>
  );
}

describe("TopicsFeature", () => {
  const mockRouter = { replace: vi.fn(), push: vi.fn() };
  const mockSearchParams = new URLSearchParams();

  beforeEach(() => {
    vi.clearAllMocks();
    mockUseRouter.mockReturnValue(mockRouter);
    mockUseSearchParams.mockReturnValue(mockSearchParams);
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
      isError: false,
      error: null,
    });
    mockUseQuota.mockReturnValue({
      data: { available: 10, total: 20, resets_at: "2024-12-31" },
      isLoading: false,
      isError: false,
      error: null,
      isPending: false,
    });
  });

  afterEach(() => {
    vi.resetAllMocks();
    cleanup();
  });

  function renderComponent() {
    return renderWithIntl(<TopicsFeature documentId="doc-123" />);
  }

  describe("Topic selection", () => {
    it("should display topic tree with checkboxes", async () => {
      renderComponent();

      await waitFor(() => {
        const checkboxes = screen.getAllByRole("checkbox", {
          name: /topic 1/i,
        });
        expect(checkboxes.length).toBeGreaterThanOrEqual(1);
        expect(
          screen.getByRole("checkbox", { name: /topic 1.1/i })
        ).toBeInTheDocument();
        expect(
          screen.getByRole("checkbox", { name: /topic 1.2/i })
        ).toBeInTheDocument();
        expect(
          screen.getByRole("checkbox", { name: /topic 2/i })
        ).toBeInTheDocument();
      });
    });

    it("should select all topics when clicking parent checkbox", async () => {
      renderComponent();

      // Select the parent topic (Topic 1)
      const checkboxes = screen.getAllByRole("checkbox", { name: /topic 1/i });
      const parentCheckbox = checkboxes[0];
      await act(async () => {
        fireEvent.click(parentCheckbox);
      });

      // Wait for debounce (300ms) - check that plan is called with selected IDs
      await waitFor(
        () => {
          expect(mockUsePlan).toHaveBeenCalledWith("doc-123", [
            "topic-1",
            "topic-1-1",
            "topic-1-2",
          ]);
        },
        { timeout: 1000 }
      );
    });

    it("should display selection summary and cost", async () => {
      renderComponent();

      await waitFor(() => {
        // Initially no topics selected, cost should be 0
        expect(screen.getAllByText("Cost: 0").length).toBeGreaterThan(0);
        expect(screen.getAllByText("Selected: 0 (0)").length).toBeGreaterThan(
          0
        );
      });
    });
  });

  describe("Quota warning", () => {
    it("should show quota warning when total tokens exceed available", async () => {
      mockUseQuota.mockReturnValue({
        data: { available: 1, total: 20, resets_at: "2024-12-31" },
        isLoading: false,
        isError: false,
        error: null,
        isPending: false,
      });

      renderComponent();

      // Select topic-1 (100 tokens) which exceeds available quota of 1
      await waitFor(() => {
        const checkboxes = screen.getAllByRole("checkbox", {
          name: /topic 1/i,
        });
        const parentCheckbox = checkboxes[0];
        fireEvent.click(parentCheckbox);
      });

      await waitFor(() => {
        expect(
          screen.getByText(
            "Not enough generations for the selected volume. Deselect some topics to continue."
          )
        ).toBeInTheDocument();
      });
    });
  });

  describe("Empty topics", () => {
    it("should allow proceeding as single topic when topics array is empty", async () => {
      mockUseTopics.mockReturnValue({
        data: [],
        isLoading: false,
        isError: false,
        error: null,
        refetch: vi.fn(),
      });

      renderComponent();

      // Should show the singleTopicNote message
      await waitFor(() => {
        expect(
          screen.getByText("Document will be a single topic")
        ).toBeInTheDocument();
      });

      // Should have both Back and Next buttons
      const backButtons = screen.getAllByRole("link", { name: /back/i });
      expect(backButtons.length).toBeGreaterThan(0);

      const nextButtons = screen.getAllByRole("link", { name: /next/i });
      expect(nextButtons.length).toBeGreaterThan(0);
    });
  });

  describe("Navigation", () => {
    it("should have correct href on Next button with selected topics", async () => {
      // Increase quota to allow selection
      mockUseQuota.mockReturnValue({
        data: { available: 300, total: 20, resets_at: "2024-12-31" },
        isLoading: false,
        isError: false,
        error: null,
        isPending: false,
      });

      renderComponent();

      // Wait for tree to be rendered
      await waitFor(() => {
        expect(screen.getByTestId("topic-tree")).toBeInTheDocument();
      });

      // Select the parent topic (Topic 1) - find checkbox by its label text
      const checkboxes = screen.getAllByRole("checkbox");
      // Find the checkbox whose label starts with "Topic 1" and doesn't contain "."
      const parentCheckbox = checkboxes.find((cb) => {
        const label = cb.closest("label");
        return (
          label?.textContent?.startsWith("Topic 1") &&
          !label.textContent?.includes(".")
        );
      });
      expect(parentCheckbox).toBeDefined();
      fireEvent.click(parentCheckbox!);

      // Wait for selection to update and Next button to be enabled
      await waitFor(() => {
        const nextButton = screen.getByRole("link", { name: /next/i });
        expect(nextButton).toBeInTheDocument();
        // Check the actual href (next-intl adds locale prefix, and topics are added as query param)
        const href = nextButton.getAttribute("href");
        expect(href).toContain("/en/documents/doc-123/questions");
        expect(href).toContain("topics=");
      });
    });
  });
});
