import { afterEach, describe, expect, it, vi } from "vitest";

import { buryTask, fetchGraveyard } from "./graveyard";

afterEach(() => vi.unstubAllGlobals());

function answer(status: number, body: unknown = {}) {
  const fetchMock = vi.fn(
    async () => new Response(JSON.stringify(body), { status }),
  );
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("fetchGraveyard", () => {
  it("keeps tasks and label rates, dropping malformed entries", async () => {
    answer(200, {
      tasks: [
        { id: "1", content: "Fix bike", postponements: 4, labels: ["home"] },
        { id: 2 },
      ],
      by_label: [{ key: "home", rate: 2.5, tasks: 2 }, "x"],
    });
    await expect(fetchGraveyard()).resolves.toEqual({
      tasks: [
        { id: "1", content: "Fix bike", postponements: 4, labels: ["home"] },
      ],
      by_label: [{ key: "home", rate: 2.5 }],
    });
  });

  it("rejects on a hub error", async () => {
    answer(404);
    await expect(fetchGraveyard()).rejects.toThrow();
  });
});

describe("buryTask", () => {
  it("posts to the bury endpoint", async () => {
    const fetchMock = answer(200);
    await expect(buryTask("a/b")).resolves.toBe("buried");
    expect(fetchMock).toHaveBeenCalledWith(
      "/tasks/a%2Fb/bury",
      expect.objectContaining({ method: "POST" }),
    );
  });

  it("treats 404 as already gone and fails on other errors", async () => {
    answer(404);
    await expect(buryTask("1")).resolves.toBe("already-gone");
    answer(502);
    await expect(buryTask("1")).rejects.toThrow();
  });
});
