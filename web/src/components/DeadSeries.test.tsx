import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import DeadSeries from "./DeadSeries";

const cand = (id: string) => ({
  series_id: id,
  name: `Series ${id}`,
  bad: 3,
  window: 5,
  last_held: "2026-11-20T18:00:00+00:00",
  evidence: `Series ${id}: 3 of the last 5 cancelled, last held 3 weeks ago`,
});

afterEach(() => vi.unstubAllGlobals());

describe("DeadSeries", () => {
  it("shows each candidate with its evidence and the three answers", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify({ candidates: [cand("a"), cand("b")] }))),
    );
    render(<DeadSeries />);
    expect(await screen.findByRole("heading", { name: "Series going quiet" })).toBeInTheDocument();
    expect(screen.getByText(/Series a: 3 of the last 5 cancelled/)).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Keep" })).toHaveLength(2);
    expect(screen.getAllByRole("button", { name: "Fortnightly" })).toHaveLength(2);
    expect(screen.getAllByRole("button", { name: "End" })).toHaveLength(2);
    expect(screen.getByText("2 going quiet")).toBeInTheDocument();
  });

  it("posts the answer and the card disappears", async () => {
    const fetchMock = vi.fn(async (_url: string, init?: RequestInit) =>
      init?.method === "POST"
        ? new Response(null, { status: 204 })
        : new Response(JSON.stringify({ candidates: [cand("a"), cand("b")] })),
    );
    vi.stubGlobal("fetch", fetchMock);
    render(<DeadSeries />);
    const ends = await screen.findAllByRole("button", { name: "End" });
    fireEvent.click(ends[0]!);
    await waitFor(() => expect(screen.queryByText(/Series a:/)).not.toBeInTheDocument());
    expect(screen.getByText(/Series b:/)).toBeInTheDocument();
    const post = fetchMock.mock.calls.find((c) => c[1]?.method === "POST")!;
    expect(post[0]).toBe("/dead-series/a/answer");
    expect(JSON.parse(post[1]!.body as string)).toEqual({ answer: "end" });
  });

  it("keeps the candidate and says so when the answer fails", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (_url: string, init?: RequestInit) =>
        init?.method === "POST"
          ? new Response("", { status: 502 })
          : new Response(JSON.stringify({ candidates: [cand("a")] })),
      ),
    );
    render(<DeadSeries />);
    fireEvent.click(await screen.findByRole("button", { name: "End" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getByText(/Series a:/)).toBeInTheDocument();
  });

  it("is hidden without candidates or when the hub has no endpoint", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ candidates: [] }))));
    const { container, unmount } = render(<DeadSeries />);
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
    unmount();
    vi.stubGlobal("fetch", vi.fn(async () => new Response("", { status: 404 })));
    const second = render(<DeadSeries />);
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(second.container).toBeEmptyDOMElement();
  });
});
