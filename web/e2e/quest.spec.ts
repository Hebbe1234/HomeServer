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

function item(extra: Record<string, unknown> = {}) {
  return {
    id: 7,
    status: "proposed",
    title: "Dune",
    kind: "film",
    venue: "Biffen",
    starts_at: "2026-12-02T18:00:00+00:00",
    ends_at: null,
    url: null,
    price: null,
    reasons: ["Fits a free evening"],
    can_swap: true,
    ...extra,
  };
}

async function open(page: Page): Promise<string[]> {
  const posts: string[] = [];
  await page.clock.setFixedTime(NOW);
  await page.route("**/today*", (route) => route.fulfill({ json: DAY }));
  await page.route(/\/quest$/, (route) =>
    route.fulfill({ json: { quest: item(), alternative: item({ id: null, title: "Jazz Night" }), reason: null } }),
  );
  await page.route(/\/quest\/7\/(accept|went)$/, (route) => {
    const action = new URL(route.request().url()).pathname.split("/").pop();
    posts.push(`${route.request().method()} ${action}`);
    const status = action === "accept" ? "accepted" : "went";
    return route.fulfill({ json: { quest: item({ status }), alternative: null, reason: null } });
  });
  await page.route("**/quest/stamps", (route) =>
    route.fulfill({ json: { stamps: [item({ status: "went" })], month_count: 1 } }),
  );
  await page.goto("/");
  return posts;
}

for (const shape of SHAPES) {
  test.describe(shape.name, () => {
    test.use({ viewport: { width: shape.width, height: shape.height } });

    test("accepts the quest, marks it went and finds the stamp on the Quests page", async ({ page }) => {
      const posts = await open(page);
      await expect(page.getByText("Dune")).toBeVisible();
      await expect(page.getByText("Or: Jazz Night")).toBeVisible();
      await page.getByRole("button", { name: "Accept" }).click();
      await page.getByRole("button", { name: "Went" }).click();
      await expect(page.getByText(/Stamped/)).toBeVisible();
      expect(posts).toEqual(["POST accept", "POST went"]);

      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      expect(overflow).toBeLessThanOrEqual(0);

      await page.getByRole("link", { name: "Quests" }).click();
      await expect(page.getByRole("heading", { name: "Quests" })).toBeVisible();
      await expect(page.getByText("1 this month")).toBeVisible();
      await expect(page.getByText("Dune")).toBeVisible();
    });
  });
}
