import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { Fact, Facts } from "../api/facts";
import { StillTrueCard } from "./StillTrueCard";

const fact = (key: string, due: boolean): Fact => ({
  key,
  label: `Label ${key}`,
  where: "env",
  where_detail: "",
  settings: [],
  dependents: ["weather"],
  review_interval_days: 365,
  last_confirmed_at: null,
  due_at: null,
  due,
  values: ["home_lat: 55.68"],
});

const ledger = (...facts: Fact[]): Facts => ({ facts, due_count: facts.filter((f) => f.due).length });

describe("StillTrueCard", () => {
  it("shows nothing when nothing is due", () => {
    const { container } = render(<StillTrueCard facts={ledger(fact("a", false))} onConfirm={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("shows only the first due fact, never more than one card", () => {
    render(<StillTrueCard facts={ledger(fact("a", true), fact("b", true))} onConfirm={vi.fn()} />);
    expect(screen.getAllByRole("region")).toHaveLength(1);
    expect(screen.getByText(/Label a/)).toBeInTheDocument();
    expect(screen.queryByText(/Label b/)).toBeNull();
  });

  it("shows the value the hub believes so it can be checked", () => {
    render(<StillTrueCard facts={ledger(fact("a", true))} onConfirm={vi.fn()} />);
    expect(screen.getByText("home_lat: 55.68")).toBeInTheDocument();
  });

  it("Yes confirms and the card disappears", async () => {
    const onConfirm = vi.fn(async () => {});
    render(<StillTrueCard facts={ledger(fact("a", true))} onConfirm={onConfirm} />);
    await userEvent.click(screen.getByRole("button", { name: "Yes" }));
    expect(onConfirm).toHaveBeenCalledWith("a");
    expect(screen.queryByRole("region")).toBeNull();
  });

  it("No links to the admin entry", () => {
    render(<StillTrueCard facts={ledger(fact("a", true))} onConfirm={vi.fn()} />);
    expect(screen.getByRole("link", { name: "No" })).toHaveAttribute("href", "#/admin");
  });

  it("keeps the card and says so when the confirm fails", async () => {
    const onConfirm = vi.fn(async () => {
      throw new Error("x");
    });
    render(<StillTrueCard facts={ledger(fact("a", true))} onConfirm={onConfirm} />);
    await userEvent.click(screen.getByRole("button", { name: "Yes" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getByRole("region")).toBeInTheDocument();
  });
});
