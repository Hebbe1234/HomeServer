import { afterEach, describe, expect, it, vi } from "vitest";

import { completeTask } from "./complete";

afterEach(() => vi.unstubAllGlobals());

function answer(status: number) {
  const fetchMock = vi.fn(async () => new Response("{}", { status }));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("completeTask", () => {
  it("posts to the hub and reports success", async () => {
    const fetchMock = answer(200);
    await expect(completeTask("a/b 1")).resolves.toBe("completed");
    expect(fetchMock).toHaveBeenCalledWith(
      "/tasks/a%2Fb%201/complete",
      expect.objectContaining({ method: "POST" }),
    );
  });

  it("treats 404 as already done", async () => {
    answer(404);
    await expect(completeTask("1")).resolves.toBe("already-done");
  });

  it.each([502, 503, 500])("fails on HTTP %i", async (status) => {
    answer(status);
    await expect(completeTask("1")).rejects.toThrow();
  });

  it("fails when the hub cannot be reached", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => Promise.reject(new TypeError("down"))),
    );
    await expect(completeTask("1")).rejects.toThrow();
  });
});
