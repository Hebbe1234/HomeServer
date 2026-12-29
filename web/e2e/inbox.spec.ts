import { expect, test } from "@playwright/test";

import type { Today } from "../src/api/today";
import { stubGuestOff } from "./guestOff";

const NOW = new Date("2026-12-03T18:42:00Z");
const FRESH = { available: true, as_of: "2026-12-03T18:30:00Z", stale: false };
const DAY: Today = {
  date: "2026-12-03",
  in_window: true,
  items: [],
  tomorrow_preview: [],
  weather: null,
  sources: { weather: FRESH, todoist: FRESH, gcal: FRESH },
};

test.beforeEach(({ page }) => stubGuestOff(page));

test("make a task from the inbox and see the item leave", async ({ page }) => {
  await page.clock.setFixedTime(NOW);
  let items = [
    { id: 1, kind: "text", text: "Buy milk", url: null, app: null, created_at: "2026-12-03T17:00:00Z", status: "new" },
    { id: 2, kind: "link", text: null, url: "https://example.com/a", app: "Safari", created_at: "2026-12-03T17:30:00Z", status: "new" },
  ];
  await page.route("**/today*", (route) => route.fulfill({ json: DAY }));
  await page.route("**/sources/badges", (route) => route.fulfill({ json: [] }));
  await page.route("**/admin/inbox/count", (route) => route.fulfill({ json: { count: 0 } }));
  await page.route("**/capture?*", (route) => route.fulfill({ json: { items } }));
  await page.route("**/capture/*/task", (route) => {
    items = items.filter((i) => !route.request().url().includes(`/capture/${i.id}/`));
    return route.fulfill({ json: {} });
  });
  await page.goto("/");
  await page.getByRole("link", { name: /Inbox/ }).click();
  await expect(page).toHaveURL(/#\/inbox$/);
  await expect(page.getByText("Buy milk")).toBeVisible();
  await page.getByRole("button", { name: "Make task: Buy milk" }).click();
  await expect(page.getByText("Buy milk")).toBeHidden();
  await expect(page.getByText("https://example.com/a")).toBeVisible();
});
