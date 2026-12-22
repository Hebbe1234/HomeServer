import { expect, test, type Page } from "@playwright/test";

import type { Today } from "../src/api/today";

const SHAPES = [
  { name: "phone-portrait", width: 390, height: 844 },
  { name: "ipad-air", width: 1180, height: 820 },
];

const NOW = new Date("2026-11-29T10:00:00Z");
const FRESH = { available: true, as_of: "2026-11-29T09:50:00Z", stale: false };
const DAY: Today = {
  date: "2026-11-29",
  in_window: true,
  items: [],
  tomorrow_preview: [],
  weather: null,
  sources: { weather: FRESH, todoist: FRESH, gcal: FRESH },
};
const TRIAGE = {
  tasks: [
    { id: "1", content: "Fix the bike", due: "2026-11-20", priority: 1, labels: [], suggested: "2026-12-03", postponements: 0 },
    { id: "2", content: "Call the bank", due: "2026-11-21", priority: 1, labels: [], suggested: "2026-12-03", postponements: 2 },
  ],
  shortcuts: { tomorrow: "2026-11-30", weekend: "2026-12-05", next_week: "2026-12-07" },
  stale: false,
  trigger_time: "16:30",
  tomorrow_first: null,
};

async function open(page: Page): Promise<string[]> {
  const posts: string[] = [];
  await page.clock.setFixedTime(NOW);
  await page.route("**/today*", (route) => route.fulfill({ json: DAY }));
  await page.route("**/tasks/triage*", (route) => route.fulfill({ json: TRIAGE }));
  await page.route(/\/tasks\/\d+\/(reschedule|stop)$/, (route) => {
    const req = route.request();
    posts.push(`${new URL(req.url()).pathname} ${req.postData() ?? ""}`);
    return route.fulfill({ json: { ok: true, new_task_id: "n1" } });
  });
  await page.goto("/#/triage");
  return posts;
}

for (const shape of SHAPES) {
  test.describe(shape.name, () => {
    test.use({ viewport: { width: shape.width, height: shape.height } });

    test("first move is one tap, the third move asks first", async ({ page }) => {
      const posts = await open(page);
      await expect(page.getByText("Fix the bike")).toBeVisible();
      await page.getByRole("button", { name: "Tomorrow" }).click();
      await expect(page.getByText("Call the bank")).toBeVisible();
      expect(posts).toEqual(['/tasks/1/reschedule {"due":"2026-11-30"}']);

      await page.getByRole("button", { name: "Tomorrow" }).click();
      const dialog = page.getByRole("dialog");
      await expect(dialog).toBeVisible();
      for (const name of ["Gør den mindre", "Slip den", "Spørg andre", "Flyt alligevel"]) {
        const box = await dialog.getByRole("button", { name }).boundingBox();
        expect(box!.height).toBeGreaterThanOrEqual(44);
        expect(box!.width).toBeGreaterThanOrEqual(44);
      }
      expect(posts).toHaveLength(1);

      await dialog.getByRole("button", { name: "Slip den" }).click();
      await expect(dialog).toBeHidden();
      await expect(page.getByText("Call the bank")).toBeHidden();
      expect(posts[1]).toBe('/tasks/2/stop {"action":"drop"}');

      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      expect(overflow).toBeLessThanOrEqual(0);
    });

    test("Escape closes the card and Flyt alligevel moves once", async ({ page }) => {
      const posts = await open(page);
      await page.getByRole("button", { name: "Tomorrow" }).click();
      await page.getByRole("button", { name: "Tomorrow" }).click();
      await expect(page.getByRole("dialog")).toBeVisible();
      await page.keyboard.press("Escape");
      await expect(page.getByRole("dialog")).toBeHidden();
      await expect(page).toHaveURL(/#\/triage/);
      await page.getByRole("button", { name: "Tomorrow" }).click();
      await page.getByRole("button", { name: "Flyt alligevel" }).click();
      await expect(page.getByRole("dialog")).toBeHidden();
      expect(posts.filter((p) => p.startsWith("/tasks/2/"))).toEqual([
        '/tasks/2/stop {"action":"anyway"}',
        '/tasks/2/reschedule {"due":"2026-11-30"}',
      ]);
    });
  });
}
