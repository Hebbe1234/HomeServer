import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import type { Reentry } from "../api/reentry";
import { ReentryCard } from "./ReentryCard";

beforeEach(() => localStorage.clear());

const WINDOW = { start: "2026-12-01T00:00:00+01:00", end: "2026-12-08T00:00:00+01:00", source: "calendar", title: "Ferie" };
const BASE: Reentry = { state: "none", window: null, day_one: false, before: null, back: null };

const BEFORE: Reentry = {
  ...BASE,
  state: "before",
  window: WINDOW,
  before: {
    loans: [{ kind: "loan", title: "Dune", day: "2026-12-03", reason: null }],
    birthdays: [{ kind: "birthday", title: "Anna", day: "2026-12-05", reason: null }],
    tasks: [],
    weather: { temperature_c: 4.4, weather_code: 3 },
  },
};

const BACK: Reentry = {
  ...BASE,
  state: "back",
  window: WINDOW,
  day_one: true,
  back: {
    lines: [{ kind: "loan", title: "Dune", day: "2026-12-03", reason: "overdue" }],
    hidden_overdue: 2,
    show_all: [
      { kind: "loan", title: "Dune", day: "2026-12-03", reason: "overdue" },
      { kind: "task", title: "Pay bill", day: "2026-12-02", reason: "overdue" },
      { kind: "task", title: "Call bank", day: "2026-12-04", reason: "overdue" },
    ],
  },
};

describe("ReentryCard", () => {
  it("is hidden without data and for none and away", () => {
    const { container, rerender } = render(<ReentryCard reentry={null} />);
    expect(container).toBeEmptyDOMElement();
    rerender(<ReentryCard reentry={BASE} />);
    expect(container).toBeEmptyDOMElement();
    rerender(<ReentryCard reentry={{ ...BEFORE, state: "away" }} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("shows the before-you-go list", () => {
    render(<ReentryCard reentry={BEFORE} />);
    expect(screen.getByRole("heading", { name: "Before you go" })).toBeVisible();
    expect(screen.getByText(/Dune/)).toBeVisible();
    expect(screen.getByText(/Anna/)).toBeVisible();
    expect(screen.getByText(/4 °C/)).toBeVisible();
    expect(screen.queryByText("Tasks")).toBeNull();
  });

  it("shows welcome back with the capped list and hides overdue behind a toggle", async () => {
    render(<ReentryCard reentry={BACK} />);
    expect(screen.getByRole("heading", { name: "Welcome back" })).toBeVisible();
    expect(screen.getByText(/Dune/)).toBeVisible();
    expect(screen.queryByText(/Pay bill/)).toBeNull();
    const toggle = screen.getByRole("button", { name: "Show all overdue (2)" });
    await userEvent.click(toggle);
    expect(screen.getByText(/Pay bill/)).toBeVisible();
    expect(screen.getByText(/Call bank/)).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "Show fewer" }));
    expect(screen.queryByText(/Pay bill/)).toBeNull();
  });

  it("has no toggle when nothing is hidden", () => {
    render(<ReentryCard reentry={{ ...BACK, back: { ...BACK.back!, hidden_overdue: 0 } }} />);
    expect(screen.queryByRole("button", { name: /overdue/ })).toBeNull();
  });

  it("dismissal sticks across a remount for the same window", async () => {
    const { unmount, container } = render(<ReentryCard reentry={BACK} />);
    await userEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(container).toBeEmptyDOMElement();
    unmount();
    const again = render(<ReentryCard reentry={BACK} />);
    expect(again.container).toBeEmptyDOMElement();
  });

  it("a dismissed window does not hide the next trip or the other card", async () => {
    const { unmount } = render(<ReentryCard reentry={BEFORE} />);
    await userEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    unmount();
    render(<ReentryCard reentry={BACK} />);
    expect(screen.getByRole("heading", { name: "Welcome back" })).toBeVisible();
  });
});
