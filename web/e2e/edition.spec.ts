import { expect, test } from "@playwright/test";

import type { Today } from "../src/api/today";
import { stubGuestOff } from "./guestOff";

const NOW = new Date("2026-12-05T09:00:00Z");
const FRESH = { available: true, as_of: "2026-12-05T08:30:00Z", stale: false };
const DAY: Today = {
  date: "2026-12-05",
  in_window: true,
  items: [],
  tomorrow_preview: [],
  weather: null,
  sources: { weather: FRESH, todoist: FRESH, gcal: FRESH },
};
const EDITION = {
  available: true,
  built_at: "2026-12-05T05:30:00Z",
  date: "2026-12-05",
  title: "Slow Saturday",
  weekend: true,
  closing: "That is the paper. You are done until tomorrow.",
  stories: [
    {
      headline: "Bridge opens",
      outlets: ["DR"],
      local: false,
      first_seen: "2026-12-01T08:00:00Z",
      last_seen: "2026-12-01T09:00:00Z",
      items: [{ title: "Bridge opens today", link: "https://example.com/a", outlet: "DR", published_at: "2026-12-01T08:00:00Z" }],
    },
  ],
};

test.beforeEach(({ page }) => stubGuestOff(page));

test("Day card opens the Slow Saturday edition, which ends with the closing line", async ({ page }) => {
  await page.clock.setFixedTime(NOW);
  await page.route("**/today*", (route) => route.fulfill({ json: DAY }));
  await page.route("**/sources/badges", (route) => route.fulfill({ json: [] }));
  await page.route("**/edition", (route) => route.fulfill({ json: EDITION }));
  await page.goto("/");
  await page.getByRole("link", { name: "Slow Saturday" }).click();
  await expect(page).toHaveURL(/#\/edition$/);
  await expect(page.getByText("Bridge opens", { exact: true })).toBeVisible();
  await expect(page.getByRole("link", { name: /Save to read later: Bridge opens today/ })).toHaveAttribute("href", /instapaper\.com/);
  await expect(page.getByText("That is the paper. You are done until tomorrow.")).toBeVisible();
});

test("a disabled edition leaves no card and a calm page", async ({ page }) => {
  await page.clock.setFixedTime(NOW);
  await page.route("**/today*", (route) => route.fulfill({ json: DAY }));
  await page.route("**/sources/badges", (route) => route.fulfill({ json: [] }));
  await page.route("**/edition", (route) => route.fulfill({ status: 404, json: { detail: "the edition is not enabled" } }));
  await page.goto("/");
  await expect(page.getByRole("link", { name: "Slow Saturday" })).toHaveCount(0);
  await page.goto("/#/edition");
  await expect(page.getByText(/No edition today/)).toBeVisible();
});
