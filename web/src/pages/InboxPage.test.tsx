import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import InboxPage from "./InboxPage";

const ITEMS = [
  { id: 2, kind: "link", text: "Read this later", url: "https://example.com/a", app: "Safari", created_at: "2026-12-03T10:00:00Z", status: "new" },
  { id: 1, kind: "text", text: "Buy milk", url: null, app: null, created_at: "2026-12-03T09:00:00Z", status: "new" },
];

let calls: string[];
let postStatus: number;

beforeEach(() => {
  calls = [];
  postStatus = 200;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      calls.push(`${init?.method ?? "GET"} ${url}`);
      if (init?.method === "POST") return { ok: postStatus === 200, status: postStatus, json: async () => ({}) };
      return { ok: true, status: 200, json: async () => ({ items: ITEMS }) };
    }),
  );
});
afterEach(() => vi.unstubAllGlobals());

describe("InboxPage", () => {
  it("lists new items with the three actions", async () => {
    render(<InboxPage />);
    expect(await screen.findByText("Buy milk")).toBeInTheDocument();
    expect(calls[0]).toBe("GET /capture?status=new&limit=200");
    expect(screen.getByRole("button", { name: "Make task: Buy milk" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Archive: Buy milk" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Dismiss: Buy milk" })).toBeInTheDocument();
  });

  it.each([
    ["Make task", "task"],
    ["Archive", "archive"],
    ["Dismiss", "dismiss"],
  ])("%s posts and removes the item", async (label, path) => {
    render(<InboxPage />);
    fireEvent.click(await screen.findByRole("button", { name: `${label}: Buy milk` }));
    await waitFor(() => expect(screen.queryByText("Buy milk")).not.toBeInTheDocument());
    expect(calls).toContain(`POST /capture/1/${path}`);
    expect(screen.getByText("Read this later")).toBeInTheDocument();
  });

  it("keeps the item and shows an error when Todoist fails", async () => {
    postStatus = 502;
    render(<InboxPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Make task: Buy milk" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Todoist did not accept the task");
    expect(screen.getByText("Buy milk")).toBeInTheDocument();
  });

  it("says so when the inbox is empty", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, status: 200, json: async () => ({ items: [] }) })));
    render(<InboxPage />);
    expect(await screen.findByText("The inbox is empty")).toBeInTheDocument();
  });
});
