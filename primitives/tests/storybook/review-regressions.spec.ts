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
  await expect(page.locator("fieldset")).toHaveCount(0);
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

test("an arbitrary unannotated schedule never asks for an unknown future sender", async ({
  page,
}) => {
  await page.goto(
    "/iframe.html?id=primitives-graph-messages--maximum&viewMode=story&args=mode:predict"
  );
  for (let i = 0; i < 41; i++) {
    await expect(page.locator("fieldset")).toHaveCount(0);
    if (i < 40) {
      await expect(next(page)).toBeEnabled();
      await next(page).click();
    }
  }
  await expect(next(page)).toBeDisabled();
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

test("round robin only reveals the next execution after advancing", async ({
  page,
}) => {
  await page.goto(
    "/iframe.html?id=primitives-lane-timeline--round-robin&viewMode=story"
  );
  await expect(page.locator("fieldset legend")).toHaveText(
    "Which process is executing at time 2?"
  );
  await expect(page.locator("[data-scheduling-policy]")).toContainText(
    "Round robin, quantum 2"
  );
  await expect(page.locator("[data-process-input]")).toHaveText([
    "Arrival: 0. CPU duration: 5.",
    "Arrival: 1. CPU duration: 3.",
  ]);
  const result = page
    .locator("svg title")
    .filter({ hasText: "P2: 2–4 Running" });
  await expect(result).toHaveCount(0);
  await expect(page.locator("svg rect[data-kind=run]")).toHaveCount(1);
  await expect(next(page)).toBeDisabled();
  await page
    .locator("fieldset")
    .getByRole("button", { name: "Value: P2", exact: true })
    .click();
  await expect(page.locator("fieldset [role=status]")).toContainText("Correct");
  await expect(result).toHaveCount(0);
  await next(page).click();
  await expect(result).toHaveCount(1);
  await page.getByRole("button", { name: "Back", exact: true }).click();
  await expect(result).toHaveCount(0);
});

test("explicit intervals use a diagram-reading question", async ({ page }) => {
  await page.goto(
    "/iframe.html?id=primitives-lane-timeline--transactions&viewMode=story"
  );
  await next(page).click();
  await expect(page.locator("fieldset legend")).toHaveText(
    "According to the timeline, which process is executing at time 3?"
  );
  await expect(
    page.locator("svg title").filter({ hasText: "T2: 3–5 Running" })
  ).toHaveCount(1);
});

for (const width of [320, 800]) {
  test(`automaton arrows end outside their target states at ${width}px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    for (const { story, from, to, event, loop } of [
      {
        story: "process-states",
        from: "blocked",
        to: "ready",
        event: "done",
        loop: false,
      },
      {
        story: "long-labels",
        from: "W".repeat(32),
        to: "W".repeat(32),
        event: "W".repeat(32),
        loop: true,
      },
    ]) {
      await page.goto(
        `/iframe.html?id=primitives-state-machine--${story}&viewMode=story`
      );
      const edge = page.locator(
        `[data-state-edge][data-from="${from}"][data-to="${to}"]`
      );
      await expect(edge.locator("title")).toHaveText(event);
      await expect(
        page
          .locator("[data-transition-details] dd")
          .getByText(event, { exact: true })
      ).toBeVisible();
      const direction = await edge.evaluate((element: SVGPathElement) => {
        const svg = element.ownerSVGElement!;
        const point = (fraction: number) =>
          element.getPointAtLength(element.getTotalLength() * fraction);
        const start = point(0);
        const end = point(1);
        const beforeEnd = point(0.98);
        const target = Array.from(svg.querySelectorAll("circle")).find(
          (circle) => circle.dataset.state === element.dataset.to
        )!;
        const distance = (p: DOMPoint) =>
          Math.hypot(
            p.x - target.cx.baseVal.value,
            p.y - target.cy.baseVal.value
          );
        const marker = element.getAttribute("marker-end")?.slice(5, -1) ?? "";
        return {
          markerOrient: document.getElementById(marker)?.getAttribute("orient"),
          endDistance: distance(end),
          approaching: distance(beforeEnd) > distance(end),
          rightToLeft: end.x < start.x,
          risesAboveState:
            point(0.5).y < target.cy.baseVal.value - target.r.baseVal.value,
        };
      });
      expect(direction.markerOrient).toBe("auto");
      expect(direction.endDistance).toBeCloseTo(27, 1);
      expect(direction.approaching).toBe(true);
      if (loop) expect(direction.risesAboveState).toBe(true);
      else expect(direction.rightToLeft).toBe(true);
    }
  });

  for (const primitive of ["state-machine", "lane-timeline"]) {
    test(`${primitive} keeps full labels separate and within ${width}px`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height: 900 });
      await page.goto(
        `/iframe.html?id=primitives-${primitive}--long-labels&viewMode=story`
      );
      const labels = page.locator(
        "svg text, [data-state-details] dt, [data-state-details] dd, [data-transition-details] dt, [data-transition-details] dd, [data-lane-name]"
      );
      await expect(
        labels.filter({ hasText: "W".repeat(32) }).first()
      ).toBeVisible();
      await page.evaluate(() => document.fonts.ready);
      const failures = await labels.evaluateAll((elements) => {
        const boxes = elements.map((element) => {
          const range = document.createRange();
          range.selectNodeContents(element);
          const box =
            element instanceof SVGElement
              ? element.getBoundingClientRect()
              : range.getBoundingClientRect();
          return { box, text: element.textContent };
        });
        return boxes.flatMap(({ box, text }, i) => {
          const failures = [];
          if (box.left < 0 || box.right > innerWidth)
            failures.push(`clipped: ${text}`);
          for (const other of boxes.slice(i + 1)) {
            if (
              Math.min(box.right, other.box.right) -
                Math.max(box.left, other.box.left) >
                1 &&
              Math.min(box.bottom, other.box.bottom) -
                Math.max(box.top, other.box.top) >
                1
            )
              failures.push(`overlap: ${text} / ${other.text}`);
          }
          return failures;
        });
      });
      expect(failures).toEqual([]);
    });
  }
}
