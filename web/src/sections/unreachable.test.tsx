import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../App";
import { registerSourcePages } from "../pages";
import { clearSourcePages } from "../pages/registry";
import { fakeHub, json, settle, type Handler } from "./testHub";

afterEach(() => {
  cleanup();
  clearSourcePages();
  localStorage.clear();
  window.location.hash = "";
  vi.unstubAllGlobals();
});

async function open(hash: string, handlers: Record<string, Handler> = {}) {
  fakeHub(handlers);
  window.location.hash = hash;
  registerSourcePages();
  render(<App />);
  for (let i = 0; i < 5; i++) await settle();
}

async function again() {
  await act(async () => {
    document.dispatchEvent(new Event("visibilitychange"));
  });
  await settle();
}

const down: Handler = () => json({ detail: "down" }, 500);

// [address, label, data route, an empty answer, the word for it]
const PAGES: [string, string, string, unknown, string | null][] = [
  ["#/parcels", "Parcels", "/parcels", [], null],
  ["#/s/weather", "Weather", "/weather/skill", { enough_data: false, days: 0, days_needed: 30, variables: [] }, "No forecast report card yet"],
  ["#/s/whats_on", "What's on", "/whats-on", { events: [], as_of: null, stale: false }, "No events stored yet"],
  ["#/s/goals", "Goals", "/goals/progress", [], "No goals yet. Ask Claude to add one."],
  ["#/s/trips", "Trips", "/trips", [], null],
  ["#/s/network", "Network", "/network/devices", { devices: [], online: 0, unknown_online: 0, who_is_home: [] }, "No devices seen yet."],
];

describe("each page says when it cannot reach the hub", () => {
  it.each(PAGES)("%s", async (hash, label, route, empty, emptyText) => {
    let up = false;
    await open(hash, { [route]: (url) => (up ? json(empty) : down(url)) });
    expect(screen.getByRole("alert")).toHaveTextContent(`Could not reach ${label}`);
    up = true;
    await again();
    expect(screen.queryByText(`Could not reach ${label}`)).toBeNull();
    if (emptyText) expect(screen.getByText(emptyText)).toBeInTheDocument();
  });
});
