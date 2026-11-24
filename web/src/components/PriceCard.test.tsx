import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Fuel } from "../api/fuel";
import type { Prices } from "../api/prices";
import { PriceCard } from "./PriceCard";

const NOW = new Date("2026-11-24T12:00:00Z");

const PRICES: Prices = {
  hours: [{ start: "2026-11-24T12:00:00+01:00", dkk_per_kwh: 1.2 }],
  current: { start: "2026-11-24T12:00:00+01:00", dkk_per_kwh: 1.2 },
  window_hours: 3,
  cheapest_window: null,
  as_of: "2026-11-24T11:50:00Z",
  stale: false,
};

const FUEL: Fuel = {
  days: [{ day: "2026-11-24", dkk_per_liter: 15.79 }],
  current: { day: "2026-11-24", dkk_per_liter: 15.79 },
  label: "Ny Kærvej, Aalborg",
  as_of: "2026-11-24T11:50:00Z",
  stale: false,
};

afterEach(() => vi.restoreAllMocks());

describe("PriceCard", () => {
  it("puts electricity and petrol side by side as two slides", () => {
    render(<PriceCard prices={PRICES} fuel={FUEL} now={NOW} />);
    expect(screen.getByRole("region", { name: "Electricity price" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Petrol price" })).toBeInTheDocument();
    expect(screen.getAllByRole("tab")).toHaveLength(2);
  });

  it("shows petrol first and electricity second", () => {
    render(<PriceCard prices={PRICES} fuel={FUEL} now={NOW} />);
    expect(screen.getAllByRole("tab").map((tab) => tab.getAttribute("aria-label"))).toEqual(["Petrol", "Electricity"]);
    expect(screen.getByRole("tab", { name: "Petrol" })).toHaveAttribute("aria-selected", "true");
  });

  it("scrolls to a slide when its dot is pressed", () => {
    render(<PriceCard prices={PRICES} fuel={FUEL} now={NOW} />);
    const track = screen.getByTestId("price-track");
    const scrollTo = vi.fn();
    track.scrollTo = scrollTo;
    Object.defineProperty(track, "clientWidth", { value: 300, configurable: true });

    fireEvent.click(screen.getByRole("tab", { name: "Electricity" }));

    expect(scrollTo).toHaveBeenCalledWith(expect.objectContaining({ left: 300 }));
  });

  it("marks the dot of the slide that is in view", () => {
    render(<PriceCard prices={PRICES} fuel={FUEL} now={NOW} />);
    const track = screen.getByTestId("price-track");
    Object.defineProperty(track, "clientWidth", { value: 300, configurable: true });
    expect(screen.getByRole("tab", { name: "Petrol" })).toHaveAttribute("aria-selected", "true");

    track.scrollLeft = 300;
    fireEvent.scroll(track);

    expect(screen.getByRole("tab", { name: "Electricity" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("tab", { name: "Petrol" })).toHaveAttribute("aria-selected", "false");
  });

  it("shows no dots when only one of the two has data", () => {
    render(<PriceCard prices={PRICES} fuel={null} now={NOW} />);
    expect(screen.getByRole("region", { name: "Electricity price" })).toBeInTheDocument();
    expect(screen.queryByRole("tab")).toBeNull();
  });

  it("is absent without any data", () => {
    const { container } = render(<PriceCard prices={null} fuel={null} now={NOW} />);
    expect(container).toBeEmptyDOMElement();
  });
});
