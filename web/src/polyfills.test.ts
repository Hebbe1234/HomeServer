import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { installPolyfills } from "./polyfills";

// Old phones lack these; without them every loader throws before it sends its request.
describe("installPolyfills", () => {
  const any = AbortSignal.any;
  const timeout = AbortSignal.timeout;
  const statics = AbortSignal as unknown as Record<string, unknown>;

  beforeEach(() => {
    statics.any = undefined;
    statics.timeout = undefined;
    vi.useFakeTimers();
    installPolyfills();
  });
  afterEach(() => {
    vi.useRealTimers();
    statics.any = any;
    statics.timeout = timeout;
  });

  it("aborts a timeout signal after the given time", () => {
    const signal = AbortSignal.timeout(1000);
    vi.advanceTimersByTime(999);
    expect(signal.aborted).toBe(false);
    vi.advanceTimersByTime(1);
    expect(signal.aborted).toBe(true);
    expect((signal.reason as DOMException).name).toBe("TimeoutError");
  });

  it("aborts a combined signal when any input aborts, with its reason", () => {
    const first = new AbortController();
    const second = new AbortController();
    const combined = AbortSignal.any([first.signal, second.signal]);
    expect(combined.aborted).toBe(false);
    second.abort("enough");
    expect(combined.aborted).toBe(true);
    expect(combined.reason).toBe("enough");
  });

  it("is already aborted when an input already is", () => {
    const done = new AbortController();
    done.abort("old");
    expect(AbortSignal.any([new AbortController().signal, done.signal]).reason).toBe("old");
  });
});

describe("installPolyfills on Chrome 83", () => {
  const at = Array.prototype.at;
  const arrays = Array.prototype as unknown as Record<string, unknown>;
  afterEach(() => {
    arrays.at = at;
  });

  it("adds Array.prototype.at, without making it enumerable", () => {
    delete arrays.at;
    installPolyfills();
    expect([1, 2, 3].at(-1)).toBe(3);
    expect([1, 2, 3].at(0)).toBe(1);
    expect([1].at(5)).toBeUndefined();
    expect(Object.keys(Array.prototype)).not.toContain("at");
  });
});
