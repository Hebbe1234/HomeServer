import { renderHook, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { useGuest } from "./useGuest";

afterEach(() => vi.unstubAllGlobals());

function answer(active: boolean) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify({ active, reason: null, until: null }))),
  );
}

describe("useGuest", () => {
  it("fails closed until the first answer arrives", () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {})));
    const { result } = renderHook(() => useGuest());
    expect(result.current.guestOn).toBe(true);
    expect(result.current.shown("budget")).toBe(false);
    expect(result.current.shown("clock")).toBe(true);
  });

  it("shows private cards once the hub says guest mode is off", async () => {
    answer(false);
    const { result } = renderHook(() => useGuest());
    await waitFor(() => expect(result.current.guestOn).toBe(false));
    expect(result.current.shown("budget")).toBe(true);
  });

  it("stays on when the hub says guest mode is on", async () => {
    answer(true);
    const { result } = renderHook(() => useGuest());
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(result.current.guestOn).toBe(true);
    expect(result.current.shown("budget")).toBe(false);
  });

  it("stays on when the request fails", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("no", { status: 500 })));
    const { result } = renderHook(() => useGuest());
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(result.current.guestOn).toBe(true);
  });
});
