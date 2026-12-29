import { act, cleanup, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { defaultLayout, setAlways, type LayoutDoc } from "../sections/layout";
import { docOf, fake, fakeHub, hubDoc, json, place, settle } from "../sections/testHub";
import { LayoutProvider, useLayout, useLayoutActions } from "./useLayout";

const catalog = [fake("a"), fake("b")];
const wrapper = ({ children }: { children: ReactNode }) => <LayoutProvider catalog={catalog}>{children}</LayoutProvider>;
const hook = () => renderHook(() => ({ ...useLayout(), ...useLayoutActions() }), { wrapper });

const ab = docOf({ home: [place("a"), place("b")] }, ["a", "b"]);
const ba = docOf({ home: [place("b"), place("a")] }, ["a", "b"]);
const onlyB = docOf({ home: [place("b")] }, ["a", "b"]);
const order = (doc: LayoutDoc) => (doc.areas.home ?? []).map((p) => p.section).join("");
const answer = (doc: LayoutDoc, version: number) => json({ version, doc, can_undo: true });

/** A route whose answers the test gives by hand. */
function held() {
  const waiting: ((r: Response) => void)[] = [];
  const bodies: { base_version: number | null; doc?: LayoutDoc }[] = [];
  const handler = (_url: string, init?: RequestInit) => {
    if (typeof init?.body === "string") bodies.push(JSON.parse(init.body));
    return new Promise<Response>((resolve) => waiting.push(resolve));
  };
  const give = async (response: Response) => {
    await act(async () => waiting.shift()?.(response));
    await settle();
  };
  return { handler, give, bodies, waiting };
}

beforeEach(() => localStorage.setItem("homeserver.adminToken", "secret"));
afterEach(() => {
  cleanup();
  localStorage.clear();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("useLayout", () => {
  it("falls back to the device copy, then the default", async () => {
    fakeHub({ "/ui/layout": () => json({}, 500) });
    localStorage.setItem("homeserver.layout", JSON.stringify(ba));
    const device = hook();
    expect(device.result.current.source).toBe("device");
    expect(order(device.result.current.doc)).toBe("ba");
    await settle();
    expect(device.result.current.source).toBe("device");
    device.unmount();
    for (const bad of ["{not json", "null", '{"areas":[]}', JSON.stringify({ ...ab, areas: { home: [1] } })]) {
      localStorage.setItem("homeserver.layout", bad);
      const none = hook();
      expect(none.result.current.source).toBe("default");
      expect(none.result.current.doc).toEqual(defaultLayout(catalog));
      await settle();
      none.unmount();
    }
  });

  it("uses the hub and keeps a device copy; a bad hub document means the default", async () => {
    fakeHub({ "/ui/layout": hubDoc(ba, 4, true) });
    const good = hook();
    await settle();
    expect(good.result.current).toMatchObject({ source: "hub", version: 4, canUndo: true });
    expect(order(good.result.current.doc)).toBe("ba");
    expect(JSON.parse(localStorage.getItem("homeserver.layout") ?? "")).toEqual(ba);
    good.unmount();
    fakeHub({ "/ui/layout": () => json({ version: 5, doc: { pages: 3 }, can_undo: false }) });
    const bad = hook();
    await settle();
    expect(bad.result.current.doc).toEqual(defaultLayout(catalog));
  });

  it("merges every document with the catalog", async () => {
    fakeHub({ "/ui/layout": hubDoc(docOf({ home: [place("a")] }, ["a"])) });
    const { result } = hook();
    await settle();
    expect(order(result.current.doc)).toBe("ab");
  });

  it("polls every minute and keeps what is shown when that fails", async () => {
    vi.useFakeTimers();
    let n = 0;
    fakeHub({ "/ui/layout": () => (++n === 1 ? answer(ab, 1) : n === 2 ? answer(ba, 2) : json({}, 500)) });
    const { result } = hook();
    await act(async () => {});
    expect(order(result.current.doc)).toBe("ab");
    await act(async () => vi.advanceTimersByTimeAsync(60_000));
    expect(order(result.current.doc)).toBe("ba");
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    expect(n).toBe(3);
    expect(order(result.current.doc)).toBe("ba");
  });

  it("saves one at a time, each on the version just returned, showing the change at once", async () => {
    const put = held();
    const hub = fakeHub({ "/ui/layout": hubDoc(ab, 1), "PUT /admin/layout": put.handler });
    const { result } = hook();
    await settle();
    let second: Promise<void> = Promise.resolve();
    let first: Promise<void> = Promise.resolve();
    act(() => {
      first = result.current.save(ba);
      second = result.current.save(onlyB);
    });
    await settle();
    expect(order(result.current.doc)).toBe("b");
    expect(put.waiting).toHaveLength(1);
    await put.give(answer(ba, 2));
    expect(order(result.current.doc)).toBe("b");
    await put.give(answer(onlyB, 3));
    await Promise.all([first, second]);
    expect(put.bodies.map((b) => b.base_version)).toEqual([1, 2]);
    expect(result.current.version).toBe(3);
    const init = hub.mock.calls.find(([, i]) => i?.method === "PUT")?.[1];
    expect(init?.headers).toMatchObject({ "X-Admin-Token": "secret" });
  });

  it("a poll that started before a save does not overwrite it", async () => {
    const get = held();
    fakeHub({ "/ui/layout": get.handler, "PUT /admin/layout": () => answer(ba, 2) });
    const { result } = hook();
    await act(async () => result.current.save(ba));
    await get.give(answer(ab, 1));
    expect(order(result.current.doc)).toBe("ba");
    expect(result.current.version).toBe(2);
  });

  it("goes back to the last saved document when a save fails, dropping what was queued", async () => {
    const put = held();
    fakeHub({ "/ui/layout": hubDoc(ab, 1), "PUT /admin/layout": put.handler });
    const { result } = hook();
    await settle();
    const failed: unknown[] = [];
    act(() => {
      result.current.save(ba).catch((e: unknown) => failed.push(e));
      result.current.save(onlyB).catch((e: unknown) => failed.push(e));
    });
    await settle();
    await put.give(json({ detail: "disk full" }, 500));
    expect(failed.map((e) => (e as Error).message)).toEqual(["disk full", expect.stringMatching(/earlier change/)]);
    expect(put.bodies).toHaveLength(1);
    expect(order(result.current.doc)).toBe("ab");
  });

  it("a conflict reloads the current arrangement", async () => {
    let n = 0;
    fakeHub({
      "/ui/layout": () => (++n === 1 ? answer(ab, 1) : answer(onlyB, 7)),
      "PUT /admin/layout": () => json({ detail: "The layout has changed; reload it" }, 409),
    });
    const { result } = hook();
    await settle();
    let error: unknown;
    await act(async () => result.current.save(ba).catch((e: unknown) => (error = e)));
    expect((error as Error).message).toMatch(/changed/);
    expect(order(result.current.doc)).toBe("b");
    expect(result.current.version).toBe(7);
  });

  it("undoes on the newest version, back to the default", async () => {
    const bodies: unknown[] = [];
    fakeHub({
      "/ui/layout": hubDoc(ab, 1),
      "PUT /admin/layout": () => answer(ba, 2),
      "POST /admin/layout/undo": (_url, init) => {
        bodies.push(JSON.parse(String(init?.body)));
        return json({ version: null, doc: null, can_undo: false });
      },
    });
    const { result } = hook();
    await settle();
    await act(async () => {
      const saved = result.current.save(setAlways(ba, "home", "a", true));
      const undone = result.current.undo();
      await Promise.all([saved, undone]);
    });
    expect(bodies).toEqual([{ base_version: 2 }]);
    expect(result.current.version).toBeNull();
    expect(result.current.doc).toEqual(defaultLayout(catalog));
    expect(localStorage.getItem("homeserver.layout")).toBeNull();
    await act(async () => {
      await expect(result.current.undo()).rejects.toThrow("Nothing to undo");
    });
  });

  it("an undo with nothing to undo does not drop the save behind it", async () => {
    const hub = fakeHub({
      "/ui/layout": hubDoc(ab, 1),
      "POST /admin/layout/undo": () => json({ detail: "Nothing to undo" }, 409),
      "PUT /admin/layout": () => answer(ba, 2),
    });
    const { result } = hook();
    await settle();
    await act(async () => {
      const undone = expect(result.current.undo()).rejects.toThrow("Nothing to undo");
      await Promise.all([undone, result.current.save(ba)]);
    });
    expect(order(result.current.doc)).toBe("ba");
    expect(hub.mock.calls.filter(([url]) => url === "/ui/layout")).toHaveLength(1);
  });

  it("the same when nothing was ever saved", async () => {
    fakeHub({ "PUT /admin/layout": () => answer(ba, 1) });
    const { result } = hook();
    await settle();
    await act(async () => {
      const undone = expect(result.current.undo()).rejects.toThrow("Nothing to undo");
      await Promise.all([undone, result.current.save(ba)]);
    });
    expect(order(result.current.doc)).toBe("ba");
  });

  it("saves again after a failed save", async () => {
    let n = 0;
    fakeHub({
      "/ui/layout": hubDoc(ab, 1),
      "PUT /admin/layout": () => (++n === 1 ? json({}, 500) : answer(onlyB, 2)),
    });
    const { result } = hook();
    await settle();
    await act(async () => {
      await expect(result.current.save(ba)).rejects.toThrow();
    });
    await act(async () => result.current.save(onlyB));
    expect(order(result.current.doc)).toBe("b");
    expect(result.current.version).toBe(2);
  });

  it("drops a save made while a conflict reload is running, and takes the next one", async () => {
    const get = held();
    const put = held();
    fakeHub({ "/ui/layout": get.handler, "PUT /admin/layout": put.handler });
    const { result } = hook();
    await get.give(answer(ab, 1));
    const failed: string[] = [];
    const note = (e: unknown) => void failed.push((e as Error).message);
    act(() => void result.current.save(ba).catch(note));
    await settle();
    await put.give(json({ detail: "The layout has changed; reload it" }, 409));
    act(() => void result.current.save(ba).catch(note));
    await get.give(answer(onlyB, 7));
    expect(failed).toEqual([expect.stringMatching(/changed/), expect.stringMatching(/earlier change/)]);
    expect(put.bodies).toHaveLength(1);
    expect(order(result.current.doc)).toBe("b");
    act(() => void result.current.save(ab));
    await settle();
    await put.give(answer(ab, 8));
    expect(put.bodies[1]?.base_version).toBe(7);
    expect(result.current.version).toBe(8);
  });

  it("rejects a save without an admin token and shows the saved document again", async () => {
    localStorage.removeItem("homeserver.adminToken");
    fakeHub({ "/ui/layout": hubDoc(ab, 1) });
    const { result } = hook();
    await settle();
    await act(async () => {
      await expect(result.current.save(ba)).rejects.toMatchObject({ kind: "missing-token" });
    });
    expect(order(result.current.doc)).toBe("ab");
  });
});
