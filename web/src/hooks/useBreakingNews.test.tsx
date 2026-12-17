import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useBreakingNews } from "./useBreakingNews";

const item = (id: string) => ({ id, title: `T ${id}`, link: `https://n.example/${id}`, source: "Avis", published: "2026-12-17T11:53:00Z", minutes_ago: 7 });

let served: string[];
let posts: string[];

beforeEach(() => {
  vi.useFakeTimers();
  served = ["a", "b"];
  posts = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method === "POST") {
        posts.push(url);
        served = served.filter((id) => !url.includes(`/${id}/`));
        return new Response("{}");
      }
      return new Response(JSON.stringify({ items: served.map(item) }));
    }),
  );
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("useBreakingNews", () => {
  it("is null until the hub answers, then lists the items", async () => {
    const { result } = renderHook(() => useBreakingNews());
    expect(result.current.items).toBeNull();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10);
    });
    expect(result.current.items?.map((i) => i.id)).toEqual(["a", "b"]);
  });

  it("dismiss hides the item at once, posts it and stays hidden after a refetch", async () => {
    const { result } = renderHook(() => useBreakingNews());
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10);
    });
    await act(async () => {
      result.current.dismiss("a");
    });
    expect(result.current.items?.map((i) => i.id)).toEqual(["b"]);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(120_000);
    });
    expect(posts).toEqual(["/news/breaking/a/dismiss"]);
    expect(result.current.items?.map((i) => i.id)).toEqual(["b"]);
  });
});
