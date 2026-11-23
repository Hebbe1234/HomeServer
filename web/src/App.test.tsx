import { render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Today } from "./api/today";
import App from "./App";

const DAY: Today = {
  date: "2026-11-23",
  in_window: true,
  items: [],
  tomorrow_preview: [],
  weather: null,
  sources: {
    weather: { available: false, as_of: null, stale: false },
    todoist: { available: false, as_of: null, stale: false },
    gcal: { available: false, as_of: null, stale: false },
  },
};

beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(DAY))));
});
afterEach(() => vi.unstubAllGlobals());

describe("App shell", () => {
  it("shows the hub's date once it has loaded", async () => {
    render(<App />);
    const side = screen.getByRole("complementary", { name: "Date and weather" });
    expect(await within(side).findByText("23")).toBeInTheDocument();
    expect(within(side).getByText("Mon")).toBeInTheDocument();
    expect(within(side).getByText("November")).toBeInTheDocument();
  });

  it("has a slot for the weather note and a main area for the timeline", async () => {
    render(<App />);
    expect(await screen.findByRole("main", { name: "Timeline" })).toBeInTheDocument();
    expect(document.querySelector('[data-slot="weather"]')).not.toBeNull();
    expect(document.querySelector('[data-slot="timeline"]')).not.toBeNull();
  });

  it("does not show the browser's user-agent any more", async () => {
    render(<App />);
    await screen.findByText("23");
    expect(screen.queryByText(navigator.userAgent)).toBeNull();
  });

  it("falls back to the viewer's own date while nothing has loaded yet", () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {})));
    render(<App />);
    const side = screen.getByRole("complementary", { name: "Date and weather" });
    expect(within(side).getByText(String(new Date().getDate()))).toBeInTheDocument();
  });
});
