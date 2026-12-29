import { expect, test } from "@playwright/test";

import type { Idea } from "../src/api/admin";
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

const idea = (number: number, over: Partial<Idea>): Idea => ({
  number,
  title: `Idea ${number}`,
  url: `https://example.test/${number}`,
  labels: [],
  origin: "agent",
  epic: false,
  needs_human: false,
  status: "inbox",
  ...over,
});

test.beforeEach(({ page }) => stubGuestOff(page));

for (const shape of SHAPES) {
  test.describe(shape.name, () => {
    test.use({ viewport: { width: shape.width, height: shape.height } });

    test("token, list, approve and undo", async ({ page, browserName }) => {
      await page.clock.setFixedTime(NOW);
      let ideas = [idea(1, {}), idea(2, { epic: true, origin: "owner", status: "ready" })];
      await page.route("**/today*", (route) => route.fulfill({ json: DAY }));
      await page.route("**/sources/badges", (route) => route.fulfill({ json: [] }));
      await page.route("**/admin/inbox/count", (route) => route.fulfill({ json: { count: 1 } }));
      await page.route("**/admin/ideas", (route) => route.fulfill({ json: { ideas } }));
      await page.route("**/admin/ideas/1/approve", (route) => {
        ideas = ideas.map((i) => (i.number === 1 ? { ...i, origin: "owner", status: "ready" } : i));
        return route.fulfill({ json: { number: 1, action: "approve", labels: [], state: "open", board_synced: true, audit_id: 1 } });
      });
      await page.route("**/admin/undo", (route) => {
        ideas = ideas.map((i) => (i.number === 1 ? { ...i, origin: "agent", status: "inbox" } : i));
        return route.fulfill({ json: { number: 1, action: "approve", labels: [], board_synced: true } });
      });
      await page.goto("/");
      await page.getByRole("link", { name: /Admin/ }).click();
      await expect(page).toHaveURL(/#\/admin$/);
      await page.getByLabel("Admin token").fill("tok");
      await page.getByRole("button", { name: "Save token" }).click();
      await expect(page.getByText("Idea 1")).toBeVisible();
      await page.screenshot({ path: `e2e-results/admin-${shape.name}-${browserName}.png`, fullPage: true });

      const approve = page.getByRole("button", { name: "Approve", exact: true }).first();
      expect((await approve.boundingBox())?.height).toBeGreaterThanOrEqual(44);
      await approve.click();
      await expect(page.getByText("Last: approve #1")).toBeVisible();
      await expect(page.getByText("agent, inbox")).toHaveCount(0);
      await page.getByRole("button", { name: "Undo last" }).click();
      await expect(page.getByText("Undid approve on #1")).toBeVisible();
      await expect(page.getByText("agent, inbox")).toBeVisible();
    });
    test("unblock desk lists the ranked items", async ({ page, browserName }) => {
      await page.clock.setFixedTime(NOW);
      await page.route("**/today*", (route) => route.fulfill({ json: DAY }));
      await page.route("**/sources/badges", (route) => route.fulfill({ json: [] }));
      await page.route("**/admin/inbox/count", (route) => route.fulfill({ json: { count: 0 } }));
      await page.route("**/admin/ideas", (route) => route.fulfill({ json: { ideas: [] } }));
      await page.route("**/unblock", (route) =>
        route.fulfill({
          json: {
            total: "1 thing, about 10 minutes, would switch on Feed",
            error: null,
            tinker_block: { start: "2026-11-25T19:00:00+01:00", end: "2026-11-25T19:20:00+01:00", numbers: [12] },
            items: [
              { number: 12, title: "Human: make a token", age_days: 9, minutes: 10, kind: "task", unlocks: ["Feed"] },
            ],
          },
        }),
      );
      await page.goto("/#/admin");
      await page.getByLabel("Admin token").fill("tok");
      await page.getByRole("button", { name: "Save token" }).click();
      await page.getByRole("heading", { name: "Unblock desk" }).click();
      await expect(page.getByText("1 thing, about 10 minutes, would switch on Feed")).toBeVisible();
      await expect(page.getByRole("link", { name: "#12" })).toBeVisible();
      await expect(page.getByText(/Tinker hour:/)).toBeVisible();
      await page.getByRole("button", { name: "Done", exact: true }).click();
      await expect(page.getByRole("button", { name: "Confirm done #12" })).toBeVisible();
      await expect(page.getByText(/9 days old, about 10 min, unlocks: Feed/)).toBeVisible();
      await page.screenshot({ path: `e2e-results/admin-unblock-${shape.name}-${browserName}.png`, fullPage: true });
    });
  });
}
