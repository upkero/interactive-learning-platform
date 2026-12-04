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

it("keeps Markdown after an unclosed display fence, including its citation and quiz", () => {
  const { container } = renderMarkdown(
    [
      "$$",
      String.raw`\frac{`,
      "",
      "## Next section",
      "",
      "> Quoted material",
      "",
      '::quiz{ref="check"}',
    ].join("\n"),
    {
      sections: [
        {
          title: "Next section",
          anchor: "next-section",
          page: 4,
          topic_id: null,
          source_span: null,
        },
      ],
      sourceUrl: "https://files.example/report.pdf",
      quizzes: [
        {
          type: "numeric",
          prompt: "Quiz after the formula?",
          ref: "check",
          key: "q-1",
        },
      ],
      renderQuiz: (quiz) => <p>{quiz.prompt}</p>,
    }
  );

  expect(container.querySelector(".katex-error")).toBeNull();
  expect(screen.getByRole("heading", { name: "Next section" })).toHaveAttribute(
    "id",
    "next-section"
  );
  expect(screen.getByRole("link", { name: "Source: p. 4" })).toHaveAttribute(
    "href",
    "https://files.example/report.pdf#page=4"
  );
  expect(container.querySelector("blockquote")).toHaveTextContent(
    "Quoted material"
  );
  expect(screen.getByText("Quiz after the formula?")).toBeInTheDocument();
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

it.each([
  ["an em-dash range", "Цены от $ 20 — $ 30."],
  ["an en-dash range", "Price range: $20–$ 30."],
  ["a comma-separated list", "Prices: $20, $ 30."],
  ["a slash-separated list", "Prices: $ 20 / $ 30."],
  ["a non-breaking space", "Prices are $\u00a020 or $\u00a030."],
  ["a narrow non-breaking space", "Prices are $\u202f20 or $\u202f30."],
  ["a thin space", "Prices are $\u200920 or $\u200930."],
  ["Arabic-Indic digits", "السعر $٢٠ أو $٣٠."],
])("preserves currency in %s", (_, source) => {
  const { container } = renderMarkdown(source);
  expect(container.querySelector("p")?.textContent).toBe(source);
  expect(container.querySelector(".katex")).toBeNull();
});

it("preserves Markdown emphasis between prices", () => {
  const { container } = renderMarkdown("The price went from $ 20 **to** $ 30.");
  expect(container.querySelector("p")).toHaveTextContent(
    "The price went from $ 20 to $ 30."
  );
  expect(container.querySelector("strong")).toHaveTextContent("to");
  expect(container.querySelector(".katex")).toBeNull();
});

it("keeps a price before a formula and renders padded and adjacent formulas", () => {
  const { container } = renderMarkdown(
    String.raw`At $ 20, use $x^2$. Evaluate $2 sin x $ and $2 kg $. The result is $x^2$1. The map is $2\to 3$.`
  );
  expect(container.querySelector("p")).toHaveTextContent("At $ 20, use");
  expect(
    Array.from(
      container.querySelectorAll(".katex math annotation"),
      (node) => node.textContent
    )
  ).toEqual(["x^2", "2 sin x ", "2 kg ", "x^2", String.raw`2\to 3`]);
});

it.each([
  ["unit prices", "It costs $20 per unit, or $30 per pair. Solve"],
  ["a spaced second price", "It costs $20 per unit, or $ 30 per pair. Solve"],
  [
    "prices across sentences",
    "It costs $20 each. Compare $30 per pair, then solve",
  ],
  [
    "a conjunction without punctuation",
    "It costs $20 per unit or $30 per pair. Solve",
  ],
  ["an unlisted connector", "It costs $20 each versus $30 per pair. Solve"],
])("preserves %s and the next inline formula", (_, prices) => {
  const { container } = renderMarkdown(`${prices} $x^2=4$.`);
  expect(container.querySelector("p")).toHaveTextContent(prices);
  expect(
    Array.from(
      container.querySelectorAll(".katex math annotation"),
      (node) => node.textContent
    )
  ).toEqual(["x^2=4"]);
});

it.each([
  [
    "quantities in price descriptions",
    "It costs $20 per 1 kg, or $30 per 2 kg.",
  ],
  ["parenthesized descriptions", "It costs $20 (per unit) or $30 (per pair)."],
  [
    "parenthesized quantities and a currency prefix",
    "It costs $20 (1 kg), or A$ 30 (2 kg).",
  ],
  [
    "a percentage in the description",
    "It costs $20 with a 10% fee, or $30 as a bundle.",
  ],
  [
    "grouped amounts and Cyrillic descriptions",
    "Прайс: $1\u202f200 (за 1 кг), либо $2\u202f000 (за 2 кг).",
  ],
  ["typographic quotes and a dash", "Prices: $20 ‘for 1 kg’—$30 ‘for 2 kg’."],
])("preserves %s beside a genuine formula", (_, prices) => {
  const { container } = renderMarkdown(`${prices} Solve $2x+1=5$.`);
  expect(container.querySelector("p")?.textContent).toContain(prices);
  expect(
    Array.from(
      container.querySelectorAll(".katex math annotation"),
      (node) => node.textContent
    )
  ).toEqual(["2x+1=5"]);
});

it.each([
  ["compact tariffs", "It costs $20/kg or $30/kg."],
  ["single-letter rate units", "It costs $20/h or $30/h."],
  ["spaced tariffs", "It costs $20 / kg or A$ 30 / kg."],
  ["tariffs with a written denominator", "It costs $20/hour or $30/hour."],
  [
    "tariffs with a denominator that is also a math function",
    "It costs $20/min or $30/min.",
  ],
])("preserves %s beside division", (_, prices) => {
  const { container } = renderMarkdown(
    `${prices} Solve $20/5=4$. Units: $20/kg$, $20/(sin x)$, and $20/velocity$.`
  );
  expect(container.querySelector("p")?.textContent).toContain(prices);
  expect(
    Array.from(
      container.querySelectorAll(".katex math annotation"),
      (node) => node.textContent
    )
  ).toEqual(["20/5=4", "20/kg", "20/(sin x)", "20/velocity"]);
});

it.each([
  ["quantified tariffs", "It costs $20/100 g or $30/200 g."],
  ["compact quantities", "It costs $20/100g or $30/200g."],
  [
    "decimal quantities and non-breaking spaces",
    "It costs $20/0.1\u00a0kg or $30/0.2\u00a0kg.",
  ],
  ["parenthesized units", "It costs $20/(kg) or $30/(kg)."],
  ["parenthesized quantities", "It costs $20/(100 g) or $30/(200 g)."],
])("preserves %s beside products in a denominator", (_, prices) => {
  const { container } = renderMarkdown(
    `${prices} Compare $20/(x y)$, $20/(xy)$, $20/x y$, and $20/5=4$.`
  );
  expect(container.querySelector("p")?.textContent).toContain(prices);
  expect(
    Array.from(
      container.querySelectorAll(".katex math annotation"),
      (node) => node.textContent
    )
  ).toEqual(["20/(x y)", "20/(xy)", "20/x y", "20/5=4"]);
});

it("keeps a product or function after a grouped denominator", () => {
  const { container } = renderMarkdown(
    "Compare $20/(x) yz$ with $20/(kg) sin x$."
  );
  expect(
    Array.from(
      container.querySelectorAll(".katex math annotation"),
      (node) => node.textContent
    )
  ).toEqual(["20/(x) yz", "20/(kg) sin x"]);
});

it("keeps numeric formulas with units, named functions, grouping and TeX commands", () => {
  const { container } = renderMarkdown(
    String.raw`Use $2 kg $, $2 sin x $, $2 (x+1)$, $2 (theta+1)$, $2 kg·m/s^2$, $2 kg m^{-2}$, $2 \text{per kg}$ and $$20 per 1 kg$$; finish with $x^2$1.`
  );
  expect(
    Array.from(
      container.querySelectorAll(".katex math annotation"),
      (node) => node.textContent
    )
  ).toEqual([
    "2 kg ",
    "2 sin x ",
    "2 (x+1)",
    "2 (theta+1)",
    "2 kg·m/s^2",
    "2 kg m^{-2}",
    String.raw`2 \text{per kg}`,
    "20 per 1 kg",
    "x^2",
  ]);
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
