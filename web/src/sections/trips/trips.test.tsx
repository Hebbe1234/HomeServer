import { fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { resetAnswered } from "../answered";
import { PageData, PreviewContext } from "../PageData";
import { SectionHost } from "../SectionHost";
import { calls, fakeHub, json, renderWith, settle } from "../testHub";
import type { View } from "../types";
import { tripsCatalog } from "./catalog";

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
const detail2 = { ...trips[1], bookings: [], pack: [] };
const weather = {
  trip_id: 1,
  destination: "Lisbon",
  days: [
    { day: "2027-01-21", available: false, temp_min: null, temp_max: null, precipitation_mm: null, weather_code: null },
    { day: "2027-01-22", available: true, temp_min: 9, temp_max: 16, precipitation_mm: 1.2, weather_code: 3 },
  ],
};

function serve(list: unknown[] = trips, guest = false) {
  return fakeHub({
    "/guest-mode": () => json({ active: guest, reason: null, until: null }),
    "/trips": () => json(list),
    "/trips/1": () => json(detail),
    "/trips/2": () => json(detail2),
    "/trips/1/weather": () => json(weather),
    "PATCH /trips/1/pack/21": () => json({ id: 21, text: "Passport", packed: true, position: 0 }),
    "POST /trips": () => json({}, 201),
    "POST /trips/1/pack": () => json({}, 201),
    "DELETE /trips/1/bookings/11": () => new Response(null, { status: 204 }),
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
  window.location.hash = "";
  resetAnswered();
});

const only = (...ids: string[]) => tripsCatalog.filter((m) => ids.includes(m.id));

function show(view: View = "full", ids: string[] = tripsCatalog.map((m) => m.id), always = false, preview = false, hash = "#/s/trips") {
  window.location.hash = hash;
  return renderWith(
    tripsCatalog,
    <PreviewContext.Provider value={preview}>
      <PageData needsToday={false}>
        {only(...ids).map((m) => (
          <SectionHost key={m.id} meta={m} view={view} always={always} />
        ))}
      </PageData>
    </PreviewContext.Provider>,
  );
}

describe("the trips sections", () => {
  it("shows the countdown, bookings by date, weather and packing", async () => {
    serve();
    await show();
    expect(await screen.findByText("in 23 days")).toBeInTheDocument();
    const bookings = await screen.findAllByTestId("booking");
    expect(bookings[0]).toHaveTextContent("Hotel Sol");
    expect(bookings[1]).toHaveTextContent("CPH-LIS");
    expect(await screen.findByText(/forecast opens 15 days before/i)).toBeInTheDocument();
    expect(screen.getByText(/9.*16/)).toBeInTheDocument();
    expect(screen.getByText("1 of 2 packed")).toBeInTheDocument();
    expect(screen.getByText("Rome")).toBeInTheDocument();
    // On the Trips page itself nothing asks which trip.
    expect(screen.queryByLabelText("Trip")).toBeNull();
  });

  it("sends a PATCH when a pack item is ticked", async () => {
    const fn = serve();
    await show();
    fireEvent.click(await screen.findByLabelText("Passport"));
    await waitFor(() => {
      const call = fn.mock.calls.find(([, init]) => init?.method === "PATCH");
      expect(call?.[0]).toBe("/trips/1/pack/21");
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({ packed: true });
    });
  });

  it("removes a booking and loads again", async () => {
    const fn = serve();
    await show("full", ["trips-bookings"]);
    fireEvent.click(await screen.findByRole("button", { name: "Remove CPH-LIS" }));
    await waitFor(() => expect(fn.mock.calls.some(([u, i]) => i?.method === "DELETE" && u === "/trips/1/bookings/11")).toBe(true));
    await waitFor(() => expect(calls(fn, "/trips/1")).toBeGreaterThan(1));
  });

  it("invites adding the first trip when there are none, and adds one", async () => {
    const fn = serve([]);
    await show();
    expect(await screen.findByText(/add your first trip/i)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /new trip/i }));
    await userEvent.type(screen.getByLabelText("Trip name"), "Oslo");
    await userEvent.type(screen.getByLabelText("Destination"), "Oslo");
    fireEvent.change(screen.getByLabelText("Start date"), { target: { value: "2027-03-01" } });
    fireEvent.change(screen.getByLabelText("End date"), { target: { value: "2027-03-02" } });
    await userEvent.click(screen.getByRole("button", { name: "Add trip" }));
    await waitFor(() => expect(fn.mock.calls.some(([u, i]) => i?.method === "POST" && u === "/trips")).toBe(true));
    await waitFor(() => expect(calls(fn, "/trips")).toBeGreaterThan(1));
  });

  it("asks which trip when placed away from the Trips page", async () => {
    serve();
    await show("full", ["trips-head", "trips-packing"], false, false, "#/");
    const pickers = await screen.findAllByLabelText("Trip");
    expect(pickers).toHaveLength(2);
    expect(screen.getByText("in 23 days")).toBeInTheDocument();
    await userEvent.selectOptions(pickers[0]!, "Rome");
    expect(await screen.findByText("in 123 days")).toBeInTheDocument();
    // Each copy has its own pick: the packing list is still Lisbon's.
    expect(screen.getByText("1 of 2 packed")).toBeInTheDocument();
    await userEvent.selectOptions(screen.getAllByLabelText("Trip")[1]!, "Rome");
    expect(await screen.findByText("0 of 0 packed")).toBeInTheDocument();
  });

  it("has three views with data", async () => {
    serve();
    await show("mini");
    expect(await screen.findByText("Lisbon, in 23 days")).toBeInTheDocument();
    expect(await screen.findByText("2 booked for Lisbon")).toBeInTheDocument();
    expect(screen.getByText("2027-01-20 15:00 Hotel Sol")).toBeInTheDocument();
    expect(await screen.findByText(/2027-01-22 9° to 16°/)).toBeInTheDocument();
    expect(screen.getByText("1 of 2 packed")).toBeInTheDocument();
    expect(screen.getByText("Still to pack: Passport")).toBeInTheDocument();
    expect(screen.getByText("Rome, in 123 days")).toBeInTheDocument();
  });

  it("has the same in the medium view", async () => {
    serve();
    await show("medium");
    expect(await screen.findByText("in 23 days")).toBeInTheDocument();
    expect(await screen.findByText("1 of 2 packed")).toBeInTheDocument();
  });

  it("draws nothing without trips but the invitation, and nothing while the hub fails", async () => {
    fakeHub({ "/trips": () => json({ detail: "down" }, 500) });
    for (const view of ["mini", "medium", "full"] as const) {
      const { unmount } = await show(view, tripsCatalog.map((m) => m.id).filter((id) => id !== "trips-new"), true);
      await settle();
      expect(screen.queryByText(/add your first trip/i)).toBeNull();
      expect(screen.queryByText("Bookings")).toBeNull();
      unmount();
    }
  });

  it("draws no bookings, weather or packing without a trip", async () => {
    serve([]);
    await show("full", ["trips-bookings", "trips-weather", "trips-packing", "trips-others"]);
    await settle();
    expect(screen.queryByText("Bookings")).toBeNull();
    expect(screen.queryByText("Weather")).toBeNull();
    expect(screen.queryByText("Packing")).toBeNull();
    expect(screen.queryByText("Other trips")).toBeNull();
  });

  it("hides every private section from a guest", async () => {
    serve(trips, true);
    await show();
    await settle();
    expect(screen.queryByText("Lisbon")).toBeNull();
    expect(screen.queryByRole("button", { name: /new trip/i })).toBeNull();
  });

  it("says when the trips were fetched", async () => {
    serve();
    await show("full", ["trips-head"]);
    expect(await screen.findByText("Updated under a minute ago")).toBeInTheDocument();
  });

  it("keeps the picker drawn while the picked trip is loading, and when it has no forecast", async () => {
    const fn = serve();
    const answer = fn.getMockImplementation()!;
    fn.mockImplementation((url, init) => {
      if (url === "/trips/2") return new Promise<Response>(() => {});
      if (url === "/trips/2/weather") return Promise.resolve(json({ detail: "no coordinates" }, 409));
      return answer(url, init);
    });
    await show("full", ["trips-bookings", "trips-weather", "trips-packing"], false, false, "#/");
    await screen.findByText("1 of 2 packed");
    for (let i = 0; i < 3; i++) await userEvent.selectOptions(screen.getAllByLabelText("Trip")[i]!, "Rome");
    await settle();
    expect(screen.getAllByLabelText("Trip")).toHaveLength(3);
    expect(screen.getByText("No forecast for Rome")).toBeInTheDocument();
    expect(screen.queryByText("1 of 2 packed")).toBeNull();
    await userEvent.selectOptions(screen.getAllByLabelText("Trip")[1]!, "Lisbon");
    expect(await screen.findByText(/forecast opens 15 days before/i)).toBeInTheDocument();
  });

  it("offers the other trips' weather when the next one has no forecast", async () => {
    const fn = serve();
    const answer = fn.getMockImplementation()!;
    fn.mockImplementation((url, init) =>
      url === "/trips/1/weather" ? Promise.resolve(json({ detail: "no coordinates" }, 409)) : answer(url, init),
    );
    await show("full", ["trips-weather"], false, false, "#/");
    expect(await screen.findByLabelText("Trip")).toBeInTheDocument();
    expect(screen.getByText("No forecast for Lisbon")).toBeInTheDocument();
  });

  it("shows the next booking in the mini view, not the first of the trip", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2027-01-20T18:00:00"));
    serve();
    await show("mini", ["trips-bookings"]);
    expect(await screen.findByText("2027-01-21 08:00 CPH-LIS")).toBeInTheDocument();
    expect(screen.queryByText(/Hotel Sol/)).toBeNull();
    vi.useRealTimers();
  });

  it("tells the hub nothing just by being drawn in a preview", async () => {
    const fn = serve();
    await show("full", tripsCatalog.map((m) => m.id), false, true);
    await screen.findByText("in 23 days");
    expect(fn.mock.calls.filter(([, init]) => init?.method && init.method !== "GET")).toEqual([]);
  });
});
