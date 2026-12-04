import { expect, test } from "@playwright/test";

import type { Library } from "../src/api/library";
import type { Today } from "../src/api/today";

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

const LIBRARY: Library = {
  loans: [
    { id: "1", title: "The Overdue Tale", author: "A. Author", due: "2026-11-23", overdue: true, loan_date: "2026-10-26", renewable: true },
    {
      id: "2",
      title: "Reserved Elsewhere",
      due: "2026-12-01",
      overdue: false,
      loan_date: "2026-11-03",
      renewable: false,
      renewal_reasons: ["deniedReserved"],
    },
    { id: "3", title: "From Another Library", author: "B. Writer", due: "2026-12-07", overdue: false, loan_type: "interlibrary" },
  ],
  reservations: [
    { id: "r1", title: "Ready Book", state: "ready", pickup_by: "2026-11-30", pickup_branch: "Main library" },
    { id: "r2", title: "Waiting Book", state: "waiting", pickup_by: null, number_in_queue: 3 },
  ],
  next_due: "2026-11-23",
  overdue_count: 1,
  ready_count: 1,
  reservations_total: 2,
  as_of: "2026-11-25T18:30:00Z",
  stale: false,
  errand_walk: "Errand walk tomorrow 09:00-10:00 to Main library: return The Overdue Tale (2 km, about 2,600 steps).",
};

for (const shape of SHAPES) {
  test.describe(shape.name, () => {
    test.use({ viewport: { width: shape.width, height: shape.height } });

    test("card title opens the library page and back returns to the day", async ({ page, browserName }) => {
      await page.clock.setFixedTime(NOW);
      await page.route("**/today*", (route) => route.fulfill({ json: DAY }));
      await page.route("**/sources/badges", (route) => route.fulfill({ json: [] }));
      await page.route("**/library", (route) => route.fulfill({ json: LIBRARY }));
      await page.goto("/");

      const title = page.getByRole("link", { name: "Library 3 ›" });
      await expect(title).toBeVisible();
      expect((await title.boundingBox())?.height).toBeGreaterThanOrEqual(44);
      await expect(page.getByText(LIBRARY.errand_walk ?? "")).toBeVisible();
      await page.screenshot({ path: `e2e-results/library-card-${shape.name}-${browserName}.png`, fullPage: true });

      await title.click();
      await expect(page).toHaveURL(/#\/s\/library$/);
      await expect(page.getByRole("heading", { name: "Library", level: 1 })).toBeVisible();
      await expect(page.getByText("3 loans, next due Mon 23 Nov, 1 overdue, 2 reservations, 1 ready")).toBeVisible();
      await expect(page.getByText("overdue by 2 days")).toBeVisible();
      await expect(page.getByText("Interlibrary loan")).toBeVisible();
      await expect(page.getByText("Not renewable, reserved by someone else")).toBeVisible();
      await expect(page.getByText("Ready for pickup")).toBeVisible();
      await expect(page.getByText("Number 3 in the queue")).toBeVisible();
      await page.screenshot({ path: `e2e-results/library-page-${shape.name}-${browserName}.png`, fullPage: true });

      await page.getByRole("link", { name: "← Today" }).click();
      await expect(page).toHaveURL(/#\/$/);
      await expect(page.getByRole("link", { name: "Library 3 ›" })).toBeVisible();
    });
  });
}
