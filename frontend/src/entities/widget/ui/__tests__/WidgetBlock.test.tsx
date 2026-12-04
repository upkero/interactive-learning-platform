import { render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";
import { z } from "zod";
import type { Widget } from "../../model";
import { WidgetBlock } from "../WidgetBlock";
import messages from "@/shared/i18n/messages/en.json";

vi.mock("@grasp/primitives/registry", () => ({
  getPrimitive: (id: string) =>
    id === "graph"
      ? {
          modes: ["watch"],
          paramsSchema: z.object({ label: z.string() }),
          component: ({ params }: { params: { label: string } }) => (
            <div>{params.label}</div>
          ),
        }
      : undefined,
}));

const imageId = "dc6d02ce-7c74-4c33-9fd8-12b23ac41a4f";
const widgetId = "a39b584f-92e1-4f2e-be1e-83847f4351a2";
const config = {
  status: "ready",
  kind: "config",
  widget_id: widgetId,
  title: "Graph",
  mode: "watch",
  primitive_id: "graph",
  params: { label: "Interactive graph" },
} satisfies Widget;
const code = {
  status: "ready",
  kind: "code",
  widget_id: widgetId,
  title: "Code",
  compiled_js: "export default function Widget() { return null; }",
  mode: "watch",
} satisfies Widget;

function renderWidget(widget: Widget, images = {}) {
  const renderActions = vi.fn(() => <button type="button">Report</button>);
  const view = render(
    <NextIntlClientProvider locale="en" messages={messages} timeZone="UTC">
      <WidgetBlock
        widget={widget}
        images={images}
        partId="part-1"
        renderActions={renderActions}
      />
    </NextIntlClientProvider>
  );
  return { ...view, renderActions };
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllEnvs();
});

describe("WidgetBlock", () => {
  it("renders a validated primitive and passes the widget ID to report actions", () => {
    const { renderActions } = renderWidget(config);
    expect(screen.getByText("Interactive graph")).toBeVisible();
    expect(renderActions).toHaveBeenCalledWith(widgetId, "part-1");
  });

  it.each([
    { ...config, mode: "steps" },
    { ...config, primitive_id: "missing" },
    { ...config, params: { label: 17 } },
  ])("falls back silently for an unsupported config", (widget) => {
    const consoleError = vi
      .spyOn(console, "error")
      .mockImplementation(() => {});
    renderWidget(widget);
    expect(screen.getByText(messages.viewer.widgetFallback)).toBeVisible();
    expect(consoleError).not.toHaveBeenCalled();
  });

  it("keeps the code fallback by default even if a host is configured", () => {
    vi.stubEnv("NODE_ENV", "development");
    vi.stubEnv("NEXT_PUBLIC_ENABLE_WIDGET_PREVIEW", "");
    vi.stubEnv("NEXT_PUBLIC_WIDGET_HOST_URL", "http://127.0.0.1:4322");
    const { container } = renderWidget(code);
    expect(screen.getByText(messages.viewer.widgetFallback)).toBeVisible();
    expect(container.querySelector("iframe")).toBeNull();
  });

  it.each([
    undefined,
    "https://disallowed.example",
    "http://127.0.0.1:4322/?x=1",
  ])(
    "keeps the code fallback if the preview host %s is absent or invalid",
    (origin) => {
      vi.stubEnv("NODE_ENV", "development");
      vi.stubEnv("NEXT_PUBLIC_ENABLE_WIDGET_PREVIEW", "true");
      vi.stubEnv("NEXT_PUBLIC_WIDGET_HOST_URL", origin);
      const { container } = renderWidget(code);
      expect(screen.getByText(messages.viewer.widgetFallback)).toBeVisible();
      expect(container.querySelector("iframe")).toBeNull();
    }
  );

  it("boots a sandboxed code frame on the separate preview host", () => {
    vi.stubEnv("NODE_ENV", "development");
    vi.stubEnv("NEXT_PUBLIC_ENABLE_WIDGET_PREVIEW", "true");
    vi.stubEnv("NEXT_PUBLIC_WIDGET_HOST_URL", "http://127.0.0.1:4322/");
    const { renderActions } = renderWidget(code);
    const frame = screen.getByTitle("Code");
    expect(frame).toHaveAttribute("src", "http://127.0.0.1:4322/host.html");
    expect(frame).toHaveAttribute("sandbox", "allow-scripts");
    expect(frame).toHaveAttribute("referrerPolicy", "no-referrer");
    expect(renderActions).toHaveBeenCalledWith(widgetId, "part-1");
  });

  it.each([
    ["development", window.location.origin],
    ["production", "http://127.0.0.1:4322"],
  ])("fails closed in %s with host %s", (environment, origin) => {
    vi.stubEnv("NODE_ENV", environment);
    vi.stubEnv("NEXT_PUBLIC_ENABLE_WIDGET_PREVIEW", "true");
    vi.stubEnv("NEXT_PUBLIC_WIDGET_HOST_URL", origin);
    const { container } = renderWidget(code);
    expect(screen.getByText(messages.viewer.widgetFallback)).toBeVisible();
    expect(container.querySelector("iframe")).toBeNull();
  });

  it("shows loading for a pending widget and keeps report actions unavailable", () => {
    const { renderActions } = renderWidget({
      status: "pending",
      title: "Pending",
      fallback: { type: "text", text: "Fallback text" },
    });
    expect(screen.getByText(messages.viewer.widgetPending)).toBeVisible();
    expect(screen.queryByText("Fallback text")).toBeNull();
    expect(renderActions).not.toHaveBeenCalled();
  });

  it("uses the fallback URL and finds image metadata by UUID under a Markdown alias", () => {
    renderWidget(
      {
        status: "fallback",
        title: "Graph",
        fallback: {
          type: "image",
          image_id: imageId,
          url: "https://storage.example/figure.png?signature=valid",
        },
      },
      {
        markdown_alias: {
          image_id: imageId,
          url: "https://storage.example/figure.png?signature=old",
          caption: "Chart caption",
        },
      }
    );

    expect(
      screen
        .getAllByRole("img", { name: "Chart caption" })
        .find((element) => element.tagName === "IMG")
    ).toHaveAttribute(
      "src",
      "https://storage.example/figure.png?signature=valid"
    );
  });

  it("renders a signed fallback that has no separate image entry", () => {
    renderWidget({
      status: "fallback",
      title: "Backup graph",
      fallback: {
        type: "image",
        image_id: imageId,
        url: "https://storage.example/backup.png",
      },
    });
    expect(
      screen
        .getAllByRole("img", { name: "Backup graph" })
        .find((element) => element.tagName === "IMG")
    ).toHaveAttribute("src", "https://storage.example/backup.png");
  });
});
