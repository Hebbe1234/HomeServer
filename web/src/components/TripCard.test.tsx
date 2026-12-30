import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Trip } from "../api/trips";
import { TripCard, pickTrip } from "./TripCard";

function trip(extra: Partial<Trip> = {}): Trip {
  return {
    id: 1,
    name: "Lisbon",
    destination: "Lisbon",
    start_date: "2027-01-21",
    end_date: "2027-01-23",
    note: null,
    days_until: 23,
    status: "upcoming",
    packed: 7,
    pack_total: 18,
    ...extra,
  };
}

describe("pickTrip", () => {
  it("is null before the list has loaded and with nothing within 60 days", () => {
    expect(pickTrip(null)).toBeNull();
    expect(pickTrip([trip({ days_until: 61 })])).toBeNull();
    expect(pickTrip([trip({ status: "done", days_until: -10 })])).toBeNull();
  });

  it("shows a trip exactly 60 days out and hides one at 61", () => {
    expect(pickTrip([trip({ days_until: 60 })])?.id).toBe(1);
    expect(pickTrip([trip({ days_until: 61 })])).toBeNull();
  });

  it("shows a trip that is under way", () => {
    expect(pickTrip([trip({ status: "under_way", days_until: -1 })])?.id).toBe(1);
  });

  it("looks only at the next trip, not a later one", () => {
    const later = trip({ id: 2, name: "Rome", days_until: 10 });
    const next = trip({ id: 1, days_until: 90 });
    expect(pickTrip([later, next])?.id).toBe(2);
    expect(pickTrip([trip({ id: 3, days_until: 100 }), trip({ id: 4, days_until: 200 })])).toBeNull();
  });

  it("skips finished trips", () => {
    expect(pickTrip([trip({ id: 5, status: "done", days_until: -9 }), trip({ id: 6, days_until: 5 })])?.id).toBe(6);
  });
});

describe("TripCard", () => {
  it("shows name, days to go and the packed count and opens the trips page", () => {
    render(<TripCard trip={trip()} />);
    expect(screen.getByRole("link", { name: /Lisbon/ })).toHaveAttribute("href", "#/s/trips");
    expect(screen.getByText("in 23 days")).toBeInTheDocument();
    expect(screen.getByText("7 of 18 packed")).toBeInTheDocument();
  });

  it("says tomorrow, today and under way", () => {
    const { rerender } = render(<TripCard trip={trip({ days_until: 1 })} />);
    expect(screen.getByText("tomorrow")).toBeInTheDocument();
    rerender(<TripCard trip={trip({ days_until: 0 })} />);
    expect(screen.getByText("today")).toBeInTheDocument();
    rerender(<TripCard trip={trip({ status: "under_way", days_until: -1 })} />);
    expect(screen.getByText("under way")).toBeInTheDocument();
  });

  it("leaves out the packed line when the list is empty", () => {
    render(<TripCard trip={trip({ packed: 0, pack_total: 0 })} />);
    expect(screen.queryByText(/packed/)).toBeNull();
  });
});
