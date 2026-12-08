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
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { NextIntlClientProvider } from "next-intl";
import { QuestionsFeature } from "../QuestionsFeature";
import { useStartGeneration, usePlan } from "@/features/questions/api";
import { useMe, useQuota } from "@/entities/user";
import { useDocumentStatusGuard } from "@/entities/document";
import { useRouter, useSearchParams } from "@/shared/i18n/navigation-client";
import { ApiError } from "@/shared/api/errors";
import { useUpdatePreferences } from "@/entities/user";

// Hoisted mocks to ensure they're applied before imports
const {
  mockUseRouter,
  mockUseSearchParams,
  mockUseMe,
  mockUseQuota,
  mockUseDocumentStatusGuard,
  mockUseStartGeneration,
  mockUsePlan,
  mockUseUpdatePreferences,
} = vi.hoisted(() => ({
  mockUseRouter: vi.fn(() => ({ replace: vi.fn(), push: vi.fn() })),
  mockUseSearchParams: vi.fn(() => new URLSearchParams()),
  mockUseMe: vi.fn(),
  mockUseQuota: vi.fn(),
  mockUseDocumentStatusGuard: vi.fn(),
  mockUseStartGeneration: vi.fn(),
  mockUsePlan: vi.fn(),
  mockUseUpdatePreferences: vi.fn(),
}));

vi.mock("@/features/questions/api", () => ({
  useStartGeneration: mockUseStartGeneration,
  usePlan: mockUsePlan,
}));

vi.mock("@/entities/user", () => ({
  useMe: mockUseMe,
  useQuota: mockUseQuota,
  useUpdatePreferences: mockUseUpdatePreferences,
}));

vi.mock("@/entities/document", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/entities/document")>()),
  useDocumentStatusGuard: mockUseDocumentStatusGuard,
}));

vi.mock("@/shared/i18n/navigation-client", () => ({
  useRouter: mockUseRouter,
  useSearchParams: mockUseSearchParams,
}));

