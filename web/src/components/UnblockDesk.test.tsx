import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Unblock } from "../api/unblock";
import UnblockDesk from "./UnblockDesk";

const full: Unblock = {
  total: "2 things, about 15 minutes, would switch on Feed and Map",
  error: null,
  items: [
    {
      number: 12,
      title: "Human: make a token",
      age_days: 9,
      minutes: 10,
      kind: "task",
      unlocks: ["Feed", "Map"],
    },
    {
      number: 15,
      title: "Human: decide dark mode",
      age_days: 2,
      minutes: 5,
      kind: "decision",
      unlocks: [],
    },
  ],
};

function install(body: Unblock | null) {
  const fn = vi.fn(async (...args: [string, RequestInit?]) => {
    void args;
    return body
      ? new Response(JSON.stringify(body))
      : new Response(null, { status: 500 });
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}
afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

describe("UnblockDesk", () => {
  it("lists the ranked items with link, age, minutes and what they unlock", async () => {
    install(full);
    render(<UnblockDesk />);
    expect(
      await screen.findByText(/would switch on Feed and Map/),
    ).toBeInTheDocument();
    const link = screen.getByRole("link", { name: "#12" });
    expect(link).toHaveAttribute(
      "href",
      "https://github.com/Hebbe1234/HomeServer/issues/12",
    );
    expect(
      screen.getByText(/9 days old, about 10 min, unlocks: Feed; Map/),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/decision, 2 days old, about 5 min/),
    ).toBeInTheDocument();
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

  it("shows the tinker hour line", async () => {
    install({
      ...full,
      tinker_block: {
        start: "2026-12-16T19:00:00+01:00",
        end: "2026-12-16T19:20:00+01:00",
        numbers: [12],
      },
    });
    render(<UnblockDesk />);
    expect(
      await screen.findByText(/Tinker hour: .*\d\d:\d\d-\d\d:\d\d/),
    ).toBeInTheDocument();
  });

  it("asks for confirmation, posts Done and refreshes", async () => {
    localStorage.setItem("homeserver.adminToken", "tok");
    const fetchMock = install(full);
    render(<UnblockDesk />);
    await screen.findByText(/would switch on/);
    await userEvent.click(screen.getAllByRole("button", { name: "Done" })[0]!);
    expect(
      fetchMock.mock.calls.some(([u]) => String(u).includes("/done")),
    ).toBe(false);
    await userEvent.click(
      screen.getByRole("button", { name: "Confirm done #12" }),
    );
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([u]) => String(u) === "/unblock/12/done",
      );
      expect(call?.[1]?.method).toBe("POST");
      expect(
        (call?.[1]?.headers as Record<string, string>)["X-Admin-Token"],
      ).toBe("tok");
    });
    await waitFor(() =>
      expect(
        fetchMock.mock.calls.filter(([u]) => String(u) === "/unblock"),
      ).toHaveLength(2),
    );
  });

  it("can back out of the confirmation", async () => {
    const fetchMock = install(full);
    render(<UnblockDesk />);
    await screen.findByText(/would switch on/);
    await userEvent.click(screen.getAllByRole("button", { name: "Done" })[0]!);
    await userEvent.click(screen.getByRole("button", { name: "Not yet" }));
    expect(
      fetchMock.mock.calls.some(([u]) => String(u).includes("/done")),
    ).toBe(false);
    expect(screen.getAllByRole("button", { name: "Done" })).toHaveLength(2);
  });
});
