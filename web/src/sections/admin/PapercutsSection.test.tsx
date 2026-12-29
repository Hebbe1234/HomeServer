import { fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { json } from "../testHub";
import { resetHandled } from "../upkeep/handled";
import { showPanel, showPanelPair } from "./panelTestUtil";

afterEach(resetHandled);

const ago = () => new Date(Date.now() - 3 * 86_400_000).toISOString();
const cut = (id: number, text: string | null) => ({
  id,
  text,
  screen: "day",
  card: "weather",
  device_kind: "tablet",
  build_version: "abc",
  events: [],
  created_at: ago(),
  dismissed_at: null,
});

/** A hub that drops a papercut once it is dismissed. */
function hub(start: ReturnType<typeof cut>[], failDismiss = false) {
  let list = [...start];
  return {
    "/papercuts": () => json(list),
    "POST /papercuts/1/dismiss": () => {
      if (failDismiss) return json({}, 403);
      list = list.filter((c) => c.id !== 1);
      return new Response(null, { status: 204 });
    },
  };
}

describe("papercuts", () => {
  it("full: papercuts with their context, and one can be dismissed", async () => {
    await showPanel("papercuts", "full", hub([cut(1, "note covers task"), cut(2, null)]));
    expect(await screen.findByText("note covers task")).toBeInTheDocument();
    expect(screen.getByText("2 logged")).toBeInTheDocument();
    expect(screen.getByText("(no note)")).toBeInTheDocument();
    expect(screen.getAllByText(/day \/ weather, tablet, 3 days ago/)).toHaveLength(2);
    fireEvent.click(screen.getAllByRole("button", { name: "Dismiss" })[0]!);
    await waitFor(() => expect(screen.queryByText("note covers task")).not.toBeInTheDocument());
    expect(screen.getByText("(no note)")).toBeInTheDocument();
  });

  it("mini: the count and the first notes, with no buttons", async () => {
    await showPanel("papercuts", "mini", hub([cut(1, "first note"), cut(2, null)]));
    expect(await screen.findByText("2 logged")).toBeInTheDocument();
    expect(screen.getByText("first note, (no note)")).toBeInTheDocument();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("medium: dismissing in one copy removes the row from the other copy too", async () => {
    const { fetched } = await showPanelPair("papercuts", hub([cut(1, "note covers task"), cut(2, "other")]));
    await userEvent.click((await screen.findAllByRole("button", { name: "Dismiss" }))[0]!);
    await waitFor(() => expect(screen.queryAllByText("note covers task")).toHaveLength(0));
    expect(fetched).toHaveBeenCalledWith("/papercuts/1/dismiss", expect.objectContaining({ method: "POST" }));
    expect(screen.getAllByText("other")).toHaveLength(2);
  });

  it("keeps the row and shows an error when dismissing fails", async () => {
    await showPanel("papercuts", "full", hub([cut(1, "x")], true));
    fireEvent.click(await screen.findByRole("button", { name: "Dismiss" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("HTTP 403");
    expect(screen.getByText("x")).toBeInTheDocument();
  });

  it("draws nothing when empty or when the hub refuses", async () => {
    const empty = await showPanel("papercuts", "full", { "/papercuts": () => json([]) });
    await vi.waitFor(() => expect(empty.fetched).toHaveBeenCalled());
    expect(screen.queryByRole("heading", { name: "Papercuts" })).toBeNull();
    const refused = await showPanel("papercuts", "full", { "/papercuts": () => json({}, 403) });
    await vi.waitFor(() => expect(refused.fetched).toHaveBeenCalled());
    expect(screen.queryByRole("heading", { name: "Papercuts" })).toBeNull();
  });
});
