import { render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { expect, it, vi } from "vitest";
import messages from "@/shared/i18n/messages/en.json";
import { PartMarkdown } from "../PartMarkdown";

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
