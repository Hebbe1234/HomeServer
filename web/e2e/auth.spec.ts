import { expect, test } from "@playwright/test";

import type { Today } from "../src/api/today";

const FRESH = { available: true, as_of: "2026-11-25T18:30:00Z", stale: false };
const DAY: Today = {
  date: "2026-11-25",
  in_window: true,
  items: [],
  tomorrow_preview: [],
  weather: null,
  sources: { weather: FRESH, todoist: FRESH, gcal: FRESH },
};

const SESSION = {
  authenticated: false,
  via: null,
  user: null,
  can_sign_in: true,
  enforced: true,
};

test.describe("sign-in (hub stubbed)", () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test("an unknown browser gets the sign-in screen instead of broken tiles", async ({
    page,
  }) => {
    await page.route("**/auth/session", (route) =>
      route.fulfill({ json: SESSION }),
    );
    await page.route("**/today*", (route) =>
      route.fulfill({
        status: 401,
        json: { detail: "authentication required" },
      }),
    );
    await page.goto("/");
    const link = page.getByRole("link", { name: "Sign in with Google" });
    await expect(link).toBeVisible();
    await expect(link).toHaveAttribute("href", "/auth/login");
  });

  test("a signed-in browser sees the app and can sign out", async ({
    page,
  }) => {
    let loggedOut = false;
    await page.route("**/auth/session", (route) =>
      route.fulfill({
        json: {
          ...SESSION,
          authenticated: true,
          via: "session",
          user: "owner@example.com",
        },
      }),
    );
    await page.route("**/today*", (route) => route.fulfill({ json: DAY }));
    await page.route("**/sources/badges", (route) =>
      route.fulfill({ json: [] }),
    );
    await page.route("**/auth/logout", (route) => {
      loggedOut =
        route.request().headers()["x-requested-with"] === "homeserver";
      return route.fulfill({ status: 204 });
    });
    await page.goto("/");
    await page.getByRole("button", { name: "Sign out" }).click();
    await expect.poll(() => loggedOut).toBe(true);
  });

  test("a session that ends while the app is open leads to the sign-in screen", async ({
    page,
  }) => {
    let authenticated = true;
    await page.route("**/auth/session", (route) =>
      route.fulfill({
        json: {
          ...SESSION,
          authenticated,
          via: authenticated ? "session" : null,
        },
      }),
    );
    await page.route("**/sources/badges", (route) =>
      route.fulfill({ json: [] }),
    );
    await page.route("**/today*", (route) =>
      authenticated
        ? route.fulfill({ json: DAY })
        : route.fulfill({
            status: 401,
            json: { detail: "authentication required" },
          }),
    );
    await page.goto("/");
    await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
    authenticated = false;
    await page.evaluate(() => fetch("/today"));
    await expect(
      page.getByRole("link", { name: "Sign in with Google" }),
    ).toBeVisible();
  });
});
