import { expect, test, type Page } from "@playwright/test";

import type { Today } from "../src/api/today";

const NOW = new Date("2026-12-20T10:00:00Z");
const FRESH = { available: true, as_of: "2026-12-20T09:50:00Z", stale: false };
const DAY: Today = {
  date: "2026-12-20",
  in_window: true,
  items: [],
  tomorrow_preview: [],
  weather: null,
  sources: { weather: FRESH, todoist: FRESH, gcal: FRESH },
};

const MASKED = {
  id: 4,
  label: "Forseglet aften, tag en jakke på",
  date: "2026-12-20",
  reveal_at: "2026-12-20T12:15:00Z",
  status: "sealed",
  alternatives_left: 2,
};
const REVEALED = {
  ...MASKED,
  status: "revealed",
  event: {
    title: "Secret Film",
    kind: "cinema",
    venue: "Biografen",
    starts_at: "2026-12-20T18:30:00+01:00",
    ends_at: null,
    url: null,
    price: null,
  },
  travel_seconds: 1500,
};

async function open(page: Page): Promise<string[]> {
  const posts: string[] = [];
  let revealed = false;
  await page.clock.setFixedTime(NOW);
  await page.route("**/today*", (route) => route.fulfill({ json: DAY }));
  await page.route("**/guest-mode", (route) => route.fulfill({ json: { active: false, reason: null, until: null } }));
  await page.route(/\/sealed$/, (route) => route.fulfill({ json: { sealed: revealed ? REVEALED : MASKED } }));
  await page.route(/\/sealed\/4\/reveal$/, (route) => {
    posts.push(`${route.request().method()} reveal`);
    revealed = true;
    return route.fulfill({ json: { sealed: REVEALED } });
  });
  await page.goto("/#/t/home");
  return posts;
}

test.describe("phone-portrait", () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test("shows the sealed card with a countdown, then the evening once unsealed", async ({ page }) => {
    const posts = await open(page);
    await expect(page.getByText("Forseglet aften, tag en jakke på")).toBeVisible();
    await expect(page.getByText(/åbnes om 2 t 15 min/)).toBeVisible();
    await expect(page.getByText("Secret Film")).toHaveCount(0);

    await page.getByRole("button", { name: "Åbn nu" }).click();
    await expect(page.getByText("Secret Film")).toBeVisible();
    await expect(page.getByText(/Biografen/)).toBeVisible();
    await expect(page.getByRole("button", { name: "Åbn nu" })).toHaveCount(0);
    expect(posts).toEqual(["POST reveal"]);

    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow).toBeLessThanOrEqual(0);
  });
});

test.describe("phone-portrait rating", () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test("asks for thumbs after the evening and shows the rating once sent", async ({ page }) => {
    const rated: unknown[] = [];
    let done = false;
    await page.clock.setFixedTime(new Date("2026-12-20T22:00:00Z"));
    await page.route("**/today*", (route) => route.fulfill({ json: DAY }));
    await page.route("**/guest-mode", (route) => route.fulfill({ json: { active: false, reason: null, until: null } }));
    await page.route(/\/sealed$/, (route) =>
      route.fulfill({ json: { sealed: done ? { ...REVEALED, status: "rated", rating: 3 } : REVEALED } }),
    );
    await page.route(/\/sealed\/4\/rate$/, (route) => {
      rated.push(route.request().postDataJSON());
      done = true;
      return route.fulfill({ json: { sealed: { ...REVEALED, status: "rated", rating: 3 } } });
    });
    await page.goto("/#/t/home");
    await page.getByRole("button", { name: "3 tommelfingre op" }).click();
    await expect(page.getByText(/Din bedømmelse: 👍👍👍/)).toBeVisible();
    expect(rated).toEqual([{ rating: 3 }]);
  });
});

