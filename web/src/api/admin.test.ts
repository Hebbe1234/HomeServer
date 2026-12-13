import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  AdminError,
  approveAndBreakdown,
  clearAdminToken,
  fetchIdeas,
  fetchInboxCount,
  getAdminToken,
  runAction,
  runBulk,
  setAdminToken,
  undoDecision,
  undoLast,
} from "./admin";

beforeEach(() => localStorage.clear());
afterEach(() => vi.unstubAllGlobals());

function answer(status: number, body: unknown = {}) {
  const fetchMock = vi.fn(async () => new Response(JSON.stringify(body), { status }));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("admin token", () => {
  it("is kept in localStorage and can be cleared", () => {
    expect(getAdminToken()).toBeNull();
    setAdminToken("  s3cret ");
    expect(getAdminToken()).toBe("s3cret");
    clearAdminToken();
    expect(getAdminToken()).toBeNull();
  });
});

describe("admin client", () => {
  it("refuses without a token and never calls the hub", async () => {
    const f = answer(200);
    await expect(fetchIdeas()).rejects.toMatchObject({ kind: "missing-token" });
    expect(f).not.toHaveBeenCalled();
  });

  it("sends the token header and returns the ideas", async () => {
    setAdminToken("tok");
    const f = answer(200, { ideas: [{ number: 1 }] });
    await expect(fetchIdeas()).resolves.toEqual([{ number: 1 }]);
    const init = (f.mock.calls as unknown[][])[0]?.[1] as RequestInit;
    expect((init.headers as Record<string, string>)["X-Admin-Token"]).toBe("tok");
    expect((f.mock.calls as unknown[][])[0]?.[0]).toBe("/admin/ideas");
  });

  it("maps 401 to rejected-token, 404 to disabled, 429 to rate-limited", async () => {
    setAdminToken("tok");
    answer(401, { detail: "Invalid or missing admin token" });
    await expect(fetchInboxCount()).rejects.toMatchObject({ kind: "rejected-token" });
    answer(404, { detail: "Not Found" });
    await expect(fetchInboxCount()).rejects.toMatchObject({ kind: "disabled" });
    answer(429, { detail: "GitHub rate limit reached" });
    const err = await fetchInboxCount().catch((e: unknown) => e);
    expect(err).toBeInstanceOf(AdminError);
    expect(err).toMatchObject({ kind: "error", message: "GitHub rate limit reached" });
  });

  it("posts actions with their body", async () => {
    setAdminToken("tok");
    const f = answer(200, { number: 5, action: "reject", labels: [], state: "closed", board_synced: true });
    await runAction(5, "reject", { comment: "no" });
    expect((f.mock.calls as unknown[][])[0]?.[0]).toBe("/admin/ideas/5/reject");
    expect(((f.mock.calls as unknown[][])[0]?.[1] as RequestInit).body).toBe(JSON.stringify({ comment: "no" }));
  });

  it("posts bulk and undo", async () => {
    setAdminToken("tok");
    const f = answer(200, { results: [], succeeded: 0, failed: 0 });
    await runBulk([1, 2], "park");
    expect((f.mock.calls as unknown[][])[0]?.[0]).toBe("/admin/ideas/bulk");
    expect(((f.mock.calls as unknown[][])[0]?.[1] as RequestInit).body).toBe(JSON.stringify({ numbers: [1, 2], action: "park" }));
    await undoLast();
    expect((f.mock.calls as unknown[][])[1]?.[0]).toBe("/admin/undo");
  });
});

describe("approveAndBreakdown", () => {
  beforeEach(() => setAdminToken("tok"));

  it("approves, then forces auto-breakdown on, in that order", async () => {
    const fetchMock = answer(200, { number: 7, action: "x", labels: [], state: "open", board_synced: true });
    await approveAndBreakdown(7);
    const calls = fetchMock.mock.calls as unknown as [string, RequestInit][];
    expect(calls.map(([u]) => u)).toEqual(["/admin/ideas/7/approve", "/admin/ideas/7/auto-breakdown"]);
    expect(JSON.parse(calls[1]?.[1].body as string)).toEqual({ enabled: true });
  });

  it("does not turn breakdown on when the approve fails", async () => {
    const fetchMock = answer(500, { detail: "boom" });
    await expect(approveAndBreakdown(7)).rejects.toBeInstanceOf(AdminError);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("rejects when the breakdown call fails after a successful approve", async () => {
    let n = 0;
    const fetchMock = vi.fn(async () =>
      n++ === 0 ? new Response("{}", { status: 200 }) : new Response(JSON.stringify({ detail: "nope" }), { status: 500 }),
    );
    vi.stubGlobal("fetch", fetchMock);
    await expect(approveAndBreakdown(7)).rejects.toThrow("nope");
  });
});

describe("undoDecision", () => {
  beforeEach(() => setAdminToken("tok"));

  it("stops and fails when the audit rows it pops are not this decision's", async () => {
    let n = 0;
    const replies = [
      { number: 99, action: "reject", labels: [], board_synced: true }, // someone else's row, not auto-breakdown #7
    ];
    const fetchMock = vi.fn(async () => new Response(JSON.stringify(replies[n++] ?? {}), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    await expect(undoDecision("approve", 7)).rejects.toThrow(/did not match/);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("accepts the two rows of an approve in order: auto-breakdown, then approve", async () => {
    const replies = [
      { number: 7, action: "auto-breakdown", labels: [], board_synced: true },
      { number: 7, action: "approve", labels: [], board_synced: true },
    ];
    let n = 0;
    const fetchMock = vi.fn(async () => new Response(JSON.stringify(replies[n++]), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    await undoDecision("approve", 7);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("undoes both steps of an approve", async () => {
    const replies = [
      { number: 7, action: "auto-breakdown", labels: [], board_synced: true },
      { number: 7, action: "approve", labels: [], board_synced: true },
    ];
    let n = 0;
    const fetchMock = vi.fn(async () => new Response(JSON.stringify(replies[n++]), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    await undoDecision("approve", 7);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("undoes one step for park and reject", async () => {
    const fetchMock = answer(200, { number: 7, action: "reject", labels: [], board_synced: true });
    await undoDecision("reject", 7);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});
