import { expect, test } from "@playwright/test";

import { stubGuestOff } from "./guestOff";

const SHAPES = [
  { name: "phone-portrait", width: 390, height: 844 },
  { name: "ipad-air", width: 1180, height: 820 },
  { name: "lenovo-m10-plus", width: 1920, height: 1200 },
];

const NOW = new Date("2026-12-04T10:00:00Z");

for (const shape of SHAPES) {
  test.describe(shape.name, () => {
    test.use({ viewport: { width: shape.width, height: shape.height } });

    test("the Exposure section lists reads per client and flags a jump", async ({ page, browserName }) => {
      await page.clock.setFixedTime(NOW);
      await stubGuestOff(page);
      await page.route("**/auth/tokens", (route) => route.fulfill({ json: { tokens: [] } }));
      await page.route("**/auth/sessions", (route) => route.fulfill({ json: { sessions: [] } }));
      await page.route("**/auth/feed", (route) =>
        route.fulfill({ json: { birthdays: true, goals: true, library: true, titles: false } }),
      );
      await page.route("**/auth/exposure", (route) =>
        route.fulfill({
          json: {
            week_start: "2026-11-28",
            tokens: [
              {
                token: "claude",
                spike: true,
                levels: [
                  { sensitivity: "financial", calls: 30, spike: true },
                  { sensitivity: "health", calls: 3, spike: false },
                ],
              },
              { token: "tablet", spike: false, levels: [{ sensitivity: "public", calls: 2, spike: false }] },
            ],
          },
        }),
      );
      await page.goto("/#/access");
      const section = page.locator("section", { has: page.getByRole("heading", { name: "Exposure" }) });
      await expect(section).toBeVisible();
      const claude = section.locator("li", { hasText: "claude" });
      await expect(claude).toContainText("jump over 5x");
      await expect(claude).toContainText("financial 30 (jump)");
      await expect(claude).toContainText("health 3");
      await expect(section.locator("li", { hasText: "tablet" })).not.toContainText("jump");
      await page.screenshot({ path: `e2e-results/access-exposure-${shape.name}-${browserName}.png`, fullPage: true });
    });
  });
}
