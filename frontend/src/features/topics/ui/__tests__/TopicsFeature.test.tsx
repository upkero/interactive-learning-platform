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
import { useDocumentStatusGuard, useDocumentTopics } from "@/entities/document";
import { useQuota } from "@/entities/user";
import { useRouter, useSearchParams } from "@/shared/i18n/navigation-client";
import { ApiError } from "@/shared/api/errors";

// Hoisted mocks to ensure they're applied before imports
const {
  mockUseRouter,
  mockUseSearchParams,
  mockUseDocumentTopics,
  mockUseDocumentStatusGuard,
  mockUseQuota,
} = vi.hoisted(() => ({
  mockUseRouter: vi.fn(() => ({ replace: vi.fn(), push: vi.fn() })),
  mockUseSearchParams: vi.fn(() => new URLSearchParams()),
  mockUseDocumentTopics: vi.fn(),
  mockUseDocumentStatusGuard: vi.fn(),
  mockUseQuota: vi.fn(),
}));

vi.mock("@/entities/document", () => ({
  useDocumentStatusGuard: mockUseDocumentStatusGuard,
  useDocumentTopics: mockUseDocumentTopics,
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

function renderWithIntl(ui: React.ReactElement) {
  return render(
    <NextIntlClientProvider locale="en" messages={messages}>
      {ui}
    </NextIntlClientProvider>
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
    mockUseDocumentTopics.mockReturnValue({
      data: mockTopics,
      isLoading: false,
      isError: false,
      error: null,
      refetch: vi.fn(),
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
        const topic1Checkboxes = screen.getAllByRole("checkbox", {
          name: /topic 1/i,
        });
        expect(topic1Checkboxes.length).toBeGreaterThanOrEqual(1);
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

      await waitFor(() => {
        const checkboxes = screen.getAllByRole("checkbox", {
          name: /topic 1/i,
        });
        const parentCheckbox = checkboxes[0];
        fireEvent.click(parentCheckbox);
      });

      await waitFor(() => {
        const childCheckboxes = screen.getAllByRole("checkbox", {
          name: /topic 1.1/i,
        });
        expect(childCheckboxes[0]).toBeChecked();
      });
    });

    it("should display selection summary and cost", async () => {
      renderComponent();

      await waitFor(() => {
        expect(screen.getByText("Selected: 0 (0)")).toBeInTheDocument();
        expect(screen.getByText("Cost: 0")).toBeInTheDocument();
        expect(screen.getByText("Remaining generations")).toBeInTheDocument();
        expect(screen.getByText("10 generations")).toBeInTheDocument();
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
    it("should block proceeding to questions and show emptyBlocked message when topics array is empty", async () => {
      mockUseDocumentTopics.mockReturnValue({
        data: [],
        isLoading: false,
        isError: false,
        error: null,
        refetch: vi.fn(),
      });

      renderComponent();

      await waitFor(() => {
        expect(
          screen.getByText(
            "Generation is impossible: no topics were extracted from this document. Please upload a different material or contact support."
          )
        ).toBeInTheDocument();
      });

      // Should NOT have a Next button (only Back button)
      const nextButtons = screen.queryAllByRole("link", { name: /next/i });
      expect(nextButtons).toHaveLength(0);

      // Should have a Back button
      expect(screen.getByRole("link", { name: /back/i })).toBeInTheDocument();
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
      });

      renderComponent();

      // Select the parent topic (Topic 1)
      const checkboxes = screen.getAllByRole("checkbox", { name: /topic 1/i });
      const parentCheckbox = checkboxes[0];
      fireEvent.click(parentCheckbox);

      // Wait for selection to update and Next button to be enabled
      await waitFor(() => {
        const nextButton = screen.getByRole("link", { name: /next/i });
        expect(nextButton).toBeInTheDocument();
        // Check the actual href (next-intl adds locale prefix)
        const href = nextButton.getAttribute("href");
        expect(href).toBe("/en/documents/doc-123/questions");
      });
    });
  });
});
