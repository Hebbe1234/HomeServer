import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Unblock } from "../api/unblock";
import UnblockDesk from "./UnblockDesk";

const full: Unblock = {
  total: "2 things, about 15 minutes, would switch on Feed and Map",
  error: null,
  items: [
    { number: 12, title: "Human: make a token", age_days: 9, minutes: 10, kind: "task", unlocks: ["Feed", "Map"] },
    { number: 15, title: "Human: decide dark mode", age_days: 2, minutes: 5, kind: "decision", unlocks: [] },
  ],
};

function install(body: Unblock | null) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => (body ? new Response(JSON.stringify(body)) : new Response(null, { status: 500 }))),
  );
}
afterEach(() => vi.unstubAllGlobals());

describe("UnblockDesk", () => {
  it("lists the ranked items with link, age, minutes and what they unlock", async () => {
    install(full);
    render(<UnblockDesk />);
    expect(await screen.findByText(/would switch on Feed and Map/)).toBeInTheDocument();
    const link = screen.getByRole("link", { name: "#12" });
    expect(link).toHaveAttribute("href", "https://github.com/Hebbe1234/HomeServer/issues/12");
    expect(screen.getByText(/9 days old, about 10 min, unlocks: Feed; Map/)).toBeInTheDocument();
    expect(screen.getByText(/decision, 2 days old, about 5 min/)).toBeInTheDocument();
    expect(screen.getByText("2 waiting on you")).toBeInTheDocument();
  });

  it("shows nothing for an empty list", async () => {
    install({ items: [], total: "Nothing is waiting on you.", error: null });
    const { container } = render(<UnblockDesk />);
    await new Promise((r) => setTimeout(r, 20));
    expect(container).toBeEmptyDOMElement();
  });

  it("shows nothing when the hub fails", async () => {
    install(null);
    const { container } = render(<UnblockDesk />);
    await new Promise((r) => setTimeout(r, 20));
    expect(container).toBeEmptyDOMElement();
  });
});
