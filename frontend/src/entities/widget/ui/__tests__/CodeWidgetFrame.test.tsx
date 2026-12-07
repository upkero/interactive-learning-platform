import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { CodeWidgetFrame } from "../CodeWidgetFrame";
import { WidgetProgramPreview } from "../WidgetProgramPreview";
import { WIDGET_PROGRAM_PREFIX } from "../../model/widget-program";

vi.mock("next-intl", () => ({ useLocale: () => "en" }));
vi.mock("../../preview-config", () => ({
  getWidgetPreviewOrigin: () => "http://127.0.0.1:4193",
  isLoopbackHostname: () => true,
}));
vi.mock("../WidgetProgramPreview", () => ({
  WidgetProgramPreview: vi.fn(() => null),
}));

it("rejects oversized previews before mounting the Worker or an iframe", () => {
  const { container } = render(
    <CodeWidgetFrame
      widget={{
        kind: "code",
        status: "ready",
        title: "Oversized program",
        widget_id: "oversized",
        compiled_js: WIDGET_PROGRAM_PREFIX + " ".repeat(16_384),
      }}
      fallback={<p>Widget unavailable</p>}
    />
  );

  expect(screen.getByText("Widget unavailable")).toBeVisible();
  expect(WidgetProgramPreview).not.toHaveBeenCalled();
  expect(container.querySelector("iframe")).toBeNull();
});
