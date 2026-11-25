import { expect, test, type Page } from "@playwright/test";

import type { SourceBadge } from "../src/api/sourceBadges";
import type { Today } from "../src/api/today";

// Same three screen shapes as day.spec.ts: phone portrait, the iPad Air and the Lenovo Tab M10 Plus.
const SHAPES = [
  { name: "phone-portrait", width: 390, height: 844 },
  { name: "ipad-air", width: 1180, height: 820 },
  { name: "lenovo-m10-plus", width: 1920, height: 1200 },
];

const NOW = new Date("2026-11-23T18:42:00Z");
const FRESH = { available: true, as_of: "2026-11-23T18:30:00Z", stale: false };
const DAY: Today = {
  date: "2026-11-23",
  in_window: true,
  items: [],
  tomorrow_preview: [],
  weather: null,
  sources: { weather: FRESH, todoist: FRESH, gcal: FRESH },
};

function badge(extra: Partial<SourceBadge> & Pick<SourceBadge, "id" | "label">): SourceBadge {
  return { count: null, stale: false, error: null, enabled: true, ...extra };
}

// "fixture" is the one page registered by the e2e build (src/e2eFixtures.tsx).
const BADGES: SourceBadge[] = [
  badge({ id: "fixture", label: "Fixture", count: 3 }),
  badge({ id: "older", label: "Older", stale: true }),
  badge({ id: "broken", label: "Broken", error: "boom" }),
  badge({ id: "off", label: "Switched off", enabled: false }),
];

async function open(page: Page, hash = "") {
  await page.clock.setFixedTime(NOW);
  await page.route("**/today*", (route) => route.fulfill({ json: DAY }));
  await page.route("**/sources/badges", (route) => route.fulfill({ json: BADGES }));
  await page.goto(`/${hash}`);
}

for (const shape of SHAPES) {
  test.describe(shape.name, () => {
    test.use({ viewport: { width: shape.width, height: shape.height } });

    test("the Sources row and a source page", async ({ page, browserName }) => {
      await open(page);
      const row = page.getByRole("navigation", { name: "Sources" });
      await expect(row).toBeVisible();
      await expect(row.getByRole("link")).toHaveCount(3); // the disabled one is hidden
      await expect(row.getByRole("link", { name: "Fixture 3" })).toBeVisible();
      await page.screenshot({ path: `e2e-results/sources-row-${shape.name}-${browserName}.png`, fullPage: true });

      await row.getByRole("link", { name: "Fixture 3" }).click();
      await expect(page).toHaveURL(/#\/s\/fixture$/);
      await expect(page.getByRole("heading", { name: "Fixture" })).toBeVisible();
      await expect(page.getByText("Fixture page content")).toBeVisible();
      await page.screenshot({ path: `e2e-results/sources-page-${shape.name}-${browserName}.png`, fullPage: true });

      await page.goBack(); // the browser back button
      await expect(page.getByRole("navigation", { name: "Sources" })).toBeVisible();

      await page.getByRole("navigation", { name: "Sources" }).getByRole("link", { name: "Fixture 3" }).click();
      await page.getByRole("link", { name: "← Today" }).click(); // the back link
      await expect(page).toHaveURL(/#\/$/);
      await expect(page.getByRole("navigation", { name: "Sources" })).toBeVisible();
    });
  });
}

test("an unknown source id shows page not found", async ({ page }) => {
  await open(page, "#/s/nope");
  await expect(page.getByRole("heading", { name: "Page not found" })).toBeVisible();
  await page.getByRole("link", { name: "← Today" }).click();
  await expect(page.getByRole("navigation", { name: "Sources" })).toBeVisible();
});

test("a failing badge request hides the row and leaves the day intact", async ({ page }) => {
  await page.clock.setFixedTime(NOW);
  await page.route("**/today*", (route) => route.fulfill({ json: DAY }));
  await page.route("**/sources/badges", (route) => route.abort("connectionrefused"));
  await page.goto("/");
  await expect(page.getByText("Mon 23 Nov · 19:42")).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Sources" })).toHaveCount(0);
});
