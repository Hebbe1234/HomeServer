import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { TriageShortcuts, TriageTask } from "../api/triage";
import { StopCard } from "./StopCard";
import { TriageCard } from "./TriageCard";

afterEach(() => vi.unstubAllGlobals());

const mk = (id: string, postponements: number): TriageTask => ({
  id,
  content: `Task ${id}`,
  due: "2026-11-20",
  priority: 1,
  labels: [],
  suggested: "2026-12-03",
  postponements,
});
const SHORTCUTS: TriageShortcuts = { tomorrow: "2026-12-02", weekend: "2026-12-05", next_week: "2026-12-07" };

function stubFetch(failStop = false) {
  const mock = vi.fn(async (url: string) =>
    url.endsWith("/stop") && failStop
      ? new Response("{}", { status: 502 })
      : new Response(JSON.stringify({ new_task_id: "n1" }), { status: 200 }),
  );
  vi.stubGlobal("fetch", mock);
  return mock;
}
const calls = (mock: ReturnType<typeof stubFetch>) =>
  (mock.mock.calls as unknown as [string, RequestInit][]).map(([url, init]) => `${init.method} ${url} ${init.body ?? ""}`);

describe("StopCard", () => {
  it("has four buttons and Escape closes it", async () => {
    const onAnswer = vi.fn();
    const onClose = vi.fn();
    render(<StopCard title="X" onAnswer={onAnswer} onClose={onClose} />);
    for (const name of ["Gør den mindre", "Slip den", "Spørg andre", "Flyt alligevel"]) {
      expect(screen.getByRole("button", { name })).toBeVisible();
    }
    await userEvent.click(screen.getByRole("button", { name: "Slip den" }));
    expect(onAnswer).toHaveBeenCalledWith("drop");
    await userEvent.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalled();
  });
});

describe("stop in the triage flow", () => {
  it.each([0, 1])("no card on move %i", async (n) => {
    const mock = stubFetch();
    render(<TriageCard tasks={[mk("1", n)]} shortcuts={SHORTCUTS} />);
    await userEvent.click(screen.getByRole("button", { name: "Tomorrow" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(calls(mock)).toEqual(['POST /tasks/1/reschedule {"due":"2026-12-02"}']);
  });

  it("shows the card on the third move and does not reschedule yet", async () => {
    const mock = stubFetch();
    render(<TriageCard tasks={[mk("1", 2)]} shortcuts={SHORTCUTS} />);
    await userEvent.click(screen.getByRole("button", { name: "Tomorrow" }));
    expect(screen.getByRole("dialog")).toBeVisible();
    expect(mock).not.toHaveBeenCalled();
  });

  it.each([
    ["Gør den mindre", "shrink"],
    ["Slip den", "drop"],
    ["Spørg andre", "wait"],
  ])("%s calls stop %s and the task disappears", async (label, action) => {
    const mock = stubFetch();
    render(<TriageCard tasks={[mk("1", 2), mk("2", 0)]} shortcuts={SHORTCUTS} />);
    await userEvent.click(screen.getByRole("button", { name: "Tomorrow" }));
    await userEvent.click(screen.getByRole("button", { name: label }));
    await waitFor(() => expect(screen.getByText("Task 2")).toBeVisible());
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(calls(mock)).toEqual([`POST /tasks/1/stop {"action":"${action}"}`]);
  });

  it("Flyt alligevel calls anyway then reschedules once", async () => {
    const mock = stubFetch();
    render(<TriageCard tasks={[mk("1", 3), mk("2", 0)]} shortcuts={SHORTCUTS} />);
    await userEvent.click(screen.getByRole("button", { name: "Weekend" }));
    await userEvent.click(screen.getByRole("button", { name: "Flyt alligevel" }));
    await waitFor(() => expect(screen.getByText("Task 2")).toBeVisible());
    expect(calls(mock)).toEqual([
      'POST /tasks/1/stop {"action":"anyway"}',
      'POST /tasks/1/reschedule {"due":"2026-12-05"}',
    ]);
  });

  it("a failure shows an inline error and keeps the card open", async () => {
    stubFetch(true);
    render(<TriageCard tasks={[mk("1", 2)]} shortcuts={SHORTCUTS} />);
    await userEvent.click(screen.getByRole("button", { name: "Tomorrow" }));
    await userEvent.click(screen.getByRole("button", { name: "Slip den" }));
    expect(await screen.findByRole("alert")).toBeVisible();
    expect(screen.getByRole("dialog")).toBeVisible();
  });

  it("closing the card leaves the task in place", async () => {
    const mock = stubFetch();
    render(<TriageCard tasks={[mk("1", 2)]} shortcuts={SHORTCUTS} />);
    await userEvent.click(screen.getByRole("button", { name: "Tomorrow" }));
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByText("Task 1")).toBeVisible();
    expect(mock).not.toHaveBeenCalled();
  });
});
