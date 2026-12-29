import { cleanup, fireEvent, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { showSections } from "../showSections";
import { calls, fakeHub, json, settle } from "../testHub";
import type { View } from "../types";
import { triageCatalog } from "./catalog";
import { TriageNotice } from "../notices";

const TASKS = {
  tasks: [
    { id: "t1", content: "Book the dentist for the whole family before the holidays start", due: "2026-12-20", priority: 2, labels: [], suggested: "2026-12-30", postponements: 2 },
    { id: "t2", content: "Reply to the landlord", due: "2026-12-21", priority: 1, labels: [], suggested: "2026-12-31", postponements: 0 },
  ],
  shortcuts: { tomorrow: "2026-12-30", weekend: "2027-01-02", next_week: "2027-01-04" },
  stale: false,
  trigger_time: "16:30",
};

const MOOT = { moot: { id: 4, task_id: "t9", title: "Pay the parking fine", signal: "bank", why: "A payment of 200 kr to the city went out yesterday." } };

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const show = (ids: string[], view: View = "full", always = false) =>
  showSections(triageCatalog, ids, { view, always, notice: <TriageNotice /> });

function hubWith(triage: object | "down", moot: object | "down" = { moot: null }, guest = false) {
  return fakeHub({
    "/guest-mode": () => json({ active: guest, reason: null, until: null }),
    "/tasks/triage": () => (triage === "down" ? json({}, 500) : json(triage)),
    "/moot": () => (moot === "down" ? json({}, 500) : json(moot)),
  });
}

describe("the triage stack", () => {
  it("shows the first task with its suggested day", async () => {
    hubWith(TASKS);
    await show(["triage-stack"]);
    expect(await screen.findByText(/Book the dentist/)).toBeInTheDocument();
  });

  it("draws the mini view with the count and the first task", async () => {
    hubWith(TASKS);
    await show(["triage-stack"], "mini");
    const region = screen.getByRole("region", { name: "Triage stack" });
    expect(region).toHaveTextContent("2 tasks wait");
    expect(region).toHaveTextContent("Book the dentist");
  });

  it("draws the medium view as the full one", async () => {
    hubWith(TASKS);
    await show(["triage-stack"], "medium");
    expect(screen.getByText(/Book the dentist/)).toBeInTheDocument();
  });

  it("says there is nothing to triage, and draws no card", async () => {
    hubWith({ ...TASKS, tasks: [] });
    const { container } = await show(["triage-stack"]);
    expect(screen.getByText("Nothing to triage")).toBeInTheDocument();
    expect(container.querySelector(".slot")).toBeNull();
  });

  it("shows the error state when the hub fails, in every view", async () => {
    hubWith("down");
    for (const view of ["mini", "medium", "full"] as const) {
      const { container } = await show(["triage-stack"], view);
      expect(screen.getByRole("alert")).toHaveTextContent("Could not reach Triage");
      expect(container.querySelector(".slot")).toBeNull();
      cleanup();
    }
  });

  it("is private: a guest sees nothing", async () => {
    hubWith(TASKS, MOOT, true);
    const { container } = await show(["triage-stack", "triage-moot"]);
    expect(container.querySelector(".slot")).toBeNull();
    expect(screen.queryByText(/Book the dentist/)).toBeNull();
  });
});

describe("the moot card", () => {
  it("shows the suggestion with its reason", async () => {
    hubWith(TASKS, MOOT);
    await show(["triage-moot"]);
    expect(await screen.findByRole("heading", { name: "Pay the parking fine" })).toBeInTheDocument();
    expect(screen.getByText("A payment of 200 kr to the city went out yesterday.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Luk" })).toBeInTheDocument();
  });

  it("draws the mini view", async () => {
    hubWith(TASKS, MOOT);
    await show(["triage-moot"], "mini");
    expect(screen.getByRole("region", { name: "Already done" })).toHaveTextContent("Pay the parking fine");
  });

  it("draws nothing when there is no suggestion, or the hub fails", async () => {
    hubWith(TASKS, { moot: null });
    const { container } = await show(["triage-moot"]);
    expect(container.querySelector(".slot")).toBeNull();
    cleanup();
    hubWith(TASKS, "down");
    for (const view of ["mini", "medium", "full"] as const) {
      const again = await show(["triage-moot"], view);
      expect(again.container.querySelector(".slot")).toBeNull();
      cleanup();
    }
  });

  it("answered in one copy is gone from the others at once, and the card asks nothing itself", async () => {
    let open = true;
    const hub = fakeHub({
      "/moot": () => json(open ? MOOT : { moot: null }),
      "POST /moot/4/close": () => {
        open = false;
        return json({});
      },
    });
    await show(["triage-moot", "triage-moot"]);
    const buttons = screen.getAllByRole("button", { name: "Luk" });
    expect(buttons).toHaveLength(2);
    // The card asks nothing of its own.
    expect(calls(hub, "/moot")).toBeLessThanOrEqual(2);
    fireEvent.click(buttons[0]!);
    for (let i = 0; i < 4; i++) await settle();
    expect(screen.queryByText("Pay the parking fine")).toBeNull();
  });

  it("can sit beside the stack, each drawn twice without a repeated id", async () => {
    const hub = hubWith(TASKS, MOOT);
    const { container } = await show(["triage-moot", "triage-stack", "triage-stack"]);
    const ids = [...container.querySelectorAll("[id]")].map((e) => e.id);
    expect(new Set(ids).size).toBe(ids.length);
    expect(calls(hub, "/tasks/triage")).toBeGreaterThanOrEqual(1);
  });
});
