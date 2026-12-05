import { randomUUID } from "node:crypto";
import { join } from "node:path";
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const sourceFile = join(__dirname, "fixtures", "mathematics.md");
const quizPrompt = "What is 2 × 5?";
const wcagTags = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"];

async function checkMobileScreen(page: Page, screen: string) {
  expect
    .soft(
      await page.evaluate(() => ({
        viewport: window.innerWidth,
        scrollWidth: Math.max(
          document.documentElement.scrollWidth,
          document.body.scrollWidth
        ),
      })),
      `${screen} fits the 360px viewport`
    )
    .toEqual({ viewport: 360, scrollWidth: 360 });

  await page.evaluate(async () => {
    const animations = document
      .getAnimations()
      .filter(({ effect }) =>
        Number.isFinite(effect?.getComputedTiming().endTime)
      );
    await Promise.allSettled(animations.map(({ finished }) => finished));
  });
  const { violations } = await new AxeBuilder({ page })
    .withTags(wcagTags)
    .analyze();
  if (violations.length) {
    await test.info().attach(`${screen}-axe`, {
      body: JSON.stringify(violations, null, 2),
      contentType: "application/json",
    });
  }
  expect
    .soft(
      violations.map(({ id, nodes }) => ({
        id,
        targets: nodes.map(({ target }) => target),
      })),
      `${screen} satisfies axe WCAG 2.1 A/AA rules`
    )
    .toEqual([]);
}

