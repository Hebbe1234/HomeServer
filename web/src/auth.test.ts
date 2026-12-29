import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { fetchSession, installAuthFetch, UNAUTHENTICATED_EVENT } from "./auth";

const realFetch = window.fetch;
const base = vi.fn<typeof fetch>();

beforeEach(() => {
  vi.resetModules(); // installAuthFetch is once-only per page: each test imports a fresh copy
  base.mockReset();
  window.fetch = base;
});

afterEach(() => {
  window.fetch = realFetch;
});

describe("auth fetch wrapper", () => {
  it("adds the CSRF header to same-origin writes only", async () => {
    const mod = await import("./auth");
    base.mockResolvedValue(new Response("{}", { status: 200 }));
    mod.installAuthFetch();
    await window.fetch("/tasks/1/complete", { method: "POST" });
    await window.fetch("/today");
    await window.fetch("https://other.example/x", { method: "POST" });
    const [post, get, foreign] = base.mock.calls;
    expect(new Headers(post?.[1]?.headers).get("X-Requested-With")).toBe(
      "homeserver",
    );
    expect(new Headers(get?.[1]?.headers).get("X-Requested-With")).toBeNull();
    expect(
      new Headers(foreign?.[1]?.headers).get("X-Requested-With"),
    ).toBeNull();
  });

  it("raises one event on a 401 from the API but not from /auth/", async () => {
    const mod = await import("./auth");
    const seen = vi.fn();
    window.addEventListener(UNAUTHENTICATED_EVENT, seen);
    base.mockResolvedValue(new Response("no", { status: 401 }));
    mod.installAuthFetch();
    await window.fetch("/auth/session");
    expect(seen).not.toHaveBeenCalled();
    const response = await window.fetch("/today");
    expect(response.status).toBe(401);
    expect(seen).toHaveBeenCalledTimes(1);
    window.removeEventListener(UNAUTHENTICATED_EVENT, seen);
  });

  it("leaves a rejected admin token to the caller, however the header was given", async () => {
    const mod = await import("./auth");
    const seen = vi.fn();
    window.addEventListener(mod.UNAUTHENTICATED_EVENT, seen);
    base.mockResolvedValue(new Response("no", { status: 401 }));
    mod.installAuthFetch();
    const token = { "X-Admin-Token": "old" };
    await window.fetch("/admin/ideas", { headers: token });
    await window.fetch("/admin/ideas", { headers: new Headers(token) });
    await window.fetch("/admin/ideas", { headers: [["x-admin-token", "old"]] });
    await window.fetch("/admin/layout", { method: "PUT", headers: token });
    await window.fetch(new Request(new URL("/admin/ideas", window.location.href), { headers: token }));
    expect(seen).not.toHaveBeenCalled();
    // init.headers replaces the Request's own, as fetch does it.
    await window.fetch(new Request(new URL("/admin/ideas", window.location.href), { headers: token }), { headers: {} });
    expect(seen).toHaveBeenCalledTimes(1);
    window.removeEventListener(mod.UNAUTHENTICATED_EVENT, seen);
  });

  it("installs only once", () => {
    installAuthFetch();
    const wrapped = window.fetch;
    installAuthFetch();
    expect(window.fetch).toBe(wrapped);
  });
});

describe("fetchSession", () => {
  it("returns the hub's answer", async () => {
    const info = {
      authenticated: true,
      via: "lan",
      user: null,
      can_sign_in: false,
      enforced: true,
    };
    base.mockResolvedValue(new Response(JSON.stringify(info)));
    expect(await fetchSession()).toEqual(info);
  });

  it("returns null when the hub cannot tell (old hub, HTML fallback, offline)", async () => {
    base.mockResolvedValueOnce(new Response("<html></html>", { status: 200 }));
    expect(await fetchSession()).toBeNull();
    base.mockResolvedValueOnce(new Response("nope", { status: 500 }));
    expect(await fetchSession()).toBeNull();
    base.mockRejectedValueOnce(new TypeError("offline"));
    expect(await fetchSession()).toBeNull();
  });
});
