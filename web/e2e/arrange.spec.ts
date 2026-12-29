import { expect, test, type Page } from "@playwright/test";

// Arrange page with a stubbed hub. The page is reachable once App.tsx routes #/admin/arrange.

interface Placement {
  section: string;
  always: boolean;
  placed: boolean;
}
interface Doc {
  pages: unknown[];
  areas: Record<string, Placement[]>;
  known: string[];
}

async function open(page: Page): Promise<{ saved: Doc[] }> {
  const saved: Doc[] = [];
  let version: number | null = null;
  await page.addInitScript(() => localStorage.setItem("homeserver.adminToken", "tok"));
  await page.route("**/guest-mode", (route) => route.fulfill({ json: { active: false, reason: null, until: null } }));
  await page.route("**/ui/layout", (route) =>
    route.fulfill({ json: { version, doc: saved[saved.length - 1] ?? null, can_undo: saved.length > 0 } }),
  );
  await page.route("**/admin/layout", (route) => {
    const { doc } = route.request().postDataJSON() as { doc: Doc };
    saved.push(doc);
    version = saved.length;
    return route.fulfill({ json: { version, doc, can_undo: true } });
  });
  await page.goto("/#/admin/arrange");
  return { saved };
}

const column = (page: Page, name: string) => page.getByRole("region", { name, exact: true });

async function ends(page: Page) {
  const from = await column(page, "Today & home").locator('[data-arr-item="shipped"] .arr-handle').boundingBox();
  const to = await column(page, "Dev").locator("h2 button").boundingBox();
  return {
    from: { x: from!.x + from!.width / 2, y: from!.y + from!.height / 2 },
    to: { x: to!.x + to!.width / 2, y: to!.y + to!.height / 2 },
  };
}

async function expectMoved(page: Page, saved: Doc[]) {
  await expect.poll(() => saved.length).toBe(1);
  expect(saved[0]!.areas.github?.map((p) => p.section)).toContain("shipped");
  expect((saved[0]!.areas.home ?? []).map((p) => p.section)).not.toContain("shipped");
  await page.reload();
  const open = column(page, "Dev").locator("h2 button");
  if ((await open.getAttribute("aria-expanded")) === "false") await open.click();
  await expect(column(page, "Dev").locator('[data-arr-item="shipped"]')).toBeVisible();
}

test.describe("mouse", () => {
  test.use({ viewport: { width: 1600, height: 1600 } });

  test("drags the shipped log to Dev", async ({ page }) => {
    const { saved } = await open(page);
    await expect(column(page, "Dev")).toBeVisible();
    const { from, to } = await ends(page);
    await page.mouse.move(from.x, from.y);
    await page.mouse.down();
    await page.mouse.move(to.x, to.y, { steps: 8 });
    await page.mouse.up();
    await expectMoved(page, saved);
  });
});

test.describe("touch on a phone", () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true });

  test("drags the shipped log to the folded Dev column", async ({ page, browserName }) => {
    test.skip(browserName !== "chromium", "real touch events need the Chrome DevTools protocol");
    const { saved } = await open(page);
    await column(page, "Today & home").locator("h2 button").click();
    const dev = column(page, "Dev").locator("h2 button");
    const handle = column(page, "Today & home").locator('[data-arr-item="shipped"] .arr-handle');
    await handle.evaluate((el) => el.scrollIntoView({ block: "center" }));
    const box = (await handle.boundingBox())!;
    const from = { x: box.x + box.width / 2, y: box.y + box.height / 2 };
    const touch = await page.context().newCDPSession(page);
    const send = (type: "touchStart" | "touchMove" | "touchEnd", points: { x: number; y: number }[]) =>
      touch.send("Input.dispatchTouchEvent", { type, touchPoints: points });
    const top = async () => (await dev.boundingBox())!.y;
    await send("touchStart", [from]);
    // Dev is below the screen: holding near the bottom edge scrolls it into view.
    if ((await top()) > 700) {
      await send("touchMove", [{ x: from.x + 60, y: 830 }]);
      await expect.poll(top).toBeLessThan(700);
    }
    await send("touchMove", [{ x: from.x + 60, y: 422 }]); // away from the edge: scrolling stops
    const target = (await dev.boundingBox())!;
    await send("touchMove", [{ x: target.x + target.width / 2, y: target.y + target.height / 2 }]);
    await send("touchEnd", []);
    await expectMoved(page, saved);
  });
});
