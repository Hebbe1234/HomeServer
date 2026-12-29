import { screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { json } from "../testHub";
import { showPanel } from "./panelTestUtil";

const ago = () => new Date(Date.now() - 3 * 86_400_000).toISOString();

const WISH_LOG = () =>
  json({
    window_days: 7,
    gaps: [
      { kind: "search", name: "kunst", gaps: 5, last_seen: ago(), counts: {} },
      { kind: "tool", name: "get_x", gaps: 2, last_seen: ago(), counts: {} },
    ],
    silently_broken: [{ name: "get_z", calls: 9, since: ago() }],
  });

describe("wish-gaps", () => {
  it("full: gaps with counts and last seen, and the broken tools", async () => {
    await showPanel("wish-gaps", "full", { "/wish-log": WISH_LOG });
    expect(await screen.findByText('search "kunst"')).toBeInTheDocument();
    expect(screen.getByText("get_x")).toBeInTheDocument();
    expect(screen.getByText(/5 gaps, last seen 3 days ago/)).toBeInTheDocument();
    expect(screen.getByText(/silently broken/)).toBeInTheDocument();
    expect(screen.getByText("3 asked but missing")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Asked but missing" })).toBeInTheDocument();
  });

  it("mini: the status and the names, with no link to tap", async () => {
    await showPanel("wish-gaps", "mini", { "/wish-log": WISH_LOG });
    expect(await screen.findByText("3 asked but missing")).toBeInTheDocument();
    expect(screen.getByText('search "kunst", get_x')).toBeInTheDocument();
  });

  it("medium: the first five rows, and a link when there are more", async () => {
    const many = Array.from({ length: 6 }, (_, i) => ({ kind: "tool", name: `tool_${i}`, gaps: 1, last_seen: ago(), counts: {} }));
    await showPanel("wish-gaps", "medium", { "/wish-log": () => json({ window_days: 7, gaps: many, silently_broken: [] }) });
    expect(await screen.findByText("tool_4")).toBeInTheDocument();
    expect(screen.queryByText("tool_5")).toBeNull();
    expect(screen.getByRole("link", { name: "All asked but missing" })).toHaveAttribute("href", "#/x/wish-gaps");
  });

  it("draws nothing when there are no gaps, or when the hub fails", async () => {
    const { fetched } = await showPanel("wish-gaps", "full", {
      "/wish-log": () => json({ window_days: 7, gaps: [], silently_broken: [] }),
    });
    await vi.waitFor(() => expect(fetched).toHaveBeenCalled());
    expect(screen.queryByRole("heading", { name: "Asked but missing" })).toBeNull();
    const failed = await showPanel("wish-gaps", "full", { "/wish-log": () => json({}, 500) });
    await vi.waitFor(() => expect(failed.fetched).toHaveBeenCalled());
    expect(screen.queryByRole("heading", { name: "Asked but missing" })).toBeNull();
  });
});
