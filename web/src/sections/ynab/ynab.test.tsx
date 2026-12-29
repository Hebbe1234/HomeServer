import { readFileSync } from "node:fs";

import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { formatMoney, type Budget } from "../../api/budget";
import { Area } from "../Area";
import { PageAreaContext, PageData } from "../PageData";
import { SectionHost } from "../SectionHost";
import { calls, docOf, fakeHub, hubDoc, json, place, renderWith, settle } from "../testHub";
import type { View } from "../types";
import { ynabCatalog } from "./catalog";
import { frontCatalog } from "../front/catalog";
import { meCatalog } from "../me/catalog";
import { YnabNotice } from "../notices";

function budget(over: Partial<Budget> = {}): Budget {
  return {
    currency: "DKK",
    month: "2026-11",
    day_of_month: 15,
    days_in_month: 30,
    month_share: 0.5,
    budgeted: 6600,
    spent: 5300,
    spent_share: 0.803,
    groups: [
      {
        name: "Bills",
        budgeted: 5600,
        activity: -5200,
        remaining: 400,
        categories: [
          { name: "Rent", budgeted: 5000, activity: -4500, remaining: 500, overspent: false },
          { name: "Power", budgeted: 600, activity: -700, remaining: -100, overspent: true },
        ],
      },
    ],
    accounts: [{ name: "Checking", type: "checking", balance: 1234.56, on_budget: true }],
    scheduled: [{ date: "2026-11-20", amount: -99, category: "Subscriptions" }],
    as_of: new Date().toISOString(),
    stale: false,
    ...over,
  };
}

const NO_SUBS = { items: [], monthly_total: 0, line: null };

