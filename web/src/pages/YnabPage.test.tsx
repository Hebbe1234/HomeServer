import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { formatMoney, type Budget } from "../api/budget";
import YnabPage from "./YnabPage";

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

function serve(
  body: unknown,
  status = 200,
  inflation: { line: string | null } = { line: null },
  lumps: { state: string; review_line: string | null } = { state: "no_data", review_line: null },
) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) =>
      url === "/inflation"
        ? new Response(JSON.stringify(inflation))
        : url === "/budget/lumps"
          ? new Response(JSON.stringify(lumps))
          : new Response(JSON.stringify(body), { status }),
    ),
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("formatMoney", () => {
  it("formats for da-DK with the budget currency", () => {
    expect(formatMoney(1234.56, "DKK").replace(/\s/g, " ")).toBe("1.235 kr.");
    expect(formatMoney(-100, "DKK")).toContain("100");
    expect(formatMoney(5, null)).toContain("kr");
  });
});

describe("YnabPage", () => {
  it("shows month progress, groups, accounts and upcoming", async () => {
    serve(budget());
    render(<YnabPage />);
    expect(await screen.findByText("Day 15 of 30")).toBeInTheDocument();
    expect(screen.getByText(/Spent/)).toBeInTheDocument();
    expect(screen.getByText("Bills")).toBeInTheDocument();
    expect(screen.getByText("Rent")).toBeInTheDocument();
    expect(screen.getByText("Checking")).toBeInTheDocument();
    expect(screen.getByText(/Subscriptions/)).toBeInTheDocument();
  });

  it("shows the personal inflation line from the hub when there is one", async () => {
    const line = "Your prices rose 3.2% over 12 months; the headline says 1.9%. Food +6.1% is why.";
    serve(budget(), 200, { line });
    render(<YnabPage />);
    expect(await screen.findByLabelText("Personal inflation")).toHaveTextContent(line);
  });

  it("shows no inflation line without data", async () => {
    serve(budget());
    render(<YnabPage />);
    await screen.findByText("Day 15 of 30");
    expect(screen.queryByLabelText("Personal inflation")).not.toBeInTheDocument();
  });

  it("shows the lumpy-month line when the hub has one", async () => {
    const review_line = "Næste store udgiftsmåned: marts ca. 2 520 kr (Insurance); læg ca. 630 kr/md til side";
    serve(budget(), 200, { line: null }, { state: "ok", review_line });
    render(<YnabPage />);
    expect(await screen.findByLabelText("Lumpy months")).toHaveTextContent(review_line);
  });

  it("hides the lumpy-month line on insufficient history or when no month is lumpy", async () => {
    serve(budget(), 200, { line: null }, { state: "insufficient_history", review_line: "stale text" });
    const { unmount } = render(<YnabPage />);
    await screen.findByText("Day 15 of 30");
    expect(screen.queryByLabelText("Lumpy months")).not.toBeInTheDocument();
    unmount();

    serve(budget(), 200, { line: null }, { state: "ok", review_line: null });
    render(<YnabPage />);
    await screen.findByText("Day 15 of 30");
    expect(screen.queryByLabelText("Lumpy months")).not.toBeInTheDocument();
  });

  it("shows a hero with the total left to spend", async () => {
    serve(budget());
    render(<YnabPage />);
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
    render(<YnabPage />);
    const hero = await screen.findByLabelText("Left to spend");
    expect(hero).toHaveTextContent(formatMoney(400, "DKK").replace(/\s/g, " "));
    expect(screen.getByText("Opsparing")).toBeInTheDocument();
  });

  it("shows a per-category progress bar, in the accent colour when overspent", async () => {
    serve(budget());
    render(<YnabPage />);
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
    render(<YnabPage />);
    expect(await screen.findByLabelText("Accounts total")).toHaveTextContent(/1\.500/);
    expect(screen.getByText(/Subscriptions/).closest("li")).toHaveClass("ynab-out");
    expect(screen.getByText(/Salary/).closest("li")).toHaveClass("ynab-in");
  });

  it("marks overspent categories only", async () => {
    serve(budget());
    render(<YnabPage />);
    const power = (await screen.findByText("Power")).closest("li");
    expect(power).toHaveClass("ynab-over");
    expect(screen.getByText("Rent").closest("li")).not.toHaveClass("ynab-over");
  });

  it("renders the empty state without data", async () => {
    serve(budget({ groups: [], accounts: [], scheduled: [], as_of: null, stale: true, spent_share: null }));
    render(<YnabPage />);
    expect(await screen.findByText("No budget data yet")).toBeInTheDocument();
  });

  it("shows empty notes for accounts and nothing scheduled", async () => {
    serve(budget({ accounts: [], scheduled: [] }));
    render(<YnabPage />);
    expect(await screen.findByText("No accounts")).toBeInTheDocument();
    expect(screen.getByText("Nothing scheduled")).toBeInTheDocument();
  });

  it("shows the error state when the hub fails", async () => {
    serve({}, 500);
    render(<YnabPage />);
    expect(await screen.findByText(/could not|unavailable|error/i)).toBeInTheDocument();
  });
});

describe("YnabPage cooling-off drawer", () => {
  function serveBoth(drawer: unknown) {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) =>
        url.startsWith("/cooling-off")
          ? new Response(JSON.stringify(drawer), { status: 200 })
          : new Response(JSON.stringify(budget()), { status: 200 }),
      ),
    );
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
    render(<YnabPage />);
    expect(await screen.findByText("Kindle · 5 days left")).toBeInTheDocument();
    expect(screen.getByLabelText("Saved by waiting")).toBeInTheDocument();
  });

  it("leaves the section out when the hub has no drawer", async () => {
    serve(budget());
    render(<YnabPage />);
    expect(await screen.findByText("Day 15 of 30")).toBeInTheDocument();
    expect(screen.queryByLabelText("Cooling-off drawer")).toBeNull();
  });
});
