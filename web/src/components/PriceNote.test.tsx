import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Prices } from "../api/prices";
import { PriceNote } from "./PriceNote";

const NOW = new Date("2026-11-23T18:00:00Z");

function prices(extra: Partial<Prices> = {}): Prices {
  return {
    hours: [{ start: "2026-11-23T19:00:00+01:00", dkk_per_kwh: 1.2349 }],
    current: { start: "2026-11-23T19:00:00+01:00", dkk_per_kwh: 1.2349 },
    window_hours: 3,
    cheapest_window: {
      start: "2026-11-23T02:00:00+01:00",
      end: "2026-11-23T05:00:00+01:00",
      average_dkk_per_kwh: 0.4,
    },
    as_of: "2026-11-23T17:50:00Z",
    stale: false,
    ...extra,
  };
}

describe("PriceNote", () => {
  it("shows the current price in øre and the cheapest window", () => {
    render(<PriceNote prices={prices()} isToday now={NOW} />);
    expect(screen.getByText("123")).toBeInTheDocument();
    expect(screen.getByText("øre/kWh")).toBeInTheDocument();
    expect(screen.getByText("Cheapest 3 h: 02:00-05:00")).toBeInTheDocument();
    expect(screen.queryByText(/old/)).toBeNull();
  });

  it("draws the chart of the last 48 hours under the current price", () => {
    const { container } = render(<PriceNote prices={prices()} isToday now={NOW} />);
    expect(container.querySelectorAll(".pc-bar")).toHaveLength(1);
  });

  it("marks stale data with its age and keeps showing it", () => {
    render(
      <PriceNote prices={prices({ stale: true, as_of: "2026-11-23T15:30:00Z" })} isToday now={NOW} />,
    );
    expect(screen.getByText("Prices: 2 h old")).toBeInTheDocument();
    expect(screen.getByText("123")).toBeInTheDocument();
  });

  it("still shows the window when no hour is current", () => {
    render(<PriceNote prices={prices({ current: null })} isToday now={NOW} />);
    expect(screen.getByText("Cheapest 3 h: 02:00-05:00")).toBeInTheDocument();
    expect(screen.queryByText("øre/kWh")).toBeNull();
  });

  it("is hidden without data", () => {
    const { container } = render(<PriceNote prices={null} isToday now={NOW} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("is hidden when there is nothing to show", () => {
    const { container } = render(
      <PriceNote prices={prices({ current: null, cheapest_window: null })} isToday now={NOW} />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("is hidden on another day", () => {
    const { container } = render(<PriceNote prices={prices()} isToday={false} now={NOW} />);
    expect(container).toBeEmptyDOMElement();
  });
});
