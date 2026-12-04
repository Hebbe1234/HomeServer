import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { WeekMargin } from "../api/weekMargin";
import { WeekMarginCard, hours, weekMarginDue } from "./WeekMarginCard";

// Local time: 2026-12-06 is a Sunday, 12-03 a Thursday, 12-07 a Monday.
const SUNDAY_EVENING = new Date(2026, 11, 6, 19, 0);
const SUNDAY_MORNING = new Date(2026, 11, 6, 9, 0);
const THURSDAY = new Date(2026, 11, 3, 8, 0);
const MONDAY = new Date(2026, 11, 7, 19, 0);

const normal: WeekMargin = {
  days: ["2026-12-06", "2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11", "2026-12-12"].map(
    (day, i) => ({ day, free_minutes: 120 + i * 30, busy_minutes: 720 - i * 30 }),
  ),
  total_minutes: 1500,
  baseline_minutes: 1260,
  history_weeks: 8,
  squeezed: false,
  overloaded_day: "2026-12-06",
  blockers: [],
  candidates: [],
};
const squeezed: WeekMargin = {
  ...normal,
  total_minutes: 540,
  squeezed: true,
  overloaded_day: "2026-12-08",
  blockers: [{ title: "Workshop", minutes: 240, day: "2026-12-08" }],
  candidates: [{ kind: "task", title: "Sort photos", reason: "postponed 4 times", day: null }],
};

describe("weekMarginDue", () => {
  it("is true on Thursday and from Sunday 18:00 only", () => {
    expect(weekMarginDue(THURSDAY)).toBe(true);
    expect(weekMarginDue(SUNDAY_EVENING)).toBe(true);
    expect(weekMarginDue(SUNDAY_MORNING)).toBe(false);
    expect(weekMarginDue(MONDAY)).toBe(false);
  });
});

describe("hours", () => {
  it("shows at most one decimal", () => {
    expect(hours(90)).toBe("1.5 h");
    expect(hours(180)).toBe("3 h");
  });
});

describe("WeekMarginCard", () => {
  it("shows the total against a normal week and one number per day on Sunday evening", () => {
    render(<WeekMarginCard margin={normal} now={SUNDAY_EVENING} />);
    expect(screen.getByText("Week ahead: 25 h free, a normal week has 21 h")).toBeInTheDocument();
    expect(screen.getAllByRole("listitem")).toHaveLength(7);
    expect(screen.queryByText(/Eating it/)).toBeNull();
  });

  it("names blockers and candidates when squeezed, on Thursday", () => {
    render(<WeekMarginCard margin={squeezed} now={THURSDAY} />);
    expect(screen.getByText("Tight week: 9 h free, a normal week has 21 h")).toBeInTheDocument();
    expect(screen.getByText("Eating it: Workshop (Tue, 4 h)")).toBeInTheDocument();
    expect(screen.getByText("Could drop or move: Sort photos")).toBeInTheDocument();
  });

  it("is hidden on other days, without data and without a verdict", () => {
    expect(render(<WeekMarginCard margin={normal} now={MONDAY} />).container).toBeEmptyDOMElement();
    expect(render(<WeekMarginCard margin={normal} now={SUNDAY_MORNING} />).container).toBeEmptyDOMElement();
    expect(render(<WeekMarginCard margin={null} now={THURSDAY} />).container).toBeEmptyDOMElement();
    const none = { ...normal, squeezed: null, baseline_minutes: null };
    expect(render(<WeekMarginCard margin={none} now={THURSDAY} />).container).toBeEmptyDOMElement();
  });
});
