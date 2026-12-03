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

afterEach(() => vi.restoreAllMocks());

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

  it("does not start a code iframe while the shared host dependency is pending", () => {
    const { container } = renderWidget({
      status: "ready",
      kind: "code",
      widget_id: widgetId,
      title: "Code",
      compiled_js: "export default 1",
    });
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
