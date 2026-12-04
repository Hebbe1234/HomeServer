import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Light } from "../api/light";
import { LightNote } from "./LightNote";

const TEXT = "Best light: 11:40-12:20, 35% cloud, 40 free minutes";
const base: Light = {
  status: "slot",
  daylight_hours: 7.2,
  text: TEXT,
  starts_at: "2026-12-01T10:40:00Z",
  ends_at: "2026-12-01T11:20:00Z",
  cloud_pct: 35,
  free_minutes: 40,
};

describe("LightNote", () => {
  it("shows the best slot on a short day", () => {
    render(<LightNote light={base} />);
    expect(screen.getByText(TEXT)).toBeInTheDocument();
  });

  it("is hidden on a long-daylight day", () => {
    const light: Light = { ...base, status: "long_daylight", text: null, starts_at: null, ends_at: null, cloud_pct: null, free_minutes: null };
    const { container } = render(<LightNote light={light} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("is hidden when no free daylight slot exists", () => {
    const light: Light = { ...base, status: "no_slot", text: "No free daylight today", starts_at: null, ends_at: null, cloud_pct: null, free_minutes: null };
    const { container } = render(<LightNote light={light} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("is hidden without an answer", () => {
    const { container } = render(<LightNote light={null} />);
    expect(container).toBeEmptyDOMElement();
  });
});
