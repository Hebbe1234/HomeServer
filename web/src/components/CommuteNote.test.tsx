import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Commute, CommuteDirection } from "../api/commute";
import { CommuteNote, isRushHours } from "./CommuteNote";

// Tuesday 07:30 local (the test runner's zone) and the same day at noon / Saturday.
const MORNING = new Date(2026, 10, 24, 7, 30);
const NOON = new Date(2026, 10, 24, 12, 30);
const SATURDAY = new Date(2026, 10, 28, 8, 0);

function direction(extra: Partial<CommuteDirection> = {}): CommuteDirection {
  return {
    direction: "home_to_work",
    latest: { observed_at: new Date(2026, 10, 24, 7, 25).toISOString(), travel_seconds: 1080, delay_seconds: 120 },
    typical_now: 900,
    delta_seconds: 180,
    age_minutes: 5,
    live: true,
    verdict: "normal",
    next_typical: {
      starts_at: new Date(2026, 10, 25, 6, 30).toISOString(),
      median_travel_seconds: 780,
      worst_slot_start: "08:00",
      worst_slot_travel_seconds: 1000,
      samples: 12,
    },
    ...extra,
  };
}

function commute(d: CommuteDirection): Commute {
  return { directions: [d], as_of: d.latest.observed_at, stale: false };
}

describe("isRushHours", () => {
  it("covers weekday mornings and afternoons only", () => {
    expect(isRushHours(new Date(2026, 10, 24, 5, 59))).toBe(false);
    expect(isRushHours(new Date(2026, 10, 24, 6, 0))).toBe(true);
    expect(isRushHours(new Date(2026, 10, 24, 8, 59))).toBe(true);
    expect(isRushHours(new Date(2026, 10, 24, 9, 0))).toBe(false);
    expect(isRushHours(new Date(2026, 10, 24, 14, 29))).toBe(false);
    expect(isRushHours(new Date(2026, 10, 24, 14, 30))).toBe(true);
    expect(isRushHours(new Date(2026, 10, 24, 18, 0))).toBe(false);
    expect(isRushHours(SATURDAY)).toBe(false);
  });
});

describe("CommuteNote in the rush hours", () => {
  it("normal: time and leave now", () => {
    render(<CommuteNote commute={commute(direction())} now={MORNING} />);
    expect(screen.getByText("18")).toBeInTheDocument();
    expect(screen.getByText("To work")).toBeInTheDocument();
    expect(screen.getByText("normal · leave now")).toBeInTheDocument();
  });

  it("lighter: light traffic", () => {
    render(<CommuteNote commute={commute(direction({ verdict: "lighter", delta_seconds: -240 }))} now={MORNING} />);
    expect(screen.getByText("light traffic · leave now")).toBeInTheDocument();
  });

  it("slower: shows the extra minutes", () => {
    render(<CommuteNote commute={commute(direction({ verdict: "slower", delta_seconds: 360 }))} now={MORNING} />);
    expect(screen.getByText("+6 min · looks worse than usual")).toBeInTheDocument();
  });

  it("much slower: leave earlier", () => {
    render(<CommuteNote commute={commute(direction({ verdict: "much_slower", delta_seconds: 720 }))} now={MORNING} />);
    expect(screen.getByText("+12 min · leave a bit earlier")).toBeInTheDocument();
  });

  it("slow with a cause: the cause follows the extra minutes", () => {
    const d = direction({ verdict: "slower", delta_seconds: 540, cause: "ice hockey at Gigantium 19:30", minutes_lost: 9 });
    render(<CommuteNote commute={commute(d)} now={MORNING} />);
    expect(screen.getByText("ice hockey at Gigantium 19:30")).toHaveClass("commute-cause");
    expect(screen.queryByText(/^no known cause/)).toBeNull();
  });

  it("slow without a cause: shows no known cause quietly", () => {
    const d = direction({ verdict: "much_slower", delta_seconds: 720, cause: "no known cause", minutes_lost: 12 });
    render(<CommuteNote commute={commute(d)} now={MORNING} />);
    expect(screen.getByText("no known cause")).toHaveClass("commute-cause", "commute-cause-none");
  });

  it("normal drive: no cause line", () => {
    const { container } = render(<CommuteNote commute={commute(direction({ cause: null }))} now={MORNING} />);
    expect(container.querySelector(".commute-cause")).toBeNull();
  });

  it("learning: plain time, never a comparison", () => {
    render(<CommuteNote commute={commute(direction({ verdict: "learning", delta_seconds: null }))} now={MORNING} />);
    expect(screen.getByText("learning typical times")).toBeInTheDocument();
    expect(screen.queryByText(/worse|light|normal/)).toBeNull();
  });

  it("does not show the typical line while live", () => {
    render(<CommuteNote commute={commute(direction())} now={MORNING} />);
    expect(screen.queryByText(/usually/)).toBeNull();
  });
});

describe("CommuteNote outside the rush hours or when not live", () => {
  it("shows the last drive with its age, greyed, and the next typical one", () => {
    const old = direction({ live: false, verdict: null, age_minutes: 90, latest: { observed_at: new Date(2026, 10, 24, 6, 0).toISOString(), travel_seconds: 1080, delay_seconds: 0 } });
    const { container } = render(<CommuteNote commute={commute(old)} now={MORNING} />);
    expect(container.querySelector(".commute-old")).not.toBeNull();
    expect(screen.getByText("1 h ago")).toBeInTheDocument();
    expect(screen.getByText("Tomorrow morning usually 13 min, worst around 08:00")).toBeInTheDocument();
    expect(screen.queryByText(/leave/)).toBeNull();
  });

  it("at noon shows the afternoon direction, with a live-but-idle time and the next typical", () => {
    const home = direction({ direction: "work_to_home", next_typical: { starts_at: new Date(2026, 10, 24, 15, 0).toISOString(), median_travel_seconds: 1500, worst_slot_start: "16:30", worst_slot_travel_seconds: 1800, samples: 9 } });
    render(<CommuteNote commute={{ directions: [direction(), home], as_of: "", stale: false }} now={NOON} />);
    expect(screen.getByText("Home")).toBeInTheDocument();
    expect(screen.getByText("Today afternoon usually 25 min, worst around 16:30")).toBeInTheDocument();
    expect(screen.queryByText(/leave/)).toBeNull();
  });

  it("is hidden without data", () => {
    const { container } = render(<CommuteNote commute={null} now={MORNING} />);
    expect(container).toBeEmptyDOMElement();
  });
});
