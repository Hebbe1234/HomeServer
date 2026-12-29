import type { Page } from "@playwright/test";

/** Guest mode off. Without an answer the pages hide every private section. */
export async function stubGuestOff(page: Page): Promise<void> {
  await page.route("**/guest-mode", (route) => route.fulfill({ json: { active: false, reason: null, until: null } }));
}