// Test messages
const messages = {
  topics: {
    planPreviewTitle: "Study guide part structure",
    partTokens: "{tokens} tokens",
  },
  questions: {
    title: "Generation Options",
    levelLabel: "Background level",
    levelNovice: "Novice",
    levelIntermediate: "Intermediate",
    levelAdvanced: "Advanced",
    depthLabel: "Depth",
    depthOverview: "Overview",
    depthStandard: "Standard",
    depthDeep: "Deep",
    goalLabel: "Learning goal",
    goalRefresh: "Refresh memory",
    goalExam: "Exam preparation",
    goalUnderstand: "Understand the topic",
    notifyEmailLabel: "Send an email notification when ready",
    confirmSpend: "Will spend: {cost}. Remaining after start: {remaining}.",
    startButton: "Start generation",
    noTopicsSelected: "No topics selected. Go back to select topics.",
    backToTopics: "Back to topics",
    costLabel: "Cost",
    summaryTitle: "Before generation",
    remainingLabel: "Remaining generations",
    planPreviewTitle: "Study guide part structure",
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
    http_error: "Network connection error. Please try again.",
    unknown_error: "An unexpected error occurred.",
    document_not_found: "The requested material was not found.",
    document_not_ready:
      "The document is not ready yet. Wait for parsing to complete.",
    quota_exceeded:
      "Not enough available generations to complete this operation.",
    processing_limit_reached: "Processing limit reached. Try again later.",
    internal_server_error: "An unexpected error occurred.",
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
};

// Mock data
const mockMeData = {
  id: "user-123",
  email: "test@example.com",
  display_name: "Test User",
  locale: "en",
  notify_email: false,
  last_answers: {
    level: "advanced",
    depth: "deep",
    goal: "exam",
  },
};

const mockPlan = {
  cost: 2,
  available: 10,
  parts: [
    { index: 1, title: "Part 1", tokens: 150 },
    { index: 2, title: "Part 2", tokens: 150 },
  ],
};

function renderWithIntl(ui: React.ReactElement) {
  const queryClient = new QueryClient();
  return render(
    <QueryClientProvider client={queryClient}>
      <NextIntlClientProvider locale="en" messages={messages}>
        {ui}
      </NextIntlClientProvider>
    </QueryClientProvider>
  );
}

describe("QuestionsFeature", () => {
  const mockRouter = { replace: vi.fn(), push: vi.fn() };
  const mockSearchParams = new URLSearchParams("topics=topic-1,topic-2");

  beforeEach(() => {
    vi.clearAllMocks();
    mockUseRouter.mockReturnValue(mockRouter);
    mockUseSearchParams.mockReturnValue(mockSearchParams);
    mockUseDocumentStatusGuard.mockReturnValue({
      isLoading: false,
      error: null,
      hasRedirected: false,
    });
    mockUseMe.mockReturnValue({
      data: mockMeData,
      isLoading: false,
      isError: false,
      error: null,
    });
    mockUseQuota.mockReturnValue({
      data: { available: 10, total: 20, resets_at: "2024-12-31" },
      isLoading: false,
      isError: false,
      error: null,
    });
    mockUsePlan.mockReturnValue({
      data: mockPlan,
      isLoading: false,
      isError: false,
      isSuccess: true,
      fetchStatus: "idle",
      error: null,
    });
    mockUseUpdatePreferences.mockReturnValue({
      mutateAsync: vi.fn().mockResolvedValue(undefined),
      isPending: false,
      isError: false,
      error: null,
    });
  });

  afterEach(() => {
    vi.resetAllMocks();
    cleanup();
  });

  function renderComponent() {
    return renderWithIntl(<QuestionsFeature documentId="doc-123" />);
  }

  describe("Initial form values from useMe()", () => {
    it("should initialize form with last_answers from meQuery", async () => {
      renderComponent();

      // Wait for form to initialize
      await waitFor(() => {
        const levelRadio = screen.getByRole("radio", { name: /advanced/i });
        expect(levelRadio).toBeChecked();

        const depthRadio = screen.getByRole("radio", { name: /deep/i });
        expect(depthRadio).toBeChecked();

        const goalRadio = screen.getByRole("radio", {
          name: /exam preparation/i,
        });
        expect(goalRadio).toBeChecked();
      });
    });

    it("should initialize notify_email from meQuery", async () => {
      (useMe as vi.Mock).mockReturnValue({
        data: { ...mockMeData, notify_email: true },
        isLoading: false,
        isError: false,
        error: null,
      });

      renderComponent();

      await waitFor(() => {
        const notifyCheckbox = screen.getByRole("checkbox", {
          name: /send an email notification when ready/i,
        });
        expect(notifyCheckbox).toBeChecked();
      });
    });
  });

  it("requires a level when the user has no saved answers", () => {
    mockUseMe.mockReturnValue({
      data: { ...mockMeData, last_answers: null },
    });
    renderComponent();
    const start = screen.getByRole("button", { name: /start generation/i });
    expect(start).toBeDisabled();
    fireEvent.click(screen.getByRole("radio", { name: /novice/i }));
    expect(start).toBeEnabled();
  });

  it("shows a retry when a server plan cannot be calculated", () => {
    const refetch = vi.fn();
    mockUsePlan.mockReturnValue({
      isError: true,
      error: new ApiError(422, "unknown_topic"),
      refetch,
    });
    renderComponent();
    expect(screen.getByRole("alert")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /start generation/i })
    ).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(refetch).toHaveBeenCalledTimes(1);
  });

  describe("Plan display from usePlan", () => {
    it("should display cost and remaining from plan", async () => {
      renderComponent();

      await waitFor(() => {
        expect(screen.getByText("Cost")).toBeInTheDocument();
        expect(screen.getByText("2")).toBeInTheDocument();
        expect(screen.getByText("Remaining generations")).toBeInTheDocument();
        expect(screen.getByText("10")).toBeInTheDocument();
      });

      // Check parts preview
      await waitFor(() => {
        expect(screen.getByText("Part 1")).toBeInTheDocument();
        expect(screen.getByText("Part 2")).toBeInTheDocument();
      });
    });

    it("should show quota warning when cost exceeds available", async () => {
      (usePlan as vi.Mock).mockReturnValue({
        data: { cost: 15, available: 10, parts: [] },
        isSuccess: true,
        fetchStatus: "idle",
        isLoading: false,
        isError: false,
        error: null,
      });

      renderComponent();

      await waitFor(() => {
        expect(
          screen.getByText(
            "Not enough available generations to complete this operation."
          )
        ).toBeInTheDocument();
      });
    });
  });

  describe("Submit protection (inFlightRef)", () => {
    it("should prevent double submission when inFlightRef is set", async () => {
      const mutateAsync = vi.fn(() => new Promise(() => {}));
      mockUseStartGeneration.mockReturnValue({ mutateAsync });
      renderComponent();

      const button = screen.getByRole("button", { name: /start generation/i });
      act(() => {
        button.click();
        button.click();
      });

      expect(mutateAsync).toHaveBeenCalledTimes(1);
      expect(mutateAsync).toHaveBeenCalledWith({
        documentId: "doc-123",
        topicIds: ["topic-1", "topic-2"],
        answers: mockMeData.last_answers,
      });
      expect(mockRouter.replace).not.toHaveBeenCalled();
    });
  });

  describe("Error handling", () => {
    it("returns to topics with the quota notice and the original selection", async () => {
      const error = new ApiError(402, "quota_exceeded", "Quota exceeded");
      const mutateAsync = vi.fn().mockRejectedValue(error);
      mockUseStartGeneration.mockReturnValue({ mutateAsync });
      mockUseSearchParams.mockReturnValue(
        new URLSearchParams("topics=topic-3%2Ctopic-1%2Ctopic-2")
      );

      renderComponent();
      fireEvent.click(
        screen.getByRole("button", { name: /start generation/i })
      );

      await waitFor(() => {
        expect(mockRouter.replace).toHaveBeenCalledTimes(1);
      });
      expect(mutateAsync).toHaveBeenCalledWith({
        documentId: "doc-123",
        topicIds: ["topic-1", "topic-2", "topic-3"],
        answers: mockMeData.last_answers,
      });
      const destination = new URL(
        mockRouter.replace.mock.calls[0][0],
        "https://example.test"
      );
      expect(destination.pathname).toBe("/documents/doc-123/topics");
      expect(destination.searchParams.get("error")).toBe("quota_exceeded");
      expect(destination.searchParams.get("topics")).toBe(
        "topic-1,topic-2,topic-3"
      );
    });

    it.each(["plan", "generate"])(
      "returns to upload when %s reports that parsing is incomplete",
      async (stage) => {
        const error = ApiError.fromPayload(409, {
          error_code: "document_not_ready",
          status: "parsing",
        });
        if (stage === "plan") {
          mockUsePlan.mockReturnValue({
            isError: true,
            fetchStatus: "idle",
            error,
          });
        } else {
          mockUseStartGeneration.mockReturnValue({
            mutateAsync: vi.fn().mockRejectedValue(error),
          });
        }
        renderComponent();
        if (stage === "generate") {
          fireEvent.click(
            screen.getByRole("button", { name: /start generation/i })
          );
        }

        await waitFor(() => {
          expect(mockRouter.replace).toHaveBeenCalledExactlyOnceWith(
            "/upload?document=doc-123"
          );
        });
      }
    );

    it("opens progress when the document is already generating", async () => {
      const error = ApiError.fromPayload(409, {
        error_code: "document_not_ready",
        status: "generating",
      });
      mockUseStartGeneration.mockReturnValue({
        mutateAsync: vi.fn().mockRejectedValue(error),
      });
      renderComponent();
      fireEvent.click(
        screen.getByRole("button", { name: /start generation/i })
      );

      await waitFor(() => {
        expect(mockRouter.replace).toHaveBeenCalledExactlyOnceWith(
          "/documents/doc-123/progress"
        );
      });
    });

    it.each([
      [new ApiError(409, "http_error"), messages.errors.http_error],
      [
        ApiError.fromPayload(409, {
          error_code: "document_not_ready",
          detail: "Source text for selected topics is not available.",
        }),
        messages.errors.document_not_ready,
      ],
    ])(
      "allows recovery from a conflict without a document status",
      async (error, message) => {
        mockUseStartGeneration.mockReturnValue({
          mutateAsync: vi.fn().mockRejectedValue(error),
        });
        renderComponent();
        const start = screen.getByRole("button", { name: /start generation/i });
        fireEvent.click(start);

        expect(await screen.findByRole("alert")).toHaveTextContent(message);
        expect(start).toBeEnabled();
        expect(screen.getByRole("link", { name: "Back" })).toHaveAttribute(
          "href",
          "/en/documents/doc-123/topics?topics=topic-1%2Ctopic-2"
        );
        expect(mockRouter.replace).not.toHaveBeenCalled();
      }
    );

    it("should show error and stay on page for processing_limit_reached", async () => {
      const error = new ApiError(
        429,
        "processing_limit_reached",
        "Processing limit reached"
      );
      (useStartGeneration as vi.Mock).mockReturnValue({
        mutateAsync: vi.fn().mockRejectedValue(error),
        isPending: false,
        isError: true,
        error: error,
      });

      renderComponent();

      await waitFor(() => {
        const startButton = screen.getByRole("button", {
          name: /start generation/i,
        });
        fireEvent.click(startButton);
      });

      // Should show error on page, not redirect
      await waitFor(() => {
        expect(
          screen.getByText("Processing limit reached. Try again later.")
        ).toBeInTheDocument();
      });

      // Should not redirect to progress
      expect(mockRouter.replace).not.toHaveBeenCalledWith(
        "/documents/doc-123/progress?topics=topic-1%2Ctopic-2"
      );
    });

    it("should show translated error for unknown errors", async () => {
      const error = new ApiError(
        500,
        "internal_server_error",
        "Internal server error"
      );
      (useStartGeneration as vi.Mock).mockReturnValue({
        mutateAsync: vi.fn().mockRejectedValue(error),
        isPending: false,
        isError: true,
        error: error,
      });

      renderComponent();

      await waitFor(() => {
        const startButton = screen.getByRole("button", {
          name: /start generation/i,
        });
        fireEvent.click(startButton);
      });

      await waitFor(() => {
        expect(
          screen.getByText("An unexpected error occurred.")
        ).toBeInTheDocument();
      });
    });
  });

  describe("Successful generation", () => {
    it("should call PATCH /me if notify_email changed, then navigate to progress", async () => {
      const mutateAsyncMock = vi
        .fn()
        .mockResolvedValue({ part_ids: ["part-1"] });
      (useStartGeneration as vi.Mock).mockReturnValue({
        mutateAsync: mutateAsyncMock,
        isPending: false,
        isError: false,
        error: null,
      });

      // Mock meQuery with notify_email = false
      (useMe as vi.Mock).mockReturnValue({
        data: { ...mockMeData, notify_email: false },
        isLoading: false,
        isError: false,
        error: null,
      });

      // Reset the updatePreferences mock for this test
      const updatePrefsMock = vi.fn().mockResolvedValue(undefined);
      mockUseUpdatePreferences.mockReturnValue({
        mutate: updatePrefsMock,
        isPending: false,
        isError: false,
        error: null,
      });

      renderComponent();

      await waitFor(() => {
        expect(screen.getByText(/start generation/i)).toBeInTheDocument();
      });

      // Check the checkbox to enable notify_email
      const notifyCheckbox = screen.getByRole("checkbox", {
        name: /send an email notification when ready/i,
      });
      await act(async () => {
        fireEvent.click(notifyCheckbox);
      });

      expect(updatePrefsMock).toHaveBeenCalledWith({ notify_email: true });
      expect(mutateAsyncMock).not.toHaveBeenCalled();
      fireEvent.click(
        screen.getByRole("button", { name: /start generation/i })
      );

      await waitFor(() => {
        expect(mockRouter.replace).toHaveBeenCalledWith(
          "/documents/doc-123/progress?topics=topic-1%2Ctopic-2"
        );
      });
    });

    it("should NOT call PATCH /me if notify_email unchanged", async () => {
      const mutateAsyncMock = vi
        .fn()
        .mockResolvedValue({ part_ids: ["part-1"] });
      (useStartGeneration as vi.Mock).mockReturnValue({
        mutateAsync: mutateAsyncMock,
        isPending: false,
        isError: false,
        error: null,
      });

      // Reset the updatePreferences mock for this test
      const updatePrefsMock = vi.fn().mockResolvedValue(undefined);
      mockUseUpdatePreferences.mockReturnValue({
        mutate: updatePrefsMock,
        isPending: false,
        isError: false,
        error: null,
      });

      renderComponent();

      await waitFor(() => {
        expect(screen.getByText(/start generation/i)).toBeInTheDocument();
      });

      // Don't change notify_email
      const startButton = screen.getByText(/start generation/i);
      fireEvent.click(startButton);

      await waitFor(() => {
        expect(updatePrefsMock).not.toHaveBeenCalled();
      });

      await waitFor(() => {
        expect(mockRouter.replace).toHaveBeenCalledWith(
          "/documents/doc-123/progress?topics=topic-1%2Ctopic-2"
        );
      });
    });
  });

  describe("Navigation", () => {
    it("links back to the same selection", () => {
      renderComponent();
      expect(screen.getByRole("link", { name: "Back" })).toHaveAttribute(
        "href",
        "/en/documents/doc-123/topics?topics=topic-1%2Ctopic-2"
      );
    });
  });

  describe("Empty topics handling", () => {
    it("should show warning and redirect to topics when no topics selected", async () => {
      mockUseSearchParams.mockReturnValue(new URLSearchParams());

      renderComponent();

      await waitFor(() => {
        expect(
          screen.getByText("No topics selected. Go back to select topics.")
        ).toBeInTheDocument();
        const backLinks = screen.getAllByRole("link", {
          name: /back to topics/i,
        });
        expect(backLinks.length).toBeGreaterThan(0);
      });
    });
  });
});
