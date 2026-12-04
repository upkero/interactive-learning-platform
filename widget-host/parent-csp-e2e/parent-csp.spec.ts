import { expect, test } from "@playwright/test";
import { randomUUID } from "node:crypto";

test("production policy blocks widget embedding before code can run", async ({ page }) => {
  const id = randomUUID();
  const response = await page.goto("/");
  expect(response?.headers()["content-security-policy"]).toBe("frame-src 'none'");
  await page.evaluate((id) => {
    const frame = document.createElement("iframe");
    frame.setAttribute("sandbox", "allow-scripts");
    frame.src = `http://127.0.0.1:4283/start?id=${id}`;
    document.body.append(frame);
  }, id);
  await page.waitForTimeout(500);
  const attempts = await page.evaluate(async () => await (await fetch("/attempts")).json() as string[]);
  expect(attempts.some((attempt) => attempt.includes(id))).toBe(false);
});

for (const kind of ["direct", "redirect"] as const) {
  test(`probe self-navigation to ${kind} when the widget origin is allowed`, async ({ page }) => {
    const id = randomUUID();
    await page.goto("/?allow=1");
    await page.evaluate(({ id, kind }) => {
      const target = kind === "direct" ? `http://127.0.0.1:4285/secret?id=${id}` : `http://127.0.0.1:4283/redirect?id=${id}`;
      const frame = document.createElement("iframe");
      frame.setAttribute("sandbox", "allow-scripts");
      frame.src = `http://127.0.0.1:4283/start?id=${id}&target=${encodeURIComponent(target)}`;
      document.body.append(frame);
    }, { id, kind });
    await expect.poll(async () => await page.evaluate(async (id) => {
      const attempts = await (await fetch("/attempts")).json() as string[];
      return attempts.filter((attempt) => attempt.includes(id));
    }, id)).toContain(`/start?id=${id}&target=${encodeURIComponent(kind === "direct" ? `http://127.0.0.1:4285/secret?id=${id}` : `http://127.0.0.1:4283/redirect?id=${id}`)}`);
    await page.waitForTimeout(500);
    const attempts = await page.evaluate(async () => await (await fetch("/attempts")).json() as string[]);
    if (kind === "redirect") expect(attempts).toContain(`/redirect?id=${id}`);
    expect(attempts).not.toContain(`external/secret?id=${id}`);
  });
}

test("allowing the widget origin also allows self-navigation and redirects within it", async ({ page }) => {
  const id = randomUUID();
  await page.goto("/?allow=1");
  await page.evaluate((id) => {
    const frame = document.createElement("iframe");
    frame.setAttribute("sandbox", "allow-scripts");
    const target = `http://127.0.0.1:4283/redirect?id=${id}&same=1`;
    frame.src = `http://127.0.0.1:4283/start?id=${id}&target=${encodeURIComponent(target)}`;
    document.body.append(frame);
  }, id);
  await expect.poll(async () => await page.evaluate(async (id) => {
    const attempts = await (await fetch("/attempts")).json() as string[];
    return attempts.includes(`/landing?id=${id}&same=1`);
  }, id)).toBe(true);
});
