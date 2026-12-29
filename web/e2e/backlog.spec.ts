import { expect, test } from "@playwright/test";

import type { Task } from "../src/api/admin";
import type { Today } from "../src/api/today";
import { stubGuestOff } from "./guestOff";

const SHAPES = [
  { name: "phone-portrait", width: 390, height: 844 },
  { name: "ipad-air", width: 1180, height: 820 },
  { name: "lenovo-m10-plus", width: 1920, height: 1200 },
];

const NOW = new Date("2026-11-25T18:42:00Z");
const FRESH = { available: true, as_of: "2026-11-25T18:30:00Z", stale: false };
const DAY: Today = {
  date: "2026-11-25",
  in_window: true,
  items: [],
  tomorrow_preview: [],
  weather: null,
  sources: { weather: FRESH, todoist: FRESH, gcal: FRESH },
};

test.beforeEach(({ page }) => stubGuestOff(page));

for (const shape of SHAPES) {
  test.describe(shape.name, () => {
    test.use({ viewport: { width: shape.width, height: shape.height } });

    test("add a task and see it queued", async ({ page, browserName }) => {
      await page.clock.setFixedTime(NOW);
      let tasks: Task[] = [];
      await page.route("**/today*", (route) => route.fulfill({ json: DAY }));
      await page.route("**/sources/badges", (route) => route.fulfill({ json: [] }));
      await page.route("**/admin/inbox/count", (route) => route.fulfill({ json: { count: 0 } }));
      await page.route("**/admin/tasks", (route) => {
        if (route.request().method() === "POST") {
          tasks = [
            { number: 80, title: "Water the plants", url: "https://example.test/80", labels: ["feature"], needs_human: false, status: "queued", pr_url: null },
          ];
          return route.fulfill({ status: 201, json: { number: 80, url: "https://example.test/80", labels: ["feature"], board_synced: true } });
        }
        return route.fulfill({ json: { tasks } });
      });
      await page.goto("/");
      await page.getByRole("link", { name: /Backlog/ }).click();
      await expect(page).toHaveURL(/#\/backlog$/);
      await page.getByLabel("Admin token").fill("tok");
      await page.getByRole("button", { name: "Save token" }).click();
      await expect(page.getByText("The queue is empty")).toBeVisible();

      await page.getByLabel("Task title").fill("Water the plants");
      const add = page.getByRole("button", { name: "Add task" });
      expect((await add.boundingBox())?.height).toBeGreaterThanOrEqual(44);
      await add.click();
      await expect(page.getByText("Added #80")).toBeVisible();
      await expect(page.getByText("Water the plants")).toBeVisible();
      await expect(page.getByText("queued", { exact: true })).toBeVisible();
      await page.screenshot({ path: `e2e-results/backlog-${shape.name}-${browserName}.png`, fullPage: true });
    });
  });
}
