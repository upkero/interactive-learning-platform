import assert from "node:assert/strict";
import { test } from "node:test";
import { chromium, expect } from "@playwright/test";

// Run against the built Next app with the default same-origin API URL.
// PART_MARKDOWN_APP_URL=http://localhost:3000 node --test tests/integration/part-markdown.test.mjs
const appOrigin = process.env.PART_MARKDOWN_APP_URL;
const partId = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const documentId = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb";
const title = "Math and code notes";
const viewport = { width: 375, height: 812 };
const longFormula = Array.from(
  { length: 60 },
  (_, index) => `x_{${index + 1}}^2`
).join(" + ");

const fixtures = {
  "/api/v1/me": {
    id: "cccccccc-cccc-4ccc-8ccc-cccccccccccc",
    email: "reader@example.test",
    display_name: "Reader",
    locale: "en",
    last_answers: null,
    notify_email: false,
  },
  "/api/v1/me/quota": {
    available: 5,
    monthly_limit: 5,
    period_start: "2026-01-01",
    period_end: "2026-02-01",
  },
  [`/api/v1/parts/${partId}`]: {
    id: partId,
    document_id: documentId,
    index: 0,
    status: "published",
    title,
    content: {
      schema_version: 1,
      title,
      quizzes: [
        {
          type: "numeric",
          prompt: "Quiz after the unclosed formula?",
          ref: "check",
          key: "q-1",
        },
      ],
      sections: [
        {
          anchor: "next-section",
          title: "Next section",
          page: 8,
          topic_id: null,
          source_span: null,
        },
        {
          anchor: "optimization--x--y-",
          title: "Optimization",
          page: 7,
          topic_id: null,
          source_span: null,
        },
      ],
      markdown: [
        "## Optimization $ x + y $",
        "The price rises from $20 to $30. It costs US$ 20 or US$ 30. Стоит $ 20 или $ 30. It costs $20 or A$ 30. Solve $2x+1=5$.",
        "It costs $20 per unit, or $30 per pair. Solve $x^2=4$.",
        "It costs $20 per 1 kg, or $30 per 2 kg. The boxed option costs $20 (1 kg), or A$ 30 (2 kg). Solve $2x+1=5$.",
        "It costs $20/kg or $30/kg. Solve $20/5=4$.",
        "It costs $20/100 g or $30/200 g. Compare $20/(x y)$, $20/(xy)$, and $20/5=4$.",
        "Prices: $20, $ 30. Prices are $\u202f20 or $\u202f30. At $ 20, use $x^2$.",
        `A long inline formula $\\frac{${longFormula}}{2}$ remains in the paragraph.`,
        `$$\n${longFormula}\n$$`,
        '```js\n// example comment\nconst message = "example string";\nconst count = 42;\n```',
        "```c\nint main(void) { return 0; }\n```",
        "```cpp\nnamespace example { int value = 0; }\n```",
        "```cxx\nnamespace example { int value = 0; }\n```",
        "```cc\nnamespace example { int value = 0; }\n```",
        "```diff\n-old\n+new\n```",
        "$$\n\\frac{",
        "## Next section",
        '::quiz{ref="check"}',
      ].join("\n\n"),
    },
  },
  [`/api/v1/documents/${documentId}`]: {
    id: documentId,
    title,
    parts: [],
    status: "done",
    role: "shared",
    page_count: 1,
    source_url: "https://example.test/contents.pdf",
  },
};