function serve(
  body: unknown,
  status = 200,
  inflation: { line: string | null } = { line: null },
  lumps: { state: string; review_line: string | null } = { state: "no_data", review_line: null },
  subscriptions: unknown = NO_SUBS,
  extra: Parameters<typeof fakeHub>[0] = {},
) {
  return fakeHub({
    "/budget": () => json(body, status),
    "/inflation": () => json(inflation),
    "/budget/lumps": () => json(lumps),
    "/subscriptions": () => json(subscriptions),
    ...extra,
  });
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const ALL = ynabCatalog.map((m) => m.id);

/** The sections in the order of the default Ynab page, with its notice. */
async function show(ids: string[] = ALL, view: View = "full", always = false) {
  const result = await renderWith(
    ynabCatalog,
    <PageData needsToday={false}>
      <YnabNotice />
      {ids.map((id, i) => (
        <SectionHost key={`${id}-${i}`} meta={ynabCatalog.find((m) => m.id === id)!} view={view} always={always} />
      ))}
    </PageData>,
  );
  // The first load of a section's code takes a few turns longer.
  await settle();
  await settle();
  return result;
}

describe("formatMoney", () => {
  it("formats for da-DK with the budget currency", () => {
    expect(formatMoney(1234.56, "DKK").replace(/\s/g, " ")).toBe("1.235 kr.");
    expect(formatMoney(-100, "DKK")).toContain("100");
    expect(formatMoney(5, null)).toContain("kr");
  });
});

describe("the YNAB sections", () => {
  it("shows month progress, groups, accounts and upcoming", async () => {
    serve(budget());
    await show();
    expect(await screen.findByText("Day 15 of 30")).toBeInTheDocument();
    expect(screen.getByText(/Spent/)).toBeInTheDocument();
    expect(screen.getByText("Bills")).toBeInTheDocument();
    expect(screen.getByText("Rent")).toBeInTheDocument();
    expect(screen.getByText("Checking")).toBeInTheDocument();
    expect(within(screen.getByLabelText("Upcoming")).getByText(/Subscriptions/)).toBeInTheDocument();
  });

  it("shows the personal inflation line from the hub when there is one", async () => {
    const line = "Your prices rose 3.2% over 12 months; the headline says 1.9%. Food +6.1% is why.";
    serve(budget(), 200, { line });
    await show();
    expect(await screen.findByLabelText("Personal inflation")).toHaveTextContent(line);
  });

  it("shows no inflation line without data", async () => {
    serve(budget());
    await show();
    await screen.findByText("Day 15 of 30");
    expect(screen.queryByLabelText("Personal inflation")).not.toBeInTheDocument();
  });

  it("shows the lumpy-month line when the hub has one", async () => {
    const review_line = "Næste store udgiftsmåned: marts ca. 2 520 kr (Insurance); læg ca. 630 kr/md til side";
    serve(budget(), 200, { line: null }, { state: "ok", review_line });
    await show();
    expect(await screen.findByLabelText("Lumpy months")).toHaveTextContent(review_line);
  });

  it("hides the lumpy-month line on insufficient history or when no month is lumpy", async () => {
    serve(budget(), 200, { line: null }, { state: "insufficient_history", review_line: "stale text" });
    await show();
    await screen.findByText("Day 15 of 30");
    expect(screen.queryByLabelText("Lumpy months")).not.toBeInTheDocument();
    cleanup();

    serve(budget(), 200, { line: null }, { state: "ok", review_line: null });
    await show();
    await screen.findByText("Day 15 of 30");
    expect(screen.queryByLabelText("Lumpy months")).not.toBeInTheDocument();
  });

  it("lists subscriptions with price change badge and last used, and an empty state", async () => {
    serve(budget(), 200, { line: null }, undefined, {
      items: [
        {
          payee: "Netflix",
          cadence: "monthly",
          amount: 149,
          next_charge: "2026-11-28",
          price_changed: true,
          previous_amount: 129,
          last_used: "unknown",
          unused_days: null,
          not_used_in_60_days: false,
        },
        {
          payee: "Letterboxd Pro",
          cadence: "yearly",
          amount: 190,
          next_charge: "2027-03-01",
          price_changed: false,
          previous_amount: null,
          last_used: "2026-08-27",
          unused_days: 90,
          not_used_in_60_days: true,
        },
      ],
      monthly_total: 165,
      line: "2 subscriptions cost about 165 kr a month.",
    });
    await show();
    const card = await screen.findByLabelText("Subscriptions");
    expect(await within(card).findByText("Netflix")).toBeInTheDocument();
    expect(card).toHaveTextContent(/price up from/);
    expect(card).toHaveTextContent("last used unknown");
    expect(card).toHaveTextContent("not used in 90 days");
  });

  it("renders the subscriptions card empty state", async () => {
    serve(budget());
    await show(ALL, "full", true);
    const card = await screen.findByLabelText("Subscriptions");
    expect(card).toHaveTextContent("No subscriptions found");
  });

  it("shows a hero with the total left to spend", async () => {
    serve(budget());
    await show();
    const hero = await screen.findByLabelText("Left to spend");
    expect(hero).toHaveTextContent(formatMoney(400, "DKK").replace(/\s/g, " "));
  });

  it("leaves the Opsparing (savings) group out of the left-to-spend hero but still lists it", async () => {
    const base = budget();
    serve(
      budget({
        groups: [
          ...base.groups,
          {
            name: "Opsparing",
            budgeted: 1000,
            activity: 0,
            remaining: 9000,
            categories: [{ name: "Hus", budgeted: 1000, activity: 0, remaining: 9000, overspent: false }],
          },
        ],
      }),
    );
    await show();
    const hero = await screen.findByLabelText("Left to spend");
    expect(hero).toHaveTextContent(formatMoney(400, "DKK").replace(/\s/g, " "));
    expect(screen.getByText("Opsparing")).toBeInTheDocument();
  });

  it("shows a per-category progress bar, in the accent colour when overspent", async () => {
    serve(budget());
    await show();
    const power = (await screen.findByText("Power")).closest("li");
    expect(power?.querySelector(".goal-bar")).toHaveClass("goal-behind");
    expect((await screen.findByText("Rent")).closest("li")?.querySelector(".goal-bar")).not.toHaveClass("goal-behind");
  });

  it("shows the accounts total and styles scheduled money in and out", async () => {
    serve(
      budget({
        accounts: [
          { name: "Checking", type: "checking", balance: 1000, on_budget: true },
          { name: "Savings", type: "savings", balance: 500, on_budget: true },
        ],
        scheduled: [
          { date: "2026-11-20", amount: -99, category: "Subscriptions" },
          { date: "2026-11-25", amount: 2000, category: "Salary" },
        ],
      }),
    );
    await show();
    expect(await screen.findByLabelText("Accounts total")).toHaveTextContent(/1\.500/);
    expect(within(screen.getByLabelText("Upcoming")).getByText(/Subscriptions/).closest("li")).toHaveClass("ynab-out");
    expect(screen.getByText(/Salary/).closest("li")).toHaveClass("ynab-in");
  });

  it("marks overspent categories only", async () => {
    serve(budget());
    await show();
    const power = (await screen.findByText("Power")).closest("li");
    expect(power).toHaveClass("ynab-over");
    expect(screen.getByText("Rent").closest("li")).not.toHaveClass("ynab-over");
  });

  it("renders the empty state without data", async () => {
    serve(budget({ groups: [], accounts: [], scheduled: [], as_of: null, stale: true, spent_share: null }));
    await show();
    expect(await screen.findByText("No budget data yet")).toBeInTheDocument();
  });

  it("shows empty notes for accounts and nothing scheduled", async () => {
    serve(budget({ accounts: [], scheduled: [] }));
    await show(ALL, "full", true);
    expect(await screen.findByText("No accounts")).toBeInTheDocument();
    expect(screen.getByText("Nothing scheduled")).toBeInTheDocument();
  });

  it("shows the error state when the hub fails", async () => {
    serve({}, 500);
    await show();
    expect(await screen.findByText(/could not|unavailable|error/i)).toBeInTheDocument();
  });
});

describe("the cooling-off drawer section", () => {
  function serveBoth(drawer: unknown) {
    serve(budget(), 200, undefined, undefined, undefined, { "/cooling-off": () => json(drawer) });
  }

  it("shows the open drawer with days left and the saved total", async () => {
    const future = new Date(Date.now() + 5 * 86_400_000);
    const iso = `${future.getFullYear()}-${String(future.getMonth() + 1).padStart(2, "0")}-${String(future.getDate()).padStart(2, "0")}`;
    serveBoth({
      cooling_off_days: 14,
      saved_total: 1200,
      open: [{ id: 1, name: "Kindle", price: 1099, link: null, decide_on: iso, due: false, outcome: null }],
      decided: [],
    });
    await show();
    expect(await screen.findByText("Kindle · 5 days left")).toBeInTheDocument();
    expect(screen.getByLabelText("Saved by waiting")).toBeInTheDocument();
  });

  it("puts the drawer above the category groups so adding does not need a long scroll", async () => {
    serveBoth({ cooling_off_days: 14, saved_total: 0, open: [], decided: [] });
    await show();
    const drawer = await screen.findByLabelText("Cooling-off drawer");
    const group = screen.getAllByRole("region").find((r) => r.getAttribute("aria-label") === "Accounts");
    expect(group).toBeDefined();
    expect(drawer.compareDocumentPosition(group as HTMLElement) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("leaves the section out when the hub has no drawer", async () => {
    serve(budget());
    await show();
    expect(await screen.findByText("Day 15 of 30")).toBeInTheDocument();
    expect(screen.queryByLabelText("Cooling-off drawer")).toBeNull();
  });
});

describe("the views", () => {
  it("draws a mini view of a few lines for every section", async () => {
    serve(
      budget(),
      200,
      { line: "Prices rose 3.2%." },
      { state: "ok", review_line: "Næste store udgiftsmåned: marts" },
      { items: [{ payee: "Netflix", cadence: "monthly", amount: 149, next_charge: "2026-11-28", price_changed: true, previous_amount: 129, last_used: "unknown", unused_days: null, not_used_in_60_days: false }], monthly_total: 149, line: null },
      { "/cooling-off": () => json({ cooling_off_days: 14, saved_total: 300, open: [], decided: [] }) },
    );
    await show(ALL, "mini");
    expect(screen.getByRole("region", { name: "Left to spend" })).toHaveTextContent("Day 15 of 30");
    expect(screen.getByRole("region", { name: "Cooling-off drawer" })).toHaveTextContent("Nothing in the drawer");
    expect(screen.getByRole("region", { name: "Money notes" })).toHaveTextContent("Prices rose 3.2%.");
    expect(screen.getByRole("region", { name: "Budget groups" })).toHaveTextContent("1 overspent: Power");
    expect(screen.getByRole("region", { name: "Accounts" })).toHaveTextContent("1 account");
    expect(screen.getByRole("region", { name: "Next 14 days" })).toHaveTextContent("1 scheduled");
    expect(screen.getByRole("region", { name: "Subscriptions" })).toHaveTextContent("A price went up");
    for (const region of screen.getAllByRole("region")) {
      expect(region.querySelectorAll(".mini-line").length).toBeLessThanOrEqual(3);
    }
  });

  it("draws the medium view like the full one", async () => {
    serve(budget());
    await show(ALL, "medium");
    expect(screen.getByLabelText("Left to spend")).toBeInTheDocument();
    expect(screen.getByText("Rent")).toBeInTheDocument();
  });

  it("asks the hub once for the budget, however many sections read it", async () => {
    const hub = serve(budget());
    await show();
    expect(calls(hub, "/budget")).toBe(1);
  });

  it("draws nothing without data, and the page says so", async () => {
    serve(budget({ groups: [], accounts: [], scheduled: [], as_of: null, stale: true, spent_share: null }));
    for (const view of ["mini", "medium", "full"] as const) {
      const { container } = await show(ALL.filter((id) => id !== "ynab-subscriptions" && id !== "ynab-wishes"), view);
      expect(container.querySelector(".slot")).toBeNull();
      expect(screen.getByText("No budget data yet")).toBeInTheDocument();
      cleanup();
    }
  });

  it("draws nothing and the page says so when the hub fails", async () => {
    serve({}, 500, undefined, undefined, undefined, {
      "/inflation": () => json({}, 500),
      "/budget/lumps": () => json({}, 500),
      "/subscriptions": () => json({}, 500),
    });
    for (const view of ["mini", "medium", "full"] as const) {
      const { container } = await show(ALL, view);
      expect(container.querySelector(".slot")).toBeNull();
      expect(screen.getByRole("alert")).toHaveTextContent("Could not reach YNAB");
      cleanup();
    }
  });

  it("is private: every section is listed so, and a guest sees none of it", async () => {
    expect(ynabCatalog.every((m) => m.private)).toBe(true);
    expect(ynabCatalog.every((m) => m.area === "ynab")).toBe(true);
  });

  it("has no fixed element ids", async () => {
    serve(budget());
    const { container } = await show([...ALL, "ynab-left"]);
    const ids = [...container.querySelectorAll("[id]")].map((e) => e.id);
    expect(ids.length).toBeGreaterThan(0);
    expect(new Set(ids).size).toBe(ids.length);
    expect(ids.some((id) => id.startsWith("ynab"))).toBe(false);
  });
});

describe("on the YNAB page itself", () => {
  async function showOnPage(ids: string[]) {
    await renderWith(
      ynabCatalog,
      <PageData needsToday={false}>
        <PageAreaContext.Provider value="ynab">
          {ids.map((id) => (
            <SectionHost key={id} meta={ynabCatalog.find((m) => m.id === id)!} view="full" always={false} />
          ))}
        </PageAreaContext.Provider>
      </PageData>,
    );
    for (let i = 0; i < 4; i++) await settle();
  }

  it("says what is empty without being asked to always show", async () => {
    serve(budget({ accounts: [], scheduled: [] }));
    await showOnPage(ALL);
    expect(screen.getByText("No accounts")).toBeInTheDocument();
    expect(screen.getByText("Nothing scheduled")).toBeInTheDocument();
    expect(screen.getByText("No subscriptions found")).toBeInTheDocument();
  });

  it("leaves those cards out of a budget with nothing in it", async () => {
    serve(budget({ groups: [], accounts: [], scheduled: [] }));
    await showOnPage(["ynab-accounts", "ynab-upcoming", "ynab-subscriptions"]);
    expect(document.querySelector(".slot")).toBeNull();
  });
});

describe("Accounts and Next 14 days as neighbours", () => {
  async function showArea(ids: string[], page: string = "ynab") {
    const doc = docOf({ [page]: ids.map((id) => place(id)) }, ynabCatalog.map((m) => m.id));
    doc.pages.push({ id: page, label: page, button: true, custom: page !== "ynab" });
    serve(budget(), 200, undefined, undefined, undefined, { "/ui/layout": hubDoc(doc) });
    const result = await renderWith(
      ynabCatalog,
      <PageData needsToday={false}>
        <Area area={page} />
      </PageData>,
    );
    for (let i = 0; i < 4; i++) await settle();
    return result;
  }
  const paired = () => Array.from(document.querySelectorAll(".ynab-pair > .slot"), (e) => e.getAttribute("data-slot"));

  beforeEach(() => window.localStorage.clear());

  it.each([
    [["ynab-accounts", "ynab-upcoming"]],
    [["ynab-upcoming", "ynab-accounts"]],
  ])("share a row on the YNAB page: %j", async (ids) => {
    await showArea(ids);
    expect(paired()).toEqual(ids);
  });

  it.each([
    ["apart", ["ynab-accounts", "ynab-left", "ynab-upcoming"], "ynab"],
    ["alone", ["ynab-accounts"], "ynab"],
    ["on another page", ["ynab-accounts", "ynab-upcoming"], "mine"],
  ])("take the full width when %s", async (_how, ids, page) => {
    await showArea(ids, page);
    expect(document.querySelectorAll(".slot")).toHaveLength(ids.length);
    expect(document.querySelector(".ynab-pair")).toBeNull();
  });

  it("has a row that gives a lone card the whole width", () => {
    const css = readFileSync("src/styles.css", "utf8");
    expect(css).toMatch(/\.ynab-pair \{\s*display: grid;\s*grid-template-columns: repeat\(auto-fit,/);
    expect(css).not.toContain('data-slot="ynab-');
  });
});

describe("short minis", () => {
  const line =
    "Your prices rose 4.1% over 12 months; the headline says 2.0%. Food +6.2% is why. Behind your allowance: Fun, Travel.";
  const lumpy =
    "Næste store udgiftsmåned: marts ca. 12 000 kr (Forsikring, Vægtafgift, Licens); læg ca. 2 000 kr/md til side";

  it("cuts the money notes to their first facts", async () => {
    serve(budget(), 200, { line }, { state: "ok", review_line: lumpy });
    await show(["ynab-notes"], "mini");
    expect(screen.getByText("Your prices rose 4.1% over 12 months")).toBeInTheDocument();
    expect(screen.getByText("Næste store udgiftsmåned: marts ca. 12 000 kr")).toBeInTheDocument();
  });

  it("names two overspent categories and counts the rest, and says one group", async () => {
    const over = (name: string) => ({ name, budgeted: 1, activity: -2, remaining: -1, overspent: true });
    serve(
      budget({
        groups: [{ name: "Bills", budgeted: 1, activity: -2, remaining: -1, categories: [over("A"), over("B"), over("C")] }],
      }),
    );
    await show(["ynab-groups"], "mini");
    expect(screen.getByText("1 group")).toBeInTheDocument();
    expect(screen.getByText("3 overspent: A, B +1 more")).toBeInTheDocument();
  });
});

describe("a changed subscription price", () => {
  const sub = (payee: string, amount: number, previous: number) => ({
    payee,
    cadence: "monthly",
    amount,
    monthly_amount: amount,
    next_charge: "2026-11-28",
    price_changed: true,
    previous_amount: previous,
    last_used: "unknown",
    unused_days: null,
    not_used_in_60_days: false,
  });
  const subs = (...items: ReturnType<typeof sub>[]) => ({ items, monthly_total: 1, line: null });

  it("says down for a price cut", async () => {
    serve(budget(), 200, undefined, undefined, subs(sub("Netflix", 99, 129)));
    await show(["ynab-subscriptions"], "mini");
    expect(screen.getByText("A price went down")).toBeInTheDocument();
    cleanup();
    serve(budget(), 200, undefined, undefined, subs(sub("Netflix", 99, 129)));
    await show(["ynab-subscriptions"]);
    expect(screen.getByText(/price down from/)).toBeInTheDocument();
    expect(screen.queryByText(/price up/)).toBeNull();
  });

  it("counts several rises", async () => {
    serve(budget(), 200, undefined, undefined, subs(sub("A", 149, 129), sub("B", 99, 79)));
    await show(["ynab-subscriptions"], "mini");
    expect(screen.getByText("2 prices went up")).toBeInTheDocument();
  });
});

describe("a wish added in one place", () => {
  it.each(["wish-add", "admin-links"])("reaches the drawer and the due cards at once, from %s", async (from) => {
    const item = (name: string, due: boolean) => ({ id: name.length, name, price: 100, link: null, decide_on: "2027-01-10", due, outcome: null });
    let open = [item("Lamp", true)];
    serve(budget(), 200, undefined, undefined, undefined, {
      "/cooling-off": () => json({ cooling_off_days: 14, saved_total: 0, open, decided: [] }),
      "POST /cooling-off": () => {
        open = [...open, item("Headphones", true)];
        return json(open[1]);
      },
    });
    const catalog = [...frontCatalog, ...ynabCatalog, ...meCatalog];
    await renderWith(
      catalog,
      <PageData needsToday={false}>
        {[from, "ynab-wishes", "wish"].map((id) => (
          <SectionHost key={id} meta={catalog.find((m) => m.id === id)!} view="full" always={false} />
        ))}
      </PageData>,
    );
    for (let i = 0; i < 4; i++) await settle();
    fireEvent.click(screen.getAllByRole("button", { name: "I want this" })[0]!);
    fireEvent.change(screen.getByLabelText("What do you want?"), { target: { value: "Headphones" } });
    fireEvent.change(screen.getByLabelText("Price in kr"), { target: { value: "100" } });
    fireEvent.click(screen.getByRole("button", { name: "Park it" }));
    for (let i = 0; i < 4; i++) await settle();
    expect(screen.getByText("Headphones · due")).toBeInTheDocument();
    expect(screen.getByRole("article", { name: "Still want Headphones?" })).toBeInTheDocument();
  });
});
