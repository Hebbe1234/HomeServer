import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Fuel } from "../api/fuel";
import { FuelNote } from "./FuelNote";

const NOW = new Date("2026-11-24T12:00:00Z");

function fuel(extra: Partial<Fuel> = {}): Fuel {
  return {
    days: [
      { day: "2026-11-22", dkk_per_liter: 15.69 },
      { day: "2026-11-23", dkk_per_liter: 15.79 },
      { day: "2026-11-24", dkk_per_liter: 15.99 },
    ],
    current: { day: "2026-11-24", dkk_per_liter: 15.99 },
    label: "Ny Kærvej, Aalborg",
    as_of: "2026-11-24T11:50:00Z",
    stale: false,
    ...extra,
  };
}

describe("FuelNote", () => {
  it("shows today's price, the product and the station", () => {
    render(<FuelNote fuel={fuel()} now={NOW} />);
    expect(screen.getByText("15.99")).toBeInTheDocument();
    expect(screen.getByText("kr/l")).toBeInTheDocument();
    expect(screen.getByText("Blyfri 95 · Ny Kærvej, Aalborg")).toBeInTheDocument();
  });

  it("draws 14 day slots, the stored days filled and today's marked, so the chart fills up over time", () => {
    const { container } = render(<FuelNote fuel={fuel()} now={NOW} />);
    const slots = [...container.querySelectorAll(".pc-bar")];
    expect(slots).toHaveLength(14);
    expect(container.querySelectorAll(".pc-bar.fc-empty")).toHaveLength(11);
    expect(slots[13]?.classList.contains("pc-now")).toBe(true);
  });

  it("scales the bars between the cheapest and the dearest day", () => {
    const { container } = render(<FuelNote fuel={fuel()} now={NOW} />);
    const filled = [...container.querySelectorAll<HTMLElement>(".pc-bar:not(.fc-empty)")].map((b) =>
      parseFloat(b.style.height),
    );
    expect(filled[2]).toBeCloseTo(100);
    expect(filled[0]).toBeGreaterThan(0);
    expect(filled[0]).toBeLessThan(filled[1] ?? 0);
    expect(screen.getByText("15.69-15.99 kr/l")).toBeInTheDocument();
  });

  it("copes with a single day of history", () => {
    const one = fuel({ days: [{ day: "2026-11-24", dkk_per_liter: 15.99 }] });
    const { container } = render(<FuelNote fuel={one} now={NOW} />);
    expect(container.querySelectorAll(".pc-bar:not(.fc-empty)")).toHaveLength(1);
  });

  it("marks stale data with its age", () => {
    render(<FuelNote fuel={fuel({ stale: true, as_of: "2026-11-22T12:00:00Z" })} now={NOW} />);
    expect(screen.getByText("Petrol: 2 days old")).toBeInTheDocument();
  });

  it("is hidden without data", () => {
    const { container } = render(<FuelNote fuel={null} now={NOW} />);
    expect(container).toBeEmptyDOMElement();
  });
});
