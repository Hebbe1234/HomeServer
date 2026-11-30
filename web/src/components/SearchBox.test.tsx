import { act, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { SearchBox } from "./SearchBox";

const ANSWER = {
  query: "milk",
  total: 2,
  groups: [
    {
      source: "todoist",
      total: 1,
      results: [{ ref: "task:1", title: "Buy milk", snippet: "Buy <mark>milk</mark> &amp; eggs", day: "2026-11-25", page: null }],
    },
    {
      source: "library",
      total: 1,
      results: [{ ref: "loan:2", title: "Milk book", snippet: "<mark>Milk</mark>", day: null, page: "library" }],
    },
  ],
};

beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }));
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

function stub(body: unknown) {
  const f = vi.fn(async () => new Response(JSON.stringify(body)));
  vi.stubGlobal("fetch", f);
  return f;
}

describe("SearchBox", () => {
  it("shows grouped results after a debounce, one request", async () => {
    const f = stub(ANSWER);
    render(<SearchBox />);
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    await user.type(screen.getByRole("searchbox"), "milk");
    expect(f).not.toHaveBeenCalled();
    await act(() => vi.advanceTimersByTimeAsync(400));
    expect(f).toHaveBeenCalledTimes(1);
    expect(await screen.findByRole("region", { name: "todoist" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "library" })).toBeInTheDocument();
    expect(screen.getByText("2026-11-25")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Milk book/ })).toHaveAttribute("href", "#/s/library");
  });

  it("shows a no-hit state", async () => {
    stub({ query: "zzz", total: 0, groups: [] });
    render(<SearchBox />);
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "zzz" } });
    await act(() => vi.advanceTimersByTimeAsync(400));
    expect(await screen.findByText(/No results for/)).toBeInTheDocument();
  });

  it("shows an error state", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("x", { status: 500 })));
    render(<SearchBox />);
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "zzz" } });
    await act(() => vi.advanceTimersByTimeAsync(400));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
  });

  it("does not search for one character", async () => {
    const f = stub(ANSWER);
    render(<SearchBox />);
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "m" } });
    await act(() => vi.advanceTimersByTimeAsync(400));
    expect(f).not.toHaveBeenCalled();
  });

  it("focuses on / and clears on Escape", async () => {
    stub(ANSWER);
    render(<SearchBox />);
    const box = screen.getByRole("searchbox");
    fireEvent.keyDown(document.body, { key: "/" });
    expect(box).toHaveFocus();
    fireEvent.change(box, { target: { value: "milk" } });
    await act(() => vi.advanceTimersByTimeAsync(400));
    await screen.findByRole("region", { name: "todoist" });
    fireEvent.keyDown(box, { key: "Escape" });
    expect(box).toHaveValue("");
    expect(screen.queryByRole("region", { name: "todoist" })).toBeNull();
  });
});
