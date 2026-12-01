import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { TrackedCard } from "../components/TrackedCard";
import { resetCardEvents } from "./useCardEvents";

type Callback = (entries: Partial<IntersectionObserverEntry>[]) => void;
let callbacks: Callback[] = [];

class FakeObserver {
  constructor(cb: Callback) {
    callbacks.push(cb);
  }
  observe(): void {}
  disconnect(): void {}
  unobserve(): void {}
}

function visible(ratio: number): void {
  act(() => {
    for (const cb of callbacks)
      cb([{ isIntersecting: ratio > 0, intersectionRatio: ratio }]);
  });
}

function sent(
  fetchMock: ReturnType<typeof vi.fn>,
): { card: string; kind: string }[] {
  return fetchMock.mock.calls.flatMap(
    (call) => JSON.parse(call[1].body as string).events,
  );
}

describe("useCardEvents", () => {
  let fetchMock: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    vi.useFakeTimers();
    callbacks = [];
    resetCardEvents();
    fetchMock = vi.fn().mockResolvedValue({ ok: true });
    vi.stubGlobal("fetch", fetchMock);
    vi.stubGlobal("IntersectionObserver", FakeObserver);
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("sends nothing for a dwell under one second", () => {
    render(<TrackedCard id="price">x</TrackedCard>);
    visible(0.8);
    act(() => vi.advanceTimersByTime(900));
    visible(0);
    act(() => vi.advanceTimersByTime(60_000));
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("sends one view after more than a second, once per page load", () => {
    const { unmount } = render(<TrackedCard id="price">x</TrackedCard>);
    visible(0.8);
    act(() => vi.advanceTimersByTime(1100));
    visible(0);
    visible(0.9);
    act(() => vi.advanceTimersByTime(2000));
    act(() => vi.advanceTimersByTime(30_000));
    expect(sent(fetchMock)).toEqual([
      expect.objectContaining({ card: "price", kind: "view" }),
    ]);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock.mock.calls[0]?.[1].keepalive).toBe(true);
    unmount();
  });

  it("needs at least half the card visible", () => {
    render(<TrackedCard id="price">x</TrackedCard>);
    visible(0.3);
    act(() => vi.advanceTimersByTime(5000));
    act(() => vi.advanceTimersByTime(30_000));
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("sends a tap and batches it with views into one request", () => {
    render(
      <>
        <TrackedCard id="price">price</TrackedCard>
        <TrackedCard id="sky">sky</TrackedCard>
      </>,
    );
    fireEvent.click(screen.getByText("price"));
    fireEvent.click(screen.getByText("sky"));
    expect(fetchMock).not.toHaveBeenCalled();
    act(() => vi.advanceTimersByTime(30_000));
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(sent(fetchMock)).toEqual([
      expect.objectContaining({ card: "price", kind: "tap" }),
      expect.objectContaining({ card: "sky", kind: "tap" }),
    ]);
  });

  it("flushes when the tab is hidden and records nothing while hidden", () => {
    render(<TrackedCard id="price">price</TrackedCard>);
    fireEvent.click(screen.getByText("price"));
    Object.defineProperty(document, "visibilityState", {
      value: "hidden",
      configurable: true,
    });
    document.dispatchEvent(new Event("visibilitychange"));
    expect(fetchMock).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByText("price"));
    visible(1);
    act(() => vi.advanceTimersByTime(60_000));
    expect(fetchMock).toHaveBeenCalledTimes(1);
    Object.defineProperty(document, "visibilityState", {
      value: "visible",
      configurable: true,
    });
  });

  it("drops failures silently", async () => {
    fetchMock.mockRejectedValue(new Error("offline"));
    render(<TrackedCard id="price">price</TrackedCard>);
    fireEvent.click(screen.getByText("price"));
    await act(async () => {
      vi.advanceTimersByTime(30_000);
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("sends at most 50 events per flush", () => {
    render(<TrackedCard id="price">price</TrackedCard>);
    for (let i = 0; i < 80; i++) fireEvent.click(screen.getByText("price"));
    act(() => vi.advanceTimersByTime(30_000));
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(sent(fetchMock)).toHaveLength(50);
  });
});
