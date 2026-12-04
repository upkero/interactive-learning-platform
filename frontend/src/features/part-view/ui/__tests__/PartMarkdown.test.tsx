import { fireEvent, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import type { ComponentProps } from "react";
import { expect, it, vi } from "vitest";
import messages from "@/shared/i18n/messages/en.json";
import { PartMarkdown } from "../PartMarkdown";

function renderMarkdown(
  markdown: string,
  props: Partial<Omit<ComponentProps<typeof PartMarkdown>, "markdown">> = {}
) {
  return render(
    <NextIntlClientProvider locale="en" messages={messages} timeZone="UTC">
      <PartMarkdown
        markdown={markdown}
        partId="part-1"
        sections={[]}
        images={{}}
        widgets={{}}
        quizzes={[]}
        onHeadings={vi.fn()}
        {...props}
      />
    </NextIntlClientProvider>
  );
}

it("puts each PDF citation next to the Markdown heading matching its section anchor", () => {
  render(
    <NextIntlClientProvider locale="en" messages={messages} timeZone="UTC">
      <PartMarkdown
        markdown={
          "## Protocol\n\nFirst section.\n\n## Protocol\n\nSecond section.\n\n## Local notes"
        }
        partId="part-1"
        sections={[
          {
            title: "Protocol",
            anchor: "protocol",
            topic_id: null,
            source_span: null,
            page: 3,
          },
          {
            title: "Protocol",
            anchor: "protocol-1",
            topic_id: null,
            source_span: null,
            page: 9,
          },
        ]}
        sourceUrl="https://files.example/report.pdf?signature=valid"
        images={{}}
        widgets={{}}
        quizzes={[]}
        onHeadings={vi.fn()}
      />
    </NextIntlClientProvider>
  );

  const [first, second] = screen.getAllByRole("heading", { name: "Protocol" });
  const firstSource = screen.getByRole("link", { name: "Source: p. 3" });
  const secondSource = screen.getByRole("link", { name: "Source: p. 9" });
  expect(first.nextElementSibling).toBe(firstSource);
  expect(second.nextElementSibling).toBe(secondSource);
  expect(firstSource).toHaveAttribute(
    "href",
    "https://files.example/report.pdf?signature=valid#page=3"
  );
  expect(secondSource).toHaveAttribute(
    "href",
    "https://files.example/report.pdf?signature=valid#page=9"
  );
  expect(screen.getAllByRole("link")).toHaveLength(2);
});

it("typesets inline and display math with MathML", () => {
  const { container } = renderMarkdown(
    [
      "Energy is $E = mc^2$.",
      "",
      "$$",
      String.raw`\int_0^1 x^2\,dx`,
      "$$",
    ].join("\n")
  );

  expect(container.querySelector("p > .katex math msup")?.textContent).toBe(
    "c2"
  );
  expect(
    container.querySelector(".katex-display math msubsup")?.textContent
  ).toBe("∫01");
});

it("shows invalid LaTeX in context and renders the next expression", () => {
  const formula = String.raw`\frac{`;
  const { container } = renderMarkdown(`Invalid: $${formula}$. Valid: $x^2$.`);

  expect(container.querySelector(".katex-error")).toHaveTextContent(formula);
  expect(container.querySelector(".katex math msup")?.textContent).toBe("x2");
});

it("keeps TeX source in the contents label and matches the heading's source anchor", () => {
  const onHeadings = vi.fn();
  renderMarkdown("## Energy $E = mc^2$", {
    onHeadings,
    sections: [
      {
        title: "Energy",
        anchor: "energy-e--mc2",
        topic_id: null,
        source_span: null,
        page: 7,
      },
    ],
    sourceUrl: "https://files.example/report.pdf",
  });

  expect(onHeadings).toHaveBeenCalledWith([
    { id: "energy-e--mc2", title: "Energy $E = mc^2$" },
  ]);
  expect(screen.getByRole("link", { name: "Source: p. 7" })).toHaveAttribute(
    "href",
    "https://files.example/report.pdf#page=7"
  );
});

it("keeps published IDs and PDF citations for spaced formulas and duplicate headings", () => {
  const onHeadings = vi.fn();
  const { container } = renderMarkdown(
    "## Optimization $ x + y $\n\n## Optimization $ x + y $",
    {
      onHeadings,
      sections: [
        {
          title: "Optimization",
          anchor: "optimization--x--y-",
          topic_id: null,
          source_span: null,
          page: 4,
        },
        {
          title: "Optimization",
          anchor: "optimization--x--y--1",
          topic_id: null,
          source_span: null,
          page: 12,
        },
      ],
      sourceUrl: "https://files.example/report.pdf#previous",
    }
  );

  const first = container.querySelector("h2#optimization--x--y-");
  const second = container.querySelector("h2#optimization--x--y--1");
  expect(first?.querySelector(".katex math annotation")?.textContent).toBe(
    "x + y"
  );
  expect(second?.querySelector(".katex math annotation")?.textContent).toBe(
    "x + y"
  );
  expect(first?.nextElementSibling).toHaveAttribute(
    "href",
    "https://files.example/report.pdf#page=4"
  );
  expect(second?.nextElementSibling).toHaveAttribute(
    "href",
    "https://files.example/report.pdf#page=12"
  );
  expect(
    onHeadings.mock.lastCall?.[0].map(({ id }: { id: string }) => id)
  ).toEqual(["optimization--x--y-", "optimization--x--y--1"]);
});

it("preserves currency next to inline math in the same paragraph", () => {
  const price = "The price rises from $20 to $30.";
  const prefixedPrice = "It costs US$ 20 or US$ 30.";
  const mixedPrice = "Compare $20 or US$ 30.";
  const { container } = renderMarkdown(
    `${price} ${prefixedPrice} Solve $2x+1=5$. ${mixedPrice} Use $E=mc^2$ or $$2+2$$. Then **$1.25** or $1,200. Use $2 x + 1 $, $ 2 + 2 $, or $20$.`
  );

  const paragraph = container.querySelector("p");
  expect(paragraph).toHaveTextContent(price);
  expect(paragraph).toHaveTextContent(prefixedPrice);
  expect(paragraph).toHaveTextContent(mixedPrice);
  expect(paragraph?.querySelector("strong")).toHaveTextContent("$1.25");
  expect(paragraph).toHaveTextContent("or $1,200.");
  expect(
    Array.from(
      paragraph?.querySelectorAll(".katex math annotation") ?? [],
      (formula) => formula.textContent
    )
  ).toEqual(["2x+1=5", "E=mc^2", "2+2", "2 x + 1 ", "2 + 2", "20"]);
});

it.each([
  ["spaced dollars in Russian prose", "Стоит $ 20 или $ 30."],
  ["an Australian dollar prefix", "It costs $20 or A$ 30."],
])("preserves %s next to valid formulas", (_, prices) => {
  const { container } = renderMarkdown(
    `${prices} Use $x^2$, $2x+1=5$, and $2 sin x$ 30 times.`
  );
  expect(container.querySelector("p")).toHaveTextContent(prices);
  expect(
    Array.from(
      container.querySelectorAll(".katex math annotation"),
      (node) => node.textContent
    )
  ).toEqual(["x^2", "2x+1=5", "2 sin x"]);
});

it("highlights syntax tokens in fenced code and leaves plain and inline code intact", () => {
  const { container } = renderMarkdown(
    [
      "```typescript",
      'const greeting = "hello";',
      "```",
      "",
      "```text",
      "Example text",
      "```",
      "",
      "Use `console.log()` to debug.",
    ].join("\n")
  );

  const code = container.querySelector("pre > code.hljs.language-typescript");
  expect(code?.querySelector(".hljs-keyword")).toHaveTextContent("const");
  expect(code?.querySelector(".hljs-string")).toHaveTextContent('"hello"');
  expect(container.querySelector("pre > code.language-text")).toHaveTextContent(
    "Example text"
  );
  expect(container.querySelector("pre > code.language-text")).not.toHaveClass(
    "hljs"
  );
  expect(container.querySelector("p > code")).toHaveTextContent(
    "console.log()"
  );
  expect(container.querySelector("p > code")).not.toHaveClass("hljs");
});

it("keeps raw HTML out of the DOM and does not trust LaTeX links", () => {
  const { container } = renderMarkdown(
    [
      '<script type="text/plain">Example markup</script>',
      "",
      '<img src="https://files.example/raw.png" alt="Raw image">',
      "",
      String.raw`$\href{https://files.example/report.pdf}{External file}$`,
    ].join("\n")
  );

  expect(container.querySelector("script, img, a")).toBeNull();
  expect(container.querySelector(".katex")).toBeInTheDocument();
});

it("renders widget, image and quiz directives alongside math and code", () => {
  const onWidgetAction = vi.fn();
  const onQuizAnswer = vi.fn();
  const widgetId = "a227f120-c72f-416d-9f8c-b4257d4da72e";
  const imageUrl = "https://files.example/diagram.png";
  const { container } = renderMarkdown(
    [
      "$E = mc^2$",
      "",
      '::widget{ref="demo"}',
      '::widget{ref="pending"}',
      '::widget{ref="fallback"}',
      '::image{ref="diagram"}',
      '::quiz{ref="check"}',
      "",
      "```python",
      'print("hello")',
      "```",
    ].join("\n"),
    {
      widgets: {
        demo: {
          status: "ready",
          kind: "config",
          title: "Interactive demo",
          widget_id: widgetId,
          primitive_id: "demo",
          mode: "watch",
          params: {},
        },
        pending: {
          status: "pending",
          title: "Pending demo",
          fallback: { type: "text", text: "Waiting for the widget" },
        },
        fallback: {
          status: "fallback",
          title: "Fallback demo",
          fallback: { type: "text", text: "The demo as text" },
        },
      },
      images: {
        diagram: {
          image_id: "1b15d033-ecac-4110-ac5c-56fb68ccfddb",
          url: imageUrl,
          caption: "Course diagram",
        },
      },
      quizzes: [
        { type: "numeric", prompt: "What is 2 + 2?", ref: "check", key: "q-1" },
      ],
      renderWidgetActions: (widget, part) => (
        <button onClick={() => onWidgetAction(widget, part)}>
          Widget action
        </button>
      ),
      renderQuiz: (quiz) => (
        <button onClick={() => onQuizAnswer(quiz.key)}>{quiz.prompt}</button>
      ),
    }
  );

  expect(container.querySelector(".katex")).toBeInTheDocument();
  expect(
    container.querySelector("pre > code.hljs.language-python")
  ).toBeInTheDocument();
  expect(screen.getByRole("status")).toHaveTextContent("Pending demo");
  expect(screen.getByText("The demo as text")).toBeInTheDocument();
  expect(screen.getByAltText("Course diagram")).toHaveAttribute(
    "src",
    imageUrl
  );

  fireEvent.click(screen.getByRole("button", { name: "Widget action" }));
  expect(onWidgetAction).toHaveBeenCalledWith(widgetId, "part-1");
  fireEvent.click(screen.getByRole("button", { name: "What is 2 + 2?" }));
  expect(onQuizAnswer).toHaveBeenCalledWith("q-1");
});