test("register, publish a Markdown study guide, and answer its quiz", async ({
  page,
  context,
  isMobile,
  colorScheme,
}) => {
  const html = page.locator("html");
  const scheme = colorScheme === "dark" ? "dark" : "light";
  const audit = async (screen: string) => {
    if (isMobile) await checkMobileScreen(page, screen);
  };

  await test.step("Register a new account", async () => {
    await page.goto("/en/register");
    await expect(html).toHaveAttribute("lang", "en");
    await page
      .getByLabel("Email", { exact: true })
      .fill(`e2e-${randomUUID()}@example.com`);
    await page
      .getByLabel("Password", { exact: true })
      .fill("Grasp-E2E-test-2026!");
    await page.getByRole("button", { name: "Sign up", exact: true }).click();
    await expect(page).toHaveURL(/\/en\/materials$/);
  });

  await test.step("E1 · My Materials", async () => {
    await expect(
      page.getByRole("heading", { name: "My Materials" })
    ).toBeVisible();
    await expect(
      page.getByText("You don't have any materials yet.", { exact: false })
    ).toBeVisible();
    await expect(html).toHaveAttribute("data-theme", "system");
    await expect(html).toHaveCSS("color-scheme", "light dark");
    await expect(page.locator("body")).toHaveCSS(
      "background-color",
      scheme === "dark" ? "rgb(25, 20, 24)" : "rgb(252, 247, 249)"
    );
    await audit("E1-materials");
  });

  await test.step("Switch locales and verify the document language", async () => {
    await page.getByRole("button", { name: /Switch language/ }).click();
    await expect(page).toHaveURL(/\/ru\/materials$/);
    await expect(
      page.getByRole("heading", { name: "Мои материалы" })
    ).toBeVisible();
    await expect(html).toHaveAttribute("lang", "ru");
    await page.getByRole("button", { name: /Переключить язык/ }).click();
    await expect(page).toHaveURL(/\/en\/materials$/);
    await expect(
      page.getByRole("heading", { name: "My Materials" })
    ).toBeVisible();
    await expect(html).toHaveAttribute("lang", "en");
  });

  await test.step("E2 · Upload a Markdown document", async () => {
    await page
      .getByRole("tabpanel", { name: "All", exact: true })
      .getByRole("link", { name: "Upload material", exact: true })
      .click();
    await expect(
      page.getByRole("heading", { name: "Upload Material", exact: true })
    ).toBeVisible();
    await page
      .getByLabel("Drag and drop a file here, or click to select")
      .setInputFiles(sourceFile);
    await expect(
      page.getByText("mathematics.md", { exact: true })
    ).toBeVisible();
    expect(await page.title()).toBe("Grasp");
    await audit("E2-upload");
    await page
      .getByRole("button", { name: "Upload file", exact: true })
      .click();
    const next = page.getByRole("link", { name: "Next", exact: true });
    await expect(next).toBeVisible({ timeout: 60_000 });
    await next.click();
  });

  await test.step("E3 · Select one parsed subtopic", async () => {
    await expect(page).toHaveURL(/\/en\/documents\/[^/]+\/topics$/, {
      timeout: 60_000,
    });
    const tree = page.getByRole("tree");
    await expect(tree.getByRole("checkbox")).toHaveCount(7);
    const topic = tree.getByRole("checkbox", {
      name: "Multiplication",
      exact: true,
    });
    await tree
      .getByRole("checkbox", { name: "Arithmetic", exact: true })
      .press("Home");
    for (let index = 0; index < 3; index++) {
      await page.keyboard.press("ArrowDown");
    }
    await expect(topic).toBeFocused();
    await page.keyboard.press("Space");
    await expect(topic).toBeChecked();
    const next = page.getByRole("button", { name: "Next", exact: true });
    await expect(next).toBeEnabled();
    await audit("E3-topics");
    await next.click();
  });

  const startGeneration = page.getByRole("button", {
    name: "Start generation",
    exact: true,
  });
  await test.step("E4 · Answer the three generation questions", async () => {
    await expect(
      page.getByRole("heading", { name: "Generation Options" })
    ).toBeVisible();
    await page.getByRole("radio", { name: "Novice", exact: true }).check();
    await page.getByRole("radio", { name: "Standard", exact: true }).check();
    await page
      .getByRole("radio", { name: "Understand the topic", exact: true })
      .check();
    await audit("E4-generation-options");

    const notification = page.getByRole("checkbox", {
      name: "Send an email notification when ready",
    });
    const checked = !(await notification.isChecked());
    let releaseSave!: () => void;
    const saveCanContinue = new Promise<void>((resolve) => {
      releaseSave = resolve;
    });
    const preferencesUrl = "**/api/v1/me";
    let preferenceSaves = 0;
    await page.route(preferencesUrl, async (route) => {
      if (route.request().method() === "PATCH") {
        preferenceSaves += 1;
        await saveCanContinue;
      }
      await route.fallback();
    });
    try {
      await notification.press("Space");
      await expect(notification).toHaveAttribute("aria-disabled", "true");
      await expect(notification).toBeFocused();
      await expect(startGeneration).toBeDisabled();
      await page.keyboard.press("Space");
      await expect(notification).toBeChecked({ checked });
      await page.keyboard.press("Tab");
      await expect(
        page.getByRole("link", { name: "Back", exact: true })
      ).toBeFocused();
    } finally {
      releaseSave();
    }
    await expect(notification).toBeEnabled();
    await expect(notification).toBeChecked({ checked });
    expect(preferenceSaves).toBe(1);
    await page.unroute(preferencesUrl);
  });

  await test.step("E5 · Receive publication over SSE and open the generated part", async () => {
    const readyMessage = "Your material is ready";
    let completionEvent: unknown;
    const network = await context.newCDPSession(page);
    network.on("Network.eventSourceMessageReceived", ({ eventName, data }) => {
      if (eventName === "document_done") completionEvent = JSON.parse(data);
    });
    await network.send("Network.enable");

    await startGeneration.click();
    await expect(page).toHaveURL(/\/en\/documents\/[^/]+\/progress(?:\?|$)/);
    const open = page.getByRole("link", { name: "Open material", exact: true });
    await expect(open).toBeVisible({ timeout: 90_000 });
    await expect(
      page.getByRole("heading", { name: "Generation complete" })
    ).toBeVisible();
    await expect
      .poll(() => completionEvent, {
        message: "E5 receives document_done over the real SSE connection",
        timeout: 30_000,
      })
      .toMatchObject({
        type: "document_done",
        stage: "done",
        message: readyMessage,
      });
    await network.detach();
    await expect(
      page
        .getByRole("log", { name: "Stage log" })
        .getByText(readyMessage, { exact: true })
    ).toBeVisible();
    await audit("E5-progress");
    await open.click();
  });

  await test.step("E6 · Render the Markdown directives and advance the config widget", async () => {
    await expect(page).toHaveURL(/\/en\/parts\/[^/]+$/);
    const widget = page.getByRole("figure", {
      name: "Multiplication as addition",
    });
    await expect(
      widget.getByText("Start with 5 counters.", { exact: true })
    ).toBeVisible();
    await expect(page.getByText(quizPrompt, { exact: true })).toBeVisible();
    await audit("E6-material");

    const next = widget.getByRole("button", { name: "Next", exact: true });
    await next.click();
    await expect(
      widget.getByText("Step 2 of 3", { exact: true })
    ).toBeVisible();
    await next.click();
    await expect(
      widget.getByText("Result: 5 + 5 = 10.", { exact: true })
    ).toBeVisible();

    const report = widget.getByRole("button", { name: "Something wrong?" });
    await report.press("Enter");
    const dialog = page.getByRole("dialog", { name: "Report a widget issue" });
    await expect(dialog).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden();
    await expect(report).toBeFocused();
  });

  if (isMobile) {
    await test.step("E6 · Close the mobile table of contents with Escape", async () => {
      const trigger = page.getByRole("button", {
        name: "Open table of contents",
      });
      await trigger.press("Enter");
      const drawer = page.getByRole("dialog", { name: "Table of contents" });
      await expect(
        drawer.getByRole("link", { name: /multiplication/i })
      ).toBeVisible();
      await audit("E6-mobile-table-of-contents");
      await page.keyboard.press("Escape");
      await expect(drawer).toBeHidden();
      await expect(trigger).toBeFocused();
    });
  }

  await test.step("E8 · Open the Share dialog and return focus with Escape", async () => {
    const trigger = page.getByRole("button", { name: "Share", exact: true });
    await trigger.press("Enter");
    const dialog = page.getByRole("dialog", { name: "Share material" });
    await expect(
      dialog.getByRole("textbox", { name: "Recipient email" })
    ).toBeFocused();
    await audit("E8-share");
    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden();
    await expect(trigger).toBeFocused();
  });

  await test.step("E7 · Submit the correct answer to the part quiz", async () => {
    await page
      .getByRole("link", { name: "Take part quiz", exact: true })
      .click();
    await expect(page).toHaveURL(/\/en\/parts\/[^/]+\/quiz$/);
    await expect(page.getByText(quizPrompt, { exact: true })).toBeVisible();
    await audit("E7-quiz");
    await page.getByRole("radio", { name: "10", exact: true }).check();
    await page
      .getByRole("button", { name: "Check answer", exact: true })
      .click();
    await expect(
      page.getByRole("status").getByText("Correct!", { exact: true })
    ).toBeVisible();
  });

  if (isMobile) {
    await test.step("E1 · Audit My Materials with a generated document", async () => {
      await page
        .getByRole("navigation", { name: "Mobile navigation" })
        .getByRole("link", { name: "My Materials" })
        .click();
      await expect(page).toHaveURL(/\/en\/materials$/);
      const row = page.getByRole("row").filter({
        has: page.getByRole("button", { name: "mathematics", exact: true }),
      });
      await expect(row.getByText("Ready", { exact: true })).toBeVisible();
      await audit("E1-materials-ready");
    });
  }

  await test.step("Save a theme that overrides the system and survives a reload", async () => {
    const theme = scheme === "dark" ? "light" : "dark";
    await page.getByRole("button", { name: "Theme", exact: true }).click();
    const dialog = page.getByRole("dialog", { name: "Theme" });
    await expect(
      dialog.getByRole("radio", { name: "System", exact: true })
    ).toBeChecked();
    await dialog.getByRole("radio", { name: theme, exact: false }).check();
    await expect(html).toHaveAttribute("data-theme", theme);
    await expect(html).toHaveCSS("color-scheme", theme);
    expect(await context.cookies()).toEqual(
      expect.arrayContaining([
        expect.objectContaining({ name: "grasp_theme", value: theme }),
      ])
    );
    await page.keyboard.press("Escape");
    const response = await page.reload();
    expect(await response?.text()).toMatch(
      new RegExp(`<html[^>]*data-theme="${theme}"`)
    );
    await expect(html).toHaveAttribute("data-theme", theme);
    await expect(html).toHaveCSS("color-scheme", theme);
  });
});
