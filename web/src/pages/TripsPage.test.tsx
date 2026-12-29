import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import TripsPage from "./TripsPage";

const trips = [
  { id: 1, name: "Lisbon", destination: "Lisbon", lat: 38.7, lon: -9.1, geo: "found", start_date: "2027-01-21", end_date: "2027-01-23", note: null, days_until: 23, status: "upcoming" },
  { id: 2, name: "Rome", destination: "Rome", lat: null, lon: null, geo: null, start_date: "2027-05-01", end_date: "2027-05-03", note: null, days_until: 123, status: "upcoming" },
];
const detail = {
  ...trips[0],
  bookings: [
    { id: 11, kind: "flight", title: "CPH-LIS", reference: "ABC123", starts_at: "2027-01-21T08:00:00", note: null },
    { id: 10, kind: "hotel", title: "Hotel Sol", reference: null, starts_at: "2027-01-20T15:00:00", note: null },
  ],
  pack: [
    { id: 21, text: "Passport", packed: false, position: 0 },
    { id: 22, text: "Charger", packed: true, position: 1 },
  ],
};
const weather = {
  trip_id: 1,
  destination: "Lisbon",
  days: [
    { day: "2027-01-21", available: false, temp_min: null, temp_max: null, precipitation_mm: null, weather_code: null },
    { day: "2027-01-22", available: true, temp_min: 9, temp_max: 16, precipitation_mm: 1.2, weather_code: 3 },
  ],
};

function res(body: unknown, status = 200) {
  return { ok: status < 400, status, json: async () => body };
}

function serve(list: unknown[] = trips) {
  const fn = vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method === "PATCH") return res({ id: 21, text: "Passport", packed: true, position: 0 });
    if (init?.method === "POST") return res({}, 201);
    if (url === "/trips") return res(list);
    if (url === "/trips/1") return res(detail);
    if (url === "/trips/1/weather") return res(weather);
    return res({}, 404);
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

beforeEach(() => vi.stubGlobal("fetch", vi.fn()));
afterEach(() => vi.unstubAllGlobals());

describe("TripsPage", () => {
  it("shows the countdown, bookings by date, weather and packing", async () => {
    serve();
    render(<TripsPage />);
    expect(await screen.findByText("in 23 days")).toBeInTheDocument();
    const bookings = await screen.findAllByTestId("booking");
    expect(bookings[0]).toHaveTextContent("Hotel Sol");
    expect(bookings[1]).toHaveTextContent("CPH-LIS");
    expect(await screen.findByText(/forecast opens 15 days before/i)).toBeInTheDocument();
    expect(screen.getByText(/9.*16/)).toBeInTheDocument();
    expect(screen.getByText("1 of 2 packed")).toBeInTheDocument();
    expect(screen.getByText("Rome")).toBeInTheDocument();
  });

  it("sends a PATCH when a pack item is ticked", async () => {
    const fn = serve();
    render(<TripsPage />);
    const box = await screen.findByLabelText("Passport");
    fireEvent.click(box);
    await waitFor(() => {
      const call = fn.mock.calls.find(([, init]) => init?.method === "PATCH");
      expect(call?.[0]).toBe("/trips/1/pack/21");
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({ packed: true });
    });
  });

  it("invites adding the first trip when there are none", async () => {
    serve([]);
    render(<TripsPage />);
    expect(await screen.findByText(/add your first trip/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /new trip/i })).toBeInTheDocument();
  });
});
