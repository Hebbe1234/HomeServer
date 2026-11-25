import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Garmin } from "../api/garmin";
import { GarminNote } from "./GarminNote";

const NOW = new Date("2026-11-25T12:00:00");

function garmin(extra: Partial<Garmin> = {}): Garmin {
  return {
    activities: [
      { id: 2, name: "Zwift", type: "virtual_ride", started_at: "2026-11-25T07:00:00", distance_m: 42300, duration_s: 3900 },
      { id: 1, name: "Walk", type: "nordic_walking", started_at: "2026-11-24T17:00:00", distance_m: 5000, duration_s: 3600 },
    ],
    sleep: [{ day: "2026-11-25", sleep_hours: 7.25 }],
    as_of: "2026-11-25T11:50:00Z",
    stale: false,
    ...extra,
  };
}

describe("GarminNote", () => {
  it("lists activities with day, type, distance and h:mm", () => {
    render(<GarminNote garmin={garmin()} now={NOW} />);
    const rows = screen.getAllByRole("listitem");
    expect(rows[0]).toHaveTextContent("Today Virtual ride 42.3 km · 1:05");
    expect(rows[1]).toHaveTextContent("Yesterday Nordic walking 5.0 km · 1:00");
  });

  it("shows last night's sleep", () => {
    render(<GarminNote garmin={garmin()} now={NOW} />);
    expect(screen.getByText(/Sleep/)).toHaveTextContent("Sleep 7.3 h");
  });

  it("shows only sleep when there are no activities", () => {
    render(<GarminNote garmin={garmin({ activities: [] })} now={NOW} />);
    expect(screen.getByText("No activities")).toBeInTheDocument();
    expect(screen.getByText(/Sleep/)).toHaveTextContent("7.3 h");
  });

  it("shows a dash when there is no sleep value", () => {
    render(<GarminNote garmin={garmin({ sleep: [{ day: "2026-11-25", sleep_hours: null }] })} now={NOW} />);
    expect(screen.getByText(/Sleep/)).toHaveTextContent("Sleep –");
    render(<GarminNote garmin={garmin({ sleep: [] })} now={NOW} />);
    expect(screen.getAllByText(/Sleep –/)).toHaveLength(2);
  });

  it("ignores activities older than yesterday", () => {
    render(
      <GarminNote
        garmin={garmin({ activities: [{ id: 3, name: "Old", type: "running", started_at: "2026-11-20T07:00:00", distance_m: 1000, duration_s: 60 }] })}
        now={NOW}
      />,
    );
    expect(screen.getByText("No activities")).toBeInTheDocument();
  });

  it("is greyed with a message when stale", () => {
    render(<GarminNote garmin={garmin({ stale: true })} now={NOW} />);
    expect(screen.getByText("Garmin: no fresh data")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Garmin" })).toHaveClass("garmin-stale");
  });

  it("renders nothing when the source has no data at all", () => {
    const { container } = render(<GarminNote garmin={garmin({ activities: [], sleep: [], as_of: null, stale: true })} now={NOW} />);
    expect(container).toBeEmptyDOMElement();
  });
});
