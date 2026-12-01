import { expect, test } from "@playwright/test";

test("WidgetFrame follows content height and changes theme without reload", async ({ page }) => {
  await page.goto("/widget-host/frame-e2e/");
  const iframe = page.getByTitle("Test widget");
  const widget = page.frameLocator("iframe").locator("#widget");
  await expect(widget).toHaveText("0old:watch:initial");
  await expect(iframe).toHaveCSS("height", "125px");
  expect(await page.frameLocator("iframe").locator("html").evaluate((html) => ({
    viewport: html.clientHeight, content: html.scrollHeight,
  }))).toEqual({ viewport: 125, content: 125 });
  const color = await widget.evaluate((element) => {
    element.dataset.identity = "original";
    return getComputedStyle(element).color;
  });
  await page.getByRole("button", { name: "Dark theme" }).click();
  await expect(page.frameLocator("iframe").locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(widget).toHaveAttribute("data-identity", "original");
  await expect.poll(() => widget.evaluate((element) => getComputedStyle(element).color)).not.toBe(color);
});

test("WidgetFrame replaces a module that never becomes ready", async ({ page }) => {
  const logs: string[] = [];
  page.on("console", (message) => { if (message.type() === "error") logs.push(message.text()); });
  const start = Date.now();
  await page.goto("/widget-host/frame-e2e/?stuck=1");
  await expect(page.getByTitle("Test widget")).toBeAttached();
  await expect(page.getByRole("alert")).toHaveText("Widget unavailable", { timeout: 10_000 });
  expect(Date.now() - start).toBeGreaterThanOrEqual(5000);
  await expect(page.getByTitle("Test widget")).toHaveCount(0);
  expect(logs.some((entry) => entry.includes("widget.error"))).toBe(true);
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
