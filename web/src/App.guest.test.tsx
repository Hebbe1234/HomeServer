import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Today } from "./api/today";
import App from "./App";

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
const BIRTHDAY = { name: "Mette", date: "2026-12-20", days_until: 7, turning: 36, notes: null, gift_ideas: ["scarf"] };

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
      if (url.startsWith("/birthdays")) return new Response(JSON.stringify([BIRTHDAY]));
      if (url.startsWith("/today")) return new Response(JSON.stringify({ ...today, guest }));
      return new Response("{}", { status: 404 });
    }),
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("guest mode on the Day screen", () => {
  it("hides private cards and tasks and shows the plan", async () => {
    stub(DAY);
    render(<App />);
    expect(await screen.findByText("Fødselsdagsfrokost")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Birthdays" })).toBeNull();
    expect(screen.queryByText(/gift idea/)).toBeNull();
    expect(screen.queryByText("Pay the secret bill")).toBeNull();
    expect(screen.queryByText(/Tandlæge/)).toBeNull();
    expect(screen.queryByLabelText("Search the hub")).toBeNull();
    expect(screen.getByRole("button", { name: "Guests: off" })).toBeInTheDocument();
  });

  it("shows everything when guest mode is off", async () => {
    stub({ ...DAY, guest: { active: false, reason: null, until: null } });
    render(<App />);
    expect(await screen.findByRole("region", { name: "Birthdays" })).toBeInTheDocument();
    expect(screen.getByText("Pay the secret bill")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Guests" })).toBeInTheDocument();
  });

  it("turns off with the chip and restores the screen without a reload", async () => {
    const posts: unknown[] = [];
    stub(DAY, posts);
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: "Guests: off" }));
    await waitFor(() => expect(posts).toEqual([{ on: false }]));
    expect(await screen.findByRole("region", { name: "Birthdays" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Guests" })).toBeInTheDocument();
  });

  it("turns on with the chip and hides the private cards again", async () => {
    const posts: unknown[] = [];
    stub({ ...DAY, guest: { active: false, reason: null, until: null } }, posts);
    render(<App />);
    expect(await screen.findByRole("region", { name: "Birthdays" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Guests" }));
    await waitFor(() => expect(screen.queryByRole("region", { name: "Birthdays" })).toBeNull());
    expect(posts).toEqual([{ on: true }]);
  });
});
