import { expect, test } from "@playwright/test";

import type { NetworkDevices } from "../src/api/network";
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

const device = (mac: string, over: object) => ({
  mac,
  name: null,
  known: false,
  ip: "192.0.2.10",
  hostname: "",
  vendor: null,
  online: true,
  first_seen: "2026-11-20T10:00:00Z",
  last_seen: "2026-11-25T18:40:00Z",
  ...over,
});

const DEVICES: NetworkDevices = {
  devices: [
    device("02:00:00:00:00:09", { hostname: "unfamiliar-device", ip: "192.0.2.99" }),
    device("02:00:00:00:00:02", { name: "Alex phone", known: true, ip: "192.0.2.21", vendor: "Private (randomised address)" }),
    device("02:00:00:00:00:07", { name: "Old laptop", known: true, online: false, ip: "192.0.2.50", last_seen: "2026-11-24T08:00:00Z" }),
  ],
  online: 2,
  unknown_online: 1,
  who_is_home: ["Alex phone"],
};

test.beforeEach(({ page }) => stubGuestOff(page));

for (const shape of SHAPES) {
  test.describe(shape.name, () => {
    test.use({ viewport: { width: shape.width, height: shape.height } });

    test("badge opens the network page and a device can be marked known", async ({ page, browserName }) => {
      await page.clock.setFixedTime(NOW);
      await page.route("**/today*", (route) => route.fulfill({ json: DAY }));
      await page.route("**/sources/badges", (route) =>
        route.fulfill({
          json: [{ id: "network", label: "Network", count: 2, stale: false, error: null, enabled: true, attention: true }],
        }),
      );
      await page.route("**/network/devices", (route) => route.fulfill({ json: DEVICES }));
      await page.route("**/network/devices/*", (route) =>
        route.fulfill({ json: { ...DEVICES.devices[0], known: true } }),
      );
      await page.goto("/");

      const pill = page.getByRole("link", { name: /Network/ });
      await expect(pill).toBeVisible();
      await expect(page.getByLabel("needs attention")).toBeVisible();
      await page.screenshot({ path: `e2e-results/network-badge-${shape.name}-${browserName}.png`, fullPage: true });

      await pill.click();
      await expect(page).toHaveURL(/#\/s\/network$/);
      await expect(page.getByRole("heading", { name: "Network", level: 1 })).toBeVisible();
      await expect(page.getByText("unfamiliar-device")).toBeVisible();
      await expect(page.getByText("Old laptop")).toBeVisible();
      await page.screenshot({ path: `e2e-results/network-page-${shape.name}-${browserName}.png`, fullPage: true });

      const markKnown = page.getByRole("button", { name: "Mark known" }).first();
      expect((await markKnown.boundingBox())?.height).toBeGreaterThanOrEqual(44);
      await markKnown.click();
      await expect(page.getByRole("button", { name: "Mark unknown" })).toHaveCount(3);
    });
  });
}
