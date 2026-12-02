import { expect, test } from "@playwright/test";

test("WidgetFrame includes vertical margins in its height and changes theme without reload", async ({ page }) => {
  await page.goto("/widget-host/frame-e2e/");
  const iframe = page.getByTitle("Test widget");
  const widget = page.frameLocator("iframe").locator("#widget");
  await expect(widget).toHaveText("0old:watch:initial");
  await expect(iframe).toHaveCSS("height", "173px");
  expect(await page.frameLocator("iframe").locator("html").evaluate((html) => ({
    viewport: html.clientHeight, content: html.scrollHeight,
  }))).toEqual({ viewport: 173, content: 173 });
  const color = await widget.evaluate((element) => {
    element.dataset.identity = "original";
    return getComputedStyle(element).color;
  });
  await page.getByRole("button", { name: "Dark theme" }).click();
  await expect(page.frameLocator("iframe").locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(widget).toHaveAttribute("data-identity", "original");
  await expect.poll(() => widget.evaluate((element) => getComputedStyle(element).color)).not.toBe(color);
});

test("WidgetFrame shows fallback when an asynchronous module import never completes", async ({ page }) => {
  const log = page.waitForEvent("console", {
    predicate: (message) => message.type() === "error" && message.text().startsWith("widget.error"),
  });
  const start = Date.now();
  await page.goto("/widget-host/frame-e2e/?stuck=1");
  const widget = page.frameLocator("iframe");
  await expect(widget.locator("body")).toHaveAttribute("data-import-started", "true");
  await page.getByRole("button", { name: "Dark theme" }).click();
  await expect(widget.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(page.getByRole("alert")).toHaveText("Widget unavailable", { timeout: 10_000 });
  expect(Date.now() - start).toBeGreaterThanOrEqual(5000);
  await expect(page.getByTitle("Test widget")).toHaveCount(0);
  const loggedError = await log;
  expect(await loggedError.args()[1].jsonValue()).toEqual({
    widgetId: "test-widget",
    message: "Widget ready timeout",
  });
});

test("WidgetFrame replaces the iframe when a React render throws", async ({ page }) => {
  await page.goto("/widget-host/frame-e2e/?render-error=1");
  const iframe = page.getByTitle("Test widget");
  const trigger = page.frameLocator("iframe").getByRole("button", { name: "Trigger render error" });
  await expect(trigger).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
  const log = page.waitForEvent("console", {
    predicate: (message) => message.type() === "error" && message.text().startsWith("widget.error"),
  });
  await trigger.click();
  const loggedError = await log;
  expect(await loggedError.args()[1].jsonValue()).toEqual({
    widgetId: "test-widget",
    message: "Private widget render failure",
  });
  await expect(page.getByRole("alert")).toHaveText("Widget unavailable");
  await expect(iframe).toHaveCount(0);
  await expect(page.locator("body")).not.toContainText("Private widget render failure");
});

test("WidgetFrame clamps an empty widget to its minimum height", async ({ page }) => {
  await page.goto("/widget-host/frame-e2e/?empty=1");
  await expect(page.getByTitle("Test widget")).toHaveCSS("height", "80px");
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("updates widget data and locale without losing interactive state", async ({ page }) => {
  await page.goto("/widget-host/frame-e2e/");
  const frame = page.getByTitle("Test widget");
  const widget = page.frameLocator("iframe");
  await expect(widget.locator("#data")).toHaveText("old:watch:initial");
  await widget.locator("#counter").click();
  await expect(widget.locator("#counter")).toHaveText("1");
  await frame.evaluate((element) => { element.dataset.identity = "original"; });
  await page.getByRole("button", { name: "Update data" }).click();
  await expect(frame).toHaveAttribute("data-identity", "original");
  await expect(widget.locator("#data")).toHaveText("new:steps:changed");
  await expect(widget.locator("#counter")).toHaveText("1");
  await expect(widget.locator("body")).toHaveAttribute("data-mounts", "1");
  await expect(widget.locator("html")).toHaveAttribute("lang", "ru");
});

test("updates a signed zero parameter in the same iframe without remounting the widget", async ({ page }) => {
  await page.goto("/widget-host/frame-e2e/?signed-zero=1");
  const iframe = page.getByTitle("Test widget");
  const widget = page.frameLocator("iframe");
  const data = widget.locator("#data");
  const counter = widget.locator("#counter");
  await expect(data).toHaveText("negative zero:watch:initial");
  await counter.click();
  await expect(counter).toHaveText("1");
  await iframe.evaluate((element) => { element.dataset.identity = "original"; });
  await page.getByRole("button", { name: "Set positive zero" }).click();
  await expect(data).toHaveText("positive zero:watch:initial");
  await expect(iframe).toHaveAttribute("data-identity", "original");
  await expect(counter).toHaveText("1");
  await expect(widget.locator("body")).toHaveAttribute("data-mounts", "1");
});
