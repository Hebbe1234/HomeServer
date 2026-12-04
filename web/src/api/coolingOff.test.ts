import { afterEach, describe, expect, it, vi } from "vitest";

import { addWish, answerWish, fetchWishes } from "./coolingOff";

const wish = { id: 1, name: "Kindle", price: 1099, link: null, decide_on: "2026-12-18", due: false, outcome: null };

function serve(body: unknown, status = 200) {
  const fn = vi.fn(async () => new Response(JSON.stringify(body), { status }));
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => vi.unstubAllGlobals());

describe("cooling-off api", () => {
  it("loads the drawer", async () => {
    serve({ cooling_off_days: 14, saved_total: 5, open: [wish], decided: [] });
    expect((await fetchWishes()).open[0]?.name).toBe("Kindle");
  });

  it("rejects a body that is not a drawer", async () => {
    serve({ groups: [] });
    await expect(fetchWishes()).rejects.toThrow();
  });

  it("posts a new item and an answer", async () => {
    const fn = serve(wish, 201);
    await addWish({ name: "Kindle", price: 1099 });
    expect(fn).toHaveBeenCalledWith("/cooling-off", expect.objectContaining({ method: "POST", body: '{"name":"Kindle","price":1099}' }));
    await answerWish(1, "wait");
    expect(fn).toHaveBeenLastCalledWith("/cooling-off/1/answer", expect.objectContaining({ body: '{"answer":"wait"}' }));
  });

  it("rejects on a non-2xx answer such as 409", async () => {
    serve({ detail: "already decided" }, 409);
    await expect(answerWish(1, "buy")).rejects.toThrow("409");
  });
});
