import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { buildIdFromHtml, useAutoReload } from "./useAutoReload";

const page = (script: string) =>
  `<!doctype html><html><body><div id="root"></div><script type="module" crossorigin src="/assets/${script}"></script></body></html>`;

const MIN = 60_000;

function setVisibility(state: "visible" | "hidden") {
  Object.defineProperty(document, "visibilityState", {
    value: state,
    configurable: true,
  });
  document.dispatchEvent(new Event("visibilitychange"));
}

async function advance(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-11-24T10:00:00Z"));
  sessionStorage.clear();
  Object.defineProperty(document, "visibilityState", {
    value: "visible",
    configurable: true,
  });
});
afterEach(() => vi.useRealTimers());

function setup(served: () => Promise<string>) {
  const reload = vi.fn();
  const fetchHtml = vi.fn(served);
  const hook = renderHook(() =>
    useAutoReload({ currentBuild: "assets/index-OLD.js", fetchHtml, reload }),
  );
  return { reload, fetchHtml, ...hook };
}

describe("buildIdFromHtml", () => {
  it("reads the hashed module script name", () => {
    expect(buildIdFromHtml(page("index-C7JDJGlN.js"))).toBe(
      "assets/index-C7JDJGlN.js",
    );
  });
  it("is null for anything that is not the app page", () => {
    expect(buildIdFromHtml("<html>502 Bad Gateway</html>")).toBeNull();
    expect(buildIdFromHtml("")).toBeNull();
  });
});

describe("useAutoReload", () => {
  it("does nothing while the served build is the running build", async () => {
    const { reload, fetchHtml } = setup(async () => page("index-OLD.js"));
    await advance(6 * MIN);
    expect(fetchHtml).toHaveBeenCalledTimes(1);
    await advance(10 * MIN);
    expect(fetchHtml.mock.calls.length).toBeGreaterThan(1);
    expect(reload).not.toHaveBeenCalled();
  });

  it("reloads after the quiet period when a different build is served", async () => {
    const { reload } = setup(async () => page("index-NEW.js"));
    await advance(5 * MIN - 10_000);
    document.dispatchEvent(new Event("touchstart"));
    await advance(10_000 + 100); // detected now, but the last input was 10 s ago
    expect(reload).not.toHaveBeenCalled();
    await advance(21_000);
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("waits while there was input in the last 30 seconds", async () => {
    const { reload } = setup(async () => page("index-NEW.js"));
    await advance(5 * MIN - 10_000);
    document.dispatchEvent(new Event("pointerdown"));
    await advance(10_000 + 100 + 10_000); // 20 s after the input: still too soon
    expect(reload).not.toHaveBeenCalled();
    document.dispatchEvent(new Event("keydown")); // more input resets the wait
    await advance(25_000);
    expect(reload).not.toHaveBeenCalled();
    await advance(10_000);
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("reloads at once when the tab is hidden", async () => {
    const { reload } = setup(async () => page("index-NEW.js"));
    await advance(5 * MIN - 5_000);
    document.dispatchEvent(new Event("keydown")); // someone is active, so it waits
    await advance(5_100);
    expect(reload).not.toHaveBeenCalled();
    await act(async () => setVisibility("hidden"));
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("checks again when the tab becomes visible", async () => {
    const { fetchHtml } = setup(async () => page("index-OLD.js"));
    await act(async () => setVisibility("hidden"));
    await act(async () => setVisibility("visible"));
    await advance(0);
    expect(fetchHtml).toHaveBeenCalledTimes(1);
  });

  it("does not check while the tab stays hidden", async () => {
    const { fetchHtml } = setup(async () => page("index-OLD.js"));
    await act(async () => setVisibility("hidden"));
    await advance(20 * MIN);
    expect(fetchHtml).not.toHaveBeenCalled();
  });

  it.each([
    ["a failing request", async () => Promise.reject(new Error("down"))],
    ["a non-HTML answer", async () => "502 Bad Gateway"],
    [
      "an HTML page without the app script",
      async () => "<html><body>maintenance</body></html>",
    ],
  ])("never reloads on %s", async (_name, served) => {
    const { reload } = setup(served);
    await advance(20 * MIN);
    expect(reload).not.toHaveBeenCalled();
  });

  it("reloads at most once in 10 minutes, even if the check keeps misreading", async () => {
    sessionStorage.setItem(
      "homeserver.lastAutoReload",
      String(Date.now() - 2 * MIN),
    );
    const { reload } = setup(async () => page("index-NEW.js"));
    await advance(5 * MIN + 100 + 31_000);
    expect(reload).not.toHaveBeenCalled(); // 7.5 min since the last reload
    await advance(5 * MIN);
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("records the reload time so the guard survives the reload", async () => {
    const { reload } = setup(async () => page("index-NEW.js"));
    await advance(5 * MIN + 31_000 + 100);
    expect(reload).toHaveBeenCalled();
    expect(
      Number(sessionStorage.getItem("homeserver.lastAutoReload")),
    ).toBeGreaterThan(Date.now() - 60_000);
  });

  it("stops after unmount", async () => {
    const { fetchHtml, unmount } = setup(async () => page("index-OLD.js"));
    unmount();
    await advance(20 * MIN);
    expect(fetchHtml).not.toHaveBeenCalled();
  });

  it("is disabled when the running build is unknown (dev server)", async () => {
    const fetchHtml = vi.fn(async () => page("index-NEW.js"));
    const reload = vi.fn();
    renderHook(() => useAutoReload({ currentBuild: null, fetchHtml, reload }));
    await advance(20 * MIN);
    expect(fetchHtml).not.toHaveBeenCalled();
  });
});
