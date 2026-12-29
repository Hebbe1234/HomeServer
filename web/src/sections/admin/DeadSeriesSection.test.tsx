import { fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { json } from "../testHub";
import { resetHandled } from "../upkeep/handled";
import { showPanel, showPanelPair } from "./panelTestUtil";

afterEach(resetHandled);

const cand = (id: string) => ({
  series_id: id,
  name: `Series ${id}`,
  bad: 3,
  window: 5,
  last_held: "2026-11-20T18:00:00+00:00",
  evidence: `Series ${id}: 3 of the last 5 cancelled, last held 3 weeks ago`,
});

/** A hub that forgets a series once it is answered, as the real one does. */
function stateful(initial: ReturnType<typeof cand>[], failAnswer = false) {
  let list = [...initial];
  return {
    "/dead-series": () => json({ candidates: list }),
    "POST /dead-series/a/answer": () => {
      if (failAnswer) return json({}, 502);
      list = list.filter((c) => c.series_id !== "a");
      return new Response(null, { status: 204 });
    },
    "POST /dead-series/b/answer": () => {
      list = list.filter((c) => c.series_id !== "b");
      return new Response(null, { status: 204 });
    },
  };
}

describe("dead-series", () => {
  it("full: each candidate with its evidence and the three answers", async () => {
    await showPanel("dead-series", "full", stateful([cand("a"), cand("b")]));
    expect(await screen.findByRole("heading", { name: "Series going quiet" })).toBeInTheDocument();
    expect(screen.getByText(/Series a: 3 of the last 5 cancelled/)).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Keep" })).toHaveLength(2);
    expect(screen.getAllByRole("button", { name: "Fortnightly" })).toHaveLength(2);
    expect(screen.getAllByRole("button", { name: "End" })).toHaveLength(2);
    expect(screen.getByText("2 going quiet")).toBeInTheDocument();
    expect(screen.getByLabelText("needs attention")).toBeInTheDocument();
  });

  it("mini: the status and the series names, with no buttons", async () => {
    await showPanel("dead-series", "mini", stateful([cand("a"), cand("b")]));
    expect(await screen.findByText("2 going quiet")).toBeInTheDocument();
    expect(screen.getByText("Series a, Series b")).toBeInTheDocument();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("posts the answer, and the card disappears in every copy", async () => {
    const { fetched } = await showPanelPair("dead-series", stateful([cand("a"), cand("b")]));
    const ends = await screen.findAllByRole("button", { name: "End" });
    fireEvent.click(ends[0]!);
    await waitFor(() => expect(screen.queryByText(/Series a:/)).not.toBeInTheDocument());
    expect(screen.queryAllByText(/Series a:/)).toHaveLength(0);
    expect(screen.getAllByText(/Series b:/)).toHaveLength(2);
    const post = fetched.mock.calls.find((c) => c[1]?.method === "POST")!;
    expect(post[0]).toBe("/dead-series/a/answer");
    expect(JSON.parse(post[1]!.body as string)).toEqual({ answer: "end" });
  });

  it("keeps the candidate and says so when the answer fails", async () => {
    await showPanel("dead-series", "full", stateful([cand("a")], true));
    fireEvent.click(await screen.findByRole("button", { name: "End" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getByText(/Series a:/)).toBeInTheDocument();
  });

  it("draws nothing without candidates, or when the hub has no endpoint", async () => {
    const { fetched } = await showPanel("dead-series", "full", { "/dead-series": () => json({ candidates: [] }) });
    await vi.waitFor(() => expect(fetched).toHaveBeenCalled());
    expect(screen.queryByRole("heading", { name: "Series going quiet" })).toBeNull();
    const missing = await showPanel("dead-series", "full", { "/dead-series": () => json({}, 404) });
    await vi.waitFor(() => expect(missing.fetched).toHaveBeenCalled());
    expect(screen.queryByRole("heading", { name: "Series going quiet" })).toBeNull();
  });
});
