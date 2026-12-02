import { expect, test, type Page } from "@playwright/test";

test.beforeEach(async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.setViewportSize({ width: 320, height: 900 });
});
const next = (page: Page) =>
  page.getByRole("button", { name: "Next", exact: true });

test("graph prediction does not disclose delivery or a future sender", async ({
  page,
}) => {
  await page.goto(
    "/iframe.html?id=primitives-graph-messages--lost-retry&viewMode=story&args=mode:predict"
  );
  await next(page).click();
  await expect(page.getByRole("img")).toHaveAttribute("data-stage", "sending");
  await expect(page.getByRole("img")).not.toHaveAttribute(
    "aria-label",
    /outcome|lost|delivered|✓|×/
  );
  await expect(page.locator("fieldset legend")).toHaveText(
    "Will the message be delivered over this channel?"
  );
  await page.getByRole("button", { name: "No", exact: true }).click();
  await expect(page.locator('fieldset [role="status"]')).toContainText(
    "Correct"
  );
  await next(page).click();
  await expect(page.getByRole("img")).toHaveAttribute("data-stage", "lost");
  await expect(page.locator("fieldset legend")).toHaveText(
    "Will the same participant send the next message?"
  );
  await expect(next(page)).toBeDisabled();
  await page.getByRole("button", { name: "Yes", exact: true }).click();
  await expect(page.locator('fieldset [role="status"]')).toContainText(
    "Correct"
  );
  await next(page).click();
  await expect(page.getByRole("img")).toHaveAttribute("data-stage", "sending");
  await expect(page.getByRole("img")).toHaveAttribute(
    "aria-label",
    /Sending DATA retry: A → B/
  );
  await expect(page.locator("fieldset legend")).toHaveText(
    "Will the message be delivered over this channel?"
  );
  await page.getByRole("button", { name: "Yes", exact: true }).click();
  await expect(page.locator('fieldset [role="status"]')).toContainText(
    "Correct"
  );
});

test("TCP question predicts the next sender, not the receiver already displayed", async ({
  page,
}) => {
  await page.goto(
    "/iframe.html?id=primitives-graph-messages--tcp-handshake&viewMode=story&args=mode:predict"
  );
  await next(page).click();
  await next(page).click();
  await expect(page.locator("fieldset legend")).toHaveText(
    "Who sends the next message?"
  );
  await page.getByRole("button", { name: "Value: S", exact: true }).click();
  await expect(page.locator('fieldset [role="status"]')).toContainText(
    "Correct"
  );
  await next(page).click();
  await expect(page.getByRole("img")).toHaveAttribute(
    "aria-label",
    /Sending SYN-ACK: S → C/
  );
});

for (const mode of ["watch", "steps", "predict"])
  test(`binary-search target remains visible in ${mode}`, async ({ page }) => {
    await page.goto(
      `/iframe.html?id=primitives-array-ops--binary-search&viewMode=story&args=mode:${mode}`
    );
    for (let i = 0; i < 20; i++) {
      await expect(
        page.getByRole("img").getByText("Target: 7", { exact: true })
      ).toBeVisible();
      if (await page.locator("fieldset").count())
        await page.locator("fieldset button").first().click();
      if (await next(page).isDisabled()) break;
      await next(page).click();
    }
    await expect(page.getByRole("img")).toHaveAttribute(
      "aria-label",
      /Target: 7/
    );
  });

test("running, waiting and locked intervals have distinct patterns and a visible legend", async ({
  page,
}) => {
  await page.goto(
    "/iframe.html?id=primitives-lane-timeline--transactions&viewMode=story&args=mode:steps"
  );
  const svg = page.getByRole("img"),
    run = svg.locator('[data-kind="run"]'),
    wait = svg.locator('[data-kind="wait"]'),
    lock = svg.locator('[data-kind="lock"]');
  await expect(run).toHaveCSS("stroke-dasharray", "none");
  await expect(wait).not.toHaveCSS("stroke-dasharray", "none");
  expect(await wait.getAttribute("style")).not.toBe(
    await run.getAttribute("style")
  );
  expect(await wait.getAttribute("style")).not.toBe(
    await lock.getAttribute("style")
  );
  for (const label of ["Running", "Waiting", "Lock held"])
    await expect(svg.getByText(label, { exact: true })).toBeVisible();
  await next(page).click();
  await expect(wait).not.toHaveCSS("stroke-dasharray", "none");
});

async function seek(page: Page, action: string) {
  for (let i = 0; i < 200; i++) {
    if (
      await page
        .locator(`svg[data-action="${action}"][data-phase="before"]`)
        .count()
    )
      return;
    await next(page).click();
  }
  throw new Error(`Missing intermediate action: ${action}`);
}
for (const scenario of [
  {
    story: "avl-rotation",
    action: "rotate-right",
    node: "key-2",
    beforeRoot: "3",
    afterRoot: "2",
  },
  {
    story: "min-heap",
    action: "sift-up",
    node: "key-1",
    beforeRoot: "3",
    afterRoot: "3",
  },
  {
    story: "btree-split",
    action: "split",
    node: "b-0",
    beforeRoot: "1,2,3",
    afterRoot: "2",
  },
])
  test(`tree ${scenario.action} changes actual nodes/edges and Back restores the snapshot`, async ({
    page,
  }) => {
    await page.goto(
      `/iframe.html?id=primitives-tree-ops--${scenario.story}&viewMode=story&args=mode:steps`
    );
    await seek(page, scenario.action);
    const svg = page.getByRole("img");
    const nodes = svg.locator("[data-node-id]");
    await expect(svg).toHaveAttribute("data-settled", "false");
    await expect(nodes.first()).toHaveAttribute(
      "data-keys",
      scenario.beforeRoot
    );
    const before = await svg.evaluate((el) => el.innerHTML);
    const position = await svg
      .locator(`[data-node-id="${scenario.node}"]`)
      .getAttribute("style");
    await next(page).click();
    await expect(svg).toHaveAttribute("data-phase", "after");
    await expect(nodes.first()).toHaveAttribute(
      "data-keys",
      scenario.afterRoot
    );
    expect(
      await svg
        .locator(`[data-node-id="${scenario.node}"]`)
        .getAttribute("style")
    ).not.toBe(position);
    expect(await svg.evaluate((el) => el.innerHTML)).not.toBe(before);
    await page.getByRole("button", { name: "Back", exact: true }).click();
    expect(await svg.evaluate((el) => el.innerHTML)).toBe(before);
  });

test("plot feedback uses the precise argument printed in the question", async ({
  page,
}) => {
  await page.goto(
    "/iframe.html?id=primitives-param-plot--crossover-precision&viewMode=story"
  );
  await expect(page.getByRole("img")).toHaveAttribute("data-x", "1.975");
  await expect(page.locator("fieldset legend")).toContainText("x = 1.975");
  await page.getByRole("button", { name: "Value: line", exact: true }).click();
  await expect(page.locator('fieldset [role="status"]')).toContainText(
    "Correct"
  );
  await next(page).click();
  await expect(page.getByRole("img")).toHaveAttribute("data-x", "1.99");
  await expect(page.locator("fieldset legend")).toContainText("x = 1.99");
  await page
    .getByRole("button", { name: "Value: square", exact: true })
    .click();
  await expect(page.locator('fieldset [role="status"]')).toContainText(
    "Correct"
  );
});
