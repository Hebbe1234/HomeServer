import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { shared } from "./shared";

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

/** A request that is answered by hand, one entry per time it was sent. */
function byHand() {
  const sent: { answer: (v: string) => void; fail: () => void }[] = [];
  const request = shared<string>(
    () => new Promise<string>((resolve, reject) => sent.push({ answer: resolve, fail: () => reject(new Error("down")) })),
  );
  return { sent, request };
}

const pass = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));

describe("shared", () => {
  it("counts a request with no answer after 20 s as failed and asks again", async () => {
    const { sent, request } = byHand();
    const outcome = renderHook(() => request.useOutcome());
    const failed = vi.fn();
    request.load().catch(failed);
    await pass(19_999);
    request.load().catch(() => {});
    expect(sent).toHaveLength(1);
    expect(failed).not.toHaveBeenCalled();
    await pass(1);
    expect(failed).toHaveBeenCalled();
    expect(outcome.result.current.failed).toBe(true);
    const next = request.load();
    expect(sent).toHaveLength(2);
    sent[0]?.answer("late");
    sent[1]?.answer("good");
    await pass(0);
    await expect(next).resolves.toBe("good");
    expect(outcome.result.current.value).toBe("good");
  });

  it.each(["answer", "fail"] as const)("keeps a forgotten request out of the outcome (%s)", async (how) => {
    const { sent, request } = byHand();
    const outcome = renderHook(() => request.useOutcome());
    request.load().catch(() => {});
    request.forget();
    sent[0]?.[how]("before the change");
    await pass(0);
    expect(outcome.result.current).toEqual({ value: null, failed: false });
  });
});
