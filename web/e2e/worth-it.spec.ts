import { expect, test, type Page } from "@playwright/test";

import type { Today } from "../src/api/today";

const SHAPES = [
  { name: "phone-portrait", width: 390, height: 844 },
  { name: "ipad-air", width: 1180, height: 820 },
];

const NOW = new Date("2026-12-10T10:00:00Z");
const FRESH = { available: true, as_of: "2026-12-10T09:50:00Z", stale: false };
const DAY: Today = {
  date: "2026-12-10",
  in_window: true,
  items: [],
  tomorrow_preview: [],
  weather: null,
  sources: { weather: FRESH, todoist: FRESH, gcal: FRESH },
};
const CARD = { transaction_id: "t-1", date: "2026-11-19", amount: 899, category: "Electronics", days_ago: 21 };

async function open(page: Page, verdictStatus = 200): Promise<string[]> {
  const posts: string[] = [];
  await page.clock.setFixedTime(NOW);
  await page.route("**/today*", (route) => route.fulfill({ json: DAY }));
  await page.route(/\/worth-it\/next$/, (route) => route.fulfill({ json: { card: CARD, counts: {} } }));
  await page.route(/\/worth-it\/t-1$/, (route) => {
    posts.push(route.request().postData() ?? "");
    return route.fulfill({ status: verdictStatus, json: {} });
  });
  await page.goto("/");
  return posts;
}

for (const shape of SHAPES) {
  test.describe(shape.name, () => {
    test.use({ viewport: { width: shape.width, height: shape.height } });

    test("a tap posts the verdict once and the card vanishes", async ({ page }) => {
      const posts = await open(page);
      const card = page.getByRole("region", { name: "Worth it?" });
      await expect(card).toContainText("Three weeks ago: 899 kr, Electronics (19 Nov)");
      await card.getByRole("button", { name: "Yes" }).click();
      await expect(card).toBeHidden();
      expect(posts).toEqual([JSON.stringify({ verdict: "yes" })]);
    });

    test("a failed post keeps the card and shows a retry hint", async ({ page }) => {
      await open(page, 500);
      const card = page.getByRole("region", { name: "Worth it?" });
      await card.getByRole("button", { name: "Meh" }).click();
      await expect(card.getByRole("alert")).toContainText("Tap again to retry");
      await expect(card.getByRole("button", { name: "Meh" })).toBeEnabled();
    });
  });
}
