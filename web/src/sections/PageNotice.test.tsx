import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { PageNotice } from "./PageNotice";
import { shared } from "./shared";

const MIN = 60_000;

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date(2026, 11, 29, 14, 30));
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

async function setup(pollMs: number) {
  let up = true;
  const request = shared<string[]>(() => (up ? Promise.resolve([]) : Promise.reject(new Error("down"))));
  function Notice() {
    return <PageNotice label="Trips" pollMs={pollMs} outcome={request.useOutcome()} isEmpty={(v) => v.length === 0} />;
  }
  render(<Notice />);
  const ask = (ok: boolean) => {
    up = ok;
    return act(async () => {
      await request.load().catch(() => {});
    });
  };
  const wait = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
  await ask(true);
  return { ask, wait };
}

const STALE = "Could not reach Trips, showing the last data from 14:30";

describe("the page's word when later requests fail", () => {
  it.each([
    ["15 minutes, with a short poll", 5 * MIN, 15 * MIN],
    ["two polls, with a long one", 30 * MIN, 60 * MIN],
  ])("comes after %s", async (_name, pollMs, after) => {
    const { ask, wait } = await setup(pollMs);
    expect(screen.getByText("Nothing here yet")).toBeInTheDocument();
    await wait(MIN);
    await ask(false);
    await wait(after - MIN);
    await ask(false);
    expect(screen.queryByRole("alert")).toBeNull();
    // No further request is needed for it to appear.
    await wait(MIN);
    expect(screen.getByRole("alert")).toHaveTextContent(STALE);
    expect(screen.queryByText("Nothing here yet")).toBeNull();
    await ask(true);
    expect(screen.queryByRole("alert")).toBeNull();
    // A new outage is measured from its own start.
    await ask(false);
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
