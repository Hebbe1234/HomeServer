import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { SkyTonight } from "../api/sky";
import { SkyNote } from "./SkyNote";

const SKY: SkyTonight = {
  kind: "aurora",
  window_start: "2026-11-30T21:00:00",
  window_end: "2026-11-30T23:30:00",
  max_kp: 6,
  cloud_pct: 10,
  moon_phase: "waning",
  moon_illumination: 0.3,
  moon_set: "2026-11-30T20:40:00",
  free: true,
};

describe("SkyNote", () => {
  it("shows one calm line", () => {
    render(<SkyNote sky={SKY} />);
    expect(
      screen.getByText(
        "Aurora chance tonight 21:00-23:30, clear skies, moon sets 20:40, you are free",
      ),
    ).toBeInTheDocument();
  });

  it("says when the calendar is busy and omits a missing moon set", () => {
    render(
      <SkyNote sky={{ ...SKY, kind: "stars", moon_set: null, free: false }} />,
    );
    expect(
      screen.getByText(
        "Clear stars tonight 21:00-23:30, clear skies, calendar busy",
      ),
    ).toBeInTheDocument();
  });

  it("renders nothing without an answer", () => {
    const { container } = render(<SkyNote sky={null} />);
    expect(container).toBeEmptyDOMElement();
  });
});
