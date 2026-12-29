// The front page's sections share one chunk: when it cannot be fetched they all fail together. No
// preload here, and one file of its own: a section that has loaded once is not loaded again.
import { act, render, screen, within } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import App from "./App";
import { catalog } from "./sections/catalog";
import { frontCatalog } from "./sections/front/catalog";

beforeAll(() => {
  for (const m of frontCatalog) m.load = () => Promise.reject(new TypeError("Failed to fetch dynamically imported module"));
});

let guestActive: boolean;

beforeEach(() => {
  localStorage.clear();
  guestActive = false;
  vi.spyOn(console, "error").mockImplementation(() => {});
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) =>
      url === "/guest-mode"
        ? new Response(JSON.stringify({ active: guestActive, reason: guestActive ? "manual" : null, until: null }))
        : url === "/today"
          ? new Response(JSON.stringify({ date: "2026-12-29", in_window: true, items: [], tomorrow_preview: [], weather: null, sources: {} }))
          : new Response("{}", { status: 404 }),
    ),
  );
  window.location.hash = "#/";
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  window.location.hash = "";
});

async function open() {
  render(<App />);
  for (let i = 0; i < 5; i++) {
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 0));
    });
  }
}

const main = () => screen.getByRole("main", { name: "Timeline" });

describe("when the front page's code cannot be fetched", () => {
  it("shows one message with Reload, and the way to Admin", async () => {
    expect(catalog).toEqual(expect.arrayContaining(frontCatalog));
    await open();
    expect(screen.getAllByRole("alert").map((a) => a.textContent)).toEqual(["Could not load this page."]);
    expect(screen.getByRole("button", { name: "Reload" })).toBeInTheDocument();
    expect(within(main()).getByRole("link", { name: "Admin" })).toHaveAttribute("href", "#/admin");
    expect(within(main()).getByRole("button", { name: "Guests" })).toBeInTheDocument();
  });

  it("keeps the Admin link from a guest, who can still end guest mode", async () => {
    guestActive = true;
    await open();
    expect(screen.getByRole("button", { name: "Reload" })).toBeInTheDocument();
    expect(within(main()).queryByRole("link", { name: "Admin" })).toBeNull();
    expect(within(main()).getByRole("button", { name: "Guests: off" })).toBeInTheDocument();
  });
});
