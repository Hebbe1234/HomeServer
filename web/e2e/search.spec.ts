import { expect, test } from "@playwright/test";

import type { Today } from "../src/api/today";
import { stubGuestOff } from "./guestOff";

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
const ANSWER = {
  query: "milk",
  total: 2,
  groups: [
    { source: "todoist", total: 1, results: [{ ref: "task:1", title: "Buy milk", snippet: "Buy <mark>milk</mark>", day: "2026-11-25", page: null }] },
    { source: "library", total: 1, results: [{ ref: "loan:2", title: "Milk book", snippet: "<mark>Milk</mark> book", day: null, page: "library" }] },
  ],
};

test.beforeEach(({ page }) => stubGuestOff(page));

for (const shape of [
  { name: "phone-portrait", width: 390, height: 844 },
  { name: "ipad-air", width: 1180, height: 820 },
]) {
  test.describe(shape.name, () => {
    test.use({ viewport: { width: shape.width, height: shape.height } });

    test("slash focuses search, results are grouped, tap navigates, no hits shown", async ({ page }) => {
      await page.clock.setFixedTime(NOW);
      await page.route("**/today*", (route) => route.fulfill({ json: DAY }));
      await page.route("**/sources/badges", (route) => route.fulfill({ json: [] }));
      await page.route("**/search*", (route) => {
        const q = new URL(route.request().url()).searchParams.get("q");
        return route.fulfill({ json: q === "milk" ? ANSWER : { query: q, total: 0, groups: [] } });
      });
      await page.goto("/");

      const box = page.getByRole("searchbox");
      await expect(box).toBeVisible();
      await page.keyboard.press("/");
      await expect(box).toBeFocused();
      await box.fill("zzzz");
      await expect(page.getByText(/No results for/)).toBeVisible();

      await box.fill("milk");
      await expect(page.getByRole("region", { name: "todoist" })).toBeVisible();
      await expect(page.getByRole("region", { name: /library/i })).toBeVisible();
      await expect(page.locator("mark").first()).toHaveText("milk");

      await page.getByRole("link", { name: /Milk book/ }).click();
      await expect(page).toHaveURL(/#\/s\/library$/);
    });
  });
}
