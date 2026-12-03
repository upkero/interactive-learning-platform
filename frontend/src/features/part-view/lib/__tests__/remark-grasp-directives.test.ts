import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { createElement } from "react";
import ReactMarkdown from "react-markdown";
import remarkDirective from "remark-directive";
import { remarkGraspDirectives } from "../remark-grasp-directives";

function renderMarkdown(markdown: string) {
  return renderToStaticMarkup(
    createElement(ReactMarkdown, {
      children: markdown,
      remarkPlugins: [remarkDirective, remarkGraspDirectives],
      skipHtml: true,
    })
  );
}

describe("remarkGraspDirectives", () => {
  it.each([
    ['::widget{ref="w1"}', "widget", "w1"],
    ['::image{id="img_1"}', "image", "img_1"],
    ['::quiz{ref="q1"}', "quiz", "q1"],
  ])("renders %s with its reference", (source, name, key) => {
    expect(renderMarkdown(source)).toContain(
      `<grasp-${name} data-key="${key}">`
    );
  });

  it("drops consecutive invalid directives without skipping the following widget", () => {
    const html = renderMarkdown(
      '::unknown{ref="x"}\n\n::image{}\n\n::widget{ref="good"}'
    );
    expect(html).toBe('<grasp-widget data-key="good"></grasp-widget>');
  });

  it("discards raw HTML and unsafe link targets", () => {
    const html = renderMarkdown(
      '<script>alert(1)</script>\n\n<img src="x" onerror="alert(1)">\n\n[link](javascript:alert%281%29)\n\n**bold**'
    );
    expect(html).toContain("<strong>bold</strong>");
    expect(html).not.toMatch(/<script|<img|onerror|href="javascript:/i);
  });
});
