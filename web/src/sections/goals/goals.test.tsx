import { screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { GoalProgress, GoalStatus } from "../../api/goals";
import { PageData } from "../PageData";
import { SectionHost } from "../SectionHost";
import { fakeHub, json, renderWith, settle } from "../testHub";
import type { View } from "../types";
import { goalsBadgeCount } from "./badge";
import { goalsCatalog } from "./catalog";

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

afterEach(() => vi.unstubAllGlobals());

async function show(view: View, answer: () => Response, always = false, guest = false) {
  fakeHub({
    "/goals/progress": answer,
    "/guest-mode": () => json({ active: guest, reason: guest ? "manual" : null, until: null }),
  });
  const result = await renderWith(
    goalsCatalog,
    <PageData needsToday={false}>
      <SectionHost meta={goalsCatalog[0]!} view={view} always={always} />
    </PageData>,
  );
  await settle();
  return result;
}

describe("a goal", async () => {
  const words: [GoalStatus, string][] = [
    ["ahead", "ahead"],
    ["on_pace", "on pace"],
    ["behind", "behind"],
    ["done", "done"],
  ];
  it.each(words)("shows the %s status word", async (status, word) => {
    await show("full", () => json([goal({ status })]));
    await screen.findByText("Read");
    expect(screen.getByText(word)).toBeInTheDocument();
    expect(screen.getByText("12 of 30 books")).toBeInTheDocument();
  });

  it("sizes the bar and places the pace tick", async () => {
    await show("full", () => json([goal()]));
    await screen.findByText("Read");
    expect(screen.getByTestId("goal-fill")).toHaveStyle({ width: "40%" });
    expect(screen.getByTestId("goal-tick")).toHaveStyle({ left: "75%" });
    expect(screen.getByText("on course for 14.4 books")).toBeInTheDocument();
  });

  it("caps the bar at full and drops the projection when done", async () => {
    await show("full", () => json([goal({ status: "done", fraction: 1.2, progress: 36 })]));
    await screen.findByText("Read");
    expect(screen.getByTestId("goal-fill")).toHaveStyle({ width: "100%" });
    expect(screen.queryByText(/on course for/)).toBeNull();
  });
});

describe("the goals section", () => {
  it("lists the goals and counts the behind ones for the badge", async () => {
    await show("full", () => json([goal(), goal({ id: 2, name: "Run", status: "ahead" })]));
    expect(await screen.findByText("Run")).toBeInTheDocument();
    expect(screen.getByText("Read")).toBeInTheDocument();
    expect(goalsBadgeCount()).toBe(1);
  });

  it("has no badge count when nothing is behind", async () => {
    await show("medium", () => json([goal({ status: "on_pace" })]));
    await screen.findByText("Read");
    expect(goalsBadgeCount()).toBeNull();
  });

  it("says in the mini view how many goals are behind and which", async () => {
    await show("mini", () => json([goal({ name: "Read the whole shelf of unread classics this year" }), goal({ id: 2, name: "Run", status: "ahead" })]));
    expect(await screen.findByText("2 goals, 1 behind")).toBeInTheDocument();
    expect(screen.getByText("Behind: Read the whole shelf of unread classics this year")).toBeInTheDocument();
  });

  it("says when the goals were last fetched", async () => {
    await show("full", () => json([goal()]));
    expect(await screen.findByText("Updated under a minute ago")).toBeInTheDocument();
  });

  it("draws nothing without goals", async () => {
    await show("full", () => json([]));
    expect(document.body.textContent).toBe("");
  });

  it("shows the stale banner", async () => {
    await show("full", () => json([goal({ stale: true })]));
    expect(await screen.findByRole("status")).toHaveTextContent(/out of date/);
  });

  it("draws nothing when the hub fails", async () => {
    await show("full", () => json({}, 500));
    expect(document.body.textContent).toBe("");
  });

  it("is private: a guest sees nothing", async () => {
    const view = await show("full", () => json([goal()]), true, true);
    expect(view.container.textContent).toBe("");
    expect(screen.queryByText("Read")).toBeNull();
  });
});
