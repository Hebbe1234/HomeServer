import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { clearAdminToken, getAdminToken, setAdminToken } from "../api/admin";
import { resetAdminToken, useAdminToken } from "./adminToken";

const REJECTED = "The hub rejected that token. Enter it again.";

afterEach(() => {
  cleanup();
  localStorage.clear();
  resetAdminToken();
});

function count() {
  let renders = 0;
  const hook = renderHook(() => {
    renders += 1;
    return useAdminToken();
  });
  return { ...hook, renders: () => renders };
}

describe("useAdminToken", () => {
  it("saves and forgets for every user at once", () => {
    const a = count();
    const b = count();
    expect(a.result.current.token).toBeNull();
    act(() => a.result.current.save("  tok "));
    expect(b.result.current.token).toBe("tok");
    act(() => b.result.current.forget());
    expect(a.result.current.token).toBeNull();
    expect(a.result.current.notice).toBeNull();
  });

  it("a rejected token changes state once, however many say so", () => {
    setAdminToken("bad");
    const a = count();
    const b = count();
    const before = a.renders();
    act(() => {
      a.result.current.reject();
      b.result.current.reject();
      a.result.current.reject();
    });
    expect(getAdminToken()).toBeNull();
    expect(a.result.current.notice).toBe(REJECTED);
    expect(b.result.current.notice).toBe(REJECTED);
    expect(a.renders()).toBe(before + 1);
    act(() => a.result.current.reject());
    expect(a.renders()).toBe(before + 1);
  });

  it("forget keeps the reason when the token is already gone", () => {
    setAdminToken("bad");
    const a = count();
    act(() => a.result.current.reject());
    act(() => a.result.current.forget());
    expect(a.result.current.notice).toBe(REJECTED);
  });

  it("follows old callers, and drops the notice when a token arrives", () => {
    setAdminToken("bad");
    const a = count();
    act(() => a.result.current.reject());
    act(() => setAdminToken("new"));
    expect(a.result.current.token).toBe("new");
    expect(a.result.current.notice).toBeNull();
    act(() => clearAdminToken());
    expect(a.result.current.token).toBeNull();
  });

  it("follows another tab", () => {
    const a = count();
    localStorage.setItem("homeserver.adminToken", "elsewhere");
    act(() => {
      window.dispatchEvent(new StorageEvent("storage", { key: "homeserver.adminToken" }));
    });
    expect(a.result.current.token).toBe("elsewhere");
    localStorage.clear();
    act(() => {
      window.dispatchEvent(new StorageEvent("storage", { key: null }));
    });
    expect(a.result.current.token).toBeNull();
  });
});

describe("a refusal that comes late", () => {
  it("does nothing to a token saved after the request was sent", () => {
    setAdminToken("new");
    const a = count();
    act(() => a.result.current.reject("old"));
    expect(a.result.current.token).toBe("new");
    expect(a.result.current.notice).toBeNull();
    act(() => a.result.current.reject("new"));
    expect(a.result.current.token).toBeNull();
  });

  it("says that another tab removed the token", () => {
    setAdminToken("tok");
    const a = count();
    localStorage.removeItem("homeserver.adminToken");
    act(() => {
      window.dispatchEvent(new StorageEvent("storage", { key: "homeserver.adminToken", oldValue: "tok" }));
    });
    expect(a.result.current.token).toBeNull();
    expect(a.result.current.notice).toBe("The admin token was removed on another tab.");
  });
});
