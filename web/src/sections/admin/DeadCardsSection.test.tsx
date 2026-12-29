import { fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { json } from "../testHub";
import { showPanel, showPanelPair } from "./panelTestUtil";

const card = (name: string) => ({
  card: name,
  views: 30,
  actions: 0,
  action_rate: 0,
  first_seen: "2026-10-01",
  protected: false,
  dead: true,
  retired: false,
});

/** A hub that moves a card between dead and retired, as the real one does. */
function hub(start: { dead: string[]; retired: string[] }, failRetire = false) {
  let state = start;
  const engagement = () =>
    json({
      window_days: 28,
      min_views: 20,
      grace_days: 21,
      cards: [...state.dead, ...state.retired].map((c) => card(c)),
      ...state,
    });
  return {
    "/ui-engagement": engagement,
    "POST /ui-engagement/fresh-air/retire": () => {
      if (failRetire) return json({}, 500);
      state = { dead: state.dead.filter((c) => c !== "fresh-air"), retired: ["fresh-air"] };
      return new Response(null, { status: 204 });
    },
    "POST /ui-engagement/price-note/restore": () => {
      state = { dead: ["price-note"], retired: state.retired.filter((c) => c !== "price-note") };
      return new Response(null, { status: 204 });
    },
  };
}

describe("dead-cards", () => {
  it("full: dead cards with their views, the count and Retire", async () => {
    await showPanel("dead-cards", "full", hub({ dead: ["fresh-air"], retired: [] }));
    expect(await screen.findByRole("heading", { name: "Cards nobody uses" })).toBeInTheDocument();
    expect(screen.getByText("fresh-air")).toBeInTheDocument();
    expect(screen.getByText(/30 views, 0 actions/)).toBeInTheDocument();
    expect(screen.getByText("1 unused")).toBeInTheDocument();
    expect(screen.getByLabelText("needs attention")).toBeInTheDocument();
  });

  it("full: a retired card is listed with Restore, and nothing is dead", async () => {
    await showPanel("dead-cards", "full", hub({ dead: [], retired: ["price-note"] }));
    expect(await screen.findByText("Retired")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Restore" })).toBeInTheDocument();
    expect(screen.getByText("No dead cards")).toBeInTheDocument();
    expect(screen.getByText("none")).toBeInTheDocument();
  });

  it("mini: the count in words, or none, with the card names", async () => {
    await showPanel("dead-cards", "mini", hub({ dead: ["fresh-air"], retired: [] }));
    expect(await screen.findByText("1 unused")).toBeInTheDocument();
    expect(screen.getByText("fresh-air")).toBeInTheDocument();
  });

  it("mini: says so when nothing is dead", async () => {
    await showPanel("dead-cards", "mini", hub({ dead: [], retired: [] }));
    expect(await screen.findByText("No unused cards")).toBeInTheDocument();
  });

  it("retires a card in every copy at once", async () => {
    const { fetched } = await showPanelPair("dead-cards", hub({ dead: ["fresh-air"], retired: [] }));
    await userEvent.click((await screen.findAllByRole("button", { name: "Retire this" }))[0]!);
    expect(fetched.mock.calls.some((c) => c[1]?.method === "POST" && c[0] === "/ui-engagement/fresh-air/retire")).toBe(true);
    await waitFor(() => expect(screen.getAllByRole("button", { name: "Restore" })).toHaveLength(2));
    expect(screen.queryByRole("button", { name: "Retire this" })).toBeNull();
  });

  it("shows an error when retiring fails and keeps the card listed", async () => {
    await showPanel("dead-cards", "full", hub({ dead: ["fresh-air"], retired: [] }, true));
    fireEvent.click(await screen.findByRole("button", { name: "Retire this" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("HTTP 500");
    expect(screen.getByText("fresh-air")).toBeInTheDocument();
  });

  it("draws nothing when the hub has no engagement endpoint", async () => {
    const { fetched } = await showPanel("dead-cards", "full", { "/ui-engagement": () => new Response("", { status: 404 }) });
    await vi.waitFor(() => expect(fetched).toHaveBeenCalled());
    expect(screen.queryByRole("heading", { name: "Cards nobody uses" })).toBeNull();
  });
});
