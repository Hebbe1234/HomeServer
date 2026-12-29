import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { setAdminToken } from "../api/admin";
import type { Taste } from "../api/taste";
import TasteLedger from "./TasteLedger";

const base: Taste = {
  themes: [
    { theme: "money", approved: 2, rejected: 1, parked: 0, waiting: 0, approval_rate: 2 / 3, sample_size: 3, too_few: false },
    { theme: "weather", approved: 0, rejected: 0, parked: 0, waiting: 1, approval_rate: null, sample_size: 1, too_few: true },
  ],
  recent: [
    { issue_number: 2, title: "Money digest", outcome: "rejected", themes: ["money"], days_waited: 3, owner_quote: "not for me", struck: false },
    { issue_number: 4, title: "Rain forecast", outcome: "waiting", themes: ["weather"], days_waited: 1, owner_quote: null, struck: false },
  ],
  refreshed_at: null,
};

let current: Taste;
let calls: { url: string; method: string }[];

function install() {
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url, method: init?.method ?? "GET" });
      if (url.startsWith("/admin/taste/")) {
        const struck = url.endsWith("/strike");
        current = {
          ...current,
          recent: current.recent.map((d) => (d.issue_number === 2 ? { ...d, struck } : d)),
          themes: struck
            ? [{ ...base.themes[0]!, rejected: 0, approval_rate: 1, sample_size: 2 }, base.themes[1]!]
            : base.themes,
        };
        return new Response(null, { status: 204 });
      }
      return new Response(JSON.stringify(current));
    }),
  );
}

beforeEach(() => {
  localStorage.clear();
  setAdminToken("tok");
  current = base;
});
afterEach(() => vi.unstubAllGlobals());

describe("TasteLedger", () => {
  it("renders theme bars with sample size, muted when too few, and the decisions with quotes", async () => {
    install();
    render(<TasteLedger />);
    expect(await screen.findByText("67% of 3")).toBeInTheDocument();
    expect(screen.getByText("too few (1)")).toBeInTheDocument();
    expect(screen.getByText("weather").closest("li")).toHaveAttribute("data-muted", "true");
    expect(screen.getByText("money").closest("li")).toHaveAttribute("data-muted", "false");
    expect(screen.getByText(/#2 Money digest/)).toBeInTheDocument();
    expect(screen.getByText(/rejected, waited 3 days/)).toBeInTheDocument();
    expect(screen.getByText("not for me")).toBeInTheDocument();
    expect(screen.getByText(/\d+ themes?/)).toBeInTheDocument();
  });

  it("strikes a row out, refetches and shows the new stats; restore reverses it", async () => {
    install();
    render(<TasteLedger />);
    const row = (await screen.findByText(/#2 Money digest/)).closest("li")!;
    await userEvent.click(row.querySelector("button")!);
    expect(await screen.findByText("100% of 2")).toBeInTheDocument();
    expect(calls.some((c) => c.url === "/admin/taste/2/strike" && c.method === "POST")).toBe(true);
    const struckTitle = screen.getByText(/#2 Money digest/);
    expect(struckTitle).toHaveStyle({ textDecoration: "line-through" });
    const button = struckTitle.closest("li")!.querySelector("button")!;
    expect(button).toHaveTextContent("Restore");
    await userEvent.click(button);
    expect(await screen.findByText("67% of 3")).toBeInTheDocument();
    expect(calls.some((c) => c.url === "/admin/taste/2/unstrike")).toBe(true);
    expect(screen.getByText(/#2 Money digest/)).not.toHaveStyle({ textDecoration: "line-through" });
  });

  it("shows an error when the strike is rejected", async () => {
    install();
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) =>
        url.startsWith("/admin/")
          ? new Response(JSON.stringify({ detail: "Invalid or missing admin token" }), { status: 401 })
          : new Response(JSON.stringify(base)),
      ),
    );
    render(<TasteLedger />);
    await userEvent.click((await screen.findByText(/#2 Money digest/)).closest("li")!.querySelector("button")!);
    expect(await screen.findByRole("alert")).toHaveTextContent(/rejected the admin token/);
  });

  it("is hidden with no data yet or when the hub fails", async () => {
    current = { themes: [], recent: [], refreshed_at: null };
    install();
    const { container, unmount } = render(<TasteLedger />);
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
    unmount(); // copies on screen share one request: only a fresh one asks again
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 500 })));
    const second = render(<TasteLedger />);
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(second.container).toBeEmptyDOMElement();
  });
});
