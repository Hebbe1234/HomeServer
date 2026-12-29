import { expect, test } from "@playwright/test";

import type { SourceBadge } from "../src/api/sourceBadges";
import type { Today } from "../src/api/today";
import { WHATS_ON_FIXTURE } from "../src/e2eFixtures";
import { stubGuestOff } from "./guestOff";

const SHAPES = [
  { name: "phone-portrait", width: 390, height: 844 },
  { name: "ipad-air", width: 1180, height: 820 },
  { name: "lenovo-m10-plus", width: 1920, height: 1200 },
];

const NOW = new Date("2026-11-26T09:42:00Z"); // Thursday
const FRESH = { available: true, as_of: "2026-11-26T09:30:00Z", stale: false };
const DAY: Today = {
  date: "2026-11-26",
  in_window: true,
  items: [],
  tomorrow_preview: [],
  weather: null,
  sources: { weather: FRESH, todoist: FRESH, gcal: FRESH },
};
const BADGES: SourceBadge[] = [{ id: "whats_on", label: "What's on", count: null, stale: false, error: null, enabled: true }];

test.beforeEach(({ page }) => stubGuestOff(page));

for (const shape of SHAPES) {
  test.describe(shape.name, () => {
    test.use({ viewport: { width: shape.width, height: shape.height } });

    test("the What's on page groups by day and filters with chips", async ({ page, browserName }) => {
      await page.clock.setFixedTime(NOW);
      await page.route("**/today*", (route) => route.fulfill({ json: DAY }));
      await page.route("**/sources/badges", (route) => route.fulfill({ json: BADGES }));
      await page.route("**/whats-on", (route) => route.fulfill({ json: WHATS_ON_FIXTURE }));
      await page.goto("/");

      await page.getByRole("navigation", { name: "Sources" }).getByRole("link", { name: "What's on" }).click();
      await expect(page).toHaveURL(/#\/s\/whats_on$/);
      await expect(page.getByRole("heading", { name: "This weekend" })).toBeVisible();
      await expect(page.getByText("Example Film")).toHaveCount(1); // grouped by film
      await expect(page.getByText("Seen")).toHaveCount(1);
      await expect(page.getByRole("region", { name: "January 2027" }).getByText("Later Orchestra")).toBeVisible();
      await page.screenshot({ path: `e2e-results/whatson-${shape.name}-${browserName}.png`, fullPage: true });

      await page.getByRole("button", { name: "Concert" }).click();
      await expect(page.getByText("Example Band")).toBeVisible();
      await expect(page.getByText("Example Film")).toHaveCount(0);
      await page.getByRole("button", { name: "Culture" }).click();
      await expect(page.getByText("Example Exhibition")).toBeVisible();
      await expect(page.getByText("Example Band")).toHaveCount(0);
    });
  });
}
