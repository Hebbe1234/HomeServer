import { act, cleanup, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { MAX_DAY_OFFSET } from "../components/DayNav";
import { PageData, useDay, useSectionGuest, useSectionNow, useTodayData } from "./PageData";
import { fakeHub, json, settle, today } from "./testHub";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const wrapper = ({ children }: { children: ReactNode }) => <PageData needsToday>{children}</PageData>;

describe("PageData", () => {
  it("follows the day offset, without showing another day's items", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 11, 29, 12));
    const hub = fakeHub({
      "/today": (url) => json(today(new URL(url, "http://hub").searchParams.get("date") ?? "2026-12-29")),
    });
    const seen: (string | undefined)[] = [];
    const { result } = renderHook(
      () => {
        const day = { day: useDay(), data: useTodayData().data, now: useSectionNow() };
        seen.push(`${day.day.offset}:${day.data?.date}`);
        return day;
      },
      { wrapper },
    );
    await settle();
    expect(result.current.data?.date).toBe("2026-12-29");
    expect(hub.mock.calls.some(([url]) => url === "/today")).toBe(true);
    act(() => result.current.day.setOffset(3));
    await settle();
    expect(result.current.data?.date).toBe("2027-01-01");
    expect(seen).not.toContain("3:2026-12-29");
    act(() => result.current.day.setOffset(99));
    await settle();
    expect(result.current.day.offset).toBe(MAX_DAY_OFFSET);
    act(() => result.current.day.setOffset(-1));
    await settle();
    expect(result.current.day.offset).toBe(0);
  });

  it("is offset 0 and no today outside a page", () => {
    const { result } = renderHook(() => ({ day: useDay(), today: useTodayData() }));
    expect(result.current.day.offset).toBe(0);
    expect(result.current.today.data).toBeNull();
    expect(result.current.today.loading).toBe(false);
  });

  it("an older guest answer does not undo a toggle", async () => {
    let answer: (r: Response) => void = () => {};
    fakeHub({
      "/guest-mode": () => new Promise<Response>((resolve) => (answer = resolve)),
      "POST /guest-mode": () => json({ active: true, reason: "manual", until: null }),
    });
    const { result } = renderHook(() => useSectionGuest(), { wrapper });
    expect(result.current).toMatchObject({ known: false, guestOn: true });
    await act(async () => result.current.toggle(true));
    await act(async () => answer(json({ active: false, reason: null, until: null })));
    await settle();
    expect(result.current).toMatchObject({ known: true, guestOn: true });
  });
});

describe("useSectionGuest", () => {
  it("remembers that guest status has been known once it is lost", async () => {
    let status = 200;
    fakeHub({ "/guest-mode": () => json({ active: false, reason: null, until: null }, status) });
    const { result } = renderHook(() => useSectionGuest(), { wrapper });
    expect(result.current.wasKnown).toBe(false);
    await settle();
    expect(result.current.wasKnown).toBe(true);
    status = 500;
    act(() => void document.dispatchEvent(new Event("visibilitychange")));
    await settle();
    expect(result.current).toMatchObject({ known: false, guestOn: true, wasKnown: true });
  });
});
