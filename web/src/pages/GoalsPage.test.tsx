import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { GoalProgress, GoalStatus } from "../api/goals";
import GoalsPage, { GoalRow, goalsBadgeCount } from "./GoalsPage";

function goal(extra: Partial<GoalProgress> = {}): GoalProgress {
  return {
    id: 1,
    name: "Read",
    metric: "manual",
    unit: "books",
    period_start: "2026-01-01",
    period_end: "2026-12-31",
    target: 30,
    progress: 12,
    fraction: 0.4,
    expected_fraction: 0.75,
    projected_total: 14.4,
    days_left: 36,
    status: "behind",
    stale: false,
    ...extra,
  };
}

function serve(body: unknown, ok = true) {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok, status: ok ? 200 : 500, json: async () => body }));
}

beforeEach(() => vi.stubGlobal("fetch", vi.fn()));
afterEach(() => vi.unstubAllGlobals());

describe("GoalRow", () => {
  const words: [GoalStatus, string][] = [
    ["ahead", "ahead"],
    ["on_pace", "on pace"],
    ["behind", "behind"],
    ["done", "done"],
  ];
  it.each(words)("shows the %s status word", (status, word) => {
    render(
      <ul>
        <GoalRow goal={goal({ status })} />
      </ul>,
    );
    expect(screen.getByText(word)).toBeInTheDocument();
    expect(screen.getByText("12 of 30 books")).toBeInTheDocument();
  });

  it("sizes the bar and places the pace tick", () => {
    render(
      <ul>
        <GoalRow goal={goal()} />
      </ul>,
    );
    expect(screen.getByTestId("goal-fill")).toHaveStyle({ width: "40%" });
    expect(screen.getByTestId("goal-tick")).toHaveStyle({ left: "75%" });
    expect(screen.getByText("on course for 14.4 books")).toBeInTheDocument();
  });

  it("caps the bar at full and drops the projection when done", () => {
    render(
      <ul>
        <GoalRow goal={goal({ status: "done", fraction: 1.2, progress: 36 })} />
      </ul>,
    );
    expect(screen.getByTestId("goal-fill")).toHaveStyle({ width: "100%" });
    expect(screen.queryByText(/on course for/)).toBeNull();
  });
});

describe("GoalsPage", () => {
  it("lists the goals and counts the behind ones for the badge", async () => {
    serve([goal(), goal({ id: 2, name: "Run", status: "ahead" })]);
    render(<GoalsPage />);
    expect(await screen.findByText("Run")).toBeInTheDocument();
    expect(screen.getByText("Read")).toBeInTheDocument();
    expect(goalsBadgeCount()).toBe(1);
  });

  it("has no badge count when nothing is behind", async () => {
    serve([goal({ status: "on_pace" })]);
    render(<GoalsPage />);
    await screen.findByText("Read");
    expect(goalsBadgeCount()).toBeNull();
  });

  it("shows the empty state", async () => {
    serve([]);
    render(<GoalsPage />);
    expect(await screen.findByText("No goals yet. Ask Claude to add one.")).toBeInTheDocument();
  });

  it("shows the stale banner", async () => {
    serve([goal({ stale: true })]);
    render(<GoalsPage />);
    expect(await screen.findByRole("status")).toHaveTextContent(/out of date/);
  });

  it("shows the error state when the hub fails", async () => {
    serve({}, false);
    render(<GoalsPage />);
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent(/Could not reach Goals/));
  });
});
