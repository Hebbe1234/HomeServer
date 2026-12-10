import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { DayItem } from "../api/today";
import { ItemDetails } from "./ItemDetails";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const EVENT: DayItem = {
  kind: "event",
  id: "e1",
  title: "Dinner",
  group: "timed",
  start: "2026-12-01T18:00:00",
  end: "2026-12-01T20:00:00",
  priority: null,
  state: null,
};
const TASK: DayItem = { ...EVENT, kind: "task", id: "t1", title: "Buy milk" };

function stub(fn: () => Promise<Response>) {
  const mock = vi.fn<(url: string) => Promise<Response>>(fn);
  vi.stubGlobal("fetch", mock);
  return mock;
}

describe("ItemDetails dossier", () => {
  it("shows only the non-empty sections for an event", async () => {
    const mock = stub(async () =>
      Response.json({
        event_id: "e1",
        previous: {
          count: 3,
          last_date: "2026-09-29",
          days_ago: 63,
          typical_minutes: null,
        },
        birthday: {
          name: "Jonas",
          birthday: "2026-12-10",
          days_after_event: 9,
          turning: null,
        },
      }),
    );
    render(<ItemDetails item={EVENT} onClose={() => {}} />);
    expect(await screen.findByText("What the hub knows")).toBeTruthy();
    expect(
      screen.getByText("Last time: 2 months ago (3 times before)"),
    ).toBeTruthy();
    expect(screen.getByText("Jonas has a birthday 9 days later")).toBeTruthy();
    expect(screen.queryByText(/Forecast/)).toBeNull();
    expect(mock.mock.calls[0]?.[0]).toBe("/events/e1/dossier");
  });

  it("shows the price tag line only when the dossier has a price", async () => {
    stub(async () =>
      Response.json({
        event_id: "e1",
        price: { median: 340, low: 210, high: 480, samples: 3 },
      }),
    );
    render(<ItemDetails item={EVENT} onClose={() => {}} />);
    expect(
      await screen.findByText("Usually ~340 kr (3 earlier, 210-480)"),
    ).toBeTruthy();
    cleanup();
    stub(async () => Response.json({ event_id: "e1" }));
    render(<ItemDetails item={EVENT} onClose={() => {}} />);
    await waitFor(() => expect(screen.queryByText(/Usually/)).toBeNull());
  });

  it("shows Read locally only when the dossier has an ark_url", async () => {
    stub(async () =>
      Response.json({ event_id: "e1", ark_url: "http://kiwix/c/Aalborg_Zoo" }),
    );
    render(<ItemDetails item={EVENT} onClose={() => {}} />);
    const link = await screen.findByRole("link", { name: "Read locally" });
    expect(link.getAttribute("href")).toBe("http://kiwix/c/Aalborg_Zoo");
  });

  it("shows no link without an ark_url", async () => {
    stub(async () =>
      Response.json({
        event_id: "e1",
        weather: { temp_c: 3, precip_mm: 0, wind_kmh: 5, sunset: null },
      }),
    );
    render(<ItemDetails item={EVENT} onClose={() => {}} />);
    await screen.findByText("What the hub knows");
    expect(screen.queryByRole("link", { name: "Read locally" })).toBeNull();
  });

  it("shows weather lines", async () => {
    stub(async () =>
      Response.json({
        event_id: "e1",
        weather: {
          temp_c: 7.4,
          precip_mm: 1.2,
          wind_kmh: 12,
          sunset: "2026-12-01T15:41:00+01:00",
        },
      }),
    );
    render(<ItemDetails item={EVENT} onClose={() => {}} />);
    expect(
      await screen.findByText("Forecast: 7°, rain 1.2 mm, wind 12 km/h"),
    ).toBeTruthy();
    expect(screen.getByText("Sunset at 15:41")).toBeTruthy();
  });

  it("shows no block for an empty dossier, a 404 or a network error", async () => {
    for (const make of [
      async () => Response.json({ event_id: "e1" }),
      async () => new Response("no", { status: 404 }),
      async () => {
        throw new TypeError("offline");
      },
    ]) {
      const mock = stub(make);
      const { unmount } = render(
        <ItemDetails item={EVENT} onClose={() => {}} />,
      );
      await waitFor(() => expect(mock).toHaveBeenCalled());
      await new Promise((r) => setTimeout(r, 10));
      expect(screen.queryByText("What the hub knows")).toBeNull();
      unmount();
    }
  });

  it("does not fetch for tasks", () => {
    const mock = stub(async () => Response.json({ event_id: "t1" }));
    render(<ItemDetails item={TASK} onClose={() => {}} />);
    expect(mock).not.toHaveBeenCalled();
    expect(screen.queryByText("What the hub knows")).toBeNull();
  });
});
