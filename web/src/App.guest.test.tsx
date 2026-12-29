import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import type { Today } from "./api/today";
import App from "./App";
import { loadSections } from "./sections/loadSections";

const FRESH = { available: true, as_of: "2026-12-12T09:00:00Z", stale: false };
const DAY: Today = {
  date: "2026-12-12",
  in_window: true,
  items: [
    { kind: "event", id: "e1", title: "Fødselsdagsfrokost", group: "timed", start: "2099-12-12T12:00:00+01:00", end: "2099-12-12T14:00:00+01:00", priority: null, state: "upcoming" },
    { kind: "event", id: "e2", title: "Tandlæge privat", group: "timed", start: "2099-12-12T15:00:00+01:00", end: null, priority: null, state: "upcoming" },
    { kind: "task", id: "t1", title: "Pay the secret bill", group: "anytime", start: "2026-12-12", end: null, priority: 1, state: null },
  ],
  tomorrow_preview: [],
  weather: null,
  sources: { weather: FRESH, todoist: FRESH, gcal: FRESH },
  guest: { active: true, reason: "calendar", until: "2026-12-12T14:00:00Z" },
};

function stub(today: Today, posts: unknown[] = []) {
  let guest = today.guest;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      if (url === "/guest-mode" && init?.method === "POST") {
        posts.push(JSON.parse(String(init.body)));
        const on = (posts.at(-1) as { on: boolean }).on;
        guest = { active: on, reason: on ? "manual" : null, until: null };
        return new Response(JSON.stringify(guest));
      }
      if (url === "/guest-mode") return new Response(JSON.stringify(guest));
      if (url.startsWith("/today")) return new Response(JSON.stringify({ ...today, guest }));
      return new Response("{}", { status: 404 });
    }),
  );
}

afterEach(() => vi.unstubAllGlobals());

beforeAll(loadSections, 60_000);
describe("guest mode on the Day screen", () => {
  it("hides private cards and tasks and shows the plan", async () => {
    stub(DAY);
    render(<App />);
    expect(await screen.findByText("Fødselsdagsfrokost")).toBeInTheDocument();
    expect(screen.queryByText("Pay the secret bill")).toBeNull();
    expect(screen.queryByText(/Tandlæge/)).toBeNull();
    expect(screen.queryByLabelText("Search the hub")).toBeNull();
    expect(screen.getByRole("button", { name: "Guests: off" })).toBeInTheDocument();
  });

  it("shows everything when guest mode is off", async () => {
    stub({ ...DAY, guest: { active: false, reason: null, until: null } });
    render(<App />);
    expect(await screen.findByText("Pay the secret bill")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Guests" })).toBeInTheDocument();
  });

  it("turns off with the chip and restores the screen without a reload", async () => {
    const posts: unknown[] = [];
    stub(DAY, posts);
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: "Guests: off" }));
    await waitFor(() => expect(posts).toEqual([{ on: false }]));
    expect(await screen.findByText("Pay the secret bill")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Guests" })).toBeInTheDocument();
  });

  it("turns on with the chip and hides the private cards again", async () => {
    const posts: unknown[] = [];
    stub({ ...DAY, guest: { active: false, reason: null, until: null } }, posts);
    render(<App />);
    expect(await screen.findByText("Pay the secret bill")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Guests" }));
    await waitFor(() => expect(screen.queryByText("Pay the secret bill")).toBeNull());
    expect(posts).toEqual([{ on: true }]);
  });
});

describe("attention line in guest mode", () => {
  const ATTENTION = {
    items: [
      { id: "birthday", text: "Mia turns 7 tomorrow", topic: "me" },
      { id: "almanac", text: "VAT is due in 3 days", topic: "upkeep" },
    ],
  };

  function stubWithAttention(today: Today, attentionCalls: string[] = []) {
    stub(today);
    const base = globalThis.fetch as unknown as (url: string, init?: RequestInit) => Promise<Response>;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (url === "/attention") {
          attentionCalls.push(url);
          return new Response(JSON.stringify(ATTENTION));
        }
        return base(url, init);
      }),
    );
  }

  it("hides private attention items at once when the chip turns guest mode on, and keeps public ones", async () => {
    const calls: string[] = [];
    stubWithAttention({ ...DAY, guest: { active: false, reason: null, until: null } }, calls);
    render(<App />);
    expect(await screen.findByRole("link", { name: "Mia turns 7 tomorrow" })).toBeInTheDocument();
    const before = calls.length;
    await userEvent.click(screen.getByRole("button", { name: "Guests" }));
    await waitFor(() => expect(screen.queryByText("Mia turns 7 tomorrow")).toBeNull());
    expect(screen.getByRole("link", { name: "VAT is due in 3 days" })).toBeInTheDocument();
    expect(screen.queryByText(/more/)).toBeNull();
    // The answer to the toggle also refetches the line, so the server's own filtering shows up.
    await waitFor(() => expect(calls.length).toBeGreaterThan(before));
  });

  it("hides private attention items when guest mode comes from a calendar window", async () => {
    stubWithAttention(DAY);
    render(<App />);
    expect(await screen.findByRole("link", { name: "VAT is due in 3 days" })).toBeInTheDocument();
    expect(screen.queryByText("Mia turns 7 tomorrow")).toBeNull();
  });
});
