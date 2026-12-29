import { act, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { resetSession } from "./api/awaySession";
import App from "./App";
import { loadSections } from "./sections/loadSections";
import { clearSourcePages, registerSourcePage } from "./pages/registry";

beforeAll(loadSections, 60_000);
beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {})));
  clearSourcePages();
  registerSourcePage({ id: "films", label: "Films", Page: () => <p>films page</p> });
});
afterEach(() => {
  vi.unstubAllGlobals();
  window.location.hash = "";
});

function go(hash: string) {
  act(() => {
    window.location.hash = hash;
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  });
}

describe("App routing", () => {
  it("switches between Day, a source page and not-found", () => {
    render(<App />);
    expect(screen.getByLabelText("Timeline")).toBeInTheDocument();
    go("#/s/films");
    expect(screen.getByText("films page")).toBeInTheDocument();
    expect(screen.queryByLabelText("Timeline")).toBeNull();
    go("#/s/unknown");
    expect(screen.getByText("Page not found")).toBeInTheDocument();
    go("#/");
    expect(screen.getByLabelText("Timeline")).toBeInTheDocument();
  });

  it("keeps the in-use heartbeat running on a topic page, not just on the Day screen", () => {
    vi.useFakeTimers();
    try {
      vi.setSystemTime(new Date("2026-12-11T10:00:00Z"));
      resetSession();
      localStorage.clear();
      window.location.hash = "#/t/me";
      render(<App />);
      expect(screen.queryByLabelText("Timeline")).toBeNull();
      expect(localStorage.getItem("night-shift-last-active")).toBe("2026-12-11T10:00:00.000Z");
      act(() => {
        vi.advanceTimersByTime(60_000);
      });
      expect(localStorage.getItem("night-shift-last-active")).toBe("2026-12-11T10:01:00.000Z");
    } finally {
      vi.useRealTimers();
      resetSession();
      localStorage.clear();
    }
  });

  it("stores seenAt when a source page opens, but not for an unknown page", () => {
    localStorage.clear();
    render(<App />);
    go("#/s/unknown");
    expect(localStorage.getItem("source-seen:unknown")).toBeNull();
    go("#/s/films");
    expect(localStorage.getItem("source-seen:films")).not.toBeNull();
  });
});

describe("evening triage auto-open", () => {
  const triageBody = {
    tasks: [{ id: "1", content: "Fix bike", due: "2026-11-20", priority: 1, labels: [], suggested: "2026-12-03" }],
    shortcuts: { tomorrow: "2026-12-02", weekend: "2026-12-05", next_week: "2026-12-07" },
    stale: false,
    trigger_time: "16:30",
    tomorrow_first: null,
  };

  function stub() {
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) =>
        url === "/tasks/triage"
          ? Promise.resolve(new Response(JSON.stringify(triageBody)))
          : url === "/guest-mode"
            ? Promise.resolve(new Response(JSON.stringify({ active: false, reason: null, until: null })))
            : new Promise(() => {}),
      ),
    );
  }

  afterEach(() => {
    vi.useRealTimers();
    localStorage.clear();
  });

  it.each([
    ["before the time", 16, 0, false],
    ["after the time", 17, 0, true],
  ])("%s", async (_name, hour, minute, opened) => {
    localStorage.clear();
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 11, 1, hour, minute));
    stub();
    window.location.hash = "";
    render(<App />);
    await waitFor(() => expect(window.location.hash === "#/triage").toBe(opened));
    if (opened) expect(localStorage.getItem("triage-auto-opened")).toBe("2026-12-01");
    else await act(async () => {});
    expect(window.location.hash === "#/triage").toBe(opened);
  });

  it("does not open again the same day", async () => {
    localStorage.setItem("triage-auto-opened", "2026-12-01");
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 11, 1, 17, 0));
    stub();
    window.location.hash = "";
    render(<App />);
    await act(async () => {});
    expect(window.location.hash).not.toBe("#/triage");
  });
});
