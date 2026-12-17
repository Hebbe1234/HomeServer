import { expect, test } from "@playwright/test";

import type { BreakingItem } from "../src/api/news";
import type { Today } from "../src/api/today";

const SHAPES = [
  { name: "phone-portrait", width: 390, height: 844 },
  { name: "ipad-air", width: 1180, height: 820 },
  { name: "lenovo-m10-plus", width: 1920, height: 1200 },
];

const NOW = new Date("2026-11-26T09:42:00Z");
const FRESH = { available: true, as_of: "2026-11-26T09:30:00Z", stale: false };
const DAY: Today = {
  date: "2026-11-26",
  in_window: true,
  items: [],
  tomorrow_preview: [],
  weather: null,
  sources: { weather: FRESH, todoist: FRESH, gcal: FRESH },
};
const ITEMS: BreakingItem[] = [
  { id: "a", title: "Example headline one", link: "https://news.example/1", source: "DR", published: "2026-11-26T09:35:00Z", minutes_ago: 7 },
  { id: "b", title: "Example headline two", link: "https://news.example/2", source: "TV 2", published: "2026-11-26T09:30:00Z", minutes_ago: 12 },
  { id: "c", title: "Example headline three", link: "https://news.example/3", source: "Nordjyske", published: "2026-11-26T09:20:00Z", minutes_ago: 22 },
];

for (const shape of SHAPES) {
  test.describe(shape.name, () => {
    test.use({ viewport: { width: shape.width, height: shape.height } });

    test("the breaking-news banner shows the newest, expands and dismisses", async ({ page, browserName }) => {
      let items = [...ITEMS];
      await page.clock.setFixedTime(NOW);
      await page.route("**/today*", (route) => route.fulfill({ json: DAY }));
      await page.route("**/news/breaking/*/dismiss", (route) => {
        const id = route.request().url().split("/").at(-2);
        items = items.filter((i) => i.id !== id);
        return route.fulfill({ json: {} });
      });
      await page.route("**/news/breaking", (route) => route.fulfill({ json: { items } }));
      await page.goto("/");

      const banner = page.getByRole("region", { name: "Breaking news" });
      await expect(banner.getByText("Example headline one")).toBeVisible();
      await expect(banner.getByText("Example headline two")).toHaveCount(0);
      await page.screenshot({ path: `e2e-results/breaking-${shape.name}-${browserName}.png` });

      await banner.getByRole("button", { name: "+2 more" }).click();
      await expect(banner.getByText("Example headline three")).toBeVisible();

      await banner.getByRole("button", { name: "Dismiss: Example headline one" }).click();
      await expect(banner.getByText("Example headline one")).toHaveCount(0);
      await page.reload();
      await expect(page.getByRole("region", { name: "Breaking news" }).getByText("Example headline two")).toBeVisible();
      await expect(page.getByText("Example headline one")).toHaveCount(0);
    });
  });
}