test(
  "Э6 styles Markdown code in both themes and scrolls long formulas within the mobile page",
  {
    skip: !appOrigin ? "Set PART_MARKDOWN_APP_URL" : false,
    timeout: 90_000,
  },
  async (t) => {
    const browser = await chromium.launch({
      executablePath: process.env.CHROMIUM_PATH,
    });
    t.after(() => browser.close());

    const page = await browser.newPage({ viewport, isMobile: true });
    await page.route(`${appOrigin}/api/v1/**`, (route) => {
      const path = new URL(route.request().url()).pathname;
      return Object.hasOwn(fixtures, path)
        ? route.fulfill({ json: fixtures[path] })
        : route.fulfill({ status: 404 });
    });
    const response = await page.goto(
      `${appOrigin}/ru/parts/${partId}#optimization--x--y-`
    );
    assert.equal(response.status(), 200);

    const heading = page.locator("h2#optimization--x--y-");
    await expect(heading.locator(".katex math")).toHaveCount(1);
    await expect
      .poll(() =>
        heading.evaluate((node) => {
          const { left, top, width, height } = node.getBoundingClientRect();
          const hit = document.elementFromPoint(
            left + width / 2,
            top + height / 2
          );
          return window.scrollY > 0 && node.contains(hit);
        })
      )
      .toBe(true);
    await expect(
      page.getByRole("link", { name: "Источник: стр. 7" })
    ).toHaveAttribute("href", "https://example.test/contents.pdf#page=7");
    const price = page.locator("p").filter({ hasText: "The price rises" });
    await expect(price).toContainText("The price rises from $20 to $30.");
    await expect(price).toContainText("It costs US$ 20 or US$ 30.");
    await expect(price).toContainText("Стоит $ 20 или $ 30.");
    await expect(price).toContainText("It costs $20 or A$ 30.");
    await expect(price.locator(".katex math annotation")).toHaveText("2x+1=5");

    const unitPrices = page.locator("p").filter({ hasText: "per unit" });
    await expect(unitPrices).toContainText(
      "It costs $20 per unit, or $30 per pair. Solve"
    );
    await expect(unitPrices.locator(".katex math annotation")).toHaveText(
      "x^2=4"
    );
    const quantities = page.locator("p").filter({ hasText: "per 1 kg" });
    await expect(quantities).toContainText(
      "It costs $20 per 1 kg, or $30 per 2 kg."
    );
    await expect(quantities).toContainText(
      "The boxed option costs $20 (1 kg), or A$ 30 (2 kg)."
    );
    await expect(quantities.locator(".katex math annotation")).toHaveText(
      "2x+1=5"
    );
    const rates = page.locator("p").filter({ hasText: "It costs $20/kg" });
    await expect(rates).toContainText("It costs $20/kg or $30/kg.");
    await expect(rates.locator(".katex math annotation")).toHaveText("20/5=4");
    const weightedRates = page
      .locator("p")
      .filter({ hasText: "It costs $20/100 g" });
    await expect(weightedRates).toContainText(
      "It costs $20/100 g or $30/200 g."
    );
    await expect(weightedRates.locator(".katex math annotation")).toHaveText([
      "20/(x y)",
      "20/(xy)",
      "20/5=4",
    ]);
    const ranges = page.locator("p").filter({ hasText: "Prices: " });
    await expect(ranges).toContainText("Prices: $20, $ 30.");
    await expect(ranges).toContainText("Prices are $\u202f20 or $\u202f30.");
    await expect(ranges).toContainText("At $ 20, use");
    await expect(ranges.locator(".katex math annotation")).toHaveText("x^2");
    await expect(page.locator("h2#next-section")).toBeVisible();
    await expect(
      page.getByRole("link", { name: "Источник: стр. 8" })
    ).toHaveAttribute("href", "https://example.test/contents.pdf#page=8");
    await expect(
      page.getByText("Quiz after the unclosed formula?", { exact: true })
    ).toBeVisible();

    const inline = page
      .locator("p")
      .filter({ hasText: "A long inline formula" })
      .locator(".katex");
    await expect(inline).toHaveCSS("overflow-x", "auto");
    await page.evaluate(() => document.fonts.ready);
    const inlineSizes = await inline.evaluate((element) => {
      element.scrollLeft = element.scrollWidth;
      return {
        width: element.clientWidth,
        scrollWidth: element.scrollWidth,
        scrollLeft: element.scrollLeft,
        pageWidth: document.documentElement.scrollWidth,
      };
    });
    assert.ok(inlineSizes.scrollWidth > inlineSizes.width);
    assert.ok(inlineSizes.scrollLeft > 0);
    assert.equal(inlineSizes.pageWidth, viewport.width);

    const formula = page.locator(".katex-display");
    await expect(formula).toBeVisible();
    await expect(formula).toHaveCSS("overflow-x", "auto");
    await expect(formula).toHaveCSS("overflow-y", "hidden");
    await page.evaluate(() => document.fonts.ready);
    const sizes = await formula.evaluate((element) => {
      const terms = element.querySelectorAll(".katex-html .base");
      const { left, right } = element.getBoundingClientRect();
      const firstTerm = terms[0].getBoundingClientRect();
      element.scrollLeft = element.scrollWidth;
      const lastTerm = terms[terms.length - 1].getBoundingClientRect();
      return {
        width: element.clientWidth,
        scrollWidth: element.scrollWidth,
        scrollLeft: element.scrollLeft,
        pageWidth: document.documentElement.scrollWidth,
        firstTermVisible:
          firstTerm.left >= left - 1 && firstTerm.right <= right + 1,
        lastTermVisible:
          lastTerm.left >= left - 1 && lastTerm.right <= right + 1,
      };
    });
    assert.ok(
      sizes.scrollWidth > sizes.width,
      "the formula overflows internally"
    );
    assert.ok(sizes.scrollLeft > 0, "the formula can scroll");
    assert.ok(
      sizes.firstTermVisible && sizes.lastTermVisible,
      "both ends of the formula can be read"
    );
    assert.equal(sizes.pageWidth, viewport.width);

    const labels = { c: "C", cpp: "C++", cxx: "C++", cc: "C++" };
    for (const [language, label] of Object.entries(labels)) {
      const code = page.locator(`pre > code.hljs.language-${language}`);
      await expect(code.locator(".hljs-keyword").first()).toBeVisible();
      assert.equal(
        await code.evaluate(
          (element) => getComputedStyle(element, "::before").content
        ),
        JSON.stringify(label)
      );
    }

    const unlabelled = page.locator("pre > code.hljs.language-diff");
    await expect(unlabelled.locator(".hljs-addition")).toBeVisible();
    assert.equal(
      await unlabelled.evaluate(
        (code) => getComputedStyle(code, "::before").content
      ),
      "none"
    );

    const js = page.locator("pre > code.hljs.language-js");
    const themeColors = {};
    for (const theme of ["light", "dark"]) {
      await page.evaluate((theme) => {
        document.documentElement.dataset.theme = theme;
      }, theme);
      const colors = await js.evaluate((code) => {
        const tokenKinds = ["keyword", "string", "comment", "number"];
        return {
          foreground: getComputedStyle(code).color,
          tokens: tokenKinds.map(
            (kind) =>
              getComputedStyle(code.querySelector(`.hljs-${kind}`)).color
          ),
        };
      });
      assert.equal(
        new Set([colors.foreground, ...colors.tokens]).size,
        5,
        `${theme} gives each token kind its own color`
      );
      themeColors[theme] = colors.tokens;
    }
    for (const [index, color] of themeColors.light.entries()) {
      assert.notEqual(color, themeColors.dark[index]);
    }
  }
);
