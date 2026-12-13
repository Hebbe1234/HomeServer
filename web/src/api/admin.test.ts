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

  it("approves, then forces auto-breakdown on, and returns both audit ids in order", async () => {
    let n = 0;
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ number: 7, action: "x", labels: [], state: "open", board_synced: true, audit_id: 10 + n++ })));
    vi.stubGlobal("fetch", fetchMock);
    const ids = await approveAndBreakdown(7);
    const calls = fetchMock.mock.calls as unknown as [string, RequestInit][];
    expect(calls.map(([u]) => u)).toEqual(["/admin/ideas/7/approve", "/admin/ideas/7/auto-breakdown"]);
    expect(JSON.parse(calls[1]?.[1].body as string)).toEqual({ enabled: true });
    expect(ids).toEqual([10, 11]);
  });

  it("does not turn breakdown on when the approve fails", async () => {
    const fetchMock = answer(500, { detail: "boom" });
    await expect(approveAndBreakdown(7)).rejects.toBeInstanceOf(AdminError);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("marks a failure of only the second step as partial, with the approve's audit id", async () => {
    let n = 0;
    const fetchMock = vi.fn(async () =>
      n++ === 0
        ? new Response(JSON.stringify({ number: 7, action: "approve", labels: [], state: "open", board_synced: true, audit_id: 4 }))
        : new Response(JSON.stringify({ detail: "nope" }), { status: 500 }),
    );
    vi.stubGlobal("fetch", fetchMock);
    await expect(approveAndBreakdown(7)).rejects.toMatchObject({ partial: true, auditIds: [4], message: "nope" });
  });
});

describe("approveAndBreakdown retry", () => {
  beforeEach(() => setAdminToken("tok"));

  it("given the rows of an earlier partial approve it only runs the breakdown step and returns all ids", async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ number: 7, action: "auto-breakdown", labels: [], state: "open", board_synced: true, audit_id: 22 })));
    vi.stubGlobal("fetch", fetchMock);
    const ids = await approveAndBreakdown(7, [21]);
    const calls = fetchMock.mock.calls as unknown as [string, RequestInit][];
    expect(calls.map(([u]) => u)).toEqual(["/admin/ideas/7/auto-breakdown"]);
    expect(ids).toEqual([21, 22]);
  });
});

describe("undoDecision with nothing to undo", () => {
  it("refuses instead of pretending it worked", async () => {
    setAdminToken("tok");
    await expect(undoDecision([])).rejects.toThrow(/nothing to undo/i);
  });
});

describe("undoDecision", () => {
  beforeEach(() => setAdminToken("tok"));

  it("undoes the named audit rows, newest first", async () => {
    const fetchMock = answer(200, { number: 7, action: "x", labels: [], board_synced: true });
    await undoDecision([5, 6]);
    const calls = fetchMock.mock.calls as unknown as [string, RequestInit][];
    expect(calls.map(([u]) => u)).toEqual(["/admin/undo", "/admin/undo"]);
    expect(calls.map(([, init]) => JSON.parse(init.body as string))).toEqual([{ audit_id: 6 }, { audit_id: 5 }]);
  });

  it("stops at the first refusal", async () => {
    const fetchMock = answer(409, { detail: "#7 changed since; nothing was undone" });
    await expect(undoDecision([5, 6])).rejects.toThrow(/changed since/);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("undoLast without an id sends no body", async () => {
    const fetchMock = answer(200, { number: 1, action: "approve", labels: [], board_synced: true });
    await undoLast();
    const init = (fetchMock.mock.calls as unknown as [string, RequestInit][])[0]?.[1];
    expect(init?.body).toBeUndefined();
  });
});
