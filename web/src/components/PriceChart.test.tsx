import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { PriceHour, PriceWindow } from "../api/prices";
import { PriceChart } from "./PriceChart";

function hour(i: number, dkk: number): PriceHour {
  const d = new Date(Date.UTC(2026, 10, 22, 0, 0) + i * 3_600_000);
  // The hub writes home-zone (+01:00) timestamps; the chart reads clock time off the string.
  const local = new Date(d.getTime() + 3_600_000).toISOString().slice(0, 19);
  return { start: `${local}+01:00`, dkk_per_kwh: dkk };
}

const HOURS = Array.from({ length: 48 }, (_, i) => hour(i, 1 + (i % 24) / 10));
const at = (i: number): PriceHour => HOURS[i] as PriceHour;
const WINDOW: PriceWindow = {
  start: at(2).start,
  end: at(5).start,
  average_dkk_per_kwh: 1.2,
};

describe("PriceChart", () => {
  it("draws one bar per hour", () => {
    const { container } = render(
      <PriceChart hours={HOURS} current={at(30)} window={WINDOW} />,
    );
    expect(container.querySelectorAll(".pc-bar")).toHaveLength(48);
  });

  it("marks the cheapest window's hours and the current hour", () => {
    const { container } = render(
      <PriceChart hours={HOURS} current={at(30)} window={WINDOW} />,
    );
    const bars = [...container.querySelectorAll(".pc-bar")];
    const cheap = bars.flatMap((b, i) => (b.classList.contains("pc-cheap") ? [i] : []));
    expect(cheap).toEqual([2, 3, 4]);
    const now = bars.flatMap((b, i) => (b.classList.contains("pc-now") ? [i] : []));
    expect(now).toEqual([30]);
  });

  it("scales bar heights to the most expensive hour", () => {
    const { container } = render(<PriceChart hours={HOURS} current={null} window={null} />);
    const heights = [...container.querySelectorAll(".pc-bar")].map((b) =>
      parseFloat(b.getAttribute("height") ?? "NaN"),
    );
    expect(Math.max(...heights)).toBeCloseTo(100);
    expect(Math.min(...heights)).toBeGreaterThan(0);
  });

  it("draws pixel-snapped SVG bars so every ordinary bar renders the same grey", () => {
    const { container } = render(<PriceChart hours={HOURS} current={at(30)} window={WINDOW} />);
    const svg = container.querySelector("svg");
    expect(svg?.getAttribute("shape-rendering")).toBe("crispEdges");
    const plain = [...container.querySelectorAll(".pc-bar:not(.pc-cheap):not(.pc-now)")];
    expect(plain.every((b) => b.tagName.toLowerCase() === "rect")).toBe(true);
    // Equal slots and no overlap: bar i starts at i * slot.
    const xs = [...container.querySelectorAll(".pc-bar")].map((b) => parseFloat(b.getAttribute("x") ?? "NaN"));
    expect(xs.every((x, i) => i === 0 || x > (xs[i - 1] as number))).toBe(true);
  });

  it("describes itself for screen readers and labels each midnight", () => {
    render(<PriceChart hours={HOURS} current={at(30)} window={WINDOW} />);
    expect(screen.getByRole("img", { name: /48 hours.*cheapest 3 h 03:00-06:00/i })).toBeInTheDocument();
    expect(screen.getAllByText("Sun")).toHaveLength(1);
  });

  it("right-aligns a weekday label that sits in the last few bars", () => {
    const { container } = render(<PriceChart hours={HOURS.slice(0, 24)} current={null} window={null} />);
    const labels = [...container.querySelectorAll(".pc-day")];
    expect(labels.map((l) => l.classList.contains("pc-day-end"))).toEqual([false, true]);
  });

  it("renders nothing without hours", () => {
    const { container } = render(<PriceChart hours={[]} current={null} window={null} />);
    expect(container).toBeEmptyDOMElement();
  });
});
