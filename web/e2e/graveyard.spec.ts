import { expect, test, type Page } from "@playwright/test";

import type { Today } from "../src/api/today";
import { stubGuestOff } from "./guestOff";

const SHAPES = [
  { name: "phone-portrait", width: 390, height: 844 },
  { name: "ipad-air", width: 1180, height: 820 },
  { name: "lenovo-m10-plus", width: 1920, height: 1200 },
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
const GRAVEYARD = {
  tasks: [
    { id: "1", content: "Fix the bike", due: null, project_id: "p", labels: ["home"], first_seen: "2026-11-01T08:00:00Z", postponements: 4 },
    { id: "2", content: "Call the bank", due: null, project_id: "p", labels: [], first_seen: "2026-11-02T08:00:00Z", postponements: 3 },
  ],
  by_project: [],
  by_label: [{ key: "home", tasks: 1, postponements: 4, rate: 4 }],
  threshold: 3,
  as_of: "2026-11-29T09:50:00Z",
  stale: false,
};

async function open(page: Page, graveyard: unknown): Promise<string[]> {
  const posts: string[] = [];
  await page.clock.setFixedTime(NOW);
  await page.route("**/today*", (route) => route.fulfill({ json: DAY }));
  await page.route("**/tasks/graveyard*", (route) =>
    graveyard === null ? route.fulfill({ status: 404, json: { detail: "no task data yet" } }) : route.fulfill({ json: graveyard }),
  );
  await page.route(/\/tasks\/\d+\/(bury|complete)$/, (route) => {
    posts.push(`${route.request().method()} ${new URL(route.request().url()).pathname}`);
    return route.fulfill({ json: { ok: true } });
  });
  await page.goto("/");
  return posts;
}

test.beforeEach(({ page }) => stubGuestOff(page));

for (const shape of SHAPES) {
  test.describe(shape.name, () => {
    test.use({ viewport: { width: shape.width, height: shape.height } });

    test("opens, buries one task and completes the other", async ({ page }) => {
      const posts = await open(page, GRAVEYARD);
      const toggle = page.getByRole("button", { name: /Tasks you keep postponing/ });
      await expect(toggle).toBeVisible();
      await expect(page.getByText("Fix the bike")).toBeHidden();
      await toggle.click();
      await expect(page.getByText("Fix the bike")).toBeVisible();
      await expect(page.getByText(/Shrink it/)).toBeVisible();
      await expect(page.getByText(/Most rescheduled label: home/)).toBeVisible();

      await page.getByRole("button", { name: "Bury Fix the bike" }).click();
      await expect(page.getByText("Fix the bike")).toBeHidden();
      await page.getByRole("button", { name: "Complete Call the bank" }).click();
      await expect(page.getByRole("button", { name: /Tasks you keep postponing/ })).toBeHidden();
      expect(posts).toEqual(["POST /tasks/1/bury", "POST /tasks/2/complete"]);

      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      expect(overflow).toBeLessThanOrEqual(0);
    });

    test("is hidden when the graveyard is empty or unavailable", async ({ page }) => {
      await open(page, { ...GRAVEYARD, tasks: [] });
      await expect(page.locator(".clock")).toBeVisible();
      await expect(page.getByRole("button", { name: /Tasks you keep postponing/ })).toHaveCount(0);
    });
  });
}
